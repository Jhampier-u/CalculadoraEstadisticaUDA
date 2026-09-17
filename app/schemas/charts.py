"""Gráficos: especificación de la figura y sus representaciones en imagen.

Ruta ``POST /api/v1/charts`` de la Tabla 14. Requisitos RF-GRA-01 a RF-GRA-10, Tabla 18
y CU-06.

La especificación de la figura se construye en el servidor, y la vista del navegador
y la imagen exportada derivan de ella (RF-GRA-06). Los datos que la sustentan viajan
con ella, con su explicación: el histograma lleva la misma tabla de frecuencias que
se pediría por separado (RF-GRA-04), y la caja, los mismos cuartiles y vallados. Las
líneas por filas o por otra variable llevan los puntos que dibujan (RNF-ACC-05), que
son los datos tal cual y no tienen cálculo que explicar.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, ValidationInfo, field_validator, model_validator

from app.schemas.analyses import BoxPlotResult, FrequencyTableResult, OrdinalBoxPlotResult
from app.schemas.common import (
    CalculationOptions,
    ChartKind,
    IntervalRule,
    ManualIntervals,
    NonBlankText,
    RequestModel,
    ResourceId,
    ResponseModel,
    contract_error,
    fill_omitted,
)
from core.models import LineOrder as CoreLineOrder

__all__ = [
    "CORE_LINE_ORDER",
    "Chart",
    "ChartData",
    "ChartRequest",
    "ImageFormat",
    "LineOrder",
    "LineSeriesData",
]


class LineOrder(StrEnum):
    """Qué ordena el eje de un gráfico de líneas (Tabla 18, CU-06 3a)."""

    ROW_INDEX = "indice_fila"
    VARIABLE = "variable"
    CATEGORY_ORDER = "orden_categorias"


CORE_LINE_ORDER: Mapping[LineOrder, CoreLineOrder] = MappingProxyType(
    {
        LineOrder.ROW_INDEX: CoreLineOrder.ROW_INDEX,
        LineOrder.VARIABLE: CoreLineOrder.VARIABLE,
        LineOrder.CATEGORY_ORDER: CoreLineOrder.CATEGORY_ORDER,
    }
)


class ImageFormat(StrEnum):
    """Representaciones en imagen de un gráfico (RF-GRA-10)."""

    PNG = "png"
    SVG = "svg"


class ChartRequest(RequestModel):
    """Qué gráfico generar y cómo rotularlo."""

    dataset_id: ResourceId = Field(alias="conjuntoId")
    variable: NonBlankText = Field(description="Variable que se representa.")
    kind: ChartKind = Field(alias="tipo")
    options: CalculationOptions = Field(
        default_factory=CalculationOptions,
        alias="opciones",
        description="Convenios con los que se calculan los datos del gráfico.",
    )
    intervals: ManualIntervals | None = Field(
        default=None,
        alias="intervalos",
        description="Intervalos fijados a mano; solo con la regla de intervalos manual.",
    )
    group_into_intervals: StrictBool = Field(
        default=False,
        alias="agruparEnIntervalos",
        description="Barras o pastel de una variable métrica: agruparla antes en intervalos (CU-06 2a).",
    )
    line_order: LineOrder | None = Field(
        default=None,
        alias="criterioOrden",
        description="Obligatorio en el gráfico de líneas, y solo en él (Tabla 18, CU-06 3a).",
    )
    order_variable: NonBlankText | None = Field(
        default=None,
        alias="variableOrden",
        description="Variable que ordena el eje, con criterioOrden = variable.",
    )
    group_others: StrictBool = Field(
        default=False,
        alias="agruparOtros",
        description="Pastel con más de 8 categorías: agrupar las menos frecuentes en «Otros» (CU-06 3b).",
    )
    title: NonBlankText | None = Field(
        default=None, alias="titulo", description="Título propio (RF-GRA-07)."
    )
    x_label: NonBlankText | None = Field(default=None, alias="etiquetaEjeX")
    y_label: NonBlankText | None = Field(default=None, alias="etiquetaEjeY")
    renderings: list[ImageFormat] = Field(
        default_factory=list,
        alias="representaciones",
        description="Imágenes que se quieren además de la especificación: png (300 ppp) y svg.",
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_cross_checked(cls, data: object) -> object:
        return fill_omitted(
            data, {"intervalos": None, "criterioOrden": None, "variableOrden": None}
        )

    @field_validator("intervals")
    @classmethod
    def _intervals_follow_rule(
        cls, intervals: ManualIntervals | None, info: ValidationInfo
    ) -> ManualIntervals | None:
        options = info.data.get("options")
        if options is None:
            return intervals
        manual = options.interval_rule is IntervalRule.MANUAL
        if intervals is not None and not manual:
            raise contract_error("intervalos_sin_regla_manual")
        return intervals

    @field_validator("group_into_intervals")
    @classmethod
    def _grouping_only_for_bars_or_pie(cls, group: bool, info: ValidationInfo) -> bool:
        if group and info.data.get("kind") not in (None, ChartKind.BAR, ChartKind.PIE):
            raise contract_error("solo_barras_o_pastel")
        return group

    @field_validator("line_order")
    @classmethod
    def _order_for_lines(cls, order: LineOrder | None, info: ValidationInfo) -> LineOrder | None:
        kind = info.data.get("kind")
        if kind is ChartKind.LINE and order is None:
            raise contract_error("criterio_orden_requerido")
        if kind is not None and kind is not ChartKind.LINE and order is not None:
            raise contract_error("solo_graficos_de_lineas")
        return order

    @field_validator("order_variable")
    @classmethod
    def _variable_for_variable_order(cls, variable: str | None, info: ValidationInfo) -> str | None:
        if "line_order" not in info.data:
            return variable
        by_variable = info.data["line_order"] is LineOrder.VARIABLE
        if by_variable and variable is None:
            raise contract_error("variable_orden_requerida")
        if variable is not None and not by_variable:
            raise contract_error("no_aplicable")
        return variable

    @field_validator("group_others")
    @classmethod
    def _others_only_for_pie(cls, group: bool, info: ValidationInfo) -> bool:
        if group and info.data.get("kind") not in (None, ChartKind.PIE):
            raise contract_error("solo_graficos_de_pastel")
        return group

    @field_validator("renderings")
    @classmethod
    def _without_repetitions(cls, renderings: list[ImageFormat]) -> list[ImageFormat]:
        if len(set(renderings)) != len(renderings):
            raise contract_error("valor_repetido")
        return renderings


class LineSeriesData(ResponseModel):
    """Los puntos de un gráfico de líneas por el orden de las filas o por otra variable (RNF-ACC-05).

    Son los datos tal cual, en el orden del eje: el mismo ``x`` y el mismo ``y`` que dibuja la
    figura. Por eso no llevan explicación, a diferencia de la tabla de frecuencias o de la caja.
    """

    kind: Literal["serie"] = Field(default="serie", alias="tipo")
    line_order: Literal[LineOrder.ROW_INDEX, LineOrder.VARIABLE] = Field(alias="criterioOrden")
    order_variable: str | None = Field(
        alias="variableOrden",
        description="La variable que ordena el eje; null en el orden de las filas.",
    )
    x: list[int | float | str] = Field(
        description=(
            "Cada punto en el eje horizontal: su número de caso, o el valor de la variable que "
            "ordena el eje, número o categoría, de menor a mayor."
        )
    )
    y: list[int | float | str | None] = Field(
        description=(
            "El valor de la variable en cada punto: número o categoría. En el orden de las filas, "
            "null en un caso sin valor, que deja un hueco en la línea."
        )
    )
    valid_n: int = Field(alias="nValido", description="Puntos con valor: los casos representados.")
    missing_n: int = Field(
        alias="nOmitido",
        description=(
            "Casos sin valor. Por otra variable, los que no tienen alguno de los dos valores, que "
            "no se dibujan."
        ),
    )


ChartData = Annotated[
    FrequencyTableResult | BoxPlotResult | OrdinalBoxPlotResult | LineSeriesData,
    Field(discriminator="kind"),
]


class Chart(ResponseModel):
    """Un gráfico: su especificación, los datos que la sustentan y su texto alternativo."""

    kind: ChartKind = Field(alias="tipo")
    variable: str
    title: str = Field(alias="titulo", description="Título del gráfico (RF-GRA-03).")
    x_label: str = Field(alias="etiquetaEjeX")
    y_label: str = Field(alias="etiquetaEjeY")
    case_count: int = Field(alias="nCasos", description="Casos representados (RF-GRA-03).")
    specification: dict[str, Any] = Field(
        alias="especificacion",
        description=(
            "Especificación de la figura de Plotly, con data y layout. De ella derivan la "
            "vista interactiva y las imágenes (RF-GRA-06)."
        ),
    )
    alt_text: str = Field(
        alias="descripcionAlternativa",
        description="Resumen textual para lectores de pantalla (RF-GRA-09).",
    )
    data: ChartData | None = Field(
        alias="datos",
        description=(
            "Datos que sustentan la figura (RNF-ACC-05): la tabla de frecuencias en histogramas, "
            "barras, pastel y líneas por el orden de las categorías, y la caja en el diagrama de "
            "caja, con su explicación; en las líneas por filas o por otra variable, los puntos "
            "que dibujan, que son los datos tal cual y no llevan explicación."
        ),
    )
    convention: str = Field(
        alias="convenio", description="Resumen del convenio aplicado (RF-CAL-05)."
    )
    warnings: list[str] = Field(alias="advertencias")
    png: str | None = Field(
        description="PNG a 300 ppp en base64, si se ha pedido; null en otro caso (RF-GRA-10)."
    )
    svg: str | None = Field(description="SVG, si se ha pedido; null en otro caso (RF-GRA-10).")
    engine_version: str = Field(alias="motorVersion", description="Versión del motor (RF-API-02).")
