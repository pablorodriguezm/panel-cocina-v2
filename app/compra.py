"""Estadísticas de la compra: qué se compra más, en qué categorías se va el dinero, qué ha subido de precio y qué
puede faltar ya en casa.

Salen de los productos de los tickets (app/tickets.py). Son privadas: solo las da la casa completa, que pide clave
(`GET /api/hogar-completo/compra`); la vista «Tickets» de la tablet no lleva ningún producto.

De cada producto se guarda `[nombre, cantidad, medida, precio, importe]`: la medida es «ud» o «kg», el precio es por
ud. o por kg y al importe ya se le han quitado los descuentos.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from statistics import median

import yaml

PERIODOS = {"mes": 1, "3m": 3, "12m": 12}
CATEGORIAS = Path(__file__).with_name("categorias.yaml")
OTROS = "otros"
A_MENUDO = 3      # compras en 12 meses para avisar de que un producto sube
AVISO_DIAS = 30   # y cuánto dura el aviso desde la última compra
SUBE_PCT = 2
FALTA_VECES = 4   # días distintos de compra para saber cada cuánto se compra algo
FALTA_VISITAS = 4  # compras en ese súper sin llevárselo, cuando ya tocaba: es que ya no se compra
_N = r"(-?\d+[.,]\d{2})"
_KG = r"(\d+[.,]\d{1,3})\s*kg"
_MERCADONA = re.compile(rf"^(\d{{1,3}})\s+(.+?)(?:\s+{_N})?\s+{_N}$")
_MERCADONA_KG = re.compile(rf"^{_KG}\s+{_N}\s*€/kg\s+{_N}$", re.I)
_DIA = re.compile(rf"^(.+?)\s+(\d{{1,3}})\s*ud\.?\s+{_N}\b", re.I)
_DIA_KG = re.compile(rf"^(.+?)\s+{_KG}\s+{_N}(?:\s*€)?\s+{_N}", re.I)
_DIA_MENOS = re.compile(r"-\s?(\d+[.,]\d{2})\s*€?\s*[A-Z]?$")


def _f(text: str) -> float:
    return float(text.replace(",", "."))


def products(text: str, market: str) -> tuple[list[list], bool]:
    """Los productos de un ticket y si su suma cuadra con el total. Lo que no se entiende no se inventa."""
    start, end = {"mercadona": (r"Descripci[oó]n.*Importe", r"^\s*TOTAL\s*\("),
                  "dia": (r"vendidos\s+por\s+D[ií]a", r"^\s*Total\s+venta|^\s*Desglose")}[market]
    found = re.search(start + r"[^\n]*\n(.*?)(?:" + end + r")", text.replace("\r", ""), re.I | re.S | re.M)
    if not found:
        return [], False
    lines = [" ".join(line.split()) for line in found.group(1).split("\n")]
    out = (_mercadona if market == "mercadona" else _dia)(lines)
    rest = text[:found.start()] + text[found.end(1):]
    total = round(sum(p[4] for p in out), 2)
    return out, bool(out) and total in {round(_f(n), 2) for n in re.findall(_N, rest)}


def _mercadona(lines: list[str]) -> list[list]:
    out, name = [], None
    for line in lines:
        kg = _MERCADONA_KG.match(line)
        if kg and name:  # a peso: el nombre va en la línea de antes
            out.append([name, _f(kg[1]), "kg", _f(kg[2]), _f(kg[3])])
        name = None
        m = None if kg else _MERCADONA.match(line)
        if m:
            units, amount = int(m[1]), _f(m[4])
            if amount and units:  # el aparcamiento sale a 0,00
                out.append([m[2], units, "ud", _f(m[3]) if m[3] else round(amount / units, 2), amount])
        elif not kg:
            head = re.match(r"^\d{1,3}\s+(\D.*)$", line)
            name = head[1] if head else None
    return out


def _dia(lines: list[str]) -> list[list]:
    out = []
    for line in lines:
        if m := _DIA_KG.match(line):
            out.append([m[1], _f(m[2]), "kg", _f(m[3]), _f(m[4])])
        elif m := _DIA.match(line):
            # Unidades por precio, y no la última cifra: en la imagen a veces se lee sin la coma
            out.append([m[1], int(m[2]), "ud", _f(m[3]), round(int(m[2]) * _f(m[3]), 2)])
        elif out and (m := _DIA_MENOS.search(line)):  # un descuento va debajo de su producto
            out[-1][4] = round(out[-1][4] - _f(m[1]), 2)
    return out


def _key(name: str) -> str:
    plain = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def _same(a: str, b: str) -> bool:
    """El mismo producto con una letra mal leída. Con otro número (6 o 12 huevos) es otro producto."""
    return (min(len(a), len(b)) >= 10 and re.findall(r"\d+", a) == re.findall(r"\d+", b)
            and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.93)


def years(items: list[dict]) -> list[dict]:
    """Lo gastado cada año natural, del último al primero."""
    out: dict[int, float] = {}
    for t in items:
        year = int(t["fecha"][:4])
        out[year] = round(out.get(year, 0) + (t["total"] or 0), 2)
    return [{"ano": y, "total": v} for y, v in sorted(out.items(), reverse=True)]


@lru_cache(maxsize=1)
def categories() -> dict[str, dict]:
    with CATEGORIAS.open(encoding="utf-8") as f:
        return {**yaml.safe_load(f), OTROS: {"nombre": "Otros", "palabras": []}}


@lru_cache(maxsize=1)
def _words() -> list[tuple[re.Pattern, str]]:
    # Las palabras cortas, enteras («sal» no es «salmón», «te» no es «ternera»); las demás, por cómo empiezan
    return [(re.compile(rf"\b{re.escape(w)}" + (r"s?\b" if len(w) <= 4 else "")), k)
            for k, c in categories().items() for w in map(str, c["palabras"])]


@lru_cache(maxsize=4096)
def _guess(key: str) -> str:
    found = [(m.start(), -len(m.group()), k) for p, k in _words() if (m := p.search(key))]
    return min(found)[2] if found else OTROS


def category(name: str, chosen: dict[str, str]) -> str:
    """La que se ha elegido a mano o, si no, la que sale de su nombre."""
    key = _key(name)
    return chosen.get(key) or _guess(key)


def choose(items: list[dict], chosen: dict[str, str], name: str, to: str | None) -> dict[str, str]:
    """Pone un producto en una categoría (None: la automática), con las formas en que DÍA lo ha leído mal."""
    key = _key(name)
    seen = {(t["super"], _key(p[0])) for t in items for p in t.get("productos") or []}
    if to is not None and to not in categories():
        raise ValueError("Esa categoría no existe")
    if key not in {k for _, k in seen}:
        raise ValueError("Ese producto no está en ningún ticket")
    keys = {key} | {k for market, k in seen if market == "dia" and _same(k, key)}
    return {**{k: v for k, v in chosen.items() if k not in keys}, **({k: to for k in keys} if to else {})}


def _months(today: date, n: int) -> list[str]:
    last = today.year * 12 + today.month - 1
    return [f"{i // 12}-{i % 12 + 1:02d}" for i in range(last - n + 1, last + 1)]


def _groups(tickets: list[dict]) -> dict[tuple[str, str, str], dict]:
    """Los productos de unos tickets ordenados por fecha, cada uno con sus compras."""
    groups: dict[tuple[str, str, str], dict] = {}
    for t in tickets:
        for name, amount, unit, price, cost in t.get("productos") or []:
            key = _key(name)
            if not key:
                continue
            at = (t["super"], unit, key)
            if at not in groups and t["super"] == "dia":  # sus nombres se leen de una imagen
                at = next((g for g in groups if g[:2] == at[:2] and _same(g[2], key)), at)
            g = groups.setdefault(at, {"nombres": Counter(), "tickets": set(), "cantidad": 0, "importe": 0.0, "precios": [], "dias": Counter()})
            g["nombres"][name] += 1
            g["tickets"].add(t["id"])
            g["cantidad"] += amount
            g["importe"] += cost
            g["precios"].append((t["fecha"][:10], price))
            g["dias"][t["fecha"][:10]] += amount
    return groups


def _name(g: dict) -> str:
    return g["nombres"].most_common(1)[0][0].capitalize()


def rises(tickets: list[dict], today: date, months: int) -> list[dict]:
    """Lo que se compra a menudo y en la última compra, reciente, ha costado más que en todas las anteriores.

    Se compara con el precio más alto y no con el último: que acabe una oferta no es una subida."""
    out = []
    for (market, unit, _), g in _groups(tickets).items():
        last, now = g["precios"][-1]
        before = [p for day, p in g["precios"] if day < last]
        if len(g["tickets"]) < A_MENUDO or not before or (today - date.fromisoformat(last)).days > AVISO_DIAS:
            continue
        top = max(before)
        change = (now / top - 1) * 100 if top > 0 else 0
        if SUBE_PCT <= change <= 100:  # más del doble: una cifra mal leída
            out.append({"nombre": _name(g), "super": market, "medida": unit, "antes": top, "precio": now, "cambio": round(change),
                        "fecha": last, "al_mes": round((now - top) * g["cantidad"] / months, 2)})
    return sorted(out, key=lambda p: -p["al_mes"])


def _cadence(days: dict[str, float], unit: str) -> tuple[float, float] | None:
    """Cada cuántos días se compra algo y cuánto debería durar lo último, o None si no hay un ritmo claro."""
    dates = sorted(days)[-9:]  # lo reciente: los hábitos cambian
    if len(dates) < FALTA_VECES:
        return None
    at = [date.fromisoformat(d) for d in dates]
    gaps = [(b - a).days for a, b in zip(at, at[1:])]
    every = median(gaps)
    if sum(every / 2 <= g <= every * 2 for g in gaps) < len(gaps) * 0.6:
        return None
    if unit == "kg":
        return every, every
    # Con el doble de lo normal, dura más; sin pasarse, que una oferta grande no lo esconda meses
    usual = median(days[d] for d in dates[:-1])
    return every, every * min(2, max(1, days[dates[-1]] / usual)) if usual > 0 else every


def _stems(text: str) -> list[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _key(text).split()]


def listed(name: str, titles: list[str]) -> bool:
    """¿Está ya en la lista de la compra? Vale lo escrito a mano: «Tomates» cuenta para «Tomate rama»."""
    mine = _stems(name)
    return any(t and mine and t[:len(mine)] == mine[:len(t)] for t in map(_stems, titles))


def missing(items: list[dict], today: date, chosen: dict[str, str] | None = None, skipped: dict[str, str] | None = None) -> list[dict]:
    """Lo que se compra con regularidad y, por su ritmo, ya toca. Lo que más se ha pasado de fecha, primero."""
    since, chosen, skipped = _months(today, 12)[0], chosen or {}, skipped or {}
    tickets = sorted((t for t in items if since <= t["fecha"][:7] and t["fecha"][:10] <= today.isoformat()), key=lambda t: t["fecha"])
    visits: dict[str, set[str]] = {}
    for t in tickets:
        visits.setdefault(t["super"], set()).add(t["fecha"][:10])
    groups, kinds = _groups(tickets), {}
    for (market, _unit, key), g in groups.items():  # la última vez que se compró algo de esa clase en cada súper
        kind = (key.split()[0], category(_name(g), chosen))
        g["clase"], last = kind, max(g["dias"])
        kinds.setdefault(kind, {})[market] = max(last, kinds.get(kind, {}).get(market, ""))
    out = []
    for (market, unit, key), g in groups.items():
        rhythm, last, ident = _cadence(g["dias"], unit), max(g["dias"]), f"{market}|{unit}|{key}"
        if rhythm is None or skipped.get(ident) == last:
            continue
        every, lasts = rhythm
        ago = (today - date.fromisoformat(last)).days
        due = (date.fromisoformat(last) + timedelta(days=lasts)).isoformat()
        if (not lasts <= ago <= 3 * lasts or sum(d > due for d in visits[market]) >= FALTA_VISITAS
                or any(d > last for m, d in kinds[g["clase"]].items() if m != market)):  # ya se compró en el otro súper
            continue
        out.append({"clave": ident, "nombre": _name(g), "super": market, "cada": round(every), "hace": ago, "ultima": last,
                    "pasa": ago / lasts})
    out.sort(key=lambda p: (-p["pasa"], p["nombre"]))
    return [{k: v for k, v in p.items() if k != "pasa"} for p in out]


def by_category(tickets: list[dict], since: str, today: date, chosen: dict[str, str]) -> list[dict]:
    """Lo gastado por categoría en el periodo y en cada uno de los últimos 12 meses, de más a menos."""
    months = _months(today, 12)
    out = {k: {"id": k, "nombre": c["nombre"], "importe": 0.0, "meses": dict.fromkeys(months, 0.0)} for k, c in categories().items()}
    active = set()
    for t in tickets:
        month = t["fecha"][:7]
        for name, _amount, _unit, _price, cost in t.get("productos") or []:
            c = out[category(name, chosen)]
            c["meses"][month] += cost
            if month >= since:
                c["importe"] += cost
                active.add(month)
    total = sum(c["importe"] for c in out.values())
    return [{**c, "importe": round(c["importe"], 2), "pct": round(c["importe"] / total * 100) if total > 0 else 0,
             "al_mes": round(c["importe"] / len(active), 2) if active else 0,
             "meses": [{"mes": m, "importe": round(v, 2)} for m, v in c["meses"].items()]}
            for c in sorted(out.values(), key=lambda c: -c["importe"]) if any(c["meses"].values())]


def stats(items: list[dict], today: date, period: str, chosen: dict[str, str] | None = None) -> dict:
    # Una categoría que ya no exista en el fichero vuelve a la automática
    chosen = {k: v for k, v in (chosen or {}).items() if v in categories()}
    since, year = _months(today, PERIODOS[period])[0], _months(today, 12)[0]
    recent = sorted((t for t in items if year <= t["fecha"][:7] <= f"{today:%Y-%m}"), key=lambda t: t["fecha"])
    tickets = [t for t in recent if t["fecha"][:7] >= since]
    out = []
    for (market, unit, _), g in _groups(tickets).items():
        (first, before), (last, now) = g["precios"][0], g["precios"][-1]
        change = round((now / before - 1) * 100) if before > 0 and last > first else None
        name = _name(g)
        out.append({"nombre": name, "super": market, "medida": unit, "categoria": category(name, chosen),
                    "veces": len(g["tickets"]), "cantidad": round(g["cantidad"], 3), "importe": round(g["importe"], 2),
                    # Más del doble o menos de la mitad es otra cosa: una cifra mal leída
                    "precio": now, "antes": before, "cambio": change if change is not None and -50 <= change <= 100 else None})
    out.sort(key=lambda p: (-p["veces"], -p["importe"], p["nombre"]))
    paid = [t["total"] for t in tickets if t["total"] is not None]
    days = sorted({t["fecha"][:10] for t in tickets})
    gap = (datetime.fromisoformat(days[-1]) - datetime.fromisoformat(days[0])).days / (len(days) - 1) if len(days) > 1 else None
    return {"periodo": period, "desde": since, "gastado": round(sum(paid), 2), "compras": len(tickets),
            "media": round(sum(paid) / len(paid), 2) if paid else None, "cada_dias": round(gap, 1) if gap else None,
            "anos": years(items), "productos": out, "categorias": by_category(recent, since, today, chosen),
            "todas": [{"id": k, "nombre": c["nombre"]} for k, c in categories().items()],
            "subidas": rises(recent, today, len({t["fecha"][:7] for t in recent}) or 1),
            "sin_leer": sum(not t.get("productos") for t in tickets),
            "a_medias": sum(bool(t.get("productos")) and t.get("cuadra") is False for t in tickets)}
