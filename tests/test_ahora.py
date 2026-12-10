import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import ahora, config

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 12, 9, 13, 50, tzinfo=MADRID)


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    def write(text=""):
        p = tmp_path / "config.yaml"
        p.write_text("ubicacion: {latitud: 0, longitud: 0}\n" + text, encoding="utf-8")
        monkeypatch.setattr(config, "CONFIG_PATH", p)
        config.load.cache_clear()
    write()
    yield write
    config.load.cache_clear()


def rec(id_, nombre, start, end, emoji=""):
    return {"id": id_, "nombre": nombre, "emoji": emoji, "tramo": {"start": start, "end": end}}


# ---------- Luz ----------

def test_cheap_window_soon_joins_appliances_and_skips_the_car():
    luz = {"recommendations": [rec("coche", "Cargar el Tesla", "2026-12-09T14:00", "2026-12-09T18:00"),
                               rec("lavavajillas", "Lavavajillas", "2026-12-09T14:00", "2026-12-09T16:00", "🍽️"),
                               rec("lavadora", "Lavadora", "2026-12-09T14:00", "2026-12-09T16:00", "🧺")]}
    [chip] = ahora.cheap_window(luz, NOW)
    assert chip["texto"] == "Luz barata en 10 min para lavavajillas y lavadora: 14:00–16:00"
    assert chip["tipo"] == "viene" and chip["vista"] == "energia" and chip["emoji"] == "🍽️"


def test_cheap_window_only_close_to_the_start():
    luz = {"recommendations": [rec("lavadora", "Lavadora", "2026-12-09T14:00", "2026-12-09T16:00")]}
    assert ahora.cheap_window(luz, NOW - timedelta(minutes=30)) == []        # 13:20, aún falta
    assert "ya" in ahora.cheap_window(luz, NOW + timedelta(minutes=20))[0]["texto"]  # 14:10, acaba de empezar
    assert ahora.cheap_window(luz, NOW + timedelta(minutes=30)) == []        # 14:20, ya no
    assert ahora.cheap_window({"recommendations": [{"id": "lavadora", "nombre": "Lavadora", "tramo": None}]}, NOW) == []


def test_cheap_window_can_be_turned_off(cfg):
    cfg("ahora: {tramo_aviso_min: 0}\n")
    luz = {"recommendations": [rec("lavadora", "Lavadora", "2026-12-09T14:00", "2026-12-09T16:00")]}
    assert ahora.cheap_window(luz, NOW) == []


# ---------- Coche ----------

def test_low_car_only_when_known_unplugged_and_not_away():
    car = {"nombre": "Tesla", "bateria": 22.4, "enchufado": False, "en_casa": True}
    [chip] = ahora.low_car(car)
    assert chip["texto"] == "Tesla al 22 % y sin enchufar" and chip["tipo"] == "mal"
    assert ahora.low_car({**car, "en_casa": None})                 # sin ubicación: avisa igual
    assert ahora.low_car({**car, "en_casa": False}) == []          # fuera de casa es normal
    assert ahora.low_car({**car, "enchufado": True}) == []
    assert ahora.low_car({**car, "enchufado": None}) == []         # dormido: no se sabe
    assert ahora.low_car({**car, "bateria": 30}) == []
    assert ahora.low_car(None) == []


# ---------- Lluvia ----------

def weather(probs, start="2026-12-09T00:00"):
    t0 = datetime.fromisoformat(start)
    return {"hourly": {"time": [(t0 + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(len(probs))],
                       "precipitation_probability": probs}}


def test_rain_says_when():
    probs = [0] * 48
    probs[18] = 70
    [chip] = ahora.rain(weather(probs), NOW)
    assert chip["texto"] == "Lluvia a las 18:00 (70 %): paraguas" and chip["vista"] == "tiempo"
    probs[13] = 80
    assert ahora.rain(weather(probs), NOW)[0]["texto"].startswith("Lluvia ahora (80 %)")


def test_rain_tomorrow_and_out_of_range():
    probs = [0] * 48
    probs[24 + 7] = 90                      # mañana a las 7:00, a 17 h
    assert ahora.rain(weather(probs), NOW) == []
    assert ahora.rain(weather(probs), NOW + timedelta(hours=8))[0]["texto"].startswith("Lluvia mañana a las 07:00")
    assert ahora.rain(None, NOW) == []


# ---------- Ciclos ----------

DEV = [{"entidad": "sensor.lv", "nombre": "Lavavajillas", "emoji": "🍽️", "umbral_w": 10, "minimo_min": 10, "pausa_min": 15}]


def run(cycles, start, readings, step_min=1):
    t = start
    for w in readings:
        cycles.feed(t, {"sensor.lv": w}, DEV)
        t += timedelta(minutes=step_min)
    return t


def test_cycle_finishes_after_a_long_enough_pause():
    c = ahora.Cycles()
    # 60 min lavando, 20 min de secado a 0 W (pausa), 30 min más lavando y luego parado
    end = run(c, NOW, [1500] * 60 + [0] * 14 + [1800] * 30 + [0] * 14)
    assert c.chips(end) == []                  # 14 min parado: aún no
    end = run(c, end, [0, 0])
    [chip] = c.chips(end + timedelta(minutes=5))
    assert chip["id"] == "ciclo:sensor.lv" and chip["tipo"] == "termino" and chip["vista"] is None
    assert chip["texto"].startswith("Lavavajillas: ha terminado, hace")


def test_short_spikes_are_not_a_cycle():
    c = ahora.Cycles()
    end = run(c, NOW, [2000] * 3 + [0] * 20)
    assert c.chips(end) == [] and c.track == {}


def test_unknown_readings_do_not_decide():
    c = ahora.Cycles()
    end = run(c, NOW, [1500] * 20 + [None] * 30)
    assert c.chips(end) == [] and "sensor.lv" in c.track


def test_finished_chip_expires_and_can_be_dismissed():
    c = ahora.Cycles()
    end = run(c, NOW, [1500] * 20 + [0] * 16)
    assert c.chips(end + timedelta(hours=1))
    assert c.dismiss("ciclo:sensor.lv") and not c.dismiss("ciclo:sensor.lv")
    end = run(c, end, [1500] * 20 + [0] * 16)
    assert c.chips(end + timedelta(hours=4)) == [] and c.done == {}


def test_a_new_cycle_clears_the_old_finished_one():
    c = ahora.Cycles()
    end = run(c, NOW, [1500] * 20 + [0] * 16)
    assert c.done
    run(c, end, [1500])
    assert c.done == {}


def test_cycle_devices_from_config(cfg):
    cfg("ahora:\n  ciclos:\n    - {entidad: sensor.lavadora, nombre: Lavadora, pausa_min: 5}\n    - {nombre: sin entidad}\n")
    [d] = ahora.cycle_devices()
    assert d == {"entidad": "sensor.lavadora", "nombre": "Lavadora", "emoji": "✅", "umbral_w": 10.0,
                 "minimo_min": 10.0, "pausa_min": 5.0}


class FakeHA:
    def __init__(self, value):
        self.value = value

    async def states(self, ids):
        if isinstance(self.value, Exception):
            raise self.value
        return {e: {"state": self.value, "attributes": {"unit_of_measurement": "W"}} for e in ids}


def test_poll_reads_home_assistant_and_keeps_the_error(cfg):
    cfg("ahora:\n  ciclos:\n    - {entidad: sensor.lv, nombre: Lavavajillas}\n")
    c = ahora.Cycles(FakeHA("1500"))
    asyncio.run(c.poll())
    assert "sensor.lv" in c.track and c.error is None
    c.ha = FakeHA(RuntimeError("HA caído"))
    asyncio.run(c.poll())
    assert c.error == "HA caído"


# ---------- Todo junto ----------

def test_build_orders_by_kind():
    c = ahora.Cycles()
    run(c, NOW - timedelta(minutes=40), [1500] * 20 + [0] * 16)
    probs = [0] * 48
    probs[18] = 70
    luz = {"recommendations": [rec("lavadora", "Lavadora", "2026-12-09T14:00", "2026-12-09T16:00")]}
    car = {"nombre": "Tesla", "bateria": 10, "enchufado": False, "en_casa": True}
    out = ahora.build(NOW, luz=luz, car=car, weather=weather(probs), cycles=c)
    assert [x["tipo"] for x in out] == ["mal", "termino", "viene", "viene"]
    assert ahora.build(NOW, luz=None, car=None, weather=None, cycles=ahora.Cycles()) == []


def test_only_finished_chips_can_be_dismissed():
    c = ahora.Cycles()
    run(c, NOW - timedelta(minutes=40), [1500] * 20 + [0] * 16)
    probs = [0] * 48
    probs[18] = 70
    luz = {"recommendations": [rec("lavadora", "Lavadora", "2026-12-09T14:00", "2026-12-09T16:00")]}
    car = {"nombre": "Tesla", "bateria": 10, "enchufado": False, "en_casa": True}
    out = ahora.build(NOW, luz=luz, car=car, weather=weather(probs), cycles=c)
    assert {x["id"].split(":")[0]: x["quitable"] for x in out} == {"coche": False, "ciclo": True, "tramo": False, "lluvia": False}
