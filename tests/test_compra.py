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

    from app import config, hogar, hogar_api, menu, tickets
    monkeypatch.setattr(config, "load", lambda: {"ubicacion": {"latitud": 0, "longitud": 0, "zona": "Europe/Madrid"}})
    store = tickets.Store(tmp_path / "t.json")
    today = date.today()
    store.items = [ticket(1, f"{today:%Y-%m}-01", "mercadona", ("LECHE", 1, "ud", 1.0, 1.0))]
    public = tickets.Tickets(store).view(today)
    assert "LECHE" not in str(public) and public["anos"][0]["total"] == 10
    app = FastAPI()
    app.include_router(hogar_api.router)
    app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {"pablo": "clave-larga"}))
    app.state.receipts, app.state.shopping_list = lambda: store, lambda: []
    app.state.to_shopping = menu.Store(tmp_path / "m.json")
    c, base = TestClient(app), "/api/hogar-completo"
    assert c.get(base + "/compra").status_code == 401
    assert c.post(base + "/compra/categoria", json={"producto": "Leche", "categoria": "bebida"}).status_code == 401
    assert c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"}).status_code == 200
    r = c.get(base + "/compra?periodo=mes")
    assert r.json()["productos"][0]["nombre"] == "Leche" and r.headers["cache-control"] == "no-store"
    assert c.get(base + "/compra?periodo=siglo").status_code == 400
    assert r.json()["productos"][0]["categoria"] == "lacteos"
    for bad in ({"producto": "Leche", "categoria": "nada"}, {"producto": "Otro", "categoria": "bebida"}, {"producto": 3}):
        assert c.post(base + "/compra/categoria", json=bad).status_code == 400
    assert c.post(base + "/compra/categoria", json={"producto": "Leche", "categoria": "bebida"}).status_code == 200
    got = c.get(base + "/compra?periodo=mes").json()
    assert got["productos"][0]["categoria"] == "bebida" and [k["id"] for k in got["categorias"]] == ["bebida"]
    assert tickets.Store(tmp_path / "t.json").categories == {"leche": "bebida"}  # se guarda


def test_categories():
    """Gana la palabra que sale antes y, si empatan, la más larga; las cortas, solo enteras."""
    for name, want in (("TOMATE RAMA", "fruta"), ("TOMATE FRITO 3", "despensa"), ("ZUMO DE NARANJA", "bebida"), ("SALMÓN", "pescado"),
                       ("SAL FINA", "despensa"), ("TERNERA PICADA", "carne"), ("TÉ VERDE", "bebida"), ("GEL LIMPIADOR", "hogar"),
                       ("GEL DE BAÑO", "higiene"), ("12 HUEVOS L", "lacteos"), ("CALDO POLLO", "despensa"), ("ARTICULO RARO", "otros")):
        assert compra.category(name, {}) == want, name
    assert compra.category("Salmón", {"salmon": "preparado"}) == "preparado"
    for k, c in compra.categories().items():               # como se busca: sin tildes ni signos
        assert all(compra._key(str(w)) == str(w) for w in c["palabras"]), k


def test_choose_dia_misreadings():
    items = [ticket(1, "2026-12-01", "dia", ("GALLETAS MARIA 6", 1, "ud", 1.0, 1.0)), ticket(2, "2026-12-02", "dia", ("GALLETAS MARLA 6", 1, "ud", 1.0, 1.0))]
    chosen = compra.choose(items, {"otra cosa": "pan"}, "Galletas maria 6", "pan")
    assert chosen == {"otra cosa": "pan", "galletas maria 6": "pan", "galletas marla 6": "pan"}
    assert compra.choose(items, chosen, "Galletas maria 6", None) == {"otra cosa": "pan"}


def test_by_category():
    items = [ticket(1, "2026-11-10", "mercadona", ("LECHE", 1, "ud", 1.0, 1.0), ("POLLO", 1, "ud", 5.0, 5.0)),
             ticket(2, "2026-12-10", "mercadona", ("LECHE", 3, "ud", 1.0, 3.0))]
    s = compra.stats(items, date(2026, 12, 28), "3m")
    assert [(c["id"], c["importe"], c["pct"], c["al_mes"]) for c in s["categorias"]] == [("carne", 5, 56, 2.5), ("lacteos", 4, 44, 2)]
    assert [m["importe"] for m in s["categorias"][1]["meses"][-3:]] == [0, 1, 3] and len(s["categorias"][0]["meses"]) == 12
    month = compra.stats(items, date(2026, 12, 28), "mes")["categorias"]
    assert [(c["id"], c["importe"]) for c in month] == [("lacteos", 3), ("carne", 0)]  # el otro sigue, por sus meses
    # Una categoría elegida que ya no existe no rompe nada
    assert compra.stats(items, date(2026, 12, 28), "mes", {"leche": "borrada"})["categorias"][0]["id"] == "lacteos"


def test_rises():
    def rises(*prices, day="2026-12-20"):
        days = ["2026-10-01", "2026-10-20", "2026-11-10", "2026-11-25"][:len(prices) - 1] + [day]
        items = [ticket(n, d, "mercadona", ("LECHE", 2, "ud", p, 2 * p)) for n, (d, p) in enumerate(zip(days, prices))]
        return compra.stats(items, date(2026, 12, 28), "mes")["subidas"]
    got = rises(1.0, 1.0, 1.1)
    assert [(p["nombre"], p["antes"], p["precio"], p["cambio"]) for p in got] == [("Leche", 1.0, 1.1, 10)]
    assert got[0]["al_mes"] == 0.3                         # 6 unidades en 2 meses con compras, a 0,10 más
    assert rises(1.1, 0.8, 1.1) == []                      # se acabó una oferta: no es una subida
    assert rises(1.0, 1.1) == []                           # solo dos compras
    assert rises(1.0, 1.0, 1.01) == [] and rises(1.0, 1.0, 9.0) == []  # un céntimo; una cifra mal leída
    assert rises(1.0, 1.0, 1.1, day="2026-11-05") == []    # hace más de un mes


def buys(*days, name="LECHE", market="mercadona", amount=1, last=None):
    return [ticket(f"{market}{name}{d}", d, market, (name, last if last and d == days[-1] else amount, "ud", 1.0, 1.0)) for d in days]


WEEKLY = ("2026-11-20", "2026-11-27", "2026-12-04", "2026-12-11")


def test_missing():
    def names(items, today=date(2026, 12, 20), **kw):
        return [(p["nombre"], p["cada"], p["hace"]) for p in compra.missing(items, today, **kw)]
    assert names(buys(*WEEKLY)) == [("Leche", 7, 9)]
    assert names(buys(*WEEKLY), date(2026, 12, 17)) == []                    # aún no toca
    assert names(buys(*WEEKLY), date(2027, 1, 5)) == []                      # hace demasiado: ya no se compra
    assert names(buys(*WEEKLY[1:])) == []                                    # tres compras no bastan
    assert names(buys("2026-08-01", "2026-08-03", "2026-10-20", "2026-10-24", "2026-12-11")) == []  # sin ritmo
    assert names(buys(*WEEKLY, last=2)) == []                                # el doble: dura más
    assert names(buys(*WEEKLY, last=9), date(2026, 12, 26)) == [("Leche", 7, 15)]  # pero no nueve veces más
    # Se ha ido cuatro veces al súper desde que tocaba y no se ha comprado
    rest = [ticket(d, d, "mercadona", (f"COSA {d}", 1, "ud", 1.0, 1.0)) for d in ("2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22")]
    assert names(buys(*WEEKLY) + rest, date(2026, 12, 23)) == [] and names(buys(*WEEKLY) + rest[:3], date(2026, 12, 23))
    # Ya se compró en el otro súper
    assert names(buys(*WEEKLY) + buys("2026-12-15", name="LECHE ENTERA", market="dia")) == []
    assert names(buys(*WEEKLY) + buys("2026-12-15", name="PAN", market="dia"))
    # Descartado, hasta que se compra otra vez
    skipped = {"mercadona|ud|leche": "2026-12-11"}
    assert names(buys(*WEEKLY), skipped=skipped) == [] and names(buys(*WEEKLY, "2026-12-18"), date(2026, 12, 27), skipped=skipped)


def test_listed():
    assert compra.listed("Tomate rama", ["Pan", "Tomates"]) and compra.listed("Café en grano", ["cafe"])
    assert not compra.listed("Leche semidesnatada", ["Leche de coco", ""]) and not compra.listed("Salmón", ["Sal"])


def test_missing_api(tmp_path, monkeypatch):
    from datetime import timedelta

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import config, hogar, hogar_api, menu, tickets
    monkeypatch.setattr(config, "load", lambda: {"ubicacion": {"latitud": 0, "longitud": 0, "zona": "Europe/Madrid"}})
    from datetime import datetime
    today = datetime.now(config.zone()).date()
    days = [f"{today - timedelta(days=n)}" for n in (31, 24, 17, 10)]
    store, basket, listed = tickets.Store(tmp_path / "t.json"), menu.Store(tmp_path / "m.json"), []
    store.items = buys(*days) + buys(*days, name="PAN") + buys(*days, name="ARROZ")
    app = FastAPI()
    app.include_router(hogar_api.router)
    app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {"pablo": "clave-larga"}))
    app.state.receipts, app.state.shopping_list, app.state.to_shopping = lambda: store, lambda: listed, basket
    c, base, milk = TestClient(app), "/api/hogar-completo", {"clave": "mercadona|ud|leche"}
    assert c.post(base + "/compra/pasar", json=milk).status_code == c.post(base + "/compra/saltar", json=milk).status_code == 401
    c.post(base + "/entrar", json={"usuario": "pablo", "clave": "clave-larga"})
    state = lambda r: {p["nombre"]: (p["pasado"], p["en_lista"]) for p in r.json()["faltan"]}  # noqa: E731
    listed[:] = [{"titulo": "Pan"}, {"titulo": "Arroz", "marcado": True}]     # el pan, ya apuntado; el arroz, recién comprado
    assert state(c.get(base + "/compra")) == {"Leche": (False, False), "Pan": (False, True)}
    assert state(c.post(base + "/compra/pasar", json=milk))["Leche"] == (True, True) and [p["titulo"] for p in basket.pending] == ["Leche"]
    assert state(c.post(base + "/compra/pasar", json=milk))["Leche"] == (False, False) and not basket.pending
    c.post(base + "/compra/pasar", json={"clave": "mercadona|ud|pan"})        # ya estaba: no se repite
    assert not basket.pending
    c.post(base + "/compra/pasar", json=milk)
    assert basket.collect() == ["Leche"]
    listed.append({"titulo": "Leche"})                                        # recogido: ya no se quita desde aquí
    basket.shopping_list_arrived(["Pan", "Leche"])
    assert state(c.get(base + "/compra"))["Leche"] == (False, True)
    assert c.post(base + "/compra/saltar", json={"clave": "nada"}).status_code == 404
    assert "Pan" not in state(c.post(base + "/compra/saltar", json={"clave": "mercadona|ud|pan"}))
    assert tickets.Store(tmp_path / "t.json").skipped == {"mercadona|ud|pan": days[-1]}
