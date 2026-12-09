import httpx
import pytest

from urllib.parse import parse_qs, urlsplit

from app import config, tv

KEY = b"k" * 32


def target(link):
    """(dirección, firma) de un enlace del intermediario."""
    q = parse_qs(urlsplit(link).query)
    return q["u"][0], q.get("s", [None])[0]

MD = """## Nacionales

| Canal | M3U8 | Web | Logo | EPG ID | Info |
| - | - | - | - | - | - |
| La 1 | [m3u8 # 1](https://rtve.example/la1/main.m3u8) - [m3u8 # 2](https://ads.example/p.m3u8?ip=[IP]) | [web](https://rtve.example/) | [logo](https://x/l.png) | La1.TV | GEO |
| Cuatro | - | [web](https://mediaset.example/cuatro/) | [logo](https://x/c.png) | Cuatro.TV | EXTA |
| TVG | [m3u8](https://crtvg.example/playlist_dvr.m3u8) - [youtube](https://www.youtube.com/live/x) | [web](https://g/) | [logo](https://x/t.png) | TVGAL.TV | EMB |
"""


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def test_parse_tdtchannels_keeps_usable_m3u8_only():
    assert tv.parse_tdtchannels(MD) == {"La 1": ["https://rtve.example/la1/main.m3u8"],
                                        "TVG": ["https://crtvg.example/playlist_dvr.m3u8"]}


def test_channels_use_the_list_with_fallback_and_each_kind():
    t = tv.TV(httpx.AsyncClient(), check_public=lambda h: True, key=KEY)
    t.streams = tv.parse_tdtchannels(MD)
    chans = {c["id"]: c for c in t.channels()}
    assert list(chans) == [c["id"] for c in tv.CANALES]  # el orden de CANALES, sea cual sea
    assert chans["la1"]["fuentes"][0] == t.link("https://rtve.example/la1/main.m3u8")
    assert chans["la1"]["fuentes"][-1] == t.link(tv.CANALES[0]["reserva"])  # la de reserva, al final
    assert chans["la2"]["fuentes"] == [t.link(tv.CANALES[1]["reserva"])]   # no está en la lista: solo la reserva
    assert chans["antena3"]["embed"] == "https://www.atresplayer.com/embed/live/antena3/"
    assert chans["laseptima"]["embed"].startswith("https://www.youtube.com/embed/live_stream?channel=")
    assert chans["telecinco"]["tipo"] == "web" and "fuentes" not in chans["telecinco"]
    assert all(t.permitted(*target(f)) for f in chans["la1"]["fuentes"])


def test_config_can_choose_the_channels(cfg):
    cfg.write_text("ubicacion: {latitud: 0, longitud: 0}\ntv:\n  canales:\n"
                   "    - {id: mi, nombre: Mi canal, tipo: hls, urls: ['https://mi.example/a.m3u8']}\n", encoding="utf-8")
    config.load.cache_clear()
    t = tv.TV(httpx.AsyncClient(), check_public=lambda h: True, key=KEY)
    assert [c["id"] for c in t.channels()] == ["mi"]


def test_only_signed_public_addresses_are_permitted():
    t = tv.TV(httpx.AsyncClient(), check_public=lambda h: h != "router.example", key=KEY)
    url, sig = target(t.link("https://cdn.example/a.m3u8"))
    assert t.permitted(url, sig)
    assert not t.permitted("https://cdn.example/otro.m3u8", sig)  # la firma es de otra dirección
    assert not t.permitted(url, None) and not t.permitted(url, "0" * 32)
    assert not t.permitted(*target(t.link("https://router.example/a.m3u8")))  # firmada, pero a la red de casa
    assert not t.permitted(*target(t.link("file:///etc/passwd")))
    assert tv._is_public("localhost") is False


def test_signatures_survive_a_restart(tmp_path):
    """Tras redesplegar, la tablet sigue con los enlaces de antes: tienen que seguir valiendo."""
    key = tmp_path / "tv-clave.bin"
    before = tv.TV(httpx.AsyncClient(), check_public=lambda h: True, key=tv.load_key(key))
    link = before.link("https://rtve.example/la1/main.m3u8")
    after = tv.TV(httpx.AsyncClient(), check_public=lambda h: True, key=tv.load_key(key))
    assert after.permitted(*target(link))
    other = tv.TV(httpx.AsyncClient(), check_public=lambda h: True, key=tv.load_key(tmp_path / "otra.bin"))
    assert not other.permitted(*target(link))
    assert oct(key.stat().st_mode & 0o777) == "0o600"


def test_rewrite_sends_everything_through_the_proxy():
    t = tv.TV(httpx.AsyncClient(), key=KEY)
    out = tv.rewrite('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:6,\nseg1.ts\n'
                     "https://otro-cdn.example/seg2.ts\n", "https://cdn.example/live/index.m3u8", t.link)
    assert f'URI="{t.link("https://cdn.example/live/key.bin")}"' in out
    assert f'URI="{t.link("https://cdn.example/live/init.mp4")}"' in out
    assert t.link("https://cdn.example/live/seg1.ts") in out and t.link("https://otro-cdn.example/seg2.ts") in out
    assert out.startswith("#EXTM3U\n")


def transport(routes):
    def handler(request):
        return routes[str(request.url)]()
    return httpx.MockTransport(handler)


@pytest.mark.anyio
async def test_fetch_rewrites_playlists_streams_segments_and_checks_redirects():
    routes = {
        "https://cdn.example/a.m3u8": lambda: httpx.Response(302, headers={"location": "https://edge.example/a.m3u8"}),
        "https://edge.example/a.m3u8": lambda: httpx.Response(200, text="#EXTM3U\n#EXTINF:6,\ns.ts\n",
                                                               headers={"content-type": "application/vnd.apple.mpegurl"}),
        "https://edge.example/s.ts": lambda: httpx.Response(200, content=b"\x47" * 188, headers={"content-type": "video/mp2t"}),
        "https://cdn.example/b.m3u8": lambda: httpx.Response(302, headers={"location": "http://router.example/admin"}),
    }
    t = tv.TV(httpx.AsyncClient(transport=transport(routes)), check_public=lambda h: h != "router.example", key=KEY)
    body, ctype = await t.fetch("https://cdn.example/a.m3u8")
    assert ctype == "application/vnd.apple.mpegurl" and t.link("https://edge.example/s.ts") in body
    assert t.permitted(*target(t.link("https://edge.example/s.ts")))
    stream, ctype = await t.fetch("https://edge.example/s.ts")
    assert ctype == "video/mp2t" and b"".join([c async for c in stream.aiter_bytes()]) == b"\x47" * 188
    with pytest.raises(PermissionError):
        await t.fetch("https://cdn.example/b.m3u8")


@pytest.mark.anyio
async def test_list_failure_keeps_the_fallback_channels():
    def boom(request):
        raise httpx.ConnectError("sin red")
    t = tv.TV(httpx.AsyncClient(transport=httpx.MockTransport(boom)), check_public=lambda h: True, key=KEY)
    await t.refresh()
    assert "TDTChannels" in t.list_error
    assert next(c for c in t.channels() if c["id"] == "la1")["fuentes"] == [t.link(tv.CANALES[0]["reserva"])]


def test_proxy_endpoint_refuses_unlisted_addresses(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main, reminders, menu, copias
    for mod, name in ((reminders, "r.json"), (menu, "menu.json"), (copias, "copias.json")):
        monkeypatch.setattr(mod, "DATA_PATH", tmp_path / name)
    with TestClient(main.app) as c:
        assert c.get("/api/tv/hls", params={"u": "http://192.168.1.202:8123/api/states"}).status_code == 403
        assert c.get("/api/tv/hls", params={"u": "https://example.com/x.m3u8"}).status_code == 403
        assert c.get("/api/tv/hls", params={"u": "https://example.com/x.m3u8", "s": "0" * 32}).status_code == 403


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_framing_problem_only_with_clear_signs():
    ok = "https://www.atresplayer.com/embed/live/antena3/"
    assert tv.framing_problem(200, httpx.Headers({}), ok) is None
    assert tv.framing_problem(403, httpx.Headers({}), ok) is None          # fuera de España, p. ej.: no basta
    assert tv.framing_problem(503, httpx.Headers({}), ok) is None
    assert "404" in tv.framing_problem(404, httpx.Headers({}), ok)
    assert "redirige" in tv.framing_problem(200, httpx.Headers({}), "https://www.atresplayer.com/")
    assert "X-Frame-Options" in tv.framing_problem(200, httpx.Headers({"X-Frame-Options": "SAMEORIGIN"}), ok)
    csp = "default-src 'self'; frame-ancestors 'self' *.atresplayer.com"
    assert "frame-ancestors" in tv.framing_problem(200, httpx.Headers({"Content-Security-Policy": csp}), ok)
    assert tv.framing_problem(200, httpx.Headers({"Content-Security-Policy": "frame-ancestors *"}), ok) is None
    assert tv.framing_problem(200, httpx.Headers({"Content-Security-Policy": "frame-ancestors https:"}), ok) is None


@pytest.mark.anyio
async def test_atres_check_marks_blocked_channels():
    def handler(request):
        if "antena3" in request.url.path:
            return httpx.Response(200, headers={"X-Frame-Options": "DENY"}, text="<html>")
        return httpx.Response(200, text="<html>")
    t = tv.TV(httpx.AsyncClient(transport=httpx.MockTransport(handler)), check_public=lambda h: True, key=KEY)
    await t.atres_check()
    chans = {c["id"]: c for c in t.channels()}
    assert "X-Frame-Options" in chans["antena3"]["bloqueado"]
    assert chans["antena3"]["web"] == "https://www.atresplayer.com/directos/antena3/"
    assert "bloqueado" not in chans["lasexta"]
    assert t.atres_status()["antena3"]["x_frame_options"] == "DENY"


@pytest.mark.anyio
async def test_atres_check_without_network_does_not_block():
    def boom(request):
        raise httpx.ConnectError("sin red")
    t = tv.TV(httpx.AsyncClient(transport=httpx.MockTransport(boom)), check_public=lambda h: True, key=KEY)
    await t.atres_check()
    assert "bloqueado" not in next(c for c in t.channels() if c["id"] == "antena3")
    assert "ConnectError" in t.atres_status()["antena3"]["error"]
