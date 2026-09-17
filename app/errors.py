"""Respuestas de error: ``{codigo, mensaje, detalles}`` y nada más (RF-API-03, RNF-SEG-06).

Ningún error expone trazas, rutas del servidor, versiones de biblioteca ni el
valor que envió el usuario. Los mensajes salen de los archivos de recursos.

Ningún mensaje es genérico ni se queda en el código (RF-IUS-07, RNF-USA-07): cada error
dice su causa, dónde está el problema y qué hacer. Los errores HTTP que levantan FastAPI y
Starlette también: un 400 es siempre un cuerpo que no se ha podido leer, un 404 una ruta que
no existe y un 405 un método que la ruta no admite. Lo que ve quien usa la pantalla, que
muestra el mensaje tal cual, se dice para él; y quien abre en el navegador una dirección que no
existe recibe una página, no JSON.

Un detalle de Starlette que condiciona el diseño: las excepciones no controladas
las atiende el middleware más externo, fuera de los middleware de la aplicación.
Por eso el identificador de correlación se lee del estado de la petición, que
comparten, y no del contexto del registro, que ya se ha limpiado.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Final, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pymongo.errors import ConnectionFailure
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from app.capacity import BUSY_WAIT_SECONDS, ServerBusyError
from app.logging_config import exception_summary, get_logger
from app.resources import text, texts
from app.schemas.errors import ErrorBody, ErrorDetail

__all__ = [
    "API_DOWNLOAD",
    "API_PATH_PREFIX",
    "ApiError",
    "ErrorPage",
    "NotFound",
    "error_response",
    "not_found",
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

ErrorPage = Callable[[Request], Response]
"""La página que recibe quien abre en el navegador una dirección que no existe."""

_FIELD_SIZE: Final = re.compile(r"exceeded maximum size of (\d+)KB")
"""El límite de un campo en el mensaje de Starlette: «Part exceeded maximum size of 1024KB.»."""

_FIELD_COUNT: Final = re.compile(r"Maximum number of (?:fields|files) is (\d+)")
"""El de los campos o los archivos: «Too many fields. Maximum number of fields is 1000.»."""

_FORMS: Final = frozenset({"multipart/form-data", "application/x-www-form-urlencoded"})

_NOT_AN_OBJECT: Final = frozenset({"model_attributes_type", "model_type", "dict_type"})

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


NotFound = Literal[
    "conjunto_inexistente",
    "analisis_inexistente",
    "conjunto_del_analisis_inexistente",
    "variable_inexistente",
]
"""Lo que se cita y no existe: el tipo del detalle y la clave de su mensaje en ``[errores]``."""


def not_found(
    kind: NotFound, location: Sequence[str | int], *, column: str | None = None
) -> ApiError:
    """404: lo que se pide no existe o no es de quien lo pide, que para él es lo mismo (RF-SES-10).

    Se dice qué no existe, dónde se ha citado —la ruta o el campo del cuerpo, también el elemento
    de una exportación— y qué hacer (RF-API-03, RF-IUS-07).
    """
    message = text("errores", kind)
    detail = ErrorDetail(location=list(location), column=column, type=kind, message=message)
    return ApiError(404, "no_encontrado", message, [detail])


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
    if location == ["body"] and error["type"] in _NOT_AN_OBJECT and isinstance(body, bytes):
        # FastAPI solo lee como JSON un cuerpo que lo declara: sin la cabecera, pydantic recibe los
        # bytes y diría «Debe ser un objeto» de un objeto. La causa es la cabecera.
        return ErrorDetail(
            location=location,
            type="cuerpo_sin_json",
            message=text("validacion", "cuerpo_sin_json"),
        )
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


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "desconocido"))


def _from_screen(request: Request) -> bool:
    """Si la petición no es de la interfaz de programación: la pantalla muestra el mensaje tal cual.

    Todo lo que cuelga de ``/api`` es de la interfaz, también una versión que no existe.
    """
    path = request.url.path
    return not (path.startswith(API_PATH_PREFIX) or path == API_PATH_PREFIX.rstrip("/"))


def _for(request: Request, key: str) -> str:
    """La clave del texto para quien lo va a leer: el de la pantalla, si la petición es suya."""
    return f"{key}_pantalla" if _from_screen(request) else key


def _megabytes_or_kilobytes(kilobytes: int) -> str:
    return f"{kilobytes // 1024} MB" if kilobytes % 1024 == 0 else f"{kilobytes} KB"


def _unreadable_body(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """400: FastAPI o Starlette no han podido leer el cuerpo (RF-API-03, RF-IUS-07).

    Es el único 400 que levantan. FastAPI, cuando el cuerpo no se decodifica, y lo encadena a la
    causa; Starlette, cuando el formulario está mal formado o pasa de sus límites —1 MB por campo y
    1000 campos—, y lo levanta dentro de su ``MultiPartException``. Su detalle en inglés no se
    enseña: se dice por qué no se ha podido leer, que el problema está en el cuerpo y qué hacer.
    """
    cause = exc.__cause__ or exc.__context__
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    values: dict[str, object] = {}
    if isinstance(cause, MultiPartException) and (size := _FIELD_SIZE.search(cause.message)):
        code = "campo_demasiado_grande"
        values["limite"] = _megabytes_or_kilobytes(int(size.group(1)))
    elif isinstance(cause, MultiPartException) and (count := _FIELD_COUNT.search(cause.message)):
        code = "demasiados_campos"
        values["limite"] = int(count.group(1))
    elif isinstance(cause, MultiPartException) or content_type in _FORMS:
        code = "formulario_mal_formado"
    else:
        code = "cuerpo_ilegible"
    message = text("errores", _for(request, code), **values)
    detail = ErrorDetail(location=["body"], type=code, message=message)
    return error_response(400, code, message, [detail], headers=exc.headers)


def _route_not_found(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """404 de una ruta que no existe: el problema está en la ruta (RF-API-03)."""
    message = text("errores", _for(request, "ruta_inexistente"))
    detail = ErrorDetail(location=["path"], type="ruta_inexistente", message=message)
    return error_response(404, "no_encontrado", message, [detail], headers=exc.headers)


def _alternatives(methods: str) -> str:
    """«GET, HEAD» de la cabecera Allow como «GET o HEAD», siempre en el mismo orden."""
    allowed = sorted({method.strip() for method in methods.split(",") if method.strip()})
    return allowed[0] if len(allowed) == 1 else f"{', '.join(allowed[:-1])} o {allowed[-1]}"


def _method_not_allowed(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """405: el método que no se admite y el que sí, que dice la cabecera Allow (RF-IUS-07).

    Los archivos estáticos no la declaran: solo se leen.
    """
    allowed = (exc.headers or {}).get("Allow")
    if not allowed:
        message = text("errores", "metodo_no_permitido_lectura", metodo=request.method)
    elif _from_screen(request):
        message = text("errores", "metodo_no_permitido_pantalla", metodo=request.method)
    else:
        message = text(
            "errores",
            "metodo_no_permitido",
            metodo=request.method,
            permitidos=_alternatives(allowed),
        )
    return error_response(405, "metodo_no_permitido", message, headers=exc.headers)


def _browser_navigation(request: Request) -> bool:
    """Si la petición es abrir una dirección en el navegador: ni la interfaz ni un fragmento."""
    return (
        request.method in {"GET", "HEAD"}
        and _from_screen(request)
        and "hx-request" not in request.headers
    )


def _http_handler(
    not_found_page: ErrorPage | None,
) -> Callable[[Request, Exception], Awaitable[Response]]:
    async def handle(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, StarletteHTTPException)
        status = exc.status_code
        if status == 400:
            return _unreadable_body(request, exc)
        if status == 404 and not_found_page is not None and _browser_navigation(request):
            return not_found_page(request)
        if status == 404:
            return _route_not_found(request, exc)
        if status == 405:
            return _method_not_allowed(request, exc)
        # Ninguna otra la levanta hoy la biblioteca; si llega, se dice qué clase de problema es.
        message = text(
            "errores",
            "http_cliente" if status < 500 else "http_servidor",
            estado=status,
            identificador=_request_id(request),
        )
        return error_response(status, "error_http", message, headers=exc.headers)

    return handle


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


def register_exception_handlers(app: FastAPI, *, not_found_page: ErrorPage | None = None) -> None:
    """Los manejadores de error de la aplicación.

    Args:
        not_found_page: la página de una dirección que no existe, para quien la abre en el
            navegador. Sin ella, también esa petición recibe el cuerpo de error en JSON.
    """
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler(not_found_page))
    app.add_exception_handler(ConnectionFailure, _database_unavailable_handler)
    app.add_exception_handler(ServerBusyError, _server_busy_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
