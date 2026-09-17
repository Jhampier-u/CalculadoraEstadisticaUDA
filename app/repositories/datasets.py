"""Repositorio de conjuntos de datos: metadatos y bloques de filas en ``conjuntos_datos``.

**Bloques.** Un documento de MongoDB no puede pasar de 16 MB, y un conjunto de 100 000 filas
y 50 columnas (RNF-REN-02) ocupa bastante más. Los metadatos van en un documento y las
filas, en bloques de filas consecutivas de hasta 8 MB, en la misma colección y con la misma
caducidad, así que el índice TTL borra el conjunto entero.

**Orden de las escrituras.** MongoDB sin réplicas no ofrece transacciones de varios
documentos, así que el orden hace el papel de la transacción:

- al crear, primero los bloques y después los metadatos: un conjunto visible siempre tiene
  todas sus filas;
- al sustituir el contenido (E-18), primero los bloques nuevos, con otra generación; después
  los metadatos pasan a ella en una sola escritura, condicionada a que nadie se haya
  adelantado; y solo entonces se borran los bloques de la generación sustituida;
- al prorrogar la caducidad, primero los bloques: nunca caducan antes que sus metadatos; al
  acortarla, primero los metadatos, por lo mismo;
- al copiar, primero los bloques y después los metadatos, como al crear;
- al eliminar, primero los metadatos: el conjunto deja de existir en ese instante, y sus
  bloques y análisis se borran a continuación.

**Lo que conserva una cuenta** (decisión 16 y CU-11 del E-28, PR-5). Un conjunto de trabajo, el
que abre y edita la rejilla, caduca a las 24 horas de su última modificación, con cuenta o sin
ella. Guardar un análisis con nombre conserva una **copia** de los datos con los que se calculó
(:meth:`DatasetRepository.save_copy`), sin caducidad hasta que su dueño la borre: CU-11 pide
restaurar el conjunto «tal como se guardaron», y la rejilla se sigue editando, vaciando y
sustituyendo. Una copia guardada no se edita y nunca es la que abre la rejilla; «Abrir» crea
con ella un conjunto de trabajo nuevo (:meth:`DatasetRepository.open_saved`), y al borrar el
último análisis guardado con esos datos la copia se borra (:meth:`DatasetRepository.discard_saved`).

**Conjuntos guardados con nombre propio** (RF-SES-05, WP-B). «Guardar datos» guarda por sí misma
la versión que muestra la rejilla (:meth:`DatasetRepository.save_named`): es la misma copia, con su
nombre y la fecha en que se guardó (``guardadoEn``). Unos mismos datos se conservan una sola vez,
los guarde la cuenta como conjunto, con sus análisis o de las dos maneras, y la copia se conserva
mientras la use algo guardado. Eliminar un conjunto guardado
(:meth:`DatasetRepository.forget_named`) lo borra entero si no lo usa ningún análisis guardado; si lo
usa alguno, solo deja de estar guardado con nombre y sus datos se quedan con esos análisis, que así
se siguen abriendo y recalculando (CU-11), hasta que se borre el último.

Una lectura que encuentra el conjunto a medio borrar, por el índice TTL o por una
eliminación, no lo devuelve.

**Consultas.** Cada filtro se construye con valores de tipo comprobado: el identificador,
con la forma de un ObjectId; el propietario, con la de una huella. Ningún texto del usuario
es nunca una clave de un documento ni de un filtro.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

import bson
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.capacity import dataset_memory, reserve_memory
from app.repositories.collections import ANALYSES, DATASETS
from app.repositories.documents import (
    ColumnDocument,
    DatasetDocument,
    RowBlockDocument,
    to_mongo_precision,
)
from app.repositories.filters import alive, check_owner, object_id_or_none
from app.repositories.updates import check_block_updates
from core.models import CellValue

__all__ = [
    "BLOCK_BYTES",
    "DatasetRepository",
    "ForgottenDataset",
    "SavedDataset",
    "StoredDataset",
    "split_into_blocks",
]

MIB: Final = 1024 * 1024
BLOCK_BYTES: Final = 8 * MIB
"""Tamaño máximo de un bloque de filas: la mitad del límite de un documento de MongoDB."""

_MAX_ROW_BYTES: Final = 16 * MIB - 64 * 1024
"""Una sola fila tiene que caber en un documento, con el margen de sus campos."""

_MILLISECOND: Final = timedelta(milliseconds=1)
_WORKING: Final = {"guardadoDe": None}
"""Filtro de los conjuntos de trabajo: los que abre y edita la rejilla, no las copias guardadas."""
_REPLACED_FIELDS: Final = (
    "columnas",
    "nFilas",
    "nBloques",
    "generacion",
    "modificadoEn",
    "expiraEn",
)


@dataclass(frozen=True, slots=True)
class StoredDataset:
    """Un conjunto leído: su identificador, sus metadatos y todas sus filas."""

    id: ObjectId
    document: DatasetDocument
    rows: tuple[tuple[CellValue, ...], ...]


@dataclass(frozen=True, slots=True)
class SavedDataset:
    """Un conjunto guardado con nombre propio (RF-SES-05): su identificador y sus metadatos.

    Sin sus filas: para listarlo, abrirlo o eliminarlo no hace falta leerlas.
    """

    id: ObjectId
    document: DatasetDocument


@dataclass(frozen=True, slots=True)
class ForgottenDataset:
    """Un conjunto guardado que se acaba de eliminar, tal como estaba, y qué ha sido de sus datos."""

    document: DatasetDocument
    kept: bool
    """Si sus datos se conservan porque los usa algún análisis guardado (WP-B, CU-11)."""


def split_into_blocks(
    rows: Sequence[Sequence[CellValue]], *, max_bytes: int = BLOCK_BYTES
) -> list[tuple[int, list[list[CellValue]]]]:
    """Reparte las filas en bloques consecutivos que no pasan de ``max_bytes`` en BSON.

    Una fila que por sí sola supera el presupuesto va en un bloque para ella sola.

    Raises:
        ValueError: si una fila no cabe en ningún documento de MongoDB.
    """
    blocks: list[tuple[int, list[list[CellValue]]]] = []
    current: list[list[CellValue]] = []
    current_bytes = 0
    start = 0
    for index, row in enumerate(rows):
        size = len(bson.encode({"f": list(row)}))
        if size > _MAX_ROW_BYTES:
            raise ValueError(
                f"La fila {index + 1} ocupa {size / MIB:.1f} MB, y un documento de MongoDB no "
                "puede pasar de 16 MB."
            )
        if current and current_bytes + size > max_bytes:
            blocks.append((start, current))
            start, current, current_bytes = index, [], 0
        current.append(list(row))
        current_bytes += size
    if current:
        blocks.append((start, current))
    return blocks


def _check_width(rows: Sequence[Sequence[CellValue]], width: int) -> None:
    for index, row in enumerate(rows):
        if len(row) != width:
            raise ValueError(f"La fila {index + 1} tiene {len(row)} celdas y hay {width} columnas.")


def _block_documents(
    dataset_id: ObjectId,
    metadata: DatasetDocument,
    blocks: Sequence[tuple[int, list[list[CellValue]]]],
) -> list[dict[str, Any]]:
    """Los bloques de filas de unos metadatos, con su generación y su caducidad."""
    return [
        RowBlockDocument.model_validate(
            {
                "conjuntoId": dataset_id,
                "propietario": metadata.owner,
                "generacion": metadata.generation,
                "desde": start,
                "filas": block_rows,
                "expiraEn": metadata.expires_at,
            }
        ).to_mongo()
        for start, block_rows in blocks
    ]


class DatasetRepository:
    """Lectura y escritura de conjuntos de datos, siempre dentro de un propietario."""

    def __init__(
        self, db: AsyncDatabase[dict[str, Any]], *, block_bytes: int = BLOCK_BYTES
    ) -> None:
        self._datasets = db[DATASETS]
        self._analyses = db[ANALYSES]
        self._block_bytes = block_bytes

    async def create(
        self, document: DatasetDocument, rows: Sequence[Sequence[CellValue]]
    ) -> ObjectId:
        """Guarda un conjunto nuevo y devuelve su identificador.

        Raises:
            ValueError: si las filas no son las que declaran los metadatos, o una no cabe.
            pydantic.ValidationError: si un documento no es válido (RNF-BDD-03).
        """
        if len(rows) != document.row_count:
            raise ValueError(
                f"Los metadatos declaran {document.row_count} filas y llegan {len(rows)}."
            )
        _check_width(rows, len(document.columns))

        dataset_id = ObjectId()
        blocks = split_into_blocks(rows, max_bytes=self._block_bytes)
        metadata = DatasetDocument.model_validate({**document.to_mongo(), "nBloques": len(blocks)})
        block_documents = _block_documents(dataset_id, metadata, blocks)
        if block_documents:
            await self._datasets.insert_many(block_documents, ordered=True)
        try:
            await self._datasets.insert_one({"_id": dataset_id, **metadata.to_mongo()})
        except BaseException:
            await self._datasets.delete_many({"conjuntoId": dataset_id, "tipo": "bloque"})
            raise
        return dataset_id

    async def get(self, dataset_id: str, owner: str, *, now: datetime) -> StoredDataset | None:
        """El conjunto con sus filas, si existe, es del propietario y no ha caducado."""
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None:
            return None
        found = await self._datasets.find_one(
            {"_id": oid, "tipo": "conjunto", "propietario": owner, **alive(now)}
        )
        return None if found is None else await self._with_rows(oid, found)

    async def latest(self, owner: str, *, now: datetime) -> StoredDataset | None:
        """El conjunto vigente que el propietario ha modificado más recientemente, con sus filas.

        Es el que muestra la rejilla al cargar la pantalla, también tras una recarga
        accidental (RF-DAT-09). Nunca es la copia de los datos de un análisis guardado, que no se
        edita (CU-11).
        """
        check_owner(owner)
        found = await self._datasets.find_one(
            {"tipo": "conjunto", "propietario": owner, **_WORKING, **alive(now)},
            sort=[("modificadoEn", DESCENDING), ("_id", DESCENDING)],
        )
        return None if found is None else await self._with_rows(found["_id"], found)

    async def owned(self, owner: str, *, now: datetime) -> list[StoredDataset]:
        """Todos los conjuntos vigentes de un propietario, con sus filas, del más reciente.

        Lo usa el derecho de portabilidad (RNF-PRI-04, E-27): quien pide sus datos se los
        lleva todos, no solo el que tenga abierto en la rejilla.
        """
        check_owner(owner)
        cursor = self._datasets.find(
            {"tipo": "conjunto", "propietario": owner, **alive(now)},
            sort=[("modificadoEn", DESCENDING), ("_id", DESCENDING)],
        )
        datasets = []
        async for found in cursor:
            stored = await self._with_rows(found["_id"], found)
            if stored is not None:
                datasets.append(stored)
        return datasets

    async def _with_rows(self, oid: ObjectId, found: Mapping[str, Any]) -> StoredDataset | None:
        """Los metadatos leídos con las filas de su generación, si están enteras.

        Antes de traer las filas se reserva la memoria que van a ocupar (RNF-REN-04): medido con
        20 cálculos a la vez sobre 100 000 filas, las cargas simultáneas eran las que la agotaban.
        """
        document = DatasetDocument.from_mongo(found)
        await reserve_memory(dataset_memory(document.row_count, len(document.columns)))
        rows: list[tuple[CellValue, ...]] = []
        blocks = 0
        cursor = self._datasets.find(
            {"conjuntoId": oid, "tipo": "bloque", "generacion": document.generation},
            sort=[("desde", ASCENDING)],
        )
        async for block in cursor:
            if block["desde"] != len(rows):
                return None
            rows.extend(tuple(row) for row in block["filas"])
            blocks += 1
        if blocks != document.block_count or len(rows) != document.row_count:
            return None
        return StoredDataset(id=oid, document=document, rows=tuple(rows))

    async def replace(
        self,
        dataset_id: ObjectId,
        owner: str,
        *,
        columns: Sequence[ColumnDocument],
        rows: Sequence[Sequence[CellValue]],
        expected_generation: ObjectId | None,
        modified_at: datetime,
        expires_at: datetime | None,
    ) -> DatasetDocument | None:
        """Sustituye las columnas y las filas de un conjunto, que conserva su identificador (E-18).

        Es como la rejilla guarda cada edición. Solo escribe si el conjunto sigue vigente, es
        del propietario y su generación es ``expected_generation``, la del contenido sobre el
        que se hizo la edición. Si otra escritura se ha adelantado, no escribe nada y devuelve
        ``None``. La fecha de modificación siempre avanza, aunque dos escrituras caigan en el
        mismo milisegundo, porque el identificador de un análisis depende de ella (E-16).

        La copia de los datos de un análisis guardado no se sustituye (CU-11): no escribe nada y
        devuelve ``None``.

        Raises:
            ValueError: si una fila no tiene una celda por columna, o una no cabe.
            pydantic.ValidationError: si los metadatos no son válidos (RNF-BDD-03).
        """
        check_owner(owner)
        _check_width(rows, len(columns))
        current_filter = {
            "_id": dataset_id,
            "tipo": "conjunto",
            "propietario": owner,
            "generacion": expected_generation,
            **_WORKING,
        }
        found = await self._datasets.find_one({**current_filter, **alive(modified_at)})
        if found is None:
            return None
        current = DatasetDocument.from_mongo(found)
        blocks = split_into_blocks(rows, max_bytes=self._block_bytes)
        updated = DatasetDocument.model_validate(
            {
                **current.to_mongo(),
                "columnas": [column.to_mongo() for column in columns],
                "nFilas": len(rows),
                "nBloques": len(blocks),
                "generacion": ObjectId(),
                "modificadoEn": max(modified_at, current.modified_at + _MILLISECOND),
                "expiraEn": expires_at,
            }
        )
        new_blocks = {"conjuntoId": dataset_id, "tipo": "bloque", "generacion": updated.generation}
        block_documents = _block_documents(dataset_id, updated, blocks)
        if block_documents:
            await self._datasets.insert_many(block_documents, ordered=True)
        written = updated.to_mongo()
        try:
            result = await self._datasets.update_one(
                current_filter, {"$set": {field: written[field] for field in _REPLACED_FIELDS}}
            )
        except BaseException:
            await self._datasets.delete_many(new_blocks)
            raise
        if result.matched_count != 1:
            await self._datasets.delete_many(new_blocks)
            return None
        # Solo los de la generación sustituida: los de una escritura posterior, que puede
        # haberse adelantado a este borrado, son de otra generación.
        await self._datasets.delete_many(
            {"conjuntoId": dataset_id, "tipo": "bloque", "generacion": expected_generation}
        )
        return updated

    async def update_columns(
        self,
        dataset_id: ObjectId,
        owner: str,
        columns: Sequence[ColumnDocument],
        *,
        modified_at: datetime,
        expires_at: datetime | None,
    ) -> bool:
        """Cambia las columnas de un conjunto vigente y prorroga su caducidad (RF-SES-02).

        Como :meth:`replace`, nunca las de la copia de los datos de un análisis guardado (CU-11).

        Raises:
            pydantic.ValidationError: si los metadatos o algún bloque que dejaría no son válidos
                (RNF-BDD-03). No se escribe nada.
        """
        check_owner(owner)
        working = {"_id": dataset_id, "tipo": "conjunto", "propietario": owner, **_WORKING}
        found = await self._datasets.find_one({**working, **alive(modified_at)})
        if found is None:
            return False
        updated = DatasetDocument.model_validate(
            {
                **DatasetDocument.from_mongo(found).to_mongo(),
                "columnas": [column.to_mongo() for column in columns],
                "modificadoEn": modified_at,
                "expiraEn": expires_at,
            }
        )
        blocks = {"conjuntoId": dataset_id, "tipo": "bloque"}
        prorogued = {"expiraEn": updated.expires_at}
        await check_block_updates(self._datasets, blocks, RowBlockDocument, prorogued)
        # Primero los bloques: nunca deben caducar antes que sus metadatos.
        await self._datasets.update_many(blocks, {"$set": prorogued})
        result = await self._datasets.update_one(
            working,
            {
                "$set": {
                    "columnas": [column.to_mongo() for column in updated.columns],
                    "modificadoEn": updated.modified_at,
                    "expiraEn": updated.expires_at,
                }
            },
        )
        return result.matched_count == 1

    async def delete(self, dataset_id: str, owner: str) -> bool:
        """Elimina el conjunto, sus bloques y sus análisis. ``False`` si no era del propietario."""
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None:
            return False
        result = await self._datasets.delete_one(
            {"_id": oid, "tipo": "conjunto", "propietario": owner}
        )
        if result.deleted_count == 0:
            return False
        await self._datasets.delete_many({"conjuntoId": oid, "tipo": "bloque"})
        await self._analyses.delete_many({"conjuntoId": oid, "propietario": owner})
        return True

    # ─────────────── la copia de los datos de un análisis guardado (CU-11, E-28) ───────────────

    async def save_copy(
        self,
        dataset_id: ObjectId,
        owner: str,
        *,
        modified_at: datetime | None,
        name: str,
        now: datetime,
        expires_at: datetime,
    ) -> ObjectId | None:
        """La copia de los datos con los que se calculó un análisis que se va a guardar (CU-11).

        ``modified_at`` es la versión de los datos con que se calculó el análisis. Si el conjunto
        ya no está en esa versión, esos datos ya no existen y no se copia nada: devuelve ``None``,
        igual que si el conjunto no es de la cuenta o ya no está. Dos análisis guardados con los
        mismos datos comparten la copia, y un análisis calculado sobre la propia copia se guarda
        con ella.

        La copia se crea con ``expires_at``: quien guarda el análisis se la quita después con
        :meth:`keep_saved`, y un guardado interrumpido no deja nada que no caduque. Solo de un
        usuario registrado, como el guardado (RF-SES-05).
        """
        check_owner(owner)
        if modified_at is None or not owner.startswith("usuario:"):
            return None
        found = await self._datasets.find_one(
            {"_id": dataset_id, "tipo": "conjunto", "propietario": owner, **alive(now)}
        )
        if found is None:
            return None
        source = DatasetDocument.from_mongo(found)
        if source.modified_at != modified_at:
            return None
        if source.saved_from is not None:
            return dataset_id
        existing = await self._datasets.find_one(
            {
                "tipo": "conjunto",
                "propietario": owner,
                "guardadoDe": dataset_id,
                "modificadoEn": source.modified_at,
                **alive(now),
            },
            projection={"_id": 1},
        )
        if existing is not None:
            copy_id: ObjectId = existing["_id"]
            return copy_id
        return await self._clone(
            dataset_id,
            source,
            {"nombre": name, "guardadoDe": dataset_id, "expiraEn": expires_at},
        )

    async def keep_saved(self, dataset_id: ObjectId, owner: str) -> bool:
        """Quita la caducidad a la copia de los datos de un análisis guardado (decisión 16).

        Primero a los bloques, que nunca deben caducar antes que sus metadatos. ``False`` si no es
        una copia guardada del propietario.

        Raises:
            pydantic.ValidationError: si la copia o alguno de sus bloques no quedarían válidos
                (RNF-BDD-03). No se escribe nada: lo que su modelo no admite no se hace permanente.
        """
        check_owner(owner)
        saved = {
            "_id": dataset_id,
            "tipo": "conjunto",
            "propietario": owner,
            "guardadoDe": {"$ne": None},
        }
        found = await self._datasets.find_one(saved)
        if found is None:
            return False
        kept = {"expiraEn": None}
        DatasetDocument.updated(found, kept)
        blocks = {"conjuntoId": dataset_id, "tipo": "bloque", "propietario": owner}
        await check_block_updates(self._datasets, blocks, RowBlockDocument, kept)
        await self._datasets.update_many(blocks, {"$set": kept})
        result = await self._datasets.update_one(saved, {"$set": kept})
        return result.matched_count == 1

    async def open_saved(
        self, dataset_id: ObjectId, owner: str, *, now: datetime, expires_at: datetime
    ) -> ObjectId | None:
        """Abre en la rejilla los datos de un análisis guardado (CU-11, paso 4) o de un conjunto
        guardado con nombre propio (RF-SES-05).

        Crea con ellos un conjunto de trabajo nuevo, modificado ahora: es el que abre la rejilla,
        que lo edita, lo vacía o lo sustituye sin tocar lo guardado, y no está guardado con nombre.
        ``None`` si el conjunto no existe, no es del propietario o ha caducado.
        """
        check_owner(owner)
        found = await self._datasets.find_one(
            {"_id": dataset_id, "tipo": "conjunto", "propietario": owner, **alive(now)}
        )
        if found is None:
            return None
        moment = to_mongo_precision(now)
        return await self._clone(
            dataset_id,
            DatasetDocument.from_mongo(found),
            {
                "guardadoDe": None,
                "guardadoEn": None,
                "creadoEn": moment,
                "modificadoEn": moment,
                "expiraEn": expires_at,
            },
        )

    async def discard_saved(self, dataset_id: ObjectId, owner: str) -> bool:
        """Borra la copia de los datos de un análisis guardado cuando ya no la usa nada guardado.

        Es lo que pasa al borrar el último análisis guardado con esos datos (decisión 16, PR-5):
        se borra entera, con los análisis sin guardar que se calcularon sobre ella. No hace nada,
        y devuelve ``False``, si no es una copia guardada del propietario, si aún respalda algún
        análisis guardado o si está guardada también por sí misma, con nombre propio (RF-SES-05).
        """
        check_owner(owner)
        found = await self._datasets.find_one(
            {
                "_id": dataset_id,
                "tipo": "conjunto",
                "propietario": owner,
                "guardadoDe": {"$ne": None},
                "guardadoEn": None,
            },
            projection={"_id": 1},
        )
        if found is None or await self._backs_saved_analysis(dataset_id, owner):
            return False
        return await self.delete(str(dataset_id), owner)

    # ─────────────── los conjuntos guardados con nombre propio (RF-SES-05, WP-B) ───────────────

    async def save_named(
        self,
        dataset_id: ObjectId,
        owner: str,
        *,
        generation: ObjectId | None,
        name: str,
        now: datetime,
        expires_at: datetime,
    ) -> SavedDataset | None:
        """Guarda con nombre propio los datos de un conjunto de trabajo, tal como los muestra la
        rejilla (RF-SES-05).

        ``generation`` es la del contenido que muestra la rejilla, que lo envía con su versión (E-18).
        Si el conjunto ya no está en ella, porque otra pestaña lo ha cambiado, los datos que se ven ya
        no existen: no se guarda nada y devuelve ``None``, igual que si no es un conjunto de trabajo
        vigente de la cuenta. Solo de un usuario registrado, como el guardado de un análisis.

        Guarda la copia de :meth:`save_copy`, así que unos mismos datos se conservan una sola vez: la
        copia que ya usa un análisis guardado queda guardada también con este nombre. Si esos datos
        ya estaban guardados con nombre, no cambia nada y devuelve ese conjunto, con el suyo: quien
        llama compara los nombres.

        El orden hace de transacción, como al guardar un análisis: la copia se crea con
        ``expires_at``, y solo después recibe el nombre y pierde la caducidad, primero en sus bloques.
        Un guardado interrumpido no deja nada para siempre, y repetirlo lo completa.

        Raises:
            pydantic.ValidationError: si la copia o alguno de sus bloques no quedarían válidos
                (RNF-BDD-03), como con un nombre en blanco. No se hace permanente nada.
        """
        check_owner(owner)
        if not owner.startswith("usuario:"):
            return None
        found = await self._datasets.find_one(
            {
                "_id": dataset_id,
                "tipo": "conjunto",
                "propietario": owner,
                "generacion": generation,
                **_WORKING,
                **alive(now),
            }
        )
        if found is None:
            return None
        copy_id = await self.save_copy(
            dataset_id,
            owner,
            modified_at=DatasetDocument.from_mongo(found).modified_at,
            name=name,
            now=now,
            expires_at=expires_at,
        )
        if copy_id is None:
            return None
        document = await self._name_copy(copy_id, owner, name=name, now=now)
        return None if document is None else SavedDataset(id=copy_id, document=document)

    async def _name_copy(
        self, copy_id: ObjectId, owner: str, *, name: str, now: datetime
    ) -> DatasetDocument | None:
        """Pone nombre a una copia y le quita la caducidad: queda guardada por sí misma (RF-SES-05).

        Si ya lo estaba, con este nombre o con otro, la deja como está. La escritura de los
        metadatos está condicionada a que nadie se haya adelantado a guardarla.
        """
        copy = {
            "_id": copy_id,
            "tipo": "conjunto",
            "propietario": owner,
            "guardadoDe": {"$ne": None},
        }
        found = await self._datasets.find_one(copy)
        if found is None:
            return None
        current = DatasetDocument.from_mongo(found)
        if current.saved_at is not None:
            return current
        named = {"nombre": name, "guardadoEn": now, "expiraEn": None}
        DatasetDocument.updated(found, named)
        blocks = {"conjuntoId": copy_id, "tipo": "bloque", "propietario": owner}
        kept = {"expiraEn": None}
        await check_block_updates(self._datasets, blocks, RowBlockDocument, kept)
        # Primero los bloques: nunca deben caducar antes que sus metadatos.
        await self._datasets.update_many(blocks, {"$set": kept})
        updated = await self._datasets.find_one_and_update(
            {**copy, "guardadoEn": None}, {"$set": named}, return_document=ReturnDocument.AFTER
        )
        if updated is None:
            again = await self._datasets.find_one(copy)
            return None if again is None else DatasetDocument.from_mongo(again)
        return DatasetDocument.from_mongo(updated)

    async def saved_datasets(self, owner: str, *, now: datetime) -> list[SavedDataset]:
        """Los conjuntos que el usuario ha guardado con nombre propio, del más reciente (RF-SES-05)."""
        check_owner(owner)
        cursor = self._datasets.find(
            {"tipo": "conjunto", "propietario": owner, "guardadoEn": {"$ne": None}, **alive(now)},
            sort=[("guardadoEn", DESCENDING), ("_id", DESCENDING)],
        )
        return [
            SavedDataset(id=found["_id"], document=DatasetDocument.from_mongo(found))
            async for found in cursor
        ]

    async def saved_dataset(
        self, dataset_id: str, owner: str, *, now: datetime
    ) -> SavedDataset | None:
        """Un conjunto guardado con nombre propio, si existe y es del propietario (RF-SES-10)."""
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None:
            return None
        found = await self._datasets.find_one(
            {
                "_id": oid,
                "tipo": "conjunto",
                "propietario": owner,
                "guardadoEn": {"$ne": None},
                **alive(now),
            }
        )
        return (
            None
            if found is None
            else SavedDataset(id=oid, document=DatasetDocument.from_mongo(found))
        )

    async def forget_named(self, dataset_id: str, owner: str) -> ForgottenDataset | None:
        """Elimina un conjunto guardado con nombre propio (RF-SES-05), ya confirmado (RNF-USA-03).

        Si no lo usa ningún análisis guardado, se borra entero, con sus bloques y con los análisis
        sin guardar calculados sobre él (PR-5). Si lo usa alguno, borrarlo impediría abrir y
        recalcular ese análisis con sus datos (CU-11): solo deja de estar guardado con nombre, y sus
        datos se quedan, sin caducidad, con los análisis que los usan, hasta que se borre el último
        (:meth:`discard_saved`). ``None`` si no es un conjunto guardado del propietario.

        Raises:
            pydantic.ValidationError: si el conjunto no es válido (RNF-BDD-03). No se escribe nada.
        """
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None:
            return None
        named = {"_id": oid, "tipo": "conjunto", "propietario": owner, "guardadoEn": {"$ne": None}}
        found = await self._datasets.find_one(named)
        if found is None:
            return None
        document = DatasetDocument.from_mongo(found)
        if await self._backs_saved_analysis(oid, owner):
            forgotten = {"guardadoEn": None}
            DatasetDocument.updated(found, forgotten)
            result = await self._datasets.update_one(named, {"$set": forgotten})
            return ForgottenDataset(document, kept=True) if result.matched_count == 1 else None
        deleted = await self._datasets.delete_one(named)
        if deleted.deleted_count == 0:
            return None
        await self._datasets.delete_many({"conjuntoId": oid, "tipo": "bloque"})
        await self._analyses.delete_many({"conjuntoId": oid, "propietario": owner})
        return ForgottenDataset(document, kept=False)

    async def _clone(
        self, source_id: ObjectId, source: DatasetDocument, changes: Mapping[str, Any]
    ) -> ObjectId | None:
        """Copia un conjunto con todas sus filas y los cambios de metadatos que se indiquen.

        Los bloques de la generación vigente se copian dentro de MongoDB, sin traer las filas a la
        aplicación: copiar 100 000 filas no ocupa memoria del presupuesto (RNF-REN-04). Después se
        escriben los metadatos, como al crear. Si mientras tanto el contenido del original se ha
        sustituido, sus bloques ya no están enteros: se borra lo copiado y devuelve ``None``.

        Raises:
            pydantic.ValidationError: si los metadatos o algún bloque de la copia no son válidos
                (RNF-BDD-03). No se copia nada.
        """
        metadata = DatasetDocument.model_validate({**source.to_mongo(), **changes})
        copy_id = ObjectId()
        source_blocks = {"conjuntoId": source_id, "tipo": "bloque", "generacion": source.generation}
        copied = {"conjuntoId": copy_id, "expiraEn": metadata.expires_at}
        await check_block_updates(self._datasets, source_blocks, RowBlockDocument, copied)
        pipeline: list[dict[str, Any]] = [
            {"$match": source_blocks},
            {"$unset": "_id"},
            {"$set": {field: {"$literal": value} for field, value in copied.items()}},
            {"$merge": {"into": DATASETS, "whenMatched": "fail", "whenNotMatched": "insert"}},
        ]
        await (await self._datasets.aggregate(pipeline)).to_list()
        copied_blocks = {"conjuntoId": copy_id, "tipo": "bloque"}
        if await self._datasets.count_documents(copied_blocks) != source.block_count:
            await self._datasets.delete_many(copied_blocks)
            return None
        try:
            await self._datasets.insert_one({"_id": copy_id, **metadata.to_mongo()})
        except BaseException:
            await self._datasets.delete_many(copied_blocks)
            raise
        return copy_id

    async def _backs_saved_analysis(self, dataset_id: ObjectId, owner: str) -> bool:
        """Si algún análisis guardado con nombre se calculó sobre el conjunto (decisión 16)."""
        found = await self._analyses.find_one(
            {
                "tipo": "analisis",
                "conjuntoId": dataset_id,
                "propietario": owner,
                "nombre": {"$ne": None},
            },
            projection={"_id": 1},
        )
        return found is not None
