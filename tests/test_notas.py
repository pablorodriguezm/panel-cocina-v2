import pytest

from app import config, notas


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("ubicacion: {latitud: 0, longitud: 0, zona: Europe/Madrid}\n"
                 "usuarios:\n  - {id: pablo, nombre: Pablo}\n  - {id: rim, nombre: Rim}\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    config.load.cache_clear()
    yield p
    config.load.cache_clear()


def test_add_remove_and_persist(tmp_path):
    s = notas.Store(tmp_path / "n.json")
    a = s.add("  Comprar pan  ", "pablo", "rosa")
    b = s.add("Llamar al fontanero", "nadie", "morado")
    assert a["texto"] == "Comprar pan" and a["autor"] == "pablo" and a["color"] == "rosa"
    assert b["autor"] is None and b["color"] == "amarillo"   # usuario desconocido y color raro → por defecto
    again = notas.Store(tmp_path / "n.json")                  # sigue tras un reinicio
    assert {n["id"] for n in again.view()["notas"]} == {a["id"], b["id"]}
    again.remove(a["id"])
    assert [n["id"] for n in notas.Store(tmp_path / "n.json").notes] == [b["id"]]
    with pytest.raises(KeyError):
        again.remove("nada")


def test_limits(tmp_path, monkeypatch):
    s = notas.Store(tmp_path / "n.json")
    with pytest.raises(ValueError):
        s.add("   ")
    with pytest.raises(ValueError):
        s.add("x" * (notas.MAX_TEXTO + 1))
    monkeypatch.setattr(notas, "MAX_NOTAS", 2)
    s.add("uno")
    s.add("dos")
    with pytest.raises(ValueError):
        s.add("tres")


def test_seen(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(notas.time, "time", lambda: clock[0])
    s = notas.Store(tmp_path / "n.json")
    s.add("Hay lentejas", "pablo")
    assert s.view()["vistas"] == {}
    clock[0] = 1010
    s.mark_seen("rim", 1000)                                  # la nota más nueva que tenía en pantalla
    assert s.view()["vistas"] == {"rim": 1000}
    s.mark_seen("rim", 900)                                   # nunca hacia atrás
    s.mark_seen("rim", float("nan"))
    assert s.seen["rim"] == 1000
    s.mark_seen("rim", 5000)                                  # ni más allá de ahora
    assert s.seen["rim"] == 1010
    s.mark_seen("pablo")                                      # sin «hasta»: hasta ahora
    assert notas.Store(tmp_path / "n.json").seen == {"rim": 1010, "pablo": 1010}   # se guarda
    for bad in ("nadie", None, ""):
        with pytest.raises(ValueError):
            s.mark_seen(bad)
    with pytest.raises(ValueError):
        s.mark_seen("rim", "mañana")


def test_corrupt_file(tmp_path):
    p = tmp_path / "n.json"
    for bad in ("no es json", "[1, 2]", '{"notas": 3, "vistas": [1]}', '{"notas": [{"id": "a"}, 4], "vistas": {"rim": "x", "pablo": 5}}'):
        p.write_text(bad, encoding="utf-8")
        s = notas.Store(p)
        assert s.notes in ([], [{"id": "a"}]) and set(s.seen) <= {"pablo"}


def test_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main, menu, reminders, copias
    for mod, name in ((reminders, "r.json"), (menu, "menu.json"), (copias, "copias.json")):
        monkeypatch.setattr(mod, "DATA_PATH", tmp_path / name)
    with TestClient(main.app) as c:
        assert c.get("/api/notas").json()["notas"] == []
        v = c.post("/api/notas", json={"texto": "Hay lentejas en la nevera", "autor": "rim", "color": "verde"}).json()
        n = v["notas"][0]
        assert n["texto"] == "Hay lentejas en la nevera" and n["autor"] == "rim"
        assert c.post("/api/notas", json={"texto": ""}).status_code == 400
        assert c.post("/api/notas", json=["x"]).status_code == 400
        assert c.post("/api/notas/vistas", json={"usuario": "pablo", "hasta": n["creada"]}).json()["vistas"]["pablo"] == n["creada"]
        assert c.post("/api/notas/vistas", json={"usuario": "nadie"}).status_code == 400
        assert c.post("/api/notas/vistas", json={"usuario": "rim", "hasta": [1]}).status_code == 400
        assert c.delete("/api/notas/nada").status_code == 404
        assert c.delete(f"/api/notas/{n['id']}").json()["notas"] == []
