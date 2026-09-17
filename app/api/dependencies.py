"""Dependencias y piezas compartidas de las rutas: la sesión, la configuración y la base."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, Request, Response, Security
from fastapi.security import APIKeyCookie
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings
from app.errors import ApiError
from app.repositories.database import Database
from app.repositories.documents import to_mongo_precision
from app.resources import text
from app.sessions import (
    ACCOUNT_COOKIE,
    SESSION_COOKIE,
    UNVERIFIED_SESSIONS,
    account_of,
    cookie_options,
    is_valid_token,
    new_token,
    owner_id,
)

__all__ = [
    "SESSION_SCHEME",
    "Owner",
    "account_owner",
    "database_of",
    "not_found",
    "now",
    "request_id_of",
    "session_owner",
    "session_unverified",
    "settings_of",
]

SESSION_SCHEME = APIKeyCookie(
    name=SESSION_COOKIE,
    scheme_name="sesionAnonima",
    description=(
        "Sesión anónima. La crea el servidor en la primera respuesta correcta y la renueva "
        "en cada una: el cliente solo tiene que devolver la cookie. Los conjuntos de datos solo los "
        "ve la sesión que los creó (RF-SES-10) y caducan a las 24 horas de su última "
        "modificación (RF-SES-02)."
    ),
    auto_error=False,
)


def settings_of(request: Request) -> Settings:
    """La configuración con la que se creó la aplicación."""
    settings: Settings = request.app.state.settings
    return settings


async def session_owner(
    request: Request,
    response: Response,
    token: Annotated[str | None, Security(SESSION_SCHEME)],
) -> str:
    """El propietario de la petición. Crea la sesión si no la hay y la renueva.

    La cookie viaja en la respuesta correcta de la ruta. Una respuesta de error la construye
    su manejador, sin la cookie: no crea ni renueva la sesión, porque no ha guardado nada a
    su nombre, y el navegador conserva la que tenía.

    Una cookie que no tiene la forma de un testigo se sustituye por una sesión nueva, sin
    llegar a usarse en ninguna consulta.

    Con la sesión de una cuenta iniciada (E-25), el propietario es el usuario: lo que guarde
    con un nombre es suyo y no caduca, y lo demás caduca como sin cuenta (decisión 16 del
    E-28). La sesión anónima se renueva igualmente, así que al salir de la cuenta el trabajo
    que tuviera sin guardar sigue donde estaba.
    """
    settings = settings_of(request)
    account = account_owner(request)
    if not is_valid_token(token):
        token = new_token()
    assert token is not None
    response.set_cookie(SESSION_COOKIE, token, **cookie_options(settings))
    return account or owner_id(token, settings.session_secret)


def account_owner(request: Request) -> str | None:
    """El propietario de la cuenta iniciada, si la hay y su cookie es auténtica (RF-SES-04)."""
    user = account_of(
        request.cookies.get(ACCOUNT_COOKIE),
        settings_of(request).session_secret,
        now=int(time.time()),
    )
    return None if user is None else f"usuario:{user}"


def session_unverified(request: Request, cookie: str) -> bool:
    """Si la petición trajo esa sesión firmada y no se pudo comprobar, porque la base de datos no
    respondía (E-28, ASVS 4.0.3 V3.3.1).

    Las rutas la ven como si no estuviera, que es lo seguro para usarla; pero salir no puede dar
    por cerrada una sesión que sigue abierta en el servidor.
    """
    state = request.scope.get("state") or {}
    return cookie in state.get(UNVERIFIED_SESSIONS, frozenset())


Owner = Annotated[str, Depends(session_owner)]
"""El propietario de la petición, para las rutas que trabajan con datos del usuario."""


def now() -> datetime:
    """El instante actual, en UTC y al milisegundo, como lo guarda MongoDB."""
    return to_mongo_precision(datetime.now(UTC))


def not_found() -> ApiError:
    """404: el recurso no existe o no es de la sesión, que para ella es lo mismo (RF-SES-10)."""
    return ApiError(404, "no_encontrado", text("errores", "no_encontrado"))


def request_id_of(request: Request) -> str:
    """El identificador de correlación de la petición (cabecera ``X-Request-ID``)."""
    return str(getattr(request.state, "request_id", "desconocido"))


async def database_of(request: Request) -> AsyncDatabase[dict[str, Any]]:
    """La base de datos, preparada. Si MongoDB no responde, su error acaba en un 503."""
    database: Database = request.app.state.database
    return await database.ready()
