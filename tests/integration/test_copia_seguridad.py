"""El script de copia de seguridad, ejecutado como lo ejecutaría quien opera el sistema (RNF-BDD-04).

Hace una copia de una base con datos, la restaura en una base vacía con el mismo script y
comprueba la integridad: mismos documentos, byte a byte, y mismos índices, TTL incluido.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pymongo import AsyncMongoClient

from app.repositories.catalog import seed_catalog
from app.repositories.collections import COLLECTIONS, DATASETS, prepare_collections
from app.repositories.datasets import DatasetRepository
from app.repositories.documents import ColumnDocument, DatasetDocument, to_mongo_precision
from app.services.backups import is_encrypted

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "scripts" / "copia_seguridad.py"

AJUSTES: dict[str, str] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": "8000",
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": "5000",
    "CE_MAX_MB_ARCHIVO": "10",
    "CE_MAX_FILAS": "100000",
    "CE_MAX_COLUMNAS": "50",
    "CE_HORAS_CADUCIDAD_SESION": "24",
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": "false",
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": "100000",
    "CE_NIVEL_LOG": "WARNING",
    "CE_CLAVE_COPIAS": "contrasena-de-las-copias-de-la-prueba",
    "CE_COPIAS_DIRECTORIO": "copias",
    "CE_COPIAS_HORA": "3",
    "CE_COPIAS_DIAS": "7",
}


@pytest_asyncio.fixture
async def cliente(mongo_uri: str) -> AsyncIterator[AsyncMongoClient[dict[str, Any]]]:
    conexion: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        yield conexion
    finally:
        await conexion.close()


def _script(*argumentos: str, mongo_uri: str, base: str) -> subprocess.CompletedProcess[str]:
    # En Windows, la salida de un proceso hijo por tubería va en la página de códigos ANSI.
    entorno = {
        **os.environ,
        **AJUSTES,
        "CE_MONGO_URI": mongo_uri,
        "CE_MONGO_BD": base,
        "PYTHONIOENCODING": "utf-8",
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argumentos],
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


@pytest.mark.asyncio
async def test_el_script_copia_y_restaura_en_una_base_vacia_con_la_integridad_comprobada(
    cliente: AsyncMongoClient[dict[str, Any]], mongo_uri: str, nombre_base: str, tmp_path: Path
) -> None:
    origen = cliente[nombre_base]
    await prepare_collections(origen)
    ahora = to_mongo_precision(datetime.now(UTC))
    await seed_catalog(origen, now=ahora)
    columnas = (ColumnDocument(name="Puntaje", scale="metrica", inferred=True),)  # type: ignore[arg-type]
    guardado = DatasetDocument(
        name="Anexo B.1",
        origin="manual",  # type: ignore[arg-type]
        owner="usuario:" + "b" * 24,
        columns=columnas,
        row_count=3,
        block_count=0,
        created_at=ahora,
        modified_at=ahora,
        expires_at=None,
    )
    await DatasetRepository(origen).create(guardado, [[62], [71], [68]])
    # Y el trabajo de una sesión anónima, que caduca a las 24 horas y no entra en la copia.
    anonimo = guardado.model_copy(
        update={"owner": "sesion:" + "a" * 64, "expires_at": ahora + timedelta(hours=24)}
    )
    await DatasetRepository(origen).create(anonimo, [[1], [2], [3]])

    archivo = tmp_path / "copias" / "ce_uda.zip"
    archivo.parent.mkdir()
    copia = await asyncio.to_thread(
        _script, "respaldar", "--archivo", str(archivo), mongo_uri=mongo_uri, base=nombre_base
    )
    assert copia.returncode == 0, copia.stderr
    assert "6 colecciones" in copia.stdout and archivo.exists()
    # RNF-PRI-07: lo que queda en el disco está cifrado, y no hay ninguna copia en claro.
    assert is_encrypted(archivo)
    assert not zipfile.is_zipfile(archivo)
    assert [ruta.name for ruta in archivo.parent.iterdir()] == [archivo.name]

    verificada = await asyncio.to_thread(
        _script, "verificar", "--archivo", str(archivo), mongo_uri=mongo_uri, base=nombre_base
    )
    assert verificada.returncode == 0, verificada.stderr

    restaurada = f"{nombre_base}_restaurada"
    restauracion = await asyncio.to_thread(
        _script,
        "restaurar",
        "--archivo",
        str(archivo),
        "--base",
        restaurada,
        mongo_uri=mongo_uri,
        base=nombre_base,
    )
    assert restauracion.returncode == 0, restauracion.stderr
    assert "integridad comprobada" in restauracion.stdout

    destino = cliente[restaurada]
    for coleccion in COLLECTIONS:
        # Todo lo que no caduca, byte a byte; lo que caduca no se copia (RNF-PRI-07, E-27).
        permanente = {"expiraEn": None}
        documentos_origen = [d async for d in origen[coleccion].find(permanente, sort=[("_id", 1)])]
        documentos_destino = [d async for d in destino[coleccion].find({}, sort=[("_id", 1)])]
        assert documentos_destino == documentos_origen, coleccion
        assert (
            await destino[coleccion].index_information()
            == await origen[coleccion].index_information()
        )
    assert await origen[DATASETS].count_documents({"expiraEn": {"$ne": None}}) > 0
    assert await destino[DATASETS].count_documents({"expiraEn": {"$ne": None}}) == 0
    ttl = (await destino[DATASETS].index_information())["caducidad"]
    assert (ttl["key"], ttl["expireAfterSeconds"]) == ([("expiraEn", 1)], 0)

    otra_vez = await asyncio.to_thread(
        _script,
        "restaurar",
        "--archivo",
        str(archivo),
        "--base",
        restaurada,
        mongo_uri=mongo_uri,
        base=nombre_base,
    )
    assert otra_vez.returncode == 1
    assert "no está vacía" in otra_vez.stderr


@pytest.mark.asyncio
async def test_sin_contrasena_no_se_escribe_ninguna_copia(
    cliente: AsyncMongoClient[dict[str, Any]], mongo_uri: str, nombre_base: str, tmp_path: Path
) -> None:
    """RNF-PRI-07: antes que una copia en claro, ninguna copia y un error que lo explica."""
    await prepare_collections(cliente[nombre_base])
    archivo = tmp_path / "sin-clave.zip"

    def sin_clave() -> subprocess.CompletedProcess[str]:
        entorno = {
            **os.environ,
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_CLAVE_COPIAS": "",
            "PYTHONIOENCODING": "utf-8",
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), "respaldar", "--archivo", str(archivo)],
            env=entorno,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )

    intento = await asyncio.to_thread(sin_clave)

    assert intento.returncode == 1
    assert "CE_CLAVE_COPIAS" in intento.stderr and "RNF-PRI-07" in intento.stderr
    assert not archivo.exists()
