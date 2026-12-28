"""Previsión del precio de los próximos días (app/prevision.py)."""
import asyncio
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from app import prevision as p

TODAY = date(2026, 10, 16)  # viernes
NOW = datetime(2026, 10, 16, 15, 20)
NO_HOLIDAYS = frozenset()


def wind(d):
    return ((d.toordinal() * 7) % 10) / 10


def level(d):
    """El precio inventado: baja con el viento y el fin de semana."""
    return 0.16 - 0.10 * wind(d) - (0.02 if d.weekday() >= 5 else 0)


def hours(d, base):
    return {datetime(d.year, d.month, d.day, h): base + 0.005 * h for h in range(24)}


@pytest.fixture
def store(tmp_path):
    s = p.Store(tmp_path / "precios.json")
    for i in range(-90, 1):
        d = TODAY + timedelta(days=i)
        s.add("pvpc", hours(d, level(d)))
        s.add("spot", hours(d, level(d) - 0.03))
    return s


WEATHER = {d: ([wind(d)] * 24, [100.0] * 24) for d in (TODAY + timedelta(days=i) for i in range(-90, 9))}


def build(store, weather, now):
    return p.build(store, now, p.forecast(store, weather, now.date(), NO_HOLIDAYS))


def test_quarter_hours_are_averaged_and_series_split():
    v = lambda t, x: {"datetime": t, "value": x}  # noqa: E731
    payload = {"included": [
        {"type": "PVPC", "attributes": {"values": [v("2026-10-16T00:00:00.000+02:00", 100)]}},
        {"type": "Precio mercado spot", "attributes": {"values": [
            v(f"2026-10-16T00:{m:02d}:00.000+02:00", x) for m, x in ((0, 40), (15, 50), (30, 60), (45, 70))]}}]}
    pvpc, spot = p.parse_day_prices(payload, ZoneInfo("Europe/Madrid"))
    assert pvpc == {datetime(2026, 10, 16): 0.1}
    assert spot == {datetime(2026, 10, 16): pytest.approx(0.055)}


def test_forecast_follows_wind_and_weekend(store):
    out = build(store, WEATHER, NOW)
    assert [d["tipo"] for d in out["dias"]] == ["publicado"] + ["prevision"] * 6
    for d in out["dias"][1:]:
        assert d["eur"] == pytest.approx(level(d["fecha"]) + 0.01, abs=0.012)  # media de las horas 0 a 4
    assert out["error"] < 0.01


def test_today_only_counts_the_hours_left(store):
    out = build(store, WEATHER, NOW)
    assert out["dias"][0]["eur"] == pytest.approx(level(TODAY) + 0.005 * 17)  # de las 15 a las 19


def test_tomorrow_from_wholesale_then_published(store):
    tomorrow = TODAY + timedelta(days=1)
    store.add("spot", hours(tomorrow, level(tomorrow) - 0.03))
    day = build(store, WEATHER, NOW)["dias"][1]
    assert day["tipo"] == "mayorista" and day["eur"] == pytest.approx(level(tomorrow) + 0.01, abs=0.003)
    store.add("pvpc", hours(tomorrow, level(tomorrow)))
    assert build(store, WEATHER, NOW)["dias"][1]["tipo"] == "publicado"


def test_without_weather_only_known_days_and_without_today_nothing(store):
    out = build(store, {}, NOW)
    assert [d["tipo"] for d in out["dias"]] == ["publicado"] and out["error"] is None
    assert out["consejo"]["previsto"] is False
    assert build(store, WEATHER, NOW + timedelta(days=5)) is None


def _day(i, eur, tipo):
    return {"fecha": TODAY + timedelta(days=i), "eur": eur, "tipo": tipo}


def test_advice_waits_only_beyond_the_usual_error():
    days = [_day(0, 0.15, "publicado"), _day(1, 0.10, "publicado"), _day(2, 0.085, "prevision")]
    assert p.advice(days, 0.02) == {"esperar": True, "fecha": TODAY + timedelta(days=1), "frente": TODAY,
                                    "ahorro": pytest.approx(0.05), "previsto": False}
    days[2]["eur"] = 0.06
    a = p.advice(days, 0.02)
    assert a["previsto"] and a["fecha"] == TODAY + timedelta(days=2) and a["frente"] == TODAY + timedelta(days=1) and a["ahorro"] == pytest.approx(0.04)
    assert p.advice([_day(0, 0.10, "publicado"), _day(1, 0.095, "publicado")], 0.02)["esperar"] is False


def _weather_payload(wind80=20.0):
    times = [(datetime(2026, 7, 18) + timedelta(hours=h)).isoformat(timespec="minutes") for h in range(98 * 24)]
    n = len(times)
    place = {"hourly": {"time": times, "wind_speed_80m": [wind80] * n, "wind_speed_10m": [30.0] * n,
                        "shortwave_radiation": [100.0] * n}}
    return [place] * (len(p.WIND_POINTS) + len(p.SUN_POINTS))


def test_weather_uses_10_m_wind_when_80_m_is_missing():
    assert p.parse_weather(_weather_payload(), TODAY)[TODAY] == ([pytest.approx(p.turbine(20))] * 24, [100.0] * 24)
    assert p.parse_weather(_weather_payload(None), TODAY)[TODAY] == ([pytest.approx(p.turbine(30))] * 24, [100.0] * 24)


def test_turbine_curve():
    assert p.turbine(5) == 0 and p.turbine(50) == 1 and p.turbine(100) == 0
    assert 0 < p.turbine(25) < p.turbine(35) < 1


def test_refresh_downloads_history_once_and_saves_it(tmp_path, monkeypatch):
    monkeypatch.setattr(p.config, "zone", lambda: ZoneInfo("Europe/Madrid"))
    asked = []

    def answer(request):
        if "open-meteo" in request.url.host:
            asked.append("tiempo")
            return httpx.Response(200, json=_weather_payload())
        q = request.url.params
        start, end = date.fromisoformat(q["start_date"][:10]), date.fromisoformat(q["end_date"][:10])
        assert (end - start).days < 31
        asked.append(start)
        values = [{"datetime": f"{start + timedelta(days=i)}T{h:02d}:00:00.000+02:00", "value": 100 + h}
                  for i in range((end - start).days + 1) for h in range(24) if start + timedelta(days=i) <= TODAY]
        return httpx.Response(200, json={"included": [{"type": "PVPC", "attributes": {"values": values}},
                                                      {"type": "Precio mercado spot", "attributes": {"values": values}}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            o = p.Outlook(client, p.Store(tmp_path / "precios.json"))
            await o.refresh(NOW)
            first = len(asked)
            assert o.view(NOW)["dias"][0]["eur_kwh"] == pytest.approx(0.117)
            await o.refresh(NOW + timedelta(minutes=30))
            return first
    first = asyncio.run(scenario())
    assert first == 6 and asked[first:] == [TODAY]  # la segunda vez, solo hoy y mañana; el tiempo aún vale
    again = p.Store(tmp_path / "precios.json")
    assert not again.missing(TODAY) and len(again.spot[TODAY]) == 24


def test_broken_file_starts_empty(tmp_path):
    (tmp_path / "precios.json").write_text('{"pvpc": []}')
    assert p.Store(tmp_path / "precios.json").pvpc == {}


def test_error_uses_real_forecasts_when_they_were_worse(store):
    assert p.typical_error(store, WEATHER, TODAY, NO_HOLIDAYS) < 0.01
    real = {d: p.cheap(h.values()) for d, h in store.pvpc.items()}
    for i in range(1, 11):
        d = TODAY - timedelta(days=i)
        store.forecasts[d] = {d - timedelta(days=2): real[d] + 0.04, d - timedelta(days=3): real[d] - 0.04}
    assert p.typical_error(store, WEATHER, TODAY, NO_HOLIDAYS) == pytest.approx(0.04)


def test_forecasts_are_saved_once_a_day(store):
    o = p.Outlook(None, store)
    o.weather = WEATHER
    asyncio.run(o.update(TODAY))
    first = dict(store.forecasts[TODAY + timedelta(days=3)])
    store.add("spot", hours(TODAY, 0.5))
    asyncio.run(o.update(TODAY))
    assert p.Store(store.path).forecasts[TODAY + timedelta(days=3)] == pytest.approx(first, abs=1e-5)


def test_prices_survive_a_weather_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(p.config, "zone", lambda: ZoneInfo("Europe/Madrid"))

    def answer(request):
        if "open-meteo" in request.url.host:
            return httpx.Response(429)
        start = date.fromisoformat(request.url.params["start_date"][:10])
        values = [{"datetime": f"{start + timedelta(days=i)}T{h:02d}:00:00.000+02:00", "value": 100}
                  for i in range(28) for h in range(24) if start + timedelta(days=i) <= TODAY]
        return httpx.Response(200, json={"included": [{"type": "PVPC", "attributes": {"values": values}}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            o = p.Outlook(client, p.Store(tmp_path / "precios.json"))
            with pytest.raises(RuntimeError, match="Open-Meteo"):
                await o.refresh(NOW)
            return o.view(NOW)
    assert [d["tipo"] for d in asyncio.run(scenario())["dias"]] == ["publicado"]
    assert not p.Store(tmp_path / "precios.json").missing(TODAY)
