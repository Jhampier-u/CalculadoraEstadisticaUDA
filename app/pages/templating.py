"""Plantillas y recursos estáticos de la pantalla de trabajo (RES-05).

Jinja2 con escape automático y variables estrictas: un texto que falte en ``es.toml`` es un
error al servir la pantalla, no un hueco en ella (RNF-I18N-01). Las plantillas leen sus textos
con ``t(clave, **marcadores)``, de la sección ``[pantalla]``.
"""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Final

from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.pages.theme import chosen_theme
from app.resources import text

__all__ = [
    "GRID_RETRY_STATUSES",
    "HTMX_CONFIG",
    "SCREEN_ERROR_STATUSES",
    "STATIC_DIR",
    "TEMPLATES_DIR",
    "htmx_config",
    "page_context",
    "t",
    "templates",
]

_APP_DIR: Final = Path(__file__).resolve().parents[1]
TEMPLATES_DIR: Final = _APP_DIR / "templates"
STATIC_DIR: Final = _APP_DIR / "static"

# En Windows, el registro puede dar a .js o a .css otro tipo MIME, y con la cabecera nosniff
# el navegador no ejecutaría HTMX ni aplicaría los estilos.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")

HTMX_CONFIG: Final = {
    "allowEval": False,
    "allowScriptTags": False,
    "historyCacheSize": 0,
    "historyEnabled": False,
    "includeIndicatorStyles": False,
    "selfRequestsOnly": True,
}
"""Configuración de HTMX: sin evaluar código ni inyectar estilos, y sin historial en el navegador."""

SCREEN_ERROR_STATUSES: Final = (400, 403, 404, 405, 409, 413, 415, 422, 429, 500, 502, 503, 504)
"""Los estados de error que puede recibir la rejilla, cada uno con su mensaje en la zona B.

Los de la aplicación, del límite de peticiones y del proxy, que responde sin el cuerpo de error
de la aplicación. El script de la rejilla usa el de su estado cuando la respuesta no trae un
mensaje, y el de un estado inesperado para los demás (RF-IUS-07, RNF-USA-07): nunca el código solo.
"""

GRID_RETRY_STATUSES: Final = (502, 503, 504)
"""Los estados con que la rejilla reintenta sola una edición de su cola (RNF-FIA-05).

El proxy sin la aplicación, el servidor ocupado o sin base de datos, y el plazo agotado. Cada uno
tiene en la zona B su aviso, que dice que el cambio no se pierde. Los mismos que ``REINTENTABLES``
en ``app/static/js/rejilla.js``.
"""


def htmx_config() -> str:
    """La configuración de HTMX tal como va en su etiqueta ``meta``."""
    return json.dumps(HTMX_CONFIG, sort_keys=True, separators=(",", ":"))


def t(key: str, **values: object) -> str:
    """Un texto de la pantalla, con sus marcadores sustituidos."""
    return text("pantalla", key, **values)


templates = Jinja2Templates(
    env=Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
)
templates.env.globals["t"] = t
templates.env.globals["estados_de_error"] = SCREEN_ERROR_STATUSES
templates.env.globals["estados_reintentables"] = GRID_RETRY_STATUSES


def page_context(request: Request) -> dict[str, object]:
    """Lo que toda página lee de la petición: el tema elegido con el botón, si lo hay, y la ruta a
    la que vuelve ese botón cuando se usa sin guiones."""
    return {"tema": chosen_theme(request), "ruta_actual": request.url.path}


templates.context_processors.append(page_context)
