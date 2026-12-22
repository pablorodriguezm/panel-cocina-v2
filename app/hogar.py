"""Casa completa (/casa): todo Home Assistant por estancias, para no tener que abrir su interfaz (docs/CASA-COMPLETA.md).

Es una segunda versión del panel, pensada para el móvil, en el mismo contenedor. Se diferencia de la vista «Casa» del
panel de cocina (app/house.py) en que descubre sola las estancias y los dispositivos, y por eso pide clave:

- Los estados, las estancias y los cambios al momento vienen por el websocket de Home Assistant; las órdenes, por su
  API. El móvil nunca habla con Home Assistant ni recibe su token.
- `catalog` decide qué se enseña: fuera los ajustes y diagnósticos, lo oculto en HA, las entidades repetidas y lo que
  ya lleva otra parte del panel (el cargador, los Bosch). Todo lo demás se puede consultar, sin tocar, en «Todo».
- `command` valida cada orden: solo entidades del catálogo que no sean de «solo ver», y solo lo que saben hacer.
  Las cerraduras, las alarmas, el garaje y los coches son de solo ver, y config.yaml no puede cambiarlo.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, consumption, house

log = logging.getLogger("hogar")

DATA_DIR = Path(os.environ.get("PANEL_DATA", "/data"))
STORE_PATH = DATA_DIR / "hogar.json"
KEY_PATH = DATA_DIR / "hogar-clave.bin"

# ---------- Qué se enseña ----------

# Ajustes de los aparatos que en HA son un interruptor o una luz más. Con el registro de entidades casi todos se
# reconocen por su categoría («configuración» o «diagnóstico»); esto cubre los que no la llevan.
JUNK = re.compile(
    r"_dnd$|do_not_disturb|no_molestar|repeat_switch|shuffle_switch|amazon_kids|ascending_alarm|bluetooth|indicador_led"
    r"|_habilitar_|crossfade|loudness|desagrupar|reproduccion_automatica|bloqueo_infantil|bloqueo_con_un_toque|overtemp"
    r"|_polling$|this_device|air_quality_monitor$|evse_|^switch\.(horno|lavadora|lavavajillas)_")
# El pestillo del cable del Tesla no va en las estancias: sale como una cerradura abierta cada vez que se enchufa
NOT_USED = {"lock.tesla_model_y_charge_port_latch"}
# Lo que está en HA pero no es de esta casa: no sale en ningún sitio, ni en «Todo», y con cada uno se va su aparato entero
# (ver `away`). Son el Volvo y lo de Galicia: los aires de Salón y H. Diego y la cámara del garaje.
AWAY = {"climate.salon_room_temperature", "climate.h_diego_room_temperature"}
AWAY_NAMES = re.compile(r"\.volvo_|_ex30_")
AWAY_CAMERAS = re.compile(r"garaje|garage", re.I)
HOUSE_AIR = "climate.daikinap69395_room_temperature"  # de los Daikin, solo este es de casa
# De solo ver: los coches y lo que deja la casa sin red o sin copias si se apaga sin querer
VIEW_ONLY = re.compile(r"\.tesla_|\.volvo_|^switch\.(nas|pi_hole)(_|$)")
VIEW_ONLY_DOMAINS = {"lock", "alarm_control_panel", "camera", "sensor", "binary_sensor"}
VIEW_ONLY_COVERS = {"garage", "gate", "door"}
# La integración de la cámara Eufy: sus interruptores y ajustes podrían cortar lo que graba en iCloud
VIEW_ONLY_PLATFORMS = {"eufy_sdk"}

CONTROLS = {"light", "switch", "cover", "climate", "media_player", "scene", "lock", "alarm_control_panel", "camera"}
SENSOR_CLASSES = {"temperature", "humidity", "carbon_dioxide", "pm25", "illuminance"}
BINARY_CLASSES = {"door", "window", "opening", "garage_door", "motion", "occupancy", "presence", "moisture", "smoke", "gas"}
NO_ROOM = "sin-estancia"
# Puertas de los coches y de los electrodomésticos: no son puertas de casa (no salen en «Seguridad»)
NOT_A_DOOR = re.compile(r"tesla|volvo|horno|lavadora|lavavajillas|nevera|frigor", re.I)
# Lo que lleva otra parte del panel: el cargador (app/cargador.py lo pausa y lo reanuda) y los Bosch, que solo se leen
MANAGED = re.compile(r"[._]evse_|v2c_|^(switch|number|select|button|time)\.(horno|lavadora|lavavajillas)_")
SETTINGS = {"number", "input_number", "select", "input_select"}
SWITCHABLE = {"light", "switch", "automation", "input_boolean"}
PRESSABLE = {"button": "press", "input_button": "press", "script": "turn_on"}
PRIVATE_ATTRS = re.compile(r"token|password|secret|api_key|entity_picture|latitude|longitude|gps|^friendly_name$|^icon$|url", re.I)
OFFLINE = ("unavailable", "unknown", None)

# Lo que sabe hacer cada entidad (supported_features de Home Assistant)
COVER_OPEN, COVER_CLOSE, COVER_POSITION, COVER_STOP = 1, 2, 4, 8
MP_VOLUME, MP_PREVIOUS, MP_NEXT, MP_ON, MP_OFF, MP_SOURCE = 4, 16, 32, 128, 256, 2048
MP_PLAY = 1 | 16384
ROOM_PRESETS = ("schedule", "boost")  # en Netatmo los demás (Fuera, Antihielo) valen para toda la casa: solo el termostato


def cfg() -> dict:
    """La sección «casa_completa» de config.yaml: todo opcional."""
    c = config.load().get("casa_completa") or {}
    strs = lambda k: [str(x) for x in c.get(k) or []]  # noqa: E731
    return {"ocultar": set(strs("ocultar")), "solo_ver": set(strs("solo_ver")), "fuera": set(strs("fuera")), "orden": strs("orden"),
            "favoritos": strs("favoritos"), "nombres": c.get("nombres") or {}, "estancias": c.get("estancias") or {}}


def _attrs(st: dict) -> dict:
    return st.get("attributes") or {}


def _domain(entity_id: str) -> str:
    return entity_id.partition(".")[0]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _features(st: dict) -> int:
    f = _attrs(st).get("supported_features")
    return f if isinstance(f, int) else 0


def clean_name(st: dict, area: str | None = None) -> str:
    """El nombre de HA sin lo que sobra: «Shelly Terraza TV Terraza TV» → «Terraza TV»; en las escenas, sin la estancia."""
    name = " ".join(str(_attrs(st).get("friendly_name") or st["entity_id"]).split())
    if name.lower().startswith("shelly "):
        name = name[7:]
    words = name.split()
    half = len(words) // 2
    if half and len(words) % 2 == 0 and words[:half] == words[half:]:
        name = " ".join(words[:half])
    if area and _domain(st["entity_id"]) == "scene" and name.lower().startswith(area.lower() + " "):
        name = name[len(area) + 1:]
    return name


def protected(eid: str, area: str | None, device_class: str | None = None, platform: str | None = None) -> bool:
    """De solo ver, esté en las estancias o en «Todo»: cerraduras, alarma, garaje, coches, NAS, Pi-hole, cargador, Bosch
    y la cámara Eufy."""
    domain = _domain(eid)
    return (domain in VIEW_ONLY_DOMAINS or platform in VIEW_ONLY_PLATFORMS or eid in cfg()["solo_ver"] or eid in NOT_USED
            or bool(VIEW_ONLY.search(eid) or MANAGED.search(eid))
            or (domain == "cover" and device_class in VIEW_ONLY_COVERS) or house.room_key(area) == "garaje")


def _tv_key(name: str) -> str:
    """Una misma tele sale varias veces en HA (la app de Samsung, el Hub, DLNA…): «[TV] Samsung 6» = «Samsung 6»."""
    words = set(re.sub(r"[^a-z0-9]+", " ", name.lower()).split()) - {"hub", "tv"}
    return " ".join(sorted(words))


def _tv_rank(st: dict) -> tuple:
    order = {"playing": 0, "paused": 1, "on": 2, "idle": 3, "standby": 4, "off": 5}
    return (order.get(st.get("state"), 9 if st.get("state") in OFFLINE else 6), -bin(_features(st)).count("1"), st["entity_id"])


def away(states: dict[str, dict], registry: dict | None = None) -> set[str]:
    """Las entidades que no son de esta casa, con todo lo de sus aparatos (sensores, interruptores, unidad exterior…)."""
    reg, extra = registry or {}, cfg()["fuera"]
    entries, parents, names, areas = (reg.get(k) or {} for k in ("entidades", "padres", "dispositivos", "areas"))

    def chain(device: str | None) -> list[str]:
        """El aparato y aquellos de los que cuelga, hasta el principal."""
        out: list[str] = []
        while device and device not in out:
            out.append(device)
            device = parents.get(device)
        return out

    home = chain((entries.get(HOUSE_AIR) or {}).get("dispositivo"))

    def foreign(eid: str) -> bool:
        entry = entries.get(eid) or {}
        platform, device = entry.get("plataforma") or "", entry.get("dispositivo")
        if eid in AWAY or eid in extra or AWAY_NAMES.search(eid) or platform.startswith("volvo"):
            return True
        if _domain(eid) == "camera":
            words = (eid, _attrs(states[eid]).get("friendly_name"), names.get(device), areas.get(entry.get("area")))
            return any(AWAY_CAMERAS.search(str(w)) for w in words if w)
        return bool(home and device and platform.startswith("daikin") and chain(device)[-1] != home[-1])

    out = {e for e in states if foreign(e)}
    devices = {(entries.get(e) or {}).get("dispositivo") for e in out} - {None}
    return out | {e for e in states if devices.intersection(chain((entries.get(e) or {}).get("dispositivo")))}


def catalog(states: dict[str, dict], registry: dict | None = None, hidden=(), keep=()) -> dict[str, dict]:
    """{entidad: {nombre, estancia, solo_ver}} de lo que se enseña en las estancias.

    `registry`: {areas: {id: nombre}, entidades: {id: {area, oculta, ajuste}}}. Sin él no hay estancias, pero lo demás
    funciona. `hidden`: lo que se ha ocultado desde el móvil. `keep`: favoritos, que ganan entre teles repetidas."""
    c, reg = cfg(), registry or {}
    areas, entries = reg.get("areas") or {}, reg.get("entidades") or {}
    skip = NOT_USED | c["ocultar"] | set(hidden)
    out: dict[str, dict] = {}
    for eid, st in states.items():
        domain, cls = _domain(eid), _attrs(st).get("device_class")
        entry = entries.get(eid) or {}
        if eid in skip or entry.get("oculta") or entry.get("ajuste"):
            continue
        if not (domain in CONTROLS or (domain == "sensor" and cls in SENSOR_CLASSES)
                or (domain == "binary_sensor" and cls in BINARY_CLASSES)):
            continue
        if domain not in ("lock", "camera") and JUNK.search(eid):
            continue
        forced = c["estancias"].get(eid)
        area = str(forced) if forced else areas.get(entry.get("area"))
        out[eid] = {"nombre": str(c["nombres"].get(eid) or clean_name(st, area)), "estancia": area,
                    "solo_ver": protected(eid, area, cls, entry.get("plataforma"))}
    # El interruptor de una luz que ya sale como luz («Mostrar como luz» en HA), y las teles repetidas
    lights = {(v["estancia"], v["nombre"].lower()) for e, v in out.items() if _domain(e) == "light"}
    tvs: dict[tuple, list[str]] = {}
    for eid, v in list(out.items()):
        if _domain(eid) == "switch" and (v["estancia"], v["nombre"].lower()) in lights:
            del out[eid]
        elif _domain(eid) == "media_player":
            tvs.setdefault((v["estancia"], _tv_key(v["nombre"])), []).append(eid)
    for same in tvs.values():
        best = min(same, key=lambda e: (e not in keep, _tv_rank(states[e])))
        for e in same:
            if e != best:
                del out[e]
    return out


def view(st: dict, meta: dict) -> dict:
    """Lo que el móvil necesita de una entidad. Ninguna dirección ni token de Home Assistant sale de aquí."""
    eid, a, f = st["entity_id"], _attrs(st), _features(st)
    domain, state = _domain(eid), st.get("state")
    out = {"id": eid, "tipo": domain, "nombre": meta["nombre"], "estancia": meta["estancia"], "solo_ver": meta["solo_ver"],
           "estado": state, "disponible": state != "unavailable" and not (state == "unknown" and domain != "scene" and domain not in PRESSABLE),
           "desde": st.get("last_changed")}
    if domain == "light":
        modes = set(a.get("supported_color_modes") or [])
        out["encendida"] = state == "on"
        out["regulable"] = bool(modes - {"onoff", "unknown"})
        b = _num(a.get("brightness"))
        out["brillo"] = max(1, round(b / 2.55)) if b else None
        out["blancos"] = ([_num(a.get("min_color_temp_kelvin")) or 2200, _num(a.get("max_color_temp_kelvin")) or 6500]
                          if "color_temp" in modes else None)
        out["kelvin"] = _num(a.get("color_temp_kelvin"))
        out["color"] = bool(modes & {"hs", "rgb", "rgbw", "rgbww", "xy"})
        out["rgb"] = a.get("rgb_color") if state == "on" else None
        out["grupo"] = bool(a.get("is_hue_group") or isinstance(a.get("entity_id"), (list, tuple)))
    elif domain == "switch":
        out["encendida"] = state == "on"
        out["corriente_aire"] = eid in house.power_switches().values()
    elif domain == "cover":
        out.update(posicion=_num(a.get("current_position")), clase=a.get("device_class"), puede_posicion=bool(f & COVER_POSITION),
                   puede_parar=bool(f & COVER_STOP))
    elif domain == "climate":
        thermostat = (house.cfg().get("calefaccion") or {}).get("termostato")
        names = (house.cfg().get("calefaccion") or {}).get("presets") or {}
        offered = [p for p in a.get("preset_modes") or [] if p in (names or house.PRESET_NAMES)]
        if house.is_netatmo_room(st) and eid != thermostat:
            offered = [p for p in offered if p in ROOM_PRESETS]
        out.update(actual=_num(a.get("current_temperature")), consigna=_num(a.get("temperature")), accion=a.get("hvac_action"),
                   min=_num(a.get("min_temp")), max=_num(a.get("max_temp")), paso=_num(a.get("target_temp_step")) or 0.5,
                   preset=a.get("preset_mode"),
                   modos=[{"id": m, "nombre": house.MODE_NAMES.get(m, m)} for m in a.get("hvac_modes") or []],
                   presets=[{"id": p, "nombre": names.get(p) or house.PRESET_NAMES.get(p, p)} for p in offered])
    elif domain == "media_player":
        pic = a.get("entity_picture")
        out.update(titulo=a.get("media_title"), artista=a.get("media_artist"), volumen=_num(a.get("volume_level")),
                   fuente=a.get("source"), fuentes=[str(s) for s in (a.get("source_list") or [])][:40] if f & MP_SOURCE else [],
                   puede={"play": bool(f & MP_PLAY), "volumen": bool(f & MP_VOLUME), "anterior": bool(f & MP_PREVIOUS),
                          "siguiente": bool(f & MP_NEXT), "encender": bool(f & MP_ON), "apagar": bool(f & MP_OFF)},
                   caratula=hashlib.sha1(pic.encode()).hexdigest()[:12] if isinstance(pic, str) and pic else None)
    elif domain in ("automation", "input_boolean"):
        out.update(encendida=state == "on", ultima=a.get("last_triggered"))
    elif domain in ("number", "input_number"):
        out.update(valor=_num(state), min=_num(a.get("min")), max=_num(a.get("max")), paso=_num(a.get("step")) or 1,
                   unidad=a.get("unit_of_measurement"))
    elif domain in ("select", "input_select"):
        out.update(opciones=[str(o) for o in a.get("options") or []])
    elif domain in ("sensor", "binary_sensor"):
        out.update(clase=a.get("device_class"), unidad=a.get("unit_of_measurement"), valor=_num(state))
    return out


def default_favorites(cat: dict[str, dict], states: dict[str, dict]) -> list[str]:
    """Portada de partida, hasta que cada uno elija la suya: una luz por estancia, las persianas, el aire y la música."""
    chosen = [e for e in cfg()["favoritos"] if e in cat]
    if chosen:
        return chosen
    usable = [e for e in cat if not cat[e]["solo_ver"] and states[e].get("state") not in OFFLINE]
    lights: dict = {}
    for e in sorted((e for e in usable if _domain(e) == "light"),
                    key=lambda e: (not view(states[e], cat[e])["grupo"], e)):
        lights.setdefault(cat[e]["estancia"], e)
    airs = {x["entidad"] for x in house._named((house.cfg().get("aire") or {}).get("equipos"))}
    rest = [e for e in usable if _domain(e) == "cover" or e in airs] + [e for e in usable if e == house.music_entity()]
    return list(lights.values())[:6] + rest[:4]


# ---------- Órdenes ----------

def command(body: dict, states: dict[str, dict], cat: dict[str, dict]) -> tuple[str, str, dict]:
    """Valida una orden del móvil y la traduce a (dominio, servicio, datos) de Home Assistant."""
    eid, action = body.get("entidad"), body.get("accion")
    meta = cat.get(eid) if isinstance(eid, str) else None
    st = states.get(eid) if meta else None
    if not meta or not st:
        raise ValueError("Esa entidad no está en la casa")
    if meta["solo_ver"]:
        raise PermissionError("Eso es de solo ver")
    domain, a, f, data = _domain(eid), _attrs(st), _features(st), {"entity_id": eid}
    if domain != "scene" and st.get("state") == "unavailable":
        raise ValueError("No está disponible ahora")

    def number(key: str, lo: float, hi: float) -> float:
        v = _num(body.get(key))
        if v is None:
            raise ValueError(f"Falta «{key}»")
        return min(hi, max(lo, v))

    if domain == "scene" and action == "activar":
        return "scene", "turn_on", data
    if domain in PRESSABLE and action == "pulsar":
        return domain, PRESSABLE[domain], data
    if domain == "automation" and action == "lanzar":
        return "automation", "trigger", data
    if domain in ("number", "input_number") and action == "valor" and _num(a.get("min")) is not None and _num(a.get("max")) is not None:
        step = _num(a.get("step")) or 1
        lo, hi = _num(a["min"]), _num(a["max"])
        return domain, "set_value", {**data, "value": round(min(hi, lo + round((number("valor", lo, hi) - lo) / step) * step), 4)}
    if domain in ("select", "input_select") and action == "opcion" and body.get("valor") in (a.get("options") or []):
        return domain, "select_option", {**data, "option": body["valor"]}
    if domain in SWITCHABLE and action in ("encender", "apagar"):
        if domain == "switch" and action == "apagar" and body.get("forzar") is not True:
            # La corriente del aire: cortarla en marcha no le sienta bien al compresor (igual que en app/house.py)
            for air, sw in house.power_switches().items():
                if sw == eid and (states.get(air) or {}).get("state") not in ("off", *OFFLINE):
                    raise ValueError("El aire está en marcha: apágalo antes de cortar la corriente")
        return domain, "turn_on" if action == "encender" else "turn_off", data
    if domain == "light":
        v = view(st, meta)
        if action == "brillo" and v["regulable"]:
            return "light", "turn_on", {**data, "brightness_pct": round(number("valor", 1, 100))}
        if action == "blanco" and v["blancos"]:
            return "light", "turn_on", {**data, "color_temp_kelvin": round(number("valor", *v["blancos"]))}
        rgb = body.get("rgb")
        if (action == "color" and v["color"] and isinstance(rgb, list) and len(rgb) == 3
                and all(type(x) is int and 0 <= x <= 255 for x in rgb)):
            return "light", "turn_on", {**data, "rgb_color": rgb}
    if domain == "cover":
        simple = {"abrir": ("open_cover", COVER_OPEN), "cerrar": ("close_cover", COVER_CLOSE), "parar": ("stop_cover", COVER_STOP)}
        if action in simple and f & simple[action][1]:
            return "cover", simple[action][0], data
        if action == "posicion" and f & COVER_POSITION:
            return "cover", "set_cover_position", {**data, "position": round(number("valor", 0, 100))}
    if domain == "climate":
        v = view(st, meta)
        if action == "consigna" and v["consigna"] is not None:
            lo, hi = v["min"] if v["min"] is not None else 7, v["max"] if v["max"] is not None else 30
            return "climate", "set_temperature", {**data, "temperature": house._round_step(number("valor", lo, hi), v["paso"])}
        if action == "modo" and body.get("valor") in [m["id"] for m in v["modos"]]:
            return "climate", "set_hvac_mode", {**data, "hvac_mode": body["valor"]}
        if action == "preset" and body.get("valor") in [p["id"] for p in v["presets"]]:
            return "climate", "set_preset_mode", {**data, "preset_mode": body["valor"]}
    if domain == "media_player":
        can = {"play": ("media_play_pause", MP_PLAY), "siguiente": ("media_next_track", MP_NEXT),
               "anterior": ("media_previous_track", MP_PREVIOUS), "encender": ("turn_on", MP_ON), "apagar": ("turn_off", MP_OFF)}
        if action in can and f & can[action][1]:
            return "media_player", can[action][0], data
        if action == "volumen" and f & MP_VOLUME:
            return "media_player", "volume_set", {**data, "volume_level": round(number("valor", 0, 1), 2)}
        if action == "fuente" and f & MP_SOURCE and body.get("valor") in (a.get("source_list") or []):
            return "media_player", "select_source", {**data, "source": body["valor"]}
    raise ValueError("Orden desconocida o que ese aparato no admite")


def lights_on(states: dict[str, dict], cat: dict[str, dict], area: str | None = None) -> list[str]:
    """Las luces encendidas de una estancia (o de toda la casa), para apagarlas de una vez."""
    return [e for e, m in cat.items() if _domain(e) == "light" and not m["solo_ver"] and states[e].get("state") == "on"
            and (area is None or (m["estancia"] or NO_ROOM) == area)]


# ---------- Historial ----------

def history_view(rows: list[dict], start: datetime, end: datetime, points: int = 96) -> dict:
    """Las últimas 24 h de una entidad: con números, una curva de como mucho `points` puntos [minuto, media]; si no, la
    lista de cambios, el más nuevo primero."""
    parsed = []
    for r in rows:
        try:
            parsed.append((house._utc(r.get("last_changed") or r.get("last_updated")), r.get("state")))
        except (TypeError, ValueError, AttributeError):
            continue
    nums = [(t, _num(s)) for t, s in parsed]
    if sum(v is not None for _, v in nums) >= 2:
        total = (end - start).total_seconds()
        buckets: dict[int, list[float]] = {}
        for t, v in nums:
            if v is not None:
                i = int((t - start).total_seconds() / total * points)
                buckets.setdefault(min(points - 1, max(0, i)), []).append(v)
        values = [v for _, v in nums if v is not None]
        return {"curva": [[round(i * total / 60 / points), round(sum(b) / len(b), 2)] for i, b in sorted(buckets.items())],
                "min": min(values), "max": max(values), "minutos": round(total / 60)}
    changes = [(t, s) for i, (t, s) in enumerate(parsed) if i == 0 or s != parsed[i - 1][1]]
    return {"cambios": [{"cuando": t.isoformat(), "estado": s} for t, s in reversed(changes[-40:])]}


# ---------- Entrada: una clave por persona ----------

COOKIE = "casa"
SESSION_S = 365 * 24 * 3600
MIN_PASSWORD = 8
MAX_FAILS, FAIL_WINDOW_S = 8, 5 * 60


def passwords() -> dict[str, str]:
    """{usuario: clave} de las variables CASA_CLAVE_<ID>. Las de menos de 8 caracteres no valen."""
    out = {}
    for u in config.load()["usuarios"]:
        value = os.environ.get("CASA_CLAVE_" + re.sub(r"[^A-Z0-9]", "_", str(u["id"]).upper())) or ""
        if len(value) >= MIN_PASSWORD:
            out[str(u["id"])] = value
    return out


class Door:
    """Comprueba las claves y firma las sesiones. La firma depende de la clave: al cambiarla en Portainer, los móviles
    que habían entrado con la anterior tienen que volver a entrar."""

    def __init__(self, claves=None, key_path: Path | None = None):
        self._claves = claves or passwords
        self._path = key_path or KEY_PATH
        self._key: bytes | None = None
        self.fails: list[float] = []

    def configured(self) -> bool:
        return bool(self._claves())

    def _secret(self) -> bytes:
        if self._key is None:
            try:
                self._key = self._path.read_bytes()
            except OSError:
                self._key = b""
            if len(self._key) < 32:
                self._key = secrets.token_bytes(32)
                try:
                    self._path.parent.mkdir(parents=True, exist_ok=True)
                    fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "wb") as f:
                        f.write(self._key)
                except OSError as e:
                    log.warning("No se puede guardar la clave de las sesiones (%s): habrá que volver a entrar tras reiniciar", e)
        return self._key

    def _sign(self, user: str, until: int, password: str) -> str:
        return hmac.new(self._secret(), f"{user}|{until}|{password}".encode(), hashlib.sha256).hexdigest()

    def enter(self, user, password, now: float | None = None) -> str | None:
        """El valor de la cookie si la clave es la suya; None si no. Con muchos fallos seguidos, PermissionError."""
        now = time.time() if now is None else now
        self.fails = [t for t in self.fails if now - t < FAIL_WINDOW_S]
        if len(self.fails) >= MAX_FAILS:
            raise PermissionError("Demasiados intentos: espera unos minutos")
        expected = self._claves().get(str(user))
        if not expected or not hmac.compare_digest(str(password).encode(), expected.encode()):
            self.fails.append(now)
            return None
        self.fails.clear()
        until = int(now + SESSION_S)
        return f"{user}|{until}|{self._sign(str(user), until, expected)}"

    def who(self, cookie: str | None, now: float | None = None) -> str | None:
        parts = (cookie or "").split("|")
        if len(parts) != 3 or not parts[1].isascii() or not parts[1].isdigit():
            return None
        user, until, sign = parts[0], int(parts[1]), parts[2]
        password = self._claves().get(user)
        if not password or until < (time.time() if now is None else now):
            return None
        return user if hmac.compare_digest(sign.encode(), self._sign(user, until, password).encode()) else None


# ---------- Favoritos y ocultos ----------

class Store:
    """Los favoritos de cada persona y lo que se ha ocultado (para los dos), en /data/hogar.json."""

    def __init__(self, path: Path | None = None):
        self.path = path or STORE_PATH
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        favs, hidden = data.get("favoritos"), data.get("ocultos")
        self.favorites: dict[str, list[str]] = ({str(k): [str(x) for x in v] for k, v in favs.items() if isinstance(v, list)}
                                                if isinstance(favs, dict) else {})
        self.hidden: list[str] = [str(x) for x in hidden] if isinstance(hidden, list) else []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".hogar-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"favoritos": self.favorites, "ocultos": self.hidden}, f, ensure_ascii=False)
        os.replace(tmp, self.path)


# ---------- En directo ----------

REGISTRY_S = 10 * 60
SOCKET_COMMANDS = [("areas", {"type": "config/area_registry/list"}),
                   ("dispositivos", {"type": "config/device_registry/list"}),
                   ("entidades", {"type": "config/entity_registry/list_for_display"})]


def parse_registry(raw: dict) -> dict:
    """Junta los tres registros de HA: la estancia de una entidad es la suya o, si no tiene, la de su dispositivo."""
    devices = {d["id"]: d.get("area_id") for d in raw.get("dispositivos") or []}
    entries = (raw.get("entidades") or {}).get("entities") or []
    return {"areas": {a["area_id"]: a["name"] for a in raw.get("areas") or []},
            "dispositivos": {d["id"]: d.get("name_by_user") or d.get("name") for d in raw.get("dispositivos") or []},
            "padres": {d["id"]: up for d in raw.get("dispositivos") or [] if (up := d.get("via_device_id") or d.get("parent_device_id"))},
            "entidades": {e["ei"]: {"area": e.get("ai") or devices.get(e.get("di")), "oculta": bool(e.get("hb")),
                                    "ajuste": e.get("ec") is not None, "dispositivo": e.get("di"),
                                    "plataforma": e.get("pl")} for e in entries}}


class Hogar:
    def __init__(self, ha=None, store: Store | None = None, door: Door | None = None):
        self.ha = ha
        self.store = store or Store()
        self.door = door or Door()
        self.everywhere: dict[str, dict] = {}             # todo lo de HA, también lo que no es de esta casa
        self.states: dict[str, dict] = {}                 # lo de esta casa: lo único que usa el resto
        self.registry: dict = {}
        self.connected = False
        self.error: str | None = None
        self.listeners: set[Listener] = set()
        self._catalog: dict[str, dict] | None = None
        self.heating = None                               # lo de la calefacción, unos minutos en memoria (hogar_api.py)
        self._ask = None                                  # manda algo por el websocket mientras hay conexión
        self._answers: dict[int, asyncio.Future] = {}

    # --- Websocket de Home Assistant ---

    async def run(self) -> None:
        wait = 2
        while True:
            started = time.monotonic()
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — HA reiniciando, sin red…: se reintenta
                self.error = f"{type(e).__name__}: {e}"
                log.warning("Sin conexión con Home Assistant (%s)", self.error)
            self.connected, self._ask = False, None
            for f in self._answers.values():
                if not f.done():
                    f.set_exception(ConnectionError("Sin conexión con Home Assistant"))
            self._answers.clear()
            self._wake_all()
            wait = 2 if time.monotonic() - started > 60 else min(60, wait * 2)
            await asyncio.sleep(wait)

    async def _session(self) -> None:
        import websockets
        url = self.ha._base.replace("http://", "ws://", 1).replace("https://", "wss://", 1) + "/api/websocket"
        async with websockets.connect(url, open_timeout=10, max_size=32 * 1024 * 1024) as ws:
            await asyncio.wait_for(ws.recv(), 10)  # auth_required
            await ws.send(json.dumps({"type": "auth", "access_token": self.ha._headers()["Authorization"][7:]}))
            if json.loads(await asyncio.wait_for(ws.recv(), 10)).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant no acepta HA_TOKEN")
            next_id, waiting, raw = 0, {}, {}

            async def ask(kind: str, message: dict, answer: asyncio.Future | None = None) -> None:
                nonlocal next_id
                next_id += 1
                mine = next_id
                waiting[mine] = kind
                if answer is not None:
                    self._answers[mine] = answer
                await ws.send(json.dumps({"id": mine, **message}))
            self._ask = ask

            # Primero la suscripción: así no se pierde nada de lo que cambie mientras llegan los estados
            await ask("suscripcion", {"type": "subscribe_events", "event_type": "state_changed"})
            await ask("estados", {"type": "get_states"})
            asked = 0.0
            async for text in ws:
                if not asked or time.monotonic() - asked > REGISTRY_S:
                    asked = time.monotonic()
                    for kind, message in SOCKET_COMMANDS:
                        await ask(kind, message)
                msg = json.loads(text)
                if msg.get("type") == "event":
                    self.changed((msg.get("event") or {}).get("data") or {})
                elif msg.get("type") == "result":
                    kind = waiting.pop(msg.get("id"), None)
                    answer = self._answers.pop(msg.get("id"), None)
                    if answer is not None:
                        if not answer.done():
                            if msg.get("success"):
                                answer.set_result(msg.get("result"))
                            else:
                                answer.set_exception(RuntimeError((msg.get("error") or {}).get("message") or "Home Assistant no contesta"))
                        continue
                    if not msg.get("success"):
                        problem = (msg.get("error") or {}).get("message")
                        if kind in ("estados", "suscripcion"):
                            raise RuntimeError(f"Home Assistant no da los {kind}: {problem}")
                        log.warning("Home Assistant no da el registro de %s (%s)", kind, problem)
                    elif kind == "estados":
                        self.load(msg["result"])
                    elif kind in dict(SOCKET_COMMANDS):
                        raw[kind] = msg["result"]
                        if "entidades" in raw:
                            self.set_registry(parse_registry(raw))

    async def request(self, message: dict):
        """Una pregunta por el websocket (las estadísticas solo se dan por ahí)."""
        if not self._ask:
            raise ConnectionError("Sin conexión con Home Assistant")
        answer = asyncio.get_running_loop().create_future()
        await self._ask("pregunta", message, answer)
        return await asyncio.wait_for(answer, 30)

    async def statistics(self, ids: list[str], start: datetime, end: datetime, step: str) -> dict[str, list[dict]]:
        return await self.request({"type": "recorder/statistics_during_period", "start_time": start.isoformat(),
                                   "end_time": end.isoformat(), "statistic_ids": ids, "period": step,
                                   "types": ["change", "mean"], "units": {"energy": "kWh", "power": "W"}})

    def load(self, states: list[dict]) -> None:
        self.everywhere = {st["entity_id"]: st for st in states}
        self._sort_out()
        self.connected, self.error, self._catalog = True, None, None
        self._wake_all()

    def _sort_out(self) -> None:
        out = away(self.everywhere, self.registry)
        self.states = {e: st for e, st in self.everywhere.items() if e not in out}

    def set_registry(self, registry: dict) -> None:
        if registry != self.registry:
            self.registry, self._catalog = registry, None
            self._sort_out()
            self._wake_all()

    def changed(self, data: dict) -> None:
        eid, new = data.get("entity_id"), data.get("new_state")
        if not eid:
            return
        known, old = eid in self.everywhere, self.states.get(eid)
        if new is None:
            self.everywhere.pop(eid, None)
            self.states.pop(eid, None)
        else:
            self.everywhere[eid] = new
            if not known:
                self._sort_out()
            elif old is not None:
                self.states[eid] = new
        if old is None and eid not in self.states:
            return  # no es de esta casa
        # Entidades nuevas o quitadas, o una tele repetida que se enciende: cambia lo que se enseña
        structural = (old is None) != (new is None) or (_domain(eid) == "media_player" and (old or {}).get("state") != (new or {}).get("state"))
        if structural:
            before = set(self.catalog())
            self._catalog = None
            if set(self.catalog()) != before:
                self._wake_all()
                return
        if eid in self.catalog():
            for x in self.listeners:
                x.add(eid)

    # --- Lo que pide el móvil ---

    def catalog(self) -> dict[str, dict]:
        if self._catalog is None:
            keep = {e for favs in self.store.favorites.values() for e in favs}
            self._catalog = catalog(self.states, self.registry, self.store.hidden, keep)
        return self._catalog

    def entity(self, eid: str) -> dict | None:
        meta, st = self.catalog().get(eid), self.states.get(eid)
        if not meta or not st:
            return None
        out = view(st, meta)
        if out["tipo"] in ("binary_sensor", "lock", "cover") and NOT_A_DOOR.search(eid):
            out["ajena"] = True
        if out["tipo"] in ("camera", "lock"):
            out["bateria"] = self._battery(eid)
        return out

    def _battery(self, eid: str) -> float | None:
        """La batería del mismo dispositivo que esa cámara o cerradura."""
        entries = self.registry.get("entidades") or {}
        device = (entries.get(eid) or {}).get("dispositivo")
        found = [_num(st.get("state")) for e, st in self.states.items()
                 if device and _attrs(st).get("device_class") == "battery" and e.startswith("sensor.")
                 and (entries.get(e) or {}).get("dispositivo") == device]
        return next((v for v in found if v is not None), None)

    def heated_rooms(self) -> list[str]:
        """Las habitaciones con calefacción: el termostato y las válvulas de Netatmo."""
        known = house.heating_entities()
        return sorted((e for e in self.catalog() if _domain(e) == "climate" and (e in known or house.is_netatmo_room(self.states[e]))),
                      key=lambda e: (e != (house._thermostat() or {}).get("entidad"), self.catalog()[e]["nombre"].lower()))

    def watched(self) -> list[str]:
        """Lo que se sigue en «Detecciones»: movimiento, puertas, ventanas, agua, humo y la cerradura de casa."""
        return [e for e in self.catalog() if _domain(e) in ("binary_sensor", "lock") and not NOT_A_DOOR.search(e)][:60]

    def health(self) -> dict:
        return {"configurado": self.door.configured(), "ok": self.connected, "error": self.error, "entidades": len(self.states),
                "se_ensenan": len(self.catalog()), "estancias": len(self.registry.get("areas") or {})}

    def full_view(self, user: str) -> dict:
        cat = self.catalog()
        entities = {e: self.entity(e) for e in cat}
        rooms: dict[str, list[str]] = {}
        for e, m in cat.items():
            rooms.setdefault(m["estancia"] or NO_ROOM, []).append(e)
        order = [house.room_key(x) for x in cfg()["orden"]]

        def rank(name: str):
            key = house.room_key(name)
            controls = sum(not entities[e]["solo_ver"] for e in rooms[name])
            return (name == NO_ROOM, order.index(key) if key in order else len(order), -controls, name)

        # Una tele repetida puede cambiar de entidad: los favoritos que ya no se enseñan se saltan, sin perderse
        mine = self.store.favorites.get(user)
        favs = [e for e in mine if e in cat] if mine is not None else default_favorites(cat, self.states)
        names = {e: clean_name(self.states[e]) for e in self.store.hidden if e in self.states}
        watts = [w for w in (consumption._watts(self.states.get(e)) for e in consumption.ids(consumption.cfg().get("potencia_total"))) if w is not None]
        return {"usuario": user, "potencia_w": sum(watts) if watts else None, "habitaciones": self.heated_rooms(), "conectado": self.connected, "error": None if self.connected else self.error,
                "estancias": [{"id": n, "nombre": "Sin estancia" if n == NO_ROOM else n,
                               "icono": "📦" if n == NO_ROOM else house.icon_for(n).replace("🌡️", "🏠"),
                               "entidades": sorted(rooms[n], key=lambda e: (not entities[e].get("grupo"), entities[e]["nombre"].lower()))}
                              for n in sorted(rooms, key=rank)],
                "entidades": entities, "favoritos": favs,
                "ocultos": [{"id": e, "nombre": names.get(e, e)} for e in self.store.hidden if e in self.states or e not in self.everywhere]}

    def everything(self) -> list[dict]:
        """Todas las entidades de HA, menos las que no son de esta casa (`away`): las listas de «Todo» y «Más en esta estancia»."""
        entries, devices, cat, out = self.registry.get("entidades") or {}, self.registry.get("dispositivos") or {}, self.catalog(), []
        for e, st in self.states.items():
            a, entry, meta = _attrs(st), entries.get(e) or {}, self.meta(e)
            item = {"id": e, "nombre": " ".join(str(a.get("friendly_name") or e).split()), "estado": st.get("state"),
                    "unidad": a.get("unit_of_measurement"), "clase": a.get("device_class"), "estancia": meta["estancia"],
                    "aparato": devices.get(entry.get("dispositivo")), "solo_ver": meta["solo_ver"], "en_casa": e in cat}
            if _domain(e) == "update":
                item["version"] = [a.get("installed_version"), a.get("latest_version")]
            out.append(item)
        return sorted(out, key=lambda x: x["nombre"].lower())

    def meta(self, eid: str) -> dict:
        """Nombre, estancia y si se puede tocar de cualquier entidad, salga o no en las estancias."""
        known = self.catalog().get(eid)
        if known:
            return known
        c, st = cfg(), self.states[eid]
        areas, entry = self.registry.get("areas") or {}, (self.registry.get("entidades") or {}).get(eid) or {}
        area = c["estancias"].get(eid) or areas.get(entry.get("area"))
        return {"nombre": str(c["nombres"].get(eid) or clean_name(st)), "estancia": area,
                "solo_ver": protected(eid, area, _attrs(st).get("device_class"), entry.get("plataforma"))}

    def detail(self, eid: str) -> dict:
        """La ficha de cualquier entidad, con sus atributos (menos direcciones, claves y coordenadas)."""
        st = self.states[eid]
        out = self.entity(eid) or view(st, self.meta(eid))
        out["atributos"] = {str(k): v if isinstance(v, (int, float, bool)) else str(v)[:300] for k, v in _attrs(st).items()
                            if v is not None and not PRIVATE_ATTRS.search(str(k))}
        return out

    def set_favorite(self, user: str, eid: str, on: bool) -> None:
        cat = self.catalog()
        if on and eid not in cat:
            raise ValueError("Esa entidad no está en la casa")
        favs = self.store.favorites.get(user)
        favs = list(default_favorites(cat, self.states) if favs is None else favs)
        favs = [e for e in favs if e != eid] + ([eid] if on else [])
        self.store.favorites[user] = favs
        self.store.save()
        self._catalog = None

    def set_hidden(self, eid: str, on: bool) -> None:
        if on and eid not in self.catalog():
            raise ValueError("Esa entidad no está en la casa")
        self.store.hidden = [e for e in self.store.hidden if e != eid] + ([eid] if on else [])
        self.store.save()
        self._catalog = None
        self._wake_all()

    # --- Cambios al momento ---

    def _wake_all(self) -> None:
        for x in self.listeners:
            x.add(None)

    async def stream(self):
        """Server-Sent Events: {entidades: {…}} con lo que cambia, o {todo: true} si hay que volver a pedir la vista."""
        me = Listener()
        self.listeners.add(me)
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    await asyncio.wait_for(me.event.wait(), 20)
                except asyncio.TimeoutError:
                    yield ": sigo aquí\n\n"  # para que el proxy no corte la conexión
                    continue
                await asyncio.sleep(0.2)  # al encender un grupo cambian varias a la vez: van juntas
                everything, ids = me.take()
                payload = {"todo": True} if everything else {"entidades": {e: v for e in ids if (v := self.entity(e))}}
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        finally:
            self.listeners.discard(me)


class Listener:
    """Un móvil escuchando: qué ha cambiado desde el último envío (None = todo)."""

    def __init__(self):
        self.dirty: set = set()
        self.event = asyncio.Event()

    def add(self, eid: str | None) -> None:
        self.dirty.add(eid)
        self.event.set()

    def take(self) -> tuple[bool, list[str]]:
        ids, self.dirty = self.dirty, set()
        self.event.clear()
        return None in ids, [e for e in ids if e]


def day_range() -> tuple[datetime, datetime]:
    end = datetime.now(timezone.utc)
    return end - timedelta(hours=24), end
