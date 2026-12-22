"""Los datos con historia de la casa completa (/casa): energía, calefacción y detecciones. Solo lee.

- Energía: las estadísticas de Home Assistant (las del panel de Energía), de 5 en 5 minutos en los últimos días y por
  horas en los anteriores. El coste, con el PVPC de cada hora (REE) y los impuestos, sin los términos fijos.
- Calefacción: las sesiones salen de cuándo pide calor cada habitación y cuánto abre su válvula.
- Detecciones: los cambios de movimiento, puertas y cerraduras de ayer y hoy.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import calefaccion, calendarios, config, consumption, energy, gas, house

CAR = re.compile(r"evse|v2c|trydan|tesla|cargador", re.I)
PERIODS = ("dia", "semana", "mes", "ano")
FINE_DAYS = 9  # Home Assistant guarda los 5 minutos unos 10 días; las horas, siempre
BAND_NAMES = {"valle": "Valle", "llano": "Llano", "punta": "Punta"}


# ---------- Energía ----------

def sources() -> dict[str, list[str]]:
    """Los contadores de la casa y del coche: consumo.energia_total de config.yaml o, si no hay, la potencia."""
    c = consumption.cfg()
    ids = consumption.ids(c.get("energia_total")) or consumption.ids(c.get("potencia_total"))
    return {"casa": [e for e in ids if not CAR.search(e)], "coche": [e for e in ids if CAR.search(e)]}


def devices() -> list[dict]:
    """Los aparatos de config.yaml, sin el cargador, que tiene su pestaña."""
    return [a for a in consumption._named(consumption.cfg().get("aparatos")) if not CAR.search(f"{a['entidad']} {a['nombre'] or ''}")]


def span(period: str, day: date) -> tuple[date, date]:
    """[primer día, día siguiente al último) del periodo que contiene ese día."""
    if period == "semana":
        first = day - timedelta(days=day.weekday())
        return first, first + timedelta(days=7)
    if period == "mes":
        first = day.replace(day=1)
        return first, (first + timedelta(days=32)).replace(day=1)
    if period == "ano":
        return date(day.year, 1, 1), date(day.year + 1, 1, 1)
    return day, day + timedelta(days=1)


def _when(v) -> datetime:
    return datetime.fromtimestamp(v / 1000, timezone.utc) if isinstance(v, (int, float)) else datetime.fromisoformat(v).astimezone(timezone.utc)


def to_kwh(rows: list[dict], zone: ZoneInfo, now: datetime) -> list[tuple[datetime, float]]:
    """[(comienzo local, kWh)] de unas estadísticas: el cambio de un contador, o la potencia media por el tiempo."""
    out = []
    for r in rows:
        start, end = _when(r["start"]), min(_when(r["end"]), now.astimezone(timezone.utc))
        if r.get("change") is not None:
            kwh = max(0.0, float(r["change"]))
        elif r.get("mean") is not None:
            kwh = max(0.0, float(r["mean"])) / 1000 * max(0.0, (end - start).total_seconds()) / 3600
        else:
            continue
        out.append((start.astimezone(zone), kwh))
    return out


def _bucket(t: datetime, period: str) -> str:
    return t.strftime("%Y-%m-%dT%H:%M") if period == "dia" else t.strftime("%Y-%m") if period == "ano" else t.strftime("%Y-%m-%d")


def _points(series: list[tuple[datetime, float]], period: str) -> list[list]:
    out: dict[str, float] = {}
    for t, kwh in series:
        k = _bucket(t, period)
        out[k] = out.get(k, 0.0) + kwh
    return [[k, round(v, 4)] for k, v in sorted(out.items())]


def _cost(series, prices: dict[datetime, float]) -> float | None:
    """€ con impuestos; None si falta el precio de alguna hora con consumo."""
    total = 0.0
    for t, kwh in series:
        price = prices.get(t.replace(minute=0, second=0, microsecond=0, tzinfo=None))
        if price is None:
            if kwh > 0.001:
                return None
            continue
        total += kwh * price
    return round(total * calefaccion.electricity_with_taxes(1.0), 2)


def _share(items: list[dict], total: float) -> list[dict]:
    for i in items:
        i["pct"] = round(100 * i["kwh"] / total) if total > 0 and i.get("kwh") is not None else None
    return items


async def energy_view(what: str, period: str, day: date, now: datetime, statistics, prices) -> dict:
    """Una pestaña de Energía. `statistics(ids, desde, hasta, paso)` → {id: filas}; `prices(desde, hasta)` → {hora: €/kWh}."""
    zone = config.zone()
    first, last = span(period, day)
    start, end = (datetime.combine(d, time(0), zone) for d in (first, last))
    src = sources()
    ids = {"casa": src["casa"], "coche": src["coche"], "red": src["casa"] + src["coche"]}[what]
    appliances = devices() if what == "casa" else []
    wanted = list(dict.fromkeys(ids + [a["entidad"] for a in appliances]))
    step, rows = "day" if period == "ano" else "hour", {}
    if ids and period == "dia" and (now.date() - day).days <= FINE_DAYS:
        rows, step = await statistics(wanted, start, end, "5minute"), "5minute"
    if ids and not any(rows.get(e) for e in ids):
        step = "day" if period == "ano" else "hour"
        rows = await statistics(wanted, start, end, step)
    series = {e: to_kwh(rows.get(e) or [], zone, now) for e in wanted}
    whole = sorted((x for e in ids for x in series[e]), key=lambda x: x[0])
    total = sum(k for _, k in whole)
    price = await prices(first, min(last - timedelta(days=1), now.date())) if whole and what != "casa" and period != "ano" else {}

    items: list[dict] = []
    if what == "casa":
        for a in appliances:
            s = series[a["entidad"]]
            items.append({"nombre": a["nombre"] or a["entidad"], "kwh": round(sum(k for _, k in s), 3) if s else None})
        known = sum(i["kwh"] or 0 for i in items)
        items.sort(key=lambda i: -(i["kwh"] or -1))
        if items and total - known > 0.05:  # si un enchufe está dentro de otro circuito suman de más, y no hay resto
            items.append({"nombre": "Resto", "kwh": round(total - known, 3)})
    elif what == "red":
        for key, name in (("casa", "Casa"), ("coche", "Coche")):
            s = [x for e in src[key] for x in series[e]]
            if src[key]:
                items.append({"nombre": name, "kwh": round(sum(k for _, k in s), 3) if s else None, "eur": _cost(s, price) if s and price else None})
    bands = []
    if what != "casa" and period != "ano" and whole:
        holidays = calendarios.national_holidays()
        for band, name in BAND_NAMES.items():
            s = [(t, k) for t, k in whole if energy.period(t.replace(tzinfo=None), holidays) == band]
            bands.append({"nombre": name, "kwh": round(sum(k for _, k in s), 3), "eur": _cost(s, price) if price else None})
    return {"que": what, "periodo": period, "desde": first.isoformat(), "hasta": (last - timedelta(days=1)).isoformat(),
            "hay_siguiente": last <= now.date(), "paso_min": 5 if step == "5minute" else 60 if period == "dia" else None,
            "configurado": bool(ids), "puntos": _points(whole, period), "total": round(total, 3) if whole else None,
            "eur": _cost(whole, price) if whole and price else None, "desglose": _share(items, total), "tramos": _share(bands, total)}


def gas_view(days: dict[str, float] | None, period: str, day: date, now: datetime) -> dict:
    """El gas, estimado con las horas de caldera (app/gas.py). Va por días: «día» enseña su semana."""
    period = "semana" if period == "dia" else period
    first, last = span(period, day)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    fraction = min(1.0, (now - midnight).total_seconds() / 86400)
    rows, d = [], first
    while days and d < min(last, now.date() + timedelta(days=1)):
        if d.isoformat() in days:  # los días sin dato no se inventan
            rows.append((d, gas.day_cost(d, days[d.isoformat()], fraction if d == now.date() else 1.0)))
        d += timedelta(days=1)
    total = sum(r["kwh"] for _, r in rows)
    add = lambda k: None if not rows or any(r[k] is None for _, r in rows) else round(sum(r[k] for _, r in rows), 2)  # noqa: E731
    points: dict[str, float] = {}
    for d, r in rows:
        k = d.isoformat()[:7] if period == "ano" else d.isoformat()
        points[k] = points.get(k, 0) + r["kwh"]
    return {"que": "gas", "periodo": period, "desde": first.isoformat(), "hasta": (last - timedelta(days=1)).isoformat(),
            "hay_siguiente": last <= now.date(), "paso_min": None, "configurado": days is not None,
            "puntos": [[k, round(v, 2)] for k, v in points.items()], "total": round(total, 1) if rows else None, "eur": add("eur"),
            "horas": add("horas"), "eur_fijos": add("eur_fijos"), "tramos": [],
            "desglose": _share([{"nombre": "Calefacción", "kwh": add("kwh_calefaccion")}, {"nombre": "Agua caliente", "kwh": add("kwh_agua")}], total) if rows else []}


# ---------- Calefacción ----------

JOIN = timedelta(minutes=5)  # un corte más corto no parte la sesión


def _level(power: float, measured: bool) -> str:
    return "Calentando" if not measured else "Baja" if power <= 0.34 else "Media" if power <= 0.67 else "Alta"


def heating_steps(rows: list[dict], end: datetime) -> tuple[list[dict], list[tuple], list]:
    """(tramos pidiendo calor, cambios de consigna, puntos) de una habitación."""
    points = house._points(rows, True)
    measured = any((r.get("attributes") or {}).get("heating_power_request") is not None for r in rows)
    steps: list[dict] = []
    targets, last = [], None
    for i, (t, _, target, power) in enumerate(points):
        until = points[i + 1][0] if i + 1 < len(points) else end
        if power > 0:
            level = _level(power, measured)
            if steps and steps[-1]["nivel"] == level and t - steps[-1]["b"] <= JOIN:
                steps[-1]["b"] = until
            else:
                steps.append({"a": t, "b": until, "nivel": level})
        if target is not None:
            if last is not None and target != last:
                targets.append((t, target))
            last = target
    return steps, targets, points


def sessions(rooms: dict[str, list[dict]], since: datetime, end: datetime) -> tuple[list[dict], dict[str, list[dict]]]:
    """Las sesiones de calefacción de la casa (cuándo pidió calor alguna habitación, y cuál primero) y los cambios de
    consigna de cada una, lo más nuevo primero."""
    steps, targets, points = [], {}, {}
    for room, rows in rooms.items():
        s, t, points[room] = heating_steps(rows, end)
        steps += [{**x, "a": max(x["a"], since), "sala": room} for x in s if x["b"] > since]
        targets[room] = [{"cuando": when.isoformat(), "grados": g} for when, g in reversed(t) if when >= since]
    out: list[dict] = []
    for x in sorted(steps, key=lambda x: x["a"]):
        if out and x["a"] - out[-1]["b"] <= JOIN:
            out[-1]["b"] = max(out[-1]["b"], x["b"])
            out[-1]["pasos"].append(x)
        else:
            out.append({"a": x["a"], "b": x["b"], "pasos": [x]})

    def temp(room: str, t: datetime):
        p = house._at(points[room], [q[0] for q in points[room]], t)
        return p[1] if p else None

    result = []
    for s in out:
        minutes = round((s["b"] - s["a"]).total_seconds() / 60)
        if minutes < 1:
            continue
        change = {}
        for room in {x["sala"] for x in s["pasos"]}:
            before, after = temp(room, s["a"]), temp(room, s["b"])
            change[room] = None if before is None or after is None else round(after - before, 1)
        result.append({"desde": s["a"].isoformat(), "hasta": s["b"].isoformat(), "minutos": minutes, "en_curso": s["b"] >= end,
                       "primera": s["pasos"][0]["sala"], "respuesta": change,
                       "pasos": [{"cuando": x["a"].isoformat(), "sala": x["sala"], "nivel": x["nivel"],
                                  "minutos": max(1, round((x["b"] - x["a"]).total_seconds() / 60))} for x in s["pasos"]]})
    return result[::-1], targets


# ---------- Detecciones ----------

def detections(histories: dict[str, list[dict]], since: datetime, limit: int = 120) -> list[dict]:
    """Los cambios de cada sensor, el más nuevo primero. El primer estado de cada uno es cómo estaba al empezar."""
    out = []
    for eid, rows in histories.items():
        last = None
        for r in rows:
            state = r.get("state")
            if state in ("unavailable", "unknown", None):
                continue
            if last is not None and state != last:
                try:
                    when = house._utc(r.get("last_changed") or r.get("last_updated"))
                except (TypeError, ValueError, AttributeError):
                    continue
                if when >= since:
                    out.append({"id": eid, "estado": state, "cuando": when.isoformat()})
            last = state
    return sorted(out, key=lambda e: e["cuando"], reverse=True)[:limit]
