"""Lienzo de resultados de la zona F: sus rutas y lo que pintan (E-20 y E-21, Tabla 13, CU-04, CU-06).

- **Añadir** (``POST /fragmentos/tarjetas``). La zona D pide lo que tiene elegido, con el convenio
  vigente de la zona E. Se calcula lo que el selector ofrece de lo elegido
  (:func:`app.services.selection.build_selection`), como un análisis registrado en la sesión
  (:func:`app.api.analyses.register_analysis`), y la tarjeta se añade arriba del lienzo sin
  tocar las demás.
- **Recalcular** (``POST /fragmentos/tarjetas/recalcular``). Cuando cambian el convenio
  (``convenios-cambiados``, CU-04 6a) o los datos (``datos-cambiados``, RF-TIP-04), el lienzo
  envía las recetas de sus tarjetas y vuelven todas recalculadas, en su orden; las que han
  cambiado lo señalan. Si una no se puede calcular, las demás sí (RNF-FIA-03).
- **Cerrar** (``POST /fragmentos/tarjetas/cerrar``). Quita la tarjeta, lo anuncia y deja el foco
  en el título del lienzo.
- **Explicar** (``GET /fragmentos/tarjetas/explicacion``). El panel de cada resultado carga, al
  abrirse, la explicación del análisis registrado: la de lo que se calculó, con la fórmula en
  notación matemática y la posición de las medidas que ordenan (E-22, CU-08). El nombre, la
  definición y la referencia salen del catálogo de la base de datos (RF-EXP-06).
- **Ajustar una figura** (``POST /fragmentos/tarjetas/ajustar``, E-21). El título y los ejes de un
  gráfico (RF-GRA-07) y el «Otros» de un pastel de muchos sectores (CU-06 3b) se guardan en la
  receta, y la tarjeta vuelve con la figura que da el servicio de gráficos para ellos, con el foco
  en ella.
- **Tamaño de muestra** (CU-07). Su tarjeta no necesita datos ni sesión (RF-MUE-09): la receta
  guarda la petición de ``POST /api/v1/sample-size`` y la tarjeta presenta lo que da su servicio,
  sin registrar nada. Se recalcula, se cierra y se exporta como las demás.
- **Prueba de normalidad** (ERS v1.8). La receta guarda sus variables y sus pruebas, y la tarjeta
  presenta lo que da el servicio de ``POST /api/v1/normality``, con el gráfico Q-Q de cada variable,
  sin registrar nada.

El servidor no guarda el lienzo: las tarjetas llevan su receta en la pantalla. Lo que no se
puede hacer se dice en la región de estado del lienzo, sin tocar las tarjetas que hay.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Final

from fastapi import APIRouter, Form, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConnectionFailure
from starlette.concurrency import run_in_threadpool

from app.api.analyses import register_analysis
from app.api.dependencies import account_owner, database_of, now, request_id_of
from app.api.exports import export_response
from app.errors import ApiError
from app.logging_config import exception_summary, get_logger
from app.pages.grid import existing_owner
from app.pages.screen import ConventionForm, conventions_in_force, export_formats, image_formats
from app.pages.templating import htmx_config, t, templates
from app.pages.variables import SelectionForm
from app.repositories.analyses import AnalysisRepository
from app.repositories.catalog import load_catalog
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.schemas.analyses import Analysis, AnalysisRequest
from app.schemas.charts import LineOrder
from app.schemas.common import RESOURCE_ID_PATTERN, ChartKind
from app.schemas.exports import ExportFormat
from app.services.analyses import stored_analysis
from app.services.canvas import (
    CARD_MODULES,
    LABEL_MAX_LENGTH,
    QQ_CHART,
    CanvasError,
    CardView,
    Editorial,
    FigureSettings,
    Recalculation,
    Recipe,
    build_card,
    build_chart_card,
    build_normality_card,
    build_sampling_card,
    chart_refusal,
    explanation_view,
    next_card_number,
    parse_recipe,
    recalculation_summary,
    recipe_title,
)
from app.services.catalog import stored_editorial
from app.services.conventions import ConventionError, Conventions
from app.services.datasets import typed_columns, typed_from_stored
from app.services.exports import (
    CardExport,
    ExportDocument,
    SamplingView,
    sampling_export,
    source_view,
)
from app.services.sampling_form import SamplingFormError, sampling_request
from app.services.selection import Module, SelectionView, build_selection, parse_percentiles

__all__ = ["cards_response", "router"]

_logger = get_logger(__name__)

router = APIRouter(prefix="/fragmentos/tarjetas", include_in_schema=False)

_PERCENTILE: Final = "percentil"

Database = AsyncDatabase[dict[str, Any]]


class CardForm(ConventionForm, SelectionForm):
    """Lo que envía el botón «Calcular» de la zona D: la selección, el convenio y el lienzo."""

    model_config = ConfigDict(extra="ignore")

    recipes: list[str] = Field(default_factory=list, alias="receta")


class FigureForm(ConventionForm):
    """Lo que envía una figura al ajustarse: su tarjeta, cuál es y lo que se le ajusta."""

    model_config = ConfigDict(extra="ignore")

    recipe: str = Field(alias="receta")
    variable: str
    chart: ChartKind = Field(alias="tipo")
    title: str = Field(default="", alias="titulo", max_length=LABEL_MAX_LENGTH)
    x_label: str = Field(default="", alias="etiquetaEjeX", max_length=LABEL_MAX_LENGTH)
    y_label: str = Field(default="", alias="etiquetaEjeY", max_length=LABEL_MAX_LENGTH)
    group_others: bool = Field(default=False, alias="agruparOtros")


class RecalculationForm(ConventionForm):
    """Lo que envía el lienzo al recalcular: por qué, con qué convenio y sus recetas."""

    model_config = ConfigDict(extra="ignore")

    reason: Recalculation = Field(alias="motivo")
    recipes: list[str] = Field(default_factory=list, alias="receta")


class CloseForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe: str = Field(alias="receta")


class ExplanationQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")

    analysis_id: str = Field(alias="analisis", pattern=RESOURCE_ID_PATTERN)
    variable: int = Field(ge=0)
    result: int = Field(alias="resultado", ge=0)


# ─────────────────────────────── piezas comunes ───────────────────────────────


def _invalid(field: str, kind: str) -> RequestValidationError:
    """422 de lo que la pantalla nunca envía: una receta, una figura o un convenio que no se leen.

    Llega de una página de una versión anterior de la aplicación, o manipulada. El tipo lleva su
    mensaje, que pide recargarla (RF-IUS-07); el motivo interno no se enseña.
    """
    return RequestValidationError(
        [{"type": kind, "loc": ("body", field), "msg": "", "input": None}]
    )


def _conventions(form: ConventionForm) -> Conventions:
    """El convenio vigente que envía la pantalla, que siempre es válido si no se ha manipulado."""
    try:
        return conventions_in_force(form, location="body")
    except ConventionError:
        raise _invalid("reglaIntervalos", "convenio_no_valido") from None


def _recipes(written: Sequence[str]) -> list[Recipe]:
    try:
        return [parse_recipe(recipe) for recipe in written]
    except CanvasError:
        raise _invalid("receta", "receta_no_valida") from None


async def _editorial(database: Database) -> dict[str, Editorial]:
    """Lo que el administrador edita de cada medida en el catálogo (RF-EXP-06)."""
    return stored_editorial(await load_catalog(database))


def _names(editorial: Mapping[str, Editorial]) -> dict[str, str]:
    """El nombre de cada medida, para las tablas de las tarjetas."""
    return {key: entry.name for key, entry in editorial.items()}


def cards_response(
    request: Request,
    message: str,
    *,
    error: bool = False,
    cards: Sequence[CardView] = (),
    focus: tuple[str, str] | None = None,
) -> HTMLResponse:
    """Las tarjetas que se pintan y, fuera de banda, lo que anuncia el lienzo.

    ``focus`` es la figura, por su variable y su gráfico, que recibe el foco al pintarse: la que se
    acaba de ajustar.
    """
    headers = {} if cards else {"HX-Reswap": "none"}
    return templates.TemplateResponse(
        request,
        "fragmentos/tarjetas_respuesta.html",
        {
            "tarjetas": cards,
            "con_cuenta": account_owner(request) is not None,
            "formatos": export_formats(),
            "imagenes": image_formats(),
            "estado": message,
            "estado_error": error,
            "foco": focus,
            "largo_rotulo": LABEL_MAX_LENGTH,
        },
        headers=headers,
    )


def _unavailable(request: Request, error: ConnectionFailure) -> HTMLResponse:
    _logger.error(
        "base_de_datos_no_disponible", request_id=request_id_of(request), **exception_summary(error)
    )
    return cards_response(request, t("lienzo_sin_base_de_datos"), error=True)


def _failed(request: Request, error: Exception) -> str:
    """Registra el fallo inesperado de una tarjeta, sin su mensaje, y da con qué comunicarlo."""
    request_id = request_id_of(request)
    _logger.error("tarjeta_fallida", request_id=request_id, **exception_summary(error))
    return request_id


def _analysis_request(
    stored: StoredDataset, recipe: Recipe, variables: Sequence[str], conventions: Conventions
) -> AnalysisRequest:
    intervals = conventions.intervals
    return AnalysisRequest.model_validate(
        {
            "conjuntoId": str(stored.id),
            "variables": list(variables),
            "medidas": list(recipe.measures),
            "percentiles": list(recipe.percentiles),
            "opciones": conventions.options.model_dump(),
            "intervalos": None if intervals is None else intervals.model_dump(exclude_none=True),
        }
    )


async def _card(
    request: Request,
    database: Database,
    stored: StoredDataset | None,
    recipe: Recipe,
    *,
    owner: str | None,
    conventions: Conventions,
    labels: Mapping[str, str],
    editorial: Mapping[str, Editorial],
    reason: Recalculation | None = None,
) -> tuple[CardView, Analysis | None]:
    """La tarjeta de una receta con los datos y el convenio de ahora, y el análisis que presenta.

    El análisis lo necesita la exportación para incluir las explicaciones (RF-EXP-07); una
    tarjeta de gráficos no registra ninguno, ni una de muestreo, que tampoco necesita datos.
    """
    if recipe.module == "muestra":
        card = build_sampling_card(
            recipe, conventions=conventions, editorial=editorial, reason=reason
        )
        return card, None
    convention = conventions.describe()
    if stored is None or owner is None:
        return build_card(
            recipe, None, labels=labels, convention=convention, without_data=True, reason=reason
        ), None
    if recipe.module == "graficos":
        # Las figuras las da el servicio de gráficos, sin registrar nada, como POST /api/v1/charts.
        order = () if recipe.order_variable is None else (recipe.order_variable,)
        return await run_in_threadpool(
            _chart_card,
            recipe,
            stored,
            (*recipe.variables, *order),
            dataset_id=str(stored.id),
            dataset_modified_at=stored.document.modified_at,
            conventions=conventions,
            labels=labels,
            convention=convention,
            editorial=editorial,
            reason=reason,
        ), None
    if recipe.module == "normalidad":
        # Las pruebas las da el servicio de normalidad, sin registrar nada, como POST /api/v1/normality.
        return await run_in_threadpool(
            _normality_card,
            recipe,
            stored,
            recipe.variables,
            dataset_id=str(stored.id),
            dataset_modified_at=stored.document.modified_at,
            conventions=conventions,
            editorial=editorial,
            reason=reason,
        ), None
    names = {column.name for column in stored.document.columns}
    present = [name for name in recipe.variables if name in names]
    absent = tuple(name for name in recipe.variables if name not in names)
    analysis = None
    if present:
        body = _analysis_request(stored, recipe, present, conventions)
        analysis = await register_analysis(request, database, stored, body, owner=owner)
    return build_card(
        recipe, analysis, labels=labels, convention=convention, absent=absent, reason=reason
    ), analysis


def _new_recipe(number: int, form: CardForm, selection: SelectionView) -> Recipe:
    """La receta de lo que la zona D ofrece de lo elegido: medidas, o gráficos con lo que CU-06
    pidió decidir antes de dibujarlos."""
    module: Module = form.module
    assert module in CARD_MODULES
    if module == "normalidad":
        return Recipe(
            number=number,
            module=module,
            variables=selection.selected,
            measures=(),
            tests=selection.chosen_tests,
        )
    if module == "graficos":
        by_variable = selection.line_order == LineOrder.VARIABLE
        return Recipe(
            number=number,
            module=module,
            variables=selection.selected,
            measures=(),
            charts=selection.chosen_charts,
            grouped=selection.grouped,
            line_order=selection.line_order,
            order_variable=selection.order_variable if by_variable else None,
        )
    return Recipe(
        number=number,
        module=module,
        variables=selection.selected,
        measures=selection.chosen_measures,
        percentiles=(
            parse_percentiles(form.percentiles) if _PERCENTILE in selection.chosen_measures else ()
        ),
    )


def _figure_settings(form: FigureForm) -> FigureSettings:
    """Lo ajustado en una figura. Un rótulo vacío vuelve al automático."""
    return FigureSettings(
        variable=form.variable,
        chart=form.chart.value,
        title=form.title.strip() or None,
        x_label=form.x_label.strip() or None,
        y_label=form.y_label.strip() or None,
        group_others=form.group_others and form.chart is ChartKind.PIE,
    )


# ─────────────────────────────── rutas ───────────────────────────────


async def _add_sampling_card(
    request: Request, form: CardForm, conventions: Conventions, recipes: Sequence[Recipe]
) -> HTMLResponse:
    """Añade la tarjeta del formulario del tamaño de muestra (CU-07 pasos 6 y 7), sin datos ni
    sesión (RF-MUE-09). Lo que no se puede calcular se dice en el lienzo y no añade tarjeta."""
    try:
        sampling = sampling_request(form.selection().sampling)
    except SamplingFormError as error:
        return cards_response(request, str(error), error=True)
    recipe = Recipe(
        number=next_card_number(recipes),
        module="muestra",
        variables=(),
        measures=(),
        sampling=sampling,
    )
    try:
        editorial = await _editorial(await database_of(request))
    except ConnectionFailure as error:
        return _unavailable(request, error)
    try:
        card = build_sampling_card(recipe, conventions=conventions, editorial=editorial)
    except ApiError as error:
        # Un resultado que no cabe en doble precisión (Tabla 31), con el motivo del servicio.
        message = error.details[0].message if error.details else error.message
        return cards_response(request, message, error=True)
    except Exception as error:
        identifier = _failed(request, error)
        return cards_response(
            request, t("lienzo_tarjeta_fallida", identificador=identifier), error=True
        )
    return cards_response(request, t("lienzo_tarjeta_anadida", titulo=card.title), cards=(card,))


@router.post("", response_class=HTMLResponse)
async def add_card(request: Request, form: Annotated[CardForm, Form()]) -> HTMLResponse:
    """Añade al lienzo la tarjeta de lo elegido en la zona D (CU-04 pasos 5 a 7, CU-07)."""
    conventions = _conventions(form)
    recipes = _recipes(form.recipes)
    if form.module == "muestra":
        return await _add_sampling_card(request, form, conventions, recipes)
    owner = existing_owner(request)
    if owner is None:
        return cards_response(request, t("lienzo_sin_datos"), error=True)
    try:
        database = await database_of(request)
        stored = await DatasetRepository(database).latest(owner, now=now())
        if stored is None:
            return cards_response(request, t("lienzo_sin_datos"), error=True)
        editorial = await _editorial(database)
        labels = _names(editorial)
        selection = build_selection(
            typed_from_stored(stored), form.module, form.selection(), labels
        )
        if form.module not in CARD_MODULES or not selection.calculable:
            return cards_response(request, t("lienzo_seleccion_incompleta"), error=True)
        if selection.percentile_error is not None:
            return cards_response(request, selection.percentile_error, error=True)
        recipe = _new_recipe(next_card_number(recipes), form, selection)
        try:
            card, _ = await _card(
                request,
                database,
                stored,
                recipe,
                owner=owner,
                conventions=conventions,
                labels=labels,
                editorial=editorial,
            )
        except ConnectionFailure:
            raise
        except Exception as error:
            identifier = _failed(request, error)
            return cards_response(
                request, t("lienzo_tarjeta_fallida", identificador=identifier), error=True
            )
    except ConnectionFailure as error:
        return _unavailable(request, error)
    # CU-06 E1 y decisión 7 del E-28: un gráfico que no se puede generar no añade tarjeta.
    refusal = chart_refusal(card)
    if refusal is not None:
        return cards_response(request, refusal, error=True)
    return cards_response(request, t("lienzo_tarjeta_anadida", titulo=card.title), cards=(card,))


@router.post("/recalcular", response_class=HTMLResponse)
async def recalculate(request: Request, form: Annotated[RecalculationForm, Form()]) -> Response:
    """Vuelve a calcular las tarjetas del lienzo con el convenio y los datos de ahora."""
    conventions = _conventions(form)
    recipes = _recipes(form.recipes)
    if not recipes:
        return Response(status_code=204)
    owner = existing_owner(request)
    cards: list[CardView] = []
    try:
        database = await database_of(request)
        stored = (
            None if owner is None else await DatasetRepository(database).latest(owner, now=now())
        )
        editorial = await _editorial(database)
        labels = _names(editorial)
        for recipe in recipes:
            try:
                card, _ = await _card(
                    request,
                    database,
                    stored,
                    recipe,
                    owner=owner,
                    conventions=conventions,
                    labels=labels,
                    editorial=editorial,
                    reason=form.reason,
                )
            except ConnectionFailure:
                raise
            except Exception as error:
                identifier = _failed(request, error)
                card = build_card(
                    recipe,
                    None,
                    labels=labels,
                    convention=conventions.describe(),
                    failure=t("tarjeta_fallida", identificador=identifier),
                    reason=form.reason,
                )
            cards.append(card)
    except ConnectionFailure as error:
        return _unavailable(request, error)
    changed = sum(card.changed for card in cards)
    _logger.info("tarjetas_recalculadas", motivo=form.reason, tarjetas=len(cards), cambian=changed)
    summary = recalculation_summary(form.reason, changed=changed, total=len(cards))
    return cards_response(request, summary, cards=cards)


@router.post("/cerrar", response_class=HTMLResponse)
async def close_card(request: Request, form: Annotated[CloseForm, Form()]) -> HTMLResponse:
    """Quita una tarjeta del lienzo (Tabla 13): lo hace la pantalla; aquí se anuncia."""
    (recipe,) = _recipes([form.recipe])
    return templates.TemplateResponse(
        request,
        "fragmentos/tarjeta_cerrada.html",
        {"estado": t("lienzo_tarjeta_cerrada", titulo=recipe_title(recipe))},
    )


@router.post("/ajustar", response_class=HTMLResponse)
async def adjust_figure(request: Request, form: Annotated[FigureForm, Form()]) -> HTMLResponse:
    """Aplica a una figura su título y sus ejes (RF-GRA-07) o su «Otros» (CU-06 3b)."""
    conventions = _conventions(form)
    (recipe,) = _recipes([form.recipe])
    key = (form.variable, form.chart.value)
    if recipe.module != "graficos" or key[0] not in recipe.variables or key[1] not in recipe.charts:
        raise _invalid("variable", "figura_no_valida")
    # Sin huella: ajustar una figura no es recalcular, y la tarjeta no se señala como recalculada.
    adjusted = dataclasses.replace(recipe.with_settings(_figure_settings(form)), fingerprint="")
    owner = existing_owner(request)
    try:
        database = await database_of(request)
        stored = (
            None if owner is None else await DatasetRepository(database).latest(owner, now=now())
        )
        editorial = await _editorial(database)
        labels = _names(editorial)
        try:
            card, _ = await _card(
                request,
                database,
                stored,
                adjusted,
                owner=owner,
                conventions=conventions,
                labels=labels,
                editorial=editorial,
            )
        except ConnectionFailure:
            raise
        except Exception as error:
            identifier = _failed(request, error)
            return cards_response(
                request, t("lienzo_tarjeta_fallida", identificador=identifier), error=True
            )
    except ConnectionFailure as error:
        return _unavailable(request, error)
    figure = next((f for f in card.figures if (f.variable, f.chart) == key), None)
    return cards_response(
        request,
        t("lienzo_figura_ajustada", titulo=card.title if figure is None else figure.title),
        cards=(card,),
        focus=None if figure is None else key,
    )


@router.get("/explicacion", response_class=HTMLResponse)
async def explanation(
    request: Request, query: Annotated[ExplanationQuery, Query()]
) -> HTMLResponse:
    """Cómo se obtuvo un resultado de una tarjeta, del análisis registrado (RF-EXP-01)."""
    owner = existing_owner(request)
    view = None
    message = t("explicacion_no_disponible")
    if owner is not None:
        editorial: dict[str, Editorial] = {}
        try:
            database = await database_of(request)
            stored = await AnalysisRepository(database).get(query.analysis_id, owner, now=now())
            # El contenido editorial es el de la base de datos, no el del cálculo (RF-EXP-06).
            editorial = await _editorial(database)
        except ConnectionFailure as error:
            _logger.error(
                "base_de_datos_no_disponible",
                request_id=request_id_of(request),
                **exception_summary(error),
            )
            stored, message = None, t("explicacion_sin_base_de_datos")
        if stored is not None:
            analysis = stored_analysis(stored.snapshot, created_at=stored.document.created_at)
            view = explanation_view(analysis, query.variable, query.result, editorial=editorial)
    return templates.TemplateResponse(
        request,
        "fragmentos/tarjeta_explicacion.html",
        {"explicacion": view, "mensaje": message},
    )


# ─────────────────────────────── la exportación (zona G) ───────────────────────────────


class ExportForm(ConventionForm):
    """Lo que envía la barra de exportación: el lienzo entero, una tarjeta o una figura."""

    model_config = ConfigDict(extra="ignore")

    recipes: list[str] = Field(default_factory=list, alias="receta")
    card: int | None = Field(default=None, alias="tarjeta")
    """El número de la tarjeta que se exporta; sin él, el lienzo entero (Tabla 13, zona G)."""

    figure: str | None = Field(default=None, alias="figura")
    """La figura que se exporta como imagen, en JSON: tarjeta, variable y tipo (RF-OUT-03)."""

    explanations: bool = Field(default=False, alias="incluirExplicaciones")


_FIGURE_KINDS: Final = frozenset({*(kind.value for kind in ChartKind), QQ_CHART})
"""Las figuras que se exportan como imagen: los gráficos de la Tabla 18 y el Q-Q de la normalidad."""


class _FigureChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tarjeta: int = Field(ge=1)
    variable: str = Field(min_length=1)
    tipo: str

    @field_validator("tipo")
    @classmethod
    def _drawn_figure(cls, kind: str) -> str:
        if kind not in _FIGURE_KINDS:
            raise ValueError("no es una figura que se exporte")
        return kind


def _chosen_figure(written: str) -> _FigureChoice:
    try:
        return _FigureChoice.model_validate_json(written)
    except ValidationError:
        raise _invalid("figura", "figura_no_valida") from None


def _export_failure(request: Request, message: str, status: int = 409) -> HTMLResponse:
    """Lo que ve quien pide una exportación que no se puede generar.

    Sin guiones, la barra de exportación envía a una pestaña nueva, así que un fallo no se lleva por
    delante el lienzo: se explica aquí y la pantalla sigue como estaba. Con ellos, ``exportacion.js``
    la pide sin salir de la pantalla y enseña en su aviso el mensaje que esta página señala
    (RF-IUS-05).
    """
    return templates.TemplateResponse(
        request,
        "exportacion_fallida.html",
        {"mensaje": message, "htmx_config": htmx_config()},
        status_code=status,
    )


@router.post("/exportar/{formato}", response_class=Response)
async def export_canvas(
    request: Request, formato: ExportFormat, form: Annotated[ExportForm, Form()]
) -> Response:
    """Exporta el lienzo entero, la tarjeta elegida o la figura elegida (Tabla 13, zona G).

    El documento lo arma el mismo servicio que atiende ``POST /api/v1/exports/{formato}``, con
    las mismas tarjetas que la pantalla tiene pintadas: lo exportado es lo que se está viendo
    (RF-OUT-05).
    """
    conventions = _conventions(form)
    recipes = _recipes(form.recipes)
    chosen = None if form.figure is None else _chosen_figure(form.figure)
    number = form.card if chosen is None else chosen.tarjeta
    if number is not None:
        recipes = [recipe for recipe in recipes if recipe.number == number]
    if not recipes:
        return _export_failure(request, t("exportacion_sin_tarjetas"))
    owner = existing_owner(request)
    # Las tarjetas de muestreo no necesitan datos (RF-MUE-09): un lienzo solo con ellas se exporta
    # sin conjunto de origen.
    with_data = any(recipe.module != "muestra" for recipe in recipes)
    try:
        database = await database_of(request)
        stored = (
            None
            if owner is None or not with_data
            else await DatasetRepository(database).latest(owner, now=now())
        )
        if with_data and (stored is None or owner is None):
            return _export_failure(request, t("exportacion_sin_datos"))
        editorial = await _editorial(database)
        labels = _names(editorial)
        cards: list[CardExport] = []
        samplings: list[SamplingView] = []
        for recipe in recipes:
            view, analysis = await _card(
                request,
                database,
                stored,
                recipe,
                owner=owner,
                conventions=conventions,
                labels=labels,
                editorial=editorial,
            )
            if view.sampling is not None and chosen is None:
                # Con las mismas filas que muestra la tarjeta (RF-OUT-05).
                samplings.append(sampling_export(view.sampling))
                continue
            if chosen is not None:
                figures = tuple(
                    figure
                    for figure in view.figures
                    if (figure.variable, figure.chart) == (chosen.variable, chosen.tipo)
                )
                if not figures:
                    return _export_failure(request, t("exportacion_sin_figura"))
                view = dataclasses.replace(view, figures=figures)
            cards.append(CardExport(view=view, analysis=analysis))
    except ConnectionFailure as error:
        _logger.error(
            "base_de_datos_no_disponible",
            request_id=request_id_of(request),
            **exception_summary(error),
        )
        return _export_failure(request, t("lienzo_sin_base_de_datos"), status=503)
    except Exception as error:
        identifier = _failed(request, error)
        return _export_failure(request, t("exportacion_fallida", identificador=identifier), 500)

    document = ExportDocument(
        generated_at=now(),
        cards=tuple(cards),
        sources=() if stored is None else (source_view(stored),),
        samplings=tuple(samplings),
        convention=conventions.describe(),
        decimals=conventions.options.decimals,
        explanations=form.explanations and formato is ExportFormat.PDF,
        editorial=editorial,
    )
    try:
        return await export_response(request, formato, document)
    except ApiError as error:
        return _export_failure(request, error.message, error.status_code)


def _normality_card(
    recipe: Recipe, stored: StoredDataset, names: Sequence[str], **options: Any
) -> CardView:
    """La tarjeta de normalidad con sus variables leídas: trabajo de CPU, fuera del bucle de eventos
    (RNF-REN-06)."""
    return build_normality_card(recipe, typed_columns(stored, names), **options)


def _chart_card(
    recipe: Recipe, stored: StoredDataset, names: Sequence[str], **options: Any
) -> CardView:
    """La tarjeta de gráficos con sus variables leídas: trabajo de CPU, fuera del bucle de eventos
    (RNF-REN-06)."""
    return build_chart_card(recipe, typed_columns(stored, names), **options)
