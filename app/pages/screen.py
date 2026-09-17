"""Pantalla de trabajo: la única página de la aplicación (E-17, Tabla 13, RES-05).

La aplicación se organiza en una sola pantalla con las siete zonas de la Tabla 13, y el flujo
principal ocurre entero en ella, sin navegar a otra página ni recargar (RF-IUS-01): cada
interacción pide a HTMX un fragmento y sustituye solo su parte de la pantalla.

- **Ninguna plantilla calcula**: el resumen del convenio lo escribe el núcleo
  (:meth:`core.models.CalcOptions.describe`), y los controles salen de los esquemas de la
  interfaz de programación, con sus valores y sus valores por defecto (Tabla 17).
- **La rejilla de datos** (zona B, E-18) muestra el conjunto de la sesión: ver
  :mod:`app.pages.grid`. **El selector de variables** (zona D, E-19): ver
  :mod:`app.pages.variables`.
- **Convenios** (zona E, E-19). Cada cambio válido lanza el evento ``convenios-cambiados``,
  que escuchan las tarjetas del lienzo para recalcularse con el convenio nuevo (E-20). La regla
  de intervalos manual necesita lo que la fija; sin ello, el convenio vigente no cambia y el
  panel dice qué falta. El convenio vigente viaja en la zona E, en campos ocultos que solo
  cambian con un convenio válido, y el evento sale cuando ya han cambiado.
- **El lienzo de resultados** (zona F, E-20): ver :mod:`app.pages.canvas`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Any, Final, get_args

from annotated_types import Ge, Le
from fastapi import APIRouter, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.dependencies import account_owner
from app.pages.grid import work_screen_grid
from app.pages.identity import account_context
from app.pages.templating import htmx_config, t, templates
from app.pages.tutorial import TOUR_START, remember_started_tour, tour_context
from app.pages.variables import screen_selection_data, selection_context
from app.schemas.common import (
    RESOURCE_ID_PATTERN,
    CalculationOptions,
    IntervalRule,
    OutlierRule,
    VarianceBase,
)
from app.services.conventions import ConventionError, Conventions, manual_intervals
from app.services.selection import MODULES, Module, SelectionRequest

__all__ = [
    "CONVENTIONS_CHANGED",
    "MODULES",
    "ConventionForm",
    "conventions_in_force",
    "export_formats",
    "image_formats",
    "router",
]

CONVENTIONS_CHANGED: Final = "convenios-cambiados"
"""El evento con el que el panel de convenios avisa de un convenio nuevo y válido (E-19)."""

_OPTION_FIELDS: Final = frozenset(
    {"variance_base", "quantile_type", "interval_rule", "outlier_rule", "decimals"}
)

_DEFAULT_MODULE: Final[Module] = "descriptivos"

_OUTLIER_LABELS: Final = {
    OutlierRule.TUKEY_1_5: "atipicos_tukey_1_5",
    OutlierRule.TUKEY_3: "atipicos_tukey_3",
    OutlierRule.DISABLED: "atipicos_desactivado",
}

_DOCUMENT_FORMATS: Final = ("pdf", "xlsx")
"""Los formatos que exportan el lienzo entero o una tarjeta (Tabla 13, zona G). Las imágenes,
PNG y SVG, son de un solo gráfico (RF-OUT-03), así que sus botones van en cada figura."""

_IMAGE_FORMATS: Final = ("png", "svg")

router = APIRouter(include_in_schema=False)


# ─────────────────────────────── controles ───────────────────────────────


@dataclass(frozen=True, slots=True)
class Choice:
    """Una opción de un control: el valor que se envía, su etiqueta y si está elegida."""

    value: str
    label: str
    checked: bool


@dataclass(frozen=True, slots=True)
class ChoiceGroup:
    """Un grupo de opciones exclusivas, con el nombre del campo de la interfaz de programación."""

    name: str
    legend: str
    choices: tuple[Choice, ...]


def _alias(field: str) -> str:
    alias = CalculationOptions.model_fields[field].alias
    assert alias is not None
    return alias


def export_formats() -> tuple[Choice, ...]:
    """Los botones de la barra de exportación: su formato y su etiqueta (E-23)."""
    return tuple(Choice(formato, t(f"exportar_{formato}"), False) for formato in _DOCUMENT_FORMATS)


def image_formats() -> tuple[Choice, ...]:
    """Los botones de imagen de cada figura: PNG a 300 ppp y SVG (RF-OUT-03)."""
    return tuple(Choice(formato, t(f"exportar_{formato}"), False) for formato in _IMAGE_FORMATS)


def _module_choices(selected: Module) -> tuple[Choice, ...]:
    return tuple(Choice(module, t(f"modulo_{module}"), module == selected) for module in MODULES)


def _convention_groups(options: CalculationOptions) -> tuple[ChoiceGroup, ...]:
    """Los convenios de la Tabla 17, cada uno con sus alternativas y el vigente marcado.

    Los valores y el orden salen del esquema; el convenio por defecto va el primero.
    """
    quantiles = sorted(
        get_args(CalculationOptions.model_fields["quantile_type"].annotation),
        key=lambda kind: kind != CalculationOptions.model_fields["quantile_type"].default,
    )
    return (
        ChoiceGroup(
            _alias("variance_base"),
            t("base_varianza"),
            tuple(
                Choice(base.value, t(f"varianza_{base.value}"), base is options.variance_base)
                for base in VarianceBase
            ),
        ),
        ChoiceGroup(
            _alias("quantile_type"),
            t("tipo_cuartil"),
            tuple(
                Choice(str(kind), t(f"cuartil_{kind}"), kind == options.quantile_type)
                for kind in quantiles
            ),
        ),
        ChoiceGroup(
            _alias("interval_rule"),
            t("regla_intervalos"),
            tuple(
                Choice(rule.value, t(f"intervalos_{rule.value}"), rule is options.interval_rule)
                for rule in IntervalRule
            ),
        ),
        ChoiceGroup(
            _alias("outlier_rule"),
            t("criterio_atipicos"),
            tuple(
                Choice(rule.value, t(_OUTLIER_LABELS[rule]), rule is options.outlier_rule)
                for rule in OutlierRule
            ),
        ),
    )


def _decimal_choices(options: CalculationOptions) -> tuple[Choice, ...]:
    """Los decimales de presentación admitidos por el esquema, con el vigente marcado."""
    metadata = CalculationOptions.model_fields["decimals"].metadata
    lowest = next(item.ge for item in metadata if isinstance(item, Ge))
    highest = next(item.le for item in metadata if isinstance(item, Le))
    assert isinstance(lowest, int) and isinstance(highest, int)
    return tuple(
        Choice(str(value), str(value), value == options.decimals)
        for value in range(lowest, highest + 1)
    )


# ─────────────────────────────── rutas ───────────────────────────────


class ScreenQuery(BaseModel):
    """Lo que puede pedir otra página al abrir la pantalla (E-28).

    Empezar el recorrido (RF-TUT-06), o cargar en el lienzo un análisis guardado de la cuenta,
    tal como se guardó o recalculado con el motor vigente (RF-SES-05, RF-SES-07).
    """

    model_config = ConfigDict(extra="ignore")

    tour: str = Field(default="", alias="recorrido")
    analysis: str = Field(default="", alias="analisis")
    recalculate: str = Field(default="", alias="recalcular")


def _saved_analysis_load(request: Request, query: ScreenQuery) -> dict[str, str] | None:
    """El análisis guardado que el lienzo carga al pintarse, si la pantalla viene de «Mi cuenta».

    La cuenta deja abierto su conjunto y lleva aquí (:func:`app.pages.accounts.open_on_screen`):
    el lienzo lo pide a las mismas rutas que lo recuperan y lo recalculan, que comprueban que el
    análisis es de quien lo pide. Sin cuenta no hay nada guardado que cargar.
    """
    if account_owner(request) is None or re.fullmatch(RESOURCE_ID_PATTERN, query.analysis) is None:
        return None
    action = "recalcular" if query.recalculate == "true" else "abrir"
    return {"ruta": f"/fragmentos/cuenta/{action}", "analisis": query.analysis}


@router.get("/", response_class=HTMLResponse)
async def work_screen(request: Request, query: Annotated[ScreenQuery, Query()]) -> HTMLResponse:
    """La pantalla de trabajo, con los datos de la sesión y los convenios por defecto (Tabla 17).

    Abierta desde otra página con ``?recorrido=empezar``, trae el recorrido empezado (RF-TUT-06);
    desde «Mi cuenta», con ``?analisis=``, carga en el lienzo ese análisis guardado (RF-SES-05).
    """
    options = CalculationOptions()
    grid = await work_screen_grid(request)
    selection = screen_selection_data(grid.typed, available=grid.available)
    tour = await tour_context(request, start=query.tour == TOUR_START)
    context: dict[str, Any] = {
        "htmx_config": htmx_config(),
        "modulos": _module_choices(_DEFAULT_MODULE),
        "convenios": _convention_groups(options),
        "decimales": _decimal_choices(options),
        "resumen_convenio": Conventions(options).describe(),
        "vigente": Conventions(options).fields(),
        "formatos": export_formats(),
        "imagenes": image_formats(),
        "cuenta_carga": _saved_analysis_load(request, query),
        **selection_context(_DEFAULT_MODULE, SelectionRequest(), selection),
        **grid.context,
        **tour,
        **await account_context(request),
    }
    response = templates.TemplateResponse(request, "pantalla.html", context)
    grid.renew_session(response)
    remember_started_tour(response, tour)
    return response


class ConventionForm(BaseModel):
    """Los controles del panel de convenios tal como llegan del formulario.

    Solo se leen como texto y como entero; qué valores admite cada convenio lo decide
    :class:`app.schemas.common.CalculationOptions`, la misma que valida los análisis.
    """

    model_config = ConfigDict(extra="forbid")

    variance_base: str = Field(alias="baseVarianza")
    quantile_type: int = Field(alias="tipoCuartil")
    interval_rule: str = Field(alias="reglaIntervalos")
    outlier_rule: str = Field(alias="criterioAtipicos")
    decimals: int = Field(alias="decimales")
    class_count: str = Field(default="", alias="numeroClases", max_length=40)
    width: str = Field(default="", alias="amplitud", max_length=40)
    lower_bound: str = Field(default="", alias="limiteInferior", max_length=40)


def conventions_in_force(form: ConventionForm, *, location: str) -> Conventions:
    """El convenio de un formulario, validado con los esquemas de la interfaz de programación.

    Raises:
        RequestValidationError: si un convenio no tiene un valor admitido, como en la interfaz.
        ConventionError: si la regla manual no tiene intervalos válidos.
    """
    try:
        options = CalculationOptions.model_validate(
            form.model_dump(by_alias=True, include=set(_OPTION_FIELDS))
        )
    except ValidationError as error:
        errors = [
            {**item, "loc": (location, *item["loc"])} for item in error.errors(include_url=False)
        ]
        raise RequestValidationError(errors) from None
    if options.interval_rule is not IntervalRule.MANUAL:
        return Conventions(options)
    return Conventions(options, manual_intervals(form.class_count, form.width, form.lower_bound))


@router.get("/fragmentos/convenio", response_class=HTMLResponse)
async def convention_fragment(
    request: Request, form: Annotated[ConventionForm, Query()]
) -> HTMLResponse:
    """El resumen del convenio elegido, escrito por el núcleo (RF-IUS-03).

    Un convenio válido pasa a ser el vigente y lanza :data:`CONVENTIONS_CHANGED` cuando la
    pantalla ya lo tiene (RF-CAL-04, CU-04 6a). La regla manual sin intervalos válidos no cambia
    el convenio vigente: el resumen se queda como estaba y el panel dice qué falta.
    """
    try:
        conventions = conventions_in_force(form, location="query")
    except ConventionError as error:
        return templates.TemplateResponse(
            request,
            "fragmentos/convenio.html",
            {"resumen_convenio": "", "aviso": str(error), "vigente": None},
            headers={"HX-Reswap": "none"},
        )
    return templates.TemplateResponse(
        request,
        "fragmentos/convenio.html",
        {"resumen_convenio": conventions.describe(), "aviso": "", "vigente": conventions.fields()},
        headers={"HX-Trigger-After-Settle": CONVENTIONS_CHANGED},
    )
