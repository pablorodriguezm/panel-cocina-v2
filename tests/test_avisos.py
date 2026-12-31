import time
from datetime import date, datetime

import pytest

from app import avisos, calefaccion, config

OK = {"data": {}, "stale": False, "error": None}


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield
    config.load.cache_clear()


def build(now=datetime(2026, 11, 12, 10), **kw):
    args = {"sources": {"weather": OK, "prices": OK, "calendar": OK}, "extra": {}, "lists": [], "shelly": {"activo": False, "error": None}}
    return avisos.build(now, **{**args, **kw})


def test_nothing_to_report_when_all_is_well():
    assert build(lists=[{"nombre": "Compra", "updated": time.time() - 3600}, {"nombre": "Casa", "updated": None}],
                 extra={"Fórmula 1": {"ok": True, "error": None}}, shelly={"activo": True, "error": None}) == []


def test_each_problem_gives_one_alert(monkeypatch):
    # Con precios fijos, para que no falle al añadir cada trimestre a app/gas.yaml
    prices = {"TUR.1": [{"desde": date(2026, 10, 1), "eur_kwh": 0.0525259}]}
    monkeypatch.setattr(calefaccion, "gas_file", lambda: prices)
    out = build(now=datetime(2027, 1, 10, 10),
                sources={"weather": OK, "prices": {"data": None, "stale": False, "error": "REE sin PVPC"}, "calendar": OK},
                extra={"Barça": {"ok": False, "error": "404"}, "festivos": {"ok": True, "error": None}},
                lists=[{"nombre": "Compra", "updated": time.time() - 3 * 86400}],
                shelly={"activo": True, "error": "Client error '401'\nmás detalle"})
    assert [a["id"] for a in out] == ["gas", "calendario:Barça", "prices", "lista:Compra", "shelly"]
    texts = " ".join(a["texto"] for a in out)
    assert "trimestre nuevo" in texts and "REE sin PVPC" in texts and "hace 3 días" in texts and "más detalle" not in texts


def test_shelly_error_is_ignored_when_not_configured():
    assert build(shelly={"activo": False, "error": "algo"}) == []


def test_backup_watch(tmp_path, monkeypatch):
    from app import copias
    s = copias.Store(tmp_path / "copias.json")
    assert s.status()["vigilada"] is False and s.status()["ok"]  # sin primer aviso no se vigila
    s.ok()
    assert copias.Store(tmp_path / "copias.json").status()["ok"]
    assert build(backups=s.status()) == []
    now = copias.time.time()
    monkeypatch.setattr(copias.time, "time", lambda: now + 3 * 86400)
    st = s.status()
    assert not st["ok"] and "hace 3 día" in st["error"]
    assert [a["id"] for a in build(backups=st)] == ["copias"]


def test_claves_repetidas_en_config(tmp_path, monkeypatch):
    from app import config
    p = tmp_path / "config.yaml"
    p.write_text("coche:\n  entidades:\n    bateria: sensor.b\n    limite_carga: number.l\n"
                 "otra: 1\ncoche:\n  entidades:\n    ubicacion: device_tracker.t\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    try:
        assert config.load()["coche"]["entidades"] == {"ubicacion": "device_tracker.t"}  # YAML se queda con la última
        out = avisos.build(datetime(2026, 12, 8, 23), sources={}, extra={}, lists=[], shelly={})
        assert any(a["id"] == "config:repetidas" and "«coche» (líneas 1 y 6)" in a["texto"] for a in out)
    finally:
        config.load.cache_clear()
        config.duplicates.clear()


def test_entidades_del_coche_que_no_existen():
    out = avisos.build(datetime(2026, 12, 8, 23), sources={}, extra={}, lists=[], shelly={},
                       car={"no_existen": ["sensor.tesla_battery_level"]})
    assert any(a["id"] == "coche:entidades" and "sensor.tesla_battery_level" in a["texto"] for a in out)


def test_meter_alert_only_after_two_days_without_data():
    now = datetime(2026, 12, 8, 10, tzinfo=config.zone())
    meter = {"configurado": True, "error": "Datadis: demasiadas consultas", "actualizado": "2026-12-07T08:00:00+01:00"}
    assert not [a for a in build(now, meter=meter) if a["id"] == "datadis"]
    old = {**meter, "actualizado": "2026-12-05T08:00:00+01:00"}
    assert [a for a in build(now, meter=old) if a["id"] == "datadis"]
    assert [a for a in build(now, meter={**meter, "actualizado": None}) if a["id"] == "datadis"]
    assert not [a for a in build(now, meter={**old, "configurado": False}) if a["id"] == "datadis"]
