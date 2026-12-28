import pytest


@pytest.fixture(autouse=True)
def tv_key_path(tmp_path, monkeypatch):
    """La clave de las firmas de la TV y los temporizadores, en una carpeta temporal y no en /data."""
    from app import cocina, tv
    monkeypatch.setattr(tv, "KEY_PATH", tmp_path / "tv-clave.bin")
    monkeypatch.setattr(cocina, "DATA_PATH", tmp_path / "cocina.json")
    from app import notas, podcasts, prevision
    monkeypatch.setattr(prevision, "DATA_PATH", tmp_path / "precios.json")
    monkeypatch.setattr(notas, "DATA_PATH", tmp_path / "notas.json")
    monkeypatch.setattr(podcasts, "DATA_PATH", tmp_path / "overcast.json")
    monkeypatch.setattr(podcasts, "PINS_PATH", tmp_path / "podcasts-fijados.json")
    from app import mantenimiento, reminders
    monkeypatch.setattr(mantenimiento, "DATA_PATH", tmp_path / "mantenimiento.json")
    monkeypatch.setattr(reminders, "MARKS_PATH", tmp_path / "compra-marcados.json")
    from app import tickets
    monkeypatch.setattr(tickets, "DATA_PATH", tmp_path / "tickets.json")
    from app import dia
    monkeypatch.setattr(dia, "DATA_PATH", tmp_path / "dia.json")
    monkeypatch.delenv("DIA_USUARIO", raising=False)
    monkeypatch.delenv("DIA_CLAVE", raising=False)
    for k in ("SERVIDOR", "USUARIO", "CLAVE"):
        monkeypatch.delenv(f"TICKETS_IMAP_{k}", raising=False)
