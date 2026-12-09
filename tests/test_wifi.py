import pytest

from app import config, wifi


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    monkeypatch.delenv("WIFI_INVITADOS_CLAVE", raising=False)
    monkeypatch.delenv("WIFI_INVITADOS_PORTAL", raising=False)

    def write(text=""):
        p = tmp_path / "config.yaml"
        p.write_text("ubicacion: {latitud: 0, longitud: 0}\n" + text, encoding="utf-8")
        monkeypatch.setattr(config, "CONFIG_PATH", p)
        config.load.cache_clear()
    write()
    yield write
    config.load.cache_clear()


def test_payload_escapes_reserved_characters():
    assert wifi.payload("Casa;1", 'a:b,"c\\') == 'WIFI:T:WPA;S:Casa\\;1;P:a\\:b\\,\\"c\\\\;;'
    assert wifi.payload("Libre", None, "nopass") == "WIFI:T:nopass;S:Libre;;"
    assert wifi.payload("Oculta", "x", oculta=True) == "WIFI:T:WPA;S:Oculta;P:x;H:true;;"


def test_unifi_open_network_with_captive_portal(cfg, monkeypatch):
    assert wifi.view() is None                                      # sin red configurada
    cfg("wifi_invitados: {ssid: Invitados}\n")                      # abierta por defecto, como el portal de UniFi
    v = wifi.view()
    assert v["ssid"] == "Invitados" and v["clave"] is None and v["portal"] is None
    assert v["svg"].startswith("<svg") and "viewBox" in v["svg"]
    monkeypatch.setenv("WIFI_INVITADOS_PORTAL", "hola2026")
    assert wifi.view()["portal"] == "hola2026"


def test_wpa_network_needs_its_password(cfg, monkeypatch):
    cfg("wifi_invitados: {ssid: Casa, cifrado: WPA}\n")
    assert wifi.view() is None                                      # sin clave, el QR no serviría
    monkeypatch.setenv("WIFI_INVITADOS_CLAVE", "secreta")
    assert wifi.settings() == {"ssid": "Casa", "clave": "secreta", "cifrado": "WPA", "oculta": False, "portal": None}
    cfg("wifi_invitados: {ssid: Casa, cifrado: WPA3}\n")
    assert wifi.settings()["cifrado"] == "WPA"                      # WPA vale también para WPA2 y WPA3


def test_open_network_ignores_a_stray_wifi_password(cfg, monkeypatch):
    cfg("wifi_invitados: {ssid: Libre, cifrado: nopass}\n")
    monkeypatch.setenv("WIFI_INVITADOS_CLAVE", "x")
    assert wifi.settings()["clave"] is None


def test_demo_has_a_network(cfg):
    v = wifi.view(demo=True)
    assert v["ssid"] == wifi.DEMO["ssid"] and v["portal"] == wifi.DEMO["portal"]
    cfg("wifi_invitados: {ssid: Invitados, cifrado: WPA}\n")
    assert wifi.view(demo=True)["clave"]
