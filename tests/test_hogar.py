import asyncio
import json

import pytest

from app import config, hogar

CFG = """
ubicacion: {latitud: 0, longitud: 0}
usuarios:
  - {id: pablo, nombre: Pablo}
  - {id: rim, nombre: Rim}
casa:
  calefaccion: {termostato: climate.sala_de_estar, valvulas: auto}
  aire:
    equipos: [{entidad: climate.daikin, nombre: Daikin, corriente: switch.encendido_aire_acondicionado_switch_0}]
"""


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(CFG, encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    monkeypatch.setattr(hogar, "STORE_PATH", tmp_path / "hogar.json")
    monkeypatch.setattr(hogar, "KEY_PATH", tmp_path / "hogar-clave.bin")
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def st(eid, name="", state="on", **attrs):
    return {"entity_id": eid, "state": state, "attributes": {"friendly_name": name or eid, **attrs}, "last_changed": "2026-12-22T10:00:00+00:00"}


def make(*rows):
    """rows: (estancia, estado) → (states, registry)"""
    states = {s["entity_id"]: s for _, s in rows}
    return states, {"areas": {a: a for a, _ in rows if a}, "entidades": {s["entity_id"]: {"area": a, "oculta": False, "ajuste": False} for a, s in rows}}


def test_catalog_leaves_out_settings_duplicates_and_what_others_manage():
    states, reg = make(
        ("Terraza", st("light.shelly1pmminig3_34b7dac63088_switch_0", "Shelly Terraza TV Terraza TV")),
        ("Terraza", st("switch.shelly1_terraza_tv_switch_0", "Shelly Terraza TV Terraza TV")),
        ("Baño Principal", st("light.luz_bano_principal", "Luz Baño Principal")),
        ("Baño Principal", st("switch.luz_bano", "Luz Baño Principal")),
        ("Baño", st("light.luz_bano", "Luz Baño")),
        ("Cocina", st("switch.echo_dot_cocina_do_not_disturb_switch")), ("Cocina", st("switch.horno_energia")),
        ("Cocina", st("switch.cocina_echo_dot_cocina_ascending_alarm")), ("Baño", st("switch.detector_bano_indicador_led")),
        ("Habitación entrada", st("light.smart_switch_2308_dnd")), ("Garaje", st("light.evse_192_168_1_227_logo_led")),
        ("Garaje", st("switch.evse_192_168_1_227_pausar_sesion")), (None, st("media_player.this_device")),
        ("Habitación entrada", st("switch.smart_switch_2308_outlet", "Mesa Pablo")),
        ("Sala de estar", st("media_player.75_neo_qled", "75 Neo QLED", "unavailable")),
        ("Sala de estar", st("media_player.75_neo_qled_3", '75" Neo QLED', "on")),
        ("Sala de estar", st("media_player.hub", 'Hub - 75" Neo QLED 75" Neo QLED', "off")),
        ("Sala de estar", st("media_player.salon", "Sonos Salón", "idle")),
        (None, st("sensor.algo", "Contador", "3")), (None, st("automation.x", "Luces")),
    )
    cat = hogar.catalog(states, reg)
    assert set(cat) == {"light.shelly1pmminig3_34b7dac63088_switch_0", "light.luz_bano_principal", "light.luz_bano",
                        "switch.smart_switch_2308_outlet", "media_player.75_neo_qled_3", "media_player.salon"}
    assert cat["light.shelly1pmminig3_34b7dac63088_switch_0"]["nombre"] == "Terraza TV"
    # Un favorito gana entre las teles repetidas; lo oculto y los ajustes del registro, fuera
    assert "media_player.hub" in hogar.catalog(states, reg, keep={"media_player.hub"})
    assert "light.luz_bano" not in hogar.catalog(states, reg, hidden=["light.luz_bano"])
    reg["entidades"]["light.luz_bano"]["ajuste"] = True
    assert "light.luz_bano" not in hogar.catalog(states, reg)


@pytest.mark.parametrize("area,entity,action", [
    ("Entrada", "lock.aqara_smart_lock_u200", "abrir"), ("Garaje", "lock.tesla_model_y_doors", "abrir"),
    ("Garaje", "cover.tesla_model_y_trunk", "abrir"), ("Garaje", "climate.tesla_model_y_hvac_climate_system", "modo"),
    ("Garaje", "light.garaje", "apagar"), ("Dormitorio secundario", "switch.nas", "apagar"), ("Entrada", "switch.pi_hole_2", "apagar"),
    ("Casa", "alarm_control_panel.casa", "desarmar")])
def test_sensitive_things_are_view_only(area, entity, action):
    states, reg = make((area, st(entity, supported_features=15)))
    cat = hogar.catalog(states, reg)
    assert cat[entity]["solo_ver"]
    with pytest.raises(PermissionError):
        hogar.command({"entidad": entity, "accion": action}, states, cat)


def test_commands_are_checked_against_what_each_thing_can_do():
    states, reg = make(
        ("S", st("light.color", supported_color_modes=["color_temp", "xy"], min_color_temp_kelvin=2200, max_color_temp_kelvin=6500)),
        ("S", st("light.simple", supported_color_modes=["onoff"])),
        ("S", st("cover.estore", supported_features=3)),
        ("S", st("scene.relax", state="unavailable")),
        ("S", st("media_player.x", supported_features=4 | 2048, source_list=["TV"])),
        ("S", st("climate.dormitorio", state="auto", hvac_modes=["auto", "heat"], preset_modes=["schedule", "away", "boost", "frost_guard"],
                 min_temp=7, max_temp=30, target_temp_step=0.5, temperature=19)),
        ("S", st("sensor.oculta", state="1")))
    cat = hogar.catalog(states, reg)
    do = lambda e, a, **k: hogar.command({"entidad": e, "accion": a, **k}, states, cat)  # noqa: E731
    assert do("light.color", "brillo", valor=400) == ("light", "turn_on", {"entity_id": "light.color", "brightness_pct": 100})
    assert do("light.color", "color", rgb=[255, 0, 10])[2]["rgb_color"] == [255, 0, 10]
    assert do("light.color", "blanco", valor=1000)[2]["color_temp_kelvin"] == 2200
    assert do("cover.estore", "abrir")[1] == "open_cover"
    assert do("scene.relax", "activar")[:2] == ("scene", "turn_on")
    assert do("climate.dormitorio", "consigna", valor=50)[2]["temperature"] == 30
    assert do("climate.dormitorio", "preset", valor="boost")[2]["preset_mode"] == "boost"
    assert do("media_player.x", "volumen", valor=0.333)[2]["volume_level"] == 0.33
    for bad in [("light.simple", "brillo", {"valor": 50}), ("light.color", "color", {"rgb": [300, 0, 0]}), ("light.color", "color", {"rgb": "rojo"}),
                ("light.color", "brillo", {"valor": "nan"}), ("light.color", "brillo", {}), ("cover.estore", "parar", {}),
                ("cover.estore", "posicion", {"valor": 5}), ("media_player.x", "fuente", {"valor": "HDMI"}), ("media_player.x", "apagar", {}),
                ("climate.dormitorio", "modo", {"valor": "cool"}), ("climate.dormitorio", "preset", {"valor": "away"}),  # vale para toda la casa
                ("sensor.oculta", "encender", {}), ("light.no_existe", "encender", {}), (None, "encender", {}), (["x"], "encender", {})]:
        with pytest.raises(ValueError):
            do(bad[0], bad[1], **bad[2])


def test_air_power_is_not_cut_while_running():
    sw = "switch.encendido_aire_acondicionado_switch_0"
    states, reg = make(("Entrada", st(sw, "Encender aire")), (None, st("climate.daikin", state="heat")))
    cat = hogar.catalog(states, reg)
    with pytest.raises(ValueError, match="en marcha"):
        hogar.command({"entidad": sw, "accion": "apagar"}, states, cat)
    assert hogar.command({"entidad": sw, "accion": "apagar", "forzar": True}, states, cat)[1] == "turn_off"
    states["climate.daikin"]["state"] = "off"
    assert hogar.command({"entidad": sw, "accion": "apagar"}, states, cat)[1] == "turn_off"


def test_view_never_carries_home_assistant_tokens():
    states, reg = make(("S", st("media_player.x", state="playing", entity_picture="/api/media_player_proxy/x?token=SECRETO", access_token="SECRETO")),
                       ("S", st("camera.x", entity_picture="/api/camera_proxy/x?token=SECRETO", access_token="SECRETO")))
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    assert "SECRETO" not in json.dumps([h.full_view("pablo"), h.everything()])


def test_registry_uses_the_area_of_the_device():
    reg = hogar.parse_registry({"areas": [{"area_id": "a1", "name": "Cocina"}], "dispositivos": [{"id": "d1", "area_id": "a1"}],
                                "entidades": {"entities": [{"ei": "light.a", "di": "d1", "pl": "hue"}, {"ei": "light.b", "ec": 0, "hb": True}]}})
    assert reg["entidades"]["light.a"] == {"area": "a1", "oculta": False, "ajuste": False, "dispositivo": "d1", "plataforma": "hue"}
    assert reg["entidades"]["light.b"] == {"area": None, "oculta": True, "ajuste": True, "dispositivo": None, "plataforma": None}


def test_what_is_not_from_this_house_is_nowhere():
    rows = [("climate.daikinap69395_room_temperature", "daikin_onecta", "casa"), ("sensor.daikinap69395_exterior", "daikin_onecta", "casa-ext"),
            ("climate.salon_room_temperature", "daikin_onecta", "salon"), ("switch.salon_modo_eco", "daikin_onecta", "salon"),
            ("sensor.unidad_exterior", "daikin_onecta", "salon-ext"), ("climate.cocina_galicia", "daikin_onecta", "nuevo"),
            ("lock.volvo_ex30_cerradura", "volvo", "coche"), ("sensor.bateria", "volvo", "coche"), ("media_player.salon", "sonos", "sonos"),
            ("camera.garaje", "eufy_sdk", "cam-g"), ("switch.movimiento", "eufy_sdk", "cam-g"), ("camera.entrada", "eufy_sdk", "cam-e"),
            ("camera.trasera", "eufy_sdk", "cam-t"), ("switch.puerta_garaje", "shelly", "rele"), ("light.otra", "hue", "hue")]
    reg = hogar.parse_registry({
        "areas": [{"area_id": "g", "name": "Garaje"}],
        "dispositivos": [{"id": d, "area_id": "g" if d in ("cam-t", "rele") else None, "name": d, "via_device_id": up}
                         for d, up in {r[2]: {"casa-ext": "casa", "salon-ext": "salon"}.get(r[2]) for r in rows}.items()],
        "entidades": {"entities": [{"ei": e, "pl": p, "di": d} for e, p, d in rows]}})
    mine = {"climate.daikinap69395_room_temperature", "sensor.daikinap69395_exterior", "media_player.salon", "camera.entrada",
            "switch.puerta_garaje", "light.otra"}
    h = hogar.Hogar()
    h.load([st(e) for e, _, _ in rows])
    assert {"climate.salon_room_temperature", "lock.volvo_ex30_cerradura", "camera.garaje"}.isdisjoint(h.states)  # aun sin registro
    h.set_registry(reg)
    assert set(h.states) == {x["id"] for x in h.everything()} == mine
    assert set(h.catalog()) <= mine
    h.changed({"entity_id": "camera.garaje", "new_state": st("camera.garaje", state="recording")})  # un cambio no la devuelve
    h.changed({"entity_id": "sensor.volvo_ex30_km", "new_state": st("sensor.volvo_ex30_km")})       # ni una nueva la cuela
    h.changed({"entity_id": "light.otra", "new_state": st("light.otra", state="off")})
    h.changed({"entity_id": "light.nueva", "new_state": st("light.nueva")})
    assert set(h.states) == mine | {"light.nueva"} and h.states["light.otra"]["state"] == "off"
    h.changed({"entity_id": "light.nueva", "new_state": None})
    assert set(h.states) == mine


def test_more_things_out_from_the_config(cfg):
    cfg.write_text(CFG + "casa_completa: {fuera: [light.a]}\n", encoding="utf-8")
    config.load.cache_clear()
    states, reg = make(("S", st("light.a")), ("S", st("switch.a_led")), ("S", st("light.b")))
    reg["entidades"]["light.a"]["dispositivo"] = reg["entidades"]["switch.a_led"]["dispositivo"] = "d"
    assert hogar.away(states, reg) == {"light.a", "switch.a_led"}


def test_eufy_camera_is_view_only():
    states, reg = make(("Entrada", st("camera.entrada", state="idle")), ("Entrada", st("switch.entrada_activada")),
                       ("Entrada", st("select.entrada_calidad", state="a", options=["a", "b"])), ("Entrada", st("button.entrada_reiniciar")),
                       ("Entrada", st("switch.lampara")))
    for e, entry in reg["entidades"].items():
        entry["plataforma"] = "shelly" if e == "switch.lampara" else "eufy_sdk"
    reg["entidades"]["select.entrada_calidad"]["ajuste"] = True
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    for body in ({"entidad": "switch.entrada_activada", "accion": "apagar"}, {"entidad": "button.entrada_reiniciar", "accion": "pulsar"},
                 {"entidad": "select.entrada_calidad", "accion": "opcion", "valor": "b"}):
        with pytest.raises(PermissionError):
            hogar.command(body, h.states, {body["entidad"]: h.meta(body["entidad"])})
    assert "camera.entrada" in h.catalog()
    assert {x["id"] for x in h.everything() if not x["solo_ver"]} == {"switch.lampara"}


def test_door(tmp_path):
    keys = {"pablo": "clave-larga", "rim": "otra-clave"}
    door = hogar.Door(lambda: keys, tmp_path / "k.bin")
    cookie = door.enter("pablo", "clave-larga", now=1000)
    assert door.who(cookie, now=2000) == "pablo"
    assert hogar.Door(lambda: keys, tmp_path / "k.bin").who(cookie, now=2000) == "pablo"  # sigue tras reiniciar
    assert door.who(cookie.replace("pablo", "rim"), now=2000) is None
    assert door.who(cookie, now=1000 + hogar.SESSION_S + 1) is None
    for junk in (None, "", "a|b|c", "pablo|²|x", "pablo|9999999999|ñ"):
        assert door.who(junk, now=2000) is None
    keys["pablo"] = "clave-nueva"
    assert door.who(cookie, now=2000) is None  # al cambiar la clave hay que volver a entrar
    for _ in range(hogar.MAX_FAILS):
        assert door.enter("rim", "ñ", now=3000) is None
    with pytest.raises(PermissionError):
        door.enter("rim", "otra-clave", now=3001)
    assert door.enter("rim", "otra-clave", now=3001 + hogar.FAIL_WINDOW_S)


def test_short_or_missing_passwords_do_not_open(monkeypatch):
    assert not hogar.Door().configured()
    monkeypatch.setenv("CASA_CLAVE_PABLO", "corta")
    assert not hogar.Door().configured()
    monkeypatch.setenv("CASA_CLAVE_RIM", "bastante-larga")
    assert hogar.passwords() == {"rim": "bastante-larga"}


def test_favorites_are_personal_and_hidden_is_shared():
    states, reg = make(("S", st("light.a")), ("S", st("light.b")), ("C", st("light.c")))
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    assert h.full_view("pablo")["favoritos"] == ["light.a", "light.c"]  # de partida, una luz por estancia
    h.set_favorite("pablo", "light.a", False)
    h.set_favorite("pablo", "light.b", True)
    h.set_hidden("light.c", True)
    again = hogar.Hogar()
    again.set_registry(reg)
    again.load(list(states.values()))
    assert again.full_view("pablo")["favoritos"] == ["light.b"]
    assert again.full_view("rim")["favoritos"] == ["light.a"]
    assert again.full_view("rim")["ocultos"] == [{"id": "light.c", "nombre": "light.c"}]


def test_lights_off_only_touches_that_room():
    states, reg = make(("S", st("light.a")), ("S", st("light.b", state="off")), ("C", st("light.c")), ("Garaje", st("light.g")))
    cat = hogar.catalog(states, reg)
    assert hogar.lights_on(states, cat, "S") == ["light.a"]
    assert hogar.lights_on(states, cat) == ["light.a", "light.c"]


def test_history():
    start, end = hogar.day_range()
    when = lambda h: (start + hogar.timedelta(hours=h)).isoformat()  # noqa: E731
    h = hogar.history_view([{"state": "20", "last_changed": when(0)}, {"state": "unavailable", "last_changed": when(2)}, {"state": "22", "last_changed": when(12)}], start, end)
    assert (h["min"], h["max"], h["curva"]) == (20, 22, [[0, 20], [720, 22]])
    h = hogar.history_view([{"state": s, "last_changed": when(i)} for i, s in enumerate(["on", "on", "off"])], start, end)
    assert [c["estado"] for c in h["cambios"]] == ["off", "on"]


def test_live_socket_with_a_pretend_home_assistant():
    """La conexión de verdad: autenticarse, estados, registros y un cambio que llega al móvil."""
    import websockets

    class HA:
        _base = ""
        def _headers(self): return {"Authorization": "Bearer t0ken"}

    async def server(ws):
        await ws.send('{"type": "auth_required"}')
        assert json.loads(await ws.recv())["access_token"] == "t0ken"
        await ws.send('{"type": "auth_ok"}')
        answers = {"recorder/statistics_during_period": {"sensor.x": [1]}, "get_states": [st("light.a", state="off")], "config/area_registry/list": [{"area_id": "c", "name": "Cocina"}],
                   "config/device_registry/list": [], "config/entity_registry/list_for_display": {"entities": [{"ei": "light.a", "ai": "c"}]}}
        async for text in ws:
            m = json.loads(text)
            await ws.send(json.dumps({"id": m["id"], "type": "result", "success": True, "result": answers.get(m["type"])}))
            if m["type"].endswith("for_display"):
                await asyncio.sleep(0.5)
                await ws.send(json.dumps({"id": 1, "type": "event", "event": {"data": {"entity_id": "light.a", "new_state": st("light.a", state="on")}}}))

    async def main():
        async with websockets.serve(server, "127.0.0.1", 0) as srv:
            ha = HA()
            ha._base = f"http://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
            h = hogar.Hogar(ha)
            task = asyncio.create_task(h.run())
            stream = h.stream()
            seen = []
            async def read():
                async for chunk in stream:
                    if chunk.startswith("data: "):
                        seen.append(json.loads(chunk[6:]))
                        if "entidades" in seen[-1]:
                            return
            await asyncio.wait_for(read(), 10)
            assert h.connected and h.catalog()["light.a"]["estancia"] == "Cocina"
            assert seen[-1]["entidades"]["light.a"]["encendida"] is True
            # Las estadísticas van por el mismo websocket
            assert await h.statistics(["sensor.x"], *hogar.day_range(), "hour") == {"sensor.x": [1]}
            await stream.aclose()
            assert not h.listeners
            task.cancel()
    asyncio.run(main())


def test_routes_need_a_password(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import demo, hogar_api
    app = FastAPI()
    app.include_router(hogar_api.router)
    app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {}))
    c = TestClient(app)
    base = "/api/hogar-completo"
    assert c.get(base).status_code == 503  # sin claves, cerrado
    app.state.hogar.door = hogar.Door(lambda: {"pablo": "clave-larga"})
    demo.hogar_load(app.state.hogar)
    for path in ("", "/energia", "/calefaccion", "/detecciones", "/cambios", "/todo", "/historial/light.cocina", "/entidad/light.cocina", "/camara/camera.exterior", "/caratula/media_player.sonos"):
        assert c.get(base + path).status_code == 401
    for path in ("/orden", "/apagar-luces", "/favorito", "/ocultar"):
        assert c.post(base + path, json={}).status_code == 401
    assert c.post(base + "/entrar", json={"usuario": "pablo", "clave": "mal"}).status_code == 401
    r = c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"}, headers={"x-forwarded-proto": "https"})
    assert r.status_code == 200 and "Secure" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    assert c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"}).status_code == 200
    assert c.get(base).json()["usuario"] == "pablo"
    assert c.post(base + "/orden", json={"entidad": "light.cocina", "accion": "apagar"}).status_code == 200
    assert app.state.hogar.states["light.cocina"]["state"] == "off"
    assert c.post(base + "/orden", json={"entidad": "lock.puerta", "accion": "abrir"}).status_code == 403
    c.post(base + "/salir", json={})
    assert c.get(base).status_code == 401


# ---------- Energía, calefacción y detecciones (app/hogar_datos.py) ----------

from datetime import date, datetime, timedelta, timezone  # noqa: E402

from app import hogar_datos  # noqa: E402

ENERGY = CFG + """
consumo:
  energia_total: [sensor.shelly_energia, sensor.v2c_trydan_charge_energy]
  aparatos: [{entidad: sensor.nas_w, nombre: NAS}, {entidad: sensor.v2c_trydan_charge_power, nombre: Cargador}]
"""


def _stats(start, rows, step_s=3600):
    return [{"start": (start.timestamp() + i * step_s) * 1000, "end": (start.timestamp() + (i + 1) * step_s) * 1000, **r} for i, r in enumerate(rows)]


def test_energy_day_splits_house_and_car_and_costs_each_hour(cfg):
    cfg.write_text(ENERGY, encoding="utf-8")
    config.load.cache_clear()
    zone, day = config.zone(), date(2026, 12, 14)  # lunes: valle hasta las 8, llano hasta las 10
    now = datetime(2026, 12, 21, 12, tzinfo=zone)
    asked = []

    async def statistics(ids, start, end, step):
        asked.append(step)
        if step == "5minute":
            return {}
        return {"sensor.shelly_energia": _stats(start, [{"change": 1.0}] * 9 + [{"change": -5}, {"change": None}]),
                "sensor.v2c_trydan_charge_energy": _stats(start, [{"change": 7.0}]), "sensor.nas_w": _stats(start, [{"mean": 100}] * 10)}

    async def prices(a, b):
        return {datetime(2026, 12, 14, h): 0.1 for h in range(24)}
    run = lambda what: asyncio.run(hogar_datos.energy_view(what, "dia", day, now, statistics, prices))  # noqa: E731
    casa, red, coche = run("casa"), run("red"), run("coche")
    assert asked[:2] == ["5minute", "hour"]
    assert casa["total"] == 9 and casa["paso_min"] == 60
    assert [(i["nombre"], i["kwh"], i["pct"]) for i in casa["desglose"]] == [("NAS", 1.0, 11), ("Resto", 8.0, 89)]
    assert red["total"] == 16 and [i["kwh"] for i in red["desglose"]] == [9, 7]
    assert [(t["nombre"], t["kwh"]) for t in red["tramos"]] == [("Valle", 15), ("Llano", 1), ("Punta", 0)]
    assert coche["eur"] == round(0.7 * hogar_datos.calefaccion.electricity_with_taxes(1.0), 2)
    assert red["hay_siguiente"] is True

    async def none(a, b):
        return {}
    assert asyncio.run(hogar_datos.energy_view("red", "dia", day, now, statistics, none))["eur"] is None  # sin precio no se inventa


def test_energy_day_with_the_clock_change_has_25_hours(cfg):
    cfg.write_text(ENERGY, encoding="utf-8")
    config.load.cache_clear()
    seen = {}

    async def statistics(ids, start, end, step):
        seen["h"] = (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 3600
        return {}

    async def prices(a, b):
        return {}
    out = asyncio.run(hogar_datos.energy_view("casa", "dia", date(2026, 10, 25), datetime(2026, 12, 1, tzinfo=config.zone()), statistics, prices))
    assert seen["h"] == 25 and out["total"] is None


def test_spans():
    assert hogar_datos.span("semana", date(2026, 12, 23)) == (date(2026, 12, 21), date(2026, 12, 28))
    assert hogar_datos.span("mes", date(2026, 12, 23)) == (date(2026, 12, 1), date(2027, 1, 1))
    assert hogar_datos.span("ano", date(2026, 12, 23)) == (date(2026, 1, 1), date(2027, 1, 1))


def test_gas_only_counts_days_with_data():
    now = datetime(2026, 12, 16, 12, tzinfo=config.zone())
    out = hogar_datos.gas_view({"2026-12-14": 3600.0, "2026-12-15": 7200.0}, "dia", date(2026, 12, 16), now)
    assert out["periodo"] == "semana" and out["horas"] == 3 and len(out["puntos"]) == 2
    assert hogar_datos.gas_view(None, "mes", date(2026, 12, 16), now)["configurado"] is False


def test_heating_sessions_join_rooms_and_tell_who_asked_first():
    t0 = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)

    def row(m, temp, sp, power):
        return {"state": "auto", "last_updated": (t0 + timedelta(minutes=m)).isoformat(),
                "attributes": {"current_temperature": temp, "temperature": sp, "hvac_action": "heating" if power else "idle", "heating_power_request": power}}
    rooms = {"climate.a": [row(0, 19, 19, 0), row(3, 19, 21, 20), row(53, 19.8, 21, 60), row(55, 20, 21, 0)],
             "climate.b": [row(0, 20, 20, 0), row(30, 20, 20, 90), row(40, 20.5, 20, 0)]}
    done, targets = hogar_datos.sessions(rooms, t0, t0 + timedelta(hours=3))
    assert len(done) == 1
    s = done[0]
    assert (s["minutos"], s["primera"], s["en_curso"]) == (52, "climate.a", False)
    assert [(p["sala"][-1], p["nivel"], p["minutos"]) for p in s["pasos"]] == [("a", "Baja", 50), ("b", "Alta", 10), ("a", "Media", 2)]
    assert s["respuesta"] == {"climate.a": 1.0, "climate.b": 0.5}
    assert [x["grados"] for x in targets["climate.a"]] == [21] and targets["climate.b"] == []


def test_detections_skip_dropouts():
    t0 = datetime(2026, 12, 21, tzinfo=timezone.utc)
    row = lambda m, s: {"state": s, "last_changed": (t0 + timedelta(minutes=m)).isoformat()}  # noqa: E731
    out = hogar_datos.detections({"binary_sensor.a": [row(0, "off"), row(5, "unavailable"), row(6, "off"), row(9, "on")]}, t0)
    assert [(e["estado"], e["cuando"][11:16]) for e in out] == [("on", "00:09")]


def test_battery_comes_from_the_same_device_and_car_doors_are_not_house_doors():
    states, reg = make(("Entrada", st("lock.aqara", state="locked")), ("Entrada", st("sensor.aqara_bat", state="64", device_class="battery")),
                       ("Garaje", st("binary_sensor.tesla_door", device_class="door")), ("Entrada", st("binary_sensor.puerta", device_class="door")))
    reg["entidades"]["lock.aqara"]["dispositivo"] = reg["entidades"]["sensor.aqara_bat"]["dispositivo"] = "d1"
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    assert h.entity("lock.aqara")["bateria"] == 64
    assert h.entity("binary_sensor.tesla_door")["ajena"] and "ajena" not in h.entity("binary_sensor.puerta")
    assert set(h.watched()) == {"lock.aqara", "binary_sensor.puerta"}


def test_nothing_is_left_behind_and_every_entity_has_its_card():
    states, reg = make((None, st("automation.x")), ("Cocina", st("switch.echo_dot_cocina_do_not_disturb_switch")), (None, st("update.x", installed_version="1", latest_version="2")),
                       ("Garaje", st("number.evse_corriente", state="6", min=6, max=32)), (None, st("person.pablo", state="home", latitude=40.4, longitude=-3.7)),
                       ("Entrada", st("camera.x", access_token="SECRETO", entity_picture="/x?token=SECRETO")), (None, st("ai_task.x")), ("Cocina", st("light.a")))
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    assert {e["id"] for e in h.everything()} == set(states)
    details = json.dumps([h.detail(e) for e in states])
    assert "SECRETO" not in details and "40.4" not in details


def test_settings_automations_and_buttons_from_all():
    states, reg = make((None, st("automation.x")), (None, st("button.router", state="unknown")), ("Cocina", st("number.n", state="5", min=0, max=10, step=0.5)),
                       ("Cocina", st("select.s", state="a", options=["a", "b"])), ("Cocina", st("switch.echo_do_not_disturb")),
                       ("Garaje", st("number.evse_corriente", state="6", min=6, max=32)), ("Cocina", st("switch.horno_energia")),
                       ("Cocina", st("select.lavavajillas_programa", options=["eco"])), (None, st("button.tesla_model_y_honk", state="unknown")),
                       (None, st("switch.nas")), (None, st("update.x")))
    h = hogar.Hogar()
    h.set_registry(reg)
    h.load(list(states.values()))
    do = lambda e, a, **k: hogar.command({"entidad": e, "accion": a, **k}, states, {e: h.meta(e)})  # noqa: E731
    assert do("automation.x", "apagar")[:2] == ("automation", "turn_off") and do("automation.x", "lanzar")[1] == "trigger"
    assert do("button.router", "pulsar")[:2] == ("button", "press")
    assert do("number.n", "valor", valor=3.3)[2]["value"] == 3.5 and do("number.n", "valor", valor=99)[2]["value"] == 10
    assert do("select.s", "opcion", valor="b")[2]["option"] == "b"
    assert do("switch.echo_do_not_disturb", "apagar")[1] == "turn_off"
    with pytest.raises(ValueError):
        do("select.s", "opcion", valor="z")
    with pytest.raises(ValueError):
        do("update.x", "instalar")
    for e, a in [("number.evse_corriente", "valor"), ("switch.horno_energia", "apagar"), ("select.lavavajillas_programa", "opcion"),
                 ("button.tesla_model_y_honk", "pulsar"), ("switch.nas", "apagar")]:
        with pytest.raises(PermissionError):
            do(e, a, valor=1)
