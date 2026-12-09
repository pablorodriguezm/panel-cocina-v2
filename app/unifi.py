"""Wifi de invitados con UniFi: «Dejar entrar» desde la tablet (docs/WIFI.md).

La red de invitados tiene portal cautivo con contraseña. Con la consola UniFi configurada, el panel ve los móviles que
se han conectado a la red y esperan en el portal, y la tablet los deja entrar con un botón: el invitado escanea el QR
y no tiene que escribir nada.

- Dirección de la consola en config.yaml (`wifi_invitados.unifi.url`) y clave de API en UNIFI_API_KEY (UniFi Network
  → Ajustes → Integraciones / Control Plane → API Keys). La clave nunca sale del servidor.
- Primero la API oficial (Integration API, `…/integration/v1`): los clientes con acceso de invitado sin autorizar y
  la acción AUTHORIZE_GUEST_ACCESS. Si la consola no da esos datos, la API clásica (`…/api/s/<sitio>/stat/sta` con
  is_guest y authorized, y `cmd/stamgr` authorize-guest), con la misma clave.
- Solo se puede dejar entrar a quien está esperando en ese momento: la tablet recibe una clave opaca de cada
  invitado, no su MAC, y el servidor comprueba que sigue esperando antes de autorizarlo.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from datetime import datetime, timezone

import httpx

from . import config

log = logging.getLogger("panel.unifi")

CACHE_S = 8
TIMEOUT = httpx.Timeout(8.0, connect=4.0)


def cfg() -> dict:
    u = (config.load().get("wifi_invitados") or {}).get("unifi")
    u = u if isinstance(u, dict) else {}
    return {"url": str(u.get("url") or "").rstrip("/"), "sitio": str(u.get("sitio") or "default"),
            "minutos": int(u.get("minutos") or 24 * 60), "verificar_tls": bool(u.get("verificar_tls", False)),
            # Las consolas UniFi OS (UDM, Cloud Key Gen2…) sirven Network bajo /proxy/network; un controlador suelto, no
            "ruta": str(u.get("ruta", "/proxy/network")).rstrip("/"),
            "ssid": str((config.load().get("wifi_invitados") or {}).get("ssid") or "")}


def api_key() -> str | None:
    return os.environ.get("UNIFI_API_KEY") or None


def configured() -> bool:
    return bool(cfg()["url"] and api_key())


def _key(raw: str) -> str:
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def _when(value) -> str | None:
    """connectedAt (ISO) de la API oficial o assoc_time (segundos) de la clásica → ISO."""
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")
    return str(value) if value else None


class Unsupported(Exception):
    """La API oficial de esta consola no dice qué clientes son invitados: se usa la clásica."""


class UniFi:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, demo: bool = False):
        self.transport = transport
        self.demo = demo
        self._client: httpx.AsyncClient | None = None
        self._client_key: tuple | None = None
        self.site_id: str | None = None
        self.mode: str | None = None          # «oficial» o «clasica»
        self.error: str | None = None
        self.cached: tuple[float, list[dict]] | None = None
        self.raw: dict[str, dict] = {}        # clave opaca → {"id"/"mac", …} de cada invitado esperando
        self.authorized: list[dict] = []      # los últimos que se han dejado entrar (para /api/salud)
        self.demo_waiting = [{"id": "demo1", "nombre": "iPhone de Ana", "desde": None}] if demo else []

    def client(self) -> httpx.AsyncClient:
        c = cfg()
        key = (c["url"], c["verificar_tls"], api_key())
        if self._client is None or self._client_key != key:
            self._client = httpx.AsyncClient(base_url=c["url"] + c["ruta"], verify=c["verificar_tls"], timeout=TIMEOUT,
                                             headers={"X-API-KEY": api_key() or "", "Accept": "application/json"},
                                             transport=self.transport)
            self._client_key, self.site_id, self.mode = key, None, None
        return self._client

    # ---------- API oficial ----------

    async def _site(self) -> str:
        if self.site_id:
            return self.site_id
        r = await self.client().get("/integration/v1/sites", params={"limit": 50})
        r.raise_for_status()
        sites = r.json().get("data") or []
        want = cfg()["sitio"].lower()
        site = next((s for s in sites if str(s.get("internalReference", "")).lower() == want
                     or str(s.get("name", "")).lower() == want), sites[0] if len(sites) == 1 else None)
        if not site:
            raise RuntimeError(f"No hay sitio «{cfg()['sitio']}» en UniFi")
        self.site_id = site["id"]
        return self.site_id

    async def _waiting_official(self) -> list[dict]:
        site = await self._site()
        r = await self.client().get(f"/integration/v1/sites/{site}/clients", params={"limit": 200})
        r.raise_for_status()
        clients = r.json().get("data") or []
        if clients and not any(isinstance(c.get("access"), dict) for c in clients):
            raise Unsupported()
        out = []
        for c in clients:
            acc = c.get("access") or {}
            if str(acc.get("type", "")).upper() == "GUEST" and not acc.get("authorized", False) and c.get("id"):
                out.append({"raw": {"id": c["id"]}, "nombre": c.get("name") or c.get("hostname"),
                            "desde": _when(c.get("connectedAt"))})
        return out

    # ---------- API clásica ----------

    async def _waiting_classic(self) -> list[dict]:
        r = await self.client().get(f"/api/s/{cfg()['sitio']}/stat/sta")
        r.raise_for_status()
        ssid = cfg()["ssid"]
        out = []
        for c in r.json().get("data") or []:
            if c.get("is_guest") and not c.get("authorized") and c.get("mac") and (not ssid or c.get("essid") in (None, ssid)):
                name = c.get("name") or c.get("hostname") or (f"Móvil {c['oui']}" if c.get("oui") else None)
                out.append({"raw": {"mac": c["mac"]}, "nombre": name, "desde": _when(c.get("assoc_time") or c.get("first_seen"))})
        return out

    # ---------- Para la tablet ----------

    async def waiting(self, force: bool = False) -> list[dict]:
        """Los invitados que esperan en el portal: [{id (opaca), nombre, desde}]."""
        if self.demo:
            return [dict(x) for x in self.demo_waiting]
        if not force and self.cached and time.monotonic() - self.cached[0] < CACHE_S:
            return self.cached[1]
        try:
            if self.mode != "clasica":
                try:
                    found = await self._waiting_official()
                    self.mode = "oficial"
                except (Unsupported, httpx.HTTPStatusError) as e:
                    if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403):
                        raise
                    log.info("UniFi: la API oficial no sirve para esto (%s); se usa la clásica", e or "sin datos de invitado")
                    self.mode = "clasica"
                    found = await self._waiting_classic()
            else:
                found = await self._waiting_classic()
            self.error = None
        except Exception as e:  # noqa: BLE001 — la consola no contesta: la tablet sigue sin el botón
            self.error = _describe(e)
            self.cached = (time.monotonic(), [])
            return []
        self.raw = {_key(next(iter(x["raw"].values()))): x["raw"] for x in found}
        public = [{"id": _key(next(iter(x["raw"].values()))), "nombre": x["nombre"] or "Móvil sin nombre", "desde": x["desde"]}
                  for x in found]
        self.cached = (time.monotonic(), public)
        return public

    async def authorize(self, guest_id: str) -> None:
        """Deja entrar a un invitado que sigue esperando (KeyError si ya no está)."""
        if self.demo:
            guest = next((x for x in self.demo_waiting if x["id"] == guest_id), None)
            if not guest:
                raise KeyError(guest_id)
            self.demo_waiting.remove(guest)
            return
        await self.waiting(force=True)
        raw = self.raw.get(guest_id)
        if raw is None:
            raise KeyError(guest_id)
        minutes = cfg()["minutos"]
        if "id" in raw:
            r = await self.client().post(f"/integration/v1/sites/{await self._site()}/clients/{raw['id']}/actions",
                                         json={"action": "AUTHORIZE_GUEST_ACCESS", "timeLimitMinutes": minutes})
        else:
            r = await self.client().post(f"/api/s/{cfg()['sitio']}/cmd/stamgr",
                                         json={"cmd": "authorize-guest", "mac": raw["mac"], "minutes": minutes})
        r.raise_for_status()
        self.cached = None
        self.authorized = ([{"t": datetime.now(timezone.utc).isoformat(timespec="seconds")}] + self.authorized)[:10]

    def status(self) -> dict:
        return {"configurado": configured() or self.demo, "url": cfg()["url"] or None, "modo": self.mode,
                "error": self.error, "esperando": len(self.cached[1]) if self.cached else None,
                "autorizados": self.authorized}


def _describe(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403):
            return f"la consola rechaza la clave de API (UNIFI_API_KEY): {code}"
        return f"la consola contesta {code} en {e.request.url.path}"
    if isinstance(e, httpx.ConnectError):
        return "no se llega a la consola (wifi_invitados.unifi.url)"
    return str(e) or e.__class__.__name__
