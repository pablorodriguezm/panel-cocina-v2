"""Cargador V2C Trydan: carga el Tesla en el tramo de «Mejores horas» (docs/CARGADOR.md).

Con el coche enchufado, el panel pausa el cargador fuera del tramo más barato y lo reanuda al empezar el tramo, el
mismo que enseña «Mejores horas» (lo que le falta a la batería hasta su límite, a la potencia de cada periodo).
- Directo al Trydan por su API local (config.yaml «cargador.ip»): `GET /RealTimeData` para saber si hay coche
  (`ChargeState`: 0 sin coche, 1 conectado, 2 cargando) y si está en pausa (`Paused`), y `GET /write/Paused=1|0`
  para pausar o reanudar. Si el Trydan no contesta, de respaldo por Home Assistant: el interruptor «Pausar sesión»
  de la integración V2C («cargador.pausa», encendido = en pausa). La tablet solo elige entre automático, «cargar ya»
  y no tocar nada.
- Bloqueado («Bloquear EVSE», `Locked`), el Trydan no carga aunque no esté en pausa: al reanudar, el panel también lo
  desbloquea (`/write/Locked=0` o, de respaldo, «cargador.bloqueo» apagado). Para esperar solo pausa, nunca bloquea.
- Mientras el tramo no ha empezado se recalcula (a las 20:30 sale el precio de mañana y puede haber uno mejor); en
  cuanto empieza, queda fijo hasta su final más un margen. Si al acabar aún le falta, se busca el siguiente tramo.
- Sin tramo barato (p. ej. por la tarde, sin el precio de mañana) se queda en pausa esperando.
- Solo manda una orden cuando cambia lo que quiere: si alguien reanuda o pausa desde la app de V2C, el panel no se
  pelea con él hasta el siguiente cambio (empieza o acaba el tramo, o se desenchufa).
- Al desenchufar, deja el cargador sin pausa: si el panel se cae, el coche carga como siempre al enchufarlo.
- Solo con el Tesla: en automático actúa si el Tesla está en casa (coche.entidades.ubicacion en «home») y dice que
  tiene el cable puesto (coche.entidades.enchufado). Si no consta (otro coche, o el Tesla sin datos), no toca nada:
  ni pausa ni desbloquea. «Cargar ya» sí vale para cualquier coche, porque lo pulsa alguien. Una vez confirmado,
  vale hasta desenchufar: el Tesla dormido puede dejar de dar datos a mitad de la noche.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile

import httpx
from datetime import datetime, timedelta
from pathlib import Path
from typing import Awaitable, Callable

from . import config

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "cargador.json"
LOG = logging.getLogger("panel.cargador")
STEP_S = 30
DEFAULTS = {"nombre": "Cargador", "margen_min": 10}
OFF_STATES = ("unavailable", "unknown", None)
TIMEOUT = 5


def cfg() -> dict | None:
    """La sección «cargador», con «ip» (directo), «pausa» (Home Assistant) o las dos; si no, None."""
    c = config.load().get("cargador")
    if not isinstance(c, dict):
        return None
    c = {**DEFAULTS, **c}
    if not str(c.get("pausa") or "").startswith("switch."):
        c["pausa"] = None
    c["ip"] = str(c.get("ip") or "").strip() or None
    return c if c["ip"] or c["pausa"] else None


def _on(st: dict | None) -> bool | None:
    if not st or st.get("state") in OFF_STATES:
        return None
    return str(st["state"]).lower() in ("on", "true", "connected", "plugged_in", "charging")


def is_tesla(car: dict | None) -> bool:
    """¿Lo enchufado es el Tesla? Con las entidades que haya en config.yaml: en casa y con el cable puesto.
    Sin ninguna de las dos configurada, se da por hecho (como antes); configurada pero sin dato, no."""
    ent = (config.load().get("coche") or {}).get("entidades") or {}
    checks = []
    if ent.get("ubicacion"):
        checks.append((car or {}).get("en_casa") is True)
    if ent.get("enchufado"):
        checks.append((car or {}).get("enchufado") is True)
    return all(checks)


def desired(now: datetime, plugged: bool | None, auto: bool, forced: bool, plan: dict | None,
            margin_min: float, tesla: bool = True) -> tuple[str | None, str]:
    """Qué quiere el panel: «carga», «pausa» o None (no tocar), y por qué (para la tablet)."""
    if not plugged:
        return None, "desconectado"
    if not auto:
        return None, "manual"
    if forced:
        return "carga", "cargar_ya"
    if not tesla:
        return None, "no_es_el_tesla"
    if not plan:
        return "pausa", "esperando"
    if plan.get("completa"):
        return "pausa", "completa"
    start, end = datetime.fromisoformat(plan["inicio"]), datetime.fromisoformat(plan["fin"])
    if start <= now < end + timedelta(minutes=margin_min):
        return "carga", "cargando"
    return "pausa", "programado"


def plan_from(rec: dict | None) -> dict | None:
    """El plan a partir de la recomendación «coche» de energy.summary."""
    if not rec:
        return None
    if (rec.get("carga") or {}).get("completa"):
        return {"completa": True}
    t = rec.get("tramo")
    if not t:
        return None
    c = rec.get("coste") or {}
    return {"inicio": t["start"], "fin": t["end"], "eur_kwh": t.get("avg_eur_kwh"), "kwh": c.get("kwh"),
            "eur": c.get("eur"), "bateria": (rec.get("carga") or {}).get("bateria"),
            "limite": (rec.get("carga") or {}).get("limite")}


class Charger:
    """`recommendation`: devuelve la recomendación «coche» de «Mejores horas» (o None)."""

    def __init__(self, ha, recommendation: Callable[[], Awaitable[dict | None]], path: Path | None = None,
                 clock: Callable[[], datetime] | None = None, client: httpx.AsyncClient | None = None,
                 car: Callable[[], Awaitable[dict | None]] | None = None):
        self.ha = ha
        self.car = car              # datos del Tesla (en casa, enchufado), para no actuar con otros coches
        self.client = client        # para hablar directo con el Trydan (None: solo Home Assistant)
        self.recommendation = recommendation
        self.path = path or DATA_PATH
        self.clock = clock or (lambda: datetime.now(config.zone()).replace(tzinfo=None))
        self.auto = True
        self.forced = False
        self.plan: dict | None = None
        self.fixed = False          # el tramo ya ha empezado: no se recalcula hasta que acabe
        self.sent: str | None = None
        self.tesla = False          # confirmado que lo enchufado es el Tesla en casa (hasta desenchufar)
        self.plugged: bool | None = None
        self.paused: bool | None = None
        self.locked: bool | None = None
        self.reason = "desconectado"
        self.status: dict = {"error": None, "ultima_orden": None, "via": None, "error_directo": None}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.auto, self.forced = bool(d.get("automatico", True)), bool(d.get("forzar", False))
            self.plan, self.fixed, self.sent = d.get("plan"), bool(d.get("fijo")), d.get("enviado")
            self.tesla = bool(d.get("tesla"))
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".cargador-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"automatico": self.auto, "forzar": self.forced, "plan": self.plan, "fijo": self.fixed,
                           "enviado": self.sent, "tesla": self.tesla}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            LOG.warning("No se puede guardar el estado del cargador: %s", e)

    async def _read_direct(self, c: dict) -> None:
        r = await self.client.get(f"http://{c['ip']}/RealTimeData", timeout=TIMEOUT)
        r.raise_for_status()
        d = r.json()
        self.plugged = int(d["ChargeState"]) in (1, 2)
        self.paused = int(d["Paused"]) == 1
        self.locked = int(d.get("Locked", 0)) == 1

    async def _read_ha(self, c: dict) -> None:
        """Enchufado (el sensor del cargador o, si no hay, el del coche) y si está en pausa."""
        car_plug = ((config.load().get("coche") or {}).get("entidades") or {}).get("enchufado")
        plug = c.get("conectado") or car_plug
        lock = c.get("bloqueo")
        st = await self.ha.states([c["pausa"]] + ([plug] if plug else []) + ([lock] if lock else []))
        self.paused = _on(st.get(c["pausa"]))
        self.plugged = _on(st.get(plug)) if plug else None
        self.locked = _on(st.get(lock)) if lock else None

    def _direct(self, c: dict) -> bool:
        return bool(c["ip"]) and self.client is not None

    def _ha(self, c: dict) -> bool:
        return bool(c["pausa"]) and self.ha is not None

    async def _read(self, c: dict) -> None:
        """Directo al Trydan; si no contesta, por Home Assistant."""
        if self._direct(c):
            try:
                await self._read_direct(c)
                self.status["via"], self.status["error_directo"] = "directo", None
                return
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
                self.status["error_directo"] = f"{c['ip']}: {e or type(e).__name__}"
                if not self._ha(c):
                    raise RuntimeError(f"El Trydan ({c['ip']}) no contesta: {e or type(e).__name__}") from e
                LOG.warning("Trydan sin respuesta, por Home Assistant: %s", e)
        if self._ha(c):
            await self._read_ha(c)
            self.status["via"] = "home_assistant"

    async def _write(self, c: dict, key: str, value: int, entity: str | None) -> None:
        """Una orden al Trydan («Paused» o «Locked»): directa y, si no contesta, por el interruptor de HA."""
        if self._direct(c):
            try:
                r = await self.client.get(f"http://{c['ip']}/write/{key}={value}", timeout=TIMEOUT)
                r.raise_for_status()
                self.status["via"], self.status["error_directo"] = "directo", None
                return
            except httpx.HTTPError as e:
                self.status["error_directo"] = f"{c['ip']}: {e or type(e).__name__}"
                if not (entity and self.ha is not None):
                    raise RuntimeError(f"El Trydan ({c['ip']}) no contesta: {e or type(e).__name__}") from e
        if entity and self.ha is not None:
            await self.ha.call("switch", "turn_on" if value else "turn_off", {"entity_id": entity})
            self.status["via"] = "home_assistant"

    async def _send(self, c: dict, want: str) -> None:
        if want == "carga" and self.locked:  # bloqueado no carga aunque se quite la pausa
            await self._write(c, "Locked", 0, c.get("bloqueo"))
            self.locked = False
        await self._write(c, "Paused", 1 if want == "pausa" else 0, c["pausa"])
        if want == "carga" and c.get("despertar") and self.ha is not None:  # el Tesla, por si se durmió en la pausa
            await self.ha.call("switch", "turn_on", {"entity_id": c["despertar"]})
        self.paused = want == "pausa"
        self.sent = want
        self.status["ultima_orden"] = {"orden": want, "hora": self.clock().isoformat(timespec="seconds")}
        LOG.info("Cargador: %s (%s)", want, self.reason)

    async def step(self) -> None:
        c = cfg()
        if not c:
            return
        now = self.clock()
        await self._read(c)
        if self.plugged is None:
            self.reason = "sin_datos"  # sensor sin datos: no se toca nada
            return
        if not self.plugged:
            # Desenchufado: se olvida el plan (y «cargar ya») y se quita la pausa que haya puesto el panel
            self.plan, self.forced, self.fixed, self.reason = None, False, False, "desconectado"
            self.tesla = False
            if self.sent == "pausa":
                await self._send(c, "carga")
            self.sent = None  # al enchufar, sesión nueva
            self._save()
            return
        if self.plan and self.fixed and not self.plan.get("completa"):
            end = datetime.fromisoformat(self.plan["fin"]) + timedelta(minutes=float(c["margen_min"]))
            if now >= end:
                self.plan, self.fixed = None, False
        if not self.fixed:
            self.plan = plan_from(await self.recommendation())
            if self.plan and not self.plan.get("completa") and datetime.fromisoformat(self.plan["inicio"]) <= now:
                self.fixed = True
        self.tesla = self.tesla or (is_tesla(await self.car()) if self.car else True)
        tesla = self.tesla
        want, self.reason = desired(now, self.plugged, self.auto, self.forced, self.plan, float(c["margen_min"]), tesla)
        if want and want != self.sent:
            if (want == "pausa") == self.paused and not (want == "carga" and self.locked):
                self.sent = want  # ya está así: no hace falta orden
            else:
                await self._send(c, want)
        self._save()

    async def run(self) -> None:
        while True:
            try:
                await self.step()
                self.status["error"] = None
            except Exception as e:  # noqa: BLE001 — un fallo de HA no puede parar el bucle
                self.status["error"] = str(e)
                LOG.warning("Cargador: %s", e)
            await asyncio.sleep(STEP_S)

    # ---------- Para la tablet ----------

    async def set_mode(self, mode: str) -> None:
        """automatico: el panel decide; cargar_ya: carga hasta desenchufar; manual: el panel no toca el cargador."""
        c = cfg()
        if not c:
            raise ValueError("No hay cargador en config.yaml")
        if mode == "automatico":
            self.auto, self.forced = True, False
        elif mode == "cargar_ya":
            if not self.plugged:
                raise ValueError("El coche no está enchufado")
            self.auto, self.forced = True, True
        elif mode == "manual":
            self.auto, self.forced = False, False
            if self.sent == "pausa":  # al dejar de mandar, se quita la pausa que pusiera el panel
                await self._send(c, "carga")
            self.sent = None
        else:
            raise ValueError("Modo desconocido")
        self._save()
        await self.step()

    def view(self) -> dict | None:
        c = cfg()
        if not c:
            return None
        return {"nombre": c["nombre"], "automatico": self.auto, "cargar_ya": self.forced, "enchufado": self.plugged,
                "en_pausa": self.paused, "bloqueado": self.locked, "estado": self.reason, "plan": self.plan, "error": self.status["error"],
                "via": self.status["via"]}

    def health(self) -> dict:
        c = cfg()
        return {"configurado": c is not None, "ip": c and c["ip"], "entidad_respaldo": c and c["pausa"], **self.status,
                "estado": self.reason, "automatico": self.auto}
