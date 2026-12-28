import asyncio
import json
from datetime import datetime, timedelta

import httpx
import pytest

from app import config, dia, tickets


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    monkeypatch.setenv("DIA_USUARIO", "yo@example.com")
    monkeypatch.setenv("DIA_CLAVE", "secreta")
    yield
    config.load.cache_clear()


DETAIL = {"corporate": {"items": [
    {"name": "CROISSANT (CACAO)", "quantity": 2, "price_per_unit": 0.69, "amount": 1.38,
     "discounts": [{"description": "Cupón", "amount": -0.2}]},
    {"name": "PLÁTANO", "variable_weight": True, "weight": 0.52, "price_per_unit": 1.99, "amount": 1.03},
    {"name": "ANULADO", "quantity": 1, "amount": 9, "cancel": True}]},
    "payment": {"payment_methods": [{"payment_method": "tarjeta", "amount": 2.21}]}}


def purchase(i: int, days: int, **extra) -> dict:
    when = datetime.now().replace(hour=16, minute=26, second=0, microsecond=0) - timedelta(days=days)
    return {"submitted_date": when.isoformat() + "Z", "total_amount": 2.21, "store_info": {"address": "CL INVENTADA 1"},
            "ticket_unique_code": f"ES-{i}", "detail_params": {"ticket": i, "begin": 1, "business": 1, "country": "ES", "pos": 3, "store": 7},
            **extra}


class Web:
    """dia.es de mentira."""
    def __init__(self, purchases, login=200):
        self.purchases, self.login, self.logins, self.details, self.detail = purchases, login, 0, [], DETAIL

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = r.url.path.removeprefix("/api/v3/eservice-back")
        assert r.headers["user-agent"].startswith("panel-cocina")   # no se hace pasar por un navegador
        if path == "/login":
            self.logins += 1
            assert json.loads(r.content) == {"email": "yo@example.com", "password": "secreta"}
            return httpx.Response(self.login, headers={"set-cookie": "sesion=buena; Path=/; Domain=www.dia.es"} if self.login == 200 else {}, json={})
        if "sesion=buena" not in r.headers.get("cookie", ""):
            if "x-requested-with" in r.headers:                    # como dia.es: 222 a los programas, 302 a los demás
                return httpx.Response(222, json={"location": "https://www.dia.es/login?redirect=/my-account"})
            return httpx.Response(302, headers={"location": "/login"})
        if path == "/customer/current/tickets":
            at = int(r.url.params["offset"])
            return httpx.Response(200, json={"tickets": self.purchases[at:at + int(r.url.params["page_size"])]})
        self.details.append(int(path.rsplit("/", 1)[1]))
        return httpx.Response(200, json=self.detail) if self.detail else httpx.Response(204)


def client(tmp_path, web) -> dia.Dia:
    return dia.Dia(tickets.Store(tmp_path / "t.json"), path=tmp_path / "dia.json", transport=httpx.MockTransport(web), pause=0)


def test_reads_and_keeps_session(tmp_path):
    web = Web([purchase(i, i * 5) for i in range(1, 9)] + [purchase(99, 400)])
    d = client(tmp_path, web)
    asyncio.run(d.refresh())
    assert d.error is None and web.logins == 1 and web.details == list(range(1, 9))   # ni el de hace más de un año
    assert "secreta" not in (tmp_path / "dia.json").read_text()
    t = d.store.items[0]
    text = tickets.pdf_text(d.store.pdf(t["id"]))
    for s in ("CL INVENTADA 1", "2 CROISSANT (CACAO)", "0,52 kg PLÁTANO", "1,38 €", "Cupón", "No es la factura"):
        assert s in text
    assert "ANULADO" not in text
    assert tickets.parse(text)["total"] == t["total"] == 2.21
    # Otro día, tras reiniciar: sin volver a entrar y solo lo nuevo
    web.purchases.insert(0, purchase(100, 0, **{"return": True}))
    d = client(tmp_path, web)
    asyncio.run(d.refresh())
    assert web.logins == 1 and web.details[8:] == [100] and len(d.store.items) == 9
    assert d.store.items[-1]["total"] == -2.21


def test_missing_detail_is_retried(tmp_path):
    web = Web([purchase(1, 1)])
    web.detail = None
    d = client(tmp_path, web)
    asyncio.run(d.refresh())
    [t] = d.store.items
    assert t["total"] == 2.21 and "no ha dado el detalle" in tickets.pdf_text(d.store.pdf(t["id"]))
    web.detail = DETAIL
    asyncio.run(d.refresh())
    [t] = d.store.items
    assert "PLÁTANO" in tickets.pdf_text(d.store.pdf(t["id"])) and not t.get("a_medias")


@pytest.mark.parametrize("code, words", [(401, "no acepta"), (403, "no deja entrar")])
def test_one_login_a_day(tmp_path, monkeypatch, code, words):
    web = Web([], login=code)
    d = client(tmp_path, web)
    asyncio.run(d.refresh())
    assert words in d.error and web.logins == 1
    d = client(tmp_path, web)                                # ni reiniciando
    asyncio.run(d.refresh())
    assert words in d.error and web.logins == 1
    d.data["entrada"] -= dia.EVERY_S
    asyncio.run(d.refresh())
    assert web.logins == 2
    d.data["huella"] = "otra"                                # clave cambiada en Portainer: al momento
    asyncio.run(d.refresh())
    assert web.logins == 3


def test_sent_to():
    assert dia.sent_to(httpx.Response(222, json={"location": "https://www.dia.es/login?redirect=/my-account"})) == "/login"
    assert dia.sent_to(httpx.Response(302, headers={"location": "/condiciones?token=x"})) == "/condiciones"
    assert dia.sent_to(httpx.Response(222, content=b"nada")) == "/"
    assert dia.sent_to(httpx.Response(200, json={})) is None


def test_login_without_session(tmp_path):
    """Entra bien pero DÍA sigue sin enseñar los tickets: se dice, sin volver a probar."""
    web = Web([])
    d = client(tmp_path, lambda r: httpx.Response(200, json={}) if r.url.path.endswith("/login") else web(r))
    asyncio.run(d.refresh())
    assert "/login" in d.error


def test_changed_web(tmp_path):
    d = client(tmp_path, Web([{"otra": "cosa"}]))
    asyncio.run(d.refresh())
    assert "ha cambiado" in d.error and d.store.items == []


def test_local_time():
    t = dia.read_ticket({"submitted_date": "2026-12-28T16:26:00.000Z", "total_amount": 19.96, "ticket_unique_code": "x"})
    assert t["fecha"] == datetime(2026, 12, 28, 17, 26)
    assert dia.read_ticket({"submitted_date": None}) is None


def test_interrupted_first_read(tmp_path):
    """Si la primera lectura se corta, la siguiente llega hasta el final aunque lo nuevo ya esté guardado."""
    web = Web([purchase(i, i) for i in range(1, 15)])
    d = client(tmp_path, web)

    def broken(r):
        if r.url.params.get("offset") == "6":
            raise httpx.ConnectError("corte")
        return web(r)
    d.client = httpx.AsyncClient(headers=dia.HEADERS, transport=httpx.MockTransport(broken))
    asyncio.run(d.refresh())
    assert "no responde" in d.error and len(d.store.items) == 6
    d = client(tmp_path, web)
    asyncio.run(d.refresh())
    assert d.error is None and len(d.store.items) == 14
