"""Lo que mide el contador de la luz, de Datadis (la plataforma de las distribuidoras; en casa, i-DE).

No es tiempo real: la distribuidora sube las lecturas con uno o dos días de retraso, y a veces un día sale primero
estimado y luego se corrige. Para lo de ahora están el Shelly y el V2C (vista Consumo); esto es lo que se factura:

- kWh de cada hora, sumados por día y por periodo de la 2.0TD (valle, llano, punta), con lo que cuesta su energía
  (PVPC de esa hora con impuestos, como el resto del panel). Si en config.yaml están los términos fijos, también una
  factura estimada del mes.
- Potencia máxima de cada mes en cada periodo de potencia (P1: punta y llano; P2: valle), frente a la contratada.

Acceso: el usuario (NIF) y la clave de datadis.es en las variables DATADIS_USUARIO y DATADIS_CLAVE del stack de
Portainer. Sin ellas no se pide nada. Datadis limita las consultas: el panel las hace una vez al día (por la
mañana, cuando ya suele estar el día anterior), guarda lo que baja en /data/datadis.json y, si falla, reintenta a la
hora. Ver docs/DATADIS.md.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from . import calefaccion, calendarios, config, energy

log = logging.getLogger("panel.datadis")

BASE = "https://datadis.es"
LOGIN_URL = f"{BASE}/nikola-auth/tokens/login"
API = f"{BASE}/api-private/api"
TIMEOUT = httpx.Timeout(90.0, connect=10.0)   # Datadis va lento: una consulta de un mes tarda a veces medio minuto
DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "datadis.json"
KEEP_DAYS = 400
FROM_HOUR = 7          # antes de esta hora no se pide: el día anterior aún no suele estar
RETRY_S = 60 * 60
BACKFILL_MONTHS = 12   # la primera vez, el último año
PERIODS = ("valle", "llano", "punta")
DEFAULTS = {"potencia_contratada": None, "termino_potencia_eur_kw_dia": None, "otros_eur_dia": 0.0}


def credentials() -> tuple[str, str] | None:
    user, key = os.environ.get("DATADIS_USUARIO"), os.environ.get("DATADIS_CLAVE")
    return (user, key) if user and key else None


def cfg() -> dict:
    c = config.load().get("datadis")
    return {**DEFAULTS, **(c if isinstance(c, dict) else {})}


# ---------- Lo que devuelve Datadis ----------

def _items(payload, *keys: str) -> list[dict]:
    """La lista de una respuesta: la v1 devuelve la lista sin más; la v2, dentro de un objeto."""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for k in keys:
            if isinstance(payload.get(k), list):
                return [x for x in payload[k] if isinstance(x, dict)]
    return []


def _date(v) -> date | None:
    try:
        return date.fromisoformat(str(v).strip()[:10].replace("/", "-"))
    except ValueError:
        return None


def parse_hours(payload) -> list[dict]:
    """Horas de consumo: [{"time": datetime de inicio, "kwh", "estimado"}]. Datadis da la hora en que acaba
    («01:00» es de 00:00 a 01:00, y «24:00» la última); el día del cambio de hora trae 23 o 25."""
    out = []
    for row in _items(payload, "timeCurve", "consumptionData"):
        day = _date(row.get("date"))
        kwh = row.get("consumptionKWh", row.get("consumption"))
        try:
            hour = int(str(row.get("time", "")).split(":")[0])
            kwh = float(kwh)
        except (TypeError, ValueError):
            continue
        if day is None or not 1 <= hour <= 25:
            continue
        hour = min(hour, 24)  # el día de 25 horas, la hora repetida se suma a la de las 23
        method = str(row.get("obtainMethod", "")).lower()
        out.append({"time": datetime.combine(day, datetime.min.time()) + timedelta(hours=hour - 1),
                    "kwh": kwh, "estimado": method.startswith("estim")})
    return out


def power_period(v) -> str | None:
    """Periodo de potencia de la 2.0TD: P1 (punta y llano, de 8 a 24 entre semana) o P2 (valle)."""
    s = str(v or "").strip().upper()
    if s in {"1", "P1", "PUNTA", "LLANO", "PUNTA-LLANO"}:
        return "p1"
    if s in {"2", "P2", "VALLE", "3", "P3"}:
        return "p2"
    return None


def _kw(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x / 1000 if x > 100 else x  # Datadis la da en W; por si algún día viene en kW


def parse_max_power(payload) -> dict[str, dict[str, dict]]:
    """Por mes («AAAA-MM») y periodo («p1», «p2»), el pico: {"kw", "cuando"}."""
    out: dict[str, dict[str, dict]] = {}
    for row in _items(payload, "maxPower", "maxPowerData"):
        day, period, kw = _date(row.get("date")), power_period(row.get("period")), _kw(row.get("maxPower"))
        if day is None or period is None or kw is None:
            continue
        when = f"{day.isoformat()}T{str(row.get('time') or '00:00')[:5]}"
        month = out.setdefault(day.isoformat()[:7], {})
        if period not in month or kw > month[period]["kw"]:
            month[period] = {"kw": round(kw, 2), "cuando": when}
    return out


def parse_contract(payload) -> dict[str, float] | None:
    """Potencias contratadas: {"p1": kW, "p2": kW}."""
    for row in _items(payload, "contract", "contracts"):
        powers = row.get("contractedPowerkW") or row.get("contractedPowerKW")
        if isinstance(powers, list) and powers:
            try:
                vals = [float(p) for p in powers]
            except (TypeError, ValueError):
                continue
            return {"p1": vals[0], "p2": vals[1] if len(vals) > 1 else vals[0]}
    return None


def parse_supply(payload, cups: str | None = None) -> dict | None:
    """El suministro: el de config.yaml (datadis.cups) o, si no, el primero que tenga en vigor."""
    rows = _items(payload, "supplies")
    if cups:
        rows = [r for r in rows if str(r.get("cups", "")).upper() == cups.upper()]
    rows.sort(key=lambda r: (r.get("validDateTo") not in (None, ""), str(r.get("validDateTo") or "")))
    for r in rows:
        if r.get("cups") and r.get("distributorCode") is not None:
            return {"cups": r["cups"], "distributorCode": str(r["distributorCode"]),
                    "pointType": str(r.get("pointType") or 5), "distribuidora": r.get("distributor")}
    return None


# ---------- Días ----------

def day_records(hours: list[dict], prices: dict[datetime, float], holidays: frozenset[date] = frozenset(),
                tax_factor: float = 1.0) -> dict[str, dict]:
    """Resumen por día: kWh (total y por periodo), € de la energía con impuestos (si están todos los precios) y si
    alguna hora es estimada."""
    days: dict[str, dict] = {}
    for h in hours:
        d = days.setdefault(h["time"].date().isoformat(),
                            {"kwh": 0.0, "periodos": dict.fromkeys(PERIODS, 0.0), "eur": 0.0, "horas": 0,
                             "con_precio": 0, "estimado": False})
        d["kwh"] += h["kwh"]
        d["periodos"][energy.period(h["time"], holidays)] += h["kwh"]
        d["horas"] += 1
        d["estimado"] = d["estimado"] or h["estimado"]
        if h["time"] in prices:
            d["eur"] += h["kwh"] * prices[h["time"]] * tax_factor
            d["con_precio"] += 1
    return {k: {"kwh": round(d["kwh"], 3), "periodos": {p: round(v, 3) for p, v in d["periodos"].items()},
                "eur": round(d["eur"], 2) if d["con_precio"] == d["horas"] else None,
                "estimado": d["estimado"], "horas": d["horas"]} for k, d in days.items()}


def months_back(today: date, n: int) -> list[date]:
    """El día 1 de este mes y de los n-1 anteriores, del más antiguo al más reciente."""
    out, m = [], today.replace(day=1)
    for _ in range(n):
        out.append(m)
        m = (m - timedelta(days=1)).replace(day=1)
    return out[::-1]


def month_end(m: date) -> date:
    return (m.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        self.days: dict[str, dict] = data.get("dias") or {}
        self.power: dict[str, dict] = data.get("potencia") or {}
        self.contract: dict | None = data.get("contrato")
        self.supply: dict | None = data.get("suministro")
        self.updated: str | None = data.get("actualizado")

    def merge(self, days: dict[str, dict], power: dict[str, dict], today: date) -> None:
        self.days.update(days)
        for month, periods in power.items():
            self.power[month] = {**self.power.get(month, {}), **periods}
        limit = (today - timedelta(days=KEEP_DAYS)).isoformat()
        self.days = {d: r for d, r in sorted(self.days.items()) if d >= limit}
        self.power = {m: p for m, p in sorted(self.power.items()) if m >= limit[:7]}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".datadis-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"dias": self.days, "potencia": self.power, "contrato": self.contract, "suministro": self.supply,
                       "actualizado": self.updated}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)


# ---------- Lo que enseña la tarjeta ----------

def _total(records: list[dict]) -> dict | None:
    if not records:
        return None
    eurs = [r["eur"] for r in records]
    return {"kwh": round(sum(r["kwh"] for r in records), 1),
            "eur": round(sum(eurs), 2) if all(e is not None for e in eurs) else None,
            "periodos": {p: round(sum(r["periodos"][p] for r in records), 1) for p in PERIODS},
            "dias": len(records), "estimado": any(r["estimado"] for r in records)}


def contracted(store: Store) -> dict[str, float] | None:
    """La potencia contratada: la de config.yaml si está (manda), si no la que dice Datadis."""
    c = cfg().get("potencia_contratada")
    if isinstance(c, dict) and c.get("p1"):
        return {"p1": float(c["p1"]), "p2": float(c.get("p2") or c["p1"])}
    return store.contract


def _dated(value) -> list[tuple[date, object]]:
    """Un precio de config.yaml con sus fechas, del más antiguo al más nuevo: [(desde, valor)]. Puede ser un valor
    suelto (vale siempre) o una lista de {desde, …}; el que no lleva «desde» vale desde el principio."""
    if value is None:
        return []
    if not isinstance(value, list):
        return [(date.min, value)]
    out = []
    for v in value:
        if isinstance(v, dict):
            since = _date(v["desde"]) if v.get("desde") else date.min
            if since:
                out.append((since, v))
    return sorted(out, key=lambda x: x[0])


def _on(prices: list[tuple[date, object]], day: date):
    """El precio que vale ese día, o None si todavía no había ninguno."""
    return next((v for since, v in reversed(prices) if since <= day), None)


def fixed_terms(start: date, end: date, power: dict[str, float]) -> tuple[float, float] | None:
    """€ de los términos fijos entre dos días (incluidos), sin impuestos: (potencia, otros). Cada día con el precio que
    vale ese día, porque cambian en enero y una factura suele tener días de los dos años. None si falta el de potencia."""
    c = cfg()
    powers, others = _dated(c.get("termino_potencia_eur_kw_dia")), _dated(c.get("otros_eur_dia"))
    fixed = other = 0.0
    for i in range((end - start).days + 1):
        day = start + timedelta(days=i)
        tp, o = _on(powers, day), _on(others, day)
        if not isinstance(tp, dict):
            return None
        fixed += sum(float(tp.get(p) or 0) * power[p] for p in ("p1", "p2"))
        other += float((o.get("eur") if isinstance(o, dict) else o) or 0)
    return fixed, other


def bill(total: dict | None, start: date, end: date, power: dict[str, float] | None) -> dict | None:
    """Factura estimada de un periodo, del día `start` al `end` incluidos: la energía de los días que hay, llevada al
    periodo entero, más los términos fijos de config.yaml (potencia por kW y día, y otros € al día como el alquiler del
    contador), con impuestos. Con el periodo ya completo no hay que llevar nada: es la cuenta de la factura."""
    if not total or total["eur"] is None or not power:
        return None
    terms = fixed_terms(start, end, power)
    if terms is None:
        return None
    t = calefaccion.cfg()
    elec, iva = float(t["impuesto_electrico"]), float(t["iva"])
    days = (end - start).days + 1
    energy_eur = total["eur"] / total["dias"] * days  # ya con impuestos
    fixed, other = terms[0] * (1 + elec), terms[1]
    return {"eur": round(energy_eur + (fixed + other) * (1 + iva), 2), "energia": round(energy_eur, 2),
            "fijos": round((fixed + other) * (1 + iva), 2), "completo": total["dias"] >= days}


def billing_day() -> int | None:
    """Día del mes en que empieza cada factura (datadis.dia_inicio_factura), o None para ir por meses naturales."""
    try:
        d = int(cfg().get("dia_inicio_factura") or 0)
    except (TypeError, ValueError):
        return None
    return d if 1 <= d <= 31 else None


def _on_day(year: int, month: int, day: int) -> date:
    """Ese día del mes, o el último si el mes es más corto (un 31 en febrero es el 28 o el 29)."""
    first = date(year, month, 1)
    return first.replace(day=min(day, month_end(first).day))


def periods(today: date, day: int | None) -> tuple[tuple[date, date], tuple[date, date]]:
    """El periodo en curso y el anterior, cada uno (desde, hasta) con los dos días incluidos: de factura si se sabe
    el día en que empiezan, y si no meses naturales."""
    day = day or 1
    start = _on_day(today.year, today.month, day)
    if start > today:
        prev = today.replace(day=1) - timedelta(days=1)
        start = _on_day(prev.year, prev.month, day)
    nxt = month_end(start) + timedelta(days=1)
    end = _on_day(nxt.year, nxt.month, day) - timedelta(days=1)
    before = start.replace(day=1) - timedelta(days=1)
    prev_start = _on_day(before.year, before.month, day)
    return (start, end), (prev_start, start - timedelta(days=1))


def summary(store: Store, today: date) -> dict:
    power_c = contracted(store)

    def block(span: tuple[date, date]) -> dict:
        start, end = span
        records = [r for d, r in store.days.items() if start.isoformat() <= d <= end.isoformat()]
        total = _total(records)
        return {"desde": start.isoformat(), "hasta": end.isoformat(), "total": total,
                "factura": bill(total, start, end, power_c)}

    days_known = sorted(store.days)
    peaks = []
    for m in sorted(store.power, reverse=True)[:3]:
        row = {"mes": m}
        for p in ("p1", "p2"):
            if p in store.power[m]:
                pk = store.power[m][p]
                lim = (power_c or {}).get(p)
                row[p] = {**pk, "contratada": lim, "uso": round(pk["kw"] / lim, 2) if lim else None}
        peaks.append(row)
    year = [store.power[m] for m in store.power if m >= months_back(today, 12)[0].isoformat()[:7]]
    top = {p: max((y[p]["kw"] for y in year if p in y), default=None) for p in ("p1", "p2")}
    current, previous = periods(today, billing_day())
    return {
        "hasta": days_known[-1] if days_known else None,
        "por_factura": billing_day() is not None,
        "actual": block(current),
        "anterior": block(previous),
        "dias": [{"fecha": d, "kwh": round(store.days[d]["kwh"], 1), "eur": store.days[d]["eur"],
                  "estimado": store.days[d]["estimado"]} for d in days_known[-14:]],
        "potencia": peaks,
        "potencia_12m": top,
        "contratada": power_c,
        "actualizado": store.updated,
    }


# ---------- Descarga ----------

class Datadis:
    def __init__(self, client: httpx.AsyncClient | None, store: Store | None = None, clock=None):
        self.client = client
        self.store = store or Store()
        self.clock = clock or (lambda: datetime.now(config.zone()))
        self.last_try = 0.0
        self.error: str | None = None
        self.token: str | None = None

    def configured(self) -> bool:
        return credentials() is not None

    async def _login(self) -> None:
        user, key = credentials()
        r = await self.client.post(LOGIN_URL, data={"username": user, "password": key}, timeout=TIMEOUT)
        if r.status_code in (401, 403):
            raise RuntimeError("Datadis no acepta el usuario o la clave (DATADIS_USUARIO, DATADIS_CLAVE)")
        r.raise_for_status()
        token = r.text.strip().strip('"')
        if not token or " " in token or len(token) > 4096:
            raise RuntimeError("Datadis no ha devuelto la sesión")
        self.token = token

    async def _get(self, path: str, params: dict | None = None):
        for attempt in (1, 2):
            if not self.token:
                await self._login()
            r = await self.client.get(f"{API}/{path}", params=params, timeout=TIMEOUT,
                                      headers={"Authorization": f"Bearer {self.token}"})
            if r.status_code == 401 and attempt == 1:  # sesión caducada: una vez más con otra
                self.token = None
                continue
            if r.status_code == 429:
                raise RuntimeError("Datadis: demasiadas consultas; se reintenta más tarde")
            r.raise_for_status()
            try:
                return r.json()
            except ValueError:
                raise RuntimeError(f"Datadis ({path}): respuesta inesperada: {r.text[:120]}") from None
        raise RuntimeError("Datadis no mantiene la sesión")

    async def _prices(self, start: date, end: date) -> dict[datetime, float]:
        """PVPC por hora de REE (sin impuestos), mes a mes."""
        out: dict[datetime, float] = {}
        m = start.replace(day=1)
        while m <= end:
            r = await self.client.get(energy.REE_URL, params=energy.ree_params(m, min(month_end(m), end)), timeout=TIMEOUT)
            r.raise_for_status()
            out.update({p.time: p.eur_kwh for p in energy.parse_ree(r.json(), config.zone())})
            m = month_end(m) + timedelta(days=1)
        return out

    def due(self) -> bool:
        if not self.configured():
            return False
        now = self.clock()
        if self.error and time.time() - self.last_try < RETRY_S:
            return False
        if not self.store.updated:
            return True
        last = datetime.fromisoformat(self.store.updated)
        return last.date() < now.date() and now.hour >= FROM_HOUR

    async def refresh(self) -> None:
        """Una pasada: suministro y contrato (si no se saben), consumo y maxímetro del mes (y del anterior a
        primeros de mes; la primera vez, el último año)."""
        self.last_try = time.time()
        today = self.clock().date()
        store = self.store
        if not store.supply or (cfg().get("cups") and store.supply.get("cups") != cfg()["cups"]):
            store.supply = parse_supply(await self._get("get-supplies"), cfg().get("cups"))
            if not store.supply:
                raise RuntimeError("Datadis no tiene ningún suministro en esta cuenta")
            store.contract = None
        s = store.supply
        base = {"cups": s["cups"], "distributorCode": s["distributorCode"]}
        if store.contract is None:
            try:
                store.contract = parse_contract(await self._get("get-contract-detail", base))
            except (httpx.HTTPError, RuntimeError) as e:  # sin contrato se sigue: la contratada puede ir en config.yaml
                log.warning("Datadis, contrato: %s", e)
        first = not store.days
        months = months_back(today, BACKFILL_MONTHS if first else (2 if today.day <= 5 else 1))
        start, end = months[0], today
        span = {"startDate": f"{start:%Y/%m}", "endDate": f"{end:%Y/%m}"}
        hours = parse_hours(await self._get("get-consumption-data", {**base, **span, "measurementType": "0",
                                                                     "pointType": s["pointType"]}))
        power = parse_max_power(await self._get("get-max-power", {**base, **span}))
        prices = await self._prices(start, end) if hours else {}
        days = day_records(hours, prices, calendarios.national_holidays(), calefaccion.electricity_with_taxes(1.0))
        store.merge(days, power, today)
        store.updated = self.clock().isoformat(timespec="seconds")
        store.save()
        self.error = None
        log.info("Datadis: %d días y %d meses de maxímetro (hasta %s)", len(days), len(power),
                 max(days) if days else "—")

    async def tick(self) -> None:
        if not self.due():
            return
        try:
            await self.refresh()
        except Exception as e:  # noqa: BLE001 — se reintenta a la hora; el detalle va a /api/salud y a Avisos
            self.error = str(e) or e.__class__.__name__
            log.warning("Datadis: %s", self.error)

    async def run(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(10 * 60)

    def view(self) -> dict | None:
        if not self.configured() and not self.store.days:
            return None
        return {**summary(self.store, self.clock().date()), "error": self.error}

    def health(self) -> dict:
        """Para /api/salud y Avisos (sin el CUPS ni nada de la cuenta)."""
        return {"configurado": self.configured(), "actualizado": self.store.updated, "error": self.error,
                "dias": len(self.store.days), "hasta": max(self.store.days) if self.store.days else None,
                "distribuidora": (self.store.supply or {}).get("distribuidora"),
                "contrato": self.store.contract}
