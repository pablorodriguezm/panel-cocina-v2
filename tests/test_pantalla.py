import pytest

from app import config


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    def write(text):
        p = tmp_path / "config.yaml"
        p.write_text(text, encoding="utf-8")
        monkeypatch.setattr(config, "CONFIG_PATH", p)
        config.load.cache_clear()
        return config.screen()
    yield write
    config.load.cache_clear()


def test_defaults_without_section(cfg):
    assert cfg("usuarios: []\n") == {"volver_al_bloqueo_s": 120, "modo_oscuro": "auto", "noche": None,
                                     "brillo_noche": 10, "apagar_tras_min": 10}


def test_night_window_crossing_midnight_and_limits(cfg):
    out = cfg('pantalla: {noche: "23:30-7:00", brillo_noche: 400, apagar_tras_min: 0, modo_oscuro: Siempre}\n')
    assert out["noche"] == {"desde": 23 * 60 + 30, "hasta": 7 * 60}
    assert out["brillo_noche"] == 255 and out["apagar_tras_min"] == 0 and out["modo_oscuro"] == "siempre"
    assert cfg('pantalla: {noche: "0:00-24:00"}\n')["noche"] is None  # todo el día no es noche: sería lo mismo inicio y fin
    assert cfg('pantalla: {noche: "1-6"}\n')["noche"] == {"desde": 60, "hasta": 360}


@pytest.mark.parametrize("raw", ['"23:30"', '"25:00-7:00"', '"23:70-7:00"', '"a-b"', "1410", '"7:00-7:00"'])
def test_bad_night_window_turns_it_off(cfg, raw):
    assert cfg(f"pantalla: {{noche: {raw}, brillo_noche: mucho}}\n") == {
        "volver_al_bloqueo_s": 120, "modo_oscuro": "auto", "noche": None, "brillo_noche": 10, "apagar_tras_min": 10}
