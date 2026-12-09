import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import ahora, bosch, cocina, config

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


EV = ["confirmed", "off", "present"]
OP = ["inactive", "ready", "delayedstart", "run", "pause", "actionrequired", "finished", "error", "aborting"]


def st(e, state, **attrs):
    return {"entity_id": e, "state": state, "attributes": attrs}


def ha_states(op="run", end=None, salt="off", preheat="off", oven="run", temp="180"):
    """Lavavajillas y horno como los crea Home Connect en un Home Assistant en español (ids traducidos)."""
    end = end or (NOW + timedelta(minutes=25)).astimezone(ZoneInfo("UTC")).isoformat()
    return {s["entity_id"]: s for s in [
        st("sensor.lavavajillas_estado_de_funcionamiento", op, friendly_name="Lavavajillas Estado de funcionamiento", options=OP, device_class="enum"),
        st("sensor.lavavajillas_hora_de_finalizacion", end, friendly_name="Lavavajillas Hora de finalización", device_class="timestamp"),
        st("sensor.lavavajillas_puerta", "closed", friendly_name="Lavavajillas Puerta", options=["closed", "locked", "open"]),
        st("sensor.lavavajillas_sal_casi_agotada", salt, friendly_name="Lavavajillas Sal casi agotada", options=EV),
        st("sensor.horno_estado_de_funcionamiento", oven, friendly_name="Horno Estado de funcionamiento", options=OP),
        st("sensor.horno_temperatura_actual", temp, friendly_name="Horno Temperatura actual", unit_of_measurement="°C"),
        st("sensor.horno_precalentamiento_terminado", preheat, friendly_name="Horno Precalentamiento terminado", options=EV),
        st("sensor.cocina_potencia", "12", friendly_name="Cocina Potencia"),
    ]}


REGISTRY = [
    {"ei": "sensor.lavavajillas_estado_de_funcionamiento", "pl": "home_connect", "di": "d1", "tk": "operation_state"},
    {"ei": "sensor.lavavajillas_hora_de_finalizacion", "pl": "home_connect", "di": "d1", "tk": "program_finish_time"},
    {"ei": "sensor.lavavajillas_puerta", "pl": "home_connect", "di": "d1", "tk": "door"},
    {"ei": "sensor.lavavajillas_sal_casi_agotada", "pl": "home_connect", "di": "d1", "tk": "salt_nearly_empty"},
    {"ei": "sensor.horno_estado_de_funcionamiento", "pl": "home_connect", "di": "d2", "tk": "operation_state"},
    {"ei": "sensor.horno_temperatura_actual", "pl": "home_connect", "di": "d2", "tk": "oven_current_cavity_temperature"},
    {"ei": "sensor.horno_precalentamiento_terminado", "pl": "home_connect", "di": "d2", "tk": "preheat_finished"},
    {"ei": "sensor.cocina_potencia", "pl": "shelly", "di": "d3"},
]


def test_discovery_by_registry_groups_by_device_and_names_them():
    lv, ho = bosch.from_registry(REGISTRY, ha_states())
    assert (lv["nombre"], lv["tipo"], lv["emoji"]) == ("Lavavajillas", "lavavajillas", "🍽️")
    assert lv["estado"] == "sensor.lavavajillas_estado_de_funcionamiento" and lv["fin"] == "sensor.lavavajillas_hora_de_finalizacion"
    assert lv["eventos"] == {"sensor.lavavajillas_sal_casi_agotada": "salt_nearly_empty"}
    assert (ho["nombre"], ho["tipo"], ho["temperatura"]) == ("Horno", "horno", "sensor.horno_temperatura_actual")


def test_discovery_by_state_shape_without_registry():
    found = {a["nombre"]: a for a in bosch.from_states(ha_states())}
    assert set(found) == {"Lavavajillas", "Horno"}
    assert found["Lavavajillas"]["fin"] == "sensor.lavavajillas_hora_de_finalizacion"
    assert found["Lavavajillas"]["puerta"] == "sensor.lavavajillas_puerta"
    assert found["Horno"]["eventos"] == {"sensor.horno_precalentamiento_terminado": "preheat_finished"}
    assert found["Horno"]["tipo"] == "horno"


def test_old_operation_state_values_are_normalised():
    assert bosch.norm_state("BSH.Common.EnumType.OperationState.DelayedStart") == "delayedstart"
    assert bosch.norm_state("unavailable") is None


def make(states=None, announce=None):
    b = bosch.Bosch(announce=announce)
    s = states or ha_states()
    b.appliances = bosch.from_registry(REGISTRY, s)
    return b, s


def test_running_finished_door_opened_and_dismissed():
    b, s = make()
    asyncio.run(b.feed(NOW, s))
    chips = {c["id"]: c for c in b.chips(NOW)}
    assert chips["bosch:marcha:d1"]["texto"] == "Lavavajillas: termina a las 14:15 (faltan 25 min)"
    assert chips["bosch:marcha:d1"]["tipo"] == "viene"
    assert chips["bosch:marcha:d2"]["texto"] == "Horno encendido, a 180°"
    # Termina: chip verde; se va al abrir la puerta (pasa a «ready»)
    asyncio.run(b.feed(NOW, ha_states(op="finished")))
    fin = next(c for c in b.chips(NOW + timedelta(minutes=7)) if c["id"] == "bosch:fin:d1")
    assert fin["texto"] == "Lavavajillas: ha terminado, hace 7 min" and fin["tipo"] == "termino"
    asyncio.run(b.feed(NOW, ha_states(op="ready")))
    assert not any(c["id"] == "bosch:fin:d1" for c in b.chips(NOW))
    # Otra vez terminado y quitado al tocarlo: no vuelve hasta otro programa
    asyncio.run(b.feed(NOW, ha_states(op="finished")))
    assert b.dismiss("bosch:fin:d1") and not b.dismiss("bosch:fin:d1x")
    assert not any(c["id"] == "bosch:fin:d1" for c in b.chips(NOW))
    asyncio.run(b.feed(NOW, ha_states(op="run")))
    asyncio.run(b.feed(NOW, ha_states(op="finished")))
    assert any(c["id"] == "bosch:fin:d1" for c in b.chips(NOW))


def test_error_and_action_required_are_red():
    b, _ = make()
    asyncio.run(b.feed(NOW, ha_states(op="error", oven="actionrequired")))
    chips = {c["id"]: c for c in b.chips(NOW)}
    assert chips["bosch:error:d1"]["tipo"] == "mal" and chips["bosch:accion:d2"]["texto"] == "Horno: necesita que hagas algo"


def test_preheat_is_announced_once_and_shown():
    said = []

    async def announce(text):
        said.append(text)
    b, _ = make(announce=announce)
    asyncio.run(b.feed(NOW, ha_states(preheat="present")))
    asyncio.run(b.feed(NOW, ha_states(preheat="present")))
    assert said == ["El horno ya está a 180 grados."]
    assert {c["id"]: c["texto"] for c in b.chips(NOW)}["bosch:precalentado:d2"] == "Horno: ya está a 180°"
    asyncio.run(b.feed(NOW, ha_states(oven="ready")))  # apagado: la próxima vez se vuelve a anunciar
    asyncio.run(b.feed(NOW, ha_states(preheat="present")))
    assert len(said) == 2


def test_alerts_use_home_assistant_names_and_skip_panel_events():
    b, _ = make()
    asyncio.run(b.feed(NOW, ha_states(salt="present", preheat="present")))
    assert b.alerts() == [{"id": "bosch:sensor.lavavajillas_sal_casi_agotada", "texto": "Lavavajillas: Sal casi agotada"}]


def test_power_cycle_chip_is_hidden_when_home_connect_covers_it(cfg):
    cfg("ahora:\n  ciclos:\n    - {entidad: sensor.lv_w, nombre: Lavavajillas}\n    - {entidad: sensor.ld_w, nombre: Lavadora}\n")
    cycles = ahora.Cycles()
    for e, n in (("sensor.lv_w", "Lavavajillas"), ("sensor.ld_w", "Lavadora")):
        cycles.done[e] = {"nombre": n, "emoji": "✅", "cuando": NOW}
    b, s = make()
    asyncio.run(b.feed(NOW, s))
    ids = [c["id"] for c in ahora.build(NOW, luz=None, car=None, weather=None, cycles=cycles, bosch=b)]
    assert "ciclo:sensor.ld_w" in ids and "ciclo:sensor.lv_w" not in ids and "bosch:marcha:d1" in ids
    b.error = "HA caído"  # sin Home Connect, vuelve la potencia
    ids = [c["id"] for c in ahora.build(NOW, luz=None, car=None, weather=None, cycles=cycles, bosch=b)]
    assert "ciclo:sensor.lv_w" in ids


def test_kitchen_knows_it_is_the_oven(tmp_path):
    clock = [1_000_000.0]
    k = cocina.Kitchen(path=tmp_path / "c.json", clock=lambda: clock[0])
    oven = {"nombre": "Horno", "encendido": True, "temperatura": 200}
    k.oven = lambda: oven
    assert k.evaluate() == "" and k.on_since == clock[0] and k.what == "horno"  # sin media del Shelly, ya encendido
    clock[0] += 61 * 60
    assert k.evaluate() == "aviso"
    assert k.fogon_message() == "Atención: el horno lleva encendido 1 hora y 1 minuto."
    oven["encendido"] = False
    assert k.evaluate() == "" and k.on_since is None
    for _ in range(25):  # la placa: el circuito gasta y el horno está apagado
        clock[0] += 30
        k.add_sample(800)
    k.evaluate()
    assert k.on_since is not None and k.what == "placa"


def test_poll_discovers_with_registry_or_falls_back_to_states(monkeypatch):
    class FakeHA:
        def __init__(self):
            self.reads = 0

        async def all_states(self):
            return list(ha_states().values())

        async def states(self, ids):
            self.reads += 1
            s = ha_states(op="finished")
            return {e: s.get(e) for e in ids}

    for registry, mode in ((REGISTRY, "registro"), (None, "estados")):
        ha = FakeHA()
        b = bosch.Bosch(ha)

        async def fake_registry(entries=registry):
            return entries
        monkeypatch.setattr(b, "_registry", fake_registry)
        asyncio.run(b.poll())
        assert b.mode == mode and {a["tipo"] for a in b.appliances} == {"lavavajillas", "horno"}
        asyncio.run(b.poll())  # la segunda vuelta solo lee sus entidades
        assert ha.reads == 1 and b.state(next(a for a in b.appliances if a["tipo"] == "lavavajillas")) == "finished"
