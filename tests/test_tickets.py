import re
import imaplib
from datetime import date
from email.message import EmailMessage

import pytest

from app import config, tickets


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def pdf(*lines: str) -> bytes:
    """Un PDF mínimo con texto de verdad."""
    text = b"".join(b"(" + s.encode("cp1252").replace(b"(", b"\\(").replace(b")", b"\\)") + b") Tj T*\n" for s in lines)
    stream = b"BT /F1 10 Tf 12 TL 20 560 Td\n" + text + b"ET"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 600]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref


def mercadona(day="27/12/2026", total="45,32", number="2345-012-123456") -> bytes:
    return pdf("MERCADONA, S.A.   A-46103834", f"{day} 19:30  OP: 123456", f"FACTURA SIMPLIFICADA: {number}",
               "1 LECHE 0,95", f"TOTAL (€) {total}", f"TARJETA BANCARIA {total}", "IVA BASE CUOTA", "TOTAL 41,20 4,12")


def test_parse():
    t = tickets.parse(tickets.pdf_text(mercadona(total="1.045,32")))
    assert t == {"super": "mercadona", "fecha": "2026-12-27T19:30", "numero": "2345-012-123456", "total": 1045.32}
    t = tickets.parse("DIA RETAIL ESPAÑA S.A.U.\n03/11/26\nTotal a pagar 12,40 €")
    assert (t["super"], t["fecha"], t["total"]) == ("dia", "2026-11-03T00:00", 12.4)
    # El TOTAL de la tabla del IVA no es el del ticket, y un día cualquiera («buen dia») no es DÍA
    assert tickets.parse("TOTAL 41,20 4,12 buen dia 99/99/2026") == {"super": None, "fecha": None, "numero": None, "total": None}


DIA_OCR = """Compra en CL INVENTADA 1
14/10/2026 11:05 N* de Tienda 00001
Factura simplificada N* 0000103-00000042
ID: ES-00001-03-00000042-20261014-090500
Total sin promociones A. 31,00 €
Total a pagar... 30,50 €
Tarjeta Tef _____________.3050€
Productos vendidos por Dia
PRODUCTO INVENTADO 1 ud 2,00 € 2,000€ A
Total venta Dia... {venta} €
"""


def test_picture_ticket(tmp_path, monkeypatch):
    """El PDF de la app de DÍA no trae texto: se lee la imagen."""
    blank, calls = pdf(), []
    monkeypatch.setattr(tickets, "ocr", lambda data: calls.append(1) or DIA_OCR.format(venta="30,50"))
    s = tickets.Store(tmp_path / "t.json")
    t, new = s.add(blank)
    assert new and (t["super"], t["fecha"], t["total"]) == ("dia", "2026-10-14T11:05", 30.5)
    assert t["numero"] == "ES-00001-03-00000042-20261014-090500"
    assert not s.add(blank)[1] and calls == [1]                 # la carpeta se manda entera: no se lee otra vez
    assert not s.add(blank + b"\n")[1]                          # compartido dos veces: otro archivo, el mismo ticket
    monkeypatch.setattr(tickets, "ocr", lambda data: DIA_OCR.format(venta="30,58"))
    assert tickets.read(blank)["total"] is None                 # el total no se confirma: no se inventa


DIA_DISCOUNT = """Total sin promociones {full} €
Ofertas y cupones -0,50 €
Total a pagar {total} €
Forma de pago
MI MONEDERO .2,00 €
Tarjeta Tef {card} €
Productos vendidos por Dia
PAN 1 ud 0,99 € 0,99€ A
"""


def test_discount_total(monkeypatch):
    """Con un descuento el total sale una sola vez: se comprueba con las cuentas del ticket."""
    def total(**kw):
        monkeypatch.setattr(tickets, "ocr", lambda data: DIA_DISCOUNT.format(**{"full": "9,00", "total": "8,50", "card": "6,50", **kw}))
        return tickets.read(pdf())["total"]
    assert total() == 6.5                              # 8,50 menos los 2 € del monedero
    assert total(full="900") == 6.5                    # basta con que cuadren las formas de pago
    assert total(total="0,50") == 6.5                  # el total mal leído, pero las dos cuentas coinciden
    assert total(card="650") is None                   # el monedero no se puede comprobar
    monkeypatch.setitem(globals(), "DIA_DISCOUNT", DIA_DISCOUNT.replace("MI MONEDERO .2,00 €\n", ""))
    assert total(card="8,50") == 8.5 and total(card="850") == 8.5
    assert total(full="900", card="850") is None       # nada confirma el total


def test_retry(tmp_path, monkeypatch):
    text = {"card": "650"}
    monkeypatch.setattr(tickets, "ocr", lambda data: DIA_DISCOUNT.format(full="9,00", total="8,50", **text) if text else "")
    s = tickets.Store(tmp_path / "t.json")
    assert s.add(pdf())[0]["total"] is None and s.retry() == 0
    text["card"] = "6,50"
    assert s.retry() == 1 and tickets.Store(tmp_path / "t.json").items[0]["total"] == 6.5
    s.items[0].update(total=8.5, lectura=1)            # leído cuando el monedero aún contaba
    text.clear()
    assert s.retry() == 0 and s.items[0]["total"] == 8.5  # sin Tesseract no se toca
    text["card"] = "6,50"
    assert s.retry() == 1 and s.items[0]["total"] == 6.5


def test_dotted_leaders():
    """Los puntos entre el concepto y el importe se borran; el texto se queda."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (600, 60), 255)
    d = ImageDraw.Draw(img)
    d.text((10, 4), "Total iiiiiiiiiiiii", fill=60, font=ImageFont.load_default(24))  # el tamaño que tiene en el ticket
    for x in range(200, 500, 6):
        d.rectangle((x, 30, x + 2, 31), fill=60)
    raw = io.BytesIO()
    img.save(raw, "PNG")
    clean = Image.open(io.BytesIO(tickets._no_leaders(raw.getvalue())))
    assert clean.crop((210, 0, 490, 60)).getextrema() == (255, 255)
    assert clean.crop((0, 0, 190, 60)).tobytes() == img.crop((0, 0, 190, 60)).tobytes()


def test_no_tesseract(monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert tickets.ocr(pdf("hola")) == ""


def test_store(tmp_path):
    s = tickets.Store(tmp_path / "t.json")
    a, new = s.add(mercadona())
    assert new and s.pdf(a["id"]) == mercadona()
    assert not s.add(mercadona())[1]
    assert not s.add(mercadona(total="45,33"))[1]          # el mismo número de factura, con otros bytes
    b, _ = s.add(pdf("MERCADONA", "un formato nuevo"))     # sin total ni fecha: se guarda, y se dice
    assert b["total"] is None
    assert len(tickets.Store(tmp_path / "t.json").items) == 2
    with pytest.raises(ValueError):
        s.add(b"esto no es un pdf")
    with pytest.raises(ValueError):
        s.add(pdf("Otra tienda"))
    assert s.add(pdf("Otra tienda"), market="dia")[0]["super"] == "dia"
    with pytest.raises(KeyError):
        s.pdf("../../config")


def test_summary():
    items = [{"fecha": "2026-12-01T10:00", "super": "mercadona", "total": 10.1}, {"fecha": "2026-12-31T10:00", "super": "mercadona", "total": 0.2},
             {"fecha": "2026-12-05T10:00", "super": "dia", "total": None}, {"fecha": "2025-12-31T10:00", "super": "dia", "total": 5.0}]
    m = tickets.summary(items, date(2026, 12, 28))
    assert [x["mes"] for x in m][::11] == ["2026-01", "2026-12"] and len(m) == 12
    assert m[-1]["total"] == 10.3 and m[-1]["por"]["dia"] == {"total": 0.0, "tickets": 1, "sin_importe": 1}


class Box:
    """Un buzón IMAP de mentira."""
    def __init__(self, messages, validity=b"7", bad_login=False):
        self.messages, self.validity, self.bad_login = messages, validity, bad_login
        self.fetched, self.selected = [], None

    def login(self, user, password):
        if self.bad_login:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")

    def select(self, folder, readonly=False):
        self.selected = (folder, readonly)
        return "OK", [b"1"]

    def response(self, code):
        return code, [self.validity]

    def uid(self, command, *args):
        if command == "SEARCH":
            return "OK", [" ".join(self.messages).encode()]
        uid, what = args
        if "SIZE" in what:
            return "OK", [b"1 (UID %s RFC822.SIZE %d)" % (uid.encode(), len(self.messages[uid]))]
        assert "PEEK" in what                               # nunca marca como leído
        self.fetched.append(uid)
        return "OK", [(b"1 (BODY[] {9}", self.messages[uid]), b")"]

    def logout(self):
        pass


def mail(*attachments: bytes) -> bytes:
    m = EmailMessage()
    m["From"], m["Date"] = "ticket@mail.mercadona.com", "Sun, 27 Dec 2026 18:35:00 +0000"
    m.set_content("Tu ticket")
    for a in attachments:
        m.add_attachment(a, maintype="application", subtype="octet-stream", filename="ticket.PDF")
    return m.as_bytes()


@pytest.fixture
def imap(monkeypatch):
    for k, v in (("SERVIDOR", "imap.example.com"), ("USUARIO", "u"), ("CLAVE", "secreta")):
        monkeypatch.setenv(f"TICKETS_IMAP_{k}", v)


def test_mail(tmp_path, imap):
    box = Box({"1": mail(mercadona()), "2": mail(), "10": mail(pdf("MERCADONA"), pdf("Otra cosa"))})
    t = tickets.Tickets(tickets.Store(tmp_path / "t.json"), connect=lambda host: box)
    assert t.read_mail() == 2
    assert box.selected == ('"INBOX"', True) and box.fetched == ["1", "2", "10"]
    assert t.store.items[1]["fecha"] == "2026-12-27T19:35"   # sin fecha dentro, la del correo en hora local
    assert t.status()["no_reconocidos"] == 1
    # Tras un reinicio no se vuelve a bajar lo ya visto, solo lo nuevo
    box.messages["11"], box.fetched = mail(mercadona("28/12/2026", number="1-2-3")), []
    t = tickets.Tickets(tickets.Store(tmp_path / "t.json"), connect=lambda host: box)
    assert t.read_mail() == 1 and box.fetched == ["11"]
    # Si el buzón cambia su numeración se mira todo, sin duplicar
    box.validity = b"8"
    assert t.read_mail() == 0 and len(t.store.items) == 3


def test_mail_error(tmp_path, imap):
    import asyncio
    t = tickets.Tickets(tickets.Store(tmp_path / "t.json"), connect=lambda host: Box({}, bad_login=True))
    asyncio.run(t.refresh())
    assert "rechaza" in t.error and "secreta" not in t.error


def test_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import copias, main, menu, reminders
    for mod, name in ((reminders, "r.json"), (menu, "menu.json"), (copias, "copias.json")):
        monkeypatch.setattr(mod, "DATA_PATH", tmp_path / name)
    monkeypatch.setenv("PANEL_TOKEN", "t")
    with TestClient(main.app) as c:
        for path in ("/", "/app.js", "/styles.css"):   # tras desplegar, nunca la página nueva con el código viejo
            assert c.get(path).headers["cache-control"] == "no-cache"
        assert c.get("/api/tickets").json()["configurado"] is False
        assert c.post("/api/tickets", content=mercadona()).status_code == 401
        h = {"X-Panel-Token": "t"}
        assert c.post("/api/tickets", content=b"x", headers=h).status_code == 400
        assert c.post("/api/tickets?super=lidl", content=mercadona(), headers=h).status_code == 400
        got = c.post("/api/tickets", content=mercadona(), headers=h).json()
        assert got["nuevo"] and got["ticket"]["total"] == 45.32
        tid = got["ticket"]["id"]
        assert c.get("/api/tickets").json()["tickets"][0]["id"] == tid
        assert c.get(f"/api/tickets/{tid}/pdf").content == mercadona()
        page = c.get(f"/api/tickets/{tid}/pagina/0")
        assert page.content[:4] == b"\x89PNG" and page.headers["x-paginas"] == "1"
        assert c.get(f"/api/tickets/{tid}/pagina/1").status_code == 404
        assert c.get("/api/tickets/nada/pdf").status_code == 404


def test_page_versions():
    """El HTML pide cada .js y .css con su versión: ninguna copia vieja del navegador se mezcla con él."""
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    for page, files in (("/", ("app.js", "styles.css", "vendor/hls.min.js")), ("/casa", ("/casa.js", "/casa.css"))):
        r = c.get(page)
        assert r.headers["cache-control"] == "no-cache"
        for f in files:
            link = re.search(rf'"({re.escape(f)}\?v=[0-9a-f]{{10}})"', r.text)
            assert link and c.get("/" + link.group(1).lstrip("/")).status_code == 200
