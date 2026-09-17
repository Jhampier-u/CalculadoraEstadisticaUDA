"""Selector de variables de la zona D: sus rutas y lo que pintan (E-19, RF-IUS-04, PR-3).

La zona D presenta las variables del conjunto de la sesión agrupadas por escala, y, según el
módulo activo, las medidas o los gráficos que admiten todas las elegidas
(:mod:`app.services.selection`). Lo que no se ofrece queda en una lista aparte, y consultarlo
da el motivo que escribe la matriz de compatibilidad del núcleo.

- **Sin estado en el servidor.** Cada petición lleva lo que está elegido, y la respuesta es la
  zona D con lo que se ofrece para esa selección. Lo que ya no se admite se retira y se anuncia
  en la región de estado de la zona, que no se sustituye.
- **En el cuerpo, no en la dirección.** Lo elegido lleva los nombres de las variables, que son datos
  del usuario: viaja por ``POST``, nunca en la consulta (ASVS 4.0.3 V8.3.1, salvedad S-2 del E-28).
- **Sigue a los datos.** La rejilla lanza el evento ``datos-cambiados`` cuando guarda un cambio,
  y la zona D se vuelve a pintar con lo que tenga elegido, cuando la escritura se detiene.
- **Nombres del catálogo.** Las medidas se llaman como en ``GET /api/v1/catalog``, que el
  administrador puede editar (RF-EXP-06).
- **Calcular** (E-20). Con algo que calcular, la zona D ofrece el botón que añade su tarjeta al
  lienzo: ver :mod:`app.pages.canvas`.
- **Tamaño de muestra** (CU-07). En ese módulo la zona D es el formulario del muestreo
  (:mod:`app.services.sampling_form`), que no lee nada de la sesión ni de la base de datos
  (RF-MUE-09). Cambiar de módulo conserva lo elegido: la selección de variables viaja oculta en el
  formulario del muestreo, y lo escrito en él, en la zona D de los demás módulos.

Leer no crea ni renueva la sesión.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Final

from fastapi import APIRouter, Form, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import ConnectionFailure

from app.api.dependencies import database_of, now, request_id_of
from app.logging_config import exception_summary, get_logger
from app.pages.grid import existing_owner
from app.pages.templating import t, templates
from app.repositories.catalog import load_catalog
from app.repositories.datasets import DatasetRepository
from app.schemas.common import CORE_CHART, ChartKind, EstimationTarget
from app.schemas.sampling import SamplingCalculation
from app.services.datasets import typed_from_stored
from app.services.sampling_form import ConfidenceChoice, SamplingEntry
from app.services.selection import (
    Module,
    SelectionRequest,
    SelectionView,
    build_selection,
    chart_reasons,
    measure_groups,
    measure_reasons,
)
from core.catalog import measure_info
from core.compatibility import CHART_RULES
from core.models import Scale
from core.scales import TypedVariable

__all__ = [
    "SelectionData",
    "router",
    "screen_selection_data",
    "selection_context",
    "selection_data",
]

_logger = get_logger(__name__)

router = APIRouter(prefix="/fragmentos/variables", include_in_schema=False)

_LEGENDS: Final = {
    Scale.METRIC: "variables_metricas",
    Scale.ORDINAL: "variables_ordinales",
    Scale.NOMINAL: "variables_nominales",
}


class SelectionForm(BaseModel):
    """Lo que la zona D tiene elegido, tal como lo envía HTMX en el cuerpo."""

    model_config = ConfigDict(extra="ignore")

    module: Module = Field(alias="modulo")
    variables: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list, alias="medidas")
    percentiles: str = Field(default="", max_length=200)
    charts: list[str] = Field(default_factory=list, alias="graficos")
    grouped: bool = Field(default=False, alias="agruparEnIntervalos")
    line_order: str = Field(default="", alias="criterioOrden", max_length=40)
    order_variable: str = Field(default="", alias="variableOrden")

    # El formulario del tamaño de muestra (CU-07), con los nombres del contrato de la interfaz. Los
    # números llegan como texto: los lee y los valida app.services.sampling_form.
    calculation: SamplingCalculation | None = Field(default=None, alias="calculo")
    parameter: EstimationTarget | None = Field(default=None, alias="parametro")
    confidence: ConfidenceChoice | None = Field(default=None, alias="nivelConfianza")
    other_confidence: str | None = Field(default=None, alias="nivelConfianzaOtro", max_length=100)
    margin_of_error: str | None = Field(default=None, alias="margenError", max_length=100)
    proportion: str | None = Field(default=None, alias="proporcion", max_length=100)
    std_dev: str | None = Field(default=None, alias="desviacionTipica", max_length=100)
    population_size: str | None = Field(default=None, alias="tamanoPoblacion", max_length=100)
    sample_size: str | None = Field(default=None, alias="tamanoMuestra", max_length=100)

    def selection(self) -> SelectionRequest:
        return SelectionRequest(
            variables=tuple(self.variables),
            measures=tuple(self.measures),
            percentiles=self.percentiles,
            charts=tuple(self.charts),
            grouped=self.grouped,
            line_order=self.line_order or None,
            order_variable=self.order_variable or None,
            sampling=SamplingEntry(
                calculation=self.calculation,
                parameter=self.parameter,
                confidence=self.confidence,
                other_confidence=self.other_confidence,
                margin_of_error=self.margin_of_error,
                proportion=self.proportion,
                std_dev=self.std_dev,
                population_size=self.population_size,
                sample_size=self.sample_size,
            ),
        )


class ReasonForm(SelectionForm):
    """Qué se consulta: una medida o un gráfico que la selección no admite."""

    measure: str | None = Field(default=None, alias="medida")
    chart: ChartKind | None = Field(default=None, alias="grafico")


@dataclass(frozen=True, slots=True)
class SelectionData:
    """Lo que la zona D necesita de la sesión: sus variables y los nombres del catálogo."""

    available: bool = True
    typed: list[TypedVariable] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)


def _unavailable(request: Request, error: ConnectionFailure) -> SelectionData:
    _logger.error(
        "base_de_datos_no_disponible", request_id=request_id_of(request), **exception_summary(error)
    )
    return SelectionData(available=False)


async def selection_data(request: Request, *, labels: bool) -> SelectionData:
    """Las variables del conjunto de la sesión y, si hacen falta, los nombres del catálogo."""
    owner = existing_owner(request)
    if owner is None:
        return SelectionData()
    try:
        database = await database_of(request)
        stored = await DatasetRepository(database).latest(owner, now=now())
        names: dict[str, str] = {}
        if labels and stored is not None:
            names = {key: entry.name for key, entry in (await load_catalog(database)).items()}
    except ConnectionFailure as error:
        return _unavailable(request, error)
    return SelectionData(typed=[] if stored is None else typed_from_stored(stored), labels=names)


def screen_selection_data(typed: Sequence[TypedVariable], *, available: bool) -> SelectionData:
    """La zona D de la pantalla recién cargada, con las columnas que ya ha leído la rejilla.

    Sin nada elegido no se ofrece ninguna medida, así que no hacen falta sus nombres.
    """
    if not available:
        return SelectionData(available=False)
    return SelectionData(typed=list(typed))


def _needs_labels(query: SelectionForm) -> bool:
    return query.module == "descriptivos" and bool(query.variables)


def selection_context(
    module: Module, request: SelectionRequest, data: SelectionData
) -> dict[str, Any]:
    """Lo que pintan las plantillas de la zona D."""
    view: SelectionView | None = None
    empty = ""
    if module == "muestra":
        # El formulario del muestreo: sin variables ni datos (RF-MUE-09).
        empty = t("variables_muestra")
        view = build_selection((), module, request, {})
    elif not data.available:
        empty = t("variables_sin_base_de_datos")
    elif not data.typed:
        empty = t("variables_vacio")
    else:
        view = build_selection(data.typed, module, request, data.labels)
    return {
        "modulo": module,
        "ayuda": t(f"modulo_{module}_ayuda"),
        "vacio": empty,
        "seleccion": view,
        "leyendas": {scale: t(key) for scale, key in _LEGENDS.items()},
        "consulta": "grafico" if module == "graficos" else "medida",
        "retiradas": () if view is None else view.withdrawn,
        "conservar": request.kept(module),
    }


@router.post("", response_class=HTMLResponse)
async def variables_fragment(
    request: Request, query: Annotated[SelectionForm, Form()]
) -> HTMLResponse:
    """La zona D para el módulo y la selección. Los resultados del lienzo no se tocan (Tabla 13)."""
    if query.module == "muestra":
        data = SelectionData()  # el muestreo no lee la sesión (RF-MUE-09)
    else:
        data = await selection_data(request, labels=_needs_labels(query))
    context = selection_context(query.module, query.selection(), data)
    return templates.TemplateResponse(request, "fragmentos/variables_respuesta.html", context)


@router.post("/motivo", response_class=HTMLResponse)
async def reason_fragment(request: Request, query: Annotated[ReasonForm, Form()]) -> HTMLResponse:
    """Por qué no se ofrece una medida o un gráfico para la selección (RF-IUS-04, CU-04 5a)."""
    if (query.measure is None) == (query.chart is None):
        raise RequestValidationError(
            [{"type": "missing", "loc": ("body", "medida"), "msg": "", "input": None}]
        )
    if query.measure is not None and query.measure not in measure_groups():
        raise RequestValidationError(
            [{"type": "enum", "loc": ("body", "medida"), "msg": "", "input": None}]
        )
    data = await selection_data(request, labels=query.measure is not None)
    if query.measure is not None:
        label = data.labels.get(query.measure, measure_info(query.measure).label)
        reasons = measure_reasons(data.typed, query.variables, query.measure)
    else:
        assert query.chart is not None
        chart = CORE_CHART[query.chart]
        label = CHART_RULES[chart].name
        reasons = chart_reasons(data.typed, query.variables, chart)
    return templates.TemplateResponse(
        request,
        "fragmentos/variables_motivo.html",
        {"etiqueta": label, "motivos": reasons, "disponible": data.available},
    )
