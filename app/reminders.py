"""Recordatorios de Apple (lista de la compra y tareas).

Desde iOS 13 los Recordatorios «actualizados» ya no están en el CalDAV de iCloud: solo los ve un dispositivo Apple.
Así que no se leen desde el servidor: un **Atajo** en el iPhone (o en un Mac) los envía a este servicio con
`POST /api/recordatorios`, y aquí se guardan en disco para que sobrevivan a un reinicio del contenedor.

Formato que acepta (lo más fácil de montar en Atajos):

    {"lista": "Compra", "items": ["Leche", "Pan"]}
    {"lista": "Compra", "items": [{"titulo": "Leche", "notas": "sin lactosa", "vence": "2026-10-25"}]}
    {"lista": "Compra", "items": "Leche\\nPan"}          ← texto, un elemento por línea
    {"listas": [{"lista": "Compra", "items": [...]}, {"lista": "Casa", "items": [...]}]}

Cada envío sustituye la lista entera: lo que no viene es que ya está hecho o se ha borrado.

Lo que se marca como comprado en la tablet (`Marks`) no se borra al momento: se queda tachado hasta que el Atajo lo
recoge (`POST /api/recordatorios/recoger`, en «completar»), lo completa en Recordatorios y envía la lista sin ello.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from .menu import in_list, norm

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "recordatorios.json"
MARKS_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "compra-marcados.json"
MAX_ITEMS = 300
MAX_TEXT = 300


def _text(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:MAX_TEXT] or None


def _item(raw: Any) -> dict | None:
    if isinstance(raw, dict):
        title = _text(raw.get("titulo") or raw.get("title") or raw.get("nombre"))
        if not title:
            return None
        return {"titulo": title, "notas": _text(raw.get("notas") or raw.get("notes")),
                "vence": _text(raw.get("vence") or raw.get("due"))}
    title = _text(raw)
    return {"titulo": title, "notas": None, "vence": None} if title else None


def parse_list(raw: dict) -> tuple[str, list[dict]]:
    name = _text(raw.get("lista") or raw.get("nombre"))
    if not name:
        raise ValueError("Falta «lista» con el nombre de la lista de Recordatorios")
    # Con todo completado, el Atajo puede mandar «items» vacío o null: la lista se queda vacía
    items = raw.get("items") or []
    if isinstance(items, str):
        items = items.splitlines()
    if not isinstance(items, list):
        raise ValueError("«items» tiene que ser una lista o un texto con un elemento por línea")
    parsed = [i for i in (_item(x) for x in items[:MAX_ITEMS]) if i]
    return name, parsed


def parse(payload: Any) -> list[tuple[str, list[dict]]]:
    if not isinstance(payload, dict):
        raise ValueError("Se esperaba un objeto JSON")
    raws = payload["listas"] if isinstance(payload.get("listas"), list) else [payload]
    return [parse_list(r) for r in raws if isinstance(r, dict)]


def _write(path: Path, data: Any) -> None:
    # Escritura atómica: un corte deja el fichero viejo o el nuevo, nunca uno a medias
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        self.lists: dict[str, dict] = {}
        try:
            self.lists = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.lists = {}

    def update(self, payload: Any) -> list[str]:
        updated = []
        for name, items in parse(payload):
            self.lists[name] = {"items": items, "updated": time.time()}
            updated.append(name)
        self._save()
        return updated

    def _save(self) -> None:
        _write(self.path, self.lists)

    def view(self, names: list[str]) -> list[dict]:
        """Las listas configuradas, en su orden; las que aún no han llegado salen vacías y sin fecha."""
        out = []
        for n in names:
            entry = self.lists.get(n)
            out.append({"nombre": n, "items": entry["items"] if entry else [], "updated": entry["updated"] if entry else None})
        return out


class Marks:
    """Lo marcado como comprado en la tablet, hasta que el Atajo lo completa en Recordatorios.

    Cada marca está pendiente o entregada (el Atajo ya la recogió). Cuando llega la lista de la compra: lo que no
    viene ya está hecho (lo completó el Atajo o alguien en el iPhone) y la marca sobra; lo entregado que sigue
    viniendo es que el Atajo no llegó a completarlo y vuelve a pendiente; lo pendiente se queda para la próxima vuelta.
    """

    def __init__(self, path: Path | None = None):
        self.path = path or MARKS_PATH
        self.marks: list[dict] = []
        self.last_collect: dict | None = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.marks = [m for m in saved if isinstance(m, dict) and m.get("titulo")]
        except (OSError, ValueError, TypeError):
            self.marks = []

    def _find(self, title: str) -> dict | None:
        n = norm(title)
        return next((m for m in self.marks if norm(m["titulo"]) == n), None)

    def is_marked(self, title: str) -> bool:
        return self._find(title) is not None

    def toggle(self, title: str) -> bool:
        """Marca o desmarca. Lo que el Atajo ya recogió no se desmarca (ya estará completado en Recordatorios).
        Devuelve si queda marcado."""
        m = self._find(title)
        if m is None:
            self.marks.append({"titulo": title, "entregado": False, "t": time.time()})
        elif m["entregado"]:
            return True
        else:
            self.marks.remove(m)
        _write(self.path, self.marks)
        return m is None

    def forget(self, name: str) -> bool:
        """Quita las marcas de un ingrediente que vuelve a hacer falta: sin esto el Atajo completaría también el nuevo.
        Devuelve si sigue en Recordatorios (alguna marca estaba sin recoger)."""
        gone = [m for m in self.marks if in_list(name, [m["titulo"]])]
        if gone:
            self.marks = [m for m in self.marks if m not in gone]
            _write(self.path, self.marks)
        return any(not m["entregado"] for m in gone)

    def collect(self) -> list[str]:
        """Lo que el Atajo tiene que completar en Recordatorios; queda como entregado."""
        out = [m["titulo"] for m in self.marks if not m["entregado"]]
        for m in self.marks:
            if not m["entregado"]:
                m.update(entregado=True, entregado_t=time.time())
        self.last_collect = {"t": time.time(), "items": len(out)}
        if out:
            _write(self.path, self.marks)
        return out

    def list_arrived(self, titles: list[str]) -> None:
        have = {norm(t) for t in titles}
        before = json.dumps(self.marks)
        kept = []
        for m in self.marks:
            if norm(m["titulo"]) not in have:
                continue
            if m["entregado"]:
                m.update(entregado=False, fallos=m.get("fallos", 0) + 1)
            kept.append(m)
        self.marks = kept
        if json.dumps(self.marks) != before:
            _write(self.path, self.marks)

    def apply(self, lists: list[dict], name: str) -> list[dict]:
        """Señala con «marcado» lo marcado de la lista de la compra."""
        if not self.marks:
            return lists
        return [{**l, "items": [{**i, "marcado": self.is_marked(i["titulo"])} for i in l["items"]]}
                if l["nombre"] == name else l for l in lists]

    def status(self) -> dict:
        """Para /api/salud."""
        return {"pendientes": [m["titulo"] for m in self.marks if not m["entregado"]],
                "entregados": [m["titulo"] for m in self.marks if m["entregado"]],
                "sin_completar": {m["titulo"]: m["fallos"] for m in self.marks if m.get("fallos")},
                "ultima_recogida": self.last_collect}
