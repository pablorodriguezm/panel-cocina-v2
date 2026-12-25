from datetime import date

import pytest

from app import config, mantenimiento

HOY = date(2026, 12, 26)


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                 "usuarios:\n  - {id: pablo, nombre: Pablo}\n  - {id: rim, nombre: Rim}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


@pytest.fixture
def store(tmp_path):
    return mantenimiento.Store(tmp_path / "m.json")


@pytest.mark.parametrize("day, n, unit, expected", [
    (date(2026, 12, 26), 1, "meses", date(2027, 1, 26)),
    (date(2027, 1, 31), 1, "meses", date(2027, 2, 28)),      # el último del mes, no el 3 de marzo
    (date(2028, 2, 29), 12, "meses", date(2029, 2, 28)),
    (date(2026, 12, 1), 24, "meses", date(2028, 12, 1)),
    (date(2026, 12, 26), 2, "semanas", date(2027, 1, 9)),
])
def test_add_interval(day, n, unit, expected):
    assert mantenimiento.add_interval(day, n, unit) == expected


def test_add_sorts_by_date_and_persists(store):
    store.add("Caldera", 24, "meses", "2027-10-01", HOY)
    store.add("  Filtro   de la campana ", 2, "meses", None, HOY)      # sin fecha: dentro de un intervalo
    again = mantenimiento.Store(store.path).view()["cosas"]
    assert [(i["nombre"], i["proxima"]) for i in again] == [("Filtro de la campana", "2027-02-26"), ("Caldera", "2027-10-01")]


@pytest.mark.parametrize("args", [
    ("", 1, "meses", None), ("x" * 81, 1, "meses", None), ("a", 0, "meses", None), ("a", 61, "meses", None),
    ("a", "3", "meses", None), ("a", True, "meses", None), ("a", 1.5, "meses", None), ("a", None, "meses", None),
    ("a", 1, "años", None), ("a", 1, ["meses"], None), ("a", 1, "meses", "mañana"), ("a", 1, "meses", "0001-01-01"),
    ("a", 1, "meses", "9999-12-31"),
])
def test_bad_values_are_rejected(store, args):
    with pytest.raises(ValueError):
        store.add(*args, HOY)
    assert store.items == []


def test_done_counts_from_today_and_can_be_undone(store):
    i = store.add("Filtro", 3, "meses", "2026-12-01", HOY)["id"]
    item = store.done(i, "rim", HOY)
    assert item["proxima"] == "2027-03-26"                      # desde hoy, no desde el 1 de diciembre
    assert item["hechos"] == [{"fecha": "2026-12-26", "usuario": "rim", "tocaba": "2026-12-01"}]
    assert mantenimiento.Store(store.path).items == store.items
    assert store.undo(i)["proxima"] == "2026-12-01" and store.items[0]["hechos"] == []
    with pytest.raises(ValueError):
        store.undo(i)
    assert store.done(i, "nadie", HOY)["hechos"][0]["usuario"] is None


def test_only_the_last_times_are_kept(store):
    i = store.add("Filtro", 1, "semanas", None, HOY)["id"]
    for _ in range(mantenimiento.MAX_HECHOS + 5):
        store.done(i, None, HOY)
    assert len(store.items[0]["hechos"]) == mantenimiento.MAX_HECHOS


def test_postpone_from_today_if_late_or_from_its_date(store):
    late, soon = store.add("a", 1, "meses", "2026-11-01", HOY)["id"], store.add("b", 1, "meses", "2026-12-30", HOY)["id"]
    assert store.postpone(late, HOY)["proxima"] == "2027-01-02"
    assert store.postpone(soon, HOY)["proxima"] == "2027-01-06"


def test_edit_and_remove(store):
    i = store.add("a", 1, "meses", "2027-01-01", HOY)["id"]
    store.done(i, "pablo", HOY)
    store.edit(i, "b", 2, "semanas", "2027-02-02", HOY)
    assert {k: store.items[0][k] for k in ("nombre", "cada", "unidad", "proxima")} == {
        "nombre": "b", "cada": 2, "unidad": "semanas", "proxima": "2027-02-02"}
    assert len(store.items[0]["hechos"]) == 1                    # cambiarla no borra lo hecho
    with pytest.raises(ValueError):
        store.edit(i, "", 2, "semanas", None, HOY)
    assert store.items[0]["nombre"] == "b"
    store.remove(i)
    for call in (lambda: store.remove(i), lambda: store.undo(i), lambda: store.postpone(i, HOY), lambda: store.done(i, None, HOY)):
        with pytest.raises(KeyError):
            call()


def test_chips(store):
    assert mantenimiento.chips(store, HOY) == []
    store.add("Caldera", 24, "meses", "2026-12-27", HOY)          # mañana: aún no
    assert mantenimiento.chips(store, HOY) == []
    store.add("Filtro", 2, "meses", "2026-12-26", HOY)
    [chip] = mantenimiento.chips(store, HOY)
    assert chip["texto"] == "Filtro: toca hoy" and chip["tipo"] == "viene" and chip["vista"] == "tareas"
    store.items[1]["proxima"] = "2026-12-25"
    assert mantenimiento.chips(store, HOY)[0]["texto"] == "Filtro: tocaba ayer"
    store.items[1]["proxima"] = "2026-12-16"
    assert mantenimiento.chips(store, HOY)[0]["texto"] == "Filtro: tocaba hace 10 días"
    store.add("Cafetera", 1, "meses", "2026-12-20", HOY)
    assert mantenimiento.chips(store, HOY)[0]["texto"] == "Mantenimiento: Filtro y Cafetera"
    store.add("Purgar", 1, "meses", "2026-12-21", HOY)
    [chip] = mantenimiento.chips(store, HOY)                      # varias, en un solo chip
    assert chip["texto"] == "Mantenimiento: Filtro, Cafetera y 1 más"


def test_corrupt_file(tmp_path):
    p = tmp_path / "m.json"
    good = '{"id": "a", "nombre": "A", "cada": 1, "unidad": "meses", "proxima": "2027-01-01", "hechos": []}'
    for bad in ("no es json", "[1]", '{"cosas": 3}', '{"cosas": [4, {"id": "b"}, %s]}' % good,
                '{"cosas": [%s, %s]}' % (good, good.replace('[]', '[{"fecha": "ayer"}]')),
                '{"cosas": [%s, %s]}' % (good, good.replace("2027-01-01", "pronto"))):
        p.write_text(bad, encoding="utf-8")
        s = mantenimiento.Store(p)
        assert [i["id"] for i in s.items] in ([], ["a"])
        s.view(), mantenimiento.chips(s, HOY)


def test_seed_only_the_first_time(store):
    store.seed(HOY)
    assert len(store.items) == 14 and all(i["nota"] and i["estimada"] in (None, i["proxima"]) and i["proxima"] > HOY.isoformat()
                                          for i in store.items)
    assert len({i["nombre"] for i in store.items}) == len({i["proxima"] for i in store.items}) == 14    # nada se junta
    assert sum(i["estimada"] is None for i in store.items) == 5    # la caldera y el coche: fechas que se saben
    again = mantenimiento.Store(store.path)
    assert again.items == store.items                              # todas pasan la validación al volver a leerlas
    i = again.items[0]["id"]
    assert again.done(i, "rim", HOY)["estimada"] != again.items[0]["proxima"]          # ya no es una estimación
    assert again.undo(i)["estimada"] == again.items[0]["proxima"]
    for item in list(again.items):
        again.remove(item["id"])
    empty = mantenimiento.Store(store.path)
    empty.seed(HOY)
    assert empty.items == []                                       # vaciada a propósito: no vuelve


def test_seed_skips_dates_already_past(store):
    late = date(2027, 3, 1)
    store.seed(late)
    dates = {i["nombre"]: i["proxima"] for i in store.items}
    assert dates["Filtro de la campana"] == "2027-03-09" and dates["Purgar los radiadores"] == "2027-10-02"
    assert min(i["proxima"] for i in store.items if i["estimada"]) >= late.isoformat()
    assert dates["Revisión de la caldera"] == "2026-12-28"         # se sabe que ya tocaba: no se salta a dentro de dos años


def test_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import copias, main, menu, reminders
    for mod, name in ((reminders, "r.json"), (menu, "menu.json"), (copias, "copias.json")):
        monkeypatch.setattr(mod, "DATA_PATH", tmp_path / name)
    with TestClient(main.app) as c:
        start = c.get("/api/mantenimiento").json()["cosas"]
        assert len(start) == 14                                    # al arrancar por primera vez, la lista de partida
        for i in start:
            c.delete(f"/api/mantenimiento/{i['id']}")
        body = {"nombre": "Filtro", "cada": 2, "unidad": "meses", "proxima": "2026-01-01"}
        [item] = c.post("/api/mantenimiento", json=body).json()["cosas"]
        url = f"/api/mantenimiento/{item['id']}"
        assert c.post("/api/mantenimiento", json={**body, "cada": 0}).status_code == 400
        assert c.post("/api/mantenimiento", json=[1]).status_code == 400
        assert c.post("/api/mantenimiento", content="x").status_code == 400
        assert c.put(url, json={**body, "nombre": "Filtros"}).json()["cosas"][0]["nombre"] == "Filtros"
        assert c.put(url, json={}).status_code == 400
        done = c.post(f"{url}/hecho", json={"usuario": "pablo"}).json()["cosas"][0]
        assert done["hechos"][0]["usuario"] == "pablo" and done["proxima"] > "2026-01-01"
        assert c.post(f"{url}/deshacer").json()["cosas"][0]["proxima"] == "2026-01-01"
        assert c.post(f"{url}/deshacer").status_code == 400
        assert c.post(f"{url}/posponer").json()["cosas"][0]["proxima"] > "2026-01-01"
        assert c.post(f"{url}/otra").status_code == 404
        assert c.post("/api/mantenimiento/nada/posponer").status_code == 404
        assert c.delete(url).json()["cosas"] == []
        assert c.delete(url).status_code == 404 and c.put(url, json=body).status_code == 404
