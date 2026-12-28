"""Previsión del precio de la luz para los próximos días: ¿cargo hoy o espero? (docs/PREVISION.md).

El PVPC solo se conoce hasta mañana, y desde las 20:30. Para cada día se da el precio medio de sus 5 horas más baratas,
que es lo que cuenta para cargar el coche, y de dónde sale:

- «publicado»: el PVPC de REE. De hoy, solo las horas que quedan.
- «mayorista»: mañana, antes de las 20:30. El mercado mayorista publica sus precios sobre las 14:00 y REE los da en la
  misma consulta; el PVPC se calcula con ellos, así que se estima con lo que han ido pareciéndose estas dos semanas.
- «prevision»: el resto. Para cada hora se prevé el precio mayorista con el viento y el sol que se esperan en las zonas
  de España con más parques y si es sábado, domingo o festivo, y se pasa a PVPC con sus peajes. El peso de cada cosa se
  ajusta solo cada vez con los últimos 90 días, y lo reciente pesa más.

Solo aconseja: el cargador sigue usando los precios publicados (app/cargador.py).
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from . import calendarios, config, energy

log = logging.getLogger("panel.prevision")

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "precios.json"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)

CHEAP_HOURS = 5       # se compara el precio medio de las horas más baratas de cada día
DAYS = 7              # los que se enseñan, con hoy
HISTORY = 90          # días con los que se ajusta (Open-Meteo da hasta 92 pasados en la misma consulta)
HALF_LIFE = 10        # un día de hace diez días pesa la mitad que el de hoy
RIDGE = 0.2           # freno del ajuste por horas (ver `fit`)
WHOLESALE_DAYS = 14   # días con los que se ajusta el paso del mayorista al PVPC
MIN_DAYS = 30         # con menos historia no se prevé nada
MIN_REAL = 20         # previsiones ya cumplidas para fiarse de su error de verdad
MIN_MARGIN = 0.01     # €/kWh: por debajo de esta diferencia no merece la pena esperar
REFRESH_S = 30 * 60
RETRY_S = 5 * 60
WEATHER_S = 3 * 3600  # el tiempo, cada tres horas: los modelos no se actualizan más a menudo

# Zonas con más parques eólicos y más plantas solares, repartidas (latitud, longitud)
WIND_POINTS = [(41.7, -1.2), (42.5, -3.7), (41.6, -2.6), (43.3, -7.6), (38.9, -1.9), (42.4, -1.7), (42.3, -4.7), (36.4, -5.8)]
SUN_POINTS = [(38.7, -6.4), (38.9, -3.9), (37.4, -5.6), (39.5, -6.1), (38.0, -1.4), (41.3, -0.6)]

Hours = dict[datetime, float]
Weather = dict[date, tuple[list[float], list[float]]]  # viento y sol de cada hora del día (24 y 24)


# ---------- Precios ----------

def parse_day_prices(payload: dict, zone: ZoneInfo) -> tuple[Hours, Hours]:
    """(PVPC, mayorista) en €/kWh por hora local. El mayorista viene por cuartos de hora: se hace la media."""
    out: dict[str, dict[datetime, list[float]]] = {"pvpc": {}, "spot": {}}
    for s in payload.get("included") or []:
        kind = str(s.get("type", "")).lower()
        key = "pvpc" if "pvpc" in kind else "spot" if "spot" in kind else None
        if key is None:
            continue
        for v in s["attributes"]["values"]:
            t = datetime.fromisoformat(v["datetime"]).astimezone(zone).replace(tzinfo=None)
            out[key].setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(v["value"] / 1000)
    pvpc, spot = ({t: sum(v) / len(v) for t, v in sorted(h.items())} for h in (out["pvpc"], out["spot"]))
    return pvpc, spot


def cheap(values, hours: int = CHEAP_HOURS) -> float | None:
    """La media de las horas más baratas."""
    v = sorted(values)[:hours]
    return sum(v) / len(v) if v else None


class Store:
    """El PVPC y el mayorista de los últimos días, para no pedir tres meses a REE cada vez que arranca."""

    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        self.pvpc: dict[date, Hours] = {}
        self.spot: dict[date, Hours] = {}
        self.forecasts: dict[date, dict[date, float]] = {}  # {día previsto: {día en que se previó: €/kWh}}
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            for name in ("pvpc", "spot"):
                self.add(name, {datetime.fromisoformat(t): float(v) for t, v in saved[name].items()})
            self.forecasts = {date.fromisoformat(d): {date.fromisoformat(m): float(v) for m, v in made.items()}
                              for d, made in saved.get("previsto", {}).items()}
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            self.pvpc, self.spot, self.forecasts = {}, {}, {}

    def add(self, name: str, hours: Hours) -> None:
        by_day: dict[date, Hours] = {}
        for t, v in hours.items():
            by_day.setdefault(t.date(), {})[t] = v
        getattr(self, name).update(by_day)

    def missing(self, today: date) -> list[date]:
        days = [today - timedelta(days=i) for i in range(HISTORY, 0, -1)]
        return [d for d in days if d not in self.pvpc]

    def save(self, today: date) -> None:
        first = today - timedelta(days=HISTORY)
        for name in ("pvpc", "spot"):
            setattr(self, name, {d: h for d, h in sorted(getattr(self, name).items()) if d >= first})
        data = {name: {t.isoformat(timespec="minutes"): round(v, 5) for h in getattr(self, name).values() for t, v in h.items()}
                for name in ("pvpc", "spot")}
        self.forecasts = {d: m for d, m in sorted(self.forecasts.items()) if d >= first}
        data["previsto"] = {d.isoformat(): {m.isoformat(): round(v, 5) for m, v in made.items()}
                            for d, made in self.forecasts.items()}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".precios-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)


# ---------- El ajuste ----------

def fit(rows: list[list[float]], ys: list[float], weights: list[float], ridge: float = 0.02):
    """Recta de varias variables por mínimos cuadrados con pesos. Las variables se normalizan y se frenan un poco
    (`ridge`) para que, con pocos días, ninguna se dispare. Devuelve la función que predice."""
    total, n = sum(weights), len(rows[0])
    mean = [sum(w * r[j] for w, r in zip(weights, rows)) / total for j in range(n)]
    dev = [max((sum(w * (r[j] - mean[j]) ** 2 for w, r in zip(weights, rows)) / total) ** 0.5, 1e-9) for j in range(n)]
    y0 = sum(w * y for w, y in zip(weights, ys)) / total
    x = [[(r[j] - mean[j]) / dev[j] for j in range(n)] for r in rows]
    # Ecuaciones normales, por eliminación de Gauss (la diagonal nunca es 0 gracias a `ridge`)
    m = [[sum(w * r[i] * r[j] for w, r in zip(weights, x)) + (ridge * total if i == j else 0) for j in range(n)]
         + [sum(w * r[i] * (y - y0) for w, r, y in zip(weights, x, ys))] for i in range(n)]
    for i in range(n):
        for k in range(i + 1, n):
            f = m[k][i] / m[i][i]
            m[k] = [a - f * b for a, b in zip(m[k], m[i])]
    coef = [0.0] * n
    for i in reversed(range(n)):
        coef[i] = (m[i][n] - sum(m[i][j] * coef[j] for j in range(i + 1, n))) / m[i][i]
    return lambda r: y0 + sum(c * (v - a) / d for c, v, a, d in zip(coef, r, mean, dev))


def _wholesale_rows(spot: Hours, holidays: frozenset[date]) -> dict[datetime, list[float]]:
    """Lo que explica el PVPC de cada hora: el mayorista de esa hora, la media del día (una parte del PVPC va a precio
    de futuros y no sigue al mercado) y los peajes de su periodo."""
    avg = sum(spot.values()) / len(spot)
    return {t: [v, avg, float(energy.period(t, holidays) == "llano"), float(energy.period(t, holidays) == "punta")]
            for t, v in spot.items()}


def from_wholesale(store: Store, day: date, holidays: frozenset[date]) -> Hours | None:
    """El PVPC estimado de cada hora de `day` a partir de su precio mayorista, o None si aún no ha salido."""
    if len(store.spot.get(day) or {}) < 23:
        return None
    return to_pvpc(store, day - timedelta(days=1), store.spot[day], holidays)


def _pvpc_fit(store: Store, last: date, holidays: frozenset[date]):
    """Cómo se pasa del mayorista al PVPC según las dos semanas que acaban en `last`, o None sin datos."""
    rows, ys = [], []
    for i in range(WHOLESALE_DAYS):
        d = last - timedelta(days=i)
        if store.spot.get(d) and store.pvpc.get(d):
            for t, r in _wholesale_rows(store.spot[d], holidays).items():
                if t in store.pvpc[d]:
                    rows.append(r)
                    ys.append(store.pvpc[d][t])
    if len(rows) < 7 * 23:
        return None
    return fit(rows, ys, [1.0] * len(rows), ridge=1e-4)


def to_pvpc(store: Store, last: date, spot: Hours, holidays: frozenset[date], predict=None) -> Hours | None:
    predict = predict or _pvpc_fit(store, last, holidays)
    return predict and {t: max(0.0, predict(r)) for t, r in _wholesale_rows(spot, holidays).items()}


# ---------- El tiempo ----------

def turbine(kmh: float) -> float:
    """Parte de su potencia que da un aerogenerador con ese viento: nada por debajo de 3 m/s, todo desde 12."""
    v = kmh / 3.6
    return 0.0 if v < 3 or v > 25 else min(1.0, (v ** 3 - 27) / (12 ** 3 - 27))


def weather_params() -> dict:
    points = WIND_POINTS + SUN_POINTS
    return {"latitude": ",".join(str(a) for a, _ in points), "longitude": ",".join(str(b) for _, b in points),
            "timezone": "Europe/Madrid", "past_days": HISTORY, "forecast_days": DAYS + 1,
            "hourly": "wind_speed_80m,wind_speed_10m,shortwave_radiation"}


def _hourly(places: list[dict], name: str, convert=lambda v: v) -> dict[date, list[float]]:
    """La media de todos los sitios en cada hora. Solo los días con las 24 horas en todos."""
    hours: dict[str, list[float]] = {}
    for p in places:
        for t, v in zip(p["hourly"]["time"], p["hourly"].get(name) or []):
            if v is not None:
                hours.setdefault(t, []).append(convert(v))
    days: dict[date, dict[int, float]] = {}
    for t, v in hours.items():
        if len(v) >= len(places):  # el día del cambio de hora puede venir una hora repetida
            days.setdefault(date.fromisoformat(t[:10]), {})[int(t[11:13])] = sum(v) / len(v)
    return {d: [h[i] for i in range(24)] for d, h in days.items() if len(h) == 24}


def parse_weather(payload: list[dict], today: date) -> Weather:
    """{día: (viento, sol) por horas}. El viento, a 80 m; si al modelo le faltan días a esa altura, a 10 m para todos."""
    wind_places, sun_places = payload[:len(WIND_POINTS)], payload[len(WIND_POINTS):]
    wind = _hourly(wind_places, "wind_speed_80m", turbine)
    needed = [today + timedelta(days=i) for i in range(-HISTORY + 1, DAYS)]
    # El día que se adelanta la hora solo tiene 23: se admite que falte alguno suelto
    if sum(d not in wind for d in needed) > 2:
        wind = _hourly(wind_places, "wind_speed_10m", turbine) or wind
    sun = _hourly(sun_places, "shortwave_radiation")
    return {d: (wind[d], sun[d]) for d in wind if d in sun}


# ---------- La previsión ----------

def _features(d: date, hour: int, weather: Weather, holidays: frozenset[date]) -> list[float]:
    """Viento y sol de esa hora, el viento de todo el día y qué día es."""
    wind, sun = weather[d]
    off = d.weekday() == 6 or d in holidays
    return [wind[hour], sun[hour], sum(wind) / 24, float(d.weekday() == 5 and not off), float(off)]


def predict_days(store: Store, weather: Weather, last: date, targets: list[date],
                 holidays: frozenset[date]) -> dict[date, float]:
    """El precio barato de `targets` con lo que se sabe hasta `last` incluido: el mayorista de cada hora y sus peajes."""
    train = [d for d in store.spot if last - timedelta(days=HISTORY) <= d <= last and d in weather]
    targets = [d for d in targets if d in weather]
    rates = _pvpc_fit(store, last, holidays)
    if len(train) < MIN_DAYS or not targets or rates is None:
        return {}
    spot: dict[date, Hours] = {d: {} for d in targets}
    for h in range(24):
        rows, ys, weights = [], [], []
        for d in train:
            price = store.spot[d].get(datetime(d.year, d.month, d.day, h))
            if price is not None:
                rows.append(_features(d, h, weather, holidays))
                ys.append(price)
                weights.append(0.5 ** ((last - d).days / HALF_LIFE))
        predict = fit(rows, ys, weights, RIDGE)
        for d in targets:
            spot[d][datetime(d.year, d.month, d.day, h)] = predict(_features(d, h, weather, holidays))
    return {d: cheap(to_pvpc(store, last, spot[d], holidays, rates).values()) for d in targets}


def _known(store: Store, until: date) -> dict[date, float]:
    return {d: cheap(h.values()) for d, h in store.pvpc.items() if len(h) >= 23 and d <= until}


def typical_error(store: Store, weather: Weather, today: date, holidays: frozenset[date], back: int = 28) -> float | None:
    """Cuánto falla de media estas cuatro semanas. Se rehace lo que se habría previsto con los precios de entonces y,
    cuando ya hay bastantes previsiones de verdad cumplidas, se queda el mayor de los dos errores: lo rehecho usa el
    tiempo que hizo, no el que se esperaba, y sale optimista."""
    known = _known(store, today)
    errors = []
    for i in range(back, 1, -2):
        last = today - timedelta(days=i)
        targets = [d for d in (last + timedelta(days=k) for k in range(1, DAYS - 1)) if d in known and d < today]
        errors += [abs(v - known[d]) for d, v in predict_days(store, weather, last, targets, holidays).items()]
    real = [abs(v - known[d]) for d, made in store.forecasts.items() if d in known and d >= today - timedelta(days=back)
            for v in made.values()]
    options = [sum(e) / len(e) for e, least in ((errors, 30), (real, MIN_REAL)) if len(e) >= least]
    return max(options, default=None)


@dataclass(frozen=True)
class Forecast:
    """Lo que cuesta calcular: se hace al bajar datos nuevos, no en cada consulta de la tablet."""
    tomorrow: Hours | None = None  # el PVPC de mañana según el mayorista, si aún no está publicado
    day: date | None = None        # qué día era «hoy» al calcularlo
    days: dict[date, float] = field(default_factory=dict)
    error: float | None = None


def forecast(store: Store, weather: Weather, today: date, holidays: frozenset[date]) -> Forecast:
    tomorrow = today + timedelta(days=1)
    published = len(store.pvpc.get(tomorrow) or {}) >= 23
    estimate = None if published else from_wholesale(store, tomorrow, holidays)
    # Con el mayorista de mañana ya se ajusta también con ese día
    last = tomorrow if published or estimate else today
    if last == tomorrow and not published:
        store = _with_estimate(store, tomorrow, estimate)
    targets = [today + timedelta(days=i) for i in range(1, DAYS) if today + timedelta(days=i) > last]
    return Forecast(estimate, today, predict_days(store, weather, last, targets, holidays),
                    typical_error(store, weather, today, holidays))


def _with_estimate(store: Store, day: date, hours: Hours) -> Store:
    out = copy.copy(store)
    out.pvpc = {**store.pvpc, day: hours}
    return out


def build(store: Store, now: datetime, guess: Forecast) -> dict | None:
    """Los próximos días, con su precio, de dónde sale y si merece la pena esperar. `now`, hora local sin zona."""
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    if len(store.pvpc.get(today) or {}) < 23:
        return None
    hour = now.replace(minute=0, second=0, microsecond=0)
    out = [{"fecha": today, "eur": cheap(v for t, v in store.pvpc[today].items() if t >= hour), "tipo": "publicado"}]
    if len(store.pvpc.get(tomorrow) or {}) >= 23:
        out.append({"fecha": tomorrow, "eur": cheap(store.pvpc[tomorrow].values()), "tipo": "publicado"})
    elif guess.tomorrow and guess.day == today:
        out.append({"fecha": tomorrow, "eur": cheap(guess.tomorrow.values()), "tipo": "mayorista"})
    out += [{"fecha": d, "eur": v, "tipo": "prevision"} for d, v in sorted(guess.days.items()) if d > out[-1]["fecha"]]
    return {"dias": out, "error": guess.error, "consejo": advice(out, guess.error)}


def advice(days: list[dict], error: float | None) -> dict:
    """¿Esperar? Solo si un día previsto baja del mejor precio que ya se conoce más de lo que suele fallar la previsión.
    `ahorro`, en €/kWh sin impuestos, es respecto al día de `frente`."""
    sure = min((d for d in days if d["tipo"] != "prevision"), key=lambda d: d["eur"])
    guess = min((d for d in days if d["tipo"] == "prevision"), key=lambda d: d["eur"], default=None)
    margin = max(MIN_MARGIN, error or 0.0)
    if guess and error is not None and sure["eur"] - guess["eur"] > margin:
        return {"esperar": True, "fecha": guess["fecha"], "frente": sure["fecha"], "ahorro": sure["eur"] - guess["eur"],
                "previsto": True}
    return {"esperar": sure["fecha"] != days[0]["fecha"] and days[0]["eur"] - sure["eur"] > MIN_MARGIN,
            "fecha": sure["fecha"], "frente": days[0]["fecha"], "ahorro": max(0.0, days[0]["eur"] - sure["eur"]), "previsto": False}


def to_json(data: dict | None) -> dict | None:
    if data is None:
        return None
    r = lambda v: None if v is None else round(v, 4)  # noqa: E731
    c = data["consejo"]
    return {"horas": CHEAP_HOURS, "error": r(data["error"]),
            "dias": [{"fecha": d["fecha"].isoformat(), "eur_kwh": r(d["eur"]), "tipo": d["tipo"]} for d in data["dias"]],
            "consejo": {**c, "fecha": c["fecha"].isoformat(), "frente": c["frente"].isoformat(), "ahorro": r(c["ahorro"])}}


class Outlook:
    """Baja los precios y el tiempo en segundo plano: el primer día son tres meses y no puede hacer esperar al panel."""

    def __init__(self, client: httpx.AsyncClient | None, store: Store | None = None):
        self.client, self.store = client, store or Store()
        self.weather: Weather = {}
        self.guess = Forecast()
        self._weather_at: datetime | None = None
        self._cache: tuple[tuple, dict | None] | None = None
        self._version = 0

    async def _prices(self, start: date, end: date) -> None:
        r = await self.client.get(energy.REE_URL, params=energy.ree_params(start, end), timeout=TIMEOUT)
        r.raise_for_status()
        pvpc, spot = parse_day_prices(r.json(), config.zone())
        self.store.add("pvpc", pvpc)
        self.store.add("spot", spot)

    async def refresh(self, now: datetime) -> None:
        today = now.date()
        missing = self.store.missing(today)
        while missing:  # REE da como mucho un mes por horas en cada consulta
            start = missing[0]
            end = min(start + timedelta(days=27), missing[-1])
            await self._prices(start, end)
            missing = [d for d in missing if d > end]
        await self._prices(today, today + timedelta(days=1))
        if self._weather_at is None or (now - self._weather_at).total_seconds() >= WEATHER_S:
            try:
                r = await self.client.get(OPEN_METEO, params=weather_params(), timeout=TIMEOUT)
                r.raise_for_status()
                self.weather, self._weather_at = parse_weather(r.json(), today), now
            except (httpx.HTTPError, ValueError, KeyError) as e:  # los precios ya bajados sirven igual
                await self.update(today)
                raise RuntimeError(f"Open-Meteo: {e or e.__class__.__name__}") from e
        await self.update(today)

    async def update(self, today: date) -> None:
        """Rehace la previsión (en otro hilo: son unos segundos en un equipo modesto) y apunta la de hoy."""
        self.guess = await asyncio.to_thread(forecast, self.store, self.weather, today, calendarios.national_holidays())
        for d, v in self.guess.days.items():
            self.store.forecasts.setdefault(d, {}).setdefault(today, v)  # la primera de cada día
        self.store.save(today)
        self._version += 1

    def view(self, now: datetime) -> dict | None:
        """Para la tablet. Solo se vuelve a calcular con datos nuevos o al cambiar de hora."""
        key = (now.replace(minute=0, second=0, microsecond=0), self._version)
        if self._cache is None or self._cache[0] != key:
            self._cache = (key, to_json(build(self.store, now, self.guess)))
        return self._cache[1]

    async def run(self) -> None:
        while True:
            try:
                await self.refresh(datetime.now(config.zone()).replace(tzinfo=None))
                wait = REFRESH_S
            except Exception as e:  # noqa: BLE001 — con lo que ya hubiera; se reintenta enseguida
                log.warning("Previsión de la luz: %s", e or e.__class__.__name__)
                wait = RETRY_S
            await asyncio.sleep(wait)
