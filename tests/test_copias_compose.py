"""Qué entra en la copia de seguridad de ZimaOS (deploy/copias-compose.yml, docs/COPIAS.md)."""
import re
from pathlib import Path

import pytest
import yaml

COMPOSE = Path(__file__).resolve().parent.parent / "deploy" / "copias-compose.yml"


@pytest.fixture(scope="module")
def copia():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["copia"]


@pytest.fixture(scope="module")
def excluido(copia):
    regex = re.compile(copia["environment"]["BACKUP_EXCLUDE_REGEXP"])
    return lambda ruta: regex.search(ruta) is not None


def test_el_destino_no_se_recorre(copia):
    # La exclusión por expresión solo quita ficheros: las carpetas se recorren igual, y la papelera #recycle del
    # Synology no se deja leer. Por eso el volumen del destino se tapa con una carpeta vacía dentro del contenedor.
    assert "/backup/volumenes/copias_synology" in copia["tmpfs"]


@pytest.mark.parametrize("ruta", [
    # El propio destino: la carpeta del Synology montada como volumen del stack (con su papelera #recycle)
    "/backup/volumenes/copias_synology/_data/#recycle/x",
    "/backup/volumenes/copias_synology/_data/zimaos-2026-12-16T02-30.tar.gz",
    # Los volcados van aparte, en /backup/bases-de-datos
    "/backup/volumenes/copias_volcados/_data/teslamate-db.sql.gz",
    "/backup/AppData/immich/library/foto.jpg",
    # Immich instalado desde la tienda de ZimaOS (BigBear): las fotos en upload/ (~280 GB) y los modelos, que se bajan solos
    "/backup/AppData/big-bear-immich/upload/library/admin/2024/IMG_0001.HEIC",
    "/backup/AppData/big-bear-immich/upload/thumbs/x/y.webp",
    "/backup/AppData/big-bear-immich/model-cache/clip/modelo.onnx",
    "/backup/AppData/big-bear-immich/pgdata/base/1",
    "/backup/volumenes/teslamate_teslamate-db/_data/pgdata/base/1",
])
def test_fuera_de_la_copia(excluido, ruta):
    assert excluido(ruta)


@pytest.mark.parametrize("ruta", [
    "/backup/AppData/panel-cocina/config/config.yaml",
    "/backup/volumenes/panel-cocina_datos/_data/notas.json",
    "/backup/bases-de-datos/teslamate-db.sql.gz",
])
def test_dentro_de_la_copia(excluido, ruta):
    assert not excluido(ruta)
