"""El tema claro u oscuro que se elige con el botón de la cabecera (rediseño).

Sin elegir nada, el tema es el del sistema: la hoja de estilos declara cada color con sus dos
temas y deja decidir a ``prefers-color-scheme``. El botón fija uno de los dos, y el navegador lo
recuerda en una cookie técnica, ``ce_tema``, que el servidor lee para servir cada página ya con
su tema en ``<html data-tema>``: así no se pinta primero con el otro, y sin guiones en línea, que
la política de seguridad de contenidos no admite (RF-COM-03).

La cookie solo existe si se elige, no identifica a nadie y lleva los mismos atributos que las
demás de la aplicación. El aviso de privacidad la declara entre las técnicas (RNF-PRI-03).

Con HTMX, elegir no pinta nada (204): el guion ``tema.js`` ya ha cambiado el tema en la página.
Sin guiones, el formulario vuelve a la página de la que salió, y nunca a otro sitio.
"""

from __future__ import annotations

import re
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse

__all__ = ["THEMES", "THEME_COOKIE", "THEME_DAYS", "chosen_theme", "router"]

router = APIRouter(include_in_schema=False)

THEME_COOKIE: Final = "ce_tema"
THEMES: Final = ("claro", "oscuro")
THEME_DAYS: Final = 365
"""Lo que el navegador recuerda el tema elegido: un año, y se renueva cada vez que se elige."""

_LOCAL_PATH: Final = re.compile(r"/(?:[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*/?)?")
"""Una ruta de la propia aplicación, sin esquema, sin otro servidor y sin consulta."""


def chosen_theme(request: Request) -> str | None:
    """El tema elegido con el botón, o ``None`` si no se ha elegido y decide el sistema."""
    theme = request.cookies.get(THEME_COOKIE)
    return theme if theme in THEMES else None


@router.post("/preferencias/tema")
async def choose_theme(
    request: Request,
    tema: Annotated[Literal["claro", "oscuro"], Form()],
    volver: Annotated[str, Form(max_length=200)] = "/",
) -> Response:
    """Recuerda el tema elegido. Con HTMX no pinta nada; sin guiones, vuelve a su página."""
    response: Response
    if request.headers.get("HX-Request") == "true":
        response = Response(status_code=204)
    else:
        destination = volver if _LOCAL_PATH.fullmatch(volver) else "/"
        response = RedirectResponse(destination, status_code=303)
    response.set_cookie(
        THEME_COOKIE,
        tema,
        max_age=THEME_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        # Como todas las de la aplicación, nunca en claro (E-27).
        secure=True,
        path="/",
    )
    return response
