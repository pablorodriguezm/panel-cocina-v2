"""Notas: un tablón para dejarse recados en la cocina (vista Tareas).

Viven en el servidor (como los temporizadores), así que se ven igual en la tablet y en el móvil y siguen tras un
reinicio. Cada nota guarda quién la dejó (el usuario que ha entrado), un color de pósit y cuándo. Solo se escriben y
se quitan desde el panel: no van a Recordatorios ni a ningún otro sitio.

También se guarda hasta qué nota ha visto cada uno («vistas»): al entrar, el panel avisa de las notas de la otra
persona que aún no ha visto. Como está en el servidor, lo leído en el móvil ya no se avisa en la tablet.
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import time
from pathlib import Path

from . import config

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "notas.json"
COLORES = ("amarillo", "rosa", "verde", "azul")
MAX_NOTAS = 40
MAX_TEXTO = 300


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        notes, seen = data.get("notas"), data.get("vistas")
        self.notes: list[dict] = [n for n in notes if isinstance(n, dict) and n.get("id")] if isinstance(notes, list) else []
        # Por usuario, la hora de la nota más nueva que ha visto
        self.seen: dict[str, float] = ({str(k): float(v) for k, v in seen.items() if isinstance(v, (int, float))}
                                       if isinstance(seen, dict) else {})

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".notas-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"notas": self.notes, "vistas": self.seen}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add(self, texto, autor=None, color=None) -> dict:
        texto = str(texto or "").strip()
        if not texto:
            raise ValueError("La nota está vacía")
        if len(texto) > MAX_TEXTO:
            raise ValueError(f"Como mucho {MAX_TEXTO} caracteres")
        if len(self.notes) >= MAX_NOTAS:
            raise ValueError(f"Ya hay {MAX_NOTAS} notas: quita alguna antes")
        autor = str(autor) if autor and config.user(str(autor)) else None
        note = {"id": secrets.token_hex(4), "texto": texto, "autor": autor,
                "color": color if color in COLORES else COLORES[0], "creada": time.time()}
        self.notes.append(note)
        self._save()
        return note

    def remove(self, note_id: str) -> None:
        before = len(self.notes)
        self.notes = [n for n in self.notes if n["id"] != note_id]
        if len(self.notes) == before:
            raise KeyError(note_id)
        self._save()

    def mark_seen(self, usuario, hasta=None) -> None:
        """`usuario` ha visto el tablón hasta la nota creada a la hora `hasta` (la más nueva que tenía en pantalla; si
        falta, hasta ahora). Con `hasta`, una nota que llegue mientras tanto sigue contando como nueva."""
        if not usuario or not config.user(str(usuario)):
            raise ValueError("Usuario desconocido")
        until = time.time() if hasta is None else min(float(hasta), time.time())
        if until > self.seen.get(str(usuario), 0):  # nunca hacia atrás (y un NaN no pasa)
            self.seen[str(usuario)] = until
            self._save()

    def view(self) -> dict:
        # Las más nuevas, primero
        return {"notas": sorted(self.notes, key=lambda n: n.get("creada", 0), reverse=True),
                "vistas": dict(self.seen), "colores": list(COLORES), "max_texto": MAX_TEXTO}
