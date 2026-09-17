"""Contenido del tutorial en ``contenido_tutorial``: recorrido y glosario (E-24, RF-TUT-05).

Misma política que el catálogo de estadísticos (:mod:`app.repositories.catalog`), y por el
mismo motivo: el contenido es editorial y lo edita el administrador sin tocar el código.

- una entrada que no está se inserta;
- una que está tal como la dejó el último volcado se actualiza si la semilla ha cambiado;
- una que el administrador ha editado no se toca nunca.

Para distinguir las dos últimas, cada documento guarda la huella del contenido que sembró la
aplicación (``huellaSemilla``). Si el contenido actual ya no la reproduce, alguien lo editó.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pymongo import ASCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.repositories.catalog import SeedReport, content_hash
from app.repositories.collections import TUTORIAL
from app.repositories.documents import TutorialContentDocument

__all__ = [
    "ContentKind",
    "SeedEntry",
    "load_tutorial",
    "save_tutorial_entry",
    "seed_tutorial",
    "tutorial_entry",
]

ContentKind = Literal["paso", "glosario", "ayuda"]


@dataclass(frozen=True, slots=True)
class SeedEntry:
    """Una entrada de la semilla: qué es, cómo se llama y su contenido editable.

    La compone quien conoce el contenido (:mod:`app.services.tutorial`); aquí solo se escribe.
    """

    kind: ContentKind
    key: str
    fields: Mapping[str, Any] = field(default_factory=dict)


_EDITABLE = ("titulo", "texto", "orden", "zona", "formula", "ejemplo", "referencia")
"""Los campos que compara la huella: lo que el administrador puede cambiar."""


def _seed_hash(fields: Mapping[str, Any]) -> str:
    return content_hash({name: fields.get(name) for name in _EDITABLE})


async def seed_tutorial(
    db: AsyncDatabase[dict[str, Any]], entries: Iterable[SeedEntry], *, now: datetime
) -> SeedReport:
    """Vuelca el recorrido y el glosario sin pisar las ediciones del administrador."""
    collection = db[TUTORIAL]
    inserted = updated = kept = 0
    for kind, key, fields in ((e.kind, e.key, e.fields) for e in entries):
        seed = _seed_hash(fields)
        document = TutorialContentDocument.model_validate(
            {
                "tipo": kind,
                "clave": key,
                **fields,
                "huellaSemilla": seed,
                "version": 1,
                "actualizadoEn": now,
            }
        )
        found = await collection.find_one({"tipo": kind, "clave": key})
        if found is None:
            try:
                await collection.insert_one(document.to_mongo())
            except DuplicateKeyError:  # otra instancia la ha insertado a la vez
                continue
            inserted += 1
            continue

        stored = TutorialContentDocument.from_mongo(found)
        if stored.seed_hash == seed:
            continue
        current = {name: found.get(name) for name in _EDITABLE}
        if content_hash(current) != stored.seed_hash:
            kept += 1
            continue
        result = await collection.update_one(
            {"_id": found["_id"], "huellaSemilla": stored.seed_hash},
            {"$set": {**fields, "huellaSemilla": seed, "actualizadoEn": document.updated_at}},
        )
        if result.modified_count:
            updated += 1
        else:
            kept += 1
    return SeedReport(inserted=inserted, updated=updated, kept=kept)


async def load_tutorial(
    db: AsyncDatabase[dict[str, Any]], kind: ContentKind
) -> list[TutorialContentDocument]:
    """El contenido de un tipo, por su orden si lo tiene y por su clave si no."""
    cursor = db[TUTORIAL].find({"tipo": kind}).sort([("orden", ASCENDING), ("_id", ASCENDING)])
    return [TutorialContentDocument.from_mongo(document) async for document in cursor]


async def tutorial_entry(
    db: AsyncDatabase[dict[str, Any]], kind: ContentKind, key: str
) -> TutorialContentDocument | None:
    """Una entrada concreta, o nada si no existe."""
    found = await db[TUTORIAL].find_one({"tipo": kind, "clave": key})
    return None if found is None else TutorialContentDocument.from_mongo(found)


async def save_tutorial_entry(
    db: AsyncDatabase[dict[str, Any]],
    kind: ContentKind,
    key: str,
    fields: Mapping[str, Any],
    *,
    now: datetime,
) -> TutorialContentDocument | None:
    """Guarda una entrada editada por el administrador, con una versión más (Tabla 22).

    No toca ``huellaSemilla``: el volcado ve que está editada y la respeta (RF-TUT-05).

    Como en el catálogo, el documento que resultaría se valida entero antes de escribirlo
    (RNF-BDD-03): si no es válido, se levanta el error de validación y no se escribe nada (E-30).
    """
    current = await db[TUTORIAL].find_one({"tipo": kind, "clave": key})
    if current is None:
        return None
    version = int(current.get("version", 1)) + 1
    TutorialContentDocument.from_mongo(
        {**current, **fields, "actualizadoEn": now, "version": version}
    )
    result = await db[TUTORIAL].find_one_and_update(
        {"tipo": kind, "clave": key},
        {"$set": {**fields, "actualizadoEn": now}, "$inc": {"version": 1}},
        return_document=ReturnDocument.AFTER,
    )
    return None if result is None else TutorialContentDocument.from_mongo(result)
