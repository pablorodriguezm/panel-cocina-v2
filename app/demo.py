"""Modo demostración (PANEL_DEMO=1): datos ficticios para probar la interfaz sin Home Assistant ni Internet,
igual que el entorno de demo del repositorio original. Las fechas son relativas a hoy."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone

from . import config, energy, prevision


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


def outlook(target, today_prices: list[energy.HourPrice]) -> None:
    """Tres meses de precios inventados que bajan con el viento, el sol y el fin de semana, para que la previsión se
    calcule de verdad. El mayorista de mañana solo desde las 14:00, como el de verdad."""
    now = _now()
    today = now.date()
    wind = lambda d: 0.35 + 0.25 * math.sin(d.toordinal() * 0.9) + 0.1 * math.sin(d.toordinal() * 2.3)  # noqa: E731
    target.weather = {d: ([wind(d)] * 24, [max(0.0, 400 * math.sin((h - 7) / 11 * math.pi)) if 7 < h < 18 else 0.0
                                          for h in range(24)])
                      for d in (today + timedelta(days=i) for i in range(-90, 8))}
    shape = {p.time.hour: p.eur_kwh for p in today_prices if p.time.date() == today}
    level = lambda d: 1.75 - 2 * wind(d) - (0.25 if d.weekday() >= 5 else 0)  # noqa: E731
    for i in range(-90, 2):
        d = today + timedelta(days=i)
        hours = {datetime.combine(d, datetime.min.time()) + timedelta(hours=h): max(0.01, v * (level(d) if i else 1.0))
                 for h, v in shape.items()}
        if i <= 0:
            target.store.add("pvpc", hours)
        if i <= 0 or now.hour >= 14:
            target.store.add("spot", {t: max(0.0, v - 0.03) for t, v in hours.items()})
    target.store.add("pvpc", {p.time: p.eur_kwh for p in today_prices})
    target.guess = prevision.forecast(target.store, target.weather, today, frozenset())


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


def countdowns(target) -> None:
    """Dos cuentas atrás de ejemplo, por el mismo camino que las de verdad (con su ⏳ en el título)."""
    from . import cuentas
    today = _now().date()
    day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    target.items = cuentas.build([
        {"summary": "⏳ Viaje a Lisboa", "start": {"date": day(12)}, "end": {"date": day(16)}},
        {"summary": "Aniversario ⏳", "start": {"date": day(47)}, "end": {"date": day(48)}},
    ], today, cuentas.marks())


def maintenance(store) -> None:
    """La lista de partida con una cosa ya pasada, solo si no hay nada guardado de una demo anterior."""
    if store.path.exists():
        return
    today = _now().date()
    store.seed(today)
    store.items[0].update(proxima=(today - timedelta(days=3)).isoformat(),
                          hechos=[{"fecha": (today - timedelta(days=34)).isoformat(), "usuario": "pablo", "tocaba": None}])


def tickets(target) -> None:
    """Ocho meses de compras inventadas; cada PDF es una imagen con cuatro líneas. No se escribe nada en /data."""
    import io

    from PIL import Image, ImageDraw
    now, items = _now(), []
    for i in range(0, 240, 5):
        when = (now - timedelta(days=i, hours=i % 4)).replace(minute=i * 7 % 60)
        dia = i % 15 == 10
        items.append({"id": f"demo{i:012d}", "super": "dia" if dia else "mercadona", "numero": str(i),
                      "fecha": when.isoformat(timespec="minutes"), "total": round((24 if dia else 52) + (11 if dia else 23) * math.sin(i * 1.7), 2)})
    items[3]["total"] = None
    for n, t in enumerate(items):  # precios que suben un poco con los meses
        up = 1 + 0.002 * (len(items) - n)
        shelf = [("PAN DE MOLDE", 1.35), ("NATA PARA COCINAR", 0.95), ("SALSA DE SOJA", 1.4)] if t["super"] == "dia" else [
            ("LECHE SEMIDESNATADA", 0.92), ("HUEVOS CAMPEROS 12", 2.95), ("QUESO RALLADO PIZZA", 1.6), ("AGUACATE", 3.9),
            ("PECHUGA DE POLLO", 5.8), ("YOGUR NATURAL", 1.25), ("CAFÉ EN GRANO", 4.6), ("SALMÓN AHUMADO", 4.3)]
        t["productos"] = []
        for k, (name, price) in enumerate(shelf):
            if n % (k + 1) and k or k in (1, 2, 4) and n < 2 * k + 1:  # algunos hace ya que no se compran
                continue
            much, unit, price = (0.42, "kg", price) if name == "AGUACATE" else (1 + (n + k) % 3, "ud", round(price * up, 2))
            t["productos"].append([name, much, unit, price, round(much * price, 2)])

    def pdf(ticket_id: str) -> bytes:
        t = next((x for x in items if x["id"] == ticket_id), None)
        if t is None:
            raise KeyError(ticket_id)
        img = Image.new("L", (600, 1100), 255)
        lines = [t["super"].upper(), "TICKET DE DEMOSTRACION", t["fecha"].replace("T", " "), "", "1 LECHE", "1 PAN", "2 TOMATES",
                 "", f"TOTAL (EUR)   {t["total"] or "--"}"]
        ImageDraw.Draw(img).multiline_text((60, 60), "\n".join(lines), fill=0, font_size=30, spacing=16)
        out = io.BytesIO()
        img.save(out, "PDF")
        return out.getvalue()

    target.store.items, target.store.pdf = items, pdf
    target.configured, target.store.save = lambda: True, lambda: None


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
    "interruptores": [{"entidad": "light.cocina", "nombre": "Luz de la cocina", "icono": "💡", "encendida": True, "existe": True, "disponible": True},
                      {"entidad": "switch.ventilacion", "nombre": "Ventilación forzada", "icono": "🌀", "encendida": False, "existe": True, "disponible": True}],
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
    if action == "interruptor":
        x = next((x for x in _HOUSE["interruptores"] if x["entidad"] == body.get("entidad")), None)
        if x is None:
            raise ValueError("Esa entidad no está en la configuración de la casa")
        x["encendida"] = body.get("encendida") is True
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


def gas_days() -> dict[str, float]:
    import random
    rnd = random.Random(11)
    now = datetime.now(config.zone())
    days, d = {}, now.date() - timedelta(days=70)
    while d <= now.date():
        days[d.isoformat()] = rnd.uniform(1.5, 5.5) * 3600 * (min(1.0, now.hour / 20) if d == now.date() else 1)
        d += timedelta(days=1)
    return days


def gas_spend() -> dict:
    """Gasto de gas ficticio: horas de caldera de invierno, más por la mañana y por la noche."""
    from . import gas
    now = datetime.now(config.zone())
    return {**gas.summary(gas_days(), now), "actualizado": now.replace(second=0).isoformat(timespec="seconds"), "error": None}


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


# ---------- Casa completa (/casa): una casa inventada con la forma de Home Assistant ----------

HOGAR_CAMERA = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><rect width="640" height="360" fill="#8EC5FC"/>'
                b'<rect y="230" width="640" height="130" fill="#7B9E6B"/><rect x="60" y="130" width="200" height="150" fill="#F0E3D2"/>'
                b'<circle cx="540" cy="70" r="34" fill="#F5D67B"/></svg>')
HOGAR_KEY = "demo-demo"


def _hogar_rows():
    """(estancia, entidad, nombre, estado, atributos)"""
    white = {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 6500}
    color = {**white, "supported_color_modes": ["color_temp", "xy"]}
    onoff = {"supported_color_modes": ["onoff"]}
    clim = {"hvac_modes": ["auto", "heat"], "preset_modes": ["schedule", "away", "boost", "frost_guard"], "min_temp": 7,
            "max_temp": 30, "target_temp_step": 0.5, "preset_mode": "schedule"}
    media = {"supported_features": 1 | 4 | 16 | 32 | 128 | 256 | 16384}
    temp, hum = {"device_class": "temperature", "unit_of_measurement": "°C"}, {"device_class": "humidity", "unit_of_measurement": "%"}
    return [
        ("Sala de estar", "light.sala", "Sala de estar", "on", {**color, "brightness": 188, "color_temp_kelvin": 2900, "rgb_color": [255, 190, 120], "is_hue_group": True}),
        ("Sala de estar", "light.lampara", "Lámpara", "on", {**color, "brightness": 128, "rgb_color": [255, 170, 90]}),
        ("Sala de estar", "light.libro", "Libro", "off", color),
        ("Sala de estar", "light.mesa", "Mesa", "off", color),
        ("Sala de estar", "scene.sala_relax", "Sala de estar Relax", "unknown", {}),
        ("Sala de estar", "scene.sala_lectura", "Sala de estar Lectura", "unknown", {}),
        ("Sala de estar", "scene.sala_noche", "Sala de estar Luz nocturna", "unknown", {}),
        ("Sala de estar", "climate.sala", "Sala de estar", "auto", {**clim, "current_temperature": 21.4, "temperature": 21, "hvac_action": "heating"}),
        ("Sala de estar", "media_player.sonos", "Sonos Salón", "playing", {**media, "media_title": "Purple Rain", "media_artist": "Prince", "volume_level": 0.3}),
        ("Sala de estar", "media_player.tele", "Tele del salón", "off", {"supported_features": 128 | 256 | 2048, "source_list": ["TV", "HDMI 1"]}),
        ("Sala de estar", "switch.ventilador", "Ventilador", "off", {}),
        ("Sala de estar", "sensor.sala_t", "Temperatura", "21.4", temp), ("Sala de estar", "sensor.sala_h", "Humedad", "48", hum),
        ("Cocina", "light.cocina", "Luz Cocina", "on", {**white, "brightness": 255, "color_temp_kelvin": 4000}),
        ("Cocina", "cover.estor", "Estor", "open", {"supported_features": 15, "current_position": 60, "device_class": "shade"}),
        ("Cocina", "media_player.echo", "Echo Dot Cocina", "idle", media), ("Cocina", "sensor.cocina_t", "Temperatura", "20.9", temp),
        ("Dormitorio", "light.armario", "Luz Armario", "off", onoff),
        ("Dormitorio", "climate.dormitorio", "Dormitorio", "auto", {**clim, "current_temperature": 19.8, "temperature": 19, "hvac_action": "idle"}),
        ("Dormitorio", "sensor.dorm_t", "Temperatura", "19.8", temp), ("Dormitorio", "sensor.dorm_c", "CO₂", "612", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
        ("Cocina", "climate.cocina", "Cocina", "auto", {**clim, "current_temperature": 20.9, "temperature": 20, "hvac_action": "idle"}),
        ("Entrada", "binary_sensor.puerta", "Puerta principal", "off", {"device_class": "door"}),
        ("Entrada", "binary_sensor.entrada_mov", "Movimiento en la entrada", "off", {"device_class": "motion"}),
        ("Dormitorio", "binary_sensor.dorm_ventana", "Ventana", "on", {"device_class": "window"}),
        ("Sala de estar", "binary_sensor.sala_ventana", "Ventana", "off", {"device_class": "window"}),
        ("Baño", "light.bano", "Luz Baño", "off", onoff), ("Baño", "binary_sensor.bano", "Presencia", "off", {"device_class": "occupancy"}),
        ("Entrada", "light.entrada", "Luz Entrada", "off", onoff), ("Entrada", "lock.puerta", "Puerta de casa", "locked", {}),
        ("Entrada", "switch.encendido_aire_acondicionado_switch_0", "Encender aire", "on", {}),
        ("Entrada", "climate.daikin", "Daikin", "off", {"hvac_modes": ["off", "heat", "cool", "heat_cool"], "min_temp": 16, "max_temp": 30, "current_temperature": 21, "temperature": 23, "target_temp_step": 1}),
        ("Terraza", "camera.exterior", "Cámara exterior", "idle", {}), ("Terraza", "light.terraza", "Terraza TV", "off", onoff),
        ("Terraza", "sensor.terraza_t", "Temperatura", "9.6", temp),
        ("Garaje", "lock.tesla_puertas", "Puertas del Tesla", "locked", {}), ("Garaje", "cover.tesla_maletero", "Maletero", "closed", {}),
        ("Cocina", "sensor.echo_bat", "Sensor de la cocina Batería", "12", {"device_class": "battery", "unit_of_measurement": "%"}),
        ("Cocina", "number.echo_brillo", "Echo Dot Brillo de la pantalla", "40", {"min": 0, "max": 100, "step": 5, "unit_of_measurement": "%"}),
        ("Cocina", "select.luz_inicio", "Luz Cocina Al encender", "Como estaba", {"options": ["Como estaba", "Encendida", "Apagada"]}),
        ("Cocina", "switch.echo_no_molestar", "Echo Dot No molestar", "off", {}),
        (None, "automation.puerta", "Avisar si la puerta queda abierta", "off", {"last_triggered": "2026-12-20T21:10:00+00:00"}),
        (None, "button.router", "Reiniciar router", "unknown", {}), (None, "person.pablo", "Pablo", "home", {}), (None, "person.rim", "Rim", "not_home", {}),
        (None, "update.ha", "Home Assistant Core", "on", {"installed_version": "2026.11.2", "latest_version": "2026.12.1", "title": "Home Assistant"}),
        (None, "update.hue", "Hue Bridge", "off", {"installed_version": "1.70", "latest_version": "1.70"}),
        (None, "weather.casa", "Casa", "partlycloudy", {"temperature": 9.4, "humidity": 71}), (None, "todo.compra", "Compra", "3", {}),
        (None, "automation.luces_noche", "Luces al anochecer", "on", {"last_triggered": "2026-12-21T17:02:00+00:00"}), (None, "sensor.luz_pvpc", "Precio de la luz", "0.142", {"unit_of_measurement": "€/kWh"}),
    ]


def hogar_load(h) -> None:
    stamp = datetime.now(timezone.utc).isoformat()
    rows = _hogar_rows()
    h.set_registry({"areas": {r[0]: r[0] for r in rows if r[0]},
                    "entidades": {r[1]: {"area": r[0], "oculta": False, "ajuste": False} for r in rows}})
    h.load([{"entity_id": e, "state": s, "attributes": {"friendly_name": n, **a}, "last_changed": stamp} for _, e, n, s, a in rows])


def hogar_command(h, domain: str, service: str, data: dict) -> None:
    """Las órdenes cambian la casa inventada, para probar la interfaz."""
    ids = data["entity_id"] if isinstance(data["entity_id"], list) else [data["entity_id"]]
    for e in ids:
        st = json.loads(json.dumps(h.states[e]))
        a = st["attributes"]
        if service in ("turn_on", "turn_off"):
            st["state"] = "on" if service == "turn_on" else "off"
            if domain == "light" and service == "turn_on" and a["supported_color_modes"] != ["onoff"]:
                a["brightness"] = round(data["brightness_pct"] * 2.55) if "brightness_pct" in data else a.get("brightness", 200)
                a.update({k: data[k] for k in ("color_temp_kelvin", "rgb_color") if k in data})
        elif domain == "cover":
            pos = {"open_cover": 100, "close_cover": 0}.get(service, data.get("position", a.get("current_position")))
            a["current_position"], st["state"] = pos, "open" if pos else "closed"
        elif service == "set_temperature":
            a["temperature"] = data["temperature"]
        elif service == "set_hvac_mode":
            st["state"] = data["hvac_mode"]
        elif service == "set_preset_mode":
            a["preset_mode"] = data["preset_mode"]
        elif service == "media_play_pause":
            st["state"] = "paused" if st["state"] == "playing" else "playing"
        elif service == "volume_set":
            a["volume_level"] = data["volume_level"]
        elif service == "set_value":
            st["state"] = str(data["value"])
        elif service == "select_option":
            st["state"] = data["option"]
        elif service == "select_source":
            a["source"] = data["source"]
        h.changed({"entity_id": e, "new_state": st})


def hogar_history(st: dict, start: datetime, end: datetime) -> list[dict]:
    try:
        base = float(st["state"])
    except ValueError:
        return [{"state": st["state"], "last_changed": start.isoformat()}]
    return [{"state": str(round(base * (1 + 0.06 * math.sin(i / 48 * math.pi)), 2)), "last_changed": (start + timedelta(minutes=15 * i)).isoformat()}
            for i in range(96)]


async def hogar_statistics(ids: list[str], start: datetime, end: datetime, step: str) -> dict[str, list[dict]]:
    """Estadísticas inventadas con la forma de Home Assistant: la casa con picos de comida y cena; el coche, de madrugada."""
    now, size = datetime.now(timezone.utc), {"5minute": 300, "hour": 3600, "day": 86400}[step]
    out: dict[str, list[dict]] = {}
    for n, e in enumerate(ids):
        rows, t = [], start.astimezone(timezone.utc)
        car = "v2c" in e
        while t < min(end.astimezone(timezone.utc), now):
            h = t.astimezone(config.zone())
            hour, wave = h.hour + h.minute / 60, 0.5 + 0.5 * math.sin(t.timestamp() / 1100 + n) * math.cos(t.timestamp() / 3700)
            if car:
                kw = 7.0 if 2 <= hour < 4.5 and h.day % 2 else 0.0
                kw = 0.73 if step == "day" else kw
            else:
                kw = 0.25 + 0.15 * wave + (1.1 + wave * 0.6) * math.exp(-((hour - 14) ** 2) / 2) + (1.4 + wave * 0.5) * math.exp(-((hour - 21) ** 2) / 3)
                kw = 0.62 if step == "day" else kw
            row = {"start": t.timestamp() * 1000, "end": (t.timestamp() + size) * 1000}
            row.update({"change": kw * size / 3600} if "energ" in e else {"mean": kw * 1000 * 0.4})
            rows.append(row)
            t += timedelta(seconds=size)
        out[e] = rows
    return out


def hogar_prices(first, last) -> dict[datetime, float]:
    return {datetime.combine(first + timedelta(days=d), datetime.min.time()).replace(hour=h): 0.11 + 0.05 * math.sin((h - 5) / 24 * 2 * math.pi)
            for d in range((last - first).days + 1) for h in range(24)}


def hogar_heating(st: dict, since: datetime, now: datetime) -> list[dict]:
    a, rows, t = st["attributes"], [], since - timedelta(hours=1)
    k, target = len(st["entity_id"]) % 3, a["temperature"]
    while t <= now:
        h = t.hour + t.minute / 60
        sp = target if 7 + k / 4 <= h < 23 else target - 2
        on = any(x + k * 0.15 <= h < x + 0.8 + k * 0.3 for x in (7, 13.5, 19.5))
        rows.append({"state": "auto", "last_updated": t.astimezone(timezone.utc).isoformat(),
                     "attributes": {"temperature": sp, "hvac_action": "heating" if on else "idle",
                                    "current_temperature": round(a["current_temperature"] + 0.7 * math.sin((h - 9 - k) / 24 * 2 * math.pi) + (0.3 if on else 0), 1),
                                    "heating_power_request": (30 if h % 1 < 0.6 else 60) if on else 0}})
        t += timedelta(minutes=5)
    return rows


def hogar_detections(ids: list[str], since: datetime, now: datetime) -> dict[str, list[dict]]:
    out = {}
    for n, e in enumerate(ids):
        on, off = ("unlocked", "locked") if e.startswith("lock.") else ("on", "off")
        rows = [{"entity_id": e, "state": off, "last_changed": since.isoformat()}]
        for i in range(1, 5):
            t = since + (now - since) * (i / 5) + timedelta(minutes=17 * n)
            rows += [{"state": on, "last_changed": t.isoformat()}, {"state": off, "last_changed": (t + timedelta(minutes=2)).isoformat()}]
        out[e] = [r for r in rows if r["last_changed"] <= now.isoformat()]
    return out


def photos() -> dict[str, bytes]:
    """Fotos del bloqueo de mentira: dos paisajes dibujados, uno apaisado y otro vertical."""
    import io

    from PIL import Image, ImageDraw

    def scene(w: int, h: int, top: tuple, low: tuple, hills: list[tuple], sun: tuple) -> bytes:
        img = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(img)
        for y in range(h):
            t = min(1, y / (h * .7))
            d.line((0, y, w, y), fill=tuple(round(a + (b - a) * t) for a, b in zip(top, low)))
        r = min(w, h) * .09
        d.ellipse((w * .68 - r, h * .36 - r, w * .68 + r, h * .36 + r), fill=sun)
        for i, color in enumerate(hills):
            base, k = h * (.55 + .13 * i), 2.1 + i
            line = [(x, base + h * .07 * math.sin(x / w * k * 3 + i * 1.7) + h * .025 * math.sin(x / w * k * 9 + i))
                    for x in range(0, w + 8, 8)]
            d.polygon([(0, h), *line, (w, h)], fill=color)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=88)
        return out.getvalue()

    return {"demo-apaisada": scene(1440, 960, (58, 96, 150), (247, 196, 150), [(134, 120, 150), (88, 88, 120), (46, 56, 78)], (255, 236, 200)),
            "demo-vertical": scene(960, 1280, (120, 180, 210), (240, 232, 205), [(130, 165, 140), (84, 128, 98), (44, 84, 66)], (255, 250, 230))}
