"""Mantenimiento de la casa: lo que se repite cada tantos meses y se olvida (docs/MANTENIMIENTO.md).

El filtro de la campana, los del Daikin, la revisión de la caldera… Cada cosa tiene cada cuánto toca, la próxima fecha
y quién la hizo las últimas veces. La primera vez sale ya con la lista de `mantenimiento.yaml` (`Store.seed`); después
se añaden, se cambian y se dan por hechas desde el panel (vista Tareas) y viven en el servidor, como las notas. Al llegar su fecha salen en «Ahora importa» (`chips`) hasta que alguien las hace o las
pospone.
"""
from __future__ import annotations

import calendar
import json
import os
import secrets
import tempfile
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import config

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "mantenimiento.json"
INICIAL = Path(__file__).with_name("mantenimiento.yaml")
UNIDADES = {"semanas": 52, "meses": 60}   # y lo máximo de cada una
MAX_COSAS = 60
MAX_NOMBRE = 80
MAX_HECHOS = 20        # las últimas veces que se guardan de cada cosa
POSPONER_DIAS = 7


def add_interval(day: date, n: int, unit: str) -> date:
    """`n` semanas o meses después. El 31 más un mes es el último día del mes siguiente."""
    if unit == "semanas":
        return day + timedelta(weeks=n)
    months = day.year * 12 + day.month - 1 + n
    y, m = divmod(months, 12)
    return date(y, m + 1, min(day.day, calendar.monthrange(y, m + 1)[1]))


def _fields(nombre, cada, unidad, proxima, today: date) -> dict:
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        raise ValueError("Falta el nombre")
    if len(nombre) > MAX_NOMBRE:
        raise ValueError(f"Como mucho {MAX_NOMBRE} caracteres")
    if not isinstance(unidad, str) or unidad not in UNIDADES:
        raise ValueError("Se repite cada tantas semanas o meses")
    if isinstance(cada, bool) or not isinstance(cada, int) or not 1 <= cada <= UNIDADES[unidad]:
        raise ValueError(f"Entre 1 y {UNIDADES[unidad]} {unidad}")
    if proxima:
        try:
            day = date.fromisoformat(str(proxima))
        except ValueError:
            raise ValueError("La próxima fecha no es válida") from None
        if not 2000 <= day.year <= today.year + 20:
            raise ValueError("La próxima fecha no es válida")
    else:
        day = add_interval(today, cada, unidad)
    return {"nombre": nombre, "cada": cada, "unidad": unidad, "proxima": day.isoformat()}


def _valid(item) -> bool:
    """Una cosa del fichero que se puede usar: lo que no, se deja fuera en vez de romper el panel."""
    try:
        _fields(item["nombre"], item["cada"], item["unidad"], item["proxima"], date.today())
        return bool(item["id"]) and isinstance(item["hechos"], list) and all(date.fromisoformat(h["fecha"]) for h in item["hechos"])
    except (KeyError, TypeError, ValueError):
        return False


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        items = data.get("cosas") if isinstance(data, dict) else None
        self.items: list[dict] = [i for i in items if _valid(i)] if isinstance(items, list) else []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".mantenimiento-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"cosas": self.items}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def seed(self, today: date) -> None:
        """La lista de partida, solo si aún no hay fichero: si se vacía desde el panel, no vuelve. `estimada` guarda la
        fecha puesta a ojo, para avisar de ello en la ficha mientras siga siendo esa; las que se saben, no la llevan."""
        if self.path.exists():
            return
        for i in yaml.safe_load(INICIAL.read_text(encoding="utf-8")):
            day = date.fromisoformat(str(i["proxima"]))
            guess = i.get("estimada", True)
            while guess and day < today:
                day = add_interval(day, i["cada"], i["unidad"])
            fields = _fields(i["nombre"], i["cada"], i["unidad"], day, today)
            self.items.append({"id": secrets.token_hex(4), **fields, "hechos": [], "nota": i["nota"],
                               "estimada": fields["proxima"] if guess else None})
        self._save()

    def _get(self, item_id: str) -> dict:
        found = next((i for i in self.items if i["id"] == item_id), None)
        if found is None:
            raise KeyError(item_id)
        return found

    def add(self, nombre, cada, unidad, proxima, today: date) -> dict:
        fields = _fields(nombre, cada, unidad, proxima, today)
        if len(self.items) >= MAX_COSAS:
            raise ValueError(f"Ya hay {MAX_COSAS} cosas: quita alguna antes")
        item = {"id": secrets.token_hex(4), **fields, "hechos": []}
        self.items.append(item)
        self._save()
        return item

    def edit(self, item_id: str, nombre, cada, unidad, proxima, today: date) -> dict:
        item = self._get(item_id)
        item.update(_fields(nombre, cada, unidad, proxima, today))
        self._save()
        return item

    def remove(self, item_id: str) -> None:
        self.items.remove(self._get(item_id))
        self._save()

    def done(self, item_id: str, usuario, today: date) -> dict:
        """Hecho hoy: la próxima se cuenta desde hoy, no desde la fecha en que tocaba. Guarda la que había, para
        poder deshacerlo."""
        item = self._get(item_id)
        who = str(usuario) if usuario and config.user(str(usuario)) else None
        item["hechos"] = (item["hechos"] + [{"fecha": today.isoformat(), "usuario": who, "tocaba": item["proxima"]}])[-MAX_HECHOS:]
        item["proxima"] = add_interval(today, item["cada"], item["unidad"]).isoformat()
        self._save()
        return item

    def undo(self, item_id: str) -> dict:
        """Quita la última vez y vuelve a la fecha en que tocaba."""
        item = self._get(item_id)
        if not item["hechos"]:
            raise ValueError("No hay nada que deshacer")
        last = item["hechos"].pop()
        item["proxima"] = last.get("tocaba") or last["fecha"]
        self._save()
        return item

    def postpone(self, item_id: str, today: date) -> dict:
        """Una semana más: desde hoy si ya tocaba, o desde su fecha si aún no."""
        item = self._get(item_id)
        item["proxima"] = (max(date.fromisoformat(item["proxima"]), today) + timedelta(days=POSPONER_DIAS)).isoformat()
        self._save()
        return item

    def due(self, today: date) -> list[dict]:
        return [i for i in self.view()["cosas"] if i["proxima"] <= today.isoformat()]

    def view(self) -> dict:
        return {"cosas": sorted(self.items, key=lambda i: (i["proxima"], i["nombre"].casefold())), "max_nombre": MAX_NOMBRE}


def chips(store: Store, today: date) -> list[dict]:
    """Lo que ya toca, para «Ahora importa»: una sola cosa con su nombre; si son varias, en un solo chip."""
    due = store.due(today)
    if not due:
        return []
    base = {"id": "mantenimiento", "emoji": "🔧", "tipo": "viene", "vista": "tareas"}
    if len(due) > 1:
        first, second = due[0]["nombre"], due[1]["nombre"]
        names = f"{first} y {second}" if len(due) == 2 else f"{first}, {second} y {len(due) - 2} más"
        return [{**base, "texto": f"Mantenimiento: {names}"}]
    days = (today - date.fromisoformat(due[0]["proxima"])).days
    when = "toca hoy" if days == 0 else "tocaba ayer" if days == 1 else f"tocaba hace {days} días"
    return [{**base, "texto": f"{due[0]['nombre']}: {when}"}]
