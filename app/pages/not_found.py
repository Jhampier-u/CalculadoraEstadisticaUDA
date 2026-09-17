"""La página de una dirección que no existe (RNF-USA-07, RF-IUS-07).

Quien abre en el navegador una dirección que no corresponde a nada lee una página en español con
la causa y el camino de vuelta a la calculadora, en lugar del cuerpo de error en JSON de la
interfaz de programación. Cuándo se sirve lo decide el manejador de errores (:mod:`app.errors`):
solo al abrir una dirección, que no es de la interfaz de programación ni un fragmento de la
pantalla, que siguen recibiendo el cuerpo de error común.

No consulta la base de datos: se sirve igual aunque MongoDB no responda.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.pages.templating import htmx_config, templates

__all__ = ["not_found_page"]


def not_found_page(request: Request) -> HTMLResponse:
    """La página 404 en HTML, con las mismas plantillas y reglas de accesibilidad que las demás."""
    return templates.TemplateResponse(
        request, "no_encontrada.html", {"htmx_config": htmx_config()}, status_code=404
    )
