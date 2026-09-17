"""Capa de persistencia contra un MongoDB efímero (E-15, Tabla 22, RNF-BDD-01 a RNF-BDD-05).

Cada prueba trabaja en una base de datos propia de un contenedor ``mongo:8.0.30`` que
arranca ``tests/conftest.py``. Comprueban lo que exige el prompt: las seis colecciones, el
índice TTL sobre la fecha de caducidad y su borrado efectivo, las consultas con modelos
tipados, el volcado del catálogo sin pisar las ediciones del administrador y la copia de
seguridad restaurada en una base vacía.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import zipfile
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from bson import ObjectId
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.capacity import MIB, MemoryBudget, ServerBusyError, dataset_memory, request_reservations
from app.repositories.backup import BackupError, create_backup, restore_backup
from app.repositories.catalog import load_catalog, save_catalog_entry, seed_catalog
from app.repositories.collections import (
    ANALYSES,
    AUDIT,
    CATALOG,
    COLLECTIONS,
    DATASETS,
    TUTORIAL,
    USERS,
    prepare_collections,
)
from app.repositories.datasets import DatasetRepository, split_into_blocks
from app.repositories.documents import ColumnDocument, DatasetDocument, to_mongo_precision
from app.repositories.tutorial import load_tutorial, save_tutorial_entry, seed_tutorial
from app.resources.anexo_d import ANEXO_D, glossary, interface_terms
from app.resources.recorrido import TOUR as RECORRIDO
from app.services.tutorial import glossary_seed, tutorial_seed
from core.catalog import CATALOG as NUCLEO
from core.models import CellValue

pytestmark = pytest.mark.integration

Db = AsyncDatabase[dict[str, Any]]

GLOSARIO = glossary()
TERMINOS_DE_LA_INTERFAZ = interface_terms()

PROPIETARIO = "sesion:" + "a" * 64
OTRO = "sesion:" + "b" * 64
PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip
FILAS_B1: list[list[CellValue]] = [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]


@pytest_asyncio.fixture
async def base(mongo_uri: str, nombre_base: str) -> AsyncIterator[Db]:
    cliente: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        yield cliente[nombre_base]
    finally:
        await cliente.close()


def _ahora() -> datetime:
    return to_mongo_precision(datetime.now(UTC))


def _conjunto(
    *,
    propietario: str = PROPIETARIO,
    creado: datetime | None = None,
    horas: int | None = 24,
    n_filas: int = 24,
    columnas: list[ColumnDocument] | None = None,
) -> DatasetDocument:
    creado = creado or _ahora()
    return DatasetDocument(
        name="Anexo B.1",
        origin="manual",  # type: ignore[arg-type]
        owner=propietario,
        columns=tuple(
            columnas
            or [
                ColumnDocument(name="Puntaje", scale="metrica", inferred=True),  # type: ignore[arg-type]
                ColumnDocument(name="Facultad", scale="nominal", inferred=True),  # type: ignore[arg-type]
            ]
        ),
        row_count=n_filas,
        block_count=0,
        created_at=creado,
        modified_at=creado,
        expires_at=None if horas is None else creado + timedelta(hours=horas),
    )


# ─────────────────────────────── colecciones e índices ───────────────────────────────


@pytest.mark.asyncio
async def test_la_preparacion_crea_las_seis_colecciones_de_la_tabla_22(base: Db) -> None:
    await prepare_collections(base)
    assert set(await base.list_collection_names()) == set(COLLECTIONS) == {
        "catalogo_estadisticos", "contenido_tutorial", "conjuntos_datos", "analisis", "usuarios", "auditoria",
    }  # fmt: skip


@pytest.mark.asyncio
async def test_el_indice_ttl_existe_sobre_la_fecha_de_caducidad_de_los_conjuntos(base: Db) -> None:
    """RNF-BDD-01 y RF-SES-02: el prompt pide comprobar el índice y su campo."""
    await prepare_collections(base)
    indices = await base[DATASETS].index_information()
    ttl = [indice for indice in indices.values() if "expireAfterSeconds" in indice]
    assert len(ttl) == 1
    assert (ttl[0]["key"], ttl[0]["expireAfterSeconds"]) == ([("expiraEn", 1)], 0)


@pytest.mark.asyncio
async def test_preparar_otra_vez_no_cambia_nada(base: Db) -> None:
    await prepare_collections(base)
    antes = {c: await base[c].index_information() for c in COLLECTIONS}
    await prepare_collections(base)
    assert {c: await base[c].index_information() for c in COLLECTIONS} == antes


@pytest.mark.asyncio
async def test_los_analisis_caducan_con_la_misma_politica_y_el_resto_tiene_sus_claves_unicas(
    base: Db,
) -> None:
    await prepare_collections(base)
    ttl_analisis = [
        i for i in (await base[ANALYSES].index_information()).values() if "expireAfterSeconds" in i
    ]
    assert [(i["key"], i["expireAfterSeconds"]) for i in ttl_analisis] == [([("expiraEn", 1)], 0)]
    unicos = {
        coleccion: sorted(
            tuple(i["key"])
            for i in (await base[coleccion].index_information()).values()
            if i.get("unique")
        )
        for coleccion in (CATALOG, TUTORIAL, USERS)
    }
    assert unicos == {
        CATALOG: [(("clave", 1),)],
        TUTORIAL: [(("tipo", 1), ("clave", 1))],
        USERS: [(("correo", 1),)],
    }
    assert AUDIT in await base.list_collection_names()


# ─────────────────────────────── caducidad (RF-SES-02) ───────────────────────────────


@pytest.mark.asyncio
async def test_el_indice_ttl_borra_el_conjunto_anonimo_caducado_y_respeta_el_guardado(
    base: Db,
) -> None:
    """El monitor TTL del contenedor pasa cada segundo: el borrado se ve en pocos segundos."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    hace_25_horas = _ahora() - timedelta(hours=25)
    caducado = await repositorio.create(_conjunto(creado=hace_25_horas), FILAS_B1)
    guardado = await repositorio.create(_conjunto(creado=hace_25_horas, horas=None), FILAS_B1)

    # Caducado aunque el monitor todavía no haya pasado: nunca se devuelve.
    assert await repositorio.get(str(caducado), PROPIETARIO, now=_ahora()) is None

    limite = asyncio.get_running_loop().time() + 30
    while await base[DATASETS].count_documents(
        {"$or": [{"_id": caducado}, {"conjuntoId": caducado}]}
    ):
        assert asyncio.get_running_loop().time() < limite, "el índice TTL no ha borrado el conjunto"
        await asyncio.sleep(0.5)
    assert await repositorio.get(str(guardado), PROPIETARIO, now=_ahora()) is not None


# ─────────────────────────────── conjuntos de datos ───────────────────────────────


@pytest.mark.asyncio
async def test_un_conjunto_se_guarda_y_solo_lo_recupera_su_propietario(base: Db) -> None:
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    documento = _conjunto()
    identificador = await repositorio.create(documento, FILAS_B1)

    guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None
    assert guardado.id == identificador
    assert guardado.document == replace_blocks(documento, 1)
    assert guardado.rows == tuple(tuple(fila) for fila in FILAS_B1)

    assert await repositorio.get(str(identificador), OTRO, now=_ahora()) is None
    assert await repositorio.get("no-es-un-identificador", PROPIETARIO, now=_ahora()) is None
    assert await repositorio.get(str(ObjectId()), PROPIETARIO, now=_ahora()) is None


def replace_blocks(documento: DatasetDocument, bloques: int) -> DatasetDocument:
    return DatasetDocument.model_validate({**documento.to_mongo(), "nBloques": bloques})


@pytest.mark.asyncio
async def test_un_propietario_que_no_es_una_huella_no_llega_a_consultarse(base: Db) -> None:
    """Consultas parametrizadas con tipos: un operador no puede ocupar el lugar del propietario."""
    repositorio = DatasetRepository(base)
    identificador = str(ObjectId())
    for intruso in ({"$ne": ""}, "sesion:.*", ""):
        with pytest.raises(ValueError, match="propietario"):
            await repositorio.get(identificador, intruso, now=_ahora())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_los_textos_con_operadores_se_guardan_tal_cual(base: Db) -> None:
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    columnas = [ColumnDocument(name="$where", scale="nominal", inferred=True)]  # type: ignore[arg-type]
    documento = _conjunto(columnas=columnas, n_filas=2).model_copy()
    documento = DatasetDocument.model_validate({**documento.to_mongo(), "nombre": '{"$ne": ""}'})
    identificador = await repositorio.create(documento, [["{'$gt': ''}"], ["a.b"]])
    guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None
    assert (guardado.document.name, guardado.rows) == ('{"$ne": ""}', (("{'$gt': ''}",), ("a.b",)))


@pytest.mark.asyncio
async def test_cien_mil_filas_y_cincuenta_columnas_se_reparten_en_bloques(base: Db) -> None:
    """RNF-REN-02: bastante más de los 16 MB que admite un documento de MongoDB."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    columnas = [ColumnDocument(name=f"V{j:02d}", scale="metrica", inferred=True) for j in range(50)]  # type: ignore[arg-type]
    filas = [[i * 50 + j + 0.5 for j in range(50)] for i in range(100_000)]
    identificador = await repositorio.create(_conjunto(columnas=columnas, n_filas=100_000), filas)
    guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None
    assert guardado.document.block_count >= 2
    assert len(guardado.rows) == 100_000
    assert guardado.rows[0][0] == 0.5 and guardado.rows[-1][-1] == 99_999 * 50 + 49.5


@pytest.mark.asyncio
async def test_cargar_un_conjunto_grande_reserva_su_memoria(base: Db) -> None:
    """RNF-REN-04, medido con 20 cálculos a la vez sobre 100 000 filas: cada carga ocupa
    memoria, y se reserva antes de traer las filas. La devuelve la petición al terminar."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    columnas = [ColumnDocument(name=f"V{j}", scale="metrica", inferred=True) for j in range(4)]  # type: ignore[arg-type]
    filas: list[list[CellValue]] = [[i, i + 1, i + 2, i + 3] for i in range(30_000)]
    identificador = await repositorio.create(_conjunto(columnas=columnas, n_filas=30_000), filas)
    presupuesto = MemoryBudget(512 * MIB, wait_seconds=1)
    async with request_reservations(presupuesto):
        guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
        durante = presupuesto.available
    assert guardado is not None
    assert durante == presupuesto.total - dataset_memory(30_000, 4) < presupuesto.total
    assert presupuesto.available == presupuesto.total


@pytest.mark.asyncio
async def test_cargar_un_conjunto_pequeno_no_reserva_nada(base: Db) -> None:
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    identificador = await repositorio.create(_conjunto(), FILAS_B1)
    presupuesto = MemoryBudget(512 * MIB, wait_seconds=0.05)
    presupuesto.borrow(presupuesto.total)
    async with request_reservations(presupuesto):
        guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None


@pytest.mark.asyncio
async def test_sin_memoria_libre_un_conjunto_grande_no_se_carga(base: Db) -> None:
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    columnas = [ColumnDocument(name=f"V{j}", scale="metrica", inferred=True) for j in range(4)]  # type: ignore[arg-type]
    filas: list[list[CellValue]] = [[i, i, i, i] for i in range(30_000)]
    await repositorio.create(_conjunto(columnas=columnas, n_filas=30_000), filas)
    presupuesto = MemoryBudget(512 * MIB, wait_seconds=0.05)
    presupuesto.borrow(presupuesto.total)
    with pytest.raises(ServerBusyError):
        async with request_reservations(presupuesto):
            await repositorio.latest(PROPIETARIO, now=_ahora())


def test_los_bloques_cubren_todas_las_filas_en_orden_y_caben_en_su_presupuesto() -> None:
    filas: list[list[CellValue]] = [[i, "x" * (i % 7)] for i in range(1000)]
    bloques = split_into_blocks(filas, max_bytes=2_000)
    assert len(bloques) > 1
    assert [fila for _, filas_bloque in bloques for fila in filas_bloque] == filas
    assert [inicio for inicio, _ in bloques] == [
        sum(len(b) for _, b in bloques[:k]) for k in range(len(bloques))
    ]


def test_una_fila_que_no_cabe_en_ningun_documento_se_rechaza() -> None:
    with pytest.raises(ValueError, match="16 MB"):
        split_into_blocks([["x" * (17 * 1024 * 1024)]], max_bytes=8 * 1024 * 1024)


@pytest.mark.asyncio
async def test_modificar_las_columnas_prorroga_la_caducidad_de_metadatos_y_bloques(
    base: Db,
) -> None:
    """RF-SES-02: 24 horas desde la última modificación."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    hace_una_hora = _ahora() - timedelta(hours=1)
    identificador = await repositorio.create(_conjunto(creado=hace_una_hora), FILAS_B1)
    ahora = _ahora()
    nuevas = (
        ColumnDocument(name="Puntaje", scale="nominal", inferred=False),  # type: ignore[arg-type]
        ColumnDocument(name="Facultad", scale="nominal", inferred=True),  # type: ignore[arg-type]
    )
    assert await repositorio.update_columns(
        identificador,
        PROPIETARIO,
        nuevas,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None
    assert (guardado.document.columns, guardado.document.modified_at) == (nuevas, ahora)
    caducidades = {
        d["expiraEn"]
        async for d in base[DATASETS].find(
            {"$or": [{"_id": identificador}, {"conjuntoId": identificador}]}
        )
    }
    assert caducidades == {ahora + timedelta(hours=24)}
    assert guardado.document.block_count > 1
    assert not await repositorio.update_columns(
        identificador, OTRO, nuevas, modified_at=ahora, expires_at=ahora + timedelta(hours=24)
    )


@pytest.mark.asyncio
async def test_sustituir_el_contenido_reescribe_los_bloques_y_prorroga_la_caducidad(
    base: Db,
) -> None:
    """E-18: la rejilla guarda cada edición en el mismo conjunto, con su identificador.

    Sin transacciones, el orden hace de transacción: los bloques nuevos se escriben con otra
    generación, los metadatos pasan a ella en una sola escritura condicionada y solo después
    se borran los bloques de la generación anterior.
    """
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=100)
    hace_una_hora = _ahora() - timedelta(hours=1)
    identificador = await repositorio.create(_conjunto(creado=hace_una_hora), FILAS_B1)
    antes = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert antes is not None and antes.document.generation is None

    columnas = (ColumnDocument(name="Puntaje", scale="metrica", inferred=True),)  # type: ignore[arg-type]
    filas: list[list[CellValue]] = [[p] for p in PUNTAJE[:10]]
    ahora = _ahora()
    nuevo = await repositorio.replace(
        identificador,
        PROPIETARIO,
        columns=columnas,
        rows=filas,
        expected_generation=None,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert nuevo is not None and nuevo.generation is not None

    despues = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert despues is not None
    assert (despues.document.columns, despues.document.row_count, despues.rows) == (
        columnas,
        10,
        tuple(tuple(fila) for fila in filas),
    )
    assert (despues.document.created_at, despues.document.modified_at) == (hace_una_hora, ahora)
    bloques = [d async for d in base[DATASETS].find({"conjuntoId": identificador})]
    assert len(bloques) == despues.document.block_count > 1
    assert {b["generacion"] for b in bloques} == {nuevo.generation}
    assert {b["expiraEn"] for b in bloques} == {ahora + timedelta(hours=24)}


@pytest.mark.asyncio
async def test_sustituir_desde_una_generacion_que_ya_no_es_la_actual_no_escribe_nada(
    base: Db,
) -> None:
    """Dos pestañas de la misma sesión: la segunda escritura sobre lo ya cambiado se rechaza."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    identificador = await repositorio.create(_conjunto(), FILAS_B1)
    columnas = _conjunto().columns
    ahora = _ahora()
    primera = await repositorio.replace(
        identificador,
        PROPIETARIO,
        columns=columnas,
        rows=FILAS_B1[:5],
        expected_generation=None,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert primera is not None
    segunda = await repositorio.replace(
        identificador,
        PROPIETARIO,
        columns=columnas,
        rows=FILAS_B1[:3],
        expected_generation=None,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert segunda is None
    ajena = await repositorio.replace(
        identificador,
        OTRO,
        columns=columnas,
        rows=FILAS_B1[:3],
        expected_generation=primera.generation,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert ajena is None
    guardado = await repositorio.get(str(identificador), PROPIETARIO, now=_ahora())
    assert guardado is not None and guardado.document.row_count == 5
    generaciones = {
        d["generacion"] async for d in base[DATASETS].find({"conjuntoId": identificador})
    }
    assert generaciones == {primera.generation}


@pytest.mark.asyncio
async def test_cada_sustitucion_avanza_la_fecha_de_modificacion(base: Db) -> None:
    """Dos ediciones en el mismo milisegundo no pueden dejar la misma fecha: el identificador
    de un análisis depende de ella (E-16)."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    identificador = await repositorio.create(_conjunto(), FILAS_B1)
    ahora = _ahora()
    generacion = None
    fechas = []
    for tamano in (4, 3):
        documento = await repositorio.replace(
            identificador,
            PROPIETARIO,
            columns=_conjunto().columns,
            rows=FILAS_B1[:tamano],
            expected_generation=generacion,
            modified_at=ahora,
            expires_at=ahora + timedelta(hours=24),
        )
        assert documento is not None
        generacion = documento.generation
        fechas.append(documento.modified_at)
    assert fechas[1] == fechas[0] + timedelta(milliseconds=1)


@pytest.mark.asyncio
async def test_el_conjunto_de_la_rejilla_es_el_ultimo_que_ha_modificado_su_propietario(
    base: Db,
) -> None:
    """RF-DAT-09: al recargar la pantalla, la rejilla muestra el conjunto más reciente de la sesión."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base)
    ahora = _ahora()
    assert await repositorio.latest(PROPIETARIO, now=ahora) is None
    antiguo = await repositorio.create(_conjunto(creado=ahora - timedelta(hours=2)), FILAS_B1)
    reciente = await repositorio.create(
        _conjunto(creado=ahora - timedelta(hours=1), n_filas=2), FILAS_B1[:2]
    )
    await repositorio.create(_conjunto(propietario=OTRO, creado=ahora, n_filas=1), FILAS_B1[:1])
    await repositorio.create(
        _conjunto(creado=ahora - timedelta(hours=30), horas=24, n_filas=1), FILAS_B1[:1]
    )

    ultimo = await repositorio.latest(PROPIETARIO, now=_ahora())
    assert ultimo is not None and (ultimo.id, len(ultimo.rows)) == (reciente, 2)

    await repositorio.replace(
        antiguo,
        PROPIETARIO,
        columns=_conjunto().columns,
        rows=FILAS_B1[:3],
        expected_generation=None,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    ultimo = await repositorio.latest(PROPIETARIO, now=_ahora())
    assert ultimo is not None and (ultimo.id, len(ultimo.rows)) == (antiguo, 3)


@pytest.mark.asyncio
async def test_eliminar_un_conjunto_borra_sus_bloques_y_sus_analisis(base: Db) -> None:
    """PR-5: de forma inmediata e irreversible, con todos sus análisis."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    identificador = await repositorio.create(_conjunto(), FILAS_B1)
    ajeno = await repositorio.create(_conjunto(propietario=OTRO), FILAS_B1)
    await base[ANALYSES].insert_many(
        [
            {"conjuntoId": identificador, "propietario": PROPIETARIO},
            {"conjuntoId": ajeno, "propietario": OTRO},
        ]
    )

    assert not await repositorio.delete(str(identificador), OTRO)
    assert await repositorio.delete(str(identificador), PROPIETARIO)
    assert (
        await base[DATASETS].count_documents(
            {"$or": [{"_id": identificador}, {"conjuntoId": identificador}]}
        )
        == 0
    )
    assert await base[ANALYSES].count_documents({"conjuntoId": identificador}) == 0
    assert await base[ANALYSES].count_documents({"conjuntoId": ajeno}) == 1
    assert not await repositorio.delete(str(identificador), PROPIETARIO)


# ─────────── lo que se conserva de una cuenta (decisión 16 y CU-11 del E-28) ───────────
#
# Guardar un análisis conservaba el conjunto de la rejilla, que se sigue editando, vaciando y
# sustituyendo: lo fijaban «editar el conjunto de un análisis guardado no le pone caducidad», «un
# análisis guardado mientras se edita su conjunto no lo deja caducar» y «liberar un conjunto le
# devuelve la caducidad». CU-11 pide restaurar el conjunto «tal como se guardaron»: se conserva
# una copia de los datos del análisis, que la rejilla no toca.

CUENTA = "usuario:" + "c" * 24
OTRA_CUENTA = "usuario:" + "d" * 24


async def _analisis_de_la_cuenta(base: Db, conjunto: ObjectId, *, nombre: str | None) -> None:
    """Un análisis de la cuenta sobre el conjunto: guardado con su nombre, o sin guardar."""
    await base[ANALYSES].insert_one(
        {"tipo": "analisis", "conjuntoId": conjunto, "propietario": CUENTA, "nombre": nombre}
    )


async def _caducidades(base: Db, conjunto: ObjectId) -> set[datetime | None]:
    """La caducidad de los metadatos y de los bloques de un conjunto."""
    return {
        documento["expiraEn"]
        async for documento in base[DATASETS].find(
            {"$or": [{"_id": conjunto}, {"conjuntoId": conjunto}]}
        )
    }


async def _documentos(base: Db, conjunto: ObjectId) -> int:
    """Cuántos documentos quedan de un conjunto: metadatos y bloques."""
    return await base[DATASETS].count_documents(
        {"$or": [{"_id": conjunto}, {"conjuntoId": conjunto}]}
    )


async def _con_copia(repositorio: DatasetRepository) -> tuple[ObjectId, ObjectId]:
    """Un conjunto de la cuenta y la copia guardada de sus datos, ya sin caducidad."""
    conjunto = await repositorio.create(
        _conjunto(propietario=CUENTA, creado=_ahora() - timedelta(hours=1)), FILAS_B1
    )
    leido = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert leido is not None
    ahora = _ahora()
    copia = await repositorio.save_copy(
        conjunto,
        CUENTA,
        modified_at=leido.document.modified_at,
        name="Guardado",
        now=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert copia is not None
    assert await repositorio.keep_saved(copia, CUENTA)
    return conjunto, copia


@pytest.mark.asyncio
async def test_una_copia_guardada_tiene_las_filas_de_su_version_y_no_es_la_de_la_rejilla(
    base: Db,
) -> None:
    """CU-11, paso 2: el conjunto se almacena tal como está, con todos sus bloques de filas."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(
        _conjunto(propietario=CUENTA, creado=_ahora() - timedelta(hours=1)), FILAS_B1
    )
    original = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert original is not None and original.document.block_count > 1
    ahora = _ahora()
    caduca = ahora + timedelta(hours=24)

    copia = await repositorio.save_copy(
        conjunto,
        CUENTA,
        modified_at=original.document.modified_at,
        name="Guardado",
        now=ahora,
        expires_at=caduca,
    )

    assert copia is not None and copia != conjunto
    leida = await repositorio.get(str(copia), CUENTA, now=_ahora())
    assert leida is not None
    assert (leida.rows, leida.document.columns) == (original.rows, original.document.columns)
    assert (leida.document.name, leida.document.saved_from) == ("Guardado", conjunto)
    assert leida.document.modified_at == original.document.modified_at
    assert leida.document.block_count == original.document.block_count
    # Caduca hasta que se guarde el análisis: un guardado interrumpido no deja nada para siempre.
    assert await _caducidades(base, copia) == {caduca}
    # La rejilla sigue con su conjunto, intacto: una copia guardada nunca es la abierta.
    ultimo = await repositorio.latest(CUENTA, now=_ahora())
    assert ultimo is not None and (ultimo.id, ultimo.rows) == (conjunto, original.rows)


@pytest.mark.asyncio
async def test_sin_la_version_de_los_datos_del_analisis_no_se_copia_nada(base: Db) -> None:
    """CU-11, paso 2: si los datos han cambiado desde el cálculo, o no son de la cuenta, no hay
    copia; y sin cuenta no se guarda nada (RF-SES-05)."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(_conjunto(propietario=CUENTA), FILAS_B1)
    anonimo = await repositorio.create(_conjunto(), FILAS_B1)
    original = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert original is not None
    version = original.document.modified_at
    ahora = _ahora()
    caduca = ahora + timedelta(hours=24)
    antes = await base[DATASETS].count_documents({})

    casos: list[tuple[ObjectId, str, datetime | None]] = [
        (conjunto, CUENTA, version - timedelta(milliseconds=1)),
        (conjunto, CUENTA, None),
        (conjunto, OTRA_CUENTA, version),
        (ObjectId(), CUENTA, version),
        (anonimo, PROPIETARIO, version),
    ]
    for fuente, propietario, modificado in casos:
        copia = await repositorio.save_copy(
            fuente, propietario, modified_at=modificado, name="No", now=ahora, expires_at=caduca
        )
        assert copia is None, (fuente, propietario, modificado)
    assert await base[DATASETS].count_documents({}) == antes


@pytest.mark.asyncio
async def test_guardar_otra_vez_con_los_mismos_datos_reutiliza_su_copia(base: Db) -> None:
    """PR-5: dos análisis guardados con los mismos datos comparten una copia, y uno calculado
    sobre la propia copia se guarda con ella. Con los datos editados, la copia es otra."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto, primera = await _con_copia(repositorio)
    leido = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert leido is not None
    ahora = _ahora()
    caduca = ahora + timedelta(hours=24)

    for fuente in (conjunto, primera):
        otra = await repositorio.save_copy(
            fuente,
            CUENTA,
            modified_at=leido.document.modified_at,
            name="Otro",
            now=ahora,
            expires_at=caduca,
        )
        assert otra == primera, fuente
    assert await base[DATASETS].count_documents({"tipo": "conjunto", "guardadoDe": conjunto}) == 1

    editado = await repositorio.replace(
        conjunto,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:10],
        expected_generation=None,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    assert editado is not None
    nueva = await repositorio.save_copy(
        conjunto,
        CUENTA,
        modified_at=editado.modified_at,
        name="Editado",
        now=_ahora(),
        expires_at=caduca,
    )
    assert nueva is not None and nueva != primera
    for copia, filas in ((primera, 24), (nueva, 10)):
        leida = await repositorio.get(str(copia), CUENTA, now=_ahora())
        assert leida is not None and len(leida.rows) == filas


@pytest.mark.asyncio
async def test_una_copia_guardada_no_se_edita(base: Db) -> None:
    """CU-11, paso 4: lo guardado se restaura tal como se guardó."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    _, copia = await _con_copia(repositorio)
    antes = await repositorio.get(str(copia), CUENTA, now=_ahora())
    assert antes is not None

    sustituida = await repositorio.replace(
        copia,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:3],
        expected_generation=antes.document.generation,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    otras_columnas = tuple(
        columna.model_copy(update={"name": f"Otra {columna.name}"})
        for columna in antes.document.columns
    )
    cambiada = await repositorio.update_columns(
        copia,
        CUENTA,
        otras_columnas,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )

    assert sustituida is None and not cambiada
    assert await repositorio.get(str(copia), CUENTA, now=_ahora()) == antes
    assert await _caducidades(base, copia) == {None}


@pytest.mark.asyncio
async def test_conservar_una_copia_le_quita_la_caducidad_a_ella_y_a_sus_bloques(base: Db) -> None:
    """Decisión 16: lo guardado se conserva hasta que su dueño lo borre; solo una copia guardada."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto, copia = await _con_copia(repositorio)

    assert await _caducidades(base, copia) == {None}
    assert await repositorio.keep_saved(copia, CUENTA)
    assert not await repositorio.keep_saved(conjunto, CUENTA)
    assert None not in await _caducidades(base, conjunto)
    assert not await repositorio.keep_saved(copia, OTRA_CUENTA)
    assert not await repositorio.keep_saved(ObjectId(), CUENTA)


@pytest.mark.asyncio
async def test_abrir_una_copia_crea_el_conjunto_de_la_rejilla_sin_tocarla(base: Db) -> None:
    """CU-11, paso 4: se restaura el conjunto en la rejilla, que lo edita sin tocar lo guardado."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto, copia = await _con_copia(repositorio)
    guardada = await repositorio.get(str(copia), CUENTA, now=_ahora())
    assert guardada is not None
    ahora = _ahora()
    caduca = ahora + timedelta(hours=24)

    abierto = await repositorio.open_saved(copia, CUENTA, now=ahora, expires_at=caduca)

    assert abierto is not None and abierto not in {conjunto, copia}
    leido = await repositorio.get(str(abierto), CUENTA, now=_ahora())
    assert leido is not None
    assert (leido.rows, leido.document.columns) == (guardada.rows, guardada.document.columns)
    assert leido.document.saved_from is None
    assert (leido.document.created_at, leido.document.modified_at) == (ahora, ahora)
    assert await _caducidades(base, abierto) == {caduca}
    ultimo = await repositorio.latest(CUENTA, now=_ahora())
    assert ultimo is not None and ultimo.id == abierto

    editado = await repositorio.replace(
        abierto,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:2],
        expected_generation=leido.document.generation,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    assert editado is not None
    assert await repositorio.get(str(copia), CUENTA, now=_ahora()) == guardada
    assert await repositorio.open_saved(ObjectId(), CUENTA, now=ahora, expires_at=caduca) is None
    assert await repositorio.open_saved(copia, OTRA_CUENTA, now=ahora, expires_at=caduca) is None


@pytest.mark.asyncio
async def test_descartar_una_copia_solo_la_borra_si_ya_no_respalda_ningun_guardado(
    base: Db,
) -> None:
    """Decisión 16 y PR-5: al borrar el último análisis guardado con unos datos, su copia se borra
    entera, con los análisis sin guardar calculados sobre ella; la de la rejilla, nunca."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto, copia = await _con_copia(repositorio)
    await _analisis_de_la_cuenta(base, copia, nombre="Queda otro")
    await _analisis_de_la_cuenta(base, copia, nombre=None)

    assert not await repositorio.discard_saved(copia, CUENTA)
    assert await _documentos(base, copia) > 1

    await base[ANALYSES].delete_one({"nombre": "Queda otro"})
    assert not await repositorio.discard_saved(copia, OTRA_CUENTA)
    assert await repositorio.discard_saved(copia, CUENTA)
    assert await _documentos(base, copia) == 0
    assert await base[ANALYSES].count_documents({"conjuntoId": copia}) == 0

    await _analisis_de_la_cuenta(base, conjunto, nombre=None)
    assert not await repositorio.discard_saved(conjunto, CUENTA)
    assert await repositorio.get(str(conjunto), CUENTA, now=_ahora()) is not None


# ──────────── conjuntos de datos guardados con nombre propio (RF-SES-05, WP-B) ────────────
#
# Hasta WP-B, un conjunto solo se guardaba como copia de los datos de un análisis guardado. Ahora se
# guarda también por sí mismo, con su nombre: es la misma copia, marcada con «guardadoEn». Unos
# mismos datos se conservan una sola vez, los guarde la cuenta como conjunto, con sus análisis o de
# las dos maneras, y la copia se borra cuando ya no la usa nada guardado.


async def _guardar_con_nombre(
    base: Db, repositorio: DatasetRepository, conjunto: ObjectId, nombre: str
) -> Any:
    """Lo que hace «Guardar datos»: la versión que muestra la rejilla, con un nombre."""
    leido = await base[DATASETS].find_one({"_id": conjunto})
    assert leido is not None
    ahora = _ahora()
    return await repositorio.save_named(
        conjunto,
        CUENTA,
        generation=leido["generacion"],
        name=nombre,
        now=ahora,
        expires_at=ahora + timedelta(hours=24),
    )


@pytest.mark.asyncio
async def test_guardar_un_conjunto_con_nombre_conserva_una_copia_de_lo_que_muestra_la_rejilla(
    base: Db,
) -> None:
    """RF-SES-05: se guarda la versión que muestra la rejilla, con todos sus bloques, en una copia sin
    caducidad y con su nombre. La rejilla sigue con su conjunto, que caduca y se edita sin tocarla."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(
        _conjunto(propietario=CUENTA, creado=_ahora() - timedelta(hours=1)), FILAS_B1
    )
    original = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert original is not None and original.document.block_count > 1

    guardado = await _guardar_con_nombre(base, repositorio, conjunto, "Encuesta de septiembre")

    assert guardado is not None and guardado.id != conjunto
    documento = guardado.document
    assert (documento.name, documento.saved_from, documento.expires_at) == (
        "Encuesta de septiembre",
        conjunto,
        None,
    )
    assert documento.saved_at is not None and documento.saved_at >= original.document.modified_at
    assert await _caducidades(base, guardado.id) == {None}
    copia = await repositorio.get(str(guardado.id), CUENTA, now=_ahora())
    assert copia is not None
    assert (copia.rows, copia.document.columns) == (original.rows, original.document.columns)
    assert [s.id for s in await repositorio.saved_datasets(CUENTA, now=_ahora())] == [guardado.id]
    listado = await repositorio.saved_dataset(str(guardado.id), CUENTA, now=_ahora())
    assert listado is not None and listado.document == documento

    ultimo = await repositorio.latest(CUENTA, now=_ahora())
    assert ultimo is not None and (ultimo.id, ultimo.rows) == (conjunto, original.rows)
    assert None not in await _caducidades(base, conjunto)
    editado = await repositorio.replace(
        conjunto,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:3],
        expected_generation=None,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    assert editado is not None
    assert await repositorio.get(str(guardado.id), CUENTA, now=_ahora()) == copia


@pytest.mark.asyncio
async def test_sin_la_version_que_muestra_la_rejilla_o_sin_cuenta_no_se_guarda_ningun_conjunto(
    base: Db,
) -> None:
    """RF-SES-05: solo lo de una cuenta, y solo la versión que se ve. Si otra pestaña ha cambiado los
    datos, o el conjunto no es de la cuenta, no es uno de trabajo o no existe, no se escribe nada."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(_conjunto(propietario=CUENTA), FILAS_B1)
    anonimo = await repositorio.create(_conjunto(), FILAS_B1)
    guardado = await _guardar_con_nombre(base, repositorio, conjunto, "Guardado")
    assert guardado is not None
    editado = await repositorio.replace(
        conjunto,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:10],
        expected_generation=None,
        modified_at=_ahora(),
        expires_at=_ahora() + timedelta(hours=24),
    )
    assert editado is not None and editado.generation is not None
    antes = await base[DATASETS].count_documents({})
    ahora = _ahora()

    casos: list[tuple[ObjectId, str, ObjectId | None]] = [
        (conjunto, CUENTA, None),
        (conjunto, CUENTA, ObjectId()),
        (conjunto, OTRA_CUENTA, editado.generation),
        (anonimo, PROPIETARIO, None),
        (guardado.id, CUENTA, None),
        (ObjectId(), CUENTA, None),
    ]
    for fuente, propietario, generacion in casos:
        otro = await repositorio.save_named(
            fuente,
            propietario,
            generation=generacion,
            name="No",
            now=ahora,
            expires_at=ahora + timedelta(hours=24),
        )
        assert otro is None, (fuente, propietario, generacion)
    assert await base[DATASETS].count_documents({}) == antes
    assert await repositorio.saved_datasets(OTRA_CUENTA, now=_ahora()) == []
    assert await repositorio.saved_dataset(str(guardado.id), OTRA_CUENTA, now=_ahora()) is None
    assert await repositorio.saved_dataset(str(conjunto), CUENTA, now=_ahora()) is None


@pytest.mark.asyncio
async def test_unos_mismos_datos_se_guardan_una_sola_vez(base: Db) -> None:
    """PR-5 y CU-11: guardar otra vez la misma versión devuelve lo ya guardado, con su nombre. Los datos
    de un análisis guardado antes pasan a estar guardados con nombre, sin otra copia; y un análisis
    guardado después con esos datos usa la del conjunto."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto, copia_del_analisis = await _con_copia(repositorio)

    primero = await _guardar_con_nombre(base, repositorio, conjunto, "Con nombre")
    segundo = await _guardar_con_nombre(base, repositorio, conjunto, "Otro nombre")

    assert primero is not None and segundo is not None
    assert primero.id == segundo.id == copia_del_analisis
    assert segundo.document.name == "Con nombre"
    assert await base[DATASETS].count_documents({"tipo": "conjunto", "guardadoDe": conjunto}) == 1
    leido = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert leido is not None
    ahora = _ahora()
    del_analisis = await repositorio.save_copy(
        conjunto,
        CUENTA,
        modified_at=leido.document.modified_at,
        name="Un análisis",
        now=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert del_analisis == primero.id
    guardado = await repositorio.saved_dataset(str(primero.id), CUENTA, now=_ahora())
    assert guardado is not None and guardado.document.name == "Con nombre"


@pytest.mark.asyncio
async def test_eliminar_un_conjunto_guardado_que_no_usa_ningun_analisis_lo_borra_entero(
    base: Db,
) -> None:
    """RF-SES-05 y PR-5: con sus bloques y con los análisis sin guardar calculados sobre él. La rejilla
    no se toca, y lo de otra cuenta no se borra."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(_conjunto(propietario=CUENTA), FILAS_B1)
    guardado = await _guardar_con_nombre(base, repositorio, conjunto, "Para borrar")
    assert guardado is not None
    await _analisis_de_la_cuenta(base, guardado.id, nombre=None)

    assert await repositorio.forget_named(str(guardado.id), OTRA_CUENTA) is None
    assert await repositorio.forget_named(str(conjunto), CUENTA) is None
    assert await repositorio.forget_named("no-es-un-identificador", CUENTA) is None
    olvidado = await repositorio.forget_named(str(guardado.id), CUENTA)

    assert olvidado is not None and not olvidado.kept
    assert olvidado.document.name == "Para borrar"
    assert await _documentos(base, guardado.id) == 0
    assert await base[ANALYSES].count_documents({"conjuntoId": guardado.id}) == 0
    assert await repositorio.saved_datasets(CUENTA, now=_ahora()) == []
    assert await repositorio.forget_named(str(guardado.id), CUENTA) is None
    assert await repositorio.get(str(conjunto), CUENTA, now=_ahora()) is not None


@pytest.mark.asyncio
async def test_eliminar_un_conjunto_guardado_que_usa_un_analisis_guardado_conserva_sus_datos(
    base: Db,
) -> None:
    """WP-B: el conjunto deja de estar guardado con nombre, pero sus datos se conservan, sin caducidad,
    con el análisis guardado que los usa, que así se sigue abriendo y recalculando (CU-11). Al borrar
    ese análisis, la copia sobra y se descarta como la de cualquier otro."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(_conjunto(propietario=CUENTA), FILAS_B1)
    guardado = await _guardar_con_nombre(base, repositorio, conjunto, "Con un análisis")
    assert guardado is not None
    await _analisis_de_la_cuenta(base, guardado.id, nombre="Media del puntaje")
    # Mientras está guardado con nombre, borrar su último análisis no lo descarta.
    assert not await repositorio.discard_saved(guardado.id, CUENTA)

    olvidado = await repositorio.forget_named(str(guardado.id), CUENTA)

    assert olvidado is not None and olvidado.kept
    assert await repositorio.saved_datasets(CUENTA, now=_ahora()) == []
    assert await repositorio.saved_dataset(str(guardado.id), CUENTA, now=_ahora()) is None
    copia = await repositorio.get(str(guardado.id), CUENTA, now=_ahora())
    assert copia is not None and len(copia.rows) == 24
    assert (copia.document.saved_at, copia.document.saved_from) == (None, conjunto)
    assert await _caducidades(base, guardado.id) == {None}

    await base[ANALYSES].delete_one({"nombre": "Media del puntaje"})
    assert await repositorio.discard_saved(guardado.id, CUENTA)
    assert await _documentos(base, guardado.id) == 0


@pytest.mark.asyncio
async def test_abrir_un_conjunto_guardado_crea_uno_de_trabajo_que_no_esta_guardado(
    base: Db,
) -> None:
    """RF-SES-05 y CU-11, paso 4: «Abrir» lleva a la rejilla un conjunto de trabajo nuevo con los datos
    guardados, que caduca y se edita, y no aparece entre los guardados."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await repositorio.create(_conjunto(propietario=CUENTA), FILAS_B1)
    guardado = await _guardar_con_nombre(base, repositorio, conjunto, "Para abrir")
    assert guardado is not None
    ahora = _ahora()
    caduca = ahora + timedelta(hours=24)

    abierto = await repositorio.open_saved(guardado.id, CUENTA, now=ahora, expires_at=caduca)

    assert abierto is not None and abierto not in {conjunto, guardado.id}
    leido = await repositorio.get(str(abierto), CUENTA, now=_ahora())
    assert leido is not None and len(leido.rows) == 24
    assert (leido.document.name, leido.document.saved_at, leido.document.saved_from) == (
        "Para abrir",
        None,
        None,
    )
    assert await _caducidades(base, abierto) == {caduca}
    assert [s.id for s in await repositorio.saved_datasets(CUENTA, now=_ahora())] == [guardado.id]
    ultimo = await repositorio.latest(CUENTA, now=_ahora())
    assert ultimo is not None and ultimo.id == abierto


@pytest.mark.asyncio
async def test_la_rejilla_de_una_cuenta_sin_analisis_guardados_caduca_como_sin_cuenta(
    base: Db,
) -> None:
    """Decisión 16: a las 24 horas de su última modificación. Un análisis sin guardar no la retiene."""
    await prepare_collections(base)
    repositorio = DatasetRepository(base, block_bytes=300)
    hace_una_hora = _ahora() - timedelta(hours=1)
    conjunto = await repositorio.create(
        _conjunto(propietario=CUENTA, creado=hace_una_hora), FILAS_B1
    )
    await _analisis_de_la_cuenta(base, conjunto, nombre=None)

    ahora = _ahora()
    nuevo = await repositorio.replace(
        conjunto,
        CUENTA,
        columns=_conjunto().columns,
        rows=FILAS_B1[:10],
        expected_generation=None,
        modified_at=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert nuevo is not None and nuevo.expires_at == ahora + timedelta(hours=24)
    assert await _caducidades(base, conjunto) == {ahora + timedelta(hours=24)}


# ─────────────────────────────── catálogo ───────────────────────────────


@pytest.mark.asyncio
async def test_el_volcado_del_catalogo_inserta_todas_las_medidas_del_nucleo(base: Db) -> None:
    await prepare_collections(base)
    informe = await seed_catalog(base, now=_ahora())
    assert (informe.inserted, informe.updated, informe.kept) == (len(NUCLEO), 0, 0)
    catalogo = await load_catalog(base)
    assert set(catalogo) == set(NUCLEO)
    assert catalogo["media"].definition == NUCLEO["media"].definition

    otra_vez = await seed_catalog(base, now=_ahora())
    assert (otra_vez.inserted, otra_vez.updated) == (0, 0)


@pytest.mark.asyncio
async def test_el_volcado_no_pisa_una_edicion_del_administrador_y_actualiza_lo_no_editado(
    base: Db,
) -> None:
    await prepare_collections(base)
    await seed_catalog(base, now=_ahora())
    editada = "Promedio de los valores, explicado por el administrador."
    await base[CATALOG].update_one({"clave": "media"}, {"$set": {"definicion": editada}})

    # El núcleo cambia los textos de la media y de la mediana en una versión posterior.
    nuevas = [
        replace(entrada, definition=entrada.definition + " Texto revisado.")
        if entrada.key in {"media", "mediana"}
        else entrada
        for entrada in NUCLEO.values()
    ]
    informe = await seed_catalog(base, entries=nuevas, now=_ahora())
    assert (informe.inserted, informe.updated, informe.kept) == (0, 1, 1)
    catalogo = await load_catalog(base)
    assert catalogo["media"].definition == editada
    assert catalogo["mediana"].definition.endswith("Texto revisado.")


@pytest.mark.asyncio
@pytest.mark.parametrize("campo", ["name", "definition", "reference"])
async def test_una_medida_con_un_texto_en_blanco_no_se_escribe(base: Db, campo: str) -> None:
    """RNF-BDD-03: el documento se valida antes de escribirlo, no al leerlo.

    El E-30 encontró que una referencia en blanco se escribía: el documento que quedaba no lo
    admitía su modelo, y desde ese momento fallaban todas las lecturas del catálogo, también la
    del volcado con que arranca la aplicación.
    """
    await prepare_collections(base)
    await seed_catalog(base, now=_ahora())
    textos = {"name": "Moda", "definition": "Valor más frecuente.", "reference": "Lind, cap. 3."}

    with pytest.raises(ValueError):
        await save_catalog_entry(base, "moda", **{**textos, campo: "   "}, now=_ahora())

    catalogo = await load_catalog(base)
    assert catalogo["moda"].name == NUCLEO["moda"].label
    informe = await seed_catalog(base, now=_ahora())
    assert (informe.inserted, informe.updated) == (0, 0)


# ─────────────────────────────── copia de seguridad (RNF-BDD-04) ───────────────────────────────


async def _con_datos(base: Db) -> ObjectId:
    await prepare_collections(base)
    await seed_catalog(base, now=_ahora())
    repositorio = DatasetRepository(base, block_bytes=300)
    identificador = await repositorio.create(_conjunto(), FILAS_B1)
    await repositorio.create(_conjunto(horas=None), FILAS_B1)
    await base[ANALYSES].insert_one(
        {
            "conjuntoId": identificador,
            "propietario": PROPIETARIO,
            "expiraEn": _ahora() + timedelta(hours=24),
        }
    )
    await base[USERS].insert_one(
        {
            "correo": "docente@uazuay.edu.ec",
            "verificado": True,
            "rol": "administrador",
            "altaEn": _ahora(),
        }
    )
    await base[TUTORIAL].insert_one(
        {
            "tipo": "glosario",
            "clave": "media",
            "titulo": "Media",
            "texto": "Promedio.",
            "version": 1,
            "actualizadoEn": _ahora(),
        }
    )
    await base[AUDIT].insert_one(
        {
            "quien": "usuario:" + "c" * 24,
            "accion": "modificar",
            "coleccion": "catalogo_estadisticos",
            "clave": "media",
            "cuando": _ahora(),
        }
    )
    return identificador


async def _contenido(
    base: Db, filtro: dict[str, Any] | None = None
) -> dict[str, list[dict[str, Any]]]:
    return {
        c: [d async for d in base[c].find(filtro or {}, sort=[("_id", 1)])] for c in COLLECTIONS
    }


async def _indices(base: Db) -> dict[str, dict[str, Any]]:
    return {c: dict(await base[c].index_information()) for c in COLLECTIONS}


@pytest_asyncio.fixture
async def destino(mongo_uri: str, nombre_base: str) -> AsyncIterator[Db]:
    cliente: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        yield cliente[f"{nombre_base}_restaurada"]
    finally:
        await cliente.close()


@pytest.mark.asyncio
async def test_una_copia_restaurada_es_identica_en_todo_lo_que_no_caduca(
    base: Db, destino: Db, tmp_path: Path
) -> None:
    await _con_datos(base)
    archivo = tmp_path / "copia.zip"
    manifiesto = await create_backup(base, archivo, now=_ahora())
    assert {c.name for c in manifiesto.collections} == set(COLLECTIONS)
    assert sum(c.documents for c in manifiesto.collections) == await _total(base, PERMANENTE)

    restaurado = await restore_backup(archivo, destino)
    assert restaurado == manifiesto
    assert await _contenido(destino) == await _contenido(base, PERMANENTE)
    assert await _indices(destino) == await _indices(base)


@pytest.mark.asyncio
async def test_la_copia_no_lleva_nada_de_las_sesiones_anonimas(
    base: Db, destino: Db, tmp_path: Path
) -> None:
    """RNF-PRI-07 y la regla 5 del proyecto (E-27): la copia se sujeta a la misma conservación.

    Lo de una sesión anónima vive 24 horas en la base. Si entrara en la copia, viviría lo que
    viva la copia —siete días por defecto—: la copia conservaría lo que la base ya borró. Lo que
    caduca no se copia, y la copia guarda lo que la base guarda sin fecha: las cuentas, sus
    datos y los contenidos.
    """
    await _con_datos(base)
    assert await _total(base, {"expiraEn": {"$ne": None}}) > 0, (
        "la prueba necesita algo que caduque"
    )
    archivo = tmp_path / "copia.zip"
    await create_backup(base, archivo, now=_ahora())
    await restore_backup(archivo, destino)

    for coleccion in COLLECTIONS:
        assert await destino[coleccion].count_documents({"expiraEn": {"$ne": None}}) == 0, coleccion


PERMANENTE: dict[str, Any] = {"expiraEn": None}
"""Lo que no caduca: en MongoDB, un campo nulo y un campo que no existe se buscan igual."""


async def _total(base: Db, filtro: dict[str, Any] | None = None) -> int:
    return sum([await base[c].count_documents(filtro or {}) for c in COLLECTIONS])


@pytest.mark.asyncio
async def test_no_se_restaura_sobre_una_base_con_datos(base: Db, tmp_path: Path) -> None:
    await _con_datos(base)
    archivo = tmp_path / "copia.zip"
    await create_backup(base, archivo, now=_ahora())
    with pytest.raises(BackupError, match="vacía"):
        await restore_backup(archivo, base)


@pytest.mark.asyncio
async def test_una_copia_danada_se_detecta_antes_de_escribir_nada(
    base: Db, destino: Db, tmp_path: Path
) -> None:
    await _con_datos(base)
    archivo = tmp_path / "copia.zip"
    await create_backup(base, archivo, now=_ahora())
    danada = tmp_path / "danada.zip"
    with zipfile.ZipFile(archivo) as origen, zipfile.ZipFile(danada, "w") as copia:
        for entrada in origen.infolist():
            contenido = origen.read(entrada)
            if entrada.filename == f"colecciones/{CATALOG}.bson":
                contenido = contenido[:-10] + bytes(10)
            copia.writestr(entrada, contenido)
    with pytest.raises(BackupError, match=CATALOG):
        await restore_backup(danada, destino)
    assert await destino.list_collection_names() == []


# ─────────────────────────────── tutorial y glosario (E-24) ───────────────────────────────


@pytest.mark.asyncio
async def test_el_volcado_del_tutorial_siembra_el_glosario_y_el_recorrido(base: Db) -> None:
    """RF-TUT-05: el contenido vive en la base de datos, no en el código."""
    await prepare_collections(base)
    informe = await seed_tutorial(base, tutorial_seed(), now=_ahora())
    assert informe.inserted == len(GLOSARIO) + len(RECORRIDO)
    assert (informe.updated, informe.kept) == (0, 0)

    glosario = await load_tutorial(base, "glosario")
    # Desde el E-28, los 31 del Anexo D y los términos de la interfaz (decisión 10).
    assert len(glosario) == len(ANEXO_D) + len(TERMINOS_DE_LA_INTERFAZ) == len(GLOSARIO)
    assert [entrada.title for entrada in glosario] == [t.term for t in GLOSARIO]
    varianza = next(e for e in glosario if e.key == "varianza_muestral")
    assert varianza.formula and varianza.example and varianza.reference

    pasos = await load_tutorial(base, "paso")
    assert [paso.key for paso in pasos] == [p.key for p in RECORRIDO]
    assert [paso.order for paso in pasos] == list(range(1, len(RECORRIDO) + 1))
    assert all(paso.zone for paso in pasos)

    otra_vez = await seed_tutorial(base, tutorial_seed(), now=_ahora())
    assert (otra_vez.inserted, otra_vez.updated) == (0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("campo", ["titulo", "texto", "referencia"])
async def test_una_entrada_del_tutorial_con_un_texto_en_blanco_no_se_escribe(
    base: Db, campo: str
) -> None:
    """RNF-BDD-03, como en el catálogo: la entrada se valida antes de escribirla (E-30)."""
    await prepare_collections(base)
    await seed_tutorial(base, tutorial_seed(), now=_ahora())
    campos: dict[str, Any] = {
        "titulo": "Contenedor",
        "texto": "Unidad de empaquetado de una aplicación.",
        "formula": None,
        "ejemplo": None,
        "referencia": None,
    }

    with pytest.raises(ValueError):
        await save_tutorial_entry(
            base, "glosario", "contenedor", {**campos, campo: "   "}, now=_ahora()
        )

    glosario = await load_tutorial(base, "glosario")
    contenedor = next(entrada for entrada in glosario if entrada.key == "contenedor")
    assert contenedor.version == 1


@pytest.mark.asyncio
async def test_el_volcado_del_tutorial_no_pisa_lo_que_edita_el_administrador(base: Db) -> None:
    """RF-TUT-05, como en el catálogo: lo editado es de quien lo editó."""
    await prepare_collections(base)
    await seed_tutorial(base, tutorial_seed(), now=_ahora())
    editada = "Definición reescrita por el administrador de contenidos."
    await base[TUTORIAL].update_one(
        {"tipo": "glosario", "clave": "contenedor"}, {"$set": {"texto": editada}}
    )

    cambiado = [
        replace(termino, definition=termino.definition + " Texto revisado.")
        if termino.key in {"contenedor", "openapi"}
        else termino
        for termino in GLOSARIO
    ]
    informe = await seed_tutorial(base, tutorial_seed(glossary_seed(cambiado)), now=_ahora())
    assert (informe.inserted, informe.updated, informe.kept) == (0, 1, 1)

    glosario = {entrada.key: entrada for entrada in await load_tutorial(base, "glosario")}
    assert glosario["contenedor"].text == editada
    assert glosario["openapi"].text.endswith("Texto revisado.")


@pytest.mark.asyncio
async def test_la_siembra_anade_los_terminos_nuevos_a_un_glosario_ya_sembrado(base: Db) -> None:
    """Decisión 10 del E-28: una base sembrada con el Anexo D recibe los términos de la interfaz
    al arrancar la versión nueva, sin pisar lo que el administrador editó y sin reordenar nada."""
    await prepare_collections(base)
    antes = tutorial_seed(glossary_seed(ANEXO_D))
    await seed_tutorial(base, antes, now=_ahora())
    editada = "Definición del cuartil reescrita por el administrador de contenidos."
    await base[TUTORIAL].update_one(
        {"tipo": "glosario", "clave": "cuartil"}, {"$set": {"texto": editada}}
    )
    ordenes = {e.key: e.order for e in await load_tutorial(base, "glosario")}

    informe = await seed_tutorial(base, tutorial_seed(), now=_ahora())

    assert (informe.inserted, informe.updated, informe.kept) == (len(TERMINOS_DE_LA_INTERFAZ), 0, 0)
    glosario = {entrada.key: entrada for entrada in await load_tutorial(base, "glosario")}
    assert set(glosario) == {termino.key for termino in GLOSARIO}
    assert glosario["cuartil"].text == editada
    assert {clave: glosario[clave].order for clave in ordenes} == ordenes
    for termino in TERMINOS_DE_LA_INTERFAZ:
        entrada = glosario[termino.key]
        assert (entrada.title, entrada.text) == (termino.term, termino.definition)
        assert entrada.example and entrada.reference, termino.key

    otra_vez = await seed_tutorial(base, tutorial_seed(), now=_ahora())
    assert (otra_vez.inserted, otra_vez.updated, otra_vez.kept) == (0, 0, 0)
