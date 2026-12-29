import pytest

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app import config, house

CFG = """
ubicacion: {latitud: 0, longitud: 0}
casa:
  calefaccion:
    termostato: climate.salon
    presets: {schedule: Programa, away: Fuera}
    valvulas: [{entidad: climate.dormitorio, nombre: Dormitorio}]
  aire:
    modos: [off, heat, cool]
    equipos: [{entidad: climate.aire, nombre: Aire}]
  temperaturas: [{entidad: sensor.cocina, nombre: Cocina}]
  musica: {entidad: media_player.echo, nombre: Cocina}
"""


def climate(entity, state="heat", **attrs):
    base = {"hvac_modes": ["off", "heat", "cool", "dry"], "preset_modes": ["schedule", "away", "boost"],
            "min_temp": 7, "max_temp": 30, "target_temp_step": 0.5, "current_temperature": 21.3, "temperature": 21}
    return {"entity_id": entity, "state": state, "attributes": {**base, **attrs}}


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(CFG, encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    monkeypatch.setattr(house, "_discovered", [])
    config.load.cache_clear()
    yield
    config.load.cache_clear()


def test_build_keeps_only_allowed_modes_and_presets():
    states = {"climate.salon": climate("climate.salon"), "climate.dormitorio": climate("climate.dormitorio"),
              "climate.aire": climate("climate.aire"), "sensor.cocina": {"entity_id": "sensor.cocina", "state": "22.8", "attributes": {}},
              "media_player.echo": {"entity_id": "media_player.echo", "state": "playing",
                                    "attributes": {"media_title": "Purple Rain", "media_artist": "Prince", "volume_level": 0.34}}}
    out = house.build(states)
    assert [p["id"] for p in out["calefaccion"]["termostato"]["presets"]] == ["schedule", "away"]  # boost no está en config
    assert out["calefaccion"]["termostato"]["presets"][0]["nombre"] == "Programa"
    assert [m["id"] for m in out["aire"][0]["modos"]] == ["off", "heat", "cool"]  # dry no está en config
    assert out["aire"][0]["presets"] == []
    assert out["temperaturas"] == [{"entidad": "sensor.cocina", "nombre": "Cocina", "temp": 22.8, "icono": "🍲", "humedad": None, "valvula": None, "exterior": False}]
    assert out["calefaccion"]["valvulas"][0]["icono"] == "🛏️"
    assert [m["id"] for m in out["calefaccion"]["termostato"]["modos"]] == ["off"]  # sin auto: la tablet no enseña Pausa
    assert out["musica"]["titulo"] == "Purple Rain" and out["musica"]["volumen"] == 0.34


def test_setpoint_is_clamped_and_rounded_to_step():
    st = {"climate.salon": climate("climate.salon")}
    assert house.command("consigna", {"entidad": "climate.salon", "grados": 21.3}, st)[2]["temperature"] == 21.5
    assert house.command("consigna", {"entidad": "climate.salon", "grados": 99}, st)[2]["temperature"] == 30


def test_rejects_entities_and_modes_outside_config():
    st = {"climate.salon": climate("climate.salon"), "climate.otro": climate("climate.otro"), "climate.aire": climate("climate.aire")}
    with pytest.raises(ValueError):
        house.command("consigna", {"entidad": "climate.otro", "grados": 20}, st)
    with pytest.raises(ValueError):
        house.command("preset", {"entidad": "climate.salon", "preset": "boost"}, st)  # la entidad lo tiene, config no
    with pytest.raises(ValueError):
        house.command("modo", {"entidad": "climate.aire", "modo": "dry"}, st)
    with pytest.raises(ValueError):
        house.command("consigna", {"entidad": "climate.salon", "grados": 20}, {"climate.salon": climate("climate.salon", state="unavailable")})


def test_music_commands():
    assert house.command("musica", {"accion": "play_pause"}, {}) == ("media_player", "media_play_pause", {"entity_id": "media_player.echo"})
    assert house.command("musica", {"accion": "volumen", "nivel": 1.7}, {})[2]["volume_level"] == 1.0
    with pytest.raises(ValueError):
        house.command("musica", {"accion": "turn_off"}, {})


def _with_power(cfg_text=CFG):
    return cfg_text.replace("equipos: [{entidad: climate.aire, nombre: Aire}]",
                            "equipos: [{entidad: climate.aire, nombre: Aire, corriente: switch.aire_corriente}]")


def _set(tmp_path, monkeypatch, text):
    p = tmp_path / "config2.yaml"
    p.write_text(text, encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()


def test_power_switch_shows_even_when_the_aircon_has_no_power(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, _with_power())
    assert "switch.aire_corriente" in house.entities()
    off = {"switch.aire_corriente": {"entity_id": "switch.aire_corriente", "state": "off", "attributes": {}}}
    a = house.build(off)["aire"][0]          # el aire ni existe en HA: sale igual, sin corriente
    assert a["disponible"] is False and a["nombre"] == "Aire"
    assert a["corriente"] == {"entidad": "switch.aire_corriente", "encendida": False, "disponible": True}
    on = {**off, "switch.aire_corriente": {"entity_id": "switch.aire_corriente", "state": "on", "attributes": {}},
          "climate.aire": climate("climate.aire", "off")}
    a = house.build(on)["aire"][0]
    assert a["disponible"] is True and a["corriente"]["encendida"] is True
    # Sin interruptor en config.yaml, como antes: sin corriente y sin aire si no responde
    _set(tmp_path, monkeypatch, CFG)
    assert house.build({})["aire"] == [] and "corriente" not in house.build({"climate.aire": climate("climate.aire")})["aire"][0]


def test_power_command_only_touches_its_switch_and_protects_a_running_aircon(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, _with_power())
    assert house.command("corriente", {"entidad": "climate.aire", "encendida": True}, {"climate.aire": None}) == \
        ("switch", "turn_on", {"entity_id": "switch.aire_corriente"})
    assert house.command("corriente", {"entidad": "climate.aire", "encendida": False}, {"climate.aire": climate("climate.aire", "off")}) == \
        ("switch", "turn_off", {"entity_id": "switch.aire_corriente"})
    with pytest.raises(ValueError, match="en marcha"):
        house.command("corriente", {"entidad": "climate.aire", "encendida": False}, {"climate.aire": climate("climate.aire", "cool")})
    assert house.command("corriente", {"entidad": "climate.aire", "encendida": False, "forzar": True},
                         {"climate.aire": climate("climate.aire", "cool")})[1] == "turn_off"
    with pytest.raises(ValueError):
        house.command("corriente", {"entidad": "climate.salon", "encendida": True}, {})   # la calefacción no tiene
    with pytest.raises(ValueError):
        house.command("corriente", {"entidad": "switch.otro", "encendida": True}, {})


def test_valve_pause_and_resume_are_hvac_off_and_auto():
    st = {"climate.dormitorio": climate("climate.dormitorio", "auto", hvac_modes=["auto", "heat", "off"])}
    assert house.command("modo", {"entidad": "climate.dormitorio", "modo": "off"}, st) == \
        ("climate", "set_hvac_mode", {"entity_id": "climate.dormitorio", "hvac_mode": "off"})
    assert house.command("modo", {"entidad": "climate.dormitorio", "modo": "auto"}, st)[2]["hvac_mode"] == "auto"
    with pytest.raises(ValueError):  # heat (manual) no está entre los modos de la calefacción
        house.command("modo", {"entidad": "climate.dormitorio", "modo": "heat"}, st)
    b = house.build(st)["calefaccion"]["valvulas"][0]
    assert [m["id"] for m in b["modos"]] == ["auto", "off"]


def test_humidity_sensor_and_icon_from_config(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, CFG.replace("[{entidad: climate.dormitorio, nombre: Dormitorio}]",
                                            "[{entidad: climate.dormitorio, nombre: Dormitorio, icono: 🦄, humedad: sensor.dorm_h}]"))
    assert "sensor.dorm_h" in house.entities()
    v = house.build({"climate.dormitorio": climate("climate.dormitorio"),
                     "sensor.dorm_h": {"entity_id": "sensor.dorm_h", "state": "54.4", "attributes": {}}})["calefaccion"]["valvulas"][0]
    assert v["icono"] == "🦄" and v["humedad"] == 54.4


ZONE = ZoneInfo("Europe/Madrid")


def _rows(start, end, fn):
    out, t = [], start
    while t <= end:
        temp, sp, heating = fn(t)
        out.append({"state": "auto", "last_changed": t.astimezone(timezone.utc).isoformat(),
                    "attributes": {"current_temperature": temp, "temperature": sp,
                                   "hvac_action": "heating" if heating else "idle"}})
        t += timedelta(minutes=30)
    return out


def test_history_summary_today_series_vs_yesterday_and_range():
    now = datetime(2026, 12, 4, 12, 0, tzinfo=ZONE)
    start = datetime(2026, 12, 3, 0, 0, tzinfo=ZONE)
    # ayer a 20 °C todo el día; hoy a 21 °C, calentando de 6:00 a 7:00 con consigna 21
    rows = _rows(start, now, lambda t: (21.0, 21.0, t.hour == 6) if t.date() == now.date() else (20.0, 19.0, False))
    s = house.history_summary(rows, now, ZONE, True)
    assert s["minutos_dia"] == 1440 and s["ahora"] == 720 and s["paso"] == 10
    assert len(s["serie"]) == 73 and s["serie"][0][:2] == [21.0, 21.0]
    assert s["serie"][36][2] == 1.0 and s["serie"][42][2] == 0.0  # 6:00 calentando, 7:00 ya no
    assert s["vs_ayer"] == {"hora": 1.0, "media": 1.0}
    assert s["rango"]["min"] == 20.0 and s["rango"]["max"] == 21.0


def test_history_summary_off_has_no_setpoint_and_dst_day_is_longer():
    now = datetime(2026, 10, 25, 12, 0, tzinfo=ZONE)  # cambio de hora: el día tiene 25 h
    rows = [{"state": "off", "last_changed": "2026-10-24T00:00:00+00:00",
             "attributes": {"current_temperature": 19.5, "temperature": 7, "hvac_action": "off"}}]
    s = house.history_summary(rows, now, ZONE, True)
    assert s["minutos_dia"] == 1500 and s["serie"][-1][:2] == [19.5, None]
    assert house.history_summary([], now, ZONE, False) is None
    sensor = house.history_summary([{"state": "13.7", "last_changed": "2026-10-24T00:00:00+00:00"}], now, ZONE, False)
    assert sensor["serie"][0] == [13.7, None, 0.0] and sensor["vs_ayer"]["hora"] == 0.0


def _netatmo(entity, name, presets=("away", "boost", "frost_guard", "schedule")):
    return {"entity_id": entity, "state": "auto", "attributes": {"friendly_name": name, "preset_modes": list(presets),
                                                                 "hvac_modes": ["auto", "heat", "off"]}}


def test_valves_auto_discovers_netatmo_rooms(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, CFG.replace("valvulas: [{entidad: climate.dormitorio, nombre: Dormitorio}]",
                                            "valvulas: [auto, {entidad: climate.ninos, icono: 🦄}]"))
    assert house.wants_discovery()
    house.discover([_netatmo("climate.salon", "Salón"), _netatmo("climate.despacho", "Despacho"),
                    _netatmo("climate.ninos", "Niños"), _netatmo("climate.dormitorio", "Dormitorio"),
                    _netatmo("climate.aire", "Aire"),                                     # el aire de config: fuera
                    {"entity_id": "climate.daikin", "state": "off", "attributes": {"preset_modes": ["eco"]}},
                    {"entity_id": "sensor.x", "state": "1", "attributes": {}}])
    # las de la lista primero; luego las descubiertas por orden de nombre, sin el termostato
    assert [v["entidad"] for v in house.valves()] == ["climate.ninos", "climate.despacho", "climate.dormitorio"]
    assert "climate.despacho" in house.climate_entities()   # se le pueden dar órdenes
    st = {e: _netatmo(e, n) for e, n in [("climate.salon", "Salón"), ("climate.ninos", "Niños"),
                                         ("climate.despacho", "Despacho"), ("climate.dormitorio", "Dormitorio")]}
    v = house.build(st)["calefaccion"]["valvulas"]
    assert [(x["nombre"], x["icono"]) for x in v] == [("Niños", "🦄"), ("Despacho", "💡"), ("Dormitorio", "🛏️")]
    _set(tmp_path, monkeypatch, CFG.replace("valvulas: [{entidad: climate.dormitorio, nombre: Dormitorio}]", "valvulas: auto"))
    assert [v["entidad"] for v in house.valves()] == ["climate.despacho", "climate.dormitorio", "climate.ninos"]
    _set(tmp_path, monkeypatch, CFG)
    assert not house.wants_discovery() and [v["entidad"] for v in house.valves()] == ["climate.dormitorio"]


def test_sources_house_reads_all_states_once_with_auto(tmp_path, monkeypatch):
    import asyncio
    from app import sources
    _set(tmp_path, monkeypatch, CFG.replace("valvulas: [{entidad: climate.dormitorio, nombre: Dormitorio}]", "valvulas: auto"))

    class FakeHA:
        calls = 0

        async def all_states(self):
            FakeHA.calls += 1
            return [_netatmo("climate.salon", "Salón"), _netatmo("climate.despacho", "Despacho"),
                    {"entity_id": "sensor.cocina", "state": "21.5", "attributes": {}}]

        async def states(self, ids):  # con «auto» no se pide entidad por entidad
            raise AssertionError("no debería llamarse")

    out = asyncio.run(sources.house(FakeHA()))
    assert FakeHA.calls == 1
    assert [v["nombre"] for v in out["calefaccion"]["valvulas"]] == ["Despacho"]
    assert out["calefaccion"]["termostato"]["nombre"] == "Salón" and out["temperaturas"][0]["temp"] == 21.5


def test_history_uses_last_updated_for_attribute_changes():
    """En una válvula Netatmo el estado («auto») no cambia: last_changed se queda quieto y lo que se mueve es
    last_updated, con la temperatura en los atributos."""
    now = datetime(2026, 12, 5, 9, 0, tzinfo=ZONE)
    old = "2026-11-20T10:00:00+00:00"
    rows = [{"state": "auto", "last_changed": old, "last_updated": t.astimezone(timezone.utc).isoformat(),
             "attributes": {"current_temperature": temp, "temperature": 19, "hvac_action": "idle"}}
            for t, temp in [(datetime(2026, 12, 4, 0, 0, tzinfo=ZONE), 18.0), (datetime(2026, 12, 4, 9, 0, tzinfo=ZONE), 19.0),
                            (datetime(2026, 12, 5, 0, 0, tzinfo=ZONE), 20.0), (datetime(2026, 12, 5, 8, 0, tzinfo=ZONE), 21.0)]]
    s = house.history_summary(rows, now, ZONE, True)
    assert s["serie"][0][0] == 20.0 and s["serie"][-1][0] == 21.0
    assert s["vs_ayer"]["hora"] == 2.0                    # 21 ahora frente a 19 ayer a las 9:00
    assert s["ayer"][0] == 18.0 and s["ayer"][60] == 19.0 and s["minutos_ayer"] == 1440 and len(s["ayer"]) == 145


def test_sensor_of_a_room_with_valve_is_marked_not_repeated(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, CFG.replace(
        "temperaturas: [{entidad: sensor.cocina, nombre: Cocina}]",
        "temperaturas: [{entidad: sensor.cocina, nombre: Cocina}, {entidad: sensor.dorm, nombre: H. Dormitorio},"
        " {entidad: sensor.salon2, nombre: Estación, valvula: climate.salon}]"))
    sensor = lambda e, v: {"entity_id": e, "state": v, "attributes": {}}  # noqa: E731
    out = house.build({"climate.salon": climate("climate.salon"), "climate.dormitorio": climate("climate.dormitorio"),
                       "sensor.cocina": sensor("sensor.cocina", "20"), "sensor.dorm": sensor("sensor.dorm", "19"),
                       "sensor.salon2": sensor("sensor.salon2", "21")})
    assert [(t["nombre"], t["valvula"]) for t in out["temperaturas"]] == \
        [("Cocina", None), ("H. Dormitorio", "climate.dormitorio"), ("Estación", "climate.salon")]
    assert house.room_key("Habitación entrada") == house.room_key("H. Entrada") == "entrada"
    assert house.room_key("Salón") == house.room_key("salon")


def test_pause_valve_without_off_goes_to_minimum_and_thermostat_uses_off():
    valve = climate("climate.dormitorio", "auto", hvac_modes=["auto", "heat"], min_temp=7)
    st = {"climate.dormitorio": valve, "climate.salon": climate("climate.salon", "auto", hvac_modes=["auto", "heat", "off"])}
    assert house.command("pausa", {"entidad": "climate.dormitorio", "pausar": True}, st) == \
        ("climate", "set_temperature", {"entity_id": "climate.dormitorio", "temperature": 7})
    assert house.command("pausa", {"entidad": "climate.salon", "pausar": True}, st)[2] == {"entity_id": "climate.salon", "hvac_mode": "off"}
    assert house.command("pausa", {"entidad": "climate.dormitorio", "pausar": False}, st)[2]["hvac_mode"] == "auto"
    with pytest.raises(ValueError):
        house.command("pausa", {"entidad": "climate.aire", "pausar": True}, {"climate.aire": climate("climate.aire")})
    paused = climate("climate.dormitorio", "heat", hvac_modes=["auto", "heat"], min_temp=7, temperature=7, preset_mode="manual")
    v = house.build({"climate.salon": st["climate.salon"], "climate.dormitorio": paused})["calefaccion"]["valvulas"][0]
    assert v["pausable"] and v["en_pausa"] and v["preset_nombre"] == "Manual"
    v = house.build({"climate.salon": st["climate.salon"], "climate.dormitorio": valve})["calefaccion"]["valvulas"][0]
    assert v["pausable"] and not v["en_pausa"]


def test_history_short_outages_and_missing_attributes_do_not_break_the_lines():
    """Netatmo se queda «unavailable» unos minutos a ratos, o manda un estado sin temperatura o sin consigna: la
    gráfica no se corta (ni la temperatura ni la consigna). Un corte de más de una hora sí se ve."""
    now = datetime(2026, 12, 9, 12, 0, tzinfo=ZONE)
    def row(h, m, state="auto", temp=20.0, sp=19.0):
        a = {"hvac_action": "idle"}
        if temp is not None:
            a["current_temperature"] = temp
        if sp is not None:
            a["temperature"] = sp
        return {"state": state, "last_updated": datetime(2026, 12, 9, h, m, tzinfo=ZONE).astimezone(timezone.utc).isoformat(),
                "attributes": a}
    rows = [row(0, 0), row(1, 5, "unavailable", None, None), row(1, 25),     # 20 min sin conexión
            row(3, 0, temp=None, sp=21.0),                                   # sin temperatura: sigue la de antes
            row(5, 0, temp=21.0, sp=None),                                   # sin consigna: sigue la de antes
            row(7, 0, "off", 20.5, 7),                                       # apagada: sin consigna, de verdad
            row(8, 0, temp=20.0, sp=19.0), row(9, 0, "unavailable", None, None),
            row(10, 10, "unavailable", None, None), row(10, 30, temp=21.0)]     # el corte se mide desde su inicio
    s = house.history_summary(rows, now, ZONE, True)
    serie = s["serie"]
    at = lambda h, m=0: serie[(h * 60 + m) // 10]  # noqa: E731
    assert at(1, 10)[:2] == [20.0, 19.0]           # el corte corto no cuenta
    assert at(3, 10)[:2] == [20.0, 21.0]
    assert at(5, 10)[:2] == [21.0, 21.0]
    assert at(7, 10)[:2] == [20.5, None]
    assert at(9, 30)[:2] == at(10, 20)[:2] == [None, None]   # hora y media sin conexión: hueco
    assert at(11)[:2] == [21.0, 19.0]


def test_outdoor_sensors_are_marked(tmp_path, monkeypatch):
    _set(tmp_path, monkeypatch, CFG.replace(
        "temperaturas: [{entidad: sensor.cocina, nombre: Cocina}]",
        "temperaturas: [{entidad: sensor.cocina, nombre: Cocina}, {entidad: sensor.terraza, nombre: Terraza},"
        " {entidad: sensor.galeria, nombre: Galería, exterior: true}, {entidad: sensor.patio, nombre: Patio, exterior: false}]"))
    st = {e: {"entity_id": e, "state": "12", "attributes": {}} for e in
          ["sensor.cocina", "sensor.terraza", "sensor.galeria", "sensor.patio"]}
    out = house.build(st)
    assert [(t["nombre"], t["exterior"]) for t in out["temperaturas"]] == \
        [("Cocina", False), ("Terraza", True), ("Galería", True), ("Patio", False)]


def test_music_view_hides_the_picture_url_and_picture_url_is_absolute():
    st = {"entity_id": "media_player.echo", "state": "playing",
          "attributes": {"media_title": "Purple Rain", "entity_picture": "/api/media_player_proxy/media_player.echo?token=SECRETO&cache=1"}}
    view = house.music_view(st)
    assert view["nombre"] == "Cocina" and view["estado"] == "playing"
    assert view["caratula"] and "SECRETO" not in str(view)
    assert house.picture_url(st, "http://ha:8123/") == "http://ha:8123/api/media_player_proxy/media_player.echo?token=SECRETO&cache=1"
    st["attributes"]["entity_picture"] = "https://m.media-amazon.com/images/I/x.jpg"
    assert house.picture_url(st, "http://ha:8123") == "https://m.media-amazon.com/images/I/x.jpg"
    assert house.music_view(st)["caratula"] != view["caratula"]  # otra canción, otra clave
    st["attributes"]["entity_picture"] = "file:///etc/passwd"
    assert house.picture_url(st, "http://ha:8123") is None
    del st["attributes"]["entity_picture"]
    assert house.music_view(st)["caratula"] is None and house.picture_url(st, "http://ha:8123") is None
    assert house.music_view(None) is None


def test_music_cover_sends_the_ha_token_only_to_home_assistant(monkeypatch):
    import asyncio
    import httpx
    from app import sources
    monkeypatch.setenv("HA_TOKEN", "tok")
    monkeypatch.setattr(sources.HomeAssistant, "_base", property(lambda self: "http://ha:8123"))
    seen = []

    def handler(req):
        seen.append((str(req.url), req.headers.get("authorization")))
        return httpx.Response(200, content=b"img", headers={"content-type": "image/png"})

    async def run(pic):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            st = {"entity_id": "media_player.echo", "state": "playing", "attributes": {"entity_picture": pic}}
            return await sources.music_cover(sources.HomeAssistant(client), st)

    assert asyncio.run(run("/api/media_player_proxy/media_player.echo?token=x")) == (b"img", "image/png")
    assert asyncio.run(run("https://cdn.example/x.jpg")) == (b"img", "image/png")
    assert seen == [("http://ha:8123/api/media_player_proxy/media_player.echo?token=x", "Bearer tok"),
                    ("https://cdn.example/x.jpg", None)]


def test_switches_from_config_turn_on_and_off_and_nothing_else(tmp_path, monkeypatch):
    p = tmp_path / "interruptores.yaml"
    p.write_text(CFG + "  interruptores: [{entidad: light.cocina, nombre: Luz}, {entidad: switch.vent, nombre: Ventilación, icono: 🌀}, lock.puerta]\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    assert {"light.cocina", "switch.vent"} <= set(house.entities()) and "lock.puerta" not in house.entities()
    on = {"light.cocina": {"entity_id": "light.cocina", "state": "on", "attributes": {}}}
    luz, vent = house.build(on)["interruptores"]
    assert luz == {"entidad": "light.cocina", "nombre": "Luz", "icono": "💡", "encendida": True, "existe": True, "disponible": True}
    assert (vent["existe"], vent["disponible"], vent["icono"]) == (False, False, "🌀")
    assert house.command("interruptor", {"entidad": "light.cocina", "encendida": False}, on) == ("light", "turn_off", {"entity_id": "light.cocina"})
    vent_off = {"switch.vent": {"entity_id": "switch.vent", "state": "off", "attributes": {}}}
    assert house.command("interruptor", {"entidad": "switch.vent", "encendida": True}, vent_off) == ("switch", "turn_on", {"entity_id": "switch.vent"})
    for body, states in [({"entidad": "lock.puerta", "encendida": True}, {}), ({"entidad": "switch.otro", "encendida": True}, {}),
                         ({"entidad": "light.cocina"}, on), ({"entidad": "switch.vent", "encendida": True}, {})]:
        with pytest.raises(ValueError):
            house.command("interruptor", body, states)


def test_without_switches_there_is_no_card():
    assert "interruptores" not in house.build({})
