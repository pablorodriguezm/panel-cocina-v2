import asyncio
from datetime import date, datetime

import httpx
import pytest

from app import calefaccion, config, datadis


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    monkeypatch.setenv("DATADIS_USUARIO", "12345678Z")
    monkeypatch.setenv("DATADIS_CLAVE", "clave")
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def write_cfg(p, text):
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n" + text, encoding="utf-8")
    config.load.cache_clear()


def run(coro):
    return asyncio.run(coro)


# ---------- Lo que devuelve Datadis ----------

def test_hours_end_at_the_given_time_and_flag_estimates():
    rows = [{"cups": "ES1", "date": "2026/12/01", "time": "01:00", "consumptionKWh": 0.5, "obtainMethod": "Real"},
            {"cups": "ES1", "date": "2026/12/01", "time": "24:00", "consumptionKWh": 0.25, "obtainMethod": "Estimada"},
            {"date": "2026/12/01", "time": "xx", "consumptionKWh": 1}]
    hours = datadis.parse_hours(rows)
    assert [h["time"] for h in hours] == [datetime(2026, 12, 1, 0), datetime(2026, 12, 1, 23)]
    assert [h["estimado"] for h in hours] == [False, True]


def test_hours_also_from_the_v2_shape():
    assert len(datadis.parse_hours({"timeCurve": [{"date": "2026/12/01", "time": "02:00", "consumptionKWh": 1}]})) == 1


def test_the_25th_hour_counts_in_the_last_hour_of_the_day():
    hours = datadis.parse_hours([{"date": "2026/10/25", "time": "25:00", "consumptionKWh": 0.3}])
    assert hours[0]["time"] == datetime(2026, 10, 25, 23)


def test_max_power_by_month_and_period_in_kw():
    rows = [{"date": "2026/11/03", "time": "20:15", "maxPower": 5160, "period": "PUNTA"},
            {"date": "2026/11/20", "time": "12:00", "maxPower": 4200, "period": "LLANO"},
            {"date": "2026/11/09", "time": "02:30", "maxPower": 6900, "period": "VALLE"},
            {"date": "2026/12/02", "time": "03:00", "maxPower": 3.1, "period": "2"}]
    out = datadis.parse_max_power(rows)
    assert out["2026-11"]["p1"] == {"kw": 5.16, "cuando": "2026-11-03T20:15"}  # punta y llano son P1: el mayor
    assert out["2026-11"]["p2"]["kw"] == 6.9
    assert out["2026-12"]["p2"]["kw"] == 3.1


def test_contract_and_supply():
    assert datadis.parse_contract([{"contractedPowerkW": [4.5, 7.0]}]) == {"p1": 4.5, "p2": 7.0}
    assert datadis.parse_contract({"contract": [{"contractedPowerkW": [5]}]}) == {"p1": 5.0, "p2": 5.0}
    supplies = [{"cups": "ESVIEJO", "distributorCode": "2", "validDateTo": "2020/01/01"},
                {"cups": "ESNUEVO", "distributorCode": 2, "pointType": 5, "distributor": "I-DE", "validDateTo": None}]
    assert datadis.parse_supply(supplies)["cups"] == "ESNUEVO"
    assert datadis.parse_supply(supplies, "esviejo")["cups"] == "ESVIEJO"
    assert datadis.parse_supply([]) is None


# ---------- Días y resumen ----------

def test_day_records_by_period_with_taxes():
    hours = [{"time": datetime(2026, 12, 1, 3), "kwh": 2.0, "estimado": False},   # martes: valle
             {"time": datetime(2026, 12, 1, 11), "kwh": 1.0, "estimado": False},  # punta
             {"time": datetime(2026, 12, 1, 9), "kwh": 0.5, "estimado": True}]    # llano
    prices = {datetime(2026, 12, 1, 3): 0.10, datetime(2026, 12, 1, 11): 0.20, datetime(2026, 12, 1, 9): 0.15}
    d = datadis.day_records(hours, prices, tax_factor=1.1)["2026-12-01"]
    assert d["kwh"] == 3.5 and d["periodos"] == {"valle": 2.0, "llano": 0.5, "punta": 1.0}
    assert d["eur"] == round((0.2 + 0.2 + 0.075) * 1.1, 2) and d["estimado"]


def test_no_euros_when_an_hour_has_no_price():
    hours = [{"time": datetime(2026, 12, 1, 3), "kwh": 2.0, "estimado": False}]
    assert datadis.day_records(hours, {})["2026-12-01"]["eur"] is None


def day(kwh, eur=1.0):
    return {"kwh": kwh, "periodos": {"valle": kwh / 2, "llano": kwh / 4, "punta": kwh / 4}, "eur": eur,
            "estimado": False, "horas": 24}


def test_summary_months_peaks_and_contracted(tmp_path):
    s = datadis.Store(tmp_path / "d.json")
    s.days = {"2026-11-30": day(10), "2026-12-01": day(12), "2026-12-02": day(8, 2.0)}
    s.power = {"2026-11": {"p1": {"kw": 5.16, "cuando": "2026-11-03T20:15"}},
               "2026-12": {"p1": {"kw": 3.8, "cuando": "2026-12-01T20:00"}, "p2": {"kw": 6.0, "cuando": "2026-12-02T03:00"}}}
    s.contract = {"p1": 4.5, "p2": 7.0}
    out = datadis.summary(s, date(2026, 12, 3))
    assert not out["por_factura"]
    assert out["actual"]["desde"] == "2026-12-01" and out["actual"]["hasta"] == "2026-12-31"
    t = out["actual"]["total"]
    assert t["kwh"] == 20 and t["eur"] == 3.0 and t["dias"] == 2
    assert out["anterior"]["total"]["kwh"] == 10 and out["anterior"]["desde"] == "2026-11-01"
    assert out["hasta"] == "2026-12-02"
    assert out["potencia"][0]["mes"] == "2026-12" and out["potencia"][0]["p1"]["uso"] == round(3.8 / 4.5, 2)
    assert out["potencia"][1]["p1"]["uso"] == round(5.16 / 4.5, 2)  # por encima de la contratada
    assert out["potencia_12m"] == {"p1": 5.16, "p2": 6.0}
    assert out["actual"]["factura"] is None  # sin términos fijos en config.yaml


def test_contracted_power_from_config_wins(cfg, tmp_path):
    write_cfg(cfg, "datadis: {potencia_contratada: {p1: 5.75, p2: 7}}\n")
    s = datadis.Store(tmp_path / "d.json")
    s.contract = {"p1": 4.5, "p2": 7.0}
    assert datadis.contracted(s) == {"p1": 5.75, "p2": 7.0}


@pytest.mark.parametrize("today, current, previous", [
    (date(2026, 12, 9), ("2026-11-25", "2026-12-24"), ("2026-10-25", "2026-11-24")),
    (date(2026, 12, 25), ("2026-12-25", "2027-01-24"), ("2026-11-25", "2026-12-24")),
    (date(2027, 1, 3), ("2026-12-25", "2027-01-24"), ("2026-11-25", "2026-12-24")),
])
def test_billing_periods(today, current, previous):
    (a, b), (c, d) = datadis.periods(today, 25)
    assert (a.isoformat(), b.isoformat()) == current and (c.isoformat(), d.isoformat()) == previous


def test_billing_day_31_in_short_months():
    (a, b), (c, d) = datadis.periods(date(2027, 3, 10), 31)
    assert (a, b) == (date(2027, 2, 28), date(2027, 3, 30))
    assert (c, d) == (date(2027, 1, 31), date(2027, 2, 27))


def test_calendar_months_without_billing_day():
    (a, b), (c, d) = datadis.periods(date(2026, 3, 15), None)
    assert (a, b, c, d) == (date(2026, 3, 1), date(2026, 3, 31), date(2026, 2, 1), date(2026, 2, 28))


def test_summary_by_billing_period(cfg, tmp_path):
    write_cfg(cfg, "datadis: {dia_inicio_factura: 25, termino_potencia_eur_kw_dia: {p1: 0.1, p2: 0.01}}\n")
    s = datadis.Store(tmp_path / "d.json")
    s.days = {"2026-11-24": day(10), "2026-11-25": day(12), "2026-12-08": day(8)}
    s.contract = {"p1": 4.5, "p2": 7.0}
    out = datadis.summary(s, date(2026, 12, 9))
    assert out["por_factura"]
    assert out["actual"]["desde"] == "2026-11-25" and out["actual"]["total"]["kwh"] == 20
    assert out["anterior"]["hasta"] == "2026-11-24" and out["anterior"]["total"]["kwh"] == 10
    assert out["actual"]["factura"]["completo"] is False  # 2 días de 30: llevada al cierre


def test_the_bill_of_27_11_2026_comes_out(cfg):
    """La factura real: 29 días, 91,56 € de energía sin impuestos y los términos fijos de su página 2 → 132,83 €
    (5 céntimos menos porque el bono social también paga impuesto eléctrico)."""
    write_cfg(cfg, "datadis: {termino_potencia_eur_kw_dia: {p1: 0.084432, p2: 0.001988}, otros_eur_dia: 0.051318}\n")
    energy = 91.56 * calefaccion.electricity_with_taxes(1.0)
    b = datadis.bill({"eur": energy, "dias": 29, "kwh": 556}, date(2026, 10, 26), date(2026, 11, 23), {"p1": 4.5, "p2": 7.0})
    assert b["completo"] and abs(b["eur"] - 132.83) < 0.10


def test_bill_estimate_with_fixed_terms(cfg):
    write_cfg(cfg, "datadis: {termino_potencia_eur_kw_dia: {p1: 0.1, p2: 0.01}, otros_eur_dia: 0.03}\n")
    t = calefaccion.cfg()
    b = datadis.bill({"eur": 10.0, "dias": 10, "kwh": 100}, date(2026, 11, 1), date(2026, 11, 30), {"p1": 4.5, "p2": 7})
    fixed = (0.1 * 4.5 + 0.01 * 7) * 30 * (1 + float(t["impuesto_electrico"]))
    assert b["energia"] == 30.0
    assert b["fijos"] == round((fixed + 0.9) * (1 + float(t["iva"])), 2)
    assert b["eur"] == round(30 + (fixed + 0.9) * (1 + float(t["iva"])), 2)


def test_store_round_trip_and_trim(tmp_path):
    s = datadis.Store(tmp_path / "d.json")
    s.merge({"2024-01-01": day(1), "2026-12-01": day(2)}, {"2024-01": {"p1": {"kw": 1, "cuando": "x"}},
                                                           "2026-12": {"p2": {"kw": 2, "cuando": "y"}}}, date(2026, 12, 3))
    s.updated = "2026-12-03T08:00:00+01:00"
    s.save()
    again = datadis.Store(tmp_path / "d.json")
    assert list(again.days) == ["2026-12-01"] and list(again.power) == ["2026-12"]
    assert again.updated == "2026-12-03T08:00:00+01:00"


# ---------- Descarga ----------

def fake_api(log, *, login_status=200, expire_once=False):
    state = {"expired": expire_once}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        log.append((request.method, path, dict(request.url.params)))
        if path.endswith("/tokens/login"):
            body = request.content.decode()
            assert "username=12345678Z" in body and "password=clave" in body
            return httpx.Response(login_status, text="TOKEN123")
        if path.startswith("/api-private/"):
            assert request.headers["Authorization"] == "Bearer TOKEN123"
            if state["expired"]:
                state["expired"] = False
                return httpx.Response(401)
        if path.endswith("/get-supplies"):
            return httpx.Response(200, json=[{"cups": "ES1", "distributorCode": "2", "pointType": 5, "distributor": "I-DE"}])
        if path.endswith("/get-contract-detail"):
            return httpx.Response(200, json=[{"contractedPowerkW": [4.5, 7.0]}])
        if path.endswith("/get-consumption-data"):
            return httpx.Response(200, json=[{"date": "2026/12/01", "time": f"{h:02d}:00", "consumptionKWh": 0.5,
                                              "obtainMethod": "Real"} for h in range(1, 25)])
        if path.endswith("/get-max-power"):
            return httpx.Response(200, json=[{"date": "2026/12/01", "time": "20:15", "maxPower": 4800, "period": "PUNTA"}])
        if "apidatos.ree.es" in str(request.url):
            values = [{"datetime": f"2026-12-01T{h:02d}:00:00.000+01:00", "value": 100.0} for h in range(24)]
            return httpx.Response(200, json={"included": [{"type": "PVPC", "attributes": {"values": values}}]})
        return httpx.Response(404)
    return handler


def make(tmp_path, handler, now=datetime(2026, 12, 3, 8, 0)):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return datadis.Datadis(client, datadis.Store(tmp_path / "d.json"), clock=lambda: now.replace(tzinfo=config.zone()))


def test_refresh_downloads_everything_and_saves(tmp_path):
    log = []
    d = make(tmp_path, fake_api(log))
    run(d.tick())
    assert d.error is None
    paths = [p.rsplit("/", 1)[-1] for _, p, _ in log]
    assert paths[:4] == ["login", "get-supplies", "get-contract-detail", "get-consumption-data"]
    params = next(q for _, p, q in log if p.endswith("get-consumption-data"))
    # La primera vez, el último año; con el CUPS y la distribuidora del suministro
    assert params["startDate"] == "2026/01" and params["endDate"] == "2026/12" and params["cups"] == "ES1"
    assert params["distributorCode"] == "2" and params["measurementType"] == "0" and params["pointType"] == "5"
    s = datadis.Store(tmp_path / "d.json")
    assert s.days["2026-12-01"]["kwh"] == 12 and s.days["2026-12-01"]["eur"] is not None
    assert s.power["2026-12"]["p1"]["kw"] == 4.8 and s.contract == {"p1": 4.5, "p2": 7.0}
    assert "ES1" not in str(d.health()) and "ES1" not in str(d.view())  # el CUPS no sale del servidor


def test_once_a_day_after_seven(tmp_path):
    log = []
    d = make(tmp_path, fake_api(log))
    run(d.tick())
    n = len(log)
    run(d.tick())  # mismo día: nada
    assert len(log) == n
    d.clock = lambda: datetime(2026, 12, 4, 6, 30, tzinfo=config.zone())
    assert not d.due()  # al día siguiente, pero antes de las 7
    d.clock = lambda: datetime(2026, 12, 4, 7, 10, tzinfo=config.zone())
    assert d.due()
    run(d.tick())
    params = [q for _, p, q in log[n:] if p.endswith("get-consumption-data")][0]
    assert params["startDate"] == "2026/11"  # a primeros de mes, también el anterior
    assert not any(p.endswith("get-supplies") for _, p, _ in log[n:])  # el suministro ya se sabe


def test_expired_session_logs_in_again(tmp_path):
    log = []
    d = make(tmp_path, fake_api(log, expire_once=True))
    run(d.tick())
    assert d.error is None
    assert sum(1 for _, p, _ in log if p.endswith("login")) == 2


def test_bad_credentials_is_an_error_and_waits_an_hour(tmp_path):
    log = []
    d = make(tmp_path, fake_api(log, login_status=401))
    run(d.tick())
    assert "DATADIS_USUARIO" in d.error
    n = len(log)
    run(d.tick())
    assert len(log) == n  # no se insiste hasta pasada la hora


def test_nothing_without_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("DATADIS_CLAVE")
    d = make(tmp_path, fake_api([]))
    assert not d.due() and d.view() is None


def test_bill_across_new_year_uses_each_day_its_price(cfg):
    """La factura del 25/12 al 24/01: 7 días con el precio de 2026 y 24 con el de 2027."""
    write_cfg(cfg, """datadis:
  termino_potencia_eur_kw_dia:
    - {desde: 2027-01-01, p1: 0.2, p2: 0.02}
    - {p1: 0.1, p2: 0.01}
  otros_eur_dia:
    - {eur: 0.03}
    - {desde: 2027-01-01, eur: 0.05}
""")
    power = {"p1": 4.5, "p2": 7.0}
    fixed, other = datadis.fixed_terms(date(2026, 12, 25), date(2027, 1, 24), power)
    assert fixed == pytest.approx(7 * (0.1 * 4.5 + 0.01 * 7) + 24 * (0.2 * 4.5 + 0.02 * 7))
    assert other == pytest.approx(7 * 0.03 + 24 * 0.05)
    # La anterior no cambia al añadir el precio nuevo
    assert datadis.fixed_terms(date(2026, 11, 25), date(2026, 12, 24), power)[0] == pytest.approx(30 * (0.1 * 4.5 + 0.01 * 7))


def test_no_bill_without_a_price_for_every_day(cfg):
    write_cfg(cfg, "datadis: {termino_potencia_eur_kw_dia: [{desde: 2027-01-01, p1: 0.2, p2: 0.02}]}\n")
    total, power = {"eur": 10.0, "dias": 10, "kwh": 100}, {"p1": 4.5, "p2": 7.0}
    assert datadis.bill(total, date(2026, 12, 25), date(2027, 1, 24), power) is None
    assert datadis.bill(total, date(2027, 1, 25), date(2027, 2, 24), power) is not None
