"""Defensas de la aplicación frente a otras páginas y en lo que responde (ASVS 4.0.3 nivel 1, E-28).

La revisión de conformidad del E-28 encontró abiertos varios controles de nivel 1 que la auditoría
del E-27 no vio (RNF-SEG-01). Los que son del transporte de las peticiones y las respuestas, y no
de una ruta concreta, están aquí:

- :class:`CrossOriginMiddleware`: una petición que cambia algo y llega desde otra página no se
  atiende (V4.2.2, V13.2.3).
- :class:`ResponseHeadersMiddleware`: toda respuesta JSON de la interfaz de programación se
  descarga como archivo (V14.4.2), lo que es XML declara su juego de caracteres (V14.4.1) y
  ninguna página se deja enmarcar (V14.4.7).
- :class:`ExtensionStaticFiles`: ``/static`` solo sirve lo que la pantalla usa (V12.5.1, V4.3.2).

Todos son ASGI puros, como los de :mod:`app.middleware`, para no alterar el flujo de la respuesta.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import PurePath
from typing import Final
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import API_DOWNLOAD, API_PATH_PREFIX, error_response
from app.logging_config import get_logger
from app.resources import text

__all__ = [
    "SAFE_METHODS",
    "CrossOriginMiddleware",
    "ExtensionStaticFiles",
    "ResponseHeadersMiddleware",
    "cross_origin_response",
]

_logger = get_logger(__name__)

SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
"""Los métodos que no cambian nada. Todos los demás —POST, PUT, PATCH, DELETE y cualquier otro—
pasan por la comprobación de origen."""

_ALLOWED_FETCH_SITES: Final = frozenset({"same-origin", "none"})
"""``same-origin``: la pide una página de la propia aplicación. ``none``: la ha escrito o elegido
el usuario, sin ninguna página de por medio."""

_DEFAULT_PORTS: Final = {"http": 80, "https": 443}

Origin = tuple[str, str, int]
"""Un origen: esquema, nombre del servidor en minúsculas y puerto, con el de serie escrito."""


def _origin(written: str) -> Origin | None:
    """El origen de una dirección o de una cabecera ``Origin``; nada si no es uno http(s)."""
    try:
        parts = urlsplit(written.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS or not parts.hostname:
        return None
    return scheme, parts.hostname.lower(), port or _DEFAULT_PORTS[scheme]


def cross_origin_response() -> JSONResponse:
    """La negativa a una petición de otra página: 403 con el cuerpo común (RF-API-03)."""
    return error_response(403, "origen_no_permitido", text("errores", "origen_no_permitido"))


class CrossOriginMiddleware:
    """Ninguna petición que cambia algo se atiende si llega desde otra página (V4.2.2, V13.2.3).

    Sin esto, cualquier web podía hacer que el navegador de quien la visitara enviase un
    formulario a la aplicación con sus cookies: borrarle la cuenta o cambiarle los datos.
    ``SameSite=Lax`` no lo frenaba desde otro subdominio de uazuay.edu.ec, que para el navegador
    es el mismo sitio. La comprobación es la de las cabeceras que escribe el propio navegador, y
    que ninguna página puede cambiar:

    1. Con ``Sec-Fetch-Site``, que envían todos los navegadores actuales (RES-10), solo se atiende
       ``same-origin`` —una página de la aplicación— o ``none`` —lo ha escrito el usuario—.
       ``same-site`` y ``cross-site`` no.
    2. Sin ella, con ``Origin``, que los navegadores anteriores envían en toda petición que
       modifica algo: tiene que ser el origen de la aplicación.
    3. Sin ninguna de las dos no es un navegador, sino un cliente de la interfaz de programación
       como curl o un script, que no lleva cookies de nadie: se atiende.

    **Dos orígenes valen como el de la aplicación.** El de ``CE_URL_BASE``, y el de la propia
    petición: su esquema y su cabecera ``Host``. El segundo hace falta porque la dirección con la
    que se llega no siempre es la configurada —por la IP, por otro nombre del servidor o por
    ``localhost`` en desarrollo—, y sin él un navegador anterior no podría usar la aplicación. Es
    seguro: en una petición que otra página hace enviar al navegador, ``Host`` es el del servidor
    al que va y ``Origin`` el de la página que la envía, y ninguna página puede cambiar ninguno de
    los dos; si coinciden, la página es de este mismo origen. Es la comprobación de
    ``CrossOriginProtection`` de Go y la de ``Origin`` de Django. El esquema es el de la conexión
    que ve la aplicación: detrás del proxy, el de ``X-Forwarded-Proto``, que Uvicorn solo toma del
    proxy de confianza (``FORWARDED_ALLOW_IPS``) y que el proxy escribe siempre como ``https``.
    Con el esquema en la comparación, una página servida por http en el mismo servidor tampoco
    pasa.

    ``Origin`` no decide nunca que se atienda algo que de otro modo no se atendería: solo
    rechaza (V14.5.2). La negativa llega antes que los límites de la subida y de la memoria, así
    que de otra página no se llega a leer ni un byte.
    """

    def __init__(self, app: ASGIApp, *, trusted_origins: Sequence[str]) -> None:
        self.app = app
        self.trusted = frozenset(
            origin for written in trusted_origins if (origin := _origin(written)) is not None
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        site = headers.get("sec-fetch-site")
        if site is not None:
            allowed = site.strip().lower() in _ALLOWED_FETCH_SITES
        elif (written := headers.get("origin")) is not None:
            allowed = self._same_origin(scope, headers, written)
        else:
            allowed = True
        if allowed:
            await self.app(scope, receive, send)
            return
        _logger.warning("peticion_de_otro_origen", cabecera="sec-fetch-site" if site else "origin")
        await cross_origin_response()(scope, receive, send)

    def _same_origin(self, scope: Scope, headers: Headers, written: str) -> bool:
        origin = _origin(written)
        if origin is None:
            return False
        own = _origin(f"{scope.get('scheme', 'http')}://{headers.get('host', '')}")
        return origin in self.trusted or origin == own


_API_JSON_SUBTYPE: Final = "+json"
_XML_TYPES: Final = frozenset({"application/xml", "text/xml"})


def _media_type(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


class ResponseHeadersMiddleware:
    """Lo que toda respuesta dice de sí misma (V14.4.1, V14.4.2, V14.4.7).

    - **Las respuestas JSON de la interfaz de programación se descargan** (V14.4.2): llevan
      ``Content-Disposition: attachment; filename="api.json"``, correctas o de error. Un JSON que
      alguien consiguiera abrir en el navegador como página no se interpreta. Las que ya dicen su
      nombre, como las exportaciones, lo conservan. La documentación navegable es una página, no
      un JSON, y no se toca; la especificación que carga sí lo es, pero Swagger UI la pide con
      ``fetch``, que no mira esa cabecera. El error interno lo escribe Starlette fuera de todos
      los middleware, así que lleva la cabecera desde :func:`app.errors`.
    - **Lo que es XML declara su juego de caracteres** (V14.4.1): el icono y las imágenes SVG
      exportadas salían como ``image/svg+xml`` a secas. Starlette ya lo hace con los ``text/*``.
    - **Ninguna respuesta se deja enmarcar** (V14.4.7): el proxy envía ``frame-ancestors 'none'``
      en su política de contenidos, y esta cabecera es la misma orden para los navegadores que
      solo entienden la antigua ``X-Frame-Options``. La aplicación no se enmarca a sí misma en
      ningún sitio.

    Va por fuera de los límites y de la comprobación de origen, para que sus negativas también
    lleven las cabeceras.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = scope["path"].startswith(API_PATH_PREFIX)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                content_type = headers.get("content-type", "")
                media_type = _media_type(content_type)
                json = media_type == "application/json" or media_type.endswith(_API_JSON_SUBTYPE)
                if api and json and "content-disposition" not in headers:
                    headers["Content-Disposition"] = API_DOWNLOAD
                xml = media_type in _XML_TYPES or media_type.endswith("+xml")
                if xml and "charset=" not in content_type.lower():
                    headers["Content-Type"] = f"{content_type}; charset=utf-8"
                headers["X-Frame-Options"] = "DENY"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class ExtensionStaticFiles(StaticFiles):
    """``/static`` sirve solo lo que la pantalla usa (V12.5.1, V4.3.2).

    Hojas de estilos, scripts, el icono, la letra y las licencias de lo que se sirve. Una copia
    de trabajo olvidada en el directorio —un ``.bak``, un ``.swp``, un ``.zip``— se construiría en
    la imagen con todo lo demás; así no llega a servirse. Tampoco nada cuyo nombre, o el de un
    directorio de su ruta, empiece por punto, como ``.gitkeep`` o ``.git``, ni ningún directorio.

    Una clase de archivo nueva en la pantalla necesita su extensión en :attr:`SERVED_SUFFIXES`.
    """

    SERVED_SUFFIXES: Final = frozenset({".css", ".js", ".svg", ".txt", ".woff2"})

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        route = PurePath(path)
        hidden = any(part.startswith(".") for part in route.parts)
        if hidden or route.suffix.lower() not in self.SERVED_SUFFIXES:
            return "", None
        return super().lookup_path(path)
