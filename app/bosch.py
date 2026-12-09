"""Electrodomésticos Bosch por Home Connect (docs/BOSCH.md): lavavajillas, lavadora y horno.

El panel los descubre solo entre las entidades de la integración Home Connect de Home Assistant:
- con el registro de entidades (websocket `config/entity_registry/list_for_display`): de cada entidad, su
  integración, su aparato y su clave de traducción («operation_state», «program_finish_time»…), que no depende del
  idioma de Home Assistant;
- si eso falla, por la forma de los estados: el estado de funcionamiento es el único sensor con «delayedstart» y
  «finished» entre sus opciones, y los avisos («eventos») tienen las opciones «present», «off» y «confirmed».

Con eso, cada 30 s:
- «Ahora importa»: «termina a las 14:35» mientras funciona (ámbar), «ha terminado» al acabar (verde, hasta que se
  abre la puerta, se toca o pasan unas horas), «necesita atención» o «error» (rojo) y «el horno ya está a 180°» al
  terminar de precalentar (verde, y el Echo de la cocina lo anuncia).
- «Avisos»: los demás avisos del aparato que estén activos (falta sal o abrillantador, i-DOS casi vacío…), con el
  texto que les da Home Assistant.
- El horno, para el aviso de fogón u horno olvidado de app/cocina.py: encendido o no, sin adivinarlo por la potencia.

Los avisos de Home Connect (sensores de evento) vienen desactivados en Home Assistant: hay que activarlos.
Solo lee; nunca da órdenes a los aparatos.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta

from . import config

log = logging.getLogger("panel.bosch")

CADA_S = 30
DESCUBRIR_CADA_S = 3600
ESTADOS = {"inactive", "ready", "delayedstart", "run", "pause", "actionrequired", "finished", "error", "aborting"}
EN_MARCHA = {"run", "pause", "delayedstart"}
EVENTO = {"present", "off", "confirmed"}
# Papel de cada entidad por su clave de traducción (las antiguas, por si Home Assistant no está al día)
PAPELES = {
    "operation_state": "estado", "program_finish_time": "fin", "remaining_program_time": "fin",
    "program_progress": "progreso", "door": "puerta",
    "oven_current_cavity_temperature": "temperatura", "current_oven_cavity_temperature": "temperatura",
}
# Eventos que no son avisos de mantenimiento: los usa el panel o no interesan
EVENTO_TERMINADO = {"program_finished"}
EVENTO_PRECALENTADO = {"preheat_finished", "regular_preheat_finished"}
EVENTO_IGNORADO = {"program_aborted", "alarm_clock_elapsed", "favorite_short_press", "favorite_long_press",
                   "drying_process_finished"}
TIPOS = [  # (palabras del nombre del aparato, tipo, emoji)
    (("lavavajillas", "dishwasher", "friegaplatos"), "lavavajillas", "🍽️"),
    (("lavadora", "washer", "washing", "lavasecadora"), "lavadora", "🧺"),
    (("secadora", "dryer"), "secadora", "🌀"),
    (("horno", "oven"), "horno", "🔥"),
]


def cfg() -> dict:
    c = config.load().get("bosch")
    if c is False:
        return {"activo": False}
    return {"activo": True, "anunciar_precalentado": True, "terminado_dura_h": 4, **(c if isinstance(c, dict) else {})}


def norm_state(value) -> str | None:
    """«BSH.Common.EnumType.OperationState.DelayedStart» (versiones antiguas) o «delayedstart» → «delayedstart»."""
    if value in (None, "unknown", "unavailable"):
        return None
    return str(value).split(".")[-1].lower().replace("_", "")


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _kind(name: str, keys: set[str]) -> tuple[str, str]:
    low = name.lower()
    for words, kind, emoji in TIPOS:
        if any(w in low for w in words):
            return kind, emoji
    if keys & ({"temperatura"} | EVENTO_PRECALENTADO):
        return "horno", "🔥"
    if keys & {"salt_nearly_empty", "salt_lack", "rinse_aid_nearly_empty", "rinse_aid_lack"}:
        return "lavavajillas", "🍽️"
    if keys & {"poor_i_dos_1_fill_level", "poor_i_dos_2_fill_level"}:
        return "lavadora", "🧺"
    return "aparato", "🔔"


def _common_prefix(names: list[str]) -> str:
    """Nombre del aparato: las palabras con que empiezan todos los nombres de sus entidades («Lavavajillas Puerta»…)."""
    words = [n.split() for n in names if n]
    if not words:
        return ""
    out = []
    for group in zip(*words):
        if any(w != group[0] for w in group):
            break
        out.append(group[0])
    if len(words) == 1 or len(out) == len(min(words, key=len)):
        out = out[:-1] or out  # con una sola entidad, o si todas se llaman igual, fuera la última palabra
    return " ".join(out)


def _appliance(dev_id: str, members: list[tuple[str, str | None]], states: dict[str, dict]) -> dict | None:
    """Un aparato a partir de sus entidades [(entity_id, clave de traducción o None)]."""
    names = [states[e]["attributes"].get("friendly_name") or "" for e, _ in members if e in states]
    name = _common_prefix(names) or dev_id
    roles: dict[str, str] = {}
    events: dict[str, str] = {}  # entidad → clave del evento («salt_nearly_empty»…, o el texto de su nombre)
    for e, tk in members:
        st = states.get(e)
        if not st:
            continue
        role = PAPELES.get(tk or "")
        if role:
            roles.setdefault(role, e)
        elif set(st["attributes"].get("options") or []) >= EVENTO:
            events[e] = tk or _slug(_label(st, name))
    if "estado" not in roles:
        return None
    kind, emoji = _kind(name, set(roles) | set(events.values()))
    return {"id": dev_id, "nombre": name, "tipo": kind, "emoji": emoji, **roles, "eventos": events}


def _label(st: dict, device: str) -> str:
    """El nombre del aviso sin el del aparato: «Lavavajillas Sal casi agotada» → «Sal casi agotada»."""
    full = st["attributes"].get("friendly_name") or st["entity_id"]
    return full[len(device):].strip() if device and full.startswith(device + " ") else full


def from_registry(entries: list[dict], states: dict[str, dict]) -> list[dict]:
    """Aparatos con el registro de entidades (list_for_display: claves cortas ei, pl, di, tk)."""
    by_dev: dict[str, list[tuple[str, str | None]]] = {}
    for x in entries:
        platform = x.get("pl") or x.get("platform")
        entity = x.get("ei") or x.get("entity_id")
        dev = x.get("di") or x.get("device_id")
        if platform == "home_connect" and entity and dev:
            by_dev.setdefault(dev, []).append((entity, x.get("tk") or x.get("translation_key")))
    return [a for dev, members in by_dev.items() if (a := _appliance(dev, members, states))]


def from_states(states: dict[str, dict]) -> list[dict]:
    """Sin registro: por la forma de los estados. El aparato de cada entidad, por el nombre («Lavavajillas …»)."""
    out = []
    for e, st in states.items():
        opts = set(st["attributes"].get("options") or [])
        if not e.startswith("sensor.") or not {"delayedstart", "finished", "actionrequired"} <= opts:
            continue
        friendly = st["attributes"].get("friendly_name") or ""
        # Las demás entidades de Home Connect del mismo aparato comparten el principio del nombre
        shaped = {x: s for x, s in states.items() if x != e and _hc_shaped(s)}
        best = ""
        for s in shaped.values():
            p = _common_prefix([friendly, s["attributes"].get("friendly_name") or ""])
            if len(p) > len(best) and friendly.startswith(p + " "):
                best = p
        device = best or _common_prefix([friendly])
        members = [(e, "operation_state")]
        for x, s in shaped.items():
            if (s["attributes"].get("friendly_name") or "").startswith(device + " "):
                members.append((x, _guess_key(x, s)))
        if a := _appliance(e, members, states):
            out.append(a)
    return out


def _hc_shaped(st: dict) -> bool:
    a = st["attributes"]
    return (set(a.get("options") or []) >= EVENTO or a.get("device_class") == "timestamp"
            or set(a.get("options") or []) == {"closed", "locked", "open"}
            or (a.get("unit_of_measurement") == "%" and "progr" in st["entity_id"]))


def _guess_key(entity: str, st: dict) -> str | None:
    a = st["attributes"]
    if a.get("device_class") == "timestamp":
        return "program_finish_time"
    if set(a.get("options") or []) == {"closed", "locked", "open"}:
        return "door"
    if a.get("unit_of_measurement") == "%":
        return "program_progress"
    low = entity.lower()
    if "preheat" in low or "precalent" in low:
        return "preheat_finished"
    if "program_finished" in low or "programa_terminado" in low or "programa_finalizado" in low:
        return "program_finished"
    return None  # otro evento: aviso con el nombre que le da Home Assistant


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _hm(dt: datetime) -> str:
    return f"{dt.hour}:{dt.minute:02d}"


class Bosch:
    def __init__(self, ha=None, announce=None):
        self.ha = ha
        self.announce = announce            # async (texto) → el Echo de la cocina (app/cocina.py)
        self.appliances: list[dict] = []
        self.states: dict[str, dict] = {}
        self.mode: str | None = None        # «registro» o «estados»: cómo se han descubierto
        self.discovered_at: float | None = None
        self.error: str | None = None
        self.finished: dict[str, datetime] = {}   # aparato → desde cuándo ha terminado
        self.dismissed: set[str] = set()          # «ha terminado» quitados al tocarlos (hasta otro programa)
        self.preheated: dict[str, datetime] = {}  # horno → cuándo terminó de precalentar
        self.updated: datetime | None = None

    # ---------- Descubrir ----------

    async def _registry(self) -> list[dict] | None:
        """El registro de entidades por el websocket de Home Assistant; None si no se puede."""
        try:
            import websockets
            url = self.ha._base.replace("http://", "ws://", 1).replace("https://", "wss://", 1) + "/api/websocket"
            async with websockets.connect(url, open_timeout=10, max_size=32 * 1024 * 1024) as ws:
                await asyncio.wait_for(ws.recv(), 10)  # auth_required
                await ws.send(json.dumps({"type": "auth", "access_token": self.ha._headers()["Authorization"][7:]}))
                if json.loads(await asyncio.wait_for(ws.recv(), 10)).get("type") != "auth_ok":
                    return None
                await ws.send(json.dumps({"id": 1, "type": "config/entity_registry/list_for_display"}))
                msg = json.loads(await asyncio.wait_for(ws.recv(), 30))
                return (msg.get("result") or {}).get("entities") if msg.get("success") else None
        except Exception as e:  # noqa: BLE001 — sin websocket se descubre por la forma de los estados
            log.info("Bosch: sin registro de entidades (%s); por la forma de los estados", e)
            return None

    async def discover(self) -> None:
        everything = {st["entity_id"]: st for st in await self.ha.all_states()}
        entries = await self._registry()
        found = from_registry(entries, everything) if entries else []
        self.mode = "registro" if found else "estados"
        self.appliances = found or from_states(everything)
        self.discovered_at = asyncio.get_running_loop().time()
        self.states = everything
        log.info("Bosch: %d aparato(s) (%s): %s", len(self.appliances), self.mode,
                 ", ".join(a["nombre"] for a in self.appliances) or "ninguno")

    def entities(self) -> list[str]:
        out = []
        for a in self.appliances:
            out += [a[r] for r in ("estado", "fin", "progreso", "puerta", "temperatura") if a.get(r)]
            out += list(a["eventos"])
        return out

    # ---------- Seguir ----------

    async def poll(self) -> None:
        if not cfg()["activo"] or self.ha is None:
            return
        try:
            loop = asyncio.get_running_loop().time()
            if self.discovered_at is None or loop - self.discovered_at > DESCUBRIR_CADA_S:
                await self.discover()
            elif self.appliances:
                self.states = {e: st for e, st in (await self.ha.states(self.entities())).items() if st}
            self.error = None
        except Exception as e:  # noqa: BLE001 — Home Assistant caído: se reintenta en la siguiente vuelta
            self.error = str(e) or e.__class__.__name__
            return
        await self.feed(datetime.now(config.zone()))

    async def feed(self, now: datetime, states: dict[str, dict] | None = None) -> None:
        """Con los estados de ahora: qué ha terminado y qué horno ha precalentado (y lo anuncia)."""
        if states is not None:
            self.states = states
        self.updated = now
        for a in self.appliances:
            st = self.state(a)
            if st == "finished" or self._event(a, EVENTO_TERMINADO):
                self.finished.setdefault(a["id"], now)
            elif st in EN_MARCHA or st in ("ready", "inactive"):
                # Otro programa, o se ha abierto la puerta (pasa a «ready»): el «ha terminado» ya no vale
                self.finished.pop(a["id"], None)
                if st in EN_MARCHA:
                    self.dismissed.discard(a["id"])
            if self._event(a, EVENTO_PRECALENTADO):
                if a["id"] not in self.preheated:
                    self.preheated[a["id"]] = now
                    temp = self.temperature(a)
                    if self.announce and cfg().get("anunciar_precalentado"):
                        await self.announce(f"El horno ya está a {round(temp)} grados." if temp else "El horno ya está caliente.")
            elif st not in EN_MARCHA:
                self.preheated.pop(a["id"], None)

    # ---------- Lectura ----------

    def _st(self, entity: str | None) -> dict | None:
        return self.states.get(entity) if entity else None

    def state(self, a: dict) -> str | None:
        return norm_state((self._st(a.get("estado")) or {}).get("state"))

    def temperature(self, a: dict) -> float | None:
        return _num((self._st(a.get("temperatura")) or {}).get("state"))

    def _event(self, a: dict, keys: set[str]) -> bool:
        return any(k in keys and (self._st(e) or {}).get("state") == "present" for e, k in a["eventos"].items())

    def finish_time(self, a: dict) -> datetime | None:
        raw = (self._st(a.get("fin")) or {}).get("state")
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(config.zone())
        except (TypeError, ValueError):
            return None

    def oven(self) -> dict | None:
        """El horno para el aviso de horno olvidado: None si no hay horno de Home Connect o no se sabe su estado."""
        for a in self.appliances:
            if a["tipo"] == "horno":
                st = self.state(a)
                if st is None:
                    return None
                return {"nombre": a["nombre"], "encendido": st in ("run", "pause", "actionrequired"),
                        "temperatura": self.temperature(a)}
        return None

    def kinds(self) -> set[str]:
        """Los tipos de aparato que se siguen por Home Connect (para no repetirlos con la potencia de ahora.ciclos)."""
        return {a["tipo"] for a in self.appliances if self.state(a) is not None} if not self.error else set()

    # ---------- Para la tablet ----------

    def chips(self, now: datetime) -> list[dict]:
        out = []
        dura = timedelta(hours=float(cfg().get("terminado_dura_h", 4)))
        for a in self.appliances:
            st, name, emoji, aid = self.state(a), a["nombre"], a["emoji"], a["id"]
            if st == "error":
                out.append({"id": f"bosch:error:{aid}", "emoji": emoji, "tipo": "mal", "vista": None,
                            "texto": f"{name}: error, míralo en la app Home Connect"})
            elif st == "actionrequired":
                out.append({"id": f"bosch:accion:{aid}", "emoji": emoji, "tipo": "mal", "vista": None,
                            "texto": f"{name}: necesita que hagas algo"})
            if aid in self.preheated and st in EN_MARCHA:
                temp = self.temperature(a)
                out.append({"id": f"bosch:precalentado:{aid}", "emoji": emoji, "tipo": "termino", "vista": None,
                            "texto": f"{name}: ya está a {round(temp)}°" if temp else f"{name}: ya está caliente"})
            elif st in EN_MARCHA:
                end = self.finish_time(a)
                if a["tipo"] == "horno":
                    temp = self.temperature(a)
                    text = f"{name} encendido" + (f", a {round(temp)}°" if temp else "") + (f" · acaba a las {_hm(end)}" if end else "")
                elif st == "delayedstart":
                    text = f"{name} programado" + (f": termina a las {_hm(end)}" if end else "")
                elif end:
                    mins = max(0, round((end - now).total_seconds() / 60))
                    text = f"{name}: termina a las {_hm(end)} ({'ya casi' if mins < 2 else f'faltan {mins} min'})"
                else:
                    text = f"{name} en marcha"
                if st == "pause":
                    text = f"{name} en pausa"
                out.append({"id": f"bosch:marcha:{aid}", "emoji": emoji, "tipo": "viene", "vista": None, "texto": text})
            since = self.finished.get(aid)
            if since and aid not in self.dismissed and now - since <= dura:
                mins = max(0, round((now - since).total_seconds() / 60))
                hace = "ahora mismo" if mins < 1 else f"hace {mins} min" if mins < 60 else f"hace {mins // 60} h {mins % 60:02d} min"
                out.append({"id": f"bosch:fin:{aid}", "emoji": emoji, "tipo": "termino", "vista": None,
                            "texto": f"{name}: ha terminado, {hace}"})
        return out

    def dismiss(self, chip_id: str) -> bool:
        if not chip_id.startswith("bosch:fin:"):
            return False
        aid = chip_id.removeprefix("bosch:fin:")
        if aid not in self.finished:
            return False
        self.dismissed.add(aid)
        return True

    def alerts(self) -> list[dict]:
        """Los avisos de mantenimiento activos de cada aparato (sal, abrillantador, i-DOS…) para «Avisos»."""
        out = []
        for a in self.appliances:
            for e, key in a["eventos"].items():
                st = self._st(e)
                if key in EVENTO_TERMINADO | EVENTO_PRECALENTADO | EVENTO_IGNORADO or not st or st.get("state") != "present":
                    continue
                out.append({"id": f"bosch:{e}", "texto": f"{a['nombre']}: {_label(st, a['nombre'])}"})
        return out

    def status(self) -> dict:
        return {"activo": cfg()["activo"], "modo": self.mode, "error": self.error,
                "aparatos": [{"nombre": a["nombre"], "tipo": a["tipo"], "estado": self.state(a),
                              "entidades": {r: a[r] for r in ("estado", "fin", "progreso", "puerta", "temperatura") if a.get(r)},
                              "avisos": len(a["eventos"])} for a in self.appliances]}

    async def run(self) -> None:
        while True:
            try:
                await self.poll()
            except Exception:  # noqa: BLE001
                log.exception("Bosch: fallo al leer los aparatos")
            await asyncio.sleep(CADA_S)
