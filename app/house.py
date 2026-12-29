"""La casa: calefacción (Netatmo), aire acondicionado (Daikin), temperaturas de las estancias, la luz y la ventilación
de la cocina y la música del Echo.

Cada estancia (termostato, válvula o sensor) lleva además su historial de ayer y hoy (`history_summary`): la gráfica
del día con la consigna y cuándo ha calentado, la comparación con ayer y el rango de las últimas 24 h.

Es la única parte del panel que da órdenes a Home Assistant. Para que la tablet no pueda hacer cualquier cosa:
- solo se aceptan las entidades que están en config.yaml (sección «casa»);
- solo estas órdenes: consigna, preset y modo de un climate.*, y la «Pausa» de cada habitación (modo off, o la
  consigna al mínimo en las válvulas de Netatmo, que no tienen off; reanudar es volver al programa, modo auto), encender o cortar la corriente de un aire (su
  interruptor «corriente» de config.yaml), encender o apagar los «interruptores» de config.yaml (la luz de la cocina
  y la ventilación forzada), y reproducir, pausar, saltar y volumen del Echo;
- la consigna se ajusta a los límites y al paso que da la propia entidad, y los modos y presets tienen que estar
  tanto en config.yaml como en la entidad.
"""
from __future__ import annotations

import bisect
import hashlib
import re
import unicodedata
from datetime import datetime, time, timedelta, timezone
from statistics import fmean
from zoneinfo import ZoneInfo

from . import config

MODE_NAMES = {"off": "Apagado", "heat": "Calor", "cool": "Frío", "heat_cool": "Auto", "auto": "Auto",
              "fan_only": "Ventilador", "dry": "Seco"}
PRESET_NAMES = {"schedule": "Programa", "away": "Fuera", "boost": "Boost", "frost_guard": "Antihielo", "manual": "Manual",
                "none": "Normal", "comfort": "Confort", "eco": "Eco", "home": "Casa", "sleep": "Noche"}
# Modos de la calefacción que se pueden elegir desde la tablet. Netatmo: auto = el programa, off = esa habitación
# apagada (la «Pausa» de cada habitación), heat = consigna manual (la pone la propia consigna).
HEAT_MODES = ["auto", "off"]
# Icono de cada estancia si config.yaml no pone «icono»: por la primera palabra que aparezca en el nombre
ICONS = [("salón", "🛋️"), ("salon", "🛋️"), ("sala", "🛋️"), ("dormitorio", "🛏️"), ("matrimonio", "🛏️"), ("habitación", "🛏️"),
         ("niñ", "🧸"), ("diego", "🧸"), ("h. ", "🧸"), ("despacho", "💡"), ("estudio", "💡"), ("cocina", "🍲"),
         ("baño", "🛁"), ("aseo", "🛁"), ("entrada", "🧥"), ("recibidor", "🧥"), ("pasillo", "🚪"),
         ("terraza", "🪴"), ("jardín", "🪴"), ("jardin", "🪴"), ("exterior", "🌳"), ("garaje", "🚗")]
# Estancias de fuera (por el nombre, o «exterior: true» en config.yaml): en «Temperaturas» van aparte, con su escala
OUTDOOR = ("terraza", "jardin", "jardín", "exterior", "balcon", "balcón", "patio", "fuera", "calle")
MUSIC_ACTIONS = {"play_pause": "media_play_pause", "next": "media_next_track", "previous": "media_previous_track"}


def cfg() -> dict:
    return config.load().get("casa") or {}


def _modes(values) -> list[str]:
    # YAML lee «off» sin comillas como False: se vuelve a «off»
    return [("off" if v is False else "on" if v is True else str(v)) for v in values]


def _named(items) -> list[dict]:
    """Admite «- climate.x» o «- {entidad: climate.x, nombre: X, corriente: switch.y, icono: 🛏️, humedad: sensor.z}»."""
    out = []
    for it in items or []:
        out.append({"entidad": it, "nombre": None, "corriente": None, "icono": None, "humedad": None} if isinstance(it, str)
                   else {"entidad": it["entidad"], "nombre": it.get("nombre"), "corriente": it.get("corriente"),
                         "icono": it.get("icono"), "humedad": it.get("humedad")})
    return out


def icon_for(name: str | None, icon: str | None = None) -> str:
    if icon:
        return str(icon)
    low = f"{(name or '').lower()} "
    return next((i for key, i in ICONS if key in low), "🌡️")


def _thermostat() -> dict | None:
    heat = cfg().get("calefaccion") or {}
    if not heat.get("termostato"):
        return None
    return {"entidad": heat["termostato"], "nombre": heat.get("nombre_termostato"), "corriente": None,
            "icono": heat.get("icono_termostato"), "humedad": heat.get("humedad_termostato")}


def rooms() -> list[dict]:
    """Las estancias en el orden de la vista: termostato, válvulas y sensores de temperatura."""
    heat = cfg().get("calefaccion") or {}
    t = _thermostat()
    return ([t] if t else []) + valves() + _named(cfg().get("temperaturas"))


# Válvulas que Home Assistant tiene de Netatmo, para «valvulas: auto» (las pone sources.house en cada lectura)
_discovered: list[dict] = []


def wants_discovery() -> bool:
    v = (cfg().get("calefaccion") or {}).get("valvulas")
    return v == "auto" or (isinstance(v, list) and "auto" in v)


def is_netatmo_room(st: dict) -> bool:
    """Un climate.* de habitación de Netatmo: sus presets propios (programa y antihielo)."""
    presets = (st.get("attributes") or {}).get("preset_modes") or []
    return st.get("entity_id", "").startswith("climate.") and "schedule" in presets and "frost_guard" in presets


def discover(all_states: list[dict]) -> None:
    """Con «valvulas: auto», las habitaciones de Netatmo que hay en HA, con el nombre que tienen allí.
    Fuera quedan el termostato, los aires y las válvulas que ya estén escritas a mano."""
    global _discovered
    c = cfg()
    taken = {(c.get("calefaccion") or {}).get("termostato")}
    taken |= {a["entidad"] for a in _named((c.get("aire") or {}).get("equipos"))}
    found = [st for st in all_states if is_netatmo_room(st) and st["entity_id"] not in taken]
    found.sort(key=lambda st: str((st.get("attributes") or {}).get("friendly_name") or st["entity_id"]).lower())
    _discovered = [{"entidad": st["entity_id"], "nombre": None, "corriente": None, "icono": None, "humedad": None}
                   for st in found]


def valves() -> list[dict]:
    """Las válvulas de config.yaml. «auto» (solo o como un elemento más de la lista) añade las que haya descubierto
    `discover`; las escritas a mano van primero y mandan (nombre, icono, humedad)."""
    v = (cfg().get("calefaccion") or {}).get("valvulas")
    items = [v] if v == "auto" else list(v or [])
    manual = _named([x for x in items if x != "auto"])
    if "auto" not in items:
        return manual
    known = {x["entidad"] for x in manual}
    return manual + [x for x in _discovered if x["entidad"] not in known]


def heating_entities() -> set[str]:
    return {r["entidad"] for r in rooms() if r["entidad"].startswith("climate.")}


def _heat_modes() -> list[str]:
    return _modes((cfg().get("calefaccion") or {}).get("modos") or HEAT_MODES)


def power_switches() -> dict[str, str]:
    """{climate del aire: su interruptor de corriente} (el Daikin suele estar sin corriente)."""
    return {a["entidad"]: a["corriente"] for a in _named((cfg().get("aire") or {}).get("equipos"))
            if isinstance(a.get("corriente"), str) and a["corriente"].startswith("switch.")}


SWITCH_DOMAINS = ("light", "switch", "fan", "input_boolean")


def switches() -> list[dict]:
    """Lo que solo se enciende y se apaga (casa → interruptores): la luz de la cocina, la ventilación forzada…"""
    return [x for x in _named(cfg().get("interruptores"))
            if isinstance(x["entidad"], str) and x["entidad"].split(".")[0] in SWITCH_DOMAINS]


def switch_entities() -> set[str]:
    return {x["entidad"] for x in switches()}


def _switch(x: dict, st: dict | None) -> dict:
    """Si HA no la conoce sale igual, con «existe: false»: así se ve que el nombre de config.yaml está mal."""
    is_light = x["entidad"].startswith("light.")
    return {"entidad": x["entidad"], "nombre": x["nombre"] or (st or {}).get("attributes", {}).get("friendly_name") or x["entidad"],
            "icono": str(x["icono"] or ("💡" if is_light else "🌀" if x["entidad"].startswith("fan.") else "🔌")),
            "encendida": bool(st) and st.get("state") == "on", "existe": bool(st),
            "disponible": bool(st) and st.get("state") in ("on", "off")}


def entities() -> list[str]:
    c = cfg()
    heat = c.get("calefaccion") or {}
    ids = []
    if heat.get("termostato"):
        ids.append(heat["termostato"])
    ids += [v["entidad"] for v in valves()]
    ids += [a["entidad"] for a in _named((c.get("aire") or {}).get("equipos"))]
    ids += list(power_switches().values())
    ids += [x["entidad"] for x in switches()]
    ids += [t["entidad"] for t in _named(c.get("temperaturas"))]
    ids += [r["humedad"] for r in rooms() if isinstance(r.get("humedad"), str) and r["humedad"].startswith("sensor.")]
    if (c.get("musica") or {}).get("entidad"):
        ids.append(c["musica"]["entidad"])
    return ids


def climate_entities() -> set[str]:
    return {e for e in entities() if e.startswith("climate.")}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _climate(st: dict | None, name: str | None, allowed_modes=None, allowed_presets=None) -> dict | None:
    if not st:
        return None
    a = st.get("attributes", {})
    modes = [m for m in a.get("hvac_modes", []) if allowed_modes is None or m in allowed_modes]
    presets = [p for p in a.get("preset_modes") or [] if allowed_presets is None or p in allowed_presets]
    return {
        "entidad": st["entity_id"],
        "nombre": name or a.get("friendly_name"),
        "disponible": st.get("state") not in ("unavailable", "unknown"),
        "modo": st.get("state"),
        "accion": a.get("hvac_action"),  # heating / idle / cooling / off
        "actual": _num(a.get("current_temperature")),
        "consigna": _num(a.get("temperature")),
        "min": _num(a.get("min_temp")), "max": _num(a.get("max_temp")), "paso": _num(a.get("target_temp_step")) or 0.5,
        "preset": a.get("preset_mode"),
        "preset_nombre": (allowed_presets or {}).get(a.get("preset_mode")) or PRESET_NAMES.get(a.get("preset_mode"), a.get("preset_mode")),
        "modos": [{"id": m, "nombre": MODE_NAMES.get(m, m)} for m in modes],
        "presets": [{"id": p, "nombre": (allowed_presets or {}).get(p) or PRESET_NAMES.get(p, p)} for p in presets],
    }


def _extras(x: dict, name: str | None, states: dict[str, dict | None]) -> dict:
    hum = states.get(x["humedad"]) if x.get("humedad") else None
    return {"icono": icon_for(name, x.get("icono")), "humedad": _num(hum.get("state")) if hum else None}


def _pause_info(st: dict, heat_modes: list[str]) -> dict:
    """La «Pausa» de una habitación. Con modo off (el termostato de Netatmo lo tiene), off; las válvulas de Netatmo no
    lo tienen en HA, así que su pausa es la consigna al mínimo (7 °C, en manual). Reanudar: volver al programa."""
    a = st.get("attributes", {})
    hvac = a.get("hvac_modes") or []
    lo = _num(a.get("min_temp"))
    off = "off" in hvac and "off" in heat_modes
    can_resume = "auto" in hvac and "auto" in heat_modes
    sp = _num(a.get("temperature"))
    at_min = (lo is not None and sp is not None and sp <= lo + 0.01
              and (st.get("state") == "heat" or a.get("preset_mode") == "manual"))
    return {"pausable": can_resume and (off or lo is not None), "en_pausa": st.get("state") == "off" or at_min}


def room_key(name: str | None) -> str:
    """El nombre de una estancia sin tildes ni palabras de relleno: «Habitación entrada» y «H. Entrada» son la misma."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", s).split() if w not in ("habitacion", "hab", "h", "cuarto", "de", "del", "la", "el")]
    return " ".join(words)


def is_outdoor(name: str | None) -> bool:
    low = (name or "").lower()
    return any(w in low for w in OUTDOOR)


def build(states: dict[str, dict | None]) -> dict:
    """Lo que pinta la vista Casa a partir de los estados de Home Assistant."""
    c = cfg()
    heat = c.get("calefaccion") or {}
    presets = heat.get("presets") or {"schedule": "Programa", "away": "Fuera", "boost": "Boost", "frost_guard": "Antihielo"}
    out: dict = {}
    heat_modes = _heat_modes()

    def room(x: dict) -> dict | None:
        st = states.get(x["entidad"])
        v = _climate(st, x["nombre"], allowed_modes=heat_modes, allowed_presets=presets)
        return v and {**v, **_extras(x, v["nombre"], states), **_pause_info(st, heat_modes)}

    t = _thermostat()
    if t:
        out["calefaccion"] = {
            "nombre": heat.get("nombre", "Calefacción"),
            "termostato": room(t),
            "valvulas": [v for v in (room(x) for x in valves()) if v],
        }
    aire = c.get("aire") or {}
    if aire.get("equipos"):
        modes = _modes(aire.get("modos") or ["off", "heat", "cool", "heat_cool"])
        out["aire"] = []
        for x in _named(aire["equipos"]):
            v = _climate(states.get(x["entidad"]), x["nombre"], allowed_modes=modes, allowed_presets={})
            sw = power_switches().get(x["entidad"])
            if v is None and sw:  # sin corriente el aire ni siquiera responde: se enseña igual, para poder encenderlo
                v = {"entidad": x["entidad"], "nombre": x["nombre"] or x["entidad"], "disponible": False, "modo": None,
                     "accion": None, "actual": None, "consigna": None, "min": None, "max": None, "paso": 0.5,
                     "preset": None, "modos": [], "presets": []}
            if v is None:
                continue
            if sw:
                st = states.get(sw)
                v["corriente"] = {"entidad": sw, "encendida": bool(st) and st.get("state") == "on",
                                  "disponible": bool(st) and st.get("state") not in ("unavailable", "unknown")}
            out["aire"].append(v)
    # Un sensor de una estancia que ya tiene válvula (mismo nombre, o «valvula:» en config.yaml) no se repite en la
    # lista de temperaturas: se marca con la válvula a la que pertenece
    heated = [out["calefaccion"]["termostato"], *out["calefaccion"]["valvulas"]] if out.get("calefaccion") else []
    by_key = {room_key(v["nombre"]): v["entidad"] for v in heated if v}
    temps = []
    for t, raw in zip(_named(c.get("temperaturas")), c.get("temperaturas") or []):
        st = states.get(t["entidad"])
        if st:
            name = t["nombre"] or st["attributes"].get("friendly_name")
            linked = (raw.get("valvula") if isinstance(raw, dict) else None) or by_key.get(room_key(name))
            outdoor = raw.get("exterior") if isinstance(raw, dict) and "exterior" in raw else is_outdoor(name)
            temps.append({"entidad": t["entidad"], "nombre": name, "temp": _num(st.get("state")), **_extras(t, name, states),
                          "valvula": linked, "exterior": bool(outdoor)})
    if temps:
        out["temperaturas"] = temps
    if switches():
        out["interruptores"] = [_switch(x, states.get(x["entidad"])) for x in switches()]
    music = music_view(states.get(music_entity()) if music_entity() else None)
    if music:
        out["musica"] = music
    return out


def music_entity() -> str | None:
    return (cfg().get("musica") or {}).get("entidad")


def music_view(st: dict | None) -> dict | None:
    """El Echo de la cocina: en Casa y en «Sonando ahora» (Hoy y el bloqueo). «caratula» es una clave opaca de la
    imagen de lo que suena (la dirección de HA lleva un token: no sale del servidor) o None si no hay."""
    if not st:
        return None
    a = st.get("attributes", {})
    pic = a.get("entity_picture")
    return {
        "nombre": (cfg().get("musica") or {}).get("nombre") or a.get("friendly_name"),
        "estado": st.get("state"),  # playing / paused / idle / unavailable
        "titulo": a.get("media_title"), "artista": a.get("media_artist"), "album": a.get("media_album_name"),
        "volumen": _num(a.get("volume_level")),
        "caratula": hashlib.sha1(pic.encode()).hexdigest()[:12] if isinstance(pic, str) and pic else None,
    }


def picture_url(st: dict | None, ha_base: str) -> str | None:
    """Dirección de la carátula: la de HA («/api/media_player_proxy/…», relativa) o una absoluta de la integración."""
    pic = (st or {}).get("attributes", {}).get("entity_picture")
    if not isinstance(pic, str) or not pic:
        return None
    if pic.startswith("/"):
        return ha_base.rstrip("/") + pic
    return pic if pic.startswith(("http://", "https://")) else None


def _round_step(value: float, step: float) -> float:
    return round(round(value / step) * step, 2)


def command(action: str, body: dict, states: dict[str, dict | None]) -> tuple[str, str, dict]:
    """Valida una orden de la tablet y la traduce a (dominio, servicio, datos) de Home Assistant.
    `states`: estado actual de la entidad afectada, para comprobar límites, modos y presets."""
    c = cfg()
    if action == "musica":
        entity = (c.get("musica") or {}).get("entidad")
        if not entity:
            raise ValueError("No hay altavoz configurado")
        what = body.get("accion")
        if what in MUSIC_ACTIONS:
            return "media_player", MUSIC_ACTIONS[what], {"entity_id": entity}
        if what == "volumen":
            level = _num(body.get("nivel"))
            if level is None:
                raise ValueError("Falta «nivel» (0 a 1)")
            return "media_player", "volume_set", {"entity_id": entity, "volume_level": round(min(1.0, max(0.0, level)), 2)}
        raise ValueError("Orden de música desconocida")

    entity = body.get("entidad")
    if action == "interruptor":
        if entity not in switch_entities():
            raise ValueError("Esa entidad no está en la configuración de la casa")
        if not isinstance(body.get("encendida"), bool):
            raise ValueError("Falta «encendida» (true o false)")
        if (states.get(entity) or {}).get("state") not in ("on", "off"):
            raise ValueError("No responde en Home Assistant ahora")
        return entity.split(".")[0], "turn_on" if body["encendida"] else "turn_off", {"entity_id": entity}

    if entity not in climate_entities():
        raise ValueError("Esa entidad no está en la configuración de la casa")
    st = states.get(entity)

    if action == "corriente":
        sw = power_switches().get(entity)
        if not sw:
            raise ValueError("Ese aire no tiene interruptor de corriente en config.yaml")
        if body.get("encendida") is True:
            return "switch", "turn_on", {"entity_id": sw}
        # Cortar la corriente con el aire en marcha no le sienta bien al compresor: solo si se confirma
        running = st and st.get("state") not in ("off", "unavailable", "unknown", None)
        if running and body.get("forzar") is not True:
            raise ValueError("El aire está en marcha: apágalo antes de cortar la corriente")
        return "switch", "turn_off", {"entity_id": sw}

    if not st or st.get("state") in ("unavailable", "unknown"):
        raise ValueError("El equipo no está disponible ahora")
    a = st.get("attributes", {})

    if action == "consigna":
        value = _num(body.get("grados"))
        if value is None:
            raise ValueError("Falta «grados»")
        lo, hi = _num(a.get("min_temp")) or 7, _num(a.get("max_temp")) or 30
        value = _round_step(min(hi, max(lo, value)), _num(a.get("target_temp_step")) or 0.5)
        return "climate", "set_temperature", {"entity_id": entity, "temperature": value}

    if action == "preset":
        preset = body.get("preset")
        heat = c.get("calefaccion") or {}
        allowed = set((heat.get("presets") or {"schedule": 1, "away": 1, "boost": 1, "frost_guard": 1}).keys())
        if preset not in allowed or preset not in (a.get("preset_modes") or []):
            raise ValueError("Ese modo no está permitido")
        return "climate", "set_preset_mode", {"entity_id": entity, "preset_mode": preset}

    if action == "pausa":
        if entity not in heating_entities():
            raise ValueError("Solo la calefacción tiene pausa")
        info = _pause_info(st, _heat_modes())
        if not info["pausable"]:
            raise ValueError("Esa habitación no se puede pausar")
        if body.get("pausar") is not True:
            return "climate", "set_hvac_mode", {"entity_id": entity, "hvac_mode": "auto"}
        if "off" in (a.get("hvac_modes") or []) and "off" in _heat_modes():
            return "climate", "set_hvac_mode", {"entity_id": entity, "hvac_mode": "off"}
        return "climate", "set_temperature", {"entity_id": entity, "temperature": _num(a.get("min_temp"))}

    if action == "modo":
        mode = body.get("modo")
        allowed = set(_heat_modes() if entity in heating_entities()
                      else _modes((c.get("aire") or {}).get("modos") or ["off", "heat", "cool", "heat_cool"]))
        if mode not in allowed or mode not in (a.get("hvac_modes") or []):
            raise ValueError("Ese modo no está permitido")
        return "climate", "set_hvac_mode", {"entity_id": entity, "hvac_mode": mode}

    raise ValueError("Orden desconocida")


# ---------- Historial de cada estancia ----------

STEP_MIN = 10  # la gráfica, de 10 en 10 minutos


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


GAP_MAX = timedelta(hours=1)  # un corte más corto (Netatmo se queda «unavailable» a ratos) no rompe la gráfica


def _points(rows: list[dict], is_climate: bool) -> list[tuple[datetime, float | None, float | None, float]]:
    """(momento, temperatura, consigna, potencia de calefacción 0-1) de cada cambio. Cada valor vale hasta el siguiente.

    Huecos: un estado sin temperatura o sin consigna (el atributo no viene) sigue con el último valor; un corte
    («unavailable») de menos de una hora no cuenta, y vale lo de antes. La consigna solo falta de verdad con la
    habitación apagada (modo off)."""
    raw = []
    for r in rows:
        try:
            # last_updated: cuándo cambió algo, también un atributo (la temperatura de una válvula lo es; su estado,
            # «auto», casi nunca cambia y last_changed se queda quieto). Con minimal_response solo viene last_changed.
            when = _utc(r.get("last_updated") or r.get("last_changed"))
        except (TypeError, ValueError, AttributeError):
            continue
        st = r.get("state")
        if st in ("unavailable", "unknown", None):
            raw.append((when, None, None, 0.0, True))
        elif is_climate:
            a = r.get("attributes") or {}
            power = _num(a.get("heating_power_request"))
            heating = a.get("hvac_action") == "heating"
            # Netatmo da cuánto abre cada válvula (0-100); si no, calentar cuenta entero
            level = (min(100.0, max(0.0, power)) / 100 if power is not None else 1.0) if heating else 0.0
            if heating and power == 0:
                level = 1.0
            sp = None if st == "off" else _num(a.get("temperature"))
            raw.append((when, _num(a.get("current_temperature")), sp, level, False, st != "off"))
        else:
            temp = _num(st)
            raw.append((when, temp, None, 0.0, temp is None))
    raw.sort(key=lambda p: p[0])
    # Cortes cortos: fuera, para que siga valiendo el estado anterior
    keep, i = [], 0
    while i < len(raw):
        if not raw[i][4]:
            keep.append(raw[i])
            i += 1
            continue
        j = i
        while j < len(raw) and raw[j][4]:
            j += 1
        # el tramo sin conexión [i, j): fuera si hay datos antes y después y dura menos de GAP_MAX
        if not (keep and j < len(raw) and raw[j][0] - raw[i][0] < GAP_MAX):
            keep.extend(raw[i:j])
        i = j
    out, temp, sp = [], None, None
    for p in keep:
        if p[4]:
            out.append((p[0], None, None, 0.0))
            temp = sp = None
            continue
        temp = p[1] if p[1] is not None else temp
        if is_climate:
            sp = p[2] if p[2] is not None or not p[5] else sp
        out.append((p[0], temp, sp if is_climate else None, p[3]))
    return out


def _at(points, times: list[datetime], t: datetime):
    i = bisect.bisect_right(times, t) - 1
    return points[i] if i >= 0 else None


def _heat_share(points, times, start: datetime, end: datetime) -> float:
    """Fracción de [start, end) calentando, ponderada por lo que abre la válvula."""
    total = 0.0
    i = max(0, bisect.bisect_right(times, start) - 1)
    while i < len(points) and points[i][0] < end:
        a = max(start, points[i][0])
        b = min(end, points[i + 1][0]) if i + 1 < len(points) else end
        if b > a:
            total += points[i][3] * (b - a).total_seconds()
        i += 1
    return round(total / (end - start).total_seconds(), 2)


def _midnight(day, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(0), zone).astimezone(timezone.utc)


def history_summary(rows: list[dict], now: datetime, zone: ZoneInfo, is_climate: bool) -> dict | None:
    """De los estados de ayer y hoy de una estancia, lo que pinta la vista Casa:
    - serie: hoy de 10 en 10 min desde las 00:00 hasta ahora, [temperatura, consigna, calefacción 0-1];
    - minutos_dia (1440, o 1380/1500 el día del cambio de hora) y ahora (minutos desde las 00:00);
    - ayer: la temperatura de todo ayer, de 10 en 10 min (la línea tenue de la gráfica), y minutos_ayer;
    - vs_ayer: diferencia con ayer a esta misma hora y de media entre las 00:00 y esta hora;
    - rango: mínimo, máximo y cuartiles de las últimas 24 h (la barra de «Temperaturas»)."""
    points = _points(rows, is_climate)
    if not any(p[1] is not None for p in points):
        return None
    times = [p[0] for p in points]
    now_utc = now.astimezone(timezone.utc)
    local = now.astimezone(zone)
    today = _midnight(local.date(), zone)
    yesterday = _midnight(local.date() - timedelta(days=1), zone)
    tomorrow = _midnight(local.date() + timedelta(days=1), zone)
    step = timedelta(minutes=STEP_MIN)

    def samples(start: datetime, end: datetime) -> list[list]:
        out, t = [], start
        while t <= end:
            p = _at(points, times, t)
            temp = p[1] if p else None
            sp = p[2] if p else None
            out.append([temp, sp, _heat_share(points, times, t, min(t + step, end)) if is_climate and t < end else 0.0])
            t += step
        return out

    serie = samples(today, now_utc)
    ayer_dia = [None if s[0] is None else round(s[0], 2) for s in samples(yesterday, today)]
    same_time_yesterday = datetime.combine(local.date() - timedelta(days=1), local.time(), zone).astimezone(timezone.utc)
    ayer = [s[0] for s in samples(yesterday, same_time_yesterday) if s[0] is not None]
    hoy = [s[0] for s in serie if s[0] is not None]
    cur = next((p[1] for p in reversed(points) if p[0] <= now_utc), None)
    then = _at(points, times, same_time_yesterday)
    vs = None
    if cur is not None and then and then[1] is not None:
        vs = {"hora": round(cur - then[1], 1), "media": round(fmean(hoy) - fmean(ayer), 1) if hoy and ayer else None}
    last24 = sorted(s[0] for s in samples(now_utc - timedelta(hours=24), now_utc) if s[0] is not None)
    rango = None
    if last24:
        q = lambda f: last24[min(len(last24) - 1, int(f * len(last24)))]  # noqa: E731
        rango = {"min": last24[0], "max": last24[-1], "p25": q(0.25), "p75": q(0.75), "media": round(fmean(last24), 1)}
    return {"serie": [[None if v is None else round(v, 2) for v in s[:2]] + [s[2]] for s in serie],
            "paso": STEP_MIN, "minutos_dia": round((tomorrow - today).total_seconds() / 60),
            "ahora": round((now_utc - today).total_seconds() / 60), "vs_ayer": vs, "rango": rango,
            "ayer": ayer_dia, "minutos_ayer": round((today - yesterday).total_seconds() / 60)}
