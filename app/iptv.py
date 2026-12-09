"""«Mi lista»: la lista IPTV privada (Xtream Codes) en la pestaña TV (docs/TV.md).

Servidor, usuario y clave van en variables del stack en Portainer (IPTV_SERVIDOR, IPTV_USUARIO, IPTV_CLAVE): son
secretos. Nunca salen del servidor: la tablet recibe identificadores de canal y el intermediario de app/tv.py cambia
por fichas opacas cualquier dirección que lleve la clave.

Solo los canales en directo (`get_live_streams`), sin películas ni series. Se ven en HLS (`/live/u/c/<id>.m3u8`).

`find()` busca un canal por su nombre: con él, Antena 3 y laSexta se ven desde «Mi lista» cuando Atresplayer no deja
incrustar su reproductor (app/tv.py).
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from datetime import datetime, timezone

import httpx
from urllib.parse import quote, quote_plus

TIMEOUT = httpx.Timeout(30.0, connect=8.0)
MAX_AGE_S = 6 * 3600
RETRY_S = 10 * 60


# Lo que las listas IPTV añaden al nombre de un canal y no lo distingue: país, calidad, códecs…
NOISE = {"es", "esp", "spain", "espana", "hd", "fhd", "uhd", "sd", "4k", "hevc", "h265", "h264", "1080p", "720p",
         "50fps", "backup", "vip", "plus", "tv", "directo", "live"}
QUALITY = ["fhd", "hd", "1080p", "720p", "uhd", "4k", "sd"]  # preferencia al elegir entre varias versiones


def _words(name: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain)


def core(name: str) -> str:
    """«ES| LA SEXTA FHD» → «lasexta»: el nombre sin país, calidad ni símbolos, para comparar."""
    return "".join(w for w in _words(name) if w not in NOISE)


def best_match(name: str, streams: list[dict]) -> dict | None:
    """El canal de la lista que es `name`: mismo nombre limpio (no vale «Antena 3 Internacional» por «Antena 3»);
    entre varios, el de mejor calidad sin «backup», y si no, el primero."""
    want = core(name)
    if not want:
        return None
    same = [s for s in streams if core(s.get("n", "")) == want]
    def rank(s):
        words = _words(s.get("n", ""))
        q = next((i for i, tag in enumerate(QUALITY) if tag in words), len(QUALITY))
        return ("backup" in words, q)
    return min(same, key=rank) if same else None


def credentials() -> tuple[str, str, str] | None:
    server = (os.environ.get("IPTV_SERVIDOR") or "").strip().rstrip("/")
    user = (os.environ.get("IPTV_USUARIO") or "").strip()
    password = (os.environ.get("IPTV_CLAVE") or "").strip()
    if not (server and user and password):
        return None
    if not server.startswith(("http://", "https://")):
        server = "http://" + server
    return server, user, password


class IPTV:
    def __init__(self, client: httpx.AsyncClient, tv):
        self.client = client
        self.tv = tv
        self.creds = credentials()
        if self.creds:
            tv.hide(self.creds[2])
        self.groups: list[dict] = []
        self.streams: list[dict] = []
        self.ids: set[int] = set()
        self.account: dict = {}
        self.error: str | None = None
        self.fetched_at = 0.0

    @property
    def configured(self) -> bool:
        return self.creds is not None

    def _clean(self, msg: str) -> str:
        """Un mensaje de error sin el usuario ni la clave."""
        if self.creds:
            for secret in self.creds[1:]:
                for form in {secret, quote(secret, safe=""), quote_plus(secret)}:
                    msg = msg.replace(form, "***")
        return msg

    async def _api(self, action: str | None = None):
        server, user, password = self.creds
        params = {"username": user, "password": password}
        if action:
            params["action"] = action
        r = await self.client.get(f"{server}/player_api.php", params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    async def refresh(self) -> None:
        if not self.configured:
            return
        age = time.time() - self.fetched_at
        if age < (MAX_AGE_S if self.streams and not self.error else RETRY_S):
            return
        self.fetched_at = time.time()
        try:
            info = await self._api()
            user_info = (info or {}).get("user_info") or {}
            if str(user_info.get("auth", "1")) == "0":
                raise ValueError("el servidor no acepta el usuario o la clave")
            exp = user_info.get("exp_date")
            self.account = {
                "estado": user_info.get("status"),
                "caduca": datetime.fromtimestamp(int(exp), timezone.utc).date().isoformat() if str(exp or "").isdigit() else None,
                "conexiones": user_info.get("max_connections"),
                "formatos": user_info.get("allowed_output_formats"),
            }
            cats = await self._api("get_live_categories") or []
            streams = await self._api("get_live_streams") or []
            if not isinstance(streams, list) or not streams:
                raise ValueError("la lista no trae canales en directo")
            self.groups = [{"id": str(c.get("category_id")), "nombre": str(c.get("category_name") or "").strip()}
                           for c in cats if isinstance(c, dict) and c.get("category_id") is not None]
            out = []
            for s in streams:
                if not isinstance(s, dict) or not str(s.get("stream_id", "")).isdigit():
                    continue
                item = {"id": int(s["stream_id"]), "n": str(s.get("name") or "").strip(), "g": str(s.get("category_id") or "")}
                logo = str(s.get("stream_icon") or "")
                if logo.startswith("https://") and len(logo) < 400:  # http no se puede enseñar en una página https
                    item["logo"] = logo
                if item["n"]:
                    out.append(item)
            self.streams = out
            self.ids = {s["id"] for s in out}
            self.error = None
        except (httpx.HTTPError, ValueError, TypeError) as e:
            self.error = "Mi lista: " + self._clean(str(e) or e.__class__.__name__)

    def listing(self) -> dict:
        return {"grupos": self.groups, "canales": self.streams, "error": self.error, "cuenta": self.account}

    def find(self, name: str | int) -> dict | None:
        """Un canal de la lista por su nombre (o su número, si se pone en config.yaml), o None."""
        if not self.configured or not self.streams:
            return None
        if isinstance(name, int) or str(name).isdigit():
            return next((s for s in self.streams if s["id"] == int(name)), None)
        exact = next((s for s in self.streams if s["n"] == name), None)
        return exact or best_match(str(name), self.streams)

    def stream_url(self, stream_id: int) -> str | None:
        """La dirección de la emisión (con la clave dentro: nunca se manda a la tablet)."""
        if not self.configured or stream_id not in self.ids:
            return None
        server, user, password = self.creds
        return f"{server}/live/{quote(user, safe='')}/{quote(password, safe='')}/{stream_id}.m3u8"

    def status(self) -> dict:
        return {"configurada": self.configured, "canales": len(self.streams), "error": self.error, **self.account}
