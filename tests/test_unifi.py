import asyncio
import json

import httpx
import pytest

from app import config, unifi


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("wifi_invitados:\n  ssid: Casa invitados\n  unifi: {url: 'https://192.168.1.1', minutos: 120}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    monkeypatch.setenv("UNIFI_API_KEY", "clave-secreta")
    config.load.cache_clear()
    yield
    config.load.cache_clear()


class Console:
    """Consola UniFi de mentira. `official`: la API oficial dice qué clientes son invitados."""

    def __init__(self, official=True, status=200):
        self.official, self.status, self.posts, self.keys = official, status, [], set()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.keys.add(req.headers.get("x-api-key"))
        p = req.url.path
        if self.status != 200:
            return httpx.Response(self.status)
        if p == "/proxy/network/integration/v1/sites":
            return httpx.Response(200, json={"data": [{"id": "s-1", "internalReference": "default", "name": "Default"}]})
        if p == "/proxy/network/integration/v1/sites/s-1/clients":
            if not self.official:
                return httpx.Response(200, json={"data": [{"id": "c-1", "name": "iPhone", "type": "WIRELESS"}]})
            return httpx.Response(200, json={"data": [
                {"id": "c-1", "name": "iPhone de Ana", "connectedAt": "2026-12-09T20:00:00Z", "access": {"type": "GUEST", "authorized": False}},
                {"id": "c-2", "name": "Portátil", "access": {"type": "GUEST", "authorized": True}},
                {"id": "c-3", "name": "Tablet cocina", "access": {"type": "DEFAULT"}}]})
        if p == "/proxy/network/api/s/default/stat/sta":
            return httpx.Response(200, json={"data": [
                {"mac": "aa:bb:cc:00:00:01", "hostname": "Pixel-7", "is_guest": True, "authorized": False, "essid": "Casa invitados", "assoc_time": 1796848000},
                {"mac": "aa:bb:cc:00:00:02", "hostname": "Otro", "is_guest": True, "authorized": True, "essid": "Casa invitados"},
                {"mac": "aa:bb:cc:00:00:03", "hostname": "Casa", "is_guest": False, "essid": "Casa"}]})
        if req.method == "POST":
            self.posts.append((p, json.loads(req.content)))
            return httpx.Response(200, json={"data": {}})
        return httpx.Response(404)


def run(coro):
    return asyncio.run(coro)


def test_official_api_lists_waiting_guests_and_authorizes_them():
    console = Console()
    u = unifi.UniFi(transport=httpx.MockTransport(console))
    [g] = run(u.waiting())
    assert g["nombre"] == "iPhone de Ana" and g["desde"] == "2026-12-09T20:00:00Z" and u.mode == "oficial"
    assert "c-1" not in json.dumps(g)  # la tablet recibe una clave opaca
    run(u.authorize(g["id"]))
    assert console.posts == [("/proxy/network/integration/v1/sites/s-1/clients/c-1/actions",
                              {"action": "AUTHORIZE_GUEST_ACCESS", "timeLimitMinutes": 120})]
    assert console.keys == {"clave-secreta"}
    with pytest.raises(KeyError):
        run(u.authorize("no-esta"))


def test_falls_back_to_the_classic_api():
    console = Console(official=False)
    u = unifi.UniFi(transport=httpx.MockTransport(console))
    [g] = run(u.waiting())
    assert g["nombre"] == "Pixel-7" and u.mode == "clasica"
    run(u.authorize(g["id"]))
    assert console.posts == [("/proxy/network/api/s/default/cmd/stamgr",
                              {"cmd": "authorize-guest", "mac": "aa:bb:cc:00:00:01", "minutes": 120})]


def test_rejected_key_is_reported_and_nothing_is_waiting():
    u = unifi.UniFi(transport=httpx.MockTransport(Console(status=401)))
    assert run(u.waiting()) == []
    assert "UNIFI_API_KEY" in u.error and u.status()["configurado"]


def test_not_configured_without_key(monkeypatch):
    monkeypatch.delenv("UNIFI_API_KEY")
    assert not unifi.configured()


def test_demo_guest_is_let_in():
    u = unifi.UniFi(demo=True)
    [g] = run(u.waiting())
    run(u.authorize(g["id"]))
    assert run(u.waiting()) == []
