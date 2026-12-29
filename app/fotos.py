"""Fotos en el bloqueo y en los avatares (docs/FOTOS.md).

- Avatares: cada uno pone la suya desde la casa completa (/casa → Ajustes), con su clave. Se guardan en
  `/data/fotos/{usuario}.jpg`, cuadradas y sin los datos de la cámara (ni dónde se hizo).
- Bloqueo: las fotos de un álbum de Immich (`fotos` en config.yaml y IMMICH_API_KEY en Portainer, una clave de solo
  leer: album.read, asset.read y asset.view). La clave no sale del servidor: la tablet recibe claves opacas y solo
  se pueden pedir fotos de ese álbum, ya reducidas por Immich (la vista previa, de unos 1440 px).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import random
import re
import tempfile
import time
import warnings
from collections import OrderedDict
from pathlib import Path

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from . import config

log = logging.getLogger("panel.fotos")

DATA_DIR = Path(os.environ.get("PANEL_DATA", "/data")) / "fotos"
AVATAR_PX = 384                    # el del bloqueo mide 128 px CSS
MAX_AVATAR = 12 * 1024 * 1024
MAX_PIXELS = 25_000_000            # /casa la manda ya recortada; más grande no cabría en la memoria del contenedor
MAX_PHOTO = 12 * 1024 * 1024
TIMEOUT = httpx.Timeout(15.0, connect=4.0)
LIST_S = 30 * 60                   # cada cuánto se vuelve a mirar el álbum
RETRY_S = 2 * 60                   # y, si ha fallado, cuánto se espera
MAX_PAGES = 10                     # de 1.000 fotos
SEND = 300                         # las que se mandan cada vez a la tablet, al azar
KEEP = 6                           # fotos en memoria (tablet y móviles piden la misma)


# ---------- Avatares ----------

def _avatar_path(user_id: str) -> Path | None:
    """Solo usuarios de config.yaml y con un nombre de fichero sin sorpresas."""
    if config.user(user_id) is None or not re.fullmatch(r"[\w-]+", user_id):
        return None
    return DATA_DIR / f"{user_id}.jpg"


def avatar(user_id: str) -> bytes | None:
    path = _avatar_path(user_id)
    try:
        return path.read_bytes() if path else None
    except OSError:
        return None


def avatar_url(user_id: str) -> str | None:
    """La dirección cambia con cada foto nueva, así que los navegadores pueden guardarla."""
    path = _avatar_path(user_id)
    try:
        return f"/api/fotos/avatar/{user_id}?v={path.stat().st_mtime_ns // 1_000_000}" if path else None
    except OSError:
        return None


def save_avatar(user_id: str, data: bytes) -> None:
    path = _avatar_path(user_id)
    if path is None:
        raise ValueError("Usuario desconocido")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
            if img.width * img.height > MAX_PIXELS:
                raise ValueError("La foto es demasiado grande")
            img.draft("RGB", (AVATAR_PX * 2, AVATAR_PX * 2))  # un JPEG grande se lee ya reducido: menos memoria
            img = ImageOps.fit(ImageOps.exif_transpose(img).convert("RGB"), (AVATAR_PX, AVATAR_PX))
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("Eso no es una foto que se pueda leer (JPEG, PNG o WebP)") from e
    img.info.clear()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            img.save(f, "JPEG", quality=88)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def delete_avatar(user_id: str) -> None:
    path = _avatar_path(user_id)
    if path:
        path.unlink(missing_ok=True)


# ---------- Bloqueo: un álbum de Immich ----------

def cfg() -> dict:
    f = config.load().get("fotos")
    f = f if isinstance(f, dict) else {}
    try:
        every = max(1.0, min(24 * 60.0, float(f.get("cada_min", 5))))
    except (TypeError, ValueError):
        every = 5.0
    return {"url": re.sub(r"/api$", "", str(f.get("url") or "").rstrip("/")), "album": str(f.get("album") or "").strip(),
            "cada_s": int(every * 60)}


def api_key() -> str | None:
    return os.environ.get("IMMICH_API_KEY") or None


def _key(asset_id: str) -> str:
    return hashlib.sha1(asset_id.encode()).hexdigest()[:16]


def _explain(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code == 401:
            return "Immich no acepta la clave (IMMICH_API_KEY)"
        if code == 403:
            return "a la clave de Immich le falta un permiso: album.read, asset.read o asset.view"
        return f"Immich contesta {code}"
    if isinstance(e, httpx.HTTPError):
        return "Immich no contesta"
    if isinstance(e, LookupError):
        return str(e.args[0])
    return "Immich ha contestado algo que no se entiende"


class Album:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, demo=None):
        self.transport = transport
        self.demo = demo                              # {clave: bytes}: fotos de mentira
        self.assets: dict[str, str] = {}              # clave opaca → id en Immich
        self.updated: float | None = None
        self.error: str | None = None
        self._tried = 0.0
        self._lock = asyncio.Lock()
        self._photos: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    def configured(self) -> bool:
        c = cfg()
        return self.demo is not None or bool(c["url"] and c["album"] and api_key())

    def _client(self) -> httpx.AsyncClient:
        # Sin seguir redirecciones: la clave va en una cabecera y no debe acabar en otro sitio
        return httpx.AsyncClient(base_url=cfg()["url"] + "/api", timeout=TIMEOUT, transport=self.transport,
                                 headers={"x-api-key": api_key() or "", "Accept": "application/json"})

    @staticmethod
    async def _find(c: httpx.AsyncClient, wanted: str) -> str:
        """El id del álbum por su nombre (o su id). `shared`: hasta la versión 2, los que comparte otra persona solo
        salen pidiéndolos aparte; desde la 3 ya vienen todos."""
        for params in ({}, {"shared": "true"}):
            r = await c.get("/albums", params=params)
            if params and r.status_code == 400:
                break
            r.raise_for_status()
            for a in r.json():
                if a["id"] == wanted or str(a.get("albumName", "")).strip().casefold() == wanted.casefold():
                    return a["id"]
        raise LookupError(f"no hay ningún álbum «{wanted}» en Immich")

    async def _list(self) -> list[str]:
        async with self._client() as c:
            album = await self._find(c, cfg()["album"])
            r = await c.get(f"/albums/{album}")
            r.raise_for_status()
            assets = r.json().get("assets")
            if not assets:  # desde Immich 3, el álbum ya no trae sus fotos: se buscan
                assets, page = [], 1
                while page and page <= MAX_PAGES:
                    r = await c.post("/search/metadata", json={"albumIds": [album], "type": "IMAGE", "size": 1000, "page": page})
                    r.raise_for_status()
                    found = r.json()["assets"]
                    assets += found["items"]
                    page = int(found["nextPage"]) if found.get("nextPage") else None
        return [a["id"] for a in assets if a.get("type") == "IMAGE" and not a.get("isTrashed")]

    async def refresh(self) -> None:
        async with self._lock:
            now = time.time()
            if now - self._tried < (RETRY_S if self.error else LIST_S):
                return
            self._tried = now
            try:
                ids = await self._list()
                if not ids:
                    raise LookupError(f"el álbum «{cfg()['album']}» no tiene fotos")
            except (httpx.HTTPError, LookupError, ValueError, TypeError, AttributeError) as e:
                self.error = _explain(e)  # se sigue con las que había
                log.warning("Fotos del bloqueo: %s (%s)", self.error, type(e).__name__)
                return
            self.assets = {_key(i): i for i in ids}
            self.updated, self.error = now, None

    async def view(self) -> dict:
        """Unas cuantas al azar y cada cuánto cambian. Sin configurar (o sin fotos), ninguna: queda el cielo."""
        if self.demo is None and self.configured():
            await self.refresh()
        keys = list(self.demo if self.demo is not None else self.assets)
        return {"cada_s": cfg()["cada_s"], "fotos": random.sample(keys, min(SEND, len(keys)))}

    async def photo(self, key: str) -> tuple[bytes, str]:
        """La foto y su tipo. KeyError si no es del álbum; httpx.HTTPError si Immich no la da."""
        if self.demo is not None:
            return self.demo[key], "image/jpeg"
        if key in self._photos:
            self._photos.move_to_end(key)
            return self._photos[key]
        asset = self.assets[key]
        async with self._client() as c:
            r = await c.get(f"/assets/{asset}/thumbnail", params={"size": "preview"}, headers={"Accept": "image/*"})
        r.raise_for_status()
        kind = r.headers.get("content-type", "").split(";")[0].strip()
        if kind not in ("image/jpeg", "image/webp", "image/png") or len(r.content) > MAX_PHOTO:
            raise httpx.HTTPError("la vista previa no es una imagen")
        self._photos[key] = (r.content, kind)
        while len(self._photos) > KEEP:
            self._photos.popitem(last=False)
        return self._photos[key]

    def status(self) -> dict:
        return {"configurado": self.configured(), "fotos": len(self.assets), "actualizado": self.updated, "error": self.error}
