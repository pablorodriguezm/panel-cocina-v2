"""Modo demostración (PANEL_DEMO=1): datos ficticios para probar la interfaz sin Home Assistant ni Internet,
igual que el entorno de demo del repositorio original. Las fechas son relativas a hoy."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from . import config, energy


def _now() -> datetime:
    return datetime.now(config.zone()).replace(tzinfo=None)


async def prices() -> list[energy.HourPrice]:
    base = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    # Hoy siempre; mañana solo a partir de las 20:30, como REE
    days = 2 if _now().hour * 60 + _now().minute >= 20 * 60 + 30 else 1
    for d in range(days):
        for h in range(24):
            # Valle de madrugada y a mediodía (solar), picos por la mañana y por la tarde
            v = 0.13 + 0.06 * math.sin((h - 5) / 24 * 2 * math.pi) - 0.05 * math.exp(-((h - 14) ** 2) / 6)
            v += 0.08 * math.exp(-((h - 20.5) ** 2) / 3) + 0.01 * d
            out.append(energy.HourPrice(base + timedelta(days=d, hours=h), max(0.02, v)))
    return out


def outdoor_states(ids: list[str]) -> list[tuple[str, dict]]:
    """Sensores exteriores de ejemplo: la terraza, al sol, marca de más (se descarta); el Daikin, casi como Internet."""
    now = _now()
    t = round(15 + 6 * math.sin((now.hour - 9) / 24 * 2 * math.pi) + (now.toordinal() % 5) - 2, 1)
    values = [t + 5.5, t - 0.6]
    stamp = now.astimezone().isoformat()
    return [(e, {"state": str(round(v, 1)), "attributes": {"unit_of_measurement": "°C"}, "last_updated": stamp})
            for e, v in zip(ids, values)]


async def weather() -> dict:
    now = _now()
    today = now.date()
    days = [today + timedelta(days=i) for i in range(-7, 14)]
    hours = [datetime.combine(d, datetime.min.time()) + timedelta(hours=h) for d in days for h in range(24)]
    codes = [1, 2, 3, 61, 63, 0, 1]
    temp = lambda t: round(15 + 6 * math.sin((t.hour - 9) / 24 * 2 * math.pi) + (t.toordinal() % 5) - 2, 1)  # noqa: E731
    return {
        "current": {"temperature_2m": temp(now), "apparent_temperature": temp(now) - 1, "relative_humidity_2m": 61,
                    "weather_code": 2, "is_day": int(8 <= now.hour < 19), "wind_speed_10m": 9},
        "hourly": {
            "time": [t.isoformat(timespec="minutes") for t in hours],
            "temperature_2m": [temp(t) for t in hours],
            "precipitation_probability": [max(0, int(40 * math.sin(t.hour / 24 * math.pi)) - 10) for t in hours],
            "weather_code": [codes[t.toordinal() % 7] if 8 <= t.hour < 20 else 0 for t in hours],
            "is_day": [int(8 <= t.hour < 19) for t in hours],
        },
        "daily": {
            "time": [d.isoformat() for d in days],
            "weather_code": [codes[d.toordinal() % 7] for d in days],
            "temperature_2m_max": [21 + (d.toordinal() % 5) - 2 for d in days],
            "temperature_2m_min": [9 + (d.toordinal() % 3) for d in days],
            "precipitation_probability_max": [[5, 10, 30, 75, 60, 0, 5][d.toordinal() % 7] for d in days],
            "sunrise": [f"{d}T08:12" for d in days],
            "sunset": [f"{d}T19:05" for d in days],
        },
    }


async def calendar_events() -> list[dict]:
    t = _now().replace(minute=0, second=0, microsecond=0)
    d = t.date()
    monday = d - timedelta(days=d.weekday())
    at = lambda day, h, m=0: datetime.combine(monday + timedelta(days=day), datetime.min.time()).replace(hour=h, minute=m)  # noqa: E731
    ev = lambda title, when, dur=1, loc=None, desc=None: {  # noqa: E731
        "title": title, "start": when.isoformat(), "end": (when + timedelta(hours=dur)).isoformat(), "all_day": False,
        "location": loc, "description": desc}
    allday = lambda title, day, n=1: {"title": title, "start": (monday + timedelta(days=day)).isoformat(),  # noqa: E731
                                      "end": (monday + timedelta(days=day + n)).isoformat(), "all_day": True,
                                      "location": None, "description": None}
    return [
        ev("Pilates", at(0, 19)), ev("Dentista", at(1, 17, 30), 1, "Clínica Centro"),
        ev("Cena con amigos", t.replace(hour=21) if t.hour < 20 else t + timedelta(hours=1), 2, "Casa de Lucía"),
        ev("Reunión del cole", at(3, 19)), allday("Recoger paquete", 4), ev("Revisión del coche", at(5, 9, 30), 1, "Taller"),
        ev("Comida con los abuelos", at(6, 14), 3), ev("Pilates", at(7, 19)), allday("Vacaciones", 9, 2),
        ev("Cumpleaños de Lucía", at(11, 18), 3), ev("Médico", at(12, 10, 15), 1, "Centro de salud"),
    ]


def reminders() -> dict:
    import time
    item = lambda t, n=None, v=None: {"titulo": t, "notas": n, "vence": v}  # noqa: E731
    tomorrow = (_now().date() + timedelta(days=1)).isoformat()
    return {
        "Compra": {"updated": time.time(), "items": [item("Leche", "sin lactosa"), item("Pan"), item("Tomates"),
                                                     item("Café", "en grano"), item("Plátanos"), item("Detergente")]},
        "Casa": {"updated": time.time(), "items": [item("Llamar al fontanero", v=tomorrow), item("Cambiar filtro de la campana")]},
    }


async def car() -> dict:
    return {"nombre": "Tesla", "bateria": 64, "autonomia": 298, "autonomia_unidad": "km", "cargando": False, "enchufado": True,
            "potencia_kw": None, "limite_carga": 80, "km": 23_418, "en_casa": True, "ubicacion": "home",
            "ruedas": {"del_izq": 2.9, "del_der": 2.9, "tras_izq": 2.8, "tras_der": 2.9}, "ruedas_unidad": "bar",
            "actualizado": None}


async def commute(user_id: str) -> dict | None:
    u = config.user(user_id)
    if not u:
        return None
    minutes = {"pablo": 24, "rim": 38}.get(user_id, 30)
    return {"destino": u.get("destino", "Trabajo"), "minutos": minutes, "ruta": "A-49" if user_id == "pablo" else "SE-30",
            "distancia": None, "actualizado": None}


_HOUSE = {
    "calefaccion": {"nombre": "Calefacción", "termostato": None, "valvulas": []},
    "temperaturas": [{"entidad": e, "nombre": n, "temp": t, "icono": i, "humedad": None, "exterior": n == "Jardín"}
                     for e, n, t, i in
                     [("sensor.entrada", "Entrada", 18.6, "🧥"), ("sensor.cocina", "Cocina", 20.9, "🍲"), ("sensor.jardin", "Jardín", 13.7, "🪴")]]
                    + [{"entidad": "sensor.h_ninos", "nombre": "H. Niños", "temp": 21.1, "icono": "🧸", "humedad": None,
                        "valvula": "climate.ninos"}],
    "musica": {"nombre": "Echo Dot Cocina", "estado": "playing", "titulo": "Purple Rain", "artista": "Prince",
               "album": "Purple Rain", "volumen": 0.34, "caratula": None},
}


async def music_state():
    return _HOUSE["musica"]


def music():
    return dict(_HOUSE["musica"])


def _clim(entity, name, mode, action, cur, target, presets=(), preset=None, modes=("auto", "off"), icon=None, hum=None):
    from .house import MODE_NAMES, PRESET_NAMES, icon_for
    return {"entidad": entity, "nombre": name, "disponible": True, "modo": mode, "accion": action, "actual": cur,
            "consigna": target, "min": 7, "max": 30, "paso": 0.5, "preset": preset,
            "modos": [{"id": m, "nombre": MODE_NAMES[m]} for m in modes],
            "presets": [{"id": p, "nombre": PRESET_NAMES[p]} for p in presets], "icono": icon_for(name, icon), "humedad": hum,
            "pausable": True, "en_pausa": False}


_PRESETS = ("schedule", "away", "boost", "frost_guard")
_HOUSE["calefaccion"]["termostato"] = _clim("climate.sala_de_estar", "Salón", "auto", "heating", 22.1, 22.0, _PRESETS, "schedule", hum=58)
_HOUSE["calefaccion"]["valvulas"] = [_clim("climate.dormitorio", "Dormitorio", "auto", "idle", 21.9, 19.0, _PRESETS, "schedule", hum=54),
                                     _clim("climate.ninos", "Niños", "auto", "idle", 21.0, 19.0, _PRESETS, "schedule", icon="🦄"),
                                     _clim("climate.despacho", "Despacho", "auto", "heating", 21.7, 22.0, _PRESETS, "schedule")]
_HOUSE["aire"] = [{**_clim("climate.daikin", "Daikin", "unavailable", None, None, None, modes=()), "disponible": False,
                   "corriente": {"entidad": "switch.encendido_aire_acondicionado_switch_0", "encendida": False, "disponible": True}}]


async def house() -> dict:
    return _HOUSE


def house_command(action: str, body: dict) -> None:
    """En la demostración las órdenes cambian los datos de ejemplo, para probar la interfaz."""
    if action == "musica":
        m = _HOUSE["musica"]
        if body.get("accion") == "play_pause":
            m["estado"] = "paused" if m["estado"] == "playing" else "playing"
        elif body.get("accion") == "volumen":
            m["volumen"] = round(min(1, max(0, float(body.get("nivel", 0)))), 2)
        return
    every = [_HOUSE["calefaccion"]["termostato"], *_HOUSE["calefaccion"]["valvulas"], *_HOUSE["aire"]]
    c = next((x for x in every if x["entidad"] == body.get("entidad")), None)
    if c is None:
        raise ValueError("Esa entidad no está en la configuración de la casa")
    if action == "corriente":  # con corriente, el Daikin de ejemplo «despierta» en frío a 24 °C
        from .house import MODE_NAMES
        on = body.get("encendida") is True
        if not on and c.get("disponible") and c.get("modo") not in ("off", None) and body.get("forzar") is not True:
            raise ValueError("El aire está en marcha: apágalo antes de cortar la corriente")
        c["corriente"]["encendida"] = on
        c.update(disponible=on, modo="off" if on else "unavailable", actual=23.5 if on else None, consigna=24.0 if on else None,
                 modos=[{"id": m, "nombre": MODE_NAMES[m]} for m in (("off", "heat", "cool", "heat_cool") if on else ())])
        return
    if action == "consigna":
        c["consigna"] = round(min(c["max"], max(c["min"], float(body["grados"]))) * 2) / 2
    elif action == "preset":
        c["preset"] = body["preset"]
        if body["preset"] == "boost":
            c.update(modo="heat", accion="heating")
    elif action == "pausa":
        if body.get("pausar") is True:
            c.update(modo="heat", preset="manual", consigna=7.0, accion="idle", en_pausa=True)
        else:
            c.update(modo="auto", preset="schedule", consigna=19.0, en_pausa=False)
    elif action == "modo":
        c["modo"] = body["modo"]
        if body["modo"] == "off":
            c.update(accion="off", preset=None)
        elif body["modo"] == "auto":
            c.update(preset="schedule", accion="idle")


async def house_history() -> dict:
    """Ayer y hoy de cada estancia, inventados pero con la forma de Home Assistant, por el mismo camino que los reales."""
    from .house import history_summary
    zone = config.zone()
    now = datetime.now(zone)
    start = datetime.combine(now.date() - timedelta(days=1), datetime.min.time(), zone)
    rooms = [(c["entidad"], c["actual"], i) for i, c in
             enumerate([_HOUSE["calefaccion"]["termostato"], *_HOUSE["calefaccion"]["valvulas"]])]
    out = {}
    for entity, base, k in rooms:
        rows, t = [], start
        while t <= now:
            h = t.hour + t.minute / 60
            # programa: 18 de noche, 19 de mañana, consigna de la habitación desde mediodía (dormitorios, de 18 a 22)
            sp = 18.0 if h < 7 else 19.0 if h < 11.5 else 22.0 if k == 0 else 23.0 if 18 <= h < 22 else 19.0 + k % 2
            temp = (base - 0.6 * math.cos((h - 3 - k) / 24 * 2 * math.pi) + 0.15 * math.sin(h * 3.1 + k)
                    - (0.3 * (k + 1) if t.date() < now.date() else 0))
            heating = temp < sp - 0.2
            if heating:
                temp = sp - 0.1
            rows.append({"state": "auto", "last_changed": t.astimezone(timezone.utc).isoformat(),
                         "attributes": {"current_temperature": round(temp, 1), "temperature": sp,
                                        "hvac_action": "heating" if heating else "idle",
                                        "heating_power_request": 60 + 40 * ((h * 7 + k) % 1) if heating else 0}})
            t += timedelta(minutes=10)
        out[entity] = history_summary(rows, now, zone, True)
    for i, c in enumerate(_HOUSE["temperaturas"]):
        rows = [{"state": round(c["temp"] - (6 if c.get("exterior") else 2.5 if c["nombre"] != "Cocina" else 0.8) * math.cos(((start + timedelta(minutes=10 * j)).hour - 15) / 24 * 2 * math.pi), 1),
                 "last_changed": (start + timedelta(minutes=10 * j)).astimezone(timezone.utc).isoformat()}
                for j in range(int((now - start).total_seconds() // 600) + 1)]
        out[c["entidad"]] = history_summary(rows, now, zone, False)
    return {"habitaciones": out}


async def consumption(prices: list) -> dict:
    from . import consumption as cons
    now = _now()
    hours = [{"time": now.replace(hour=h, minute=0, second=0, microsecond=0).isoformat(timespec="minutes"),
              "kwh": round(0.18 + 0.25 * math.exp(-((h - 14) ** 2) / 4) + 0.35 * math.exp(-((h - 21) ** 2) / 3), 3)}
             for h in range(now.hour + 1)]
    current = next((p.eur_kwh for p in reversed(prices) if p.time <= now), None) if prices else None
    states = {}
    out = cons.build(states, hours, prices, current)
    out.update({"ahora_w": 1234.0, "ahora_eur_h": round(1.234 * (current or 0.15), 4), "tension": 236.4, "intensidad": 5.6,
                "aparatos": [{"nombre": n, "w": w, "disponible": True} for n, w in
                             [("Cocina", 640.0), ("Climatización", 0.0), ("Cargador Tesla", 0.0), ("NAS", 84.2), ("Mesa Pablo", 32.4), ("Ventilador salón", 1.0)]]})
    return out


async def get() -> dict:
    """Calendarios extra de mentira: los festivos de verdad, una F1 y un partido esta semana."""
    from . import calendarios
    now = datetime.now(config.zone())
    start, end = calendarios.window(now)
    monday = start
    at = lambda day, h, m=0: (monday + timedelta(days=day)).replace(hour=h, minute=m)  # noqa: E731
    f1 = [calendarios._event(f"🏎️ {name} · Gran Premio de Demo", at(day, h), at(day, h) + timedelta(minutes=mins),
                             calendario="Fórmula 1", color=calendarios.COLOR_F1, location="Circuito de Demo")
          for name, day, h, mins in [("Libres 1", 4, 13, 60), ("Clasificación", 5, 16, 60), ("Carrera", 6, 15, 120)]]
    futbol = [calendarios._event("Real Madrid - FC Barcelona", at(5, 21), at(5, 23), calendario="Real Madrid",
                                 color="#7A5BC2", location="Santiago Bernabéu", description="LaLiga"),
              calendarios._event("FC Barcelona - Inter", at(9, 21), at(9, 23), calendario="Barça",
                                 color="#004D98", description="Champions League")]
    data = calendarios.holidays(start, end) + f1 + futbol
    return {"data": sorted(data, key=lambda e: e["start"]), "fuentes": {"demo": {"ok": True, "error": None}}}


def air_real() -> dict:
    return {"aparato": "Climatización", "hoy": {"kwh": 3.4, "eur": 0.71, "t_media": 9.8, "grados_dia": 8.2, "horas": 3},
            "ayer": {"kwh": 9.2, "eur": 1.85, "t_media": 8.1, "grados_dia": 9.9, "horas": 7},
            "semana": {"kwh": 41.3, "eur": 8.3, "dias": 5}, "kwh_por_grado_dia": 1.12, "dias_calefaccion": 12}


def meter() -> dict:
    """Contador (Datadis) ficticio: lo de este mes y el anterior hasta anteayer, y los picos de potencia."""
    import random
    from pathlib import Path
    from . import datadis
    rnd = random.Random(7)
    today = datetime.now(config.zone()).date()
    store = datadis.Store(Path("/nonexistent/datadis.json"))
    start = datadis.months_back(today, 3)[0]
    d = start
    while d < today - timedelta(days=1):
        valle, llano, punta = rnd.uniform(4, 14), rnd.uniform(2, 5), rnd.uniform(1.5, 4)
        kwh = valle + llano + punta
        store.days[d.isoformat()] = {"kwh": round(kwh, 2), "periodos": {"valle": valle, "llano": llano, "punta": punta},
                                     "eur": round(kwh * 0.16, 2), "estimado": d >= today - timedelta(days=3), "horas": 24}
        d += timedelta(days=1)
    for i, m in enumerate(datadis.months_back(today, 3)):
        store.power[m.isoformat()[:7]] = {"p1": {"kw": [4.1, 5.16, 3.8][i], "cuando": f"{m.isoformat()[:8]}0{min(i + 2, 5)}T20:15"},
                                          "p2": {"kw": [6.6, 6.9, 5.4][i], "cuando": f"{m.isoformat()[:8]}0{min(i + 1, 4)}T02:30"}}
    store.contract = {"p1": 4.5, "p2": 7.0}
    store.updated = datetime.now(config.zone()).replace(hour=8, minute=2).isoformat(timespec="seconds")
    return {**datadis.summary(store, today), "error": None}


def gas_spend() -> dict:
    """Gasto de gas ficticio: horas de caldera de invierno, más por la mañana y por la noche."""
    import random
    from . import gas
    rnd = random.Random(11)
    now = datetime.now(config.zone())
    days, d = {}, now.date() - timedelta(days=70)
    while d <= now.date():
        days[d.isoformat()] = rnd.uniform(1.5, 5.5) * 3600 * (min(1.0, now.hour / 20) if d == now.date() else 1)
        d += timedelta(days=1)
    return {**gas.summary(days, now), "actualizado": now.replace(second=0).isoformat(timespec="seconds"), "error": None}


def finished_cycle(cycles) -> None:
    """«Ahora importa»: la lavadora de mentira acaba de terminar (el chip se quita al tocarlo)."""
    cycles.done["sensor.lavadora_potencia"] = {"nombre": "Lavadora", "emoji": "🧺",
                                                    "cuando": datetime.now(config.zone()) - timedelta(minutes=12)}


async def bosch(b) -> None:
    """Electrodomésticos Bosch de mentira: el lavavajillas termina en 25 min y el horno ya está a 180°; el
    lavavajillas pide sal (sale en «Avisos»)."""
    now = datetime.now(config.zone())
    st = lambda e, state, **a: {"entity_id": e, "state": state, "attributes": a}  # noqa: E731
    b.appliances = [
        {"id": "demo-lv", "nombre": "Lavavajillas", "tipo": "lavavajillas", "emoji": "🍽️", "estado": "sensor.lv_estado",
         "fin": "sensor.lv_fin", "eventos": {"sensor.lv_sal": "salt_nearly_empty"}},
        {"id": "demo-ho", "nombre": "Horno", "tipo": "horno", "emoji": "🔥", "estado": "sensor.ho_estado",
         "temperatura": "sensor.ho_temp", "eventos": {"sensor.ho_pre": "preheat_finished"}},
    ]
    b.mode = "demo"
    await b.feed(now, {
        "sensor.lv_estado": st("sensor.lv_estado", "run"),
        "sensor.lv_fin": st("sensor.lv_fin", (now + timedelta(minutes=25)).isoformat()),
        "sensor.lv_sal": st("sensor.lv_sal", "present", friendly_name="Lavavajillas Sal casi agotada"),
        "sensor.ho_estado": st("sensor.ho_estado", "run"),
        "sensor.ho_temp": st("sensor.ho_temp", "180"),
        "sensor.ho_pre": st("sensor.ho_pre", "present"),
    })
