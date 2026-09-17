"""Volcado del catálogo declarativo del núcleo a ``catalogo_estadisticos`` (RF-EXP-06).

La colección guarda el contenido editorial de cada medida, el que el administrador edita
sin tocar el código: nombre, definición y referencia. Se vuelca al arrancar la aplicación
desde ``core/catalog.py``, con estas reglas:

- una medida que no está en la colección se inserta;
- una que está tal como la dejó el último volcado se actualiza si el núcleo ha cambiado
  su texto;
- una que el administrador ha editado no se toca nunca.

Para distinguir las dos últimas, cada documento guarda la huella del contenido que volcó
el núcleo (``huellaSemilla``). Si el contenido actual ya no la reproduce, alguien lo ha
editado. La actualización se condiciona además al contenido leído, así que una edición
que llegue mientras tanto tampoco se pisa.

Las escalas que admite cada medida y su fórmula no se guardan aquí: tienen su única fuente
en ``core/compatibility.py`` y en el cálculo, y el catálogo de la interfaz las compone al
servirlo. Una copia editable en la base de datos sería una segunda matriz de
compatibilidad.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.repositories.collections import CATALOG
from app.repositories.documents import CatalogEntryDocument, to_mongo_precision
from core.catalog import CATALOG as CORE_CATALOG
from core.catalog import MeasureInfo

__all__ = ["SeedReport", "content_hash", "load_catalog", "save_catalog_entry", "seed_catalog"]


@dataclass(frozen=True, slots=True)
class SeedReport:
    """Lo que ha hecho un volcado."""

    inserted: int
    updated: int
    kept: int
    """Medidas que el núcleo había cambiado y no se han actualizado, por estar editadas."""


def _editorial(name: str, definition: str, reference: str) -> dict[str, str]:
    return {"nombre": name, "definicion": definition, "referencia": reference}


def content_hash(fields: Mapping[str, Any]) -> str:
    """Huella de un contenido editorial: el del catálogo o el del tutorial (E-24)."""
    canonical = json.dumps(dict(fields), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def seed_catalog(
    db: AsyncDatabase[dict[str, Any]],
    entries: Iterable[MeasureInfo] | None = None,
    *,
    now: datetime,
) -> SeedReport:
    """Vuelca el catálogo del núcleo sin pisar las ediciones del administrador."""
    collection = db[CATALOG]
    inserted = updated = kept = 0
    for entry in CORE_CATALOG.values() if entries is None else entries:
        fields = _editorial(entry.label, entry.definition, entry.reference)
        seed = content_hash(fields)
        document = CatalogEntryDocument.model_validate(
            {"clave": entry.key, **fields, "huellaSemilla": seed, "actualizadoEn": now}
        )
        found = await collection.find_one({"clave": entry.key})
        if found is None:
            try:
                await collection.insert_one(document.to_mongo())
            except DuplicateKeyError:  # otra instancia la ha insertado a la vez
                continue
            inserted += 1
            continue

        stored = CatalogEntryDocument.from_mongo(found)
        if stored.seed_hash == seed:
            continue
        current = _editorial(stored.name, stored.definition, stored.reference)
        if content_hash(current) != stored.seed_hash:
            kept += 1
            continue
        result = await collection.update_one(
            {"_id": found["_id"], "huellaSemilla": stored.seed_hash, **current},
            {"$set": {**fields, "huellaSemilla": seed, "actualizadoEn": document.updated_at}},
        )
        if result.modified_count:
            updated += 1
        else:
            kept += 1
    return SeedReport(inserted=inserted, updated=updated, kept=kept)


async def load_catalog(db: AsyncDatabase[dict[str, Any]]) -> dict[str, CatalogEntryDocument]:
    """El contenido editorial de todas las medidas, por clave."""
    return {
        document["clave"]: CatalogEntryDocument.from_mongo(document)
        async for document in db[CATALOG].find({})
    }


async def save_catalog_entry(
    db: AsyncDatabase[dict[str, Any]],
    key: str,
    *,
    name: str,
    definition: str,
    reference: str,
    now: datetime,
) -> CatalogEntryDocument | None:
    """Guarda lo que el administrador ha editado de una medida (RF-EXP-06, RF-SES-11).

    No toca ``huellaSemilla``: así el volcado del núcleo sabe que está editada y no la pisa.

    El documento que resultaría se valida entero **antes** de escribirlo (RNF-BDD-03); si no es
    válido, se levanta el error de validación, que es un ``ValueError``, y no se escribe nada.
    Validarlo solo al leerlo dejaba escrita, por ejemplo, una referencia en blanco: desde ese
    momento fallaba toda lectura del catálogo, también la del volcado con que arranca la
    aplicación, que ya no arrancaba (E-30).
    """
    fields = _editorial(name, definition, reference)
    moment = to_mongo_precision(now)
    current = await db[CATALOG].find_one({"clave": key})
    if current is None:
        return None
    CatalogEntryDocument.from_mongo({**current, **fields, "actualizadoEn": moment})
    result = await db[CATALOG].find_one_and_update(
        {"clave": key},
        {"$set": {**fields, "actualizadoEn": moment}},
        return_document=ReturnDocument.AFTER,
    )
    return None if result is None else CatalogEntryDocument.from_mongo(result)
