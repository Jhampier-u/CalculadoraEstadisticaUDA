"""Cuentas institucionales y lo que cada una posee (E-25, RF-SES-04 a RF-SES-10).

La colección ``usuarios`` guarda lo mínimo que permite RF-SES-09: el correo institucional, si
está verificado, el rol y la fecha de alta. Nada más: ni nombre, ni cédula, ni contraseña.

- **El alta y el acceso son el mismo gesto** (RF-SES-04): se pide un enlace de un solo uso y se
  abre la sesión al usarlo. Como no hay contraseña, tampoco hay nada que robar; del enlace solo
  se guarda su huella y su caducidad, así que quien lea la base de datos no puede entrar con
  ella.
- **Lo que el usuario posee cambia de dueño al entrar.** El trabajo de la sesión anónima pasa a
  la cuenta (:func:`claim`) con su caducidad, y la cuenta puede guardarlo antes de que venza
  (decisión 16 del E-28).
- **Borrar la cuenta borra todo** (RF-SES-08): sus conjuntos con sus bloques, sus análisis con
  sus instantáneas y la propia cuenta. Lo que queda es la auditoría de contenidos, que nunca
  habla de los usuarios (Tabla 22).
- **Nada se escribe sin validar** (RNF-BDD-03): cada actualización lee el documento y valida con
  su modelo el que dejaría antes de escribirlo, también la verificación, el rol, la generación de
  sesión y el propietario que cambia al entrar.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.repositories.collections import ANALYSES, DATASETS, USERS
from app.repositories.documents import (
    AnalysisBlockDocument,
    AnalysisDocument,
    BlockDocument,
    DatasetDocument,
    DocumentModel,
    RowBlockDocument,
    UserDocument,
)

Role = Literal["usuario", "administrador"]

ADMINISTRATOR: Final[Role] = "administrador"
"""El rol de la Tabla 22 que abre, con la clave, la administración de contenidos (RF-SES-11)."""

_LINK_FIELDS: Final = ("testigoVerificacion", "verificacionExpira")
"""Lo que se guarda del enlace pendiente: su huella y su caducidad."""

__all__ = [
    "ADMINISTRATOR",
    "Account",
    "Role",
    "assign_role",
    "claim",
    "delete_account",
    "find_by_email",
    "pending_verification",
    "revoke_sessions",
    "session_generation",
    "start_verification",
    "user_account",
    "user_email",
    "verify",
]


@dataclass(frozen=True, slots=True)
class Account:
    """Una cuenta tal como la usa la aplicación: su identificador, su correo y su alta.

    La fecha de alta es el único dato personal que se guarda además del correo (RF-SES-09),
    y quien la pida se la lleva en su descarga de datos (RNF-PRI-04).
    """

    id: str
    email: str
    verified: bool
    created_at: datetime
    session_generation: int
    """La generación con la que se firma una sesión nueva (E-27)."""
    role: Role = "usuario"
    """«administrador» si su correo figuraba en ``CE_ADMIN_CORREO`` al entrar (decisión 12)."""


def _account(found: Mapping[str, Any]) -> Account:
    document = UserDocument.from_mongo(found)
    return Account(
        id=str(found["_id"]),
        email=document.email,
        verified=document.verified,
        created_at=document.created_at,
        session_generation=document.session_generation,
        role=document.role,
    )


async def find_by_email(db: AsyncDatabase[dict[str, Any]], email: str) -> Account | None:
    found = await db[USERS].find_one({"correo": email})
    return None if found is None else _account(found)


async def user_account(db: AsyncDatabase[dict[str, Any]], user: str) -> Account | None:
    """La cuenta de un identificador, o nada si no existe."""
    if not ObjectId.is_valid(user):
        return None
    found = await db[USERS].find_one({"_id": ObjectId(user)})
    return None if found is None else _account(found)


async def user_email(db: AsyncDatabase[dict[str, Any]], user: str) -> str | None:
    """El correo de un usuario, para nombrar a quien hizo un cambio."""
    account = await user_account(db, user)
    return None if account is None else account.email


async def start_verification(
    db: AsyncDatabase[dict[str, Any]],
    email: str,
    *,
    token_hash: str,
    expires_at: datetime,
    now: datetime,
    resend_after: timedelta,
) -> str | None:
    """Crea la cuenta si no existe y le pone un enlace de un solo uso pendiente.

    Del enlace solo se guarda su huella: la base de datos no permite fabricar uno.

    Devuelve nada, sin tocar el enlace pendiente, si ya se pidió otro para esa dirección hace
    menos de ``resend_after`` (E-27, ASVS 4.0 V2.2.1): nadie puede llenar de enlaces el buzón de
    otra persona ni anularle cada pocos segundos el que acaba de pedir. El momento del enlace
    anterior se deduce de su caducidad, que siempre es la misma después de pedirlo, y la
    comprobación va en la propia escritura: dos peticiones a la vez no envían dos correos.

    Raises:
        pydantic.ValidationError: si la cuenta no quedaría válida (RNF-BDD-03). No se escribe nada.
    """
    pending = {"testigoVerificacion": token_hash, "verificacionExpira": expires_at}
    found = await db[USERS].find_one({"correo": email})
    if found is None:
        document = UserDocument.model_validate(
            {"correo": email, "verificado": False, "rol": "usuario", "altaEn": now, **pending}
        )
        try:
            result = await db[USERS].insert_one(document.to_mongo())
        except DuplicateKeyError:  # otra petición lo ha creado a la vez, con su enlace
            return None
        return str(result.inserted_id)
    UserDocument.updated(found, pending)
    renewed = await db[USERS].update_one(
        {
            "_id": found["_id"],
            "$or": [
                {"verificacionExpira": None},
                {"verificacionExpira": {"$lte": expires_at - resend_after}},
            ],
        },
        {"$set": pending},
    )
    return str(found["_id"]) if renewed.matched_count == 1 else None


async def pending_verification(
    db: AsyncDatabase[dict[str, Any]], token_hash: str, *, now: datetime
) -> bool:
    """Si un enlace sigue valiendo, sin gastarlo (E-27).

    Sirve para distinguir un enlace caducado o ya usado de uno bueno abierto en otro
    navegador: al segundo se le explica dónde abrirlo, y sigue valiendo para quien lo pidió.
    """
    found = await db[USERS].find_one(
        {"testigoVerificacion": token_hash, "verificacionExpira": {"$gt": now}},
        projection={"_id": 1},
    )
    return found is not None


async def verify(
    db: AsyncDatabase[dict[str, Any]], token_hash: str, *, now: datetime
) -> Account | None:
    """Consume un enlace de verificación: devuelve la cuenta y lo invalida (RF-SES-04).

    El enlace es de un solo uso: la misma escritura que verifica la cuenta lo borra, así que
    dos peticiones con el mismo enlace solo pueden abrir una sesión.

    Raises:
        pydantic.ValidationError: si la cuenta verificada no sería válida (RNF-BDD-03). No se
            escribe nada, y el enlace no se gasta.
    """
    pending = {"testigoVerificacion": token_hash, "verificacionExpira": {"$gt": now}}
    current = await db[USERS].find_one(pending)
    if current is None:
        return None
    verified = {"verificado": True}
    UserDocument.updated(current, verified, removed=_LINK_FIELDS)
    found = await db[USERS].find_one_and_update(
        {"_id": current["_id"], **pending},
        {"$set": verified, "$unset": dict.fromkeys(_LINK_FIELDS, "")},
    )
    if found is None:
        return None
    return _account({**found, **verified})


async def session_generation(db: AsyncDatabase[dict[str, Any]], user: str) -> int | None:
    """La generación de sesión vigente de un usuario; nada si el usuario ya no existe (E-27)."""
    if not ObjectId.is_valid(user):
        return None
    found = await db[USERS].find_one({"_id": ObjectId(user)}, projection={"generacionSesion": 1})
    return None if found is None else int(found.get("generacionSesion", 0))


async def revoke_sessions(db: AsyncDatabase[dict[str, Any]], user: str) -> None:
    """Invalida todas las sesiones abiertas de un usuario, en cualquier navegador (E-27).

    Sube su generación de sesión: las cookies ya emitidas llevan firmada la anterior y dejan
    de valer en la siguiente petición. Es lo que hace salir, de la cuenta o de la administración.

    Raises:
        pydantic.ValidationError: si la cuenta no quedaría válida (RNF-BDD-03). No se escribe nada.
    """
    if not ObjectId.is_valid(user):
        return
    found = await db[USERS].find_one({"_id": ObjectId(user)})
    if found is None:
        return
    generation = UserDocument.from_mongo(found).session_generation
    UserDocument.updated(found, {"generacionSesion": generation + 1})
    await db[USERS].update_one({"_id": ObjectId(user)}, {"$inc": {"generacionSesion": 1}})


async def assign_role(db: AsyncDatabase[dict[str, Any]], user: str, role: Role) -> None:
    """Pone a una cuenta el rol que le corresponde (RF-SES-11, decisión 12 del E-28).

    El de administrador lo da la configuración: lo tiene la cuenta cuyo correo figura en
    ``CE_ADMIN_CORREO``, se le asigna al entrar y se le retira en cuanto deja de figurar. Ya no
    hay una cuenta de administración compartida, creada con el correo de la configuración y a la
    que se atribuían los cambios de todos los que sabían la clave (E-24).

    Raises:
        pydantic.ValidationError: si la cuenta no quedaría válida (RNF-BDD-03), como con un rol que
            no es de la Tabla 22. No se escribe nada.
    """
    if not ObjectId.is_valid(user):
        return
    found = await db[USERS].find_one({"_id": ObjectId(user)})
    if found is None:
        return
    assigned = {"rol": role}
    UserDocument.updated(found, assigned)
    await db[USERS].update_one({"_id": ObjectId(user)}, {"$set": assigned})


_OWNED: Final[tuple[tuple[str, type[DocumentModel], type[BlockDocument]], ...]] = (
    (DATASETS, DatasetDocument, RowBlockDocument),
    (ANALYSES, AnalysisDocument, AnalysisBlockDocument),
)
"""Lo que posee un propietario: cada colección con el modelo de sus metadatos y el de sus bloques."""


async def claim(db: AsyncDatabase[dict[str, Any]], *, session: str, account: str) -> int:
    """Pasa a la cuenta lo que tenía la sesión anónima: conjuntos, bloques y análisis.

    Pasa con su caducidad (decisión 16 del E-28): entrar no conserva nada por sí solo. Una
    cuenta conserva lo que guarda con un nombre, que es lo que lo hace encontrable después
    (RF-SES-05), y lo demás caduca como en la sesión anónima (RF-SES-02).

    Todo o nada (RNF-BDD-03): antes de escribir en ninguna colección se valida cada documento tal
    como quedaría, y solo pasan los validados. Los bloques se leen sin su contenido, que no cambia
    (:meth:`app.repositories.documents.BlockDocument.check_update`).

    Raises:
        pydantic.ValidationError: si algún documento no quedaría válido, como con un propietario
            que no tiene la forma de una cuenta. No se escribe nada.
    """
    claimed = {"propietario": account}
    validated: list[tuple[str, list[ObjectId]]] = []
    for collection, metadata, block in _OWNED:
        identifiers: list[ObjectId] = []
        owned = db[collection].find({"propietario": session}, projection={block.PAYLOAD: False})
        async for found in owned:
            if found.get("tipo") == "bloque":
                block.check_update(found, claimed)
            else:
                metadata.updated(found, claimed)
            identifiers.append(found["_id"])
        validated.append((collection, identifiers))
    changed = 0
    for collection, identifiers in validated:
        if identifiers:
            result = await db[collection].update_many(
                {"_id": {"$in": identifiers}, "propietario": session}, {"$set": claimed}
            )
            changed += result.modified_count
    return changed


async def delete_account(db: AsyncDatabase[dict[str, Any]], user: str) -> bool:
    """Borra la cuenta y todo lo que era suyo, sin dejar rastro (RF-SES-08, LOPDP).

    Primero los datos y después la cuenta: si algo fallara por el camino, no queda una cuenta
    sin datos que nadie pueda reclamar, sino datos de una cuenta que sigue existiendo.
    """
    if not ObjectId.is_valid(user):
        return False
    owner = f"usuario:{user}"
    for collection in (DATASETS, ANALYSES):
        await db[collection].delete_many({"propietario": owner})
    result = await db[USERS].delete_one({"_id": ObjectId(user)})
    return result.deleted_count == 1
