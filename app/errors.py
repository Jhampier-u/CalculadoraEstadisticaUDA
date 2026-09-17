"""Respuestas de error: ``{codigo, mensaje, detalles}`` y nada más (RF-API-03, RNF-SEG-06).

Ningún error expone trazas, rutas del servidor, versiones de biblioteca ni el
valor que envió el usuario. Los mensajes salen de los archivos de recursos.

Un detalle de Starlette que condiciona el diseño: las excepciones no controladas
las atiende el middleware más externo, fuera de los middleware de la aplicación.
Por eso el identificador de correlación se lee del estado de la petición, que
comparten, y no del contexto del registro, que ya se ha limpiado.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.capacity import BUSY_WAIT_SECONDS, ServerBusyError
from app.logging_config import exception_summary, get_logger
from app.resources import text, texts
from app.schemas.errors import ErrorBody, ErrorDetail

__all__ = [
    "API_DOWNLOAD",
    "API_PATH_PREFIX",
    "ApiError",
    "error_response",
    "register_exception_handlers",
    "server_busy_response",
    "validation_message",
]

_logger = get_logger(__name__)

API_PATH_PREFIX: Final = "/api/"
"""Lo que es de la interfaz de programación y no de la pantalla."""

API_DOWNLOAD: Final = 'attachment; filename="api.json"'
"""Cómo se entrega toda respuesta JSON de la interfaz: como archivo (ASVS 4.0.3 V14.4.2, E-28).

La pone :class:`app.security.ResponseHeadersMiddleware`; el error interno, que Starlette escribe
fuera de todos los middleware, la lleva desde su propio manejador."""

_HTTP_CODES = {404: "no_encontrado", 405: "metodo_no_permitido"}

_SAFE_CONTEXT_KEYS = frozenset(
    {
        "expected",
        "ge",
        "gt",
        "le",
        "lt",
        "max_length",
        "min_length",
        "minimo",
        "maximo",
        "fila",
        "celdas",
        "columnas",
        "formato",
    }
)
"""Marcadores que se pueden sustituir en un mensaje: límites del esquema y posiciones.

El valor recibido nunca lo es. El nombre de la columna tampoco se sustituye en el
mensaje: viaja aparte, en ``columna``.
"""

_TABULAR_ROWS = ("body", "filas")
"""Dónde viajan las filas de un conjunto de datos (``POST /api/v1/datasets``)."""


class ApiError(Exception):
    """Error de la interfaz con su estado HTTP y el cuerpo común.

    La lanzan las rutas y los servicios cuando rechazan una petición por un motivo
    que el esquema no puede comprobar solo, y la traduce el manejador registrado.
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Sequence[ErrorDetail] = (),
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = tuple(details)
        self.headers = dict(headers or {})


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: Sequence[ErrorDetail] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorBody(code=code, message=message, details=list(details))
    return JSONResponse(
        status_code=status_code, content=body.model_dump(by_alias=True), headers=headers
    )


def validation_message(error: Mapping[str, object]) -> str:
    """El mensaje en español de un problema de validación de pydantic, con sus límites."""
    messages = texts()["validacion"]
    error_type = str(error.get("type", ""))
    template = messages.get(error_type, messages["por_defecto"])
    context = error.get("ctx")
    safe = (
        {k: v for k, v in context.items() if k in _SAFE_CONTEXT_KEYS}
        if isinstance(context, Mapping)
        else {}
    )
    for bound in ("ge", "gt", "le", "lt"):
        # Un límite entero de un campo decimal se escribe como entero: «mayor que 0», no «0.0».
        value = safe.get(bound)
        if isinstance(value, float) and value.is_integer():
            safe[bound] = int(value)
    if isinstance(safe.get("expected"), str):
        # pydantic enumera los valores admitidos en inglés: «'a', 'b' or 'c'».
        safe["expected"] = str(safe["expected"]).replace(" or ", " o ")
    try:
        return template.format(**safe)
    except (KeyError, IndexError):
        return messages["por_defecto"]


def _tabular_position(location: Sequence[str | int], body: object) -> tuple[int | None, str | None]:
    """Fila y columna de un problema dentro de las filas de un conjunto de datos.

    La fila se cuenta desde 1, como la ve quien escribió los datos. La columna se
    nombra si el cuerpo trae un nombre válido para esa posición.
    """
    if tuple(location[:2]) != _TABULAR_ROWS or len(location) < 3:
        return None, None
    row_index = location[2]
    if not isinstance(row_index, int):
        return None, None
    column_name = None
    if len(location) >= 4 and isinstance(location[3], int) and isinstance(body, Mapping):
        columns = body.get("columnas")
        if isinstance(columns, list) and 0 <= location[3] < len(columns):
            column = columns[location[3]]
            name = column.get("nombre") if isinstance(column, Mapping) else None
            column_name = name if isinstance(name, str) else None
    return row_index + 1, column_name


def _validation_detail(error: Mapping[str, object], body: object) -> ErrorDetail:
    raw_location = error["loc"]
    assert isinstance(raw_location, Sequence)
    location = [part if isinstance(part, int) else str(part) for part in raw_location]
    row, column = _tabular_position(location, body)
    context = error.get("ctx")
    if isinstance(context, Mapping):
        if isinstance(context.get("fila"), int):
            row = context["fila"]
        if isinstance(context.get("columna"), str):
            column = context["columna"]
    return ErrorDetail(
        location=location,
        row=row,
        column=column,
        type=str(error["type"]),
        message=validation_message(error),
    )


async def _validation_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details = [_validation_detail(error, exc.body) for error in exc.errors()]
    return error_response(422, "validacion", text("errores", "validacion"), details)


async def _api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(
        exc.status_code, exc.code, exc.message, exc.details, headers=exc.headers or None
    )


async def _http_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_CODES.get(exc.status_code, "error_http")
    if exc.status_code == 404:
        message = text("errores", "no_encontrado")
    elif exc.status_code == 405:
        message = text("errores", "metodo_no_permitido", metodo=request.method)
    else:
        message = text("errores", "http", estado=exc.status_code)
    return error_response(exc.status_code, code, message, headers=exc.headers)


async def _database_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
    """MongoDB no responde: 503, sin su dirección ni el mensaje del controlador."""
    request_id = str(getattr(request.state, "request_id", "desconocido"))
    _logger.error("base_de_datos_no_disponible", request_id=request_id, **exception_summary(exc))
    return error_response(
        503,
        "base_de_datos_no_disponible",
        text("errores", "base_de_datos_no_disponible"),
        headers={"Retry-After": "30"},
    )


def server_busy_response() -> JSONResponse:
    """La negativa de quien no ha conseguido memoria a tiempo para empezar (RNF-REN-04)."""
    _logger.warning("servidor_ocupado", espera_s=BUSY_WAIT_SECONDS)
    return error_response(
        503,
        "servidor_ocupado",
        text("errores", "servidor_ocupado"),
        headers={"Retry-After": "30"},
    )


async def _server_busy_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServerBusyError)
    return server_busy_response()


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = str(getattr(request.state, "request_id", "desconocido"))
    # Se registra el tipo y dónde ocurrió, no el mensaje: el mensaje de una
    # excepción puede arrastrar valores de los datos del usuario (RNF-FIA-04).
    _logger.error("excepcion_no_controlada", request_id=request_id, **exception_summary(exc))
    headers = {"X-Request-ID": request_id}
    if request.url.path.startswith(API_PATH_PREFIX):
        headers["Content-Disposition"] = API_DOWNLOAD
    return error_response(
        500,
        "error_interno",
        text("errores", "error_interno", identificador=request_id),
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(ConnectionFailure, _database_unavailable_handler)
    app.add_exception_handler(ServerBusyError, _server_busy_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
