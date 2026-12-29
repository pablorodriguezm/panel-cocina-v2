import asyncio
import io
import json

import httpx
import pytest
from PIL import Image

from app import avisos, config, fotos

ALBUM = "0b7c1f0e-0000-4000-8000-000000000001"


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("usuarios: [{id: pablo, nombre: Pablo}, {id: rim, nombre: Rim}]\n"
                 "fotos: {url: 'http://immich.test:2283/api/', album: panel, cada_min: 2}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def image(w=600, h=900, kind="JPEG", exif=None) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 80, 40)).save(out, kind, **({"exif": exif} if exif else {}))
    return out.getvalue()


# ---------- Avatares ----------

def test_avatar_is_square_and_without_camera_data():
    exif = Image.Exif()
    exif[0x0110] = "iPhone"
    exif[0x8825] = {1: "N", 2: (40.0, 25.0, 0.0)}
    assert fotos.avatar_url("pablo") is None and fotos.avatar("pablo") is None
    fotos.save_avatar("pablo", image(exif=exif.tobytes()))
    img = Image.open(io.BytesIO(fotos.avatar("pablo")))
    assert img.size == (fotos.AVATAR_PX,) * 2 and img.format == "JPEG" and not dict(img.getexif())
    assert fotos.avatar_url("pablo").startswith("/api/fotos/avatar/pablo?v=")
    fotos.save_avatar("rim", image(kind="PNG"))
    fotos.delete_avatar("pablo")
    fotos.delete_avatar("pablo")  # dos veces no falla
    assert fotos.avatar("pablo") is None and fotos.avatar("rim")


def test_bad_avatars(monkeypatch):
    for data in (b"", b"no es una foto", b"<svg xmlns='http://www.w3.org/2000/svg'/>", image()[:300]):
        with pytest.raises(ValueError):
            fotos.save_avatar("pablo", data)
    for who in ("nadie", "../pablo"):
        with pytest.raises(ValueError):
            fotos.save_avatar(who, image())
    monkeypatch.setattr(fotos, "MAX_PIXELS", 1000)
    with pytest.raises(ValueError):
        fotos.save_avatar("pablo", image())
    assert not list(fotos.DATA_DIR.glob("*")) if fotos.DATA_DIR.exists() else True


# ---------- Álbum de Immich ----------

class Immich:
    """`old`: hasta la versión 2, el álbum trae sus fotos y los compartidos se piden aparte."""

    def __init__(self, old=False):
        self.old, self.status, self.calls = old, 200, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req.url.path)
        assert req.headers["x-api-key"] == "clave"
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "no"})
        path, photo = req.url.path, lambda i, t="IMAGE": {"id": f"foto-{i}", "type": t}
        if path == "/api/albums":
            mine = [{"id": "otro", "albumName": "Viaje"}]
            return httpx.Response(200, json=mine if self.old and not req.url.params.get("shared") else mine + [{"id": ALBUM, "albumName": "Panel "}])
        if path == f"/api/albums/{ALBUM}":
            return httpx.Response(200, json={"id": ALBUM, **({"assets": [photo(1), photo(2, "VIDEO")]} if self.old else {})})
        if path == "/api/search/metadata":
            b = json.loads(req.content)
            assert b["albumIds"] == [ALBUM] and b["type"] == "IMAGE"
            return httpx.Response(200, json={"assets": {"items": [photo(b["page"])], "nextPage": "2" if b["page"] == 1 else None}})
        if path.endswith("/thumbnail") and req.url.params["size"] == "preview":
            return httpx.Response(200, content=b"jpeg", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)


@pytest.mark.parametrize("old, expected", [(True, {"foto-1"}), (False, {"foto-1", "foto-2"})])
def test_album(monkeypatch, old, expected):
    monkeypatch.setenv("IMMICH_API_KEY", "clave")
    server = Immich(old)
    a = fotos.Album(httpx.MockTransport(server))

    async def main():
        v = await a.view()
        assert v["cada_s"] == 120 and set(a.assets.values()) == expected
        assert set(v["fotos"]) == {fotos._key(i) for i in expected}  # la tablet no ve los ids de Immich
        n = len(server.calls)
        await a.view()
        assert len(server.calls) == n  # el álbum no se vuelve a pedir en media hora
        assert await a.photo(v["fotos"][0]) == (b"jpeg", "image/jpeg")
        await a.photo(v["fotos"][0])
        assert len(server.calls) == n + 1
        with pytest.raises(KeyError):
            await a.photo("foto-1")
    asyncio.run(main())


def test_errors_keep_the_last_photos(monkeypatch):
    a = fotos.Album(httpx.MockTransport(Immich()))
    assert not a.configured() and asyncio.run(a.view())["fotos"] == []  # sin clave, nada
    monkeypatch.setenv("IMMICH_API_KEY", "clave")
    server = Immich()
    a = fotos.Album(httpx.MockTransport(server))
    asyncio.run(a.refresh())
    server.status, a._tried, a._lock = 403, 0, asyncio.Lock()
    assert len(asyncio.run(a.view())["fotos"]) == 2 and "permiso" in a.error
    n = len(server.calls)
    asyncio.run(a.view())
    assert len(server.calls) == n  # tras un fallo, espera un poco
    config.load()["fotos"]["album"] = "No está"
    server.status, a._tried = 200, 0
    asyncio.run(a.refresh())
    assert "No está" in a.error


def test_alert():
    from datetime import datetime, timezone
    import time

    def ids(st):
        out = avisos.build(datetime.now(timezone.utc), sources={}, extra={}, lists=[], shelly={}, photos=st)
        return "fotos" in [x["id"] for x in out]
    assert ids({"configurado": True, "error": "Immich no contesta", "actualizado": None})
    assert not ids({"configurado": True, "error": "Immich no contesta", "actualizado": time.time() - 3600})
    assert not ids({"configurado": False, "error": None, "actualizado": None})


def test_endpoints(monkeypatch):
    from fastapi.testclient import TestClient
    from app import demo, hogar, hogar_api, main
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(hogar_api.router)
    app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {"pablo": "clave-larga"}))
    demo.hogar_load(app.state.hogar)
    c, base = TestClient(app), "/api/hogar-completo"
    assert c.post(base + "/foto", content=image()).status_code == 401
    assert c.post(base + "/foto/quitar").status_code == 401
    c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"})
    assert c.post(base + "/foto", content=b"nada").status_code == 400
    url = c.post(base + "/foto", content=image()).json()["foto"]

    panel = TestClient(main.app)  # sin arrancar las fuentes
    main.state["photos"] = fotos.Album(demo={"a": image()})
    r = panel.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert [u["foto"] for u in panel.get("/api/usuarios").json()["usuarios"]] == [url, None]
    assert panel.get("/api/fotos").json()["fotos"] == ["a"]
    assert panel.get("/api/fotos/a").status_code == 200 and panel.get("/api/fotos/b").status_code == 404
    assert panel.get("/api/fotos/avatar/rim").status_code == 404
    assert c.post(base + "/foto/quitar", json={}).json() == {"foto": None} and panel.get(url).status_code == 404
