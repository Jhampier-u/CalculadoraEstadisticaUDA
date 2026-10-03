"""Lienzo de resultados de la zona F: cada análisis, en su tarjeta (E-20), y sus gráficos (E-21).

Tabla 13 (zona F), RF-CAL-02, RF-CAL-05, RF-CAL-09, RNF-FIA-03 y los casos de uso CU-04 y CU-06.

- **Una tarjeta por selección.** Lo que se pide en la zona D se calcula como un análisis de la
  interfaz de programación, registrado en la sesión con su convenio y la versión del motor
  (CU-04), y la tarjeta lo presenta: la tabla de medidas de cada variable o sus tablas de
  frecuencias, con el convenio aplicado y los valores válidos y omitidos.
- **Los gráficos no se construyen aquí.** Cada figura de una tarjeta de gráficos es la que da el
  servicio de ``POST /api/v1/charts`` para lo mismo (RF-GRA-06): la pantalla la dibuja tal cual,
  y de ella salen también las imágenes. Lo que se ajusta en la tarjeta, el título, los ejes y
  «Otros», se pide a ese servicio, que lo escribe en la especificación (RF-GRA-07, CU-06 3b).
- **La tarjeta no redondea.** Cada valor es el texto que presenta la interfaz de programación
  (``valorPresentado``), el mismo que llevarán las exportaciones (RF-OUT-05). Lo único que se
  presenta aquí, la marca de clase, pasa por la misma función
  (:func:`app.services.presentation.present_number`).
- **Nada se pierde en silencio.** Una medida que no se puede calcular, que la escala no admite o
  que ha fallado dice por qué, en su fila (RNF-FIA-03); una variable que ya no está en los datos
  se dice en la tarjeta (RF-TIP-04).
- **La receta viaja con la tarjeta.** Lo que se pidió va en la propia tarjeta, en la pantalla, y
  vuelve con cada petición del lienzo: el servidor no guarda el lienzo. Cuando cambian el
  convenio o los datos, la tarjeta se vuelve a calcular con su receta (CU-04 6a), y la huella de
  sus resultados dice si el recálculo la ha cambiado, para señalarlo.
- **El panel «¿Cómo se calculó?»** (E-22, CU-08) reúne lo que el núcleo ya explicó: la fórmula en
  notación matemática, el convenio, la sustitución, la posición de las medidas que ordenan
  (RF-EXP-04) y el resultado. El nombre, la definición y la referencia son los del catálogo de la
  base de datos, que el administrador edita sin tocar el código (RF-EXP-06).
- **El tamaño de muestra** (CU-07) no necesita datos (RF-MUE-09): su tarjeta presenta lo que da
  el servicio de ``POST /api/v1/sample-size`` para la petición que guarda su receta, con los
  decimales del convenio salvo la z, que lleva seis, como la Tabla 40 (RF-MUE-04).
- **La prueba de normalidad** (Anexo A.8, ERS v1.8) presenta lo que da el servicio de
  ``POST /api/v1/normality`` para las variables y las pruebas de su receta, sin registrar nada, y
  dibuja el gráfico Q-Q de cada variable con los puntos y la recta que dio el núcleo.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal, get_args

from markupsafe import Markup
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from app.errors import ApiError, validation_message
from app.resources import text
from app.schemas.analyses import (
    Analysis,
    BoxPlotResult,
    FrequencyMode,
    FrequencyTableResult,
    MeasureComputed,
    MeasureFailed,
    MeasureNotAdmitted,
    MeasureNotComputable,
    OrdinalBoxPlotResult,
    VariableAnalysis,
)
from app.schemas.charts import Chart, ChartRequest, LineOrder, LineSeriesData
from app.schemas.common import (
    RESOURCE_ID_PATTERN,
    ChartKind,
    EstimationTarget,
    ExplanationBlock,
    MeasurementScale,
    OrdinalQuantileBlock,
    QuantileInterpolationBlock,
)
from app.schemas.normality import (
    NormalityRequest,
    NormalityTestName,
    NormalityTestResult,
    QQPlotData,
)
from app.schemas.sampling import MarginOfErrorResult, SampleSizeRequest, SampleSizeResult
from app.services.catalog import Editorial
from app.services.charts import (
    MARKERS_UP_TO,
    QQChart,
    chart_id,
    chart_response,
    frequency_listing,
    qq_chart,
)
from app.services.conventions import Conventions
from app.services.formulas import formula_mathml
from app.services.normality import normality_id, normality_response
from app.services.presentation import present_number
from app.services.sampling import sampling_result
from app.services.selection import measure_groups
from core.catalog import measure_info
from core.compatibility import PIE_CATEGORY_LIMIT, check_normality
from core.explain import format_number
from core.models import Scale
from core.sampling import DEFAULT_PROPORTION
from core.scales import TypedVariable, category_text
from core.version import ENGINE_VERSION

__all__ = [
    "CARD_MODULES",
    "LABEL_MAX_LENGTH",
    "QQ_CHART",
    "SERIES_ROWS_SHOWN",
    "Z_DECIMALS",
    "CanvasError",
    "CardModule",
    "CardView",
    "Editorial",
    "ExplainedResult",
    "ExplanationView",
    "FigureSettings",
    "FigureView",
    "FrequencyRowView",
    "FrequencyTableView",
    "MeasureRow",
    "NormalityBlock",
    "NormalityRow",
    "OrderingView",
    "Recalculation",
    "Recipe",
    "ResultState",
    "SamplingBlock",
    "SamplingRow",
    "SeriesTableView",
    "VariableBlock",
    "build_card",
    "build_chart_card",
    "build_normality_card",
    "build_sampling_card",
    "card_from_analysis",
    "card_title",
    "chart_refusal",
    "explanation_view",
    "next_card_number",
    "parse_recipe",
    "recalculation_summary",
    "recipe_title",
    "sampling_block",
    "sampling_title",
]

LABEL_MAX_LENGTH: Final = 200
"""Largo máximo de un título o de una etiqueta de eje ajustados en una tarjeta."""

CardModule = Literal["descriptivos", "frecuencias", "graficos", "normalidad", "muestra"]
CARD_MODULES: Final[tuple[CardModule, ...]] = get_args(CardModule)
"""Los módulos que añaden tarjetas: descriptivos y frecuencias (E-20), gráficos (E-21), la prueba
de normalidad (ERS v1.8) y el tamaño de muestra (CU-07)."""

QQ_CHART: Final = "qq"
"""El tipo de la figura Q-Q de una tarjeta de normalidad. No es un gráfico de la Tabla 18: no lo da
el servicio de gráficos, sino la prueba, y sus rótulos no se ajustan."""

Recalculation = Literal["convenios", "datos"]
"""Por qué se recalculan las tarjetas: un convenio nuevo (CU-04 6a) o datos nuevos (RF-TIP-04)."""

ResultState = Literal["calculada", "no_calculable", "no_admitida", "fallida"]

_SEPARATOR: Final = "; "
"""Entre los valores de un resultado con varios, como las modas empatadas (RF-CAL-07)."""


class CanvasError(ValueError):
    """Una receta de tarjeta que no se puede leer."""


_NO_EDITORIAL: Final[Mapping[str, Editorial]] = MappingProxyType({})
"""Sin catálogo editado: la explicación usa los textos con los que se calculó."""


# ─────────────────────────────── la receta ───────────────────────────────


_Label = Annotated[str, StringConstraints(min_length=1, max_length=LABEL_MAX_LENGTH)]


class _FigureFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    variable: Annotated[str, StringConstraints(min_length=1)]
    tipo: ChartKind
    titulo: _Label | None
    etiquetaEjeX: _Label | None  # noqa: N815 — el nombre publicado de ``ChartRequest``
    etiquetaEjeY: _Label | None  # noqa: N815
    agruparOtros: bool  # noqa: N815


class _RecipeFields(BaseModel):
    """La receta tal como viaja en la pantalla, en JSON y con los nombres en español."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)

    tarjeta: int = Field(ge=1)
    modulo: CardModule
    variables: list[Annotated[str, StringConstraints(min_length=1)]] = Field(default_factory=list)
    medidas: list[str] = Field(default_factory=list)
    percentiles: list[Annotated[float, Field(ge=0, le=100)]] = Field(default_factory=list)
    graficos: list[ChartKind] = Field(default_factory=list)
    agruparEnIntervalos: bool = False  # noqa: N815
    criterioOrden: LineOrder | None = None  # noqa: N815
    variableOrden: Annotated[str, StringConstraints(min_length=1)] | None = None  # noqa: N815
    figuras: list[_FigureFields] = Field(default_factory=list)
    muestra: SampleSizeRequest | None = None
    """La petición de ``POST /api/v1/sample-size`` de una tarjeta de muestreo (CU-07)."""

    pruebas: list[NormalityTestName] = Field(default_factory=list)
    """Las pruebas de ``POST /api/v1/normality`` de una tarjeta de normalidad (ERS v1.8)."""

    huella: Annotated[str, StringConstraints(pattern=r"^(?:[0-9a-f]{64})?$")]
    analisis: Annotated[str, StringConstraints(pattern=RESOURCE_ID_PATTERN)] | None

    @field_validator("medidas")
    @classmethod
    def _offered_by_the_selector(cls, measures: list[str]) -> list[str]:
        offered = measure_groups()
        if any(key not in offered for key in measures):
            raise ValueError("una medida de la receta no es del selector de variables")
        return measures

    @field_validator("percentiles", mode="before")
    @classmethod
    def _orders_as_numbers(cls, orders: object) -> object:
        # En JSON, 25 y 25.0 son el mismo número; el modo estricto solo acepta el segundo.
        if isinstance(orders, list):
            return [float(order) if isinstance(order, int) else order for order in orders]
        return orders

    @model_validator(mode="after")
    def _what_the_module_draws(self) -> _RecipeFields:
        if self.modulo == "muestra":
            # Sin datos (RF-MUE-09): solo la petición, y nada de lo que se calcula sobre variables.
            about_data = (
                self.variables,
                self.medidas,
                self.percentiles,
                self.graficos,
                self.figuras,
                self.agruparEnIntervalos,
                self.criterioOrden,
                self.variableOrden,
                self.analisis,
                self.pruebas,
            )
            if self.muestra is None or any(about_data):
                raise ValueError("una tarjeta de muestreo lleva su petición y nada más")
            return self
        if self.muestra is not None:
            raise ValueError("solo una tarjeta de muestreo lleva una petición de muestreo")
        if not self.variables:
            raise ValueError("una tarjeta de datos necesita al menos una variable")
        if self.modulo == "normalidad":
            about_analyses = (
                self.medidas,
                self.percentiles,
                self.graficos,
                self.figuras,
                self.agruparEnIntervalos,
                self.criterioOrden,
                self.variableOrden,
                self.analisis,
            )
            if not self.pruebas or any(about_analyses):
                raise ValueError("una tarjeta de normalidad lleva sus variables y sus pruebas")
            if len(set(self.pruebas)) != len(self.pruebas):
                raise ValueError("una tarjeta de normalidad no repite ninguna prueba")
            return self
        if self.pruebas:
            raise ValueError("solo una tarjeta de normalidad lleva pruebas de normalidad")
        charts = self.modulo == "graficos"
        if charts != bool(self.graficos) or charts == bool(self.medidas):
            raise ValueError(
                "una tarjeta de gráficos dibuja gráficos, y las demás calculan medidas"
            )
        if any(
            figure.tipo not in self.graficos or figure.variable not in self.variables
            for figure in self.figuras
        ):
            raise ValueError("una figura de la receta no es de sus variables y sus gráficos")
        return self


@dataclass(frozen=True, slots=True)
class FigureSettings:
    """Lo ajustado en una figura de su tarjeta: rótulos (RF-GRA-07) y «Otros» (CU-06 3b)."""

    variable: str
    chart: str
    title: str | None = None
    x_label: str | None = None
    y_label: str | None = None
    group_others: bool = False

    @property
    def is_default(self) -> bool:
        return not self.labelled and not self.group_others

    @property
    def labelled(self) -> bool:
        """Si tiene algún rótulo propio."""
        return (self.title, self.x_label, self.y_label) != (None, None, None)

    def without_labels(self) -> FigureSettings:
        return dataclasses.replace(self, title=None, x_label=None, y_label=None)

    def beyond(self, title: str, x_label: str, y_label: str) -> FigureSettings:
        """Solo los rótulos que no son los automáticos: lo que no se cambió sigue siéndolo."""
        return dataclasses.replace(
            self,
            title=None if self.title == title else self.title,
            x_label=None if self.x_label == x_label else self.x_label,
            y_label=None if self.y_label == y_label else self.y_label,
        )


@dataclass(frozen=True, slots=True)
class Recipe:
    """Lo que pidió una tarjeta, con lo necesario para recalcularla y saber si ha cambiado."""

    number: int
    """Su número en el lienzo, desde 1: no se reutiliza mientras la tarjeta esté en él."""

    module: CardModule
    variables: tuple[str, ...]
    measures: tuple[str, ...]
    percentiles: tuple[float, ...] = ()
    charts: tuple[str, ...] = ()
    """Los gráficos de cada variable, en una tarjeta de gráficos (E-21)."""

    grouped: bool = False
    """Si se aceptó agrupar en intervalos las variables métricas de barras y pastel (CU-06 2a)."""

    line_order: str | None = None
    """Qué ordena el eje del gráfico de líneas (CU-06 3a)."""

    order_variable: str | None = None
    figures: tuple[FigureSettings, ...] = ()
    """Lo ajustado en sus figuras; las que no se han ajustado no figuran."""

    fingerprint: str = ""
    """La huella SHA-256 de sus resultados; vacía si aún no se ha calculado."""

    analysis_id: str | None = None
    """El análisis registrado que presenta; ``None`` si no hay ninguno."""

    sampling: SampleSizeRequest | None = None
    """Lo que se pidió en una tarjeta de muestreo, como en ``POST /api/v1/sample-size`` (CU-07)."""

    tests: tuple[str, ...] = ()
    """Las pruebas de una tarjeta de normalidad, en el orden en que se presentan (ERS v1.8)."""

    def settings_for(self, variable: str, chart: str) -> FigureSettings:
        """Lo ajustado en una figura, o lo de siempre si no se ha ajustado."""
        return next(
            (s for s in self.figures if (s.variable, s.chart) == (variable, chart)),
            FigureSettings(variable, chart),
        )

    def with_settings(self, settings: FigureSettings) -> Recipe:
        """La receta con los ajustes de una figura en el lugar de los que tuviera.

        Los de siempre no se guardan: una figura sin nada ajustado no figura en la receta.
        """
        key = (settings.variable, settings.chart)
        kept = () if settings.is_default else (settings,)
        figures: list[FigureSettings] = []
        for current in self.figures:
            figures.extend(kept if (current.variable, current.chart) == key else (current,))
        if all((current.variable, current.chart) != key for current in self.figures):
            figures.extend(kept)
        return dataclasses.replace(self, figures=tuple(figures))

    def to_json(self) -> str:
        return json.dumps(
            {
                "tarjeta": self.number,
                "modulo": self.module,
                "variables": list(self.variables),
                "medidas": list(self.measures),
                "percentiles": list(self.percentiles),
                "graficos": list(self.charts),
                "agruparEnIntervalos": self.grouped,
                "criterioOrden": self.line_order,
                "variableOrden": self.order_variable,
                "figuras": [
                    {
                        "variable": s.variable,
                        "tipo": s.chart,
                        "titulo": s.title,
                        "etiquetaEjeX": s.x_label,
                        "etiquetaEjeY": s.y_label,
                        "agruparOtros": s.group_others,
                    }
                    for s in self.figures
                ],
                "huella": self.fingerprint,
                "analisis": self.analysis_id,
                # Solo en las de muestreo: las recetas de las demás tarjetas se escriben como antes.
                **self._sampling_fields(),
                # Y las pruebas, solo en las de normalidad.
                **self._normality_fields(),
            },
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

    def _sampling_fields(self) -> dict[str, Any]:
        if self.sampling is None:
            return {}
        return {"muestra": self.sampling.model_dump(mode="json", exclude_none=True)}

    def _normality_fields(self) -> dict[str, Any]:
        if self.module != "normalidad":
            return {}
        return {"pruebas": list(self.tests)}


def parse_recipe(written: str) -> Recipe:
    """La receta de una tarjeta, leída de la pantalla.

    Raises:
        CanvasError: si no es una receta válida.
    """
    try:
        fields = _RecipeFields.model_validate_json(written)
    except ValidationError as error:
        raise CanvasError(str(error)) from None
    return Recipe(
        number=fields.tarjeta,
        module=fields.modulo,
        variables=tuple(fields.variables),
        measures=tuple(fields.medidas),
        percentiles=tuple(fields.percentiles),
        charts=tuple(chart.value for chart in fields.graficos),
        grouped=fields.agruparEnIntervalos,
        line_order=None if fields.criterioOrden is None else fields.criterioOrden.value,
        order_variable=fields.variableOrden,
        figures=tuple(
            FigureSettings(
                variable=figure.variable,
                chart=figure.tipo.value,
                title=figure.titulo,
                x_label=figure.etiquetaEjeX,
                y_label=figure.etiquetaEjeY,
                group_others=figure.agruparOtros,
            )
            for figure in fields.figuras
        ),
        fingerprint=fields.huella,
        analysis_id=fields.analisis,
        sampling=fields.muestra,
        tests=tuple(fields.pruebas),
    )


def next_card_number(recipes: Sequence[Recipe]) -> int:
    """El número de una tarjeta nueva: el siguiente al mayor de las que hay en el lienzo."""
    return max((recipe.number for recipe in recipes), default=0) + 1


def card_title(module: CardModule, variables: Sequence[str]) -> str:
    return text(
        "pantalla",
        "tarjeta_titulo",
        modulo=text("pantalla", f"modulo_{module}"),
        variables=", ".join(variables),
    )


def recipe_title(recipe: Recipe) -> str:
    """El título de la tarjeta de una receta: el de su módulo y sus variables, o el de su caso de
    muestreo (Tabla 19)."""
    if recipe.sampling is None:
        return card_title(recipe.module, recipe.variables)
    return sampling_title(sampling_result(recipe.sampling))


def recalculation_summary(reason: Recalculation, *, changed: int, total: int) -> str:
    """Lo que anuncia el lienzo tras recalcular sus tarjetas."""
    return text("pantalla", f"lienzo_recalculadas_{reason}", cambian=changed, total=total)


# ─────────────────────────────── la tarjeta ───────────────────────────────


@dataclass(frozen=True, slots=True)
class MeasureRow:
    """Una fila de la tabla de medidas de una variable."""

    key: str
    order: float | None
    label: str
    state: ResultState
    value: str | None
    """El valor presentado, en las calculadas."""

    reason: str | None
    """Por qué no hay valor, en las demás."""

    warnings: tuple[str, ...]
    result_index: int
    """Su posición en los resultados de la variable, para pedir su explicación."""

    explained: bool

    @property
    def order_text(self) -> str | None:
        return None if self.order is None else category_text(self.order)


@dataclass(frozen=True, slots=True)
class FrequencyRowView:
    label: str
    midpoint: str | None
    absolute: int
    relative: str
    cumulative_absolute: int
    cumulative_relative: str


@dataclass(frozen=True, slots=True)
class FrequencyTableView:
    """La tabla de frecuencias de una variable (RF-FRE-01 a RF-FRE-07)."""

    label: str
    by_interval: bool
    heading: str
    """El título de la primera columna, que dice qué son las filas (RF-FRE-01): «Intervalo» en una
    tabla por intervalos, «Valor» en una métrica discreta tabulada por valores y «Categoría» en una
    variable categórica."""

    rows: tuple[FrequencyRowView, ...]
    total_absolute: int
    total_relative: str
    missing: int
    """Los valores omitidos de la variable: con el total, los recuentos de la Tabla 16."""

    rounding_note: str | None
    closure_note: str | None
    """Cómo se cierran los intervalos, dicho junto a la tabla (RF-FRE-05, decisión 14 del E-28);
    ``None`` en una tabla por valores, que no tiene intervalos."""

    warnings: tuple[str, ...]
    result_index: int
    explained: bool = True


@dataclass(frozen=True, slots=True)
class ExplainedResult:
    """Un resultado que tiene explicación: su posición y cómo se nombra."""

    result_index: int
    label: str


@dataclass(frozen=True, slots=True)
class VariableBlock:
    """Los resultados de una variable en la tarjeta."""

    name: str
    scale: MeasurementScale
    valid_n: int
    missing_n: int
    position: int
    """Su posición en el análisis, para pedir la explicación de sus resultados."""

    measures: tuple[MeasureRow, ...] = ()
    tables: tuple[FrequencyTableView, ...] = ()

    @property
    def explained(self) -> tuple[ExplainedResult, ...]:
        rows = [
            ExplainedResult(row.result_index, row.label) for row in self.measures if row.explained
        ]
        tables = [ExplainedResult(table.result_index, table.label) for table in self.tables]
        return tuple(sorted(rows + tables, key=lambda result: result.result_index))


@dataclass(frozen=True, slots=True)
class CardView:
    """Lo que muestra una tarjeta del lienzo."""

    recipe: Recipe
    title: str
    convention: str
    engine_version: str | None
    blocks: tuple[VariableBlock, ...] = ()
    figures: tuple[FigureView, ...] = ()
    """Los gráficos de una tarjeta de gráficos: los de cada variable, en el orden de la receta."""

    absent: tuple[str, ...] = ()
    """Las variables de la receta que ya no están en los datos."""

    without_data: bool = False
    failure: str | None = None
    changed: bool = False
    reason: Recalculation | None = None
    sampling: SamplingBlock | None = None
    """El resultado de una tarjeta de muestreo (CU-07)."""

    normality: tuple[NormalityBlock, ...] = ()
    """Las pruebas de cada variable de una tarjeta de normalidad (ERS v1.8)."""

    identifier: str | None = None
    """El identificador de lo que presenta una tarjeta que no registra un análisis ni dibuja gráficos
    del servicio de gráficos: el de su prueba de normalidad (RF-OUT-04)."""

    @property
    def notice(self) -> str | None:
        """La señal de una tarjeta que un recálculo ha cambiado (CU-04 6a).

        Una tarjeta que no se ha podido recalcular no lo está: lo dice su fallo.
        """
        if not self.changed or self.reason is None or self.failure is not None:
            return None
        return text("pantalla", f"tarjeta_recalculada_{self.reason}")


def _label(key: str, order: float | None, labels: Mapping[str, str]) -> str:
    label = labels.get(key, measure_info(key).label)
    if order is None:
        return label
    return text("pantalla", "medida_con_orden", etiqueta=label, orden=category_text(order))


def _value(presented: str | list[str]) -> str:
    if isinstance(presented, str):
        return presented
    return _SEPARATOR.join(presented) if presented else text("pantalla", "sin_moda")


def _measure_row(item: object, index: int, labels: Mapping[str, str]) -> MeasureRow | None:
    if isinstance(item, MeasureComputed):
        return MeasureRow(
            key=item.key,
            order=item.order,
            label=_label(item.key, item.order, labels),
            state="calculada",
            value=_value(item.presented),
            reason=None,
            warnings=tuple(item.warnings),
            result_index=index,
            explained=True,
        )
    if isinstance(item, MeasureNotComputable):
        state: ResultState = "no_calculable"
        warnings = tuple(item.warnings)
    elif isinstance(item, MeasureNotAdmitted):
        state, warnings = "no_admitida", ()
    elif isinstance(item, MeasureFailed):
        state, warnings = "fallida", ()
    else:
        return None
    return MeasureRow(
        key=item.key,
        order=item.order,
        label=_label(item.key, item.order, labels),
        state=state,
        value=None,
        reason=item.reason,
        warnings=warnings,
        result_index=index,
        explained=state == "no_calculable",
    )


def _frequency_table(
    table: FrequencyTableResult,
    index: int,
    decimals: int,
    labels: Mapping[str, str],
    *,
    metric: bool,
) -> FrequencyTableView:
    """La vista de una tabla; ``metric``, si su variable es métrica, decide el título de sus filas."""
    by_interval = table.mode is FrequencyMode.BY_INTERVAL
    if by_interval:
        heading = "frecuencias_intervalo"
    else:
        heading = "frecuencias_valor" if metric else "frecuencias_categoria"
    return FrequencyTableView(
        label=_label(table.key, None, labels),
        by_interval=by_interval,
        heading=text("pantalla", heading),
        rows=tuple(
            FrequencyRowView(
                label=row.label,
                midpoint=None if row.midpoint is None else present_number(row.midpoint, decimals),
                absolute=row.absolute,
                relative=row.relative_presented,
                cumulative_absolute=row.cumulative_absolute,
                cumulative_relative=row.cumulative_relative_presented,
            )
            for row in table.classes
        ),
        total_absolute=table.valid_n,
        total_relative=table.total_relative_presented,
        missing=table.missing_n,
        rounding_note=table.rounding_note,
        closure_note=text("pantalla", "frecuencias_cierre") if by_interval else None,
        # La nota de redondeo también llega como advertencia: se dice una vez, bajo la tabla.
        warnings=tuple(warning for warning in table.warnings if warning != table.rounding_note),
        result_index=index,
    )


def _counted(many: str, one: str, count: int) -> str:
    """«5 clases», «1 clase»: un recuento con su nombre en singular o en plural."""
    return text("pantalla", one) if count == 1 else text("pantalla", many, n=count)


def _table_result(table: FrequencyTableResult) -> str:
    """Lo que resulta de una tabla de frecuencias, para el «Resultado» de su explicación (RF-EXP-02).

    Por intervalos, el número de clases, su amplitud, dónde empiezan y los casos, con la frecuencia
    de cada clase; por valores, las clases y los casos con sus frecuencias. Con más de 20 clases se
    enumeran las 20 primeras y se dice cuántas más hay (RF-EXP-03).
    """
    classes = _counted("explicacion_clases", "explicacion_una_clase", len(table.classes))
    cases = _counted("explicacion_casos", "explicacion_un_caso", table.valid_n)
    frequencies = frequency_listing(
        [row.label for row in table.classes], [row.absolute for row in table.classes]
    )
    if table.class_width is not None and table.lower_bound is not None:
        return text(
            "pantalla",
            "explicacion_resultado_intervalos",
            clases=classes,
            amplitud=format_number(table.class_width),
            desde=format_number(table.lower_bound),
            casos=cases,
            frecuencias=frequencies,
        )
    return text(
        "pantalla",
        "explicacion_resultado_valores",
        clases=classes,
        casos=cases,
        frecuencias=frequencies,
    )


def _box_result(rows: Sequence[tuple[str, str]]) -> str:
    """Lo que resulta de un diagrama de caja: lo que dibuja, con sus valores presentados."""
    elements = "; ".join(
        text("pantalla", "explicacion_elemento", nombre=name, valor=value) for name, value in rows
    )
    return text("pantalla", "explicacion_resultado_caja", elementos=elements)


def _block(
    variable: VariableAnalysis, position: int, decimals: int, labels: Mapping[str, str]
) -> VariableBlock:
    measures: list[MeasureRow] = []
    tables: list[FrequencyTableView] = []
    metric = variable.scale is MeasurementScale.METRIC
    for index, item in enumerate(variable.results):
        if isinstance(item, FrequencyTableResult):
            tables.append(_frequency_table(item, index, decimals, labels, metric=metric))
        elif (row := _measure_row(item, index, labels)) is not None:
            measures.append(row)
    return VariableBlock(
        name=variable.name,
        scale=variable.scale,
        valid_n=variable.valid_n,
        missing_n=variable.missing_n,
        position=position,
        measures=tuple(measures),
        tables=tuple(tables),
    )


def _stable(variable: VariableAnalysis) -> dict[str, Any]:
    """Los resultados de una variable sin lo que cambia en cada petición aunque no cambie nada.

    Una medida fallida lleva el identificador de la petición en su motivo.
    """
    data: dict[str, Any] = variable.model_dump(mode="json", by_alias=True)
    for written, item in zip(data["resultados"], variable.results, strict=True):
        if isinstance(item, MeasureFailed):
            written.pop("motivo")
    return data


def _digest(content: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fingerprint(
    analysis: Analysis | None, absent: Sequence[str], without_data: bool, failed: bool
) -> str:
    return _digest(
        {
            "variables": None if analysis is None else [_stable(v) for v in analysis.variables],
            "ausentes": list(absent),
            "sinDatos": without_data,
            "fallo": failed,
        }
    )


def build_card(
    recipe: Recipe,
    analysis: Analysis | None,
    *,
    labels: Mapping[str, str],
    convention: str,
    absent: Sequence[str] = (),
    without_data: bool = False,
    failure: str | None = None,
    reason: Recalculation | None = None,
) -> CardView:
    """La tarjeta de una receta con lo que ha dado su análisis.

    Args:
        recipe: lo que pidió la tarjeta, con la huella de lo que mostraba si ya se había
            calculado.
        analysis: el análisis de las variables de la receta que siguen en los datos; ``None``
            si no queda ninguna, si no hay datos o si la tarjeta no se ha podido calcular.
        labels: el nombre de cada medida en el catálogo; lo que falte se nombra como en el
            núcleo.
        convention: el convenio vigente, como lo resume la zona E.
        absent: las variables de la receta que ya no están en los datos.
        without_data: si ya no hay ningún conjunto de datos.
        failure: por qué no se ha podido calcular la tarjeta, si ha fallado entera.
        reason: por qué se recalcula, si se recalcula.
    """
    fingerprint = _fingerprint(analysis, absent, without_data, failure is not None)
    blocks: tuple[VariableBlock, ...] = ()
    if analysis is not None:
        decimals = analysis.options.decimals
        blocks = tuple(
            _block(variable, position, decimals, labels)
            for position, variable in enumerate(analysis.variables)
        )
    return CardView(
        recipe=dataclasses.replace(
            recipe,
            fingerprint=fingerprint,
            analysis_id=None if analysis is None else analysis.id,
        ),
        title=card_title(recipe.module, recipe.variables),
        convention=convention,
        engine_version=None if analysis is None else analysis.engine_version,
        blocks=blocks,
        absent=tuple(absent),
        without_data=without_data,
        failure=failure,
        changed=bool(recipe.fingerprint) and recipe.fingerprint != fingerprint,
        reason=reason,
    )


def card_from_analysis(
    analysis: Analysis,
    *,
    number: int,
    labels: Mapping[str, str],
    convention: str | None = None,
) -> CardView:
    """La tarjeta de un análisis registrado, sin pasar por la pantalla (E-23).

    La usa la exportación de la interfaz de programación, que cita análisis por su
    identificador en lugar de llevar recetas: así lo que se exporta se presenta exactamente
    igual que en el lienzo (RF-OUT-05).
    """
    keys = tuple(
        dict.fromkeys(result.key for variable in analysis.variables for result in variable.results)
    )
    module: CardModule = "frecuencias" if set(keys) <= {"tabla_frecuencias"} else "descriptivos"
    recipe = Recipe(
        number=number,
        module=module,
        variables=tuple(variable.name for variable in analysis.variables),
        measures=keys,
    )
    return build_card(
        recipe,
        analysis,
        labels=labels,
        convention=analysis.convention if convention is None else convention,
    )


# ─────────────────────────────── la explicación ───────────────────────────────


@dataclass(frozen=True, slots=True)
class OrderingView:
    """Lo que el panel muestra aparte en las medidas basadas en la ordenación (RF-EXP-04).

    Filas de nombre y valor ya escritas, con los números como en la sustitución.
    """

    title: str
    rows: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class ExplanationView:
    """El panel «¿Cómo se calculó?» de un resultado (CU-08, RF-EXP-02).

    Nombre, definición y referencia son los del catálogo editable; fórmula, convenio,
    sustitución, ordenación, resultado y alternativa, los del cálculo tal como se registró.
    """

    name: str
    definition: str
    formula_latex: str
    formula_mathml: Markup | None
    """La fórmula en notación matemática; ``None`` si no se ha podido representar."""

    convention: str
    substitution: str
    ordering: OrderingView | None
    result: str | None
    alternative: str | None
    reference: str


def explanation_view(
    analysis: Analysis,
    variable: int,
    result: int,
    *,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
) -> ExplanationView | None:
    """La explicación de un resultado de un análisis registrado, si lo hay y tiene explicación."""
    if not 0 <= variable < len(analysis.variables):
        return None
    results = analysis.variables[variable].results
    if not 0 <= result < len(results):
        return None
    item = results[result]
    if isinstance(item, MeasureComputed):
        shown: str | None = _value(item.presented)
        order = item.order
    elif isinstance(item, MeasureNotComputable):
        shown, order = item.reason, item.order
    elif isinstance(item, FrequencyTableResult):
        shown, order = _table_result(item), None
    else:
        return None
    return _explanation(item.explanation, shown, key=item.key, order=order, editorial=editorial)


def _explanation(
    explanation: ExplanationBlock,
    shown: str | None,
    *,
    key: str,
    order: float | None,
    editorial: Mapping[str, Editorial],
) -> ExplanationView:
    edited = editorial.get(key)
    name = measure_info(key).label if edited is None else edited.name
    return ExplanationView(
        name=name if order is None else _label(key, order, {key: name}),
        definition=explanation.definition if edited is None else edited.definition,
        formula_latex=explanation.formula_latex,
        formula_mathml=formula_mathml(explanation.formula_latex),
        convention=explanation.convention,
        substitution=explanation.substitution,
        ordering=_ordering(explanation.quantile_step),
        result=shown,
        alternative=explanation.alternative,
        reference=explanation.reference if edited is None else edited.reference,
    )


def _ordering(
    step: QuantileInterpolationBlock | OrdinalQuantileBlock | None,
) -> OrderingView | None:
    """La posición y los valores de un cuantil, en filas para el panel (RF-EXP-04)."""
    if isinstance(step, OrdinalQuantileBlock):
        rows = [
            (text("pantalla", "explicacion_posicion_ordinal"), str(step.position)),
            (
                text("pantalla", "explicacion_categoria_alcanza"),
                text(
                    "pantalla",
                    "explicacion_alcanza_valor",
                    categoria=step.category,
                    frecuencia=format_number(step.cumulative_relative),
                    orden=format_number(step.order),
                ),
            ),
        ]
        if step.boundary_with is not None:
            rows.append(
                (
                    text("pantalla", "explicacion_limite"),
                    text(
                        "pantalla",
                        "explicacion_limite_valor",
                        categoria=step.category,
                        siguiente=step.boundary_with,
                    ),
                )
            )
        return OrderingView(text("pantalla", "explicacion_ordenacion_ordinal"), tuple(rows))
    if step is None:
        return None
    position = (
        text(
            "pantalla",
            "explicacion_posicion_recortada",
            formula=format_number(step.formula_position),
            posicion=format_number(step.position),
        )
        if step.formula_position != step.position
        else text("pantalla", "explicacion_posicion_valor", posicion=format_number(step.position))
    )
    rows = [(text("pantalla", "explicacion_posicion"), position)]
    if step.fraction == 0:
        rows.append(
            (
                text("pantalla", "explicacion_valor_en_posicion"),
                text(
                    "pantalla",
                    "explicacion_valor_exacto",
                    rango=step.lower_rank,
                    valor=format_number(step.lower_value),
                ),
            )
        )
    else:
        rows += [
            (
                text("pantalla", "explicacion_valores_interpolados"),
                text(
                    "pantalla",
                    "explicacion_valores_entre",
                    inferior=step.lower_rank,
                    valor_inferior=format_number(step.lower_value),
                    superior=step.upper_rank,
                    valor_superior=format_number(step.upper_value),
                ),
            ),
            (text("pantalla", "explicacion_fraccion"), format_number(step.fraction)),
        ]
    return OrderingView(text("pantalla", "explicacion_ordenacion"), tuple(rows))


# ─────────────────────────────── los gráficos ───────────────────────────────


@dataclass(frozen=True, slots=True)
class SeriesTableView:
    """La tabla de datos de unas líneas por filas o por otra variable: sus puntos (RNF-ACC-05).

    Una columna por eje, titulada como él, y una fila por punto, en el orden del eje. Los valores se
    escriben como en la rejilla, con todas sus cifras: son los datos, no un resultado.
    """

    label: str
    x_heading: str
    y_heading: str
    rows: tuple[tuple[str, str], ...]
    """Los puntos que se muestran: todos, o los :data:`SERIES_ROWS_SHOWN` primeros."""

    total: int
    """Los puntos del gráfico."""

    note: str | None
    """Si no se muestran todos, lo dice, con cuántos hay; ``None`` si se muestran todos."""

    @property
    def complete(self) -> bool:
        """Si la tabla lista todos los puntos del gráfico."""
        return len(self.rows) == self.total


SERIES_ROWS_SHOWN: Final = MARKERS_UP_TO
"""Puntos de unas líneas que lista su tabla de datos en la pantalla (RNF-ACC-05).

El criterio es el de los marcadores del gráfico de líneas, que decidió el usuario tras medir: hasta
1000 puntos la figura marca cada uno, y la tabla los lista todos. Con más, la figura ya no los
distingue, y una tabla con todos no se lee: se listan los 1000 primeros en el orden del eje, y la
nota dice cuántos hay y dónde están todos. La interfaz de programación los da todos.

El PDF solo lleva la tabla entera (:mod:`app.services.export_pdf`): 1000 filas son 26 páginas y
0,19 s más de escritura, y 10 000 serían 257 páginas y 4,4 s, en la operación más justa de la
Tabla 21. Con más puntos, dice cuántos son y dónde están.
"""


@dataclass(frozen=True, slots=True)
class FigureView:
    """Un gráfico de una tarjeta de gráficos (E-21, CU-06).

    La tarjeta no construye figuras (RF-GRA-06): la especificación es la que da
    ``POST /api/v1/charts`` para lo mismo, y de ella salen la vista del navegador y las imágenes.
    """

    settings: FigureSettings
    title: str
    x_label: str | None = None
    y_label: str | None = None
    case_count: int | None = None
    specification: str | None = None
    """La especificación de la figura, en JSON; ``None`` si el gráfico no se ha generado."""

    alt_text: str | None = None
    warnings: tuple[str, ...] = ()
    table: FrequencyTableView | None = None
    """La tabla de frecuencias que se dibuja: histograma, barras, pastel y líneas por categorías."""

    box: tuple[tuple[str, str], ...] = ()
    """Lo que dibuja un diagrama de caja, con sus valores ya presentados (RF-GRA-05)."""

    series: SeriesTableView | None = None
    """Los puntos que dibujan unas líneas por filas o por otra variable (RNF-ACC-05)."""

    data_label: str | None = None
    """El nombre de lo que se dibuja: la tabla de frecuencias o el diagrama de caja, en el catálogo,
    o los puntos de unas líneas."""

    explanation: ExplanationView | None = None
    offers_others: bool = False
    """Si es un pastel de más de 8 sectores que puede reunir los menores en «Otros» (CU-06 3b)."""

    groups_others: bool = False
    error: str | None = None
    """Por qué no se ha generado: la Tabla 18 no lo admite o no hay valores (CU-06 E1)."""

    identifier: str | None = None
    """El identificador del gráfico, la huella de su petición (:func:`app.services.charts.chart_id`):
    el «identificador del análisis» de sus exportaciones (RF-OUT-04, decisión 11 del E-28).
    ``None`` si no se ha generado."""

    adjustable: bool = True
    """Si se le pueden cambiar el título y los ejes (RF-GRA-07). La figura Q-Q de una tarjeta de
    normalidad no: no la da el servicio de gráficos, que es quien escribe los rótulos."""

    @property
    def variable(self) -> str:
        return self.settings.variable

    @property
    def chart(self) -> str:
        return self.settings.chart


_UNSTABLE_CHART_FIELDS: Final = frozenset({"convention", "engine_version", "png", "svg"})
"""Lo que no dice si una figura ha cambiado: el resumen del convenio lo cambia cualquier convenio,
aunque no toque la figura, y la versión del motor se declara aparte."""


def _chart_request(
    recipe: Recipe, settings: FigureSettings, dataset_id: str, conventions: Conventions
) -> ChartRequest:
    """Lo que se pide a ``POST /api/v1/charts`` para una figura de la tarjeta."""
    kind = settings.chart
    lines = kind == ChartKind.LINE
    return ChartRequest.model_validate(
        {
            "conjuntoId": dataset_id,
            "variable": settings.variable,
            "tipo": kind,
            "opciones": conventions.options,
            "intervalos": conventions.intervals,
            "agruparEnIntervalos": recipe.grouped and kind in (ChartKind.BAR, ChartKind.PIE),
            "criterioOrden": recipe.line_order if lines else None,
            "variableOrden": (
                recipe.order_variable if lines and recipe.line_order == LineOrder.VARIABLE else None
            ),
            "agruparOtros": settings.group_others and kind == ChartKind.PIE,
            "titulo": settings.title,
            "etiquetaEjeX": settings.x_label,
            "etiquetaEjeY": settings.y_label,
        }
    )


def _box_rows(
    data: BoxPlotResult | OrdinalBoxPlotResult, labels: Mapping[str, str]
) -> tuple[tuple[str, str], ...]:
    def name(key: str) -> str:
        return labels.get(key, measure_info(key).label)

    whiskers = (
        text("pantalla", "caja_bigote_inferior"),
        text("pantalla", "caja_bigote_superior"),
    )
    if isinstance(data, OrdinalBoxPlotResult):
        # Sin RIC, vallados ni atípicos: todos exigen restar categorías (Anexo A.5).
        return (
            (name("q1"), data.q1),
            (name("mediana"), data.median),
            (name("q3"), data.q3),
            (whiskers[0], data.lower_whisker),
            (whiskers[1], data.upper_whisker),
        )
    presented = data.presented
    rows = [
        (name("q1"), presented.q1),
        (name("mediana"), presented.median),
        (name("q3"), presented.q3),
        (name("ric"), presented.iqr),
    ]
    fences = [
        (text("graficos", key), fence)
        for key, fence in (
            ("vallado_inferior", presented.lower_fence),
            ("vallado_superior", presented.upper_fence),
        )
        if fence is not None
    ]
    rows += [
        *fences,
        (whiskers[0], presented.lower_whisker),
        (whiskers[1], presented.upper_whisker),
    ]
    if fences:
        outliers = _SEPARATOR.join(presented.outliers) or text("pantalla", "caja_sin_atipicos")
        rows.append((text("graficos", "atipicos"), outliers))
    return tuple(rows)


def _series_table(data: LineSeriesData, chart: Chart) -> SeriesTableView:
    """La tabla de los puntos de unas líneas: una columna por eje, titulada como él (RNF-ACC-05).

    Un caso sin valor, que deja un hueco en la línea, lo dice en su celda.
    """
    total = len(data.x)
    missing = text("pantalla", "grafico_serie_sin_valor")
    shown = zip(data.x[:SERIES_ROWS_SHOWN], data.y[:SERIES_ROWS_SHOWN], strict=True)
    return SeriesTableView(
        label=text("pantalla", "grafico_serie_titulo"),
        x_heading=chart.x_label,
        y_heading=chart.y_label,
        rows=tuple(
            (category_text(x), missing if y is None else category_text(y)) for x, y in shown
        ),
        total=total,
        note=None
        if total <= SERIES_ROWS_SHOWN
        else text("pantalla", "grafico_serie_abreviada", mostrados=SERIES_ROWS_SHOWN, total=total),
    )


def _figure(
    settings: FigureSettings,
    chart: Chart,
    decimals: int,
    labels: Mapping[str, str],
    editorial: Mapping[str, Editorial],
    *,
    metric: bool,
    identifier: str,
) -> FigureView:
    data = chart.data
    table = None
    box: tuple[tuple[str, str], ...] = ()
    series = None
    data_label: str | None = None
    explanation: ExplanationView | None = None
    if isinstance(data, LineSeriesData):
        # Los puntos de unas líneas son los datos tal cual: no hay cálculo que explicar.
        series = _series_table(data, chart)
        data_label = series.label
    elif data is not None:
        if isinstance(data, FrequencyTableResult):
            table = _frequency_table(data, 0, decimals, labels, metric=metric)
            result = _table_result(data)
        else:
            box = _box_rows(data, labels)
            result = _box_result(box)
        data_label = _label(data.key, None, labels)
        explanation = _explanation(
            data.explanation, result, key=data.key, order=None, editorial=editorial
        )
    pie = settings.chart == ChartKind.PIE
    return FigureView(
        settings=settings,
        title=chart.title,
        x_label=chart.x_label,
        y_label=chart.y_label,
        case_count=chart.case_count,
        specification=json.dumps(
            chart.specification, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ),
        alt_text=chart.alt_text,
        warnings=tuple(chart.warnings),
        table=table,
        box=box,
        series=series,
        data_label=data_label,
        explanation=explanation,
        offers_others=(
            pie
            and not settings.group_others
            and table is not None
            and len(table.rows) > PIE_CATEGORY_LIMIT
        ),
        groups_others=pie and settings.group_others,
        identifier=identifier,
    )


def chart_refusal(card: CardView) -> str | None:
    """Por qué no se añade al lienzo una tarjeta de gráficos nueva; ``None`` si se añade.

    CU-06 E1: «La variable no tiene valores válidos suficientes para el gráfico solicitado: el
    sistema lo indica y no genera la tarjeta» (decisión 7 del E-28). Se dice como cualquier otra
    petición del lienzo que no se puede atender, con cada gráfico que no se puede generar y su
    motivo. No se añade una parte: la receta pide todos sus gráficos para todas sus variables.

    Es para la tarjeta que se pide; al recalcular una que ya está en el lienzo, la figura que deja de
    poder generarse lo dice en su lugar (RF-TIP-04).
    """
    failed = [figure for figure in card.figures if figure.error is not None]
    if not failed:
        return None
    reasons = " ".join(
        text("pantalla", "lienzo_grafico_no_generado", titulo=figure.title, motivo=figure.error)
        for figure in failed
    )
    return text("pantalla", "lienzo_tarjeta_no_anadida", motivos=reasons)


def _not_drawn(settings: FigureSettings, reason: str) -> FigureView:
    title = settings.title or text(
        "graficos", f"titulo_{settings.chart}", variable=settings.variable
    )
    return FigureView(settings=settings, title=title, error=reason)


def build_chart_card(
    recipe: Recipe,
    variables: Mapping[str, TypedVariable],
    *,
    dataset_id: str,
    dataset_modified_at: datetime,
    conventions: Conventions,
    labels: Mapping[str, str],
    convention: str,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
    reason: Recalculation | None = None,
) -> CardView:
    """La tarjeta de gráficos de una receta, con los datos y el convenio de ahora (CU-06).

    Cada figura la da el servicio de gráficos de la interfaz de programación
    (:func:`app.services.charts.chart_response`), con lo mismo que se le pediría allí: la tarjeta
    no construye ni retoca figuras (RF-GRA-06). Un gráfico que no se puede generar dice por qué
    en su lugar, sin impedir los demás (RF-GRA-02, CU-06 E1).

    Args:
        recipe: lo que pidió la tarjeta, con la huella de lo que mostraba si ya se había dibujado.
        variables: las variables del conjunto que usa la receta, con la que ordena las líneas;
            las de la receta que falten ya no están en los datos.
        dataset_id: el conjunto de datos del que salen.
        dataset_modified_at: su última modificación, la versión de los datos, con la que se
            identifica cada gráfico (RF-OUT-04, decisión 11 del E-28).
        conventions: el convenio vigente, con el que se calculan los datos de cada figura.
        labels: el nombre de cada medida en el catálogo, para los datos de cada figura.
        convention: el convenio vigente, como lo resume la zona E.
        editorial: lo editado en el catálogo, para la explicación de los datos de cada figura.
        reason: por qué se recalcula, si se recalcula.
    """
    absent = tuple(name for name in recipe.variables if name not in variables)
    decimals = conventions.options.decimals

    def draw(settings: FigureSettings) -> Chart:
        return chart_response(_chart_request(recipe, settings, dataset_id, conventions), variables)

    figures: list[FigureView] = []
    drawn: list[dict[str, Any]] = []
    adjusted = recipe
    for name in recipe.variables:
        if name in absent:
            continue
        for kind in recipe.charts:
            settings = recipe.settings_for(name, kind)
            chart: Chart | None = None
            try:
                chart = draw(settings)
                if settings.labelled:
                    # El formulario llega prellenado: un rótulo igual al automático no es propio.
                    automatic = draw(settings.without_labels())
                    settings = settings.beyond(
                        automatic.title, automatic.x_label, automatic.y_label
                    )
                    adjusted = adjusted.with_settings(settings)
            except ApiError as error:
                figure = _not_drawn(
                    settings, error.details[0].message if error.details else error.message
                )
            except ValidationError as error:
                (first, *_) = error.errors(include_url=False)
                figure = _not_drawn(settings, validation_message(first))
            else:
                # Lo que se pide con los rótulos que quedan propios: lo mismo que pediría la API.
                request = _chart_request(recipe, settings, dataset_id, conventions)
                figure = _figure(
                    settings,
                    chart,
                    decimals,
                    labels,
                    editorial,
                    metric=variables[name].variable.scale is Scale.METRIC,
                    identifier=chart_id(request, dataset_modified_at=dataset_modified_at),
                )
            figures.append(figure)
            drawn.append(
                {
                    "variable": name,
                    "tipo": kind,
                    "grafico": None
                    if chart is None
                    else chart.model_dump(mode="json", exclude=set(_UNSTABLE_CHART_FIELDS)),
                    "error": figure.error,
                }
            )
    fingerprint = _digest({"figuras": drawn, "ausentes": list(absent)})
    return CardView(
        recipe=dataclasses.replace(adjusted, fingerprint=fingerprint, analysis_id=None),
        title=card_title(recipe.module, recipe.variables),
        convention=convention,
        engine_version=ENGINE_VERSION if any(f.error is None for f in figures) else None,
        figures=tuple(figures),
        absent=absent,
        changed=bool(recipe.fingerprint) and recipe.fingerprint != fingerprint,
        reason=reason,
    )


# ─────────────────────────────── el tamaño de muestra (CU-07) ───────────────────────────────


Z_DECIMALS: Final = 6
"""Decimales de la puntuación z, con cualquier convenio: los de la Tabla 40 (RF-MUE-04).

Con los del convenio, tres por defecto, se leería «1.960», que se confunde con la z de una tabla
impresa: justo lo que RF-MUE-03 prohíbe.
"""


@dataclass(frozen=True, slots=True)
class SamplingRow:
    """Un resultado o un dato de una tarjeta de muestreo, ya presentado."""

    key: str
    label: str
    value: str


@dataclass(frozen=True, slots=True)
class SamplingBlock:
    """Lo que muestra una tarjeta de muestreo: CU-07, pasos 7 y 8.

    Los resultados numéricos son el tamaño redondeado al entero superior y sin redondear
    (RF-MUE-05) y la z (RF-MUE-04), con el tamaño sin corregir y el factor si se ha corregido por
    población finita (Anexo A.6); en el cálculo inverso, el margen alcanzable. Si se ha corregido
    (RF-MUE-06) no es una cifra: la tarjeta lo señala aparte, y el documento lo escribe como una
    fila más. Los datos son lo que se pidió. Las exportaciones escriben estas filas (RF-OUT-05).
    """

    title: str
    results: tuple[SamplingRow, ...]
    correction: SamplingRow
    """Si se ha corregido por población finita, como fila del documento exportado."""

    signal: str
    """Lo mismo, dicho en la tarjeta junto a los resultados (RF-MUE-06)."""

    corrected: bool
    data: tuple[SamplingRow, ...]
    warnings: tuple[str, ...]
    """Las advertencias del servicio, como la del censo (RF-MUE-07)."""

    note: str | None
    """Que se ha usado p = 0.5 por no indicar la proporción (RF-MUE-08)."""

    explanation: ExplanationView

    @property
    def rows(self) -> tuple[tuple[str, str], ...]:
        """Los resultados, la corrección y los datos, en filas de nombre y valor (RF-OUT-05)."""
        return tuple((row.label, row.value) for row in (*self.results, self.correction, *self.data))

    @property
    def notes(self) -> tuple[str, ...]:
        """Las advertencias y la nota de la proporción, en el orden de la tarjeta."""
        return (*self.warnings, *(() if self.note is None else (self.note,)))


def sampling_title(result: SampleSizeResult | MarginOfErrorResult) -> str:
    """El título de un cálculo de muestreo, con su caso de la Tabla 19."""
    key = "muestra_titulo" if isinstance(result, SampleSizeResult) else "muestra_titulo_margen"
    return text("exportacion", key, caso=result.case)


def _row(key: str, section: str, label: str, value: str) -> SamplingRow:
    return SamplingRow(key, text(section, label), value)


def _sampling_results(
    result: SampleSizeResult | MarginOfErrorResult, decimals: int
) -> tuple[SamplingRow, ...]:
    """Los resultados numéricos, con los decimales del convenio salvo la z y el tamaño exigido, que
    es un entero (RF-MUE-04, RF-MUE-05). Con población, el tamaño sin corregir y el factor que la
    corrige (Anexo A.6)."""
    z = _row("z", "exportacion", "muestra_z", present_number(result.z, Z_DECIMALS))
    factor = (
        ()
        if result.fpc is None
        else (_row("fcp", "exportacion", "muestra_fcp", present_number(result.fpc, decimals)),)
    )
    if isinstance(result, MarginOfErrorResult):
        margin = present_number(result.margin_of_error, decimals)
        return (
            _row("margen_alcanzable", "pantalla", "muestra_margen_alcanzable", margin),
            z,
            *factor,
        )
    unrounded = present_number(result.unrounded_n, decimals)
    uncorrected = (
        ()
        if result.population_size is None
        else (_row("n0", "exportacion", "muestra_n0", present_number(result.n0, decimals)),)
    )
    return (
        _row("n", "exportacion", "muestra_n", str(result.n)),
        _row("n_sin_redondear", "exportacion", "muestra_n_sin_redondear", unrounded),
        z,
        *uncorrected,
        *factor,
    )


def _sampling_correction(result: SampleSizeResult | MarginOfErrorResult) -> tuple[SamplingRow, str]:
    """Si se ha corregido por población finita (RF-MUE-06): la fila del documento y la señal de la
    tarjeta."""
    population = result.population_size
    if population is None:
        value = text("pantalla", "muestra_correccion_no_aplicada")
        signal = text("pantalla", "muestra_senal_no_aplicada")
    else:
        value = text("pantalla", "muestra_correccion_aplicada", poblacion=population)
        signal = text("pantalla", "muestra_senal_aplicada", poblacion=population)
    return _row("correccion", "pantalla", "muestra_correccion", value), signal


def _sampling_data(result: SampleSizeResult | MarginOfErrorResult) -> tuple[SamplingRow, ...]:
    """Lo que se pidió, escrito como en la explicación: sin ceros de relleno (CU-07 pasos 2 a 5)."""
    parameter = (
        "muestra_media" if result.parameter is EstimationTarget.MEAN else "muestra_proporcion"
    )
    level = text(
        "pantalla", "muestra_confianza_nivel", nivel=format_number(result.confidence * 100)
    )
    rows = [
        _row("parametro", "exportacion", "muestra_parametro", text("exportacion", parameter)),
        _row("confianza", "exportacion", "muestra_confianza", level),
    ]
    if isinstance(result, MarginOfErrorResult):
        rows.append(_row("tamano", "exportacion", "muestra_tamano", str(result.sample_size)))
    else:
        asked = format_number(result.margin_of_error)
        rows.append(_row("margen", "exportacion", "muestra_margen", asked))
    if result.proportion is not None:
        proportion = format_number(result.proportion)
        rows.append(_row("proporcion", "exportacion", "muestra_proporcion_usada", proportion))
    if result.std_dev is not None:
        std_dev = format_number(result.std_dev)
        rows.append(_row("desviacion", "exportacion", "muestra_desviacion", std_dev))
    if result.population_size is not None:
        population = str(result.population_size)
        rows.append(_row("poblacion", "exportacion", "muestra_poblacion", population))
    return tuple(rows)


def sampling_block(
    result: SampleSizeResult | MarginOfErrorResult,
    *,
    decimals: int,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
) -> SamplingBlock:
    """Lo que presenta la tarjeta de un cálculo de muestreo, leído del resultado del servicio.

    Args:
        result: lo que da ``POST /api/v1/sample-size`` para la petición de la tarjeta.
        decimals: los decimales de presentación del convenio vigente.
        editorial: lo editado en el catálogo, para el nombre, la definición y la referencia de la
            explicación (RF-EXP-06).
    """
    results = _sampling_results(result, decimals)
    if isinstance(result, MarginOfErrorResult):
        key, shown = "margen_error", results[0].value
    else:
        key, shown = "tamano_muestra", str(result.n)
    note = (
        text("pantalla", "muestra_nota_proporcion", proporcion=format_number(DEFAULT_PROPORTION))
        if result.proportion_assumed
        else None
    )
    correction, signal = _sampling_correction(result)
    return SamplingBlock(
        title=sampling_title(result),
        results=results,
        correction=correction,
        signal=signal,
        corrected=result.fpc_applied,
        data=_sampling_data(result),
        warnings=tuple(result.warnings),
        note=note,
        explanation=_explanation(
            result.explanation, shown, key=key, order=None, editorial=editorial
        ),
    )


def build_sampling_card(
    recipe: Recipe,
    *,
    conventions: Conventions,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
    reason: Recalculation | None = None,
) -> CardView:
    """La tarjeta de muestreo de una receta, con el convenio de ahora (CU-07).

    El resultado lo da el servicio de ``POST /api/v1/sample-size`` para la petición de la receta:
    la pantalla no tiene cálculo propio (apartado 4.1.2). No depende de los datos (RF-MUE-09), así
    que un cambio en ellos no la cambia; los decimales del convenio, sí, porque cambian lo que
    presenta (CU-04 6a).

    Raises:
        CanvasError: si la receta no es de muestreo.
        ApiError: 422, si el resultado no es representable en doble precisión (Tabla 31).
    """
    if recipe.sampling is None:
        raise CanvasError("la receta no es de una tarjeta de muestreo")
    result = sampling_result(recipe.sampling)
    block = sampling_block(result, decimals=conventions.options.decimals, editorial=editorial)
    # Lo que presenta: cambia con los decimales, y no con los convenios que no intervienen.
    fingerprint = _digest(
        {"muestreo": [list(row) for row in block.rows], "notas": list(block.notes)}
    )
    return CardView(
        recipe=dataclasses.replace(recipe, fingerprint=fingerprint, analysis_id=None),
        title=block.title,
        convention=conventions.describe(),
        engine_version=result.engine_version,
        changed=bool(recipe.fingerprint) and recipe.fingerprint != fingerprint,
        reason=reason,
        sampling=block,
    )


# ─────────────────────────────── la prueba de normalidad (ERS v1.8) ───────────────────────────────


@dataclass(frozen=True, slots=True)
class NormalityRow:
    """Una prueba de una variable, tal como la muestra su tabla."""

    key: str
    label: str
    statistic: str | None
    """El estadístico con su símbolo, «W = 0.916»; ``None`` si la prueba no es calculable."""

    p_value: str | None
    verdict: str | None
    """La conclusión con α = 0.05, en pocas palabras; ``None`` si no es calculable."""

    rejects: bool | None
    recommended: bool
    reason: str | None
    """Por qué no es calculable (RF-CAL-12)."""

    warnings: tuple[str, ...]
    explanation: ExplanationView


@dataclass(frozen=True, slots=True)
class NormalityBlock:
    """Las pruebas de una variable de una tarjeta de normalidad, con su gráfico Q-Q."""

    name: str
    position: int
    valid_n: int
    missing_n: int
    mean: str | None
    std_dev: str | None
    """La media y la desviación típica muestral, presentadas; ``None`` sin variación."""

    rows: tuple[NormalityRow, ...] = ()
    recommended: tuple[str, ...] = ()
    """Las pruebas que el acta recomienda para su n, por su nombre en el catálogo."""

    rejection: str | None = None
    """Por qué ya no se prueba su normalidad: ha dejado de ser métrica (RF-TIP-04)."""

    figure_index: int | None = None
    """Su gráfico Q-Q en las figuras de la tarjeta; ``None`` si no lo tiene."""


def _test_name(key: str, editorial: Mapping[str, Editorial]) -> str:
    edited = editorial.get(key)
    return measure_info(key).label if edited is None else edited.name


def _normality_row(result: NormalityTestResult, editorial: Mapping[str, Editorial]) -> NormalityRow:
    rejects = result.rejects_normality
    shown = result.conclusion if rejects is not None else result.not_computable_reason
    return NormalityRow(
        key=result.test,
        label=_test_name(result.test, editorial),
        statistic=(
            None
            if result.presented_statistic is None
            else f"{result.symbol} = {result.presented_statistic}"
        ),
        p_value=result.presented_p_value,
        verdict=(
            None
            if rejects is None
            else text("pantalla", "normalidad_rechaza" if rejects else "normalidad_no_rechaza")
        ),
        rejects=rejects,
        recommended=result.recommended,
        reason=result.not_computable_reason,
        warnings=tuple(result.warnings),
        explanation=_explanation(
            result.explanation, shown, key=result.test, order=None, editorial=editorial
        ),
    )


def _qq_figure(variable: str, chart: QQChart, qq: QQPlotData) -> FigureView:
    """El gráfico Q-Q de una variable, con sus puntos en una tabla (RNF-ACC-05) y su explicación."""
    total = len(qq.observed)
    shown = zip(qq.theoretical[:SERIES_ROWS_SHOWN], qq.observed[:SERIES_ROWS_SHOWN], strict=True)
    series = SeriesTableView(
        label=text("pantalla", "normalidad_qq_puntos"),
        x_heading=chart.x_label,
        y_heading=chart.y_label,
        rows=tuple((format_number(z), category_text(value)) for z, value in shown),
        total=total,
        note=None
        if total <= SERIES_ROWS_SHOWN
        else text("pantalla", "grafico_serie_abreviada", mostrados=SERIES_ROWS_SHOWN, total=total),
    )
    block = qq.explanation
    return FigureView(
        settings=FigureSettings(variable, QQ_CHART),
        title=chart.title,
        x_label=chart.x_label,
        y_label=chart.y_label,
        case_count=chart.case_count,
        specification=json.dumps(
            chart.specification, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ),
        alt_text=chart.alt_text,
        series=series,
        data_label=series.label,
        explanation=ExplanationView(
            name=text("pantalla", "normalidad_qq_nombre"),
            definition=block.definition,
            formula_latex=block.formula_latex,
            formula_mathml=formula_mathml(block.formula_latex),
            convention=block.convention,
            substitution=block.substitution,
            ordering=None,
            result=None,
            alternative=None,
            reference=block.reference,
        ),
        adjustable=False,
    )


def build_normality_card(
    recipe: Recipe,
    variables: Mapping[str, TypedVariable],
    *,
    dataset_id: str,
    dataset_modified_at: datetime,
    conventions: Conventions,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
    reason: Recalculation | None = None,
) -> CardView:
    """La tarjeta de normalidad de una receta, con los datos y el convenio de ahora (ERS v1.8).

    Las pruebas las da el servicio de ``POST /api/v1/normality`` con lo mismo que se le pediría
    allí: la tarjeta no calcula nada. Una variable que ha dejado de ser métrica dice por qué en su
    lugar, sin impedir las demás (RF-TIP-04); una prueba que no se puede calcular, también
    (RF-CAL-12). Del convenio solo cuentan los decimales: la desviación típica es siempre la
    muestral, y el nivel de significación, el del acta.

    Args:
        recipe: lo que pidió la tarjeta, con la huella de lo que mostraba si ya se había calculado.
        variables: las variables del conjunto que usa la receta; las que falten ya no están.
        dataset_id: el conjunto de datos del que salen.
        dataset_modified_at: su última modificación, con la que se identifica la prueba.
        conventions: el convenio vigente, del que salen los decimales de presentación.
        editorial: lo editado en el catálogo, para el nombre, la definición y la referencia de
            cada prueba (RF-EXP-06).
        reason: por qué se recalcula, si se recalcula.
    """
    decimals = conventions.options.decimals
    absent = tuple(name for name in recipe.variables if name not in variables)
    present = [name for name in recipe.variables if name in variables]
    rejections = {
        name: rejection.reason
        for name in present
        if (rejection := check_normality(recipe.tests[0], variables[name].variable)) is not None
    }
    admitted = [name for name in present if name not in rejections]
    response = None
    identifier = None
    if admitted:
        body = NormalityRequest.model_validate(
            {
                "conjuntoId": dataset_id,
                "variables": admitted,
                "pruebas": list(recipe.tests),
                "decimales": decimals,
            }
        )
        response = normality_response(body, variables)
        identifier = normality_id(body, dataset_modified_at=dataset_modified_at)
    results = {} if response is None else {item.variable: item for item in response.variables}

    blocks: list[NormalityBlock] = []
    figures: list[FigureView] = []
    for position, name in enumerate(present):
        variable = variables[name].variable
        if name in rejections:
            blocks.append(
                NormalityBlock(
                    name=name,
                    position=position,
                    valid_n=variable.valid_n,
                    missing_n=variable.missing_n,
                    mean=None,
                    std_dev=None,
                    rejection=rejections[name],
                )
            )
            continue
        item = results[name]
        qq = item.qq
        figure_index = None
        if qq is not None:
            figure_index = len(figures)
            figures.append(_qq_figure(name, qq_chart(variable, qq, decimals=decimals), qq))
        blocks.append(
            NormalityBlock(
                name=name,
                position=position,
                valid_n=item.results[0].valid_n,
                missing_n=item.results[0].missing_n,
                mean=None if qq is None else present_number(qq.intercept, decimals),
                std_dev=None if qq is None else present_number(qq.slope, decimals),
                rows=tuple(_normality_row(result, editorial) for result in item.results),
                recommended=tuple(_test_name(key, editorial) for key in item.recommended_tests),
                figure_index=figure_index,
            )
        )

    # Lo que presenta, sin la versión del motor, que se declara aparte: cambia con los decimales.
    fingerprint = _digest(
        {
            "normalidad": []
            if response is None
            else [
                item.model_dump(
                    mode="json", by_alias=True, exclude={"results": {"__all__": {"engine_version"}}}
                )
                for item in response.variables
            ],
            "rechazos": [[name, why] for name, why in rejections.items()],
            "ausentes": list(absent),
        }
    )
    return CardView(
        recipe=dataclasses.replace(recipe, fingerprint=fingerprint, analysis_id=None),
        title=card_title(recipe.module, recipe.variables),
        convention=text("pantalla", "normalidad_criterio", decimales=decimals),
        engine_version=None if response is None else response.engine_version,
        figures=tuple(figures),
        absent=absent,
        changed=bool(recipe.fingerprint) and recipe.fingerprint != fingerprint,
        reason=reason,
        normality=tuple(blocks),
        identifier=identifier,
    )
