"""Recorrido guiado y glosario: sus rutas (E-24, RF-TUT-01 a RF-TUT-06, Tabla 20).

- **El recorrido** (``/fragmentos/recorrido/…``) es una secuencia de pasos superpuestos sobre la
  interfaz real: cada paso señala la zona de la que habla y no reemplaza a la pantalla, así que
  se puede seguir trabajando con él abierto. Dónde va lo recuerda el navegador, en una cookie,
  de modo que se interrumpe recargando y se reanuda donde estaba (RF-TUT-02) y no vuelve solo
  una vez terminado o descartado.
- **El ejemplo ya cargado** de la Tabla 20 lo carga la propia rejilla: el recorrido no duplica
  su lógica, dispara su misma acción, y solo si no hay datos que pisar.
- **El glosario** (``/glosario``) es una página aparte, consultable y buscable, que se abre en
  otra pestaña para no perder el trabajo en curso (RF-TUT-06). Su contenido sale de la base de
  datos, que es donde lo edita el administrador (RF-TUT-05).
- **Desde cualquier punto** (RF-TUT-06, E-28). En la pantalla de trabajo, la cabecera abre el
  recorrido sin navegar. Las demás páginas —el glosario, la privacidad y la cuenta, que la
  pantalla abre en otra pestaña— llevan a la pantalla con el recorrido empezado
  (:data:`TOUR_START_QUERY`), y el ejemplo se carga igual: solo si no hay datos que pisar.

La tercera pieza de la Tabla 20, la ayuda contextual, es el panel «¿Cómo se calculó?» del E-22 y
no se duplica aquí.
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConnectionFailure

from app.api.dependencies import database_of, now
from app.logging_config import exception_summary, get_logger
from app.pages.grid import existing_owner
from app.pages.templating import htmx_config, t, templates
from app.repositories.datasets import DatasetRepository
from app.repositories.tutorial import load_tutorial
from app.resources.recorrido import TourStep
from app.services.tutorial import (
    RECORRIDO_COOKIE,
    RECORRIDO_DIAS,
    TourState,
    TourView,
    glossary_views,
    parse_tour,
    tour_cookie,
    tour_position,
    tour_steps,
    tour_view,
)

__all__ = [
    "TOUR_START",
    "TOUR_START_QUERY",
    "glossary_context",
    "remember_started_tour",
    "router",
    "tour_context",
    "tour_state",
]

_logger = get_logger(__name__)

router = APIRouter(include_in_schema=False)

Database = AsyncDatabase[dict[str, Any]]

_COOKIE_SECONDS: Final = RECORRIDO_DIAS * 24 * 3600
_EXAMPLE: Final = "anexo_b1"
"""El conjunto con el que se recorre la aplicación: el Anexo B.1 (Tabla 20)."""

TOUR_START_QUERY: Final = "recorrido"
"""El parámetro con el que otra página abre la pantalla de trabajo con el recorrido (RF-TUT-06)."""

TOUR_START: Final = "empezar"
"""Su valor: el recorrido empieza por su primer paso, como con el botón de la cabecera."""

_STARTED: Final = "recorrido_empezado"
"""Dónde deja el contexto el recorrido que acaba de empezar, para que se recuerde (RF-TUT-02)."""


class StepForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    direction: int = Field(default=1, alias="direccion", ge=-1, le=1)


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")

    query: str = Field(default="", alias="buscar", max_length=100)


# ─────────────────────────────── lo que comparte con la pantalla ───────────────────────────────


async def _steps(request: Request) -> tuple[TourStep, ...]:
    """Los pasos guardados. Sin base de datos no hay recorrido, pero la pantalla sigue en pie."""
    try:
        database = await database_of(request)
        return tour_steps(await load_tutorial(database, "paso"))
    except ConnectionFailure as error:
        _logger.warning("recorrido_no_disponible", **exception_summary(error))
        return ()


def tour_state(request: Request, total: int) -> TourState:
    """Lo que el navegador recuerda del recorrido (RF-TUT-02)."""
    return parse_tour(request.cookies.get(RECORRIDO_COOKIE), total=total)


async def tour_context(request: Request, *, start: bool = False) -> dict[str, Any]:
    """Lo que pinta el panel del recorrido en la pantalla de trabajo.

    Sin nada recordado, la aplicación lo ofrece: es la primera visita (Tabla 20). Con ``start``,
    la pantalla se abre desde otra página con el recorrido empezado (RF-TUT-06): en su primer
    paso y con el ejemplo cargado solo si no hay datos, lo mismo que hace el botón de la
    cabecera. :func:`remember_started_tour` deja recordado ese paso en la respuesta.
    """
    steps = await _steps(request)
    if start and steps:
        started = tour_position(TourState(step=None, done=False), len(steps), 1)
        context = _context(
            tour_view(started, steps), len(steps), load_example=await _without_data(request)
        )
        return {**context, _STARTED: started}
    state = tour_state(request, len(steps))
    view = tour_view(state, steps)
    # Sin nada recordado y sin recorrido en marcha, es la primera visita: se ofrece.
    first_visit = bool(steps) and not state.done and RECORRIDO_COOKIE not in request.cookies
    return {**_context(view, len(steps)), "recorrido_invitacion": view is None and first_visit}


def _remember(response: Response, state: TourState) -> None:
    """Dónde va el recorrido, en el navegador (RF-TUT-02)."""
    response.set_cookie(
        RECORRIDO_COOKIE,
        tour_cookie(state),
        max_age=_COOKIE_SECONDS,
        httponly=True,
        samesite="lax",
        # Como todas las de la aplicación, nunca en claro (E-27).
        secure=True,
        path="/",
    )


def remember_started_tour(response: Response, context: dict[str, Any]) -> None:
    """Si la pantalla se ha abierto con el recorrido empezado, lo recuerda en el navegador."""
    started = context.get(_STARTED)
    if isinstance(started, TourState):
        _remember(response, started)


def _panel(request: Request, context: dict[str, Any], state: TourState) -> HTMLResponse:
    response = templates.TemplateResponse(request, "fragmentos/recorrido.html", context)
    _remember(response, state)
    return response


def _context(view: TourView | None, total: int, *, load_example: bool = False) -> dict[str, Any]:
    return {
        "recorrido": view,
        "recorrido_invitacion": False,
        "recorrido_total": total,
        "recorrido_cargar_ejemplo": load_example,
        "ejemplo": _EXAMPLE,
    }


# ─────────────────────────────── el recorrido ───────────────────────────────


async def _without_data(request: Request) -> bool:
    """Si la sesión no tiene ningún conjunto que el ejemplo pudiera pisar."""
    owner = existing_owner(request)
    if owner is None:
        return True
    try:
        database = await database_of(request)
        return await DatasetRepository(database).latest(owner, now=now()) is None
    except ConnectionFailure:
        return False


@router.post("/fragmentos/recorrido/empezar", response_class=HTMLResponse)
async def start_tour(request: Request) -> Response:
    """Empieza el recorrido por su primer paso, con el ejemplo cargado (Tabla 20, RF-TUT-06)."""
    steps = await _steps(request)
    state = tour_position(TourState(step=None, done=False), len(steps), 1)
    context = _context(tour_view(state, steps), len(steps), load_example=await _without_data(request))  # fmt: skip
    return _panel(request, context, state)


@router.post("/fragmentos/recorrido/paso", response_class=HTMLResponse)
async def move_tour(request: Request, form: Annotated[StepForm, Form()]) -> Response:
    """Avanza o retrocede un paso; pasado el último, el recorrido queda completado."""
    steps = await _steps(request)
    state = tour_position(tour_state(request, len(steps)), len(steps), form.direction)
    return _panel(request, _context(tour_view(state, steps), len(steps)), state)


@router.post("/fragmentos/recorrido/salir", response_class=HTMLResponse)
async def leave_tour(request: Request) -> Response:
    """Descarta el recorrido: se quita y no vuelve a ofrecerse solo (RF-TUT-02)."""
    steps = await _steps(request)
    state = TourState(step=None, done=True)
    return _panel(request, _context(None, len(steps)), state)


# ─────────────────────────────── el glosario ───────────────────────────────


async def glossary_context(request: Request, query: str) -> dict[str, Any]:
    """Las entradas que responden a lo buscado, o el aviso de que no se pueden consultar."""
    try:
        database = await database_of(request)
        stored = await load_tutorial(database, "glosario")
    except ConnectionFailure as error:
        _logger.error("glosario_no_disponible", **exception_summary(error))
        return {"entradas": (), "buscado": query, "resumen": "", "sin_base_de_datos": True}
    entries = glossary_views(stored, query)
    return {
        "entradas": entries,
        "buscado": query,
        "resumen": t("glosario_resumen", mostrados=len(entries), total=len(stored)),
        "sin_base_de_datos": False,
    }


@router.get("/glosario", response_class=HTMLResponse)
async def glossary(request: Request, query: Annotated[SearchQuery, Query()]) -> HTMLResponse:
    """El glosario completo, buscable (RF-TUT-03, RF-TUT-04)."""
    context = await glossary_context(request, query.query)
    if request.headers.get("HX-Request") == "true":
        return templates.TemplateResponse(request, "fragmentos/glosario_lista.html", context)
    return templates.TemplateResponse(
        request, "glosario.html", {**context, "htmx_config": htmx_config()}
    )
