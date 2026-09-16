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

from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.resources import text

__all__ = ["HTMX_CONFIG", "STATIC_DIR", "TEMPLATES_DIR", "htmx_config", "t", "templates"]

_APP_DIR: Final = Path(__file__).resolve().parents[1]
TEMPLATES_DIR: Final = _APP_DIR / "templates"
STATIC_DIR: Final = _APP_DIR / "static"

# En Windows, el registro puede dar a .js o a .css otro tipo MIME, y con la cabecera nosniff
# el navegador no ejecutaría HTMX ni aplicaría los estilos.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

HTMX_CONFIG: Final = {
    "allowEval": False,
    "allowScriptTags": False,
    "historyCacheSize": 0,
    "historyEnabled": False,
    "includeIndicatorStyles": False,
    "selfRequestsOnly": True,
}
"""Configuración de HTMX: sin evaluar código ni inyectar estilos, y sin historial en el navegador."""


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
