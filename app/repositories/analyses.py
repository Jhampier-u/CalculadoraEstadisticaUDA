"""Repositorio de análisis: metadatos e instantánea de resultados en ``analisis`` (E-16).

**Instantánea** (Tabla 22). Es la respuesta del análisis tal como se envió, sin su fecha de
registro, que va en los metadatos. Puede pasar de los 16 MB de un documento de MongoDB —una
tabla de frecuencias de decenas de miles de categorías—, así que se reparte en bloques de hasta
8 MB, en la misma colección y con la misma caducidad que sus metadatos. Los metadatos guardan el
número de bloques, el tamaño y la huella SHA-256: una instantánea incompleta o alterada no se
devuelve.

**Guardar dos veces es guardar una.** El identificador del análisis lo deriva de su contenido
quien lo guarda (RF-API-04), y el de cada bloque se deriva del del análisis, así que dos
guardados del mismo análisis escriben los mismos documentos y el segundo no crea nada. El orden
hace de transacción, como en los conjuntos de datos: primero los bloques y después los metadatos.
Un guardado interrumpido deja bloques sin metadatos, que no existen para nadie, y repetirlo lo
completa. Si otro guardado del mismo análisis se adelanta, queda el suyo, con su fecha.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import BulkWriteError, DuplicateKeyError

from app.repositories.collections import ANALYSES
from app.repositories.documents import AnalysisBlockDocument, AnalysisDocument
from app.repositories.filters import alive, check_owner, object_id_or_none
from app.repositories.updates import check_block_updates

__all__ = ["BLOCK_BYTES", "AnalysisRepository", "SavedAnalysis", "StoredSnapshot"]

BLOCK_BYTES: Final = 8 * 1024 * 1024
"""Tamaño máximo de un bloque de la instantánea: la mitad del límite de un documento."""

_DUPLICATE_KEY: Final = 11000


@dataclass(frozen=True, slots=True)
class SavedAnalysis:
    """Un análisis de un propietario: su identificador y sus metadatos.

    Los que lista la cuenta llevan nombre (RF-SES-05); los que se lleva la portabilidad, también
    los que no (RNF-PRI-04).
    """

    id: str
    document: AnalysisDocument


@dataclass(frozen=True, slots=True)
class StoredSnapshot:
    """Un análisis leído: sus metadatos y su instantánea, ya comprobada."""

    document: AnalysisDocument
    snapshot: bytes


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _block_id(analysis_id: ObjectId, index: int) -> ObjectId:
    """El identificador de un bloque, derivado del análisis: el mismo en cada guardado."""
    return ObjectId(_digest(f"{analysis_id}:{index}".encode())[:24])


class AnalysisRepository:
    """Lectura y escritura de análisis, siempre dentro de un propietario."""

    def __init__(
        self, db: AsyncDatabase[dict[str, Any]], *, block_bytes: int = BLOCK_BYTES
    ) -> None:
        self._analyses = db[ANALYSES]
        self._block_bytes = block_bytes

    async def save(
        self, analysis_id: str, document: AnalysisDocument, snapshot: bytes
    ) -> AnalysisDocument:
        """Guarda el análisis si aún no lo estaba, y devuelve sus metadatos tal como quedan.

        Raises:
            ValueError: si el identificador o el propietario no tienen su forma.
            pydantic.ValidationError: si un documento no es válido (RNF-BDD-03).
        """
        owner = check_owner(document.owner)
        oid = object_id_or_none(analysis_id)
        if oid is None:
            raise ValueError("El identificador del análisis no tiene la forma de un recurso.")
        existing = await self._find(oid, owner)
        if existing is not None:
            return existing

        chunks = [
            snapshot[start : start + self._block_bytes]
            for start in range(0, len(snapshot), self._block_bytes)
        ] or [b""]
        metadata = AnalysisDocument.model_validate(
            {
                **document.to_mongo(),
                "nBloques": len(chunks),
                "tamano": len(snapshot),
                "huella": _digest(snapshot),
            }
        )
        blocks = [
            {
                "_id": _block_id(oid, index),
                **AnalysisBlockDocument.model_validate(
                    {
                        "analisisId": oid,
                        "conjuntoId": metadata.dataset_id,
                        "propietario": owner,
                        "n": index,
                        "datos": chunk,
                        "expiraEn": metadata.expires_at,
                    }
                ).to_mongo(),
            }
            for index, chunk in enumerate(chunks)
        ]
        try:
            await self._analyses.insert_many(blocks, ordered=False)
        except BulkWriteError as error:
            # Los bloques de un guardado anterior del mismo análisis son idénticos.
            if any(item["code"] != _DUPLICATE_KEY for item in error.details["writeErrors"]):
                raise
        try:
            await self._analyses.insert_one({"_id": oid, **metadata.to_mongo()})
        except DuplicateKeyError:
            existing = await self._find(oid, owner)
            if existing is None:
                raise
            return existing
        return metadata

    async def get(self, analysis_id: str, owner: str, *, now: datetime) -> StoredSnapshot | None:
        """El análisis con su instantánea, si existe, es del propietario, no ha caducado y está íntegro."""
        check_owner(owner)
        oid = object_id_or_none(analysis_id)
        if oid is None:
            return None
        found = await self._analyses.find_one(
            {"_id": oid, "tipo": "analisis", "propietario": owner, **alive(now)}
        )
        if found is None:
            return None
        document = AnalysisDocument.from_mongo(found)
        parts: list[bytes] = []
        cursor = self._analyses.find({"analisisId": oid, "tipo": "bloque"}, sort=[("n", ASCENDING)])
        async for block in cursor:
            if block["n"] != len(parts):
                return None
            parts.append(bytes(block["datos"]))
        snapshot = b"".join(parts)
        if (len(parts), len(snapshot), _digest(snapshot)) != (
            document.block_count,
            document.size,
            document.digest,
        ):
            return None
        return StoredSnapshot(document=document, snapshot=snapshot)

    async def metadata(
        self, analysis_id: str, owner: str, *, now: datetime
    ) -> AnalysisDocument | None:
        """Los metadatos de un análisis vigente del propietario, sin traer su instantánea."""
        check_owner(owner)
        oid = object_id_or_none(analysis_id)
        if oid is None:
            return None
        found = await self._analyses.find_one(
            {"_id": oid, "tipo": "analisis", "propietario": owner, **alive(now)}
        )
        return None if found is None else AnalysisDocument.from_mongo(found)

    async def _find(self, oid: ObjectId, owner: str) -> AnalysisDocument | None:
        found = await self._analyses.find_one(
            {"_id": oid, "tipo": "analisis", "propietario": owner}
        )
        return None if found is None else AnalysisDocument.from_mongo(found)

    async def keep(
        self, analysis_id: str, owner: str, *, name: str, dataset_id: ObjectId, now: datetime
    ) -> AnalysisDocument | None:
        """Guarda un análisis vigente con un nombre, sin caducidad y sobre la copia de sus datos.

        ``dataset_id`` es la copia de los datos con los que se calculó
        (:meth:`DatasetRepository.save_copy`): con ella deja de depender del conjunto de la
        rejilla, que se sigue editando, vaciando y sustituyendo (CU-11, E-28). Solo de un usuario
        registrado: lo de una sesión anónima caduca a las 24 horas, y quitarle la fecha sería
        guardarlo sin cuenta a la que atribuirlo (RF-SES-02).

        El orden hace de transacción. Primero los bloques pasan a la copia, con su caducidad;
        después los metadatos, que pierden la suya; y por último la pierden los bloques. Un
        guardado interrumpido nunca deja bloques que caduquen antes que sus metadatos, ni bloques
        sin caducidad de un análisis que no se ha guardado, y repetirlo lo completa.

        Raises:
            pydantic.ValidationError: si los metadatos o algún bloque que dejaría no son válidos
                (RNF-BDD-03), como con un nombre en blanco. No se escribe nada.
        """
        check_owner(owner)
        oid = object_id_or_none(analysis_id)
        if oid is None or not owner.startswith("usuario:"):
            return None
        current = {"_id": oid, "tipo": "analisis", "propietario": owner, **alive(now)}
        existing = await self._analyses.find_one(current)
        if existing is None:
            return None
        kept = {"nombre": name, "expiraEn": None, "conjuntoId": dataset_id}
        AnalysisDocument.updated(existing, kept)
        blocks = {"analisisId": oid, "tipo": "bloque", "propietario": owner}
        moved = {"conjuntoId": dataset_id, "expiraEn": None}
        await check_block_updates(self._analyses, blocks, AnalysisBlockDocument, moved)
        await self._analyses.update_many(blocks, {"$set": {"conjuntoId": dataset_id}})
        found = await self._analyses.find_one_and_update(
            current, {"$set": kept}, return_document=ReturnDocument.AFTER
        )
        if found is None:
            return None
        await self._analyses.update_many(blocks, {"$set": {"expiraEn": None}})
        return AnalysisDocument.from_mongo(found)

    async def saved(self, owner: str) -> list[SavedAnalysis]:
        """Los análisis que el usuario ha guardado con nombre, del más reciente al más antiguo."""
        check_owner(owner)
        cursor = self._analyses.find(
            {"tipo": "analisis", "propietario": owner, "nombre": {"$ne": None}},
            sort=[("creadoEn", DESCENDING)],
        )
        return [
            SavedAnalysis(id=str(found["_id"]), document=AnalysisDocument.from_mongo(found))
            async for found in cursor
        ]

    async def owned(self, owner: str, *, now: datetime) -> list[SavedAnalysis]:
        """Todos los análisis vigentes de un propietario, guardados o no, del más reciente.

        Lo usa el derecho de portabilidad (RNF-PRI-04): se lleva todo lo que se conserva, y cada
        «Calcular» registra un análisis que se conserva hasta que caduca (decisión 16 del E-28).
        """
        check_owner(owner)
        cursor = self._analyses.find(
            {"tipo": "analisis", "propietario": owner, **alive(now)},
            sort=[("creadoEn", DESCENDING), ("_id", DESCENDING)],
        )
        return [
            SavedAnalysis(id=str(found["_id"]), document=AnalysisDocument.from_mongo(found))
            async for found in cursor
        ]

    async def remove(self, analysis_id: str, owner: str) -> AnalysisDocument | None:
        """Borra un análisis y su instantánea, y dice cuál era; nada si no era del propietario.

        Sus datos no se tocan: quien borra decide si, sin este análisis guardado, la copia de sus
        datos sobra (decisión 16 del E-28, :meth:`DatasetRepository.discard_saved`).
        """
        check_owner(owner)
        oid = object_id_or_none(analysis_id)
        if oid is None:
            return None
        deleted = await self._analyses.find_one_and_delete(
            {"_id": oid, "tipo": "analisis", "propietario": owner}
        )
        if deleted is None:
            return None
        await self._analyses.delete_many(
            {"analisisId": oid, "tipo": "bloque", "propietario": owner}
        )
        return AnalysisDocument.from_mongo(deleted)
