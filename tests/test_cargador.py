import asyncio
from datetime import datetime, timedelta

import pytest

from app import avisos, cargador, config

PAUSA, CONECTADO = "switch.evse_192_168_1_227_pausar_sesion", "binary_sensor.evse_192_168_1_227_conectado"


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                 f"cargador: {{pausa: {PAUSA}, conectado: {CONECTADO}, margen_min: 10}}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


class FakeHA:
    def __init__(self, plugged=True, paused=False):
        self.st = {CONECTADO: "on" if plugged else "off", PAUSA: "on" if paused else "off"}
        self.calls = []

    async def states(self, ids):
        return {i: ({"entity_id": i, "state": self.st[i]} if i in self.st else None) for i in ids}

    async def call(self, domain, service, data):
        self.calls.append((domain, service, data["entity_id"]))
        if data["entity_id"] == PAUSA:
            self.st[PAUSA] = "on" if service == "turn_on" else "off"


def rec(start="2026-12-04T03:00", end="2026-12-04T05:09", completa=False):
    if completa:
        return {"id": "coche", "tramo": None, "coste": None, "carga": {"bateria": 80, "limite": 80, "completa": True}}
    return {"id": "coche", "tramo": {"start": start, "end": end, "avg_eur_kwh": 0.18},
            "coste": {"kwh": 15, "eur": 3.44}, "carga": {"bateria": 32, "limite": 50, "completa": False}}


class Clock:
    def __init__(self, when):
        self.t = datetime.fromisoformat(when)

    def __call__(self):
        return self.t


def make(tmp_path, ha, when, recommendation):
    clock = Clock(when)
    holder = {"rec": recommendation}

    async def get():
        return holder["rec"]
    ch = cargador.Charger(ha, get, path=tmp_path / "cargador.json", clock=clock)
    return ch, clock, holder


def run(coro):
    return asyncio.run(coro)


def test_pausa_fuera_del_tramo_y_carga_dentro(tmp_path):
    ha = FakeHA()
    ch, clock, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    assert ha.calls == [("switch", "turn_on", PAUSA)] and ch.reason == "programado"
    run(ch.step())
    assert len(ha.calls) == 1  # no repite la orden
    clock.t = datetime.fromisoformat("2026-12-04T03:00")
    run(ch.step())
    assert ha.calls[-1] == ("switch", "turn_off", PAUSA) and ch.reason == "cargando" and ch.fixed
    clock.t = datetime.fromisoformat("2026-12-04T05:15")  # dentro del margen
    run(ch.step())
    assert ha.st[PAUSA] == "off"
    clock.t = datetime.fromisoformat("2026-12-04T05:20")
    run(ch.step())
    assert ha.st[PAUSA] == "on"


def test_el_tramo_se_recalcula_hasta_que_empieza(tmp_path):
    ha = FakeHA()
    ch, clock, holder = make(tmp_path, ha, "2026-12-03T18:00", rec("2026-12-03T23:00", "2026-12-04T01:00"))
    run(ch.step())
    holder["rec"] = rec()  # sale el precio de mañana: hay un tramo mejor
    run(ch.step())
    assert ch.plan["inicio"] == "2026-12-04T03:00"
    clock.t = datetime.fromisoformat("2026-12-04T03:30")
    run(ch.step())
    holder["rec"] = rec("2026-12-04T04:00", "2026-12-04T05:00")  # ya empezado: queda fijo
    run(ch.step())
    assert ch.plan["fin"] == "2026-12-04T05:09"


def test_sin_tramo_espera_en_pausa_y_completa_tambien(tmp_path):
    ha = FakeHA()
    ch, _, holder = make(tmp_path, ha, "2026-12-03T17:00", None)
    run(ch.step())
    assert ch.reason == "esperando" and ha.st[PAUSA] == "on"
    holder["rec"] = rec(completa=True)
    run(ch.step())
    assert ch.reason == "completa" and ha.st[PAUSA] == "on"


def test_al_desenchufar_quita_su_pausa(tmp_path):
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    ha.st[CONECTADO] = "off"
    run(ch.step())
    assert ha.st[PAUSA] == "off" and ch.plan is None and ch.reason == "desconectado"


def test_no_se_pelea_con_la_app_de_v2c(tmp_path):
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    ha.st[PAUSA] = "off"  # alguien lo reanuda desde la app
    run(ch.step())
    assert ha.st[PAUSA] == "off" and len(ha.calls) == 1


def test_sensor_sin_datos_no_toca_nada(tmp_path):
    ha = FakeHA()
    ha.st[CONECTADO] = "unavailable"
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    assert ha.calls == [] and ch.reason == "sin_datos"


def test_cargar_ya_y_manual(tmp_path):
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    run(ch.set_mode("cargar_ya"))
    assert ha.st[PAUSA] == "off" and ch.reason == "cargar_ya"
    run(ch.set_mode("automatico"))
    assert ha.st[PAUSA] == "on"
    run(ch.set_mode("manual"))
    assert ha.st[PAUSA] == "off" and ch.reason == "manual"
    n = len(ha.calls)
    run(ch.step())
    assert len(ha.calls) == n
    with pytest.raises(ValueError):
        run(ch.set_mode("otra"))


def test_cargar_ya_se_olvida_al_desenchufar_y_el_estado_persiste(tmp_path):
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    run(ch.set_mode("cargar_ya"))
    ch2, _, _ = make(tmp_path, ha, "2026-12-03T21:01", rec())
    assert ch2.forced and ch2.sent == "carga"
    ha.st[CONECTADO] = "off"
    run(ch2.step())
    assert not ch2.forced


def test_sin_cargador_en_la_config_no_hace_nada(tmp_path, cfg):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n", encoding="utf-8")
    config.load.cache_clear()
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    run(ch.step())
    assert ha.calls == [] and ch.view() is None
    with pytest.raises(ValueError):
        run(ch.set_mode("cargar_ya"))


def test_despertar_al_tesla(tmp_path, cfg):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                   f"cargador: {{pausa: {PAUSA}, conectado: {CONECTADO}, despertar: switch.tesla_charge}}\n",
                   encoding="utf-8")
    config.load.cache_clear()
    ha = FakeHA(paused=True)
    ch, _, _ = make(tmp_path, ha, "2026-12-04T03:10", rec())
    run(ch.step())
    assert ha.calls == [("switch", "turn_off", PAUSA), ("switch", "turn_on", "switch.tesla_charge")]


def test_aviso_si_falla():
    out = avisos.build(datetime(2026, 12, 3, 12), sources={}, extra={}, lists=[], shelly={},
                       charger={"configurado": True, "error": "401 Unauthorized"})
    assert any(a["id"] == "cargador" for a in out)


class FakeTrydan:
    """La API local del Trydan: /RealTimeData y /write/Paused=…"""

    def __init__(self, state=1, paused=0):
        self.d = {"ChargeState": state, "Paused": paused}
        self.down = False
        self.urls = []

    async def get(self, url, timeout=None):
        import httpx
        self.urls.append(url)
        req = httpx.Request("GET", url)
        if self.down:
            raise httpx.ConnectTimeout("sin respuesta", request=req)
        if url.endswith("/RealTimeData"):
            return httpx.Response(200, json=self.d, request=req)
        if "/write/" in url:
            key, value = url.rsplit("/", 1)[1].split("=")
            self.d[key] = int(value)
            return httpx.Response(200, text="OK", request=req)
        return httpx.Response(404, request=req)


def direct_cfg(cfg, pausa=True):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                   f"cargador: {{ip: 192.168.1.227{', pausa: ' + PAUSA + ', conectado: ' + CONECTADO if pausa else ''}}}\n",
                   encoding="utf-8")
    config.load.cache_clear()


def test_directo_al_trydan(tmp_path, cfg):
    direct_cfg(cfg)
    ha, trydan = FakeHA(), FakeTrydan()
    ch, clock, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    ch.client = trydan
    run(ch.step())
    assert trydan.d["Paused"] == 1 and ha.calls == [] and ch.status["via"] == "directo"
    assert "http://192.168.1.227/write/Paused=1" in trydan.urls
    clock.t = datetime.fromisoformat("2026-12-04T03:00")
    run(ch.step())
    assert trydan.d["Paused"] == 0
    trydan.d["ChargeState"] = 0  # desenchufado
    run(ch.step())
    assert ch.reason == "desconectado"


def test_si_el_trydan_no_contesta_va_por_home_assistant(tmp_path, cfg):
    direct_cfg(cfg)
    ha, trydan = FakeHA(), FakeTrydan()
    trydan.down = True
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    ch.client = trydan
    run(ch.step())
    assert ha.calls == [("switch", "turn_on", PAUSA)] and ch.status["via"] == "home_assistant"
    out = avisos.build(datetime(2026, 12, 3, 21), sources={}, extra={}, lists=[], shelly={}, charger=ch.health())
    assert any(a["id"] == "cargador:directo" for a in out)


def test_solo_directo_y_sin_respuesta_es_error(tmp_path, cfg):
    direct_cfg(cfg, pausa=False)
    trydan = FakeTrydan()
    trydan.down = True
    ch, _, _ = make(tmp_path, None, "2026-12-03T21:00", rec())
    ch.client = trydan
    with pytest.raises(RuntimeError):
        run(ch.step())


def test_bloqueado_lo_desbloquea_al_cargar(tmp_path, cfg):
    direct_cfg(cfg)
    ha, trydan = FakeHA(), FakeTrydan(paused=0)
    trydan.d["Locked"] = 1
    ch, clock, _ = make(tmp_path, ha, "2026-12-04T03:10", rec())  # dentro del tramo, sin pausa pero bloqueado
    ch.client = trydan
    run(ch.step())
    assert trydan.d["Locked"] == 0 and trydan.d["Paused"] == 0
    assert any("/write/Locked=0" in u for u in trydan.urls)
    # Para esperar solo pausa, no bloquea
    clock.t = datetime.fromisoformat("2026-12-04T06:00")
    run(ch.step())
    assert trydan.d["Paused"] == 1 and trydan.d["Locked"] == 0


def test_bloqueado_de_respaldo_por_home_assistant(tmp_path, cfg):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                   f"cargador: {{pausa: {PAUSA}, conectado: {CONECTADO}, bloqueo: switch.evse_bloquear}}\n",
                   encoding="utf-8")
    config.load.cache_clear()
    ha = FakeHA(paused=True)
    ha.st["switch.evse_bloquear"] = "on"
    ch, _, _ = make(tmp_path, ha, "2026-12-04T03:10", rec())
    run(ch.step())
    assert ha.calls[:2] == [("switch", "turn_off", "switch.evse_bloquear"), ("switch", "turn_off", PAUSA)]


def tesla_cfg(cfg):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                   "coche: {entidades: {enchufado: binary_sensor.tesla_cable, ubicacion: device_tracker.tesla}}\n"
                   f"cargador: {{pausa: {PAUSA}, conectado: {CONECTADO}}}\n", encoding="utf-8")
    config.load.cache_clear()


def with_car(ch, car):
    holder = {"car": car}

    async def get():
        return holder["car"]
    ch.car = get
    return holder


def test_otro_coche_no_lo_toca(tmp_path, cfg):
    tesla_cfg(cfg)
    ha = FakeHA()
    ch, clock, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    with_car(ch, {"en_casa": False, "enchufado": False})  # el Tesla fuera: lo enchufado es otro coche
    run(ch.step())
    clock.t = datetime.fromisoformat("2026-12-04T03:10")
    run(ch.step())
    assert ha.calls == [] and ch.reason == "no_es_el_tesla"
    run(ch.set_mode("cargar_ya"))  # a mano, sí
    assert ha.st[PAUSA] == "off" and ch.reason == "cargar_ya"


def test_tesla_en_casa_pero_sin_cable_tampoco(tmp_path, cfg):
    tesla_cfg(cfg)
    ha = FakeHA()
    ch, _, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    with_car(ch, {"en_casa": True, "enchufado": False})
    run(ch.step())
    assert ha.calls == [] and ch.reason == "no_es_el_tesla"


def test_tesla_confirmado_vale_hasta_desenchufar(tmp_path, cfg):
    tesla_cfg(cfg)
    ha = FakeHA()
    ch, clock, _ = make(tmp_path, ha, "2026-12-03T21:00", rec())
    car = with_car(ch, {"en_casa": True, "enchufado": True})
    run(ch.step())
    assert ha.st[PAUSA] == "on" and ch.reason == "programado"
    car["car"] = {"en_casa": None, "enchufado": False}  # se duerme y deja de dar datos
    clock.t = datetime.fromisoformat("2026-12-04T03:10")
    run(ch.step())
    assert ha.st[PAUSA] == "off" and ch.reason == "cargando"
    ha.st[CONECTADO] = "off"
    run(ch.step())
    ha.st[CONECTADO] = "on"
    run(ch.step())
    assert ch.reason == "no_es_el_tesla"


def test_is_tesla_sin_entidades_lo_da_por_hecho(cfg):
    assert cargador.is_tesla(None) is True
    tesla_cfg(cfg)
    assert cargador.is_tesla(None) is False
    assert cargador.is_tesla({"en_casa": True, "enchufado": True}) is True


def test_en_casa_del_device_tracker():
    from app import sources
    assert sources._home({"state": "home"}) is True
    assert sources._home({"state": "not_home"}) is False
    assert sources._home({"state": "Trabajo"}) is False
    assert sources._home({"state": "unavailable"}) is None and sources._home(None) is None


def test_cargar_ya_con_otro_coche_desbloquea_el_trydan(tmp_path, cfg):
    """El puente: una visita con el Tesla fuera de casa. A mano, el panel desbloquea y reanuda."""
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                   "coche: {entidades: {enchufado: binary_sensor.tesla_cable, ubicacion: device_tracker.tesla}}\n"
                   "cargador: {ip: 192.168.1.227}\n", encoding="utf-8")
    config.load.cache_clear()
    trydan = FakeTrydan(paused=0)
    trydan.d["Locked"] = 1  # bloqueado, como queda al desconectar el cable
    ch, _, _ = make(tmp_path, None, "2026-12-08T18:00", rec())
    ch.client = trydan
    with_car(ch, {"en_casa": False, "enchufado": False})
    run(ch.step())
    assert ch.reason == "no_es_el_tesla" and trydan.d["Locked"] == 1
    run(ch.set_mode("manual"))
    run(ch.set_mode("cargar_ya"))  # también desde «Manual»
    assert trydan.d["Locked"] == 0 and trydan.d["Paused"] == 0 and ch.reason == "cargar_ya"
