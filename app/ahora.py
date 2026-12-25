"""«Ahora importa»: lo que pide atención en este momento, en una franja de Hoy y del bloqueo (docs/AHORA.md).

Solo sale lo que aplica ahora; sin nada, la franja no ocupa sitio. Cada chip es
{"id", "emoji", "texto", "tipo", "vista", "quitable"}:
- tipo: «mal» (algo va mal), «termino» (algo ha terminado) o «viene» (algo está a punto). Es el orden en que salen.
- vista: la vista con más detalle («energia», «tiempo»…), o None.
- quitable: si se puede dar por visto antes de tiempo (solo los «ha terminado»). Tocar un chip ya no lo quita: abre
  la lista de «Ahora importa» con el texto entero, y ahí está «Ya lo he visto». Mientras está vigente, sale siempre.

Usa solo lo que el panel ya tiene (luz, coche, tiempo, mantenimiento de la casa), los electrodomésticos Bosch de Home Connect (app/bosch.py:
en marcha, terminado, error, horno precalentado) y, para los aparatos que no van por Home Connect, la potencia de
`ahora.ciclos` que lee el servidor cada 30 s.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from . import config, consumption

log = logging.getLogger("panel.ahora")

ORDEN = {"mal": 0, "termino": 1, "viene": 2}
CADA_S = 30


def cfg() -> dict:
    return config.load().get("ahora") or {}


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---------- Luz: empieza el tramo barato ----------

def cheap_window(luz: dict | None, now: datetime) -> list[dict]:
    """El tramo barato de un electrodoméstico (no el coche: ese lo programa el cargador) empieza en unos minutos o
    acaba de empezar. Los que empiezan a la vez van en un solo chip."""
    antes = _int(cfg().get("tramo_aviso_min"), 15)
    if antes <= 0 or not luz:
        return []
    now = now.replace(tzinfo=None)
    by_start: dict[datetime, list[dict]] = {}
    for r in luz.get("recommendations") or []:
        if r.get("id") == "coche" or not r.get("tramo"):
            continue
        start = datetime.fromisoformat(r["tramo"]["start"])
        # Desde `antes` minutos antes hasta 15 min después de su hora en punto. Un tramo que empieza «ya» (a las 15:49)
        # empieza a la hora que marca el reloj y se mueve con él: se cuenta desde las 15:00, como antes
        hour = start.replace(minute=0)
        if start - timedelta(minutes=antes) <= now < hour + timedelta(minutes=15):
            by_start.setdefault(start, []).append(r)
    out = []
    for start, recs in sorted(by_start.items()):
        names = [r["nombre"].lower() for r in recs]
        quien = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]
        mins = round((start - now).total_seconds() / 60)
        cuando = f"en {mins} min" if mins > 0 else "ya"
        end = datetime.fromisoformat(recs[0]["tramo"]["end"])
        out.append({"id": f"tramo:{start:%Y%m%d%H}", "emoji": recs[0].get("emoji") or "⚡", "tipo": "viene", "vista": "energia",
                    "texto": f"Luz barata {cuando} para {quien}: {start:%H:%M}–{end:%H:%M}"})
    return out


# ---------- Coche: poca batería y sin enchufar ----------

def low_car(car: dict | None) -> list[dict]:
    umbral = _int(cfg().get("coche_bajo"), 30)
    if umbral <= 0 or not car or car.get("bateria") is None:
        return []
    # Solo si se sabe que no está enchufado y no se sabe que esté fuera (fuera de casa, sin enchufar es lo normal)
    if car["bateria"] >= umbral or car.get("enchufado") is not False or car.get("en_casa") is False:
        return []
    return [{"id": "coche:bajo", "emoji": "🔋", "tipo": "mal", "vista": "energia",
             "texto": f"{car.get('nombre') or 'El coche'} al {round(car['bateria'])} % y sin enchufar"}]


# ---------- Tiempo: lluvia en las próximas horas ----------

def rain(weather: dict | None, now: datetime) -> list[dict]:
    c = cfg().get("lluvia") or {}
    umbral, horas = _int(c.get("umbral"), 60), _int(c.get("horas"), 12)
    hourly = (weather or {}).get("hourly") or {}
    times, probs = hourly.get("time") or [], hourly.get("precipitation_probability") or []
    if umbral <= 0 or not times:
        return []
    now = now.replace(tzinfo=None)
    this_hour = now.replace(minute=0, second=0, microsecond=0)
    for t, p in zip(times, probs):
        at = datetime.fromisoformat(t)  # Open-Meteo, ya en la hora local (se le pide la zona)
        if at < this_hour or p is None:
            continue
        if at > now + timedelta(hours=horas):
            break
        if p >= umbral:
            cuando = "ahora" if at == this_hour else f"a las {at:%H:%M}" if at.date() == now.date() else f"mañana a las {at:%H:%M}"
            return [{"id": "lluvia", "emoji": "☔", "tipo": "viene", "vista": "tiempo",
                     "texto": f"Lluvia {cuando} ({p} %): paraguas"}]
    return []


# ---------- Electrodomésticos: ciclo terminado ----------

def cycle_devices() -> list[dict]:
    """Los aparatos de `ahora.ciclos`, con los valores por defecto."""
    out = []
    for d in cfg().get("ciclos") or []:
        if not isinstance(d, dict) or not d.get("entidad"):
            continue
        out.append({"entidad": d["entidad"], "nombre": d.get("nombre") or d["entidad"], "emoji": d.get("emoji") or "✅",
                    "umbral_w": float(d.get("umbral_w", 10)), "minimo_min": float(d.get("minimo_min", 10)),
                    "pausa_min": float(d.get("pausa_min", 15))})
    return out


class Cycles:
    """Sigue la potencia de cada aparato y avisa cuando termina un ciclo de verdad.

    - En marcha: por encima de `umbral_w`.
    - Ciclo de verdad: ha estado en marcha al menos `minimo_min` en total (que un piloto o un pico no cuenten).
    - Terminado: lleva `pausa_min` por debajo del umbral (el secado del lavavajillas tiene pausas largas a 0 W).
    - El chip dura `dura_h` horas (por defecto 3) o hasta que alguien lo toca.
    """

    def __init__(self, ha=None):
        self.ha = ha
        self.track: dict[str, dict] = {}      # entidad → {"desde", "ultima", "en_marcha_s", "bajo_desde"}
        self.done: dict[str, dict] = {}       # entidad → {"nombre", "emoji", "cuando"}
        self.error: str | None = None

    def feed(self, now: datetime, watts: dict[str, float | None], devices: list[dict] | None = None) -> None:
        for d in devices if devices is not None else cycle_devices():
            e, w = d["entidad"], watts.get(d["entidad"])
            t = self.track.get(e)
            if w is None:  # sin dato: no se decide nada
                continue
            if w > d["umbral_w"]:
                if t is None:
                    t = self.track[e] = {"desde": now, "ultima": now, "en_marcha_s": 0.0}
                    self.done.pop(e, None)  # empieza otro: el «terminado» anterior ya no vale
                else:
                    if t.get("bajo_desde") is None:
                        t["en_marcha_s"] += (now - t["ultima"]).total_seconds()
                    t["bajo_desde"] = None
                    t["ultima"] = now
                continue
            if t is None:
                continue
            if t.get("bajo_desde") is None:
                t["en_marcha_s"] += (now - t["ultima"]).total_seconds()
                t["bajo_desde"] = now
            t["ultima"] = now
            if now - t["bajo_desde"] >= timedelta(minutes=d["pausa_min"]):
                del self.track[e]
                if t["en_marcha_s"] >= d["minimo_min"] * 60:
                    self.done[e] = {"nombre": d["nombre"], "emoji": d["emoji"], "cuando": t["bajo_desde"]}

    def chips(self, now: datetime) -> list[dict]:
        dura = timedelta(hours=_int(cfg().get("terminado_dura_h"), 3))
        out = []
        for e, f in list(self.done.items()):
            if now - f["cuando"] > dura:
                del self.done[e]
                continue
            mins = max(0, round((now - f["cuando"]).total_seconds() / 60))
            hace = "ahora mismo" if mins < 1 else f"hace {mins} min" if mins < 60 else f"hace {mins // 60} h {mins % 60:02d} min"
            out.append({"id": f"ciclo:{e}", "emoji": f["emoji"], "tipo": "termino", "vista": None,
                        "texto": f"{f['nombre']}: ha terminado, {hace}"})
        return out

    def dismiss(self, chip_id: str) -> bool:
        return self.done.pop(chip_id.removeprefix("ciclo:"), None) is not None

    async def poll(self) -> None:
        devices = cycle_devices()
        if not devices or self.ha is None:
            return
        try:
            states = await self.ha.states([d["entidad"] for d in devices])
            self.error = None
        except Exception as e:  # noqa: BLE001  (Home Assistant caído: se reintenta en la siguiente vuelta)
            self.error = str(e) or e.__class__.__name__
            return
        self.feed(datetime.now(config.zone()), {e: consumption._watts(st) for e, st in states.items()}, devices)

    async def run(self) -> None:
        while True:
            try:
                await self.poll()
            except Exception:  # noqa: BLE001
                log.exception("Ahora: fallo al leer los aparatos")
            await asyncio.sleep(CADA_S)


# Los únicos que se pueden dar por vistos (POST /api/ahora/visto): los «ha terminado»
QUITABLES = ("ciclo:", "bosch:fin:")


def build(now: datetime, *, luz: dict | None, car: dict | None, weather: dict | None, cycles: Cycles,
          bosch=None, maintenance: list[dict] | None = None) -> list[dict]:
    """`bosch`: los electrodomésticos de Home Connect (app/bosch.py). Un aparato que se sigue por Home Connect no se
    repite con su potencia de `ahora.ciclos` (la potencia queda de reserva si Home Connect no contesta).
    `maintenance`: lo que ya toca de app/mantenimiento.py, al final."""
    cycle_chips = cycles.chips(now)
    if bosch is not None:
        from .bosch import _kind
        covered = bosch.kinds()
        names = {d["entidad"]: d["nombre"] for d in cycle_devices()}
        cycle_chips = [c for c in cycle_chips if _kind(names.get(c["id"].removeprefix("ciclo:"), ""), set())[0] not in covered]
        cycle_chips += bosch.chips(now)
    chips = low_car(car) + cycle_chips + cheap_window(luz, now) + rain(weather, now) + (maintenance or [])
    for c in chips:
        c["quitable"] = c["id"].startswith(QUITABLES)
    return sorted(chips, key=lambda c: ORDEN[c["tipo"]])
