"""Tickets del súper (vista Tickets, docs/TICKETS.md): los PDF, para verlos en la tablet, y lo gastado cada mes.

- Mercadona manda el ticket por correo: el servidor abre el buzón por IMAP cada media hora (TICKETS_IMAP_SERVIDOR,
  TICKETS_IMAP_USUARIO y TICKETS_IMAP_CLAVE en Portainer), busca los correos de Mercadona y se queda con el PDF. El
  buzón se abre en solo lectura: no marca como leído, no mueve y no borra nada.
- DÍA no lo manda y su web rechaza a los programas (docs/TICKETS.md): su PDF se comparte desde su app a una carpeta del
  iPhone, y un Atajo envía la carpeta al panel (`POST /api/tickets`, cabecera X-Panel-Token). Ese PDF es una imagen sin
  texto: se lee con Tesseract, y el total solo vale si sale al menos dos veces en el ticket.

De cada PDF se leen la fecha, el número y el total. Si no se encuentra el total, el ticket se guarda igual y se dice
«sin importe»: nunca se inventa. Los PDF viven en /data/tickets y no se borran. El WebView de Android no sabe enseñar
un PDF dentro de la página, así que el servidor lo convierte en imagen.
"""
from __future__ import annotations

import asyncio
import email
import email.policy
import hashlib
import imaplib
import io
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import pypdfium2
from PIL import Image

from . import compra, config

DATA_PATH = Path(os.environ.get("PANEL_DATA", "/data")) / "tickets.json"
EVERY_S = 30 * 60
LECTURA = 3  # súbelo si cambia lo que se saca de un ticket: al arrancar se releen los guardados
MAX_PDF = 10 * 1024 * 1024
MAX_MESSAGE = 20 * 1024 * 1024
MESES_ATRAS = 12           # hasta dónde mira en el buzón, también la primera vez
MESES_RESUMEN = 12
LOG = logging.getLogger("panel.tickets")

SUPERS = {
    "mercadona": {"nombre": "Mercadona", "color": "#2E9E5B", "texto": re.compile(r"MERCADONA|A-?46103834", re.I)},
    "dia": {"nombre": "DÍA", "color": "#D9483B",
            "texto": re.compile(r"\bDIA RETAIL\b|DISTRIBUIDORA INTERNACIONAL DE ALIMENTACI[OÓ]N|A-?28164754|vendidos por D[ií]a\b"
                                r"|\bREF\.\s*DIA\b", re.I)},
}
_AMOUNT = r"(-?\d{1,3}(?:\.\d{3})+,\d{2}|-?\d+[.,]\d{2})(?!\d)"
# De la más segura a la menos. «TOTAL» a secas no vale: en Mercadona es también la suma de las bases del IVA
_TOTALS = [re.compile(p + r"[\s:._…]*" + _AMOUNT, re.I) for p in (
    r"\bTOTAL\s*\(\s*(?:€|EUR)\s*\)", r"\bTOTAL\s+A\s+PAGAR(?:\s*\(?(?:€|EUR)\)?)?", r"\bTOTAL\s+COMPRA",
    r"\bIMPORTE\s+TOTAL", r"\bTARJETA\s+BANCARIA")]
_DATE = re.compile(r"\b(\d{2})[/-](\d{2})[/-](\d{4}|\d{2})\b(?:\D{0,12}?(\d{1,2}):(\d{2}))?")
_DIA_ID = re.compile(r"\bES-\d{5}-\d{2}-\d{8}-\d{8}-\d{6}\b")  # el número único de DÍA
_NUMBER = re.compile(r"FACTURA\s+SIMPLIFICADA\s*:?\s*(?:N[º°o.*?]*\s*)?([A-Z0-9][A-Z0-9/-]*\d[A-Z0-9/-]*)", re.I)
_LEADER = re.compile(rb"(?:\x00{1,7}\xff{1,9}){12,}")
_pdfium = threading.Lock()  # PDFium no admite dos hilos a la vez


def cfg() -> dict:
    return config.load().get("tickets") or {}


def mailbox() -> tuple[str, str, str] | None:
    got = tuple((os.environ.get(f"TICKETS_IMAP_{k}") or "").strip() for k in ("SERVIDOR", "USUARIO", "CLAVE"))
    return got if all(got) else None  # type: ignore[return-value]


# ---------- Lectura del PDF ----------

def pdf_text(data: bytes) -> str:
    """El texto del PDF. ValueError si no es un PDF que se pueda abrir."""
    if len(data) > MAX_PDF:
        raise ValueError("El PDF pesa demasiado")
    with _pdfium:
        try:
            doc = pypdfium2.PdfDocument(data)
        except pypdfium2.PdfiumError as e:
            raise ValueError("No es un PDF válido") from e
        try:
            return "\n".join(doc[i].get_textpage().get_text_bounded() for i in range(min(len(doc), 10)))
        finally:
            doc.close()


def pdf_page(data: bytes, number: int, tallest: int = 6000) -> tuple[bytes, int]:
    """La página `number` (desde 0) como PNG y cuántas hay. IndexError si no existe."""
    with _pdfium:
        doc = pypdfium2.PdfDocument(data)
        try:
            if not 0 <= number < len(doc):
                raise IndexError(number)
            page = doc[number]
            w, h = page.get_size()
            out = io.BytesIO()
            page.render(scale=min(4.0, 1100 / w, tallest / h), grayscale=True).to_pil().convert("L").save(out, "PNG")
            return out.getvalue(), len(doc)
        finally:
            doc.close()


def _amount(text: str) -> float:
    return round(float(text.replace(".", "").replace(",", ".") if "," in text else text), 2)


def _no_leaders(png: bytes) -> bytes:
    """Borra las líneas de puntos entre un concepto y su importe: Tesseract las lee como letras y estropea la cifra."""
    img = Image.open(io.BytesIO(png)).convert("L")
    w, h = img.size
    ink = img.point(lambda v: 0 if v < 170 else 255).tobytes()
    for y in range(8, h - 10):
        for run in _LEADER.finditer(ink, y * w, (y + 1) * w):
            dots = [(m.start(), m.end()) for m in re.finditer(rb"\x00+", run.group())]
            first = 0
            for i in range(1, len(dots) + 1):
                # Una línea de puntos: todos iguales, a la misma distancia y sin nada encima ni debajo. Un texto, no
                if i < len(dots) and all(abs((dots[i][k] - dots[i - 1][k]) - (dots[first + 1][k] - dots[first][k])) <= 1 for k in (0, 1)):
                    continue
                a, b = run.start() - y * w + dots[first][0], run.start() - y * w + dots[i - 1][1]
                if i - first >= 12 and all(b"\x00" not in ink[v * w + a:v * w + b] for v in (*range(y - 8, y - 3), *range(y + 4, y + 9))):
                    img.paste(255, (a, y - 2, b, y + 3))
                first = i
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def ocr(data: bytes) -> str:
    """El texto de un PDF que es una imagen (el de la app de DÍA), con Tesseract. «» si no se puede."""
    out = []
    try:
        for n in range(3):
            png, pages = pdf_page(data, n, tallest=20000)
            r = subprocess.run(["tesseract", "-", "-", "-l", "spa", "--psm", "6"], input=_no_leaders(png), capture_output=True, timeout=60,
                               check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
            out.append(r.stdout.decode("utf-8", "replace"))
            if n + 1 >= pages:
                break
    except (OSError, subprocess.SubprocessError) as e:
        LOG.warning("No se puede leer la imagen de un ticket: %s", e.__class__.__name__)
    return "\n".join(out)


def read(data: bytes) -> dict:
    """Los datos de un ticket en PDF, tenga texto o sea una imagen."""
    text = pdf_text(data)
    if text.strip():
        info = parse(text)
    else:
        text = ocr(data)
        info = parse(text)
        info["total"] = _checked_total(text, info["total"])
    info["productos"], info["cuadra"] = compra.products(text, info["super"]) if info["super"] else ([], False)
    return info


def _checked_total(text: str, total: float | None) -> float | None:
    """Lo pagado: el total menos el monedero de DÍA. Al leer una imagen puede bailar una cifra: el total ha de salir dos veces, o cuadrar con las cuentas del ticket
    (lo que costaba sin promociones menos los descuentos, o la suma de las formas de pago). Si no, None."""
    def between(start: str, end: str) -> list[float]:
        part = re.search(start + r"(.*?)" + end, text, re.I | re.S)
        return [abs(_amount(a)) for a in re.findall(_AMOUNT, part.group(1))] if part else []
    full = between(r"\bsin\s+promociones", r"\btotal\s+a\s+pagar")
    paid = round(sum(between(r"\bforma\s+de\s+pago", r"\bproductos\s+vendidos")), 2) or None
    ways = [total, round(full[0] - sum(full[1:]), 2) if full else None, paid]
    if total is None or [_amount(a) for a in re.findall(_AMOUNT, text)].count(total) < 2:
        total = next((v for v in ways if v is not None and ways.count(v) >= 2), None)
    if total is None or not re.search(r"\bmonedero\b", text, re.I):
        return total
    # Con monedero, las formas de pago tienen que sumar el total: así se sabe que su importe está bien leído
    wallet = [_amount(a) for a in re.findall(r"\bmonedero\b[^\n]*?" + _AMOUNT, text, re.I)]
    return round(total - sum(wallet), 2) if wallet and paid == total else None


def parse(text: str) -> dict:
    """{"super", "fecha", "numero", "total"}; None en lo que no se encuentre."""
    total = next((_amount(m.group(1)) for m in (p.search(text) for p in _TOTALS) if m), None)
    when = None
    for d, m, y, hh, mm in _DATE.findall(text):
        try:
            when = datetime(int(y) if len(y) == 4 else 2000 + int(y), int(m), int(d), int(hh or 0), int(mm or 0))
            break
        except ValueError:
            continue
    unique, number = _DIA_ID.search(text), _NUMBER.search(text)
    return {"super": next((k for k, s in SUPERS.items() if s["texto"].search(text)), None),
            "fecha": when.isoformat(timespec="minutes") if when else None,
            "numero": unique.group(0) if unique else number.group(1) if number else None, "total": total}


# ---------- Guardado ----------

class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_PATH
        self.dir = self.path.with_suffix("")  # /data/tickets
        self.lock = threading.Lock()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            # Los PDF siguen en su carpeta y el correo se vuelve a leer: se empieza de cero
            LOG.warning("tickets.json no se puede leer: se vuelve a crear")
            data = {}
        data = data if isinstance(data, dict) else {}
        self.items: list[dict] = [t for t in data.get("tickets") or [] if isinstance(t, dict) and t.get("id")]
        self.mail: dict = data.get("correo") if isinstance(data.get("correo"), dict) else {}
        # Las categorías elegidas a mano en «La compra» (app/compra.py): producto → categoría
        self.categories: dict[str, str] = data.get("categorias") if isinstance(data.get("categorias"), dict) else {}
        # Lo quitado a mano de «Os puede faltar»: clave del producto → su última compra (vale hasta que se compre otra vez)
        self.skipped: dict[str, str] = data.get("saltados") if isinstance(data.get("saltados"), dict) else {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".tickets-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"tickets": self.items, "correo": self.mail, "categorias": self.categories, "saltados": self.skipped}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add(self, data: bytes, received: datetime | None = None, market: str | None = None) -> tuple[dict, bool]:
        """Guarda un PDF. Devuelve el ticket y si es nuevo; ValueError si no es un ticket de un súper conocido."""
        ticket_id = hashlib.sha256(data).hexdigest()[:16]
        have = next((t for t in self.items if t["id"] == ticket_id), None)
        if have:  # el Atajo manda la carpeta entera cada vez: sin volver a leerlo
            return have, False
        info = read(data)
        market = market or info["super"]
        if market not in SUPERS:
            raise ValueError("No se reconoce de qué súper es")
        with self.lock:
            for t in self.items:
                if t["id"] == ticket_id or (info["numero"] and (t["super"], t.get("numero")) == (market, info["numero"])):
                    return t, False
            when = info["fecha"] or (received or datetime.now(config.zone()).replace(tzinfo=None)).isoformat(timespec="minutes")
            ticket = {"id": ticket_id, **info, "super": market, "fecha": when, "lectura": LECTURA}
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / f"{ticket_id}.pdf").write_bytes(data)
            self.items.append(ticket)
            self.save()
        return ticket, True

    def retry(self) -> int:
        """Vuelve a leer los que quedaron «sin importe» y los leídos con otra versión. Devuelve cuántos cambian."""
        changed = 0
        for t in [t for t in self.items if t["total"] is None or t.get("lectura") != LECTURA]:
            try:
                info = read(self.pdf(t["id"]))
            except (KeyError, ValueError):
                continue
            if not info["super"]:  # no se ha podido leer ahora: se queda como estaba
                continue
            with self.lock:
                changed += t["total"] != info["total"]
                t.update(total=info["total"], productos=info["productos"], cuadra=info["cuadra"], lectura=LECTURA)
                self.save()
        return changed

    def set_category(self, name: str, to: str | None) -> None:
        with self.lock:
            self.categories = compra.choose(self.items, self.categories, name, to)
            self.save()

    def skip(self, key: str, last: str) -> None:
        """Deja de avisar de que falta un producto hasta que se vuelva a comprar."""
        with self.lock:
            self.skipped[key] = last
            self.save()

    def pdf(self, ticket_id: str) -> bytes:
        if not any(t["id"] == ticket_id for t in self.items):  # solo los de la lista: nunca una ruta cualquiera
            raise KeyError(ticket_id)
        try:
            return (self.dir / f"{ticket_id}.pdf").read_bytes()
        except OSError as e:
            raise KeyError(ticket_id) from e


def _months(today: date) -> list[str]:
    n = today.year * 12 + today.month - 1
    return [f"{i // 12}-{i % 12 + 1:02d}" for i in range(n - MESES_RESUMEN + 1, n + 1)]


def summary(items: list[dict], today: date) -> list[dict]:
    """Los últimos 12 meses, del más viejo al actual: por súper, lo gastado, cuántos tickets y cuántos sin importe."""
    out = {m: {k: {"total": 0.0, "tickets": 0, "sin_importe": 0} for k in SUPERS} for m in _months(today)}
    for t in items:
        cell = (out.get(t["fecha"][:7]) or {}).get(t["super"])
        if cell is None:
            continue
        cell["tickets"] += 1
        if t["total"] is None:
            cell["sin_importe"] += 1
        else:
            cell["total"] = round(cell["total"] + t["total"], 2)
    return [{"mes": m, "por": por, "total": round(sum(c["total"] for c in por.values()), 2)} for m, por in out.items()]


# ---------- Correo ----------

def pdfs_of(raw: bytes) -> tuple[list[bytes], datetime | None]:
    """Los PDF adjuntos de un correo y su fecha, en hora local."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    out = []
    for part in msg.walk():
        name = (part.get_filename() or "").lower()
        if part.get_content_type() == "application/pdf" or name.endswith(".pdf"):
            data = part.get_payload(decode=True)
            if data:
                out.append(data)
    try:
        when = parsedate_to_datetime(str(msg["Date"])).astimezone(config.zone()).replace(tzinfo=None)
    except (TypeError, ValueError):
        when = None
    return out, when


def _quote(text: str) -> str:
    return '"' + re.sub(r'[\r\n]', "", text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _senders() -> list[str]:
    got = cfg().get("remitentes") or ["mercadona"]
    return [str(s) for s in ([got] if isinstance(got, str) else got)]


class Tickets:
    def __init__(self, store: Store | None = None, connect=None):
        self.store = store or Store()
        self.store.path.with_name("dia.json").unlink(missing_ok=True)  # la sesión que guardaba la antigua conexión con dia.es
        self.connect = connect or (lambda host: imaplib.IMAP4_SSL(host, timeout=30))
        self.error: str | None = None
        self.updated: float | None = None

    def configured(self) -> bool:
        return mailbox() is not None

    def read_mail(self) -> int:
        """Busca tickets nuevos en el buzón (bloquea: va en un hilo). Devuelve cuántos ha guardado."""
        host, user, password = mailbox()  # type: ignore[misc]
        box = self.connect(host)
        new = 0
        try:
            box.login(user, password)
            folder = str(cfg().get("carpeta") or "INBOX")
            ok, got = box.select(_quote(folder), readonly=True)
            if ok != "OK":
                raise RuntimeError(f"No existe la carpeta «{folder}» en el buzón")
            validity = str((box.response("UIDVALIDITY")[1] or [b""])[0] or b"")
            mail = self.store.mail
            # Si cambia la carpeta o su numeración, los números guardados ya no valen: se mira todo otra vez
            same = mail.get("carpeta") == folder and mail.get("validez") == validity
            seen = set(mail.get("vistos") or []) if same else set()
            unknown = mail.get("no_reconocidos", 0) if same else 0
            since = datetime.now(config.zone()).date() - timedelta(days=31 * MESES_ATRAS)
            since_imap = f"{since.day:02d}-{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[since.month - 1]}-{since.year}"
            found: set[str] = set()
            for sender in _senders():
                ok, got = box.uid("SEARCH", "FROM", _quote(sender), "SINCE", since_imap)
                if ok != "OK":
                    raise RuntimeError("El buzón no deja buscar")
                found |= {u.decode() for u in (got[0] or b"").split()}
            for uid in sorted(found - seen, key=int):
                raw = self._message(box, uid)
                if raw:
                    pdfs, when = pdfs_of(raw)
                    for data in pdfs:
                        try:
                            new += self.store.add(data, when)[1]
                        except ValueError as e:
                            unknown += 1
                            LOG.warning("Un PDF del correo no se guarda: %s", e)
                seen.add(uid)
            self.store.mail = {"carpeta": folder, "validez": validity, "vistos": sorted(seen & found, key=int),
                               "no_reconocidos": unknown}
            with self.store.lock:
                self.store.save()
        finally:
            try:
                box.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
        return new

    @staticmethod
    def _message(box, uid: str) -> bytes | None:
        # PEEK: sin él, el correo quedaría como leído. Primero el tamaño, para no bajar algo enorme
        ok, got = box.uid("FETCH", uid, "(RFC822.SIZE)")
        size = re.search(rb"RFC822\.SIZE (\d+)", b" ".join(g if isinstance(g, bytes) else g[0] for g in got or [] if g))
        if ok != "OK" or (size and int(size.group(1)) > MAX_MESSAGE):
            return None
        ok, got = box.uid("FETCH", uid, "(BODY.PEEK[])")
        return next((g[1] for g in got or [] if isinstance(g, tuple)), None) if ok == "OK" else None

    async def refresh(self) -> None:
        try:
            new = await asyncio.to_thread(self.read_mail)
            self.error, self.updated = None, time.time()
            if new:
                LOG.info("%s tickets nuevos del correo", new)
        except imaplib.IMAP4.error as e:
            # El mensaje del servidor, sin nuestra clave: imaplib no la incluye
            self.error = f"El buzón rechaza la conexión: {str(e)[:150]}"
        except Exception as e:  # noqa: BLE001 — que un fallo raro no pare la tarea para siempre
            self.error = f"No se puede leer el correo: {e or e.__class__.__name__}"
        if self.error:
            LOG.warning("Tickets: %s", self.error)

    async def run(self) -> None:
        while True:
            await self.refresh()
            await asyncio.sleep(EVERY_S)

    def status(self) -> dict:
        return {"configurado": self.configured(), "error": self.error, "actualizado": self.updated,
                "tickets": len(self.store.items), "sin_importe": sum(t["total"] is None for t in self.store.items),
                "no_reconocidos": self.store.mail.get("no_reconocidos", 0)}

    def view(self, today: date) -> dict:
        return {**self.status(),
                "supers": [{"id": k, "nombre": s["nombre"], "color": s["color"]} for k, s in SUPERS.items()],
                "meses": summary(self.store.items, today), "anos": compra.years(self.store.items),
                "tickets": sorted(({k: t[k] for k in ("id", "super", "fecha", "total")} for t in self.store.items),
                                  key=lambda t: t["fecha"], reverse=True)}
