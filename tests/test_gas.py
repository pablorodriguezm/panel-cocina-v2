import asyncio
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app import avisos, config, gas


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    monkeypatch.setenv("NETATMO_CLIENT_ID", "app1")
    monkeypatch.setenv("NETATMO_CLIENT_SECRET", "secreto")
    monkeypatch.setenv("NETATMO_REFRESH_TOKEN", "refresco-portainer")
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def write_cfg(p, text):
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n" + text, encoding="utf-8")
    config.load.cache_clear()


def run(coro):
    return asyncio.run(coro)


Z = ZoneInfo("Europe/Madrid")


def ts(y, m, d):
    return str(int(datetime(y, m, d, tzinfo=Z).timestamp()))


# ---------- Cuentas ----------

def test_day_cost_with_the_tur_and_taxes():
    # 16/12/2026: TUR.1 0,0525259 + impuesto 0,00234, IVA 21 %; 3 h × 8 kWh + 1 kWh de agua caliente
    d = gas.day_cost(date(2026, 12, 16), 3 * 3600)
    price = (0.0525259 + 0.00234) * 1.21
    assert d["horas"] == 3 and d["kwh"] == 25 and d["kwh_calefaccion"] == 24 and d["kwh_agua"] == 1
    assert d["eur"] == round(25 * price, 2)
    # Fijos: término fijo 3,83 €/mes + contador 0,58, con IVA, prorrateados por día
    assert d["eur_fijos"] == round((3.83 + 0.58) * 12 / 365 * 1.21, 2)
    # Hoy a mediodía: medio día de agua caliente
    assert gas.day_cost(date(2026, 12, 16), 0, 0.5)["kwh"] == 0.5


def test_matches_the_autumn_bill():
    # Factura del 01/10 al 03/12/2026: 358 kWh con 37,9 h de caldera (Netatmo); con 8 kWh/h y 1 kWh/día sale cerca
    write_cfg(config.CONFIG_PATH, "gas: {kwh_por_hora: 8.0, agua_caliente_kwh_dia: 1.0}\n")
    d = gas.day_cost(date(2026, 11, 1), 37.9 * 3600)
    assert abs(d["kwh_calefaccion"] + 63 * 1.0 - 358) < 20


def test_summary_today_month_and_since_the_reading(cfg):
    write_cfg(cfg, "gas: {lectura: 2026-12-03, agua_caliente_kwh_dia: 0}\n")
    days = {"2026-11-30": 7200.0, "2026-12-02": 3600.0, "2026-12-03": 3600.0, "2026-12-16": 1800.0}
    s = gas.summary(days, datetime(2026, 12, 16, 12, 0, tzinfo=Z))
    assert s["hoy"]["horas"] == 0.5 and s["hoy"]["kwh"] == 4
    assert s["ayer"]["horas"] == 0
    assert s["mes"]["desde"] == "2026-12-01" and s["mes"]["dias"] == 16 and s["mes"]["horas"] == 2.5
    assert s["mes_anterior"]["desde"] == "2026-11-01" and s["mes_anterior"]["horas"] == 2
    assert s["lectura"]["desde"] == "2026-12-03" and s["lectura"]["horas"] == 1.5   # el día de la lectura cuenta
    assert s["mes"]["eur_total"] == pytest.approx(s["mes"]["eur"] + s["mes"]["eur_fijos"], abs=0.01)


def test_without_a_tur_price_there_are_no_euros():
    d = gas.day_cost(date(2025, 9, 1), 3600)
    assert d["kwh"] == 9 and d["eur"] is None and d["eur_fijos"] is None


# ---------- Lo que devuelve Netatmo ----------

def test_find_modules_and_parse_days():
    homes = {"body": {"homes": [{"modules": [
        {"id": "70:ee:50:00:00:01", "type": "NAPlug"},
        {"id": "04:00:00:00:00:02", "type": "NATherm1", "bridge": "70:ee:50:00:00:01"},
        {"id": "09:00:00:00:00:03", "type": "NRV", "bridge": "70:ee:50:00:00:01"}]}]}}
    assert gas.find_modules(homes) == ("70:ee:50:00:00:01", "04:00:00:00:00:02")
    assert gas.find_modules({"body": {"homes": [{"modules": [{"id": "x", "type": "NRV"}]}]}}) is None
    days = gas.parse_days({"body": {ts(2026, 12, 15): [10293], ts(2026, 12, 16): [20212], "x": [1]}}, Z)
    assert days == {"2026-12-15": 10293.0, "2026-12-16": 20212.0}
    beg = int(ts(2026, 12, 15))
    assert gas.parse_days({"body": [{"beg_time": beg, "step_time": 86400, "value": [[60], [120]]}]}, Z) == {
        "2026-12-15": 60.0, "2026-12-16": 120.0}


# ---------- Descarga ----------

def fake_netatmo(log, *, refresh_status=200, rotate=True):
    n = {"tokens": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        log.append((path, dict(request.url.params), request.content.decode()))
        if path == "/oauth2/token":
            n["tokens"] += 1
            if refresh_status != 200:
                return httpx.Response(refresh_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"acceso{n['tokens']}", "expires_in": 10800,
                                             "refresh_token": f"refresco{n['tokens']}" if rotate else None})
        assert request.headers["Authorization"].startswith("Bearer acceso")
        if path == "/api/homesdata":
            return httpx.Response(200, json={"body": {"homes": [{"modules": [
                {"id": "plug", "type": "NAPlug"}, {"id": "therm", "type": "NATherm1", "bridge": "plug"}]}]}})
        if path == "/api/getmeasure":
            return httpx.Response(200, json={"body": {ts(2026, 12, 15): [10293], ts(2026, 12, 16): [20212]}})
        return httpx.Response(404)
    return handler


def make(tmp_path, handler, now=datetime(2026, 12, 16, 16, 0)):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return gas.Gas(client, gas.Store(tmp_path / "gas.json"), clock=lambda: now.replace(tzinfo=Z))


def test_refresh_backfills_and_keeps_the_new_refresh_token(tmp_path):
    log = []
    g = make(tmp_path, fake_netatmo(log))
    run(g.tick())
    assert g.error is None
    assert [p for p, _, _ in log] == ["/oauth2/token", "/api/homesdata", "/api/getmeasure"]
    body = log[0][2]
    assert "grant_type=refresh_token" in body and "refresh_token=refresco-portainer" in body and "client_secret=secreto" in body
    q = log[2][1]
    assert q["device_id"] == "plug" and q["module_id"] == "therm" and q["type"] == "sum_boiler_on" and q["scale"] == "1day"
    # La primera vez, el último año y pico; los días sin dato, 0 h
    assert int(q["date_begin"]) == int(datetime(2025, 9, 22, tzinfo=Z).timestamp())
    s = gas.Store(tmp_path / "gas.json")
    assert s.days["2026-12-16"] == 20212 and s.days["2026-12-01"] == 0 and len(s.days) == 451
    assert s.tokens["refresh"] == "refresco1" and s.modules == ["plug", "therm"]
    assert (tmp_path / "gas.json").stat().st_mode & 0o777 == 0o600
    # Nada de tokens ni identificadores hacia la tablet
    out = json.dumps({"v": g.view(), "h": g.health()})
    assert "refresco" not in out and "acceso" not in out and "therm" not in out and "secreto" not in out
    assert g.view()["hoy"]["horas"] == round(20212 / 3600, 2)


def test_next_pass_reuses_the_token_and_asks_only_recent_days(tmp_path):
    log = []
    g = make(tmp_path, fake_netatmo(log))
    run(g.tick())
    log.clear()
    run(g.tick())
    assert [p for p, _, _ in log] == ["/api/getmeasure"]
    assert int(log[0][1]["date_begin"]) == int(datetime(2026, 12, 15, tzinfo=Z).timestamp())


def test_after_a_restart_uses_the_saved_refresh_token_unless_portainer_has_a_new_one(tmp_path, monkeypatch):
    log = []
    run(make(tmp_path, fake_netatmo(log)).tick())
    st = gas.Store(tmp_path / "gas.json")
    st.tokens["expira"] = 0
    st.save()
    log.clear()
    g = make(tmp_path, fake_netatmo(log))
    run(g.tick())
    assert "refresh_token=refresco1" in log[0][2]
    # Otro token en Portainer: se usa ese
    monkeypatch.setenv("NETATMO_REFRESH_TOKEN", "otro-nuevo")
    st = gas.Store(tmp_path / "gas.json")
    st.tokens["expira"] = 0
    st.save()
    log.clear()
    run(make(tmp_path, fake_netatmo(log)).tick())
    assert "refresh_token=otro-nuevo" in log[0][2]


def test_rejected_refresh_token_shows_in_health_and_alerts(tmp_path):
    g = make(tmp_path, fake_netatmo([], refresh_status=400))
    run(g.tick())
    assert "token de refresco" in g.error
    alerts = avisos.build(datetime(2026, 12, 16, 16, 0, tzinfo=Z), sources={}, extra={}, lists=[], shelly={}, gas=g.health())
    assert any(a["id"] == "gas:netatmo" for a in alerts)


def test_not_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("NETATMO_REFRESH_TOKEN")
    g = gas.Gas(None, gas.Store(tmp_path / "gas.json"))
    assert not g.configured() and g.view() is None
