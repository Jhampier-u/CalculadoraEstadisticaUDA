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
- al eliminar, primero los metadatos: el conjunto deja de existir en ese instante, y sus
  bloques y análisis se borran a continuación.

**Lo que conserva una cuenta** (decisión 16 del E-28, PR-5). Un conjunto caduca a las 24 horas
de su última modificación, con cuenta o sin ella, salvo el que respalda un análisis guardado
con nombre (CU-11), que se conserva hasta que su dueño lo borre. Por eso una escritura que
modifica un conjunto de una cuenta no le pone la caducidad que trae si respalda alguno, y
:meth:`DatasetRepository.release` se la devuelve cuando deja de respaldarlo. El guardado lo
marca primero en el análisis y después quita la caducidad del conjunto, y la escritura vuelve
a mirar al terminar: así, si los dos se cruzan, el conjunto guardado no queda caducando.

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
from pymongo import ASCENDING, DESCENDING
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
from core.models import CellValue

__all__ = ["BLOCK_BYTES", "DatasetRepository", "StoredDataset", "split_into_blocks"]

MIB: Final = 1024 * 1024
BLOCK_BYTES: Final = 8 * MIB
"""Tamaño máximo de un bloque de filas: la mitad del límite de un documento de MongoDB."""

_MAX_ROW_BYTES: Final = 16 * MIB - 64 * 1024
"""Una sola fila tiene que caber en un documento, con el margen de sus campos."""

_MILLISECOND: Final = timedelta(milliseconds=1)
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
        accidental (RF-DAT-09).
        """
        check_owner(owner)
        found = await self._datasets.find_one(
            {"tipo": "conjunto", "propietario": owner, **alive(now)},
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

        Un conjunto que respalda un análisis guardado se escribe sin caducidad, pida la que pida
        quien edita (decisión 16).

        Raises:
            ValueError: si una fila no tiene una celda por columna, o una no cabe.
            pydantic.ValidationError: si los metadatos no son válidos (RNF-BDD-03).
        """
        check_owner(owner)
        _check_width(rows, len(columns))
        if expires_at is not None and await self._backs_saved_analysis(dataset_id, owner):
            expires_at = None
        current_filter = {
            "_id": dataset_id,
            "tipo": "conjunto",
            "propietario": owner,
            "generacion": expected_generation,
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
        if await self._kept_meanwhile(dataset_id, owner, expires_at):
            return updated.model_copy(update={"expires_at": None})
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

        Como :meth:`replace`, sin caducidad si respalda un análisis guardado (decisión 16).
        """
        check_owner(owner)
        if expires_at is not None and await self._backs_saved_analysis(dataset_id, owner):
            expires_at = None
        found = await self._datasets.find_one(
            {"_id": dataset_id, "tipo": "conjunto", "propietario": owner, **alive(modified_at)}
        )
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
        # Primero los bloques: nunca deben caducar antes que sus metadatos.
        await self._datasets.update_many(
            {"conjuntoId": dataset_id, "tipo": "bloque"}, {"$set": {"expiraEn": updated.expires_at}}
        )
        result = await self._datasets.update_one(
            {"_id": dataset_id, "tipo": "conjunto", "propietario": owner},
            {
                "$set": {
                    "columnas": [column.to_mongo() for column in updated.columns],
                    "modificadoEn": updated.modified_at,
                    "expiraEn": updated.expires_at,
                }
            },
        )
        if result.matched_count != 1:
            return False
        await self._kept_meanwhile(dataset_id, owner, updated.expires_at)
        return True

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

    async def keep(self, dataset_id: str, owner: str, *, name: str) -> bool:
        """Deja el conjunto guardado: con su nombre y sin caducidad (RF-SES-05).

        Los bloques de filas pierden la caducidad con él: el índice TTL borra por fecha, y una
        fecha en un bloque se llevaría por delante las filas de un conjunto guardado.
        """
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None or not owner.startswith("usuario:"):
            return False
        updated = await self._datasets.update_one(
            {"_id": oid, "tipo": "conjunto", "propietario": owner},
            {"$set": {"nombre": name, "expiraEn": None}},
        )
        if updated.matched_count == 0:
            return False
        await self._datasets.update_many(
            {"conjuntoId": oid, "tipo": "bloque", "propietario": owner},
            {"$set": {"expiraEn": None}},
        )
        return True

    async def release(self, dataset_id: ObjectId, owner: str, *, expires_at: datetime) -> bool:
        """Devuelve la caducidad a un conjunto guardado que ya no respalda ningún análisis guardado.

        Es lo que pasa al borrar el último análisis guardado de un conjunto: vuelve a caducar,
        con la caducidad de una modificación de ahora (decisión 16). No hace nada, y devuelve
        ``False``, si el conjunto no es del propietario, si ya caduca o si aún respalda alguno.

        Raises:
            pydantic.ValidationError: si la caducidad no es posterior a su última modificación.
        """
        check_owner(owner)
        found = await self._datasets.find_one(
            {"_id": dataset_id, "tipo": "conjunto", "propietario": owner, "expiraEn": None}
        )
        if found is None or await self._backs_saved_analysis(dataset_id, owner):
            return False
        document = DatasetDocument.model_validate(
            {**DatasetDocument.from_mongo(found).to_mongo(), "expiraEn": expires_at}
        )
        released = await self._set_expiry(dataset_id, owner, document.expires_at, only_kept=True)
        await self._kept_meanwhile(dataset_id, owner, document.expires_at)
        return released

    async def _backs_saved_analysis(self, dataset_id: ObjectId, owner: str) -> bool:
        """Si algún análisis guardado con nombre se calculó sobre el conjunto (decisión 16).

        Solo una cuenta guarda análisis, así que por una sesión anónima no hace falta preguntar.
        """
        if not owner.startswith("usuario:"):
            return False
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

    async def _kept_meanwhile(
        self, dataset_id: ObjectId, owner: str, written: datetime | None
    ) -> bool:
        """Si se acaba de escribir una caducidad y entretanto se ha guardado un análisis del
        conjunto, se la quita: la escritura no puede dejar caducando lo guardado."""
        if written is None or not await self._backs_saved_analysis(dataset_id, owner):
            return False
        await self._set_expiry(dataset_id, owner, None)
        return True

    async def _set_expiry(
        self,
        dataset_id: ObjectId,
        owner: str,
        expires_at: datetime | None,
        *,
        only_kept: bool = False,
    ) -> bool:
        """Pone la caducidad de los metadatos y de los bloques sin que estos caduquen antes.

        Quitarla empieza por los bloques; ponerla, por los metadatos. Con ``only_kept``, solo si
        el conjunto no caducaba. Devuelve si los metadatos han cambiado.
        """
        metadata_filter: dict[str, Any] = {
            "_id": dataset_id,
            "tipo": "conjunto",
            "propietario": owner,
        }
        if only_kept:
            metadata_filter["expiraEn"] = None
        blocks_filter = {"conjuntoId": dataset_id, "tipo": "bloque", "propietario": owner}
        change = {"$set": {"expiraEn": expires_at}}
        if expires_at is None:
            await self._datasets.update_many(blocks_filter, change)
            return (await self._datasets.update_one(metadata_filter, change)).matched_count == 1
        matched = (await self._datasets.update_one(metadata_filter, change)).matched_count == 1
        if matched:
            await self._datasets.update_many(blocks_filter, change)
        return matched

    async def touch(self, dataset_id: str, owner: str, *, now: datetime) -> bool:
        """Deja el conjunto como el último que tocó su propietario, que es el que ve la rejilla.

        No cambia su contenido ni su caducidad: solo su fecha de última modificación, que es
        lo que decide qué conjunto está abierto (CU-11 paso 4).
        """
        check_owner(owner)
        oid = object_id_or_none(dataset_id)
        if oid is None:
            return False
        updated = await self._datasets.update_one(
            {"_id": oid, "tipo": "conjunto", "propietario": owner},
            {"$set": {"modificadoEn": to_mongo_precision(now)}},
        )
        return updated.matched_count == 1
