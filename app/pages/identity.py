"""Quién es el que pide: la sesión anónima o la cuenta iniciada (E-25).

Lo usan la pantalla, que lo pinta en la zona A, y las rutas de cuenta, que lo cambian. Está
aparte de las dos para que ninguna dependa de la otra.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from pymongo.errors import ConnectionFailure

from app.api.dependencies import account_owner, database_of, settings_of
from app.logging_config import exception_summary, get_logger
from app.repositories.users import Account, user_account
from app.services.mail import registration_enabled

__all__ = ["account_context", "current_account"]

_logger = get_logger(__name__)


async def current_account(request: Request) -> Account | None:
    """La cuenta iniciada, leída de la base de datos; nada si no hay o si ya no existe."""
    owner = account_owner(request)
    if owner is None:
        return None
    try:
        database = await database_of(request)
        return await user_account(database, owner.removeprefix("usuario:"))
    except ConnectionFailure as error:
        _logger.warning("cuenta_no_disponible", **exception_summary(error))
        return None


async def account_context(request: Request) -> dict[str, Any]:
    """Lo que la zona A pinta sobre la sesión o la cuenta (Tabla 13, RF-SES-03)."""
    account = await current_account(request)
    settings = settings_of(request)
    return {
        "cuenta": account,
        "registro_activo": registration_enabled(settings),
        "aviso_caducidad": account is None,
        "horas_caducidad": settings.session_hours,
    }
