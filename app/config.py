"""Configuración: config/config.yaml (montado en /config) y secretos por variables de entorno (.env)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

CONFIG_PATH = Path(os.environ.get("PANEL_CONFIG", "/config/config.yaml"))

# Claves repetidas en config.yaml («coche:» dos veces…): YAML se queda con la última sin decir nada y se pierde lo de
# la primera. Se anotan al leer para avisar en el panel (app/avisos.py).
duplicates: list[str] = []


class _Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen: dict = {}
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                if key in seen:
                    duplicates.append(f"«{key}» (líneas {seen[key] + 1} y {key_node.start_mark.line + 1})")
                seen[key] = key_node.start_mark.line
            except TypeError:  # clave no hashable: que lo diga el constructor de siempre
                pass
        return super().construct_mapping(node, deep)

# potencia_kw: la que puede tirar el cargador en cada periodo de la 2.0TD (en valle hay más potencia contratada).
# kwh: lo que gasta un ciclo. Con cualquiera de los dos, «Mejores horas» dice lo que costaría el tramo.
DEFAULT_RECOMMENDATIONS = [
    {"id": "coche", "nombre": "Cargar el coche", "emoji": "🚗", "horas": 4,
     "potencia_kw": {"valle": 7.0, "llano": 4.5, "punta": 4.5}},
    {"id": "lavavajillas", "nombre": "Lavavajillas", "emoji": "🍽️", "horas": 2, "kwh": 0.65},
    {"id": "lavadora", "nombre": "Lavadora", "emoji": "🧺", "horas": 2, "kwh": 0.65},
]


@lru_cache
def load() -> dict:
    duplicates.clear()
    with CONFIG_PATH.open(encoding="utf-8") as f:
        cfg = yaml.load(f, Loader=_Loader) or {}
    cfg.setdefault("ubicacion", {})
    cfg["ubicacion"].setdefault("zona", "Europe/Madrid")
    cfg.setdefault("usuarios", [])
    cfg.setdefault("energia", {})
    cfg["energia"].setdefault("recomendaciones", DEFAULT_RECOMMENDATIONS)
    # Las de config.yaml sin potencia ni consumo toman los de su id por defecto (coche, lavavajillas, lavadora)
    defaults = {d["id"]: d for d in DEFAULT_RECOMMENDATIONS}
    cfg["energia"]["recomendaciones"] = [{**{k: v for k, v in defaults.get(r.get("id"), {}).items()
                                             if k in ("potencia_kw", "kwh")}, **r}
                                         for r in cfg["energia"]["recomendaciones"]]
    cfg.setdefault("home_assistant", {})
    cfg["home_assistant"].setdefault("url", "http://homeassistant.local:8123")
    return cfg


def zone() -> ZoneInfo:
    return ZoneInfo(load()["ubicacion"]["zona"])


def ha_token() -> str | None:
    return os.environ.get("HA_TOKEN") or None


def public_users() -> list[dict]:
    """Lo que la pantalla necesita de cada usuario (sin entidades de Home Assistant). La foto la pone app/fotos.py."""
    return [{"id": u["id"], "nombre": u["nombre"], "color": u.get("color", "#6E6358")}
            for u in load()["usuarios"]]


def user(user_id: str) -> dict | None:
    return next((u for u in load()["usuarios"] if u["id"] == user_id), None)


def panel_token() -> str | None:
    return os.environ.get("PANEL_TOKEN") or None


def reminder_lists() -> list[str]:
    """Listas de Recordatorios que enseña el panel; la primera es la de la compra."""
    return [str(n) for n in (load().get("recordatorios") or {}).get("listas", ["Compra"])]


def _minutes(text: str) -> int:
    h, _, m = text.strip().partition(":")
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 24 and 0 <= m < 60) or h * 60 + m > 24 * 60:
        raise ValueError(text)
    return (h * 60 + m) % (24 * 60)


def _span(raw) -> tuple[int, int] | None:
    """«23:30-7:00» → minutos desde las 00:00 (inicio, fin), o None si falta o está mal escrito."""
    if not isinstance(raw, str) or "-" not in raw:
        return None
    try:
        start, end = (_minutes(x) for x in raw.split("-", 1))
    except ValueError:
        return None
    return (start, end) if start != end else None


def shows_commute(minute: int, workday: bool) -> bool:
    """Si toca enseñar «Al trabajo» en Hoy: los laborables en la franja `pantalla.trayecto` («5:00-14:00» si no se
    dice otra). Con «siempre», todos los días y a todas horas, como antes."""
    raw = (load().get("pantalla") or {}).get("trayecto")
    if str(raw).strip().lower() == "siempre":
        return True
    start, end = _span(raw) or (5 * 60, 14 * 60)
    return workday and (start <= minute < end if start < end else minute >= start or minute < end)


def screen() -> dict:
    """Ajustes de pantalla para la tablet (sección «pantalla»). «noche: 23:30-7:00» enciende el reloj nocturno
    (docs/TABLET.md); sin ella, o mal escrita, no hay noche: None. Minutos desde las 00:00."""
    p = load().get("pantalla") or {}
    mode = str(p.get("modo_oscuro", "auto")).lower()
    span = _span(p.get("noche"))
    night = {"desde": span[0], "hasta": span[1]} if span else None

    def num(key, default, lo, hi):
        try:
            return max(lo, min(hi, int(p.get(key, default))))
        except (TypeError, ValueError):
            return default

    return {"volver_al_bloqueo_s": num("volver_al_bloqueo_s", 120, 10, 24 * 3600),
            "modo_oscuro": mode if mode in ("auto", "siempre", "nunca") else "auto",
            "noche": night, "brillo_noche": num("brillo_noche", 10, 0, 255),
            "apagar_tras_min": num("apagar_tras_min", 10, 0, 24 * 60)}
