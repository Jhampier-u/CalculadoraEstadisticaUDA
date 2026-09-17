"""La documentación navegable de la interfaz de programación (RF-API-01, E-27).

FastAPI la genera por su cuenta con dos problemas que la auditoría del E-27 encontró:

- **Pedía Swagger UI a jsDelivr y su icono a fastapi.tiangolo.com.** Abrir la documentación le
  contaba a dos terceros quién lo hacía (RNF-PRI-05). Aquí Swagger UI 5.32.15 se sirve desde
  ``/static``, copiado al repositorio con su licencia, como htmx y plotly.js.
- **Arrancaba Swagger UI desde un script incrustado en la página**, que la política de
  contenidos del proxy no deja ejecutar: la documentación salía en blanco. Aquí el arranque es
  ``/static/js/documentacion.js``.

La hoja de Swagger UI tiene textos por debajo de 4.5:1 (RNF-ACC-02). Se sirve tal como se publica,
y otra hoja, cargada después, corrige sus colores: ``/static/css/documentacion-contraste.css``.

La página no forma parte de la especificación OpenAPI, igual que el resto de las páginas.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.api import API_PREFIX
from app.pages.templating import templates

__all__ = ["CONTRAST_CSS", "SWAGGER_CSS", "SWAGGER_JS", "router"]

router = APIRouter(include_in_schema=False)

SWAGGER_JS: Final = "/static/js/swagger-ui-5.32.15.min.js"
SWAGGER_CSS: Final = "/static/css/swagger-ui-5.32.15.min.css"
CONTRAST_CSS: Final = "/static/css/documentacion-contraste.css"
"""Las correcciones de contraste de la hoja de Swagger UI (RNF-ACC-02), que van detrás de ella."""


@router.get(f"{API_PREFIX}/docs", response_class=HTMLResponse)
async def documentation(request: Request) -> HTMLResponse:
    """La documentación de RF-API-01, sin nada de fuera y sin scripts en línea."""
    return templates.TemplateResponse(
        request,
        "documentacion.html",
        {
            "especificacion": f"{API_PREFIX}/openapi.json",
            "swagger_js": SWAGGER_JS,
            "swagger_css": SWAGGER_CSS,
            "contraste_css": CONTRAST_CSS,
        },
    )
