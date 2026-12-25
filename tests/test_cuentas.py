import asyncio
from datetime import date, datetime, timedelta

import pytest

from app import config, cuentas

HOY = date(2026, 12, 26)
MARCAS = ["⏳", "⌛"]


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    def write(text="calendario: {entidad: calendar.casa}\n"):
        p = tmp_path / "config.yaml"
        p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n" + text, encoding="utf-8")
        monkeypatch.setattr(config, "CONFIG_PATH", p)
        config.load.cache_clear()
    write()
    yield write
    config.load.cache_clear()


def allday(title, day):
    return {"summary": title, "start": {"date": day}, "end": {"date": day}}


def test_only_marked_events_sorted_and_without_the_mark():
    out = cuentas.build([allday("Boda ⏳", "2027-06-12"), allday("Dentista", "2027-01-02"),
                         allday("⏳\ufe0f Viaje a Lisboa", "2027-01-07"), allday("⌛ - Mudanza", "2027-02-01")], HOY, MARCAS)
    assert [(i["titulo"], i["fecha"]) for i in out] == [("Viaje a Lisboa", "2027-01-07"), ("Mudanza", "2027-02-01"),
                                                        ("Boda", "2027-06-12")]


def test_today_counts_and_what_has_started_does_not():
    out = cuentas.build([allday("⏳ Hoy", "2026-12-26"), allday("⏳ Ya empezó", "2026-12-25")], HOY, MARCAS)
    assert [i["titulo"] for i in out] == ["Hoy"]


def test_timed_events_use_the_local_day():
    [i] = cuentas.build([{"summary": "⏳ Vuelo", "start": {"dateTime": "2027-01-06T23:30:00+00:00"}}], HOY, MARCAS)
    assert (i["fecha"], i["hora"]) == ("2027-01-07", "00:30")


def test_a_repeated_event_counts_once_the_next_one():
    out = cuentas.build([allday("⏳ Cumple", "2027-12-26"), allday("⏳ Cumple", "2026-12-26")], HOY, MARCAS)
    assert [i["fecha"] for i in out] == ["2026-12-26"]


def test_odd_events_do_not_break_it():
    assert cuentas.build([{}, {"summary": None}, {"summary": "⏳"}, {"summary": "⏳ x", "start": {}}], HOY, MARCAS) == []
    assert cuentas.build([allday("⏳", "2027-01-01")], HOY, MARCAS)[0]["titulo"] == "Sin título"


def test_config(cfg):
    assert cuentas.marks() == MARCAS and cuentas.Countdowns().configured()
    cfg("calendario: {entidad: calendar.casa}\ncuentas_atras: {marcas: '#cuenta', dias: 30}\n")
    assert cuentas.marks() == ["#cuenta"] and cuentas.cfg()["dias"] == 30
    cfg("calendario: {entidad: calendar.casa}\ncuentas_atras: false\n")
    assert not cuentas.Countdowns().configured()
    cfg("")                                                      # sin calendario no hay de dónde sacarlas
    assert not cuentas.Countdowns().configured()


def test_refresh_keeps_the_last_good_and_hides_the_past():
    class HA:
        fail = False

        async def calendar(self, entity, start, end, timeout=None):
            assert entity == "calendar.casa" and end - start >= timedelta(days=365)
            if self.fail:
                raise RuntimeError("caído")
            return [allday("⏳ Viaje", (datetime.now(config.zone()).date() + timedelta(days=3)).isoformat())]

    c = cuentas.Countdowns(HA())
    asyncio.run(c.refresh())
    assert [i["titulo"] for i in c.view()] == ["Viaje"] and c.error is None
    c.ha.fail = True
    asyncio.run(c.refresh())
    assert len(c.view()) == 1 and c.status()["error"] == "caído"
    c.items[0]["fecha"] = "2020-01-01"
    assert c.view() == []
