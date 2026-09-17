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
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.repositories.collections import ANALYSES, DATASETS, USERS
from app.repositories.documents import UserDocument

__all__ = [
    "Account",
    "admin_user",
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


def _account(found: Mapping[str, Any]) -> Account:
    document = UserDocument.from_mongo(found)
    return Account(
        id=str(found["_id"]),
        email=document.email,
        verified=document.verified,
        created_at=document.created_at,
        session_generation=document.session_generation,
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
    """
    found = await db[USERS].find_one_and_update(
        {"testigoVerificacion": token_hash, "verificacionExpira": {"$gt": now}},
        {
            "$set": {"verificado": True},
            "$unset": {"testigoVerificacion": "", "verificacionExpira": ""},
        },
    )
    if found is None:
        return None
    return _account({**found, "verificado": True})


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
    """
    if ObjectId.is_valid(user):
        await db[USERS].update_one({"_id": ObjectId(user)}, {"$inc": {"generacionSesion": 1}})


async def admin_user(db: AsyncDatabase[dict[str, Any]], email: str, *, now: datetime) -> str:
    """El identificador del administrador de contenidos; lo crea si aún no existe (E-24)."""
    found = await db[USERS].find_one({"correo": email})
    if found is not None:
        return str(found["_id"])
    document = UserDocument.model_validate(
        {"correo": email, "verificado": True, "rol": "administrador", "altaEn": now}
    )
    try:
        result = await db[USERS].insert_one(document.to_mongo())
    except DuplicateKeyError:  # otra instancia lo ha creado a la vez
        again = await db[USERS].find_one({"correo": email})
        assert again is not None
        return str(again["_id"])
    return str(result.inserted_id)


async def claim(db: AsyncDatabase[dict[str, Any]], *, session: str, account: str) -> int:
    """Pasa a la cuenta lo que tenía la sesión anónima: conjuntos, bloques y análisis.

    Pasa con su caducidad (decisión 16 del E-28): entrar no conserva nada por sí solo. Una
    cuenta conserva lo que guarda con un nombre, que es lo que lo hace encontrable después
    (RF-SES-05), y lo demás caduca como en la sesión anónima (RF-SES-02).
    """
    changed = 0
    for collection in (DATASETS, ANALYSES):
        result = await db[collection].update_many(
            {"propietario": session}, {"$set": {"propietario": account}}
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
