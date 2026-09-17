"""Middleware de la aplicación: correlación y registro de acceso, límite de peticiones y
límite del tamaño de las subidas.

Todos son middleware ASGI puros, sin ``BaseHTTPMiddleware``, para no alterar el
flujo de la respuesta ni el contexto de las variables de contexto.
"""

from __future__ import annotations

import math
import re
import time
import uuid
from collections import deque
from collections.abc import Callable, Sequence
from typing import Final

import structlog
from pymongo.errors import PyMongoError
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.capacity import (
    LARGE_BODY,
    MemoryBudget,
    ServerBusyError,
    body_memory,
    request_reservations,
)
from app.errors import error_response, server_busy_response
from app.logging_config import exception_summary, get_logger
from app.repositories.users import session_generation
from app.resources import text
from app.services.importing import MIB, megabytes
from app.sessions import (
    ACCOUNT_COOKIE,
    ADMIN_COOKIE,
    UNVERIFIED_SESSIONS,
    SessionClaim,
    account_claim,
    account_options,
    admin_claim,
    admin_options,
    deletion_header,
)

__all__ = [
    "UPLOAD_FORM_ALLOWANCE",
    "MemoryAdmissionMiddleware",
    "PrivateCacheMiddleware",
    "RateLimitMiddleware",
    "RequestContextMiddleware",
    "RevokedSessionMiddleware",
    "UploadSizeLimitMiddleware",
    "body_too_large",
    "upload_too_large",
]

_logger = get_logger(__name__)

_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
"""Un identificador recibido se respeta solo si no puede inyectar nada en el registro."""

WINDOW_SECONDS = 60
"""Ventana del límite de peticiones: RF-API-05 lo expresa por minuto."""


class RequestContextMiddleware:
    """Identificador de correlación y una línea de registro por petición (RNF-FIA-04).

    Respeta el ``X-Request-ID`` que llegue del proxy si es seguro, o genera uno.
    Lo devuelve en la respuesta, lo guarda en el estado de la petición y lo añade
    al contexto del registro. La línea de acceso anota la plantilla de la ruta
    (``/api/v1/datasets/{id}``) y no la ruta real, que podría llevar datos.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get("x-request-id", "")
        request_id = incoming if _VALID_REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        status = 500
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_id)
            finally:
                route = scope.get("route")
                _logger.info(
                    "peticion",
                    request_id=request_id,
                    method=scope["method"],
                    route=getattr(route, "path", None),
                    status=status,
                    duration_ms=round((time.perf_counter() - start) * 1000, 2),
                )


class PrivateCacheMiddleware:
    """Nada con datos del usuario se queda guardado en el navegador (E-27, ASVS 4.0 V8.2.1).

    Toda respuesta de la aplicación puede llevar datos de quien la pidió: la rejilla, un
    resultado, un análisis guardado, incluso la comprobación de estado. En un ordenador
    compartido —una sala de cómputo de la Universidad— el botón «atrás» del navegador los
    devolvería después de cerrar la sesión. Con ``no-store`` no se guardan en ningún sitio.

    Lo que se sirve desde ``/static`` no lleva datos de nadie y es igual para todos: es la
    hoja de estilos, los iconos y las bibliotecas. Prohibir su caché costaría una descarga
    de megabytes en cada visita y no protegería nada, así que se queda fuera.
    """

    PUBLIC_PREFIX: Final = "/static/"

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(self.PUBLIC_PREFIX):
            await self.app(scope, receive, send)
            return

        async def send_without_storing(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_without_storing)


class RevokedSessionMiddleware:
    """Una sesión cerrada no vuelve a abrirse con una copia de su cookie (E-27, ASVS 4.0 V3.3.1).

    Las sesiones de cuenta y de administración son cookies firmadas: sin esto, salir las borraba
    del navegador, pero una copia seguía valiendo hasta caducar. Cada cookie lleva firmada la
    generación de sesión de su usuario, y salir la sube. Aquí, antes de que la petición llegue a
    ninguna ruta, se compara la de la cookie con la de la base de datos: si no coinciden, o el
    usuario ya no existe, la cookie se quita de la petición —las rutas la ven como si no
    estuviera— y la respuesta la borra del navegador.

    Si MongoDB no responde, la cookie tampoco se usa en esa petición, pero no se borra: una sesión
    no se pierde por un corte, y una revocada no se cuela por él. Queda anotada en el estado de la
    petición (:data:`app.sessions.UNVERIFIED_SESSIONS`), para que salir no la dé por cerrada
    (E-28, ASVS 4.0.3 V3.3.1).

    Solo cuesta una consulta, por el índice de ``_id``, a las peticiones que traen una sesión
    firmada. Lo de ``/static`` no la necesita y no la hace.
    """

    PUBLIC_PREFIX: Final = "/static/"

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(self.PUBLIC_PREFIX):
            await self.app(scope, receive, send)
            return
        cookies = cookie_parser(Headers(scope=scope).get("cookie", ""))
        signed = {
            name: claim
            for name, reader in ((ACCOUNT_COOKIE, account_claim), (ADMIN_COOKIE, admin_claim))
            if (claim := self._claim(scope, reader, cookies.get(name))) is not None
        }
        if not signed:
            await self.app(scope, receive, send)
            return

        ignored, revoked = await self._revoked(scope, signed)
        if not ignored:
            await self.app(scope, receive, send)
            return

        kept = "; ".join(
            f"{name}={value}" for name, value in cookies.items() if name not in ignored
        )
        headers = [(k, v) for k, v in scope["headers"] if k != b"cookie"]
        if kept:
            headers.append((b"cookie", kept.encode("latin-1")))
        scope = {**scope, "headers": headers}

        async def send_deleting(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                for name in revoked:
                    response_headers.append("set-cookie", _DELETION[name])
            await send(message)

        await self.app(scope, receive, send_deleting)

    @staticmethod
    def _claim(scope: Scope, reader: Callable[..., SessionClaim | None], value: str | None) -> SessionClaim | None:  # fmt: skip
        if not value:
            return None
        settings = scope["app"].state.settings
        claim: SessionClaim | None = reader(value, settings.session_secret, now=int(time.time()))
        return claim

    async def _revoked(
        self, scope: Scope, signed: dict[str, SessionClaim]
    ) -> tuple[set[str], set[str]]:
        """Las cookies que no se usan en esta petición, y de ellas las que se borran."""
        try:
            database = await scope["app"].state.database.ready()
            ignored: set[str] = set()
            for name, claim in signed.items():
                if await session_generation(database, claim.user) != claim.generation:
                    ignored.add(name)
            return ignored, set(ignored)
        except PyMongoError as error:
            _logger.warning("sesion_no_comprobada", **exception_summary(error))
            scope.setdefault("state", {})[UNVERIFIED_SESSIONS] = frozenset(signed)
            return set(signed), set()


_DELETION: Final = {
    ACCOUNT_COOKIE: deletion_header(ACCOUNT_COOKIE, account_options()),
    ADMIN_COOKIE: deletion_header(ADMIN_COOKIE, admin_options()),
}
"""La cookie revocada, borrada con los mismos atributos con que se puso: si no, no se borra."""


class RateLimitMiddleware:
    """Límite de peticiones por dirección de origen en una ventana deslizante (RF-API-05).

    Guarda, por dirección, los instantes de las peticiones del último minuto: nunca
    más de ``limit`` por dirección, así que la memoria está acotada, y las
    direcciones inactivas se purgan una vez por minuto. Las peticiones rechazadas
    no cuentan. Detrás del proxy, la dirección es la que Uvicorn toma de las
    cabeceras reenviadas cuando se arranca con ``--proxy-headers``.

    El estado es del proceso: con varios procesos de Uvicorn, cada uno lleva su
    cuenta.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.limit = limit
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._last_purge = clock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        now = self.clock()
        self._purge(now)
        client = scope.get("client")
        hits = self._hits.setdefault(client[0] if client else "", deque())
        while hits and hits[0] <= now - WINDOW_SECONDS:
            hits.popleft()

        if len(hits) >= self.limit:
            wait = max(1, math.ceil(hits[0] + WINDOW_SECONDS - now))
            response = error_response(
                429,
                "limite_de_peticiones",
                text("errores", "limite_de_peticiones", limite=self.limit, espera=wait),
                headers={"Retry-After": str(wait)},
            )
            await response(scope, receive, send)
            return

        hits.append(now)
        await self.app(scope, receive, send)

    def _purge(self, now: float) -> None:
        if now - self._last_purge < WINDOW_SECONDS:
            return
        self._last_purge = now
        for address in [
            a for a, hits in self._hits.items() if not hits or hits[-1] <= now - WINDOW_SECONDS
        ]:
            del self._hits[address]


UPLOAD_FORM_ALLOWANCE: Final = 64 * 1024
"""Margen del cuerpo de una subida sobre el tamaño máximo del archivo.

Cubre los separadores y cabeceras del formulario multipart y sus demás campos, que
en el formulario de importación no llegan a un kilobyte.
"""


class UploadSizeLimitMiddleware:
    """Deja de recibir una subida en cuanto no puede caber (RF-IMP-08, RNF-REN-04).

    Si la petición declara su tamaño y supera el máximo, se rechaza sin leerla. Si no lo
    declara, los bytes se cuentan según llegan; al pasar del máximo, la aplicación ve
    una desconexión del cliente y su respuesta se sustituye por el 413. El archivo nunca
    se recibe entero, ni en memoria ni en disco.

    Mide el cuerpo, no el archivo: el máximo es el del archivo más el margen del
    formulario. El tamaño exacto del archivo lo comprueba después la importación, que
    es la que responde con él.
    """

    def __init__(self, app: ASGIApp, *, path: str, max_mb: int) -> None:
        self.app = app
        self.path = path
        self.max_mb = max_mb
        self.max_body = max_mb * MIB + UPLOAD_FORM_ALLOWANCE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != self.path:
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_body:
            await upload_too_large(self.max_mb, int(declared))(scope, receive, send)
            return

        received = 0
        exceeded = False
        started = False
        replaced = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def replacing_send(message: Message) -> None:
            nonlocal started, replaced
            if replaced:
                return
            if exceeded and not started:
                replaced = True
                await self._reject_stream(scope, receive, send)
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        await self.app(scope, counting_receive, replacing_send)
        if exceeded and not started and not replaced:
            await self._reject_stream(scope, receive, send)

    async def _reject_stream(self, scope: Scope, receive: Receive, send: Send) -> None:
        await upload_too_large(self.max_mb, None)(scope, receive, send)


def upload_too_large(max_mb: int, declared: int | None) -> JSONResponse:
    """La negativa de RNF-REN-04 a una subida: el límite del archivo y el tamaño recibido.

    ``declared`` es el tamaño que anunciaba la petición; si no lo anunciaba, el mensaje solo
    puede dar el límite. La usan este middleware y la ruta que responde por el proxy
    (:mod:`app.proxy`), para que la negativa sea la misma la dé quien la dé.
    """
    if declared is None:
        message = text("errores", "envio_demasiado_grande_sin_tamano", limite=max_mb)
    else:
        message = text(
            "errores", "envio_demasiado_grande", recibido=megabytes(declared), limite=max_mb
        )
    return error_response(413, "archivo_demasiado_grande", message)


def body_too_large(max_mb: int, declared: int | None, *, screen: bool = False) -> JSONResponse:
    """La negativa de RNF-REN-04 a cualquier otro envío que no cabe: no es un archivo.

    La escribe la ruta que responde por el proxy (:mod:`app.proxy`) cuando rechaza, por su límite
    general, un conjunto en JSON o un pegado en la rejilla. ``screen`` es que el envío iba a la
    pantalla, que no sabe de JSON: su texto aconseja pegar en partes o importar (RNF-USA-07, E-28).
    """
    suffix = "_pantalla" if screen else ""
    if declared is None:
        message = text("errores", f"cuerpo_demasiado_grande_sin_tamano{suffix}", limite=max_mb)
    else:
        message = text(
            "errores",
            f"cuerpo_demasiado_grande{suffix}",
            recibido=megabytes(declared),
            limite=max_mb,
        )
    return error_response(413, "envio_demasiado_grande", message)


class MemoryAdmissionMiddleware:
    """Memoria para el trabajo pesado antes de empezarlo (RNF-REN-04, :mod:`app.capacity`).

    Abre las reservas de cada petición, que se devuelven cuando termina de responder, y hace
    esperar memoria a un envío grande antes de leerlo: un conjunto en JSON ocupa en memoria unas
    45 veces lo que pesa. Quien no la consigue a tiempo recibe la negativa explicada sin que se
    haya leído nada.

    Las rutas de ``skip_paths`` no reservan por su envío: lo hacen ellas, que saben más. La
    importación sabe si solo se lee el archivo o si además se confirma.

    Solo las rutas de la interfaz de programación reciben la negativa al agotar la espera. Las de
    la pantalla esperan lo que haga falta: sus fragmentos no saben enseñar un 503 en JSON, y
    quien está delante prefiere esperar a leer un error. Lo que espera aún no ha cargado nada.
    """

    _API: Final = "/api/"

    _WITH_BODY = frozenset({"POST", "PUT", "PATCH"})

    def __init__(self, app: ASGIApp, *, budget: MemoryBudget, skip_paths: Sequence[str]) -> None:
        self.app = app
        self.budget = budget
        self.skip_paths = frozenset(skip_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        patient = not scope["path"].startswith(self._API)
        async with request_reservations(self.budget, patient=patient) as reservations:
            declared = Headers(scope=scope).get("content-length", "")
            if (
                scope["method"] in self._WITH_BODY
                and scope["path"] not in self.skip_paths
                and declared.isdigit()
                and int(declared) >= LARGE_BODY
            ):
                try:
                    await reservations.reserve(body_memory(int(declared)))
                except ServerBusyError:
                    await server_busy_response()(scope, receive, send)
                    return
            await self.app(scope, receive, send)
