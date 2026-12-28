"""Tickets de DÍA con la cuenta del usuario (docs/TICKETS.md): DIA_USUARIO y DIA_CLAVE en Portainer.

DÍA no manda los tickets por correo ni tiene una API pública; están en «Mi cuenta» de su web. Una vez al día el
servidor pide lo mismo que esa página: la lista (fecha, tienda, total) y el detalle de los tickets nuevos, y con eso
hace un PDF, porque la web no da uno. Es una vía no oficial: si DÍA cambia su web, deja de funcionar y el panel lo dice.

- Se identifica como lo que es (User-Agent del panel). La web lleva protección contra programas: si DÍA dice que no,
  se acepta. No se imita a un navegador ni se resuelven sus comprobaciones.
- Una sola entrada con usuario y clave al día, también tras reiniciar, para no bloquear la cuenta. Entre medias se
  usa la sesión guardada en /data/dia.json (las cookies, nunca la clave).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from . import config

BASE = "https://www.dia.es/api/v3/eservice-back"
HEADERS = {"User-Agent": "panel-cocina/1.0", "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "dia.json"
EVERY_S = 24 * 3600
PAGE = 6                # como su web
MAX_PAGES = 60
DIAS_ATRAS = 365
PAUSE_S = 1.0           # entre peticiones
LOG = logging.getLogger("panel.dia")


def credentials() -> tuple[str, str] | None:
    user, password = (os.environ.get("DIA_USUARIO") or "").strip(), os.environ.get("DIA_CLAVE") or ""
    return (user, password) if user and password else None


class Refused(Exception):
    """DÍA no deja entrar o no contesta lo esperado; el texto se enseña en Avisos."""


def sent_to(r: httpx.Response) -> str | None:
    """A qué página manda DÍA en vez de contestar («/login» sin sesión). Al ser una petición de programa
    (X-Requested-With) no usa un 302 sino un código propio, el 222, con la dirección en el cuerpo."""
    if r.status_code == 401:
        return "/login"
    if r.is_redirect:
        where = r.headers.get("location", "")
    elif r.status_code == 222:
        try:
            where = str(_dict(r.json()).get("location") or "")
        except ValueError:
            where = ""
    else:
        return None
    return httpx.URL(where).path[:60] or "/"  # solo la ruta: el resto puede llevar datos


# ---------- El PDF ----------

def _num(value) -> float | None:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def eur(value) -> str:
    v = _num(value)
    return "" if v is None else f"{v:,.2f} €".replace(",", "_").replace(".", ",").replace("_", ".")


def _dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def _dicts(x) -> list[dict]:
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


COLS = 44


def _pair(left: str, right: str) -> str:
    room = COLS - len(right) - 1
    return f"{left[:room]:<{room}} {right}"


def lines(ticket: dict, detail: dict | None) -> list[str]:
    """El ticket en renglones de 44 caracteres: tienda, fecha, productos, descuentos, total y forma de pago."""
    d = _dict(detail)
    out = ["DÍA", ticket["tienda"][:COLS], ticket["fecha"].strftime("%d/%m/%Y %H:%M"), ticket["codigo"][:COLS], ""]
    if ticket["devolucion"]:
        out += ["DEVOLUCIÓN", ""]
    for block in [_dict(d.get("corporate")), *_dicts(d.get("concessions"))]:
        for item in _dicts(block.get("items")):
            if item.get("cancel"):
                continue
            weight = item.get("variable_weight")
            count = f"{item.get('weight')} kg".replace(".", ",") if weight else f"{item.get('quantity') or 1}"
            out.append(_pair(f"{count} {item.get('name') or ''}", eur(item.get("amount"))))
            if weight or (_num(item.get("quantity")) or 1) > 1:
                out.append(f"    a {eur(item.get('price_per_unit'))}{'/kg' if weight else ''}")
            out += [_pair(f"    {x['description']}", eur(x["amount"])) for x in _dicts(item.get("discounts"))
                    if x.get("description") and x.get("amount")]
    if detail is None:
        out.append("DÍA no ha dado el detalle de esta compra.")
    out += ["", _pair("TOTAL A PAGAR", eur(ticket["total"]) or "sin importe")]
    out += [_pair(str(p["payment_method"]).capitalize(), eur(p["amount"]))
            for p in _dicts(_dict(d.get("payment")).get("payment_methods")) if p.get("payment_method") and p.get("amount")]
    return out + ["", "Hecho por el panel con los datos de tu cuenta", "de DÍA. No es la factura."]


def make_pdf(rows: list[str]) -> bytes:
    """Un PDF de una página con esos renglones en Courier (una fuente que todo visor trae): sin más dependencias."""
    size, leading, margin = 10, 14, 20
    width, height = round(COLS * size * 0.6 + 2 * margin) + 10, len(rows) * leading + 2 * margin
    esc = lambda s: re.sub(rb"([\\()])", rb"\\\1", re.sub(r"[\x00-\x1f]", " ", s).encode("cp1252", "replace"))  # noqa: E731
    text = b"".join(b"(" + esc(r) + b") Tj T*\n" for r in rows)
    stream = b"BT /F1 %d Tf %d TL %d %d Td\n%sET" % (size, leading, margin, height - margin - size, text)
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>" % (width, height),
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
            b"<</Type/Font/Subtype/Type1/BaseFont/Courier-Bold/Encoding/WinAnsiEncoding>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref


# ---------- La cuenta ----------

def read_ticket(raw: dict) -> dict | None:
    """Una compra de la lista de DÍA. None si no trae ni fecha ni con qué distinguirla."""
    params = _dict(raw.get("detail_params"))
    code = str(raw.get("ticket_unique_code") or "") or "-".join(
        str(params[k]) for k in ("country", "business", "store", "pos", "ticket", "begin") if params.get(k) is not None)
    try:
        when = datetime.fromisoformat(str(raw.get("submitted_date")).replace("Z", "+00:00"))
    except ValueError:
        return None
    if not code:
        return None
    if when.tzinfo:
        when = when.astimezone(config.zone()).replace(tzinfo=None)
    total, back = _num(raw.get("total_amount")), bool(raw.get("return"))
    return {"codigo": code, "fecha": when, "total": -abs(total) if back and total is not None else total, "devolucion": back,
            "tienda": "Compra online" if raw.get("online") else str(_dict(raw.get("store_info")).get("address") or ""),
            "params": params}


class Dia:
    def __init__(self, store, path: Path | None = None, transport=None, pause: float = PAUSE_S):
        self.store, self.path, self.pause = store, path or DATA_PATH, pause
        # Sin seguir redirecciones: sin sesión, la API manda a la página de entrada (sent_to)
        self.client = httpx.AsyncClient(headers=HEADERS, timeout=30, follow_redirects=False, transport=transport)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.data: dict = data if isinstance(data, dict) else {}
        for name, value in _dict(self.data.get("cookies")).items():
            self.client.cookies.set(name, value, domain="www.dia.es")

    @property
    def error(self) -> str | None:
        return self.data.get("error")

    def configured(self) -> bool:
        return credentials() is not None

    def status(self) -> dict:
        return {"configurado": self.configured(), "error": self.error, "actualizado": self.data.get("actualizado")}

    def _save(self) -> None:
        self.data["cookies"] = {c.name: c.value for c in self.client.cookies.jar}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".dia-")  # mkstemp: solo lo lee el panel
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def _mark(self) -> str:
        """Una huella de usuario y clave, para saber si se han cambiado sin guardar la clave."""
        salt = self.data.setdefault("sal", secrets.token_hex(16))
        return hashlib.scrypt("\n".join(credentials() or ("", "")).encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()

    async def _login(self) -> None:
        mark = await asyncio.to_thread(self._mark)
        last = self.data.get("entrada") or 0
        if self.data.get("huella") == mark and time.time() - last < EVERY_S - 600:
            raise Refused(self.error or "DÍA ha cerrado la sesión; el panel vuelve a entrar mañana")
        self.data.update(entrada=time.time(), huella=mark)
        self._save()  # antes de probar: un reinicio a medias no debe repetirlo
        user, password = credentials()  # type: ignore[misc]
        self.client.cookies.clear()
        r = await self.client.post(f"{BASE}/login", json={"email": user, "password": password})
        if r.status_code in (400, 401, 404, 412, 422):
            raise Refused("DÍA no acepta el usuario o la clave. Revisa DIA_USUARIO y DIA_CLAVE en Portainer")
        if r.status_code in (403, 429):
            raise Refused("DÍA no deja entrar a un programa con tu cuenta")
        if not r.is_success:
            raise Refused(f"DÍA responde {r.status_code} al entrar")

    async def _get(self, path: str, params: dict) -> httpx.Response:
        if self.pause:
            await asyncio.sleep(self.pause)
        return await self.client.get(BASE + path, params=params)

    async def _page(self, offset: int, may_login: bool) -> dict:
        r = await self._get("/customer/current/tickets", {"offset": offset, "page_size": PAGE})
        if sent_to(r) and may_login:
            await self._login()
            r = await self._get("/customer/current/tickets", {"offset": offset, "page_size": PAGE})
        if r.status_code in (403, 429):
            raise Refused("DÍA no deja leer los tickets a un programa")
        if sent_to(r):
            raise Refused(f"DÍA no enseña los tickets y manda a su página «{sent_to(r)}»")
        try:
            data = r.json() if r.is_success else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("tickets"), list):
            raise Refused(f"La web de DÍA ha cambiado o falla (responde {r.status_code})")
        return data

    async def read(self) -> int:
        """Guarda las compras nuevas del último año, de la más nueva a la más vieja. Devuelve cuántas."""
        if self.data.get("al_dia") and not self.store.items:  # se ha perdido la lista: todo otra vez
            self.data["al_dia"] = False
        since = datetime.now(config.zone()).replace(tzinfo=None) - timedelta(days=DIAS_ATRAS)
        new, offset, seen, whole = 0, 0, set(), True
        for n in range(MAX_PAGES):
            page = await self._page(offset, may_login=n == 0)
            raw = _dicts(page["tickets"])
            got = [t for t in map(read_ticket, raw) if t]
            if raw and not got:
                raise Refused("La web de DÍA ha cambiado: no se entienden sus tickets")
            fresh = [t for t in got if t["codigo"] not in seen]
            seen |= {t["codigo"] for t in fresh}
            pending = [t for t in fresh if t["fecha"] >= since and not self.store.complete("dia", t["codigo"])]
            for t in pending:
                detail = await self._detail(t)
                whole = whole and detail is not None
                pdf = make_pdf(lines(t, detail))
                new += self.store.put("dia", t["codigo"], t["fecha"], t["total"], pdf, detail is not None)
            offset += len(raw)
            old = not any(t["fecha"] >= since for t in fresh)  # todo de hace más de un año, o una página repetida
            # En lo ya guardado solo se para si la última vez se llegó al final: si se cortó a medias, faltan los viejos
            if old or len(raw) < PAGE or (not pending and self.data.get("al_dia")):
                break
        self.data["al_dia"] = whole
        return new

    async def _detail(self, ticket: dict) -> dict | None:
        p = ticket["params"]
        if p.get("ticket") is None:
            return None
        r = await self._get(f"/customer/current/tickets/{int(p['ticket'])}",
                            {k: p[k] for k in ("begin", "business", "country", "pos", "store") if k in p})
        try:
            data = r.json() if r.status_code == 200 else None
        except ValueError:
            data = None
        # Sin productos no hay detalle que valga: se guarda el total y se vuelve a pedir otro día
        return data if isinstance(data, dict) and ("corporate" in data or "concessions" in data) else None

    async def refresh(self) -> None:
        try:
            new = await self.read()
            self.data.update(error=None, actualizado=time.time())
            LOG.info("DÍA: %s tickets nuevos", new)
        except Refused as e:
            self.data["error"] = str(e)
        except httpx.HTTPError as e:
            self.data["error"] = f"La web de DÍA no responde ({e.__class__.__name__})"
        except Exception as e:  # noqa: BLE001 — que un dato raro no pare la tarea para siempre
            self.data["error"] = f"No se pueden leer los tickets de DÍA ({e.__class__.__name__})"
        self.data["intento"] = time.time()
        if self.error:
            LOG.warning("DÍA: %s", self.error)
        try:
            self._save()
        except OSError as e:
            LOG.warning("DÍA: no se puede guardar la sesión: %s", e)

    async def run(self) -> None:
        while True:
            # Tras un reinicio se espera a que se cumpla el día, salvo que se hayan cambiado el usuario o la clave
            wait = (self.data.get("intento") or 0) + EVERY_S - time.time()
            if wait <= 0 or self.data.get("huella") != await asyncio.to_thread(self._mark):
                await self.refresh()
                wait = EVERY_S
            await asyncio.sleep(max(60, wait))
