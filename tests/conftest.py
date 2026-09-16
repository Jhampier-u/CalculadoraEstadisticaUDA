"""Configuración común de las pruebas."""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings
from pymongo import MongoClient
from pymongo.errors import PyMongoError

RAIZ = Path(__file__).resolve().parent.parent

# Pruebas basadas en propiedades (apartado 7.3.3 de la ERS). Un fallo tiene que
# poder reproducirse tal cual, así que la generación no es aleatoria de una
# ejecución a otra: con ``derandomize`` la semilla se deriva de cada prueba y
# dos ejecuciones con las mismas versiones generan los mismos datos. Sin base de
# ejemplos en disco, por la misma razón: lo que se ejecuta no depende de lo que
# quedara guardado de una ejecución anterior. Hypothesis reduce automáticamente
# cada contraejemplo que encuentra hasta el caso mínimo antes de informar de él.
settings.register_profile(
    "ce-uda",
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=200,
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("ce-uda")


@pytest.fixture(scope="session")
def raiz_repositorio() -> Path:
    """Ruta absoluta a la raíz del repositorio."""
    return RAIZ


@pytest.fixture(scope="session")
def ruta_core() -> Path:
    """Ruta absoluta al paquete del núcleo de cálculo."""
    return RAIZ / "core"


# ─────────────────────────── MongoDB efímero (E-15) ───────────────────────────

MONGO_IMAGE = "mongo:8.0.30"
"""La misma versión de MongoDB que usará el despliegue (E-26)."""


def _mongo_responde(uri: str) -> bool:
    cliente: MongoClient[dict[str, object]] = MongoClient(uri, serverSelectionTimeoutMS=500)
    try:
        cliente.admin.command("ping")
    except PyMongoError:
        return False
    finally:
        cliente.close()
    return True


@pytest.fixture(scope="session")
def mongo_uri() -> Iterator[str]:
    """Una instancia de MongoDB en un contenedor que solo vive lo que dura la ejecución.

    El monitor de los índices TTL pasa cada segundo, en lugar de cada 60, para que la
    prueba de caducidad pueda ver el borrado sin esperar un minuto.
    """
    docker = shutil.which("docker")
    if docker is None:
        pytest.fail(f"Las pruebas de integración necesitan Docker y la imagen {MONGO_IMAGE}.")
    nombre = f"ce-uda-pruebas-{uuid.uuid4().hex[:8]}"
    orden = [
        docker, "run", "--detach", "--rm", "--name", nombre, "--publish", "127.0.0.1::27017",
        MONGO_IMAGE, "--setParameter", "ttlMonitorSleepSecs=1",
    ]  # fmt: skip
    subprocess.run(orden, check=True, capture_output=True, text=True, timeout=120)
    try:
        puerto = subprocess.run(
            [docker, "port", nombre, "27017/tcp"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout.splitlines()[0].rsplit(":", 1)[1]  # fmt: skip
        uri = f"mongodb://127.0.0.1:{puerto}"
        limite = time.monotonic() + 60
        while not _mongo_responde(uri):
            if time.monotonic() > limite:
                pytest.fail(f"MongoDB no responde en el contenedor {nombre}.")
        yield uri
    finally:
        subprocess.run([docker, "rm", "--force", nombre], capture_output=True, timeout=60)


@pytest.fixture
def nombre_base(mongo_uri: str) -> Iterator[str]:
    """Una base de datos propia de la prueba, que se borra al terminar."""
    nombre = f"ce_uda_prueba_{uuid.uuid4().hex[:12]}"
    yield nombre
    cliente: MongoClient[dict[str, object]] = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    try:
        for base in cliente.list_database_names():
            if base.startswith(nombre):
                cliente.drop_database(base)
    finally:
        cliente.close()
