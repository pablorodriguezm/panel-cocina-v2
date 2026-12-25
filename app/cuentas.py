"""Cuentas atrás: cuánto falta para los eventos marcados del calendario de los dos (docs/CUENTAS-ATRAS.md).

Se marcan en el propio calendario de Apple, poniendo ⏳ en el título («⏳ Viaje a Lisboa»): el panel solo los enseña.
El calendario normal del panel llega a tres semanas; aquí se mira un año entero, así que va aparte y en segundo plano,
cada cuarto de hora, para que una consulta larga no retrase lo demás.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta

from . import config

log = logging.getLogger("panel.cuentas")

DEFAULTS = {"marcas": ["⏳", "⌛"], "dias": 365}
MAX = 12
CADA_S = 15 * 60
REINTENTO_S = 5 * 60
TIMEOUT_S = 60      # un año de iCloud a través de Home Assistant tarda más que las tres semanas de siempre


def cfg() -> dict:
    c = config.load().get("cuentas_atras")
    if c is False:
        return {**DEFAULTS, "marcas": []}
    return {**DEFAULTS, **(c if isinstance(c, dict) else {})}


def marks() -> list[str]:
    m = cfg()["marcas"]
    return [str(x) for x in (m if isinstance(m, list) else [m]) if x]


def _clean(title: str, used: list[str]) -> str:
    """El título sin la marca (ni el selector de emoji que añade a veces el teclado del iPhone)."""
    for m in used:
        title = title.replace(m, " ")
    return " ".join(title.replace("\ufe0f", "").split()).strip(" -–:·")


def build(events: list[dict], today: date, used: list[str]) -> list[dict]:
    """[{"titulo", "fecha", "hora"}] de los eventos marcados desde hoy, del más cercano al más lejano. De uno que se
    repite (un cumpleaños), solo el siguiente. `events`: los de la API de calendarios de Home Assistant."""
    out: dict[str, dict] = {}
    for ev in events:
        title = str(ev.get("summary") or "")
        if not any(m in title for m in used):
            continue
        start = ev.get("start") or {}
        if start.get("date"):
            day, hour = date.fromisoformat(start["date"]), None
        elif start.get("dateTime"):
            at = datetime.fromisoformat(start["dateTime"])
            at = at.astimezone(config.zone()) if at.tzinfo else at
            day, hour = at.date(), f"{at:%H:%M}"
        else:
            continue
        if day < today:  # ya ha empezado: no queda nada que contar
            continue
        item = {"titulo": _clean(title, used) or "Sin título", "fecha": day.isoformat(), "hora": hour}
        key = item["titulo"].casefold()
        if key not in out or (item["fecha"], hour or "") < (out[key]["fecha"], out[key]["hora"] or ""):
            out[key] = item
    return sorted(out.values(), key=lambda i: (i["fecha"], i["hora"] or ""))[:MAX]


class Countdowns:
    def __init__(self, ha=None):
        self.ha = ha
        self.items: list[dict] = []
        self.error: str | None = None
        self.updated: str | None = None

    def configured(self) -> bool:
        return bool(marks() and (config.load().get("calendario") or {}).get("entidad"))

    async def refresh(self) -> None:
        now = datetime.now(config.zone())
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        try:
            events = await self.ha.calendar(config.load()["calendario"]["entidad"], start,
                                            start + timedelta(days=int(cfg()["dias"]) + 1), timeout=TIMEOUT_S)
            self.items = build(events, now.date(), marks())
            self.error, self.updated = None, now.isoformat(timespec="seconds")
        except Exception as e:  # noqa: BLE001 — se queda lo último y se reintenta
            self.error = str(e) or e.__class__.__name__
            log.warning("Cuentas atrás: %s", self.error)

    async def run(self) -> None:
        while True:
            await self.refresh()
            await asyncio.sleep(REINTENTO_S if self.error else CADA_S)

    def view(self) -> list[dict]:
        today = datetime.now(config.zone()).date().isoformat()
        return [i for i in self.items if i["fecha"] >= today]

    def status(self) -> dict:
        return {"configurado": self.configured(), "eventos": len(self.items), "actualizado": self.updated, "error": self.error}
