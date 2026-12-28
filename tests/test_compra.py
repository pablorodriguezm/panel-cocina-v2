"""Estadísticas de la compra (app/compra.py), con tickets inventados."""
from datetime import date

from app import compra

MERCADONA = """FACTURA SIMPLIFICADA: 0000-000-000000
Cnt. Descripción P. Unit Importe
2 PAN INVENTADO 1,10 2,20
1 NACHOS 200 1,00
1 TOMATE SUELTO
0,500 kg 2,40 €/kg 1,20
1 PARKING 0,00
ENTRADA 10:00 SALIDA 10:30
TOTAL (€) 4,40
TARJETA BANCARIA 4,40
"""
DIA = """Total a pagar 5,00 €
Forma de pago
Tarjeta Tef 5,00 €
Productos vendidos por Dia
DESCRIPCIÓN CANTIDAD PRECIO KG TOTAL
SALSA INVENTADA 2 ud 1,50 € 300€ A
OFERTA SALSA -0,50 €
QUESO AL CORTE 0,250 kg 10,00 € 2,50 € B
Total venta Dia 5,00 €
"""


def test_mercadona_products():
    got, ok = compra.products(MERCADONA, "mercadona")
    assert ok and got == [["PAN INVENTADO", 2, "ud", 1.1, 2.2], ["NACHOS 200", 1, "ud", 1.0, 1.0], ["TOMATE SUELTO", 0.5, "kg", 2.4, 1.2]]
    assert not compra.products(MERCADONA.replace("1 NACHOS 200 1,00\n", ""), "mercadona")[1]  # falta algo: no cuadra
    assert compra.products("otra cosa", "mercadona") == ([], False)


def test_dia_products():
    got, ok = compra.products(DIA, "dia")  # el 3,00 leído sin coma y el descuento, en su producto
    assert ok and got == [["SALSA INVENTADA", 2, "ud", 1.5, 2.5], ["QUESO AL CORTE", 0.25, "kg", 10.0, 2.5]]


def ticket(n, when, market="mercadona", *products, total=10.0):
    return {"id": str(n), "super": market, "fecha": f"{when}T10:00", "total": total, "productos": [list(p) for p in products], "cuadra": True}


def test_stats():
    items = [ticket(1, "2025-12-30", "mercadona", ("LECHE", 9, "ud", 1.0, 9.0)),
             ticket(2, "2026-10-01", "mercadona", ("LECHE", 2, "ud", 1.0, 2.0), ("SALMÓN", 1, "ud", 8.0, 8.0)),
             ticket(3, "2026-12-01", "mercadona", ("LECHE", 1, "ud", 1.1, 1.1)),
             ticket(4, "2026-12-11", "dia", ("GALLETAS MARIA 6", 1, "ud", 1.0, 1.0), ("GALLETAS MARIA 12", 1, "ud", 1.8, 1.8)),
             ticket(5, "2026-12-21", "dia", ("GALLETAS MARLA 6", 1, "ud", 9.0, 9.0), total=None),
             ticket(6, "2026-12-21", "dia")]
    s = compra.stats(items, date(2026, 12, 28), "12m")
    assert s["desde"] == "2026-01" and s["compras"] == 5 and s["gastado"] == 40 and s["media"] == 10 and s["sin_leer"] == 1
    assert [(p["nombre"], p["veces"]) for p in s["productos"][:2]] == [("Galletas maria 6", 2), ("Leche", 2)]
    milk = next(p for p in s["productos"] if p["nombre"] == "Leche")
    assert (milk["cantidad"], milk["importe"], milk["cambio"]) == (3, 3.1, 10)
    assert s["productos"][0]["cambio"] is None             # de 1 a 9 €: una cifra mal leída
    assert s["anos"] == [{"ano": 2026, "total": 40.0}, {"ano": 2025, "total": 10.0}]
    assert compra.stats(items, date(2026, 12, 28), "mes")["compras"] == 4
    empty = compra.stats([], date(2027, 1, 1), "3m")
    assert empty["desde"] == "2026-11" and empty["media"] is None and empty["productos"] == []


def test_private(tmp_path, monkeypatch):
    """Los productos solo salen con la clave de la casa completa."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import config, hogar, hogar_api, tickets
    monkeypatch.setattr(config, "load", lambda: {"ubicacion": {"latitud": 0, "longitud": 0, "zona": "Europe/Madrid"}})
    store = tickets.Store(tmp_path / "t.json")
    today = date.today()
    store.items = [ticket(1, f"{today:%Y-%m}-01", "mercadona", ("LECHE", 1, "ud", 1.0, 1.0))]
    public = tickets.Tickets(store).view(today)
    assert "LECHE" not in str(public) and public["anos"][0]["total"] == 10
    app = FastAPI()
    app.include_router(hogar_api.router)
    app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {"pablo": "clave-larga"}))
    app.state.receipts = lambda: store.items
    c, base = TestClient(app), "/api/hogar-completo"
    assert c.get(base + "/compra").status_code == 401
    assert c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"}).status_code == 200
    r = c.get(base + "/compra?periodo=mes")
    assert r.json()["productos"][0]["nombre"] == "Leche" and r.headers["cache-control"] == "no-store"
    assert c.get(base + "/compra?periodo=siglo").status_code == 400
