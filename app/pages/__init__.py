"""Capa de presentación: la pantalla de trabajo y sus fragmentos (E-17 a E-24, RES-05).

- :mod:`app.pages.screen`: la pantalla, con las siete zonas de la Tabla 13.
- :mod:`app.pages.grid`: la rejilla de datos de la zona B.
- :mod:`app.pages.variables`: el selector de variables de la zona D.
- :mod:`app.pages.canvas`: el lienzo de resultados de la zona F y la exportación de la zona G.
- :mod:`app.pages.tutorial`: el recorrido guiado y el glosario (E-24).
- :mod:`app.pages.admin`: la administración de contenidos (E-24).
- :mod:`app.pages.accounts`: las cuentas institucionales y lo que guardan (E-25).
- :mod:`app.pages.privacy`: el aviso de privacidad y los derechos del titular (E-27).
- :mod:`app.pages.api_docs`: la documentación navegable de la interfaz de programación (E-27).
- :mod:`app.pages.theme`: el tema claro u oscuro que se elige con el botón de la cabecera.
- :mod:`app.pages.templating`: las plantillas Jinja2 y los recursos estáticos.

Plantillas del servidor e interacciones parciales con HTMX, sin compilación de JavaScript ni
marco de frontend. Estas rutas no forman parte de la interfaz de programación de la Tabla 14:
no aparecen en su especificación OpenAPI. Ninguna calcula estadística: lo que muestran lo
calculan el núcleo y los mismos servicios que usa la interfaz de programación.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.pages.accounts import router as accounts_router
from app.pages.admin import router as admin_router
from app.pages.api_docs import router as api_docs_router
from app.pages.canvas import router as canvas_router
from app.pages.grid import router as grid_router
from app.pages.privacy import router as privacy_router
from app.pages.screen import router as screen_router
from app.pages.templating import HTMX_CONFIG, STATIC_DIR
from app.pages.theme import router as theme_router
from app.pages.tutorial import router as tutorial_router
from app.pages.variables import router as variables_router

__all__ = ["HTMX_CONFIG", "STATIC_DIR", "router"]

router = APIRouter(include_in_schema=False)
router.include_router(screen_router)
router.include_router(grid_router)
router.include_router(variables_router)
router.include_router(canvas_router)
router.include_router(tutorial_router)
router.include_router(admin_router)
router.include_router(accounts_router)
router.include_router(privacy_router)
router.include_router(api_docs_router)
router.include_router(theme_router)
