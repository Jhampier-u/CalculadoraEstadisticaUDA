"""El registro de cambios de contenido (E-24, RF-SES-11, Tabla 22).

Lo mínimo que hace falta para que el administrador edite el catálogo y el tutorial dejando
constancia:

- **Quién** es la cuenta institucional que abrió la sesión de administración, con su correo
  (decisión 12 del E-28). Hasta el E-28 era una cuenta compartida, creada con el correo de la
  configuración, a la que se atribuían los cambios de todos los que sabían la clave.
- **La auditoría.** Una entrada por cambio: quién, qué colección, qué clave, qué hizo y cuándo.
  Nada de los usuarios: ni sus datos, ni sus análisis, ni su sesión (RF-SES-10).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.collections import AUDIT
from app.repositories.documents import AuditEntryDocument

__all__ = ["AuditedCollection", "ChangeAction", "recent_changes", "record_change"]

ChangeAction = Literal["crear", "modificar", "eliminar"]
AuditedCollection = Literal["catalogo_estadisticos", "contenido_tutorial"]


async def record_change(
    db: AsyncDatabase[dict[str, Any]],
    *,
    actor: str,
    email: str,
    action: ChangeAction,
    collection: AuditedCollection,
    key: str,
    now: datetime,
) -> None:
    """Deja constancia de un cambio de contenido (Tabla 22): la cuenta y su correo."""
    entry = AuditEntryDocument.model_validate(
        {
            "quien": f"usuario:{actor}",
            "correo": email,
            "accion": action,
            "coleccion": collection,
            "clave": key,
            "cuando": now,
        }
    )
    await db[AUDIT].insert_one(entry.to_mongo())


async def recent_changes(
    db: AsyncDatabase[dict[str, Any]], *, limit: int = 50
) -> list[AuditEntryDocument]:
    """Los últimos cambios, del más reciente al más antiguo."""
    cursor = db[AUDIT].find({}).sort("cuando", DESCENDING).limit(limit)
    return [AuditEntryDocument.from_mongo(document) async for document in cursor]
