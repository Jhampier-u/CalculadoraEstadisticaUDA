"""RNF-BDD-03: una actualización parcial valida el documento que dejaría antes de escribirlo.

«Los esquemas de documento deberán validarse en la aplicación antes de la escritura mediante
modelos declarativos.» Las inserciones ya se validaban con su modelo, y desde el E-30 también las
ediciones de la administración. La revisión de los requisitos B y C
(``informes/requisitos-b-y-c.md``) encontró más actualizaciones con ``$set`` que escribían sin
validar el documento entero: el nombre al guardar un análisis, la caducidad de lo guardado y los
datos de verificación y el rol de una cuenta. Con ellas, las de la misma clase: la caducidad de los
bloques al cambiar las columnas o al copiar un conjunto, la generación de sesión que sube al salir y
el propietario que cambia al entrar con una cuenta.

Cada prueba prepara un documento que su modelo no admite y comprueba que la operación lo rechaza sin
escribir nada. Unos los trae la propia llamada, como un nombre en blanco o un rol que no existe.
Otros ya están guardados, escritos por fuera de la aplicación o por una versión anterior, y la
escritura no debe hacerlos permanentes ni repartirlos por otros documentos.

Contra la instancia efímera de MongoDB de ``tests/conftest.py``. Escritas antes que la
implementación: todas fallaban.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from bson import ObjectId
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.analyses import AnalysisRepository
from app.repositories.collections import ANALYSES, DATASETS, USERS, prepare_collections
from app.repositories.datasets import DatasetRepository
from app.repositories.documents import (
    AnalysisDocument,
    ColumnDocument,
    DatasetDocument,
    to_mongo_precision,
)
from app.repositories.users import assign_role, claim, revoke_sessions, start_verification, verify
from core.models import CellValue
from core.version import ENGINE_VERSION

pytestmark = pytest.mark.integration

Db = AsyncDatabase[dict[str, Any]]

SESION = "sesion:" + "a" * 64
CUENTA = "usuario:" + "c" * 24
CORREO = "estudiante@uazuay.edu.ec"
HUELLA = "e" * 64
ANALISIS = "6650a1b2c3d4e5f6a7b8cb01"
INSTANTANEA = ('{"variables": [' + ", ".join(f'{{"n": {i}}}' for i in range(120)) + "]}").encode()
FILAS: list[list[CellValue]] = [[62, "Administración"], [71, "Filosofía"], [68, "Diseño"]] * 8


@pytest_asyncio.fixture
async def base(mongo_uri: str, nombre_base: str) -> AsyncIterator[Db]:
    cliente: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        db = cliente[nombre_base]
        await prepare_collections(db)
        yield db
    finally:
        await cliente.close()


def _ahora() -> datetime:
    return to_mongo_precision(datetime.now(UTC))


async def _todo(base: Db, coleccion: str) -> list[dict[str, Any]]:
    """Todos los documentos de una colección, enteros y en orden: lo que una escritura cambiaría."""
    return [documento async for documento in base[coleccion].find({}, sort=[("_id", ASCENDING)])]


def _conjunto(propietario: str) -> DatasetDocument:
    creado = _ahora() - timedelta(hours=1)
    return DatasetDocument.model_validate(
        {
            "nombre": "Anexo B.1",
            "origen": "manual",
            "propietario": propietario,
            "columnas": [
                ColumnDocument(name="Puntaje", scale="metrica", inferred=True).to_mongo(),  # type: ignore[arg-type]
                ColumnDocument(name="Facultad", scale="nominal", inferred=True).to_mongo(),  # type: ignore[arg-type]
            ],
            "nFilas": len(FILAS),
            "nBloques": 0,
            "creadoEn": creado,
            "modificadoEn": creado,
            "expiraEn": creado + timedelta(hours=24),
        }
    )


def _analisis(conjunto: ObjectId, propietario: str) -> AnalysisDocument:
    ahora = _ahora()
    return AnalysisDocument.model_validate(
        {
            "conjuntoId": conjunto,
            "propietario": propietario,
            "variables": ["Puntaje"],
            "medidas": ["media"],
            "opciones": {},
            "motorVersion": ENGINE_VERSION,
            "creadoEn": ahora,
            "expiraEn": ahora + timedelta(hours=24),
        }
    )


async def _con_bloques(repositorio: DatasetRepository, propietario: str) -> ObjectId:
    """Un conjunto con sus filas repartidas en varios bloques."""
    conjunto = await repositorio.create(_conjunto(propietario), FILAS)
    leido = await repositorio.get(str(conjunto), propietario, now=_ahora())
    assert leido is not None and leido.document.block_count > 1
    return conjunto


# ─────────────────────────────── guardar un análisis con nombre ───────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre", ["", "   "])
async def test_un_analisis_no_se_guarda_con_un_nombre_en_blanco(base: Db, nombre: str) -> None:
    """RF-SES-05. El nombre en blanco se escribía y el error saltaba después, al leerlo: desde ese
    momento la lista de análisis guardados de «Mi cuenta» fallaba entera."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    await repositorio.save(ANALISIS, _analisis(ObjectId(), CUENTA), INSTANTANEA)
    antes = await _todo(base, ANALYSES)

    with pytest.raises(ValueError):
        await repositorio.keep(ANALISIS, CUENTA, name=nombre, dataset_id=ObjectId(), now=_ahora())

    assert await _todo(base, ANALYSES) == antes
    assert await repositorio.saved(CUENTA) == []


@pytest.mark.asyncio
async def test_un_analisis_con_un_bloque_danado_no_se_guarda_con_nombre(base: Db) -> None:
    """Guardar con nombre quita la caducidad a los bloques: uno que su modelo no admite se quedaría
    para siempre."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    await repositorio.save(ANALISIS, _analisis(ObjectId(), CUENTA), INSTANTANEA)
    await base[ANALYSES].update_one({"tipo": "bloque", "n": 1}, {"$set": {"n": -1}})
    antes = await _todo(base, ANALYSES)

    with pytest.raises(ValueError):
        await repositorio.keep(
            ANALISIS, CUENTA, name="Guardado", dataset_id=ObjectId(), now=_ahora()
        )

    assert await _todo(base, ANALYSES) == antes


# ─────────────────────────────── la caducidad de los conjuntos ───────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("documento", "dano"),
    [({"tipo": "conjunto"}, {"nombre": "   "}), ({"tipo": "bloque"}, {"desde": -1})],
    ids=["metadatos", "bloque"],
)
async def test_conservar_una_copia_que_su_modelo_no_admite_no_la_hace_permanente(
    base: Db, documento: dict[str, str], dano: dict[str, Any]
) -> None:
    """Decisión 16 del E-28: conservar una copia le quita la caducidad. Sin validarla, un documento
    que su modelo no admite dejaba de borrarlo el índice TTL."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, CUENTA)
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
    suyo = {"$or": [{"_id": copia}, {"conjuntoId": copia}]}
    await base[DATASETS].update_one({**documento, **suyo}, {"$set": dano})
    antes = await _todo(base, DATASETS)

    with pytest.raises(ValueError):
        await repositorio.keep_saved(copia, CUENTA)

    assert await _todo(base, DATASETS) == antes


@pytest.mark.asyncio
@pytest.mark.parametrize("nombre", ["", "   "])
async def test_un_conjunto_no_se_guarda_con_un_nombre_en_blanco(base: Db, nombre: str) -> None:
    """RF-SES-05 (WP-B): guardar los datos con nombre escribe el nombre y quita la caducidad. En blanco,
    la copia no se hace permanente ni se escribe el nombre, y la lista de «Mi cuenta» sigue leyéndose."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, CUENTA)
    ahora = _ahora()

    with pytest.raises(ValueError):
        await repositorio.save_named(
            conjunto,
            CUENTA,
            generation=None,
            name=nombre,
            now=ahora,
            expires_at=ahora + timedelta(hours=24),
        )

    assert None not in {documento["expiraEn"] for documento in await _todo(base, DATASETS)}
    assert await repositorio.saved_datasets(CUENTA, now=_ahora()) == []


@pytest.mark.asyncio
async def test_guardar_con_nombre_una_copia_con_un_bloque_danado_no_la_hace_permanente(
    base: Db,
) -> None:
    """RF-SES-05 (WP-B): como al conservar la copia de un análisis guardado, un bloque que su modelo no
    admite no deja de caducar."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, CUENTA)
    leido = await repositorio.get(str(conjunto), CUENTA, now=_ahora())
    assert leido is not None
    ahora = _ahora()
    copia = await repositorio.save_copy(
        conjunto,
        CUENTA,
        modified_at=leido.document.modified_at,
        name="Copia",
        now=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert copia is not None
    await base[DATASETS].update_one(
        {"tipo": "bloque", "conjuntoId": copia}, {"$set": {"desde": -1}}
    )
    antes = await _todo(base, DATASETS)

    with pytest.raises(ValueError):
        await repositorio.save_named(
            conjunto,
            CUENTA,
            generation=None,
            name="Guardado",
            now=_ahora(),
            expires_at=_ahora() + timedelta(hours=24),
        )

    assert await _todo(base, DATASETS) == antes


@pytest.mark.asyncio
async def test_eliminar_un_conjunto_guardado_que_su_modelo_no_admite_no_lo_retira_a_medias(
    base: Db,
) -> None:
    """WP-B: si lo usa un análisis guardado, eliminarlo le quita la marca de guardado y conserva sus
    datos. Esa escritura también valida el documento que dejaría: uno dañado no se modifica."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, CUENTA)
    ahora = _ahora()
    guardado = await repositorio.save_named(
        conjunto,
        CUENTA,
        generation=None,
        name="Guardado",
        now=ahora,
        expires_at=ahora + timedelta(hours=24),
    )
    assert guardado is not None
    await AnalysisRepository(base).save(ANALISIS, _analisis(guardado.id, CUENTA), INSTANTANEA)
    await base[ANALYSES].update_one({"tipo": "analisis"}, {"$set": {"nombre": "Guardado"}})
    await base[DATASETS].update_one({"_id": guardado.id}, {"$set": {"nFilas": -1}})
    antes = await _todo(base, DATASETS)

    with pytest.raises(ValueError):
        await repositorio.forget_named(str(guardado.id), CUENTA)

    assert await _todo(base, DATASETS) == antes


@pytest.mark.asyncio
async def test_cambiar_las_columnas_no_prorroga_un_bloque_que_su_modelo_no_admite(base: Db) -> None:
    """RF-SES-02: cambiar las columnas prorroga la caducidad de los metadatos y de los bloques."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, SESION)
    await base[DATASETS].update_one(
        {"tipo": "bloque", "conjuntoId": conjunto}, {"$set": {"propietario": "sesion:otra"}}
    )
    leido = await base[DATASETS].find_one({"_id": conjunto})
    assert leido is not None
    columnas = [
        columna.model_copy(update={"name": f"{columna.name} (corregida)"})
        for columna in DatasetDocument.from_mongo(leido).columns
    ]
    antes = await _todo(base, DATASETS)

    with pytest.raises(ValueError):
        await repositorio.update_columns(
            conjunto,
            SESION,
            columnas,
            modified_at=_ahora(),
            expires_at=_ahora() + timedelta(hours=24),
        )

    assert await _todo(base, DATASETS) == antes


@pytest.mark.asyncio
async def test_copiar_un_conjunto_con_un_bloque_que_su_modelo_no_admite_no_crea_nada(
    base: Db,
) -> None:
    """CU-11: la copia de los datos de un análisis guardado se hace dentro de MongoDB, bloque a
    bloque, y cambia su conjunto y su caducidad. Un bloque dañado no se reparte a la copia."""
    repositorio = DatasetRepository(base, block_bytes=300)
    conjunto = await _con_bloques(repositorio, CUENTA)
    await base[DATASETS].update_one(
        {"tipo": "bloque", "conjuntoId": conjunto}, {"$set": {"propietario": "usuario:otro"}}
    )
    leido = await base[DATASETS].find_one({"_id": conjunto})
    assert leido is not None
    antes = await _todo(base, DATASETS)
    ahora = _ahora()

    with pytest.raises(ValueError):
        await repositorio.save_copy(
            conjunto,
            CUENTA,
            modified_at=DatasetDocument.from_mongo(leido).modified_at,
            name="Guardado",
            now=ahora,
            expires_at=ahora + timedelta(hours=24),
        )

    assert await _todo(base, DATASETS) == antes


# ─────────────────────────────── las cuentas ───────────────────────────────


async def _cuenta(base: Db) -> str:
    """Una cuenta con un enlace pendiente, que caduca en diez minutos."""
    ahora = _ahora()
    usuario = await start_verification(
        base,
        CORREO,
        token_hash=HUELLA,
        expires_at=ahora + timedelta(minutes=10),
        now=ahora,
        resend_after=timedelta(0),
    )
    assert usuario is not None
    return usuario


@pytest.mark.asyncio
async def test_un_enlace_nuevo_no_guarda_una_huella_que_no_es_sha_256(base: Db) -> None:
    """RF-SES-04. La huella escrita dejaba la cuenta ilegible: ya no se podía entrar con ella."""
    await _cuenta(base)
    antes = await _todo(base, USERS)
    ahora = _ahora()

    with pytest.raises(ValueError):
        await start_verification(
            base,
            CORREO,
            token_hash="no-es-una-huella",
            expires_at=ahora + timedelta(minutes=10),
            now=ahora,
            resend_after=timedelta(0),
        )

    assert await _todo(base, USERS) == antes


@pytest.mark.asyncio
async def test_un_rol_que_no_existe_no_se_asigna(base: Db) -> None:
    """Tabla 22: el rol es «usuario» o «administrador» (decisión 12 del E-28)."""
    usuario = await _cuenta(base)
    antes = await _todo(base, USERS)

    with pytest.raises(ValueError):
        await assign_role(base, usuario, "superusuario")  # type: ignore[arg-type]

    assert await _todo(base, USERS) == antes


OPERACIONES_DE_CUENTA: dict[str, Callable[[Db, str], Awaitable[object]]] = {
    "verificar": lambda base, _: verify(base, HUELLA, now=_ahora()),
    "salir": revoke_sessions,
    "rol": lambda base, usuario: assign_role(base, usuario, "administrador"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("operacion", sorted(OPERACIONES_DE_CUENTA))
async def test_una_cuenta_que_su_modelo_no_admite_no_se_modifica(base: Db, operacion: str) -> None:
    """RF-SES-09 admite de una cuenta un correo, cualquiera que sea su dominio (errata E-22 de la
    ERS v1.6), pero tiene que ser una dirección. Una guardada con algo que no lo es no se verifica,
    no cambia de generación de sesión ni de rol: verificarla gastaba el enlace y después fallaba."""
    usuario = await _cuenta(base)
    await base[USERS].update_one(
        {"_id": ObjectId(usuario)}, {"$set": {"correo": "estudiante sin arroba"}}
    )
    antes = await _todo(base, USERS)

    with pytest.raises(ValueError):
        await OPERACIONES_DE_CUENTA[operacion](base, usuario)

    assert await _todo(base, USERS) == antes


async def _trabajo_de_la_sesion(base: Db) -> None:
    """Lo que deja una sesión anónima: un conjunto con sus bloques y un análisis con los suyos."""
    conjunto = await _con_bloques(DatasetRepository(base, block_bytes=300), SESION)
    await AnalysisRepository(base, block_bytes=100).save(
        ANALISIS, _analisis(conjunto, SESION), INSTANTANEA
    )


@pytest.mark.asyncio
async def test_el_trabajo_de_la_sesion_no_pasa_a_un_propietario_que_no_es_una_cuenta(
    base: Db,
) -> None:
    """E-25: al entrar, lo de la sesión anónima pasa a la cuenta. Con un propietario que no tiene la
    forma de una cuenta, ningún documento se podría volver a leer."""
    await _trabajo_de_la_sesion(base)
    antes = (await _todo(base, DATASETS), await _todo(base, ANALYSES))

    with pytest.raises(ValueError):
        await claim(base, session=SESION, account="usuario:no-es-un-identificador")

    assert (await _todo(base, DATASETS), await _todo(base, ANALYSES)) == antes


@pytest.mark.asyncio
async def test_si_un_documento_de_la_sesion_no_es_valido_no_pasa_ninguno(base: Db) -> None:
    """Todo o nada: se valida lo de las dos colecciones antes de escribir en ninguna. Si no, la
    cuenta se quedaría los datos y la sesión, sus análisis."""
    await _trabajo_de_la_sesion(base)
    await base[ANALYSES].update_one({"tipo": "bloque", "n": 1}, {"$set": {"n": -1}})
    antes = (await _todo(base, DATASETS), await _todo(base, ANALYSES))

    with pytest.raises(ValueError):
        await claim(base, session=SESION, account=CUENTA)

    assert (await _todo(base, DATASETS), await _todo(base, ANALYSES)) == antes
