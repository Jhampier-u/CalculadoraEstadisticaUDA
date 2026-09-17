"""Las seis colecciones de la Tabla 22 y sus índices.

:func:`prepare_collections` las crea si no existen, con sus índices, y se puede ejecutar
tantas veces como se quiera: la aplicación la llama al arrancar.

| Colección | Índices |
|---|---|
| ``conjuntos_datos`` | TTL sobre ``expiraEn`` (RNF-BDD-01, RF-SES-02); propietario; bloques de filas |
| ``analisis`` | TTL sobre ``expiraEn``, con la misma política; conjunto y propietario; bloques de la instantánea |
| ``catalogo_estadisticos`` | clave única |
| ``contenido_tutorial`` | tipo y clave, únicos |
| ``usuarios`` | correo único |
| ``auditoria`` | fecha, de la más reciente a la más antigua |

**Caducidad.** El índice TTL borra cada documento en cuanto pasa su ``expiraEn``, con
``expireAfterSeconds`` a 0: la fecha ya es la de caducidad, 24 horas después de la última
modificación, con cuenta o sin ella. Un documento con ``expiraEn`` nulo no caduca: es lo que una
cuenta guarda, un análisis con nombre y la copia de los datos con que se calculó (decisión 16 y
CU-11 del E-28). Los análisis siguen la misma política que su conjunto: su instantánea de resultados
también contiene datos del usuario (RNF-PRI-02). MongoDB pasa a borrar cada 60 segundos, así
que las lecturas filtran además lo que ya ha caducado.
"""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import CollectionInvalid

__all__ = [
    "ANALYSES",
    "AUDIT",
    "CATALOG",
    "COLLECTIONS",
    "DATASETS",
    "INDEXES",
    "TTL_INDEX",
    "TUTORIAL",
    "USERS",
    "prepare_collections",
]

CATALOG: Final = "catalogo_estadisticos"
TUTORIAL: Final = "contenido_tutorial"
DATASETS: Final = "conjuntos_datos"
ANALYSES: Final = "analisis"
USERS: Final = "usuarios"
AUDIT: Final = "auditoria"

COLLECTIONS: Final = (CATALOG, TUTORIAL, DATASETS, ANALYSES, USERS, AUDIT)
"""Las colecciones de la Tabla 22, en su orden."""

TTL_INDEX: Final = "caducidad"


def _ttl() -> IndexModel:
    return IndexModel([("expiraEn", ASCENDING)], name=TTL_INDEX, expireAfterSeconds=0)


INDEXES: Mapping[str, tuple[IndexModel, ...]] = MappingProxyType(
    {
        CATALOG: (IndexModel([("clave", ASCENDING)], name="clave", unique=True),),
        TUTORIAL: (
            IndexModel([("tipo", ASCENDING), ("clave", ASCENDING)], name="tipo_clave", unique=True),
        ),
        DATASETS: (
            _ttl(),
            IndexModel([("tipo", ASCENDING), ("propietario", ASCENDING)], name="propietario"),
            IndexModel(
                [("conjuntoId", ASCENDING), ("desde", ASCENDING)],
                name="bloques",
                partialFilterExpression={"tipo": "bloque"},
            ),
        ),
        ANALYSES: (
            _ttl(),
            IndexModel([("conjuntoId", ASCENDING), ("propietario", ASCENDING)], name="conjunto"),
            IndexModel(
                [("analisisId", ASCENDING), ("n", ASCENDING)],
                name="bloques",
                partialFilterExpression={"tipo": "bloque"},
            ),
        ),
        USERS: (IndexModel([("correo", ASCENDING)], name="correo", unique=True),),
        AUDIT: (IndexModel([("cuando", DESCENDING)], name="cuando"),),
    }
)


async def prepare_collections(db: AsyncDatabase[dict[str, Any]]) -> None:
    """Crea las colecciones que falten y sus índices. Idempotente."""
    existing = set(await db.list_collection_names())
    for name in COLLECTIONS:
        if name not in existing:
            # Otra instancia de la aplicación puede haberse adelantado.
            with contextlib.suppress(CollectionInvalid):
                await db.create_collection(name)
        await db[name].create_indexes(list(INDEXES[name]))
