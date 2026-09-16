"""Piezas de los filtros de consulta que comparten los repositorios.

Cada filtro se construye con valores de tipo comprobado: un identificador, con la forma de un
ObjectId; un propietario, con la de una huella. Ningún texto del usuario llega a ser una clave
ni un operador de una consulta.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from bson import ObjectId

from app.schemas.common import RESOURCE_ID_PATTERN
from app.sessions import OWNER_PATTERN

__all__ = ["alive", "check_owner", "object_id_or_none"]


def check_owner(owner: object) -> str:
    """El propietario, si tiene la forma de una huella de sesión o de usuario.

    Raises:
        ValueError: si no la tiene. Es un error de programación: la huella la calcula el
            servidor, nunca llega de la petición.
    """
    if not isinstance(owner, str) or re.fullmatch(OWNER_PATTERN, owner) is None:
        raise ValueError("El propietario no tiene la forma de una huella de sesión o de usuario.")
    return owner


def object_id_or_none(value: object) -> ObjectId | None:
    """El ObjectId de un identificador de recurso, o ``None`` si no tiene su forma."""
    if isinstance(value, str) and re.fullmatch(RESOURCE_ID_PATTERN, value):
        return ObjectId(value)
    return None


def alive(now: datetime) -> dict[str, Any]:
    """Filtro de lo que no ha caducado, aunque el índice TTL todavía no lo haya borrado."""
    return {"$or": [{"expiraEn": None}, {"expiraEn": {"$gt": now}}]}
