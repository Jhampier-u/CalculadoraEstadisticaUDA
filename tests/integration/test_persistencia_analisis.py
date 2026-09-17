"""Análisis guardados en ``analisis``: metadatos e instantánea en bloques (E-16, Tabla 22).

La Tabla 22 guarda de cada análisis las variables y medidas seleccionadas, las opciones
aplicadas, la instantánea de los resultados y la versión del motor. La instantánea puede
pasar de los 16 MB de un documento, con una tabla de frecuencias de miles de categorías, así
que va en bloques, como las filas de un conjunto de datos (E-15).

El identificador se deriva del contenido (RF-API-04): guardar dos veces el mismo análisis no
crea nada nuevo, y un guardado interrumpido se completa al repetirlo.

Contra la instancia efímera de MongoDB de ``tests/conftest.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from bson import ObjectId
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.analyses import AnalysisRepository
from app.repositories.collections import ANALYSES, DATASETS, prepare_collections
from app.repositories.datasets import DatasetRepository
from app.repositories.documents import (
    AnalysisDocument,
    ColumnDocument,
    DatasetDocument,
    to_mongo_precision,
)
from core.version import ENGINE_VERSION

pytestmark = pytest.mark.integration

Db = AsyncDatabase[dict[str, Any]]

PROPIETARIO = "sesion:" + "a" * 64
OTRO = "sesion:" + "b" * 64
ANALISIS = "6650a1b2c3d4e5f6a7b8ca01"
INSTANTANEA = ('{"variables": [' + ", ".join(f'{{"n": {i}}}' for i in range(120)) + "]}").encode()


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


def _documento(conjunto: ObjectId, **cambios: Any) -> AnalysisDocument:
    ahora = _ahora()
    return AnalysisDocument.model_validate(
        {
            "conjuntoId": conjunto,
            "propietario": PROPIETARIO,
            "variables": ["Puntaje", "Facultad"],
            "medidas": ["media", "percentil", "tabla_frecuencias"],
            "percentiles": [90.0],
            "opciones": {"tipoCuartil": 6},
            "intervalos": None,
            "motorVersion": ENGINE_VERSION,
            "creadoEn": ahora,
            "expiraEn": ahora + timedelta(hours=24),
            **cambios,
        }
    )


def test_un_documento_de_analisis_no_admite_campos_ni_propietarios_libres() -> None:
    conjunto = ObjectId()
    documento = _documento(conjunto)
    escrito = documento.to_mongo()
    assert escrito["tipo"] == "analisis"
    assert escrito["opciones"] == {
        "baseVarianza": "muestral",
        "tipoCuartil": 6,
        "reglaIntervalos": "potencia_2",
        "criterioAtipicos": "1.5_ric",
        "decimales": 3,
    }
    imposibles: list[dict[str, Any]] = [
        {"propietario": {"$ne": ""}},
        {"medidas": []},
        {"resultados": []},
    ]
    for cambios in imposibles:
        with pytest.raises(ValueError):
            _documento(conjunto, **cambios)


@pytest.mark.asyncio
async def test_la_instantanea_se_guarda_en_bloques_y_se_recupera_integra(base: Db) -> None:
    repositorio = AnalysisRepository(base, block_bytes=100)
    conjunto = ObjectId()
    documento = _documento(conjunto)
    guardado = await repositorio.save(ANALISIS, documento, INSTANTANEA)
    bloques = -(-len(INSTANTANEA) // 100)
    assert (guardado.block_count, guardado.size) == (bloques, len(INSTANTANEA))
    assert guardado.created_at == documento.created_at

    recuperado = await repositorio.get(ANALISIS, PROPIETARIO, now=_ahora())
    assert recuperado is not None
    assert recuperado.snapshot == INSTANTANEA
    assert recuperado.document == guardado

    assert await base[ANALYSES].count_documents({"tipo": "bloque"}) == bloques
    async for bloque in base[ANALYSES].find({"tipo": "bloque"}):
        assert (bloque["conjuntoId"], bloque["propietario"], bloque["expiraEn"]) == (
            conjunto,
            PROPIETARIO,
            documento.expires_at,
        )


@pytest.mark.asyncio
async def test_guardar_otra_vez_el_mismo_analisis_no_crea_nada_y_conserva_su_fecha(
    base: Db,
) -> None:
    """RF-API-04: repetir la petición no modifica el estado del servidor."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    conjunto = ObjectId()
    primero = await repositorio.save(ANALISIS, _documento(conjunto), INSTANTANEA)
    documentos = await base[ANALYSES].count_documents({})

    despues = _documento(conjunto, creadoEn=primero.created_at + timedelta(minutes=5))
    segundo = await repositorio.save(ANALISIS, despues, INSTANTANEA)
    assert segundo == primero
    assert await base[ANALYSES].count_documents({}) == documentos


@pytest.mark.asyncio
async def test_si_otro_guardado_del_mismo_analisis_se_adelanta_queda_el_suyo(
    base: Db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dos peticiones iguales a la vez: la segunda no ve los metadatos al empezar, sí al terminar."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    conjunto = ObjectId()
    primero = await repositorio.save(ANALISIS, _documento(conjunto), INSTANTANEA)

    buscar = repositorio._find
    vistas: list[ObjectId] = []

    async def sin_ver_el_primero(oid: ObjectId, owner: str) -> AnalysisDocument | None:
        vistas.append(oid)
        return None if len(vistas) == 1 else await buscar(oid, owner)

    monkeypatch.setattr(repositorio, "_find", sin_ver_el_primero)
    tarde = _documento(conjunto, creadoEn=primero.created_at + timedelta(minutes=1))
    assert await repositorio.save(ANALISIS, tarde, INSTANTANEA) == primero
    assert len(vistas) == 2


@pytest.mark.asyncio
async def test_un_guardado_interrumpido_se_completa_al_repetirlo(base: Db) -> None:
    """Los bloques se escriben antes que los metadatos: sin metadatos, el análisis no existe."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    conjunto = ObjectId()
    await repositorio.save(ANALISIS, _documento(conjunto), INSTANTANEA)
    await base[ANALYSES].delete_one({"_id": ObjectId(ANALISIS)})
    assert await repositorio.get(ANALISIS, PROPIETARIO, now=_ahora()) is None

    await repositorio.save(ANALISIS, _documento(conjunto), INSTANTANEA)
    recuperado = await repositorio.get(ANALISIS, PROPIETARIO, now=_ahora())
    assert recuperado is not None and recuperado.snapshot == INSTANTANEA


@pytest.mark.asyncio
async def test_una_instantanea_danada_o_incompleta_no_se_devuelve(base: Db) -> None:
    repositorio = AnalysisRepository(base, block_bytes=100)
    await repositorio.save(ANALISIS, _documento(ObjectId()), INSTANTANEA)

    await base[ANALYSES].update_one({"tipo": "bloque", "n": 1}, {"$set": {"datos": b"x" * 100}})
    assert await repositorio.get(ANALISIS, PROPIETARIO, now=_ahora()) is None

    await base[ANALYSES].delete_one({"tipo": "bloque", "n": 1})
    assert await repositorio.get(ANALISIS, PROPIETARIO, now=_ahora()) is None


@pytest.mark.asyncio
async def test_solo_su_propietario_ve_un_analisis_vigente(base: Db) -> None:
    """RF-SES-10 y RF-SES-02."""
    repositorio = AnalysisRepository(base)
    documento = _documento(ObjectId())
    await repositorio.save(ANALISIS, documento, INSTANTANEA)

    assert await repositorio.get(ANALISIS, OTRO, now=_ahora()) is None
    assert documento.expires_at is not None
    despues = documento.expires_at + timedelta(seconds=1)
    assert await repositorio.get(ANALISIS, PROPIETARIO, now=despues) is None
    assert await repositorio.get("no-es-un-identificador", PROPIETARIO, now=_ahora()) is None
    with pytest.raises(ValueError, match="propietario"):
        await repositorio.get(ANALISIS, {"$ne": ""}, now=_ahora())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_borrar_un_analisis_dice_cual_era_para_liberar_su_conjunto(base: Db) -> None:
    """Decisión 16 (E-28): quien lo borra necesita saber sobre qué conjunto se calculó."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    conjunto = ObjectId()
    guardado = await repositorio.save(ANALISIS, _documento(conjunto), INSTANTANEA)

    assert await repositorio.remove(ANALISIS, OTRO) is None
    borrado = await repositorio.remove(ANALISIS, PROPIETARIO)
    assert borrado == guardado
    assert borrado is not None and borrado.dataset_id == conjunto
    assert await base[ANALYSES].count_documents({}) == 0
    assert await repositorio.remove(ANALISIS, PROPIETARIO) is None


@pytest.mark.asyncio
async def test_los_analisis_de_un_propietario_son_los_vigentes_guardados_o_no(base: Db) -> None:
    """RNF-PRI-04 y decisión 16: la portabilidad se lleva todo lo que se conserva, del más reciente."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    cuenta = "usuario:" + "c" * 24
    conjunto = ObjectId()
    ahora = _ahora()
    guardado, sin_guardar, caducado, ajeno = (
        "6650a1b2c3d4e5f6a7b8ca02",
        "6650a1b2c3d4e5f6a7b8ca03",
        "6650a1b2c3d4e5f6a7b8ca04",
        "6650a1b2c3d4e5f6a7b8ca05",
    )
    await repositorio.save(
        guardado,
        _documento(conjunto, propietario=cuenta, creadoEn=ahora - timedelta(hours=2)),
        INSTANTANEA,
    )
    guardado_con_nombre = await repositorio.keep(
        guardado, cuenta, name="Guardado", dataset_id=conjunto, now=ahora
    )
    assert guardado_con_nombre is not None
    await repositorio.save(
        sin_guardar,
        _documento(conjunto, propietario=cuenta, creadoEn=ahora - timedelta(hours=1)),
        INSTANTANEA,
    )
    await repositorio.save(
        caducado,
        _documento(
            conjunto,
            propietario=cuenta,
            creadoEn=ahora - timedelta(hours=30),
            expiraEn=ahora - timedelta(hours=6),
        ),
        INSTANTANEA,
    )
    await repositorio.save(ajeno, _documento(conjunto), INSTANTANEA)

    propios = await repositorio.owned(cuenta, now=ahora)
    assert [analisis.id for analisis in propios] == [sin_guardar, guardado]
    assert [analisis.document.name for analisis in propios] == [None, "Guardado"]


@pytest.mark.asyncio
async def test_guardar_con_nombre_lleva_el_analisis_y_su_instantanea_a_la_copia_de_sus_datos(
    base: Db,
) -> None:
    """CU-11 y decisión 16 (E-28): sin caducidad y sobre la copia de sus datos, para que la
    rejilla se pueda vaciar o editar sin tocarlo. Primero los bloques, que nunca caducan antes
    que sus metadatos."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    cuenta = "usuario:" + "c" * 24
    rejilla, copia = ObjectId(), ObjectId()
    await repositorio.save(ANALISIS, _documento(rejilla, propietario=cuenta), INSTANTANEA)
    ahora = _ahora()

    ajeno = await repositorio.keep(
        ANALISIS, "usuario:" + "d" * 24, name="Ajeno", dataset_id=copia, now=ahora
    )
    guardado = await repositorio.keep(
        ANALISIS, cuenta, name="Guardado", dataset_id=copia, now=ahora
    )

    assert ajeno is None and guardado is not None
    assert (guardado.name, guardado.dataset_id, guardado.expires_at) == ("Guardado", copia, None)
    bloques = [
        bloque
        async for bloque in base[ANALYSES].find(
            {"tipo": "bloque", "analisisId": ObjectId(ANALISIS)}
        )
    ]
    assert len(bloques) > 1
    assert all((bloque["conjuntoId"], bloque["expiraEn"]) == (copia, None) for bloque in bloques)
    assert await base[ANALYSES].count_documents({"conjuntoId": rejilla}) == 0
    leido = await repositorio.get(ANALISIS, cuenta, now=_ahora())
    assert leido is not None and leido.snapshot == INSTANTANEA


@pytest.mark.asyncio
async def test_no_se_guarda_con_nombre_un_analisis_caducado_ni_uno_sin_cuenta(base: Db) -> None:
    """RF-SES-05: guardar es de las cuentas, y lo caducado ya no existe aunque el índice TTL aún no
    lo haya borrado."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    cuenta = "usuario:" + "c" * 24
    ahora = _ahora()
    caducado, anonimo = "6650a1b2c3d4e5f6a7b8ca06", "6650a1b2c3d4e5f6a7b8ca07"
    await repositorio.save(
        caducado,
        _documento(
            ObjectId(),
            propietario=cuenta,
            creadoEn=ahora - timedelta(hours=30),
            expiraEn=ahora - timedelta(hours=6),
        ),
        INSTANTANEA,
    )
    await repositorio.save(anonimo, _documento(ObjectId()), INSTANTANEA)

    for analisis, propietario in ((caducado, cuenta), (anonimo, PROPIETARIO)):
        guardado = await repositorio.keep(
            analisis, propietario, name="No", dataset_id=ObjectId(), now=ahora
        )
        assert guardado is None, analisis
    assert await base[ANALYSES].count_documents({"nombre": "No"}) == 0


@pytest.mark.asyncio
async def test_los_metadatos_de_un_analisis_se_leen_sin_su_instantanea(base: Db) -> None:
    """Guardarlo con nombre solo necesita sus metadatos: sobre qué datos, y de qué versión, se
    calculó (CU-11, paso 2)."""
    repositorio = AnalysisRepository(base, block_bytes=100)
    modificado = _ahora() - timedelta(minutes=5)
    guardado = await repositorio.save(
        ANALISIS, _documento(ObjectId(), conjuntoModificadoEn=modificado), INSTANTANEA
    )
    assert guardado.expires_at is not None

    leido = await repositorio.metadata(ANALISIS, PROPIETARIO, now=_ahora())

    assert leido == guardado and leido.dataset_modified_at == modificado
    assert await repositorio.metadata(ANALISIS, OTRO, now=_ahora()) is None
    assert await repositorio.metadata("no-es-un-identificador", PROPIETARIO, now=_ahora()) is None
    despues = guardado.expires_at + timedelta(seconds=1)
    assert await repositorio.metadata(ANALISIS, PROPIETARIO, now=despues) is None


@pytest.mark.asyncio
async def test_los_bloques_de_los_analisis_tienen_su_indice(base: Db) -> None:
    indices = await base[ANALYSES].index_information()
    assert indices["bloques"]["key"] == [("analisisId", 1), ("n", 1)]
    assert indices["bloques"]["partialFilterExpression"] == {"tipo": "bloque"}


@pytest.mark.asyncio
async def test_eliminar_el_conjunto_elimina_sus_analisis_con_sus_bloques(base: Db) -> None:
    """PR-5 y RF-SES-08."""
    conjuntos = DatasetRepository(base)
    ahora = _ahora()
    conjunto = await conjuntos.create(
        DatasetDocument(
            name="Anexo B.1",
            origin="manual",  # type: ignore[arg-type]
            owner=PROPIETARIO,
            columns=(ColumnDocument(name="Puntaje", scale="metrica", inferred=True),),  # type: ignore[arg-type]
            row_count=2,
            block_count=0,
            created_at=ahora,
            modified_at=ahora,
            expires_at=ahora + timedelta(hours=24),
        ),
        [[62], [71]],
    )
    await AnalysisRepository(base, block_bytes=100).save(
        ANALISIS, _documento(conjunto), INSTANTANEA
    )
    assert await base[ANALYSES].count_documents({"conjuntoId": conjunto}) > 1

    assert await conjuntos.delete(str(conjunto), PROPIETARIO)
    assert await base[ANALYSES].count_documents({}) == 0
    assert await base[DATASETS].count_documents({}) == 0
