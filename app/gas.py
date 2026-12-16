"""El gasto de gas en directo: horas de caldera del termostato Netatmo × kWh de gas por hora + agua caliente.

No hay contador de gas que se pueda leer (está bajo llave y la distribuidora lee cada dos meses), así que se estima:

- **Horas de caldera** de cada día, de la API de Netatmo (`getmeasure` del termostato NATherm1, `sum_boiler_on`):
  las mismas que enseña la app de Netatmo. Llegan casi en directo; el panel las pide cada 10 minutos.
- **kWh de gas** = horas × `gas.kwh_por_hora` (unos 8 con las facturas de 2025-2026: docs/CALEFACCION.md) más
  `gas.agua_caliente_kwh_dia` (el agua caliente gasta poco: 0,4–1,5 kWh al día sin calefacción). Hoy, el agua
  caliente en proporción a lo que va de día.
- **€** con el término variable de la TUR y el impuesto de ese día (app/gas.yaml) y el IVA; los fijos (término fijo de
  la TUR y alquiler del contador) aparte.

Es la única llamada del panel a Netatmo directamente (la calefacción de Casa va por Home Assistant) y solo lee
(permiso read_thermostat). Acceso: una app propia en dev.netatmo.com y su NETATMO_CLIENT_ID, NETATMO_CLIENT_SECRET y
NETATMO_REFRESH_TOKEN en Portainer. Netatmo cambia el token de refresco al usarlo: el panel guarda el último en
/data/gas.json y solo vuelve al de Portainer si allí se pone otro. Ver docs/GAS.md.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from . import calefaccion, config

log = logging.getLogger("panel.gas")

API = "https://api.netatmo.com"
TOKEN_URL = f"{API}/oauth2/token"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "gas.json"
KEEP_DAYS = 800
BACKFILL_DAYS = 450         # la primera vez: el último año y pico (getmeasure da hasta 1024 valores)
EVERY_S = 10 * 60
DEFAULTS = {
    "kwh_por_hora": 8.0,              # kWh de gas (PCS) por hora de caldera encendida
    "agua_caliente_kwh_dia": 1.0,     # kWh de gas al día del agua caliente
    "alquiler_contador_eur_mes": 0.58,  # «Alquiler equipos de medida» de la factura (1,20 € en 2,06 meses)
    "lectura": None,                  # fecha de la última lectura de la factura: «desde la lectura»
}


def credentials() -> tuple[str, str, str] | None:
    cid, secret, refresh = (os.environ.get(k) for k in ("NETATMO_CLIENT_ID", "NETATMO_CLIENT_SECRET", "NETATMO_REFRESH_TOKEN"))
    return (cid, secret, refresh) if cid and secret and refresh else None


def cfg() -> dict:
    c = config.load().get("gas")
    return {**DEFAULTS, **(c if isinstance(c, dict) else {})}


def _fingerprint(token: str) -> str:
    """Para saber si el token de Portainer ha cambiado sin guardarlo tal cual dos veces."""
    return hashlib.sha256(token.encode()).hexdigest()[:16]


# ---------- Cuentas ----------

def fixed_eur_month(day: date) -> float | None:
    """Término fijo de la TUR de ese día (app/gas.yaml, `fijo_eur_mes`) más el alquiler del contador, sin IVA."""
    periods = calefaccion.gas_file().get(calefaccion.cfg()["tarifa_gas"]) or []
    v = calefaccion._vigente([{"desde": p["desde"], "eur_kwh": p["fijo_eur_mes"]} for p in periods
                              if p.get("fijo_eur_mes") is not None], day)
    if v is None:
        return None
    return v[0] + float(cfg()["alquiler_contador_eur_mes"] or 0)


def gas_eur_kwh(day: date) -> float | None:
    """€ por kWh de gas ese día, con el impuesto y el IVA (sin el rendimiento de la caldera: esto es gas, no calor)."""
    p = calefaccion.gas_price(day)
    if p is None:
        return None
    return (p[0] + calefaccion.gas_tax(day)) * (1 + float(calefaccion.cfg()["iva"]))


def day_cost(day: date, seconds: float, fraction: float = 1.0) -> dict:
    """Un día: horas de caldera, kWh de gas (calefacción y agua caliente) y €. `fraction`: lo que va de día (hoy)."""
    c = cfg()
    hours = seconds / 3600
    heat = hours * float(c["kwh_por_hora"])
    water = float(c["agua_caliente_kwh_dia"]) * fraction
    price = gas_eur_kwh(day)
    fixed = fixed_eur_month(day)
    iva = float(calefaccion.cfg()["iva"])
    return {"horas": round(hours, 2), "kwh": round(heat + water, 2), "kwh_calefaccion": round(heat, 2),
            "kwh_agua": round(water, 2), "eur": None if price is None else round((heat + water) * price, 2),
            "eur_fijos": None if fixed is None else round(fixed * 12 / 365 * fraction * (1 + iva), 2)}


def _sum(rows: list[dict], start: date, end: date) -> dict:
    """Varios días seguidos (los dos incluidos)."""
    out = {"desde": start.isoformat(), "hasta": end.isoformat(), "dias": len(rows),
           "horas": round(sum(r["horas"] for r in rows), 1), "kwh": round(sum(r["kwh"] for r in rows), 1)}
    for k in ("eur", "eur_fijos"):
        vals = [r[k] for r in rows]
        out[k] = None if not rows or any(v is None for v in vals) else round(sum(vals), 2)
    out["eur_total"] = None if out["eur"] is None or out["eur_fijos"] is None else round(out["eur"] + out["eur_fijos"], 2)
    return out


def summary(days: dict[str, float], now: datetime) -> dict:
    """Hoy (hasta ahora), ayer, este mes, el mes pasado y, si se sabe la última lectura, desde ella."""
    today = now.date()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    fraction = min(1.0, (now - midnight).total_seconds() / 86400)

    def cost(d: date) -> dict:
        return day_cost(d, days.get(d.isoformat(), 0.0), fraction if d == today else 1.0)

    def span(start: date, end: date) -> dict:
        rows, d = [], start
        while d <= end:
            rows.append(cost(d))
            d += timedelta(days=1)
        return _sum(rows, start, end)

    first = today.replace(day=1)
    prev_end = first - timedelta(days=1)
    out = {
        "hoy": {**cost(today), "fecha": today.isoformat()},
        "ayer": {**cost(today - timedelta(days=1)), "fecha": (today - timedelta(days=1)).isoformat()},
        "mes": span(first, today),
        "mes_anterior": span(prev_end.replace(day=1), prev_end),
        "lectura": None,
        "eur_kwh": None if gas_eur_kwh(today) is None else round(gas_eur_kwh(today), 4),
        "kwh_por_hora": float(cfg()["kwh_por_hora"]),
        "agua_caliente_kwh_dia": float(cfg()["agua_caliente_kwh_dia"]),
        "ultimas": [{"fecha": d, "horas": round(days[d] / 3600, 2)} for d in sorted(days)[-14:]],
    }
    try:
        since = date.fromisoformat(str(cfg()["lectura"])) if cfg()["lectura"] else None
    except ValueError:
        since = None
    if since and since <= today:
        # Desde el día de la lectura, como las facturas: «de 01/10 a 03/12» son 63 días, y la siguiente empieza el 03/12
        out["lectura"] = span(since, today)
    return out


# ---------- Lo que devuelve Netatmo ----------

def find_modules(payload: dict) -> tuple[str, str] | None:
    """(relé NAPlug, termostato NATherm1) de la primera casa que los tenga, de /api/homesdata."""
    for home in ((payload or {}).get("body") or {}).get("homes") or []:
        mods = home.get("modules") or []
        therm = next((m for m in mods if m.get("type") == "NATherm1"), None)
        if therm:
            plug = therm.get("bridge") or next((m["id"] for m in mods if m.get("type") == "NAPlug"), None)
            if plug:
                return plug, therm["id"]
    return None


def parse_days(payload: dict, zone) -> dict[str, float]:
    """Segundos de caldera por día, de getmeasure con scale=1day y real_time=true ({"marca de inicio": [segundos]})."""
    body = (payload or {}).get("body")
    out: dict[str, float] = {}
    if isinstance(body, dict):
        items = body.items()
    elif isinstance(body, list):  # formato «optimize»: [{"beg_time", "step_time", "value": [[v], ...]}]
        items = [(b["beg_time"] + i * b.get("step_time", 86400), v) for b in body for i, v in enumerate(b.get("value") or [])]
    else:
        return out
    for ts, v in items:
        try:
            secs = float((v or [0])[0] or 0)
            d = datetime.fromtimestamp(int(ts), zone).date().isoformat()
        except (TypeError, ValueError, IndexError):
            continue
        out[d] = out.get(d, 0.0) + secs
    return out


# ---------- Lo guardado ----------

class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        self.days: dict[str, float] = {}
        self.tokens: dict = {}
        self.modules: list[str] | None = None
        self.updated: str | None = None
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.days = {k: float(v) for k, v in (d.get("dias") or {}).items()}
            self.tokens = d.get("tokens") or {}
            self.modules = d.get("modulos")
            self.updated = d.get("actualizado")
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self) -> None:
        keep = sorted(self.days)[-KEEP_DAYS:]
        data = {"dias": {k: self.days[k] for k in keep}, "tokens": self.tokens, "modulos": self.modules,
                "actualizado": self.updated}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".gas-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)   # lleva el token de refresco de Netatmo
        os.replace(tmp, self.path)


# ---------- Descarga ----------

class Gas:
    def __init__(self, client: httpx.AsyncClient | None, store: Store | None = None, clock=None):
        self.client = client
        self.store = store or Store()
        self.clock = clock or (lambda: datetime.now(config.zone()))
        self.error: str | None = None
        self.last_ok: float | None = None

    def configured(self) -> bool:
        return credentials() is not None

    def _refresh_token(self) -> str:
        """El último token de refresco que dio Netatmo, salvo que en Portainer hayan puesto otro."""
        env = credentials()[2]
        t = self.store.tokens
        if t.get("origen") != _fingerprint(env) or not t.get("refresh"):
            return env
        return t["refresh"]

    async def _token(self) -> str:
        t = self.store.tokens
        if t.get("access") and t.get("expira", 0) > time.time() + 60:
            return t["access"]
        cid, secret, env = credentials()
        r = await self.client.post(TOKEN_URL, timeout=TIMEOUT, data={
            "grant_type": "refresh_token", "refresh_token": self._refresh_token(), "client_id": cid, "client_secret": secret})
        if r.status_code in (400, 401, 403):
            raise RuntimeError("Netatmo no acepta el token de refresco o la app: genera otro en dev.netatmo.com "
                               "(NETATMO_REFRESH_TOKEN en Portainer)")
        r.raise_for_status()
        d = r.json()
        if not d.get("access_token"):
            raise RuntimeError("Netatmo no ha devuelto el token")
        self.store.tokens = {"origen": _fingerprint(env), "refresh": d.get("refresh_token") or self._refresh_token(),
                             "access": d["access_token"], "expira": time.time() + float(d.get("expires_in") or 10800)}
        self.store.save()   # el token de refresco nuevo, antes de nada: el viejo puede dejar de valer
        return d["access_token"]

    async def _get(self, path: str, params: dict | None = None) -> dict:
        for attempt in (1, 2):
            token = await self._token()
            r = await self.client.get(f"{API}/api/{path}", params=params, timeout=TIMEOUT,
                                      headers={"Authorization": f"Bearer {token}"})
            if r.status_code in (401, 403) and attempt == 1:   # token caducado antes de tiempo: otro y una vez más
                self.store.tokens.pop("access", None)
                continue
            if r.status_code == 403:
                raise RuntimeError("Netatmo no deja leer el termostato: el token necesita el permiso read_thermostat")
            r.raise_for_status()
            return r.json()
        raise RuntimeError("Netatmo no mantiene la sesión")

    async def refresh(self) -> None:
        """Una pasada: los módulos (la primera vez) y las horas por día desde el último día guardado (o el último año)."""
        st = self.store
        if not st.modules:
            found = find_modules(await self._get("homesdata", {"gateway_types": "NAPlug"}))
            if not found:
                raise RuntimeError("No hay termostato Netatmo (NATherm1) en la cuenta")
            st.modules = list(found)
        now = self.clock()
        today = now.date()
        last = max(st.days) if st.days else None
        start = date.fromisoformat(last) - timedelta(days=1) if last else today - timedelta(days=BACKFILL_DAYS)
        begin = datetime.combine(start, datetime.min.time(), tzinfo=now.tzinfo)
        payload = await self._get("getmeasure", {
            "device_id": st.modules[0], "module_id": st.modules[1], "scale": "1day", "type": "sum_boiler_on",
            "date_begin": int(begin.timestamp()), "real_time": "true", "optimize": "false"})
        days = parse_days(payload, now.tzinfo)
        # Los días sin dato que ya han pasado son 0 h (Netatmo no da valor cuando no hay nada)
        d = start
        while d <= today:
            st.days[d.isoformat()] = days.get(d.isoformat(), 0.0)
            d += timedelta(days=1)
        st.updated = now.isoformat(timespec="seconds")
        st.save()
        self.error, self.last_ok = None, time.time()

    async def tick(self) -> None:
        try:
            await self.refresh()
        except Exception as e:  # noqa: BLE001 — se reintenta en 10 min; el detalle va a /api/salud y a Avisos
            self.error = str(e) or e.__class__.__name__
            log.warning("Gas (Netatmo): %s", self.error)

    async def run(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(EVERY_S)

    def view(self) -> dict | None:
        if not self.configured() and not self.store.days:
            return None
        return {**summary(self.store.days, self.clock()), "actualizado": self.store.updated, "error": self.error}

    def health(self) -> dict:
        """Para /api/salud y Avisos (sin tokens ni identificadores)."""
        return {"configurado": self.configured(), "actualizado": self.store.updated, "error": self.error,
                "dias": len(self.store.days)}
