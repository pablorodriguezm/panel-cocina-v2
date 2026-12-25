"""Fuentes de datos. Home Assistant hace de pegamento: la tablet nunca habla con él, solo con este servicio.

- Calendario: entidad calendar.* (iCloud vía la integración CalDAV de HA).
- Recordatorios (compra y tareas): no pasan por aquí; los envía un Atajo (ver reminders.py).
- Coche: sensores del Tesla en HA.
- Casa: calefacción, aire, temperaturas y música (house.py; la única parte que también da órdenes).
- Trayectos: un sensor de tiempo de viaje (Waze Travel Time o similar) por usuario.
- Tiempo: Open-Meteo, sin clave.
- Luz: Red Eléctrica (PVPC), sin clave.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import httpx

from . import config, energy

TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class HomeAssistant:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @property
    def _base(self) -> str:
        return config.load()["home_assistant"]["url"].rstrip("/")

    def _headers(self) -> dict:
        token = config.ha_token()
        if not token:
            raise RuntimeError("Falta HA_TOKEN en .env")
        return {"Authorization": f"Bearer {token}"}

    async def state(self, entity_id: str) -> dict:
        r = await self.client.get(f"{self._base}/api/states/{entity_id}", headers=self._headers(), timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    async def states(self, entity_ids: list[str]) -> dict[str, dict | None]:
        out: dict[str, dict | None] = {}
        for e in entity_ids:
            try:
                out[e] = await self.state(e)
            except httpx.HTTPStatusError as err:
                if err.response.status_code == 404:
                    out[e] = None  # entidad mal escrita o que ya no existe: no tumba el resto
                else:
                    raise
        return out

    async def all_states(self) -> list[dict]:
        r = await self.client.get(f"{self._base}/api/states", headers=self._headers(), timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    async def call(self, domain: str, service: str, data: dict) -> None:
        r = await self.client.post(f"{self._base}/api/services/{domain}/{service}", headers=self._headers(),
                                   timeout=TIMEOUT, json=data)
        r.raise_for_status()

    async def history(self, entity_id: str, start: datetime, end: datetime, attributes: bool = False) -> list[dict]:
        """Estados de una entidad entre dos momentos. Con `attributes`, cada estado con sus atributos (un climate.*
        guarda la temperatura y la consigna en ellos)."""
        params = {"filter_entity_id": entity_id, "end_time": end.isoformat()}
        if not attributes:
            params.update(minimal_response="", no_attributes="")
        r = await self.client.get(f"{self._base}/api/history/period/{start.isoformat()}", headers=self._headers(),
                                  timeout=TIMEOUT, params=params)
        r.raise_for_status()
        rows = r.json()
        return rows[0] if rows else []

    async def histories(self, entity_ids: list[str], start: datetime, end: datetime) -> dict[str, list[dict]]:
        """El historial de varias entidades de una vez, sin atributos. El primer estado de cada una lleva su entity_id."""
        if not entity_ids:
            return {}
        r = await self.client.get(f"{self._base}/api/history/period/{start.isoformat()}", headers=self._headers(), timeout=TIMEOUT,
                                  params={"filter_entity_id": ",".join(entity_ids), "end_time": end.isoformat(),
                                          "minimal_response": "", "no_attributes": ""})
        r.raise_for_status()
        return {rows[0]["entity_id"]: rows for rows in r.json() if rows and rows[0].get("entity_id")}

    async def calendar(self, entity_id: str, start: datetime, end: datetime, timeout=TIMEOUT) -> list[dict]:
        r = await self.client.get(f"{self._base}/api/calendars/{entity_id}", headers=self._headers(), timeout=timeout,
                                  params={"start": start.isoformat(), "end": end.isoformat()})
        r.raise_for_status()
        return r.json()


def _num(state: dict | None) -> float | None:
    if not state:
        return None
    try:
        return float(state["state"])
    except (TypeError, ValueError):
        return None


def _unit(state: dict | None) -> str | None:
    return (state or {}).get("attributes", {}).get("unit_of_measurement")


# Presión de las ruedas: el panel siempre la enseña en bar
TO_BAR = {"bar": 1.0, "psi": 0.0689476, "kpa": 0.01}


def _pressure_bar(state: dict | None) -> float | None:
    value = _num(state)
    if value is None:
        return None
    factor = TO_BAR.get((_unit(state) or "bar").lower())
    return round(value * factor, 2) if factor else None


def _home(state: dict | None) -> bool | None:
    if not state or state.get("state") in ("unavailable", "unknown", None):
        return None
    return str(state["state"]).lower() == "home"


def _on(state: dict | None, *values: str) -> bool:
    return bool(state) and str(state["state"]).lower() in {"on", "true", *values}


async def calendar_events(ha: HomeAssistant) -> list[dict]:
    cfg = config.load().get("calendario") or {}
    if not cfg.get("entidad"):
        return []
    zone = config.zone()
    # Desde el lunes de esta semana: la vista de calendario enseña la semana actual y la siguiente
    today = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=max(14, int(cfg.get("dias", 14))))
    events = []
    for ev in await ha.calendar(cfg["entidad"], start, end):
        s, e = ev.get("start", {}), ev.get("end", {})
        all_day = "date" in s
        events.append({
            "title": ev.get("summary") or "(sin título)",
            "start": s.get("date") or s.get("dateTime"),
            "end": e.get("date") or e.get("dateTime"),
            "all_day": all_day,
            "location": ev.get("location"),
            "description": ev.get("description"),
        })
    return sorted(events, key=lambda x: x["start"] or "")


async def car(ha: HomeAssistant) -> dict | None:
    cfg = config.load().get("coche")
    if not cfg:
        return None
    ent = cfg.get("entidades", {})
    wanted = [v for k, v in ent.items() if v and k != "ruedas"] + [v for v in (ent.get("ruedas") or {}).values() if v]
    st = await ha.states(wanted)
    get = lambda key: st.get(ent.get(key)) if ent.get(key) else None  # noqa: E731
    ruedas = {pos: _pressure_bar(st.get(e)) for pos, e in (ent.get("ruedas") or {}).items() if e}
    potencia = _num(get("potencia_carga"))
    return {
        "nombre": cfg.get("nombre", "Coche"),
        "bateria": _num(get("bateria")),
        "autonomia": _num(get("autonomia")),
        "autonomia_unidad": _unit(get("autonomia")) or "km",
        "cargando": _on(get("cargando"), "charging"),
        "enchufado": _on(get("enchufado"), "connected", "plugged_in"),
        "potencia_kw": potencia if (_unit(get("potencia_carga")) or "kW").lower() == "kw" else (potencia / 1000 if potencia else None),
        "limite_carga": _num(get("limite_carga")),
        "km": _num(get("cuentakilometros")),
        # En casa: el device_tracker del coche en «home». None si no hay entidad o no da dato (coche dormido, sin red)
        "en_casa": _home(get("ubicacion")) if ent.get("ubicacion") else None,
        "ubicacion": (get("ubicacion") or {}).get("state") if ent.get("ubicacion") else None,
        # Entidades de config.yaml que Home Assistant no conoce (nombre mal escrito o de otra integración). Las que
        # existen pero están «unavailable» no cuentan: el Tesla dormido las deja así un rato.
        "no_existen": [e for e in wanted if st.get(e) is None],
        "ruedas": ruedas or None,
        "ruedas_unidad": "bar",
        "actualizado": (get("bateria") or {}).get("last_changed"),
    }


async def house(ha: HomeAssistant) -> dict | None:
    from . import house as house_mod
    if house_mod.wants_discovery():
        # «valvulas: auto»: una sola lectura de todos los estados sirve para descubrir las válvulas y pintar la casa
        everything = await ha.all_states()
        house_mod.discover(everything)
        by_id = {st["entity_id"]: st for st in everything}
        ids = house_mod.entities()
        return house_mod.build({e: by_id.get(e) for e in ids}) if ids else None
    ids = house_mod.entities()
    if not ids:
        return None
    return house_mod.build(await ha.states(ids))


async def music_state(ha: HomeAssistant) -> dict | None:
    """El estado crudo del Echo de la cocina, para «Sonando ahora» (se pide a menudo: solo esa entidad)."""
    from . import house as house_mod
    entity = house_mod.music_entity()
    return (await ha.states([entity]))[entity] if entity else None


MAX_COVER = 2 * 1024 * 1024


async def music_cover(ha: HomeAssistant, st: dict | None) -> tuple[bytes, str] | None:
    """La carátula de lo que suena, bajada por el servidor: la tablet nunca habla con Home Assistant."""
    from . import house as house_mod
    url = house_mod.picture_url(st, ha._base)
    if not url:
        return None
    headers = ha._headers() if url.startswith(ha._base) else {}
    r = await ha.client.get(url, headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    kind = r.headers.get("content-type", "image/jpeg").split(";")[0]
    if not kind.startswith("image/") or len(r.content) > MAX_COVER:
        return None
    return r.content, kind


async def house_history(ha: HomeAssistant) -> dict | None:
    """Historial de ayer y hoy de cada estancia de la casa (gráficas, «vs. ayer» y rangos de 24 h)."""
    import asyncio
    from . import house as house_mod
    if house_mod.wants_discovery() and not house_mod.valves():
        house_mod.discover(await ha.all_states())
    rooms = house_mod.rooms()
    if not rooms:
        return None
    zone = config.zone()
    now = datetime.now(zone)
    start = datetime.combine(now.date() - timedelta(days=1), datetime.min.time(), zone) - timedelta(hours=1)

    async def one(entity: str):
        climate = entity.startswith("climate.")
        try:
            rows = await ha.history(entity, start, now, attributes=climate)
        except httpx.HTTPError as e:
            logging.getLogger("panel.casa").warning("Historial de %s: %s", entity, e)
            return None
        return house_mod.history_summary(rows, now, zone, climate)

    ids = list(dict.fromkeys(r["entidad"] for r in rooms))
    return {"habitaciones": dict(zip(ids, await asyncio.gather(*(one(e) for e in ids))))}


# Horas ya cerradas del consumo calculado con la potencia, por sensor: así cada 30 s solo se pide el historial de
# la hora en curso
_power_hours: dict[str, dict] = {}


async def _hourly_from_power(ha: HomeAssistant, entity: str, unit: str | None, start: datetime, now: datetime) -> list[dict]:
    from . import consumption as cons
    zone = config.zone()
    saved = _power_hours.get(entity) or {}
    closed = saved["horas"] if saved.get("dia") == start.isoformat() else []
    hours = cons._hours(start, now, zone)
    first = hours[len(closed)][1] if len(closed) < len(hours) else now
    rows = await ha.history(entity, first, now)
    fresh = cons.hourly_from_power(rows, start, now, zone, unit, first_hour=first)
    out = closed + fresh
    _power_hours[entity] = {"dia": start.isoformat(), "horas": [h for h, (_, _, end) in zip(out, hours) if end <= now]}
    return out


async def consumption(ha: HomeAssistant, prices: list) -> dict | None:
    from . import consumption as cons
    c = cons.cfg()
    if not c:
        return None
    zone = config.zone()
    now = datetime.now(zone)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    states = await ha.states(cons.power_entities())
    hourly, source = [], None
    meters = cons.ids(c.get("energia_total"))
    if meters:
        series = []
        for entity, meter in (await ha.states(meters)).items():
            if not meter:  # entidad que no existe: no cuenta
                continue
            unit = meter.get("attributes", {}).get("unit_of_measurement")
            # Desde un poco antes de medianoche, para tener el valor de partida
            rows = await ha.history(entity, start - timedelta(minutes=10), now)
            series.append(cons.hourly_from_history(rows, start, now, zone, unit))
        hourly = cons.add_hours(series)
        source = "contador" if hourly else None
    if not hourly:  # sin contadores, con la potencia
        series = []
        for entity in cons.ids(c.get("potencia_total")):
            if states.get(entity):
                unit = states[entity].get("attributes", {}).get("unit_of_measurement")
                series.append(await _hourly_from_power(ha, entity, unit, start, now))
        hourly = cons.add_hours(series)
        source = "potencia" if hourly else None
    current = next((p.eur_kwh for p in reversed(prices) if p.time <= now.replace(tzinfo=None)), None) if prices else None
    out = cons.build(states, hourly, prices or [], current)
    out["horas_fuente"] = source
    return out


async def air_real(ha: HomeAssistant, client: httpx.AsyncClient, store, prices: list, weather: dict | None) -> dict | None:
    """Consumo real del aire (aire.py): lo de hoy hasta ahora y, una vez, cada día cerrado de la última semana."""
    from . import aire, calefaccion, consumption as cons
    entity = aire.entity()
    if not entity:
        return None
    state = (await ha.states([entity]))[entity]
    if not state:
        return None
    unit = state.get("attributes", {}).get("unit_of_measurement")
    zone = config.zone()
    now = datetime.now(zone)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    temps = calefaccion.hourly_temps(weather)

    async def hours(start: datetime, end: datetime, closed: bool) -> list[dict]:
        rows = await ha.history(entity, start, end)
        out = cons.hourly_from_power(rows, start, end, zone, unit)
        return out[:-1] if closed else out  # un día cerrado trae de más la hora de las 00:00 siguientes

    missing = store.missing(now.date())
    if missing:
        try:  # el PVPC de esos días, de una vez; si REE falla se reintenta en la siguiente vuelta
            r = await client.get(energy.REE_URL, params=energy.ree_params(missing[0], missing[-1]), timeout=TIMEOUT)
            r.raise_for_status()
            old = {p.time.isoformat(timespec="minutes"): p.eur_kwh for p in energy.parse_ree(r.json(), zone)}
            for day in missing:
                start = datetime.combine(day, datetime.min.time(), zone)
                store.add(day, aire.day_record(await hours(start, start + timedelta(days=1), True), old, temps))
        except (httpx.HTTPError, ValueError) as e:
            logging.getLogger("panel.aire").warning("Días anteriores sin apuntar: %s", e)
    today_prices = {p.time.isoformat(timespec="minutes"): p.eur_kwh for p in prices}
    today = aire.day_record(await hours(midnight, now, False), today_prices, temps)
    return aire.summary(store, now.date(), today)


async def commute(ha: HomeAssistant, user_id: str) -> dict | None:
    u = config.user(user_id)
    if not u or not u.get("trayecto"):
        return None
    st = await ha.state(u["trayecto"])
    attrs = st.get("attributes", {})
    return {
        "destino": u.get("destino", "Trabajo"),
        "minutos": _num(st),
        "ruta": attrs.get("route"),
        "distancia": attrs.get("distance"),
        "actualizado": st.get("last_updated"),
    }


async def weather(client: httpx.AsyncClient) -> dict:
    loc = config.load()["ubicacion"]
    r = await client.get("https://api.open-meteo.com/v1/forecast", timeout=TIMEOUT, params={
        "latitude": loc["latitud"], "longitude": loc["longitud"], "timezone": loc["zona"],
        # Días pasados de esta semana y las dos siguientes, para la vista de calendario
        "past_days": 7, "forecast_days": 14,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m",
        "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
    })
    r.raise_for_status()
    return r.json()


async def prices(client: httpx.AsyncClient) -> list[energy.HourPrice]:
    today = datetime.now(config.zone()).date()
    r = await client.get(energy.REE_URL, params=energy.ree_params(today, today + timedelta(days=1)), timeout=TIMEOUT)
    r.raise_for_status()
    return energy.parse_ree(r.json(), config.zone())
