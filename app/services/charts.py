"""Gráficos: de lo que calcula el núcleo a la especificación de la figura (E-16, Tabla 18).

La figura se construye en el servidor (RF-GRA-06) con los datos que ya ha calculado el núcleo,
y Plotly solo los dibuja: ninguna traza le pide agrupar, contar, calcular cuartiles ni
porcentajes (regla invariable 1). Por eso el histograma es un gráfico de barras sobre las clases
de la tabla de frecuencias (RF-GRA-04), la caja lleva sus cuartiles y bigotes ya calculados
(RF-GRA-05) y el pastel escribe la frecuencia relativa de la tabla en lugar del porcentaje que
Plotly calcularía.

- **Qué procede** lo decide la matriz del núcleo (Tabla 18): lo que no, se rechaza con su
  motivo en el campo que lo resuelve (RF-GRA-02). Una variable sin valores que representar
  tampoco genera gráfico (CU-06 E1).
- **Rótulos** (RF-GRA-03, RF-GRA-07): título, ejes y número de casos. El número de casos va en
  el subtítulo, y sigue ahí aunque se cambie el título.
- **Descripción alternativa** (RF-GRA-09), con los valores ya presentados, y **los datos que
  sustentan la figura** (RNF-ACC-05): en las líneas por filas o por otra variable, sus puntos.
- **Paleta** (RF-GRA-08): dos series contiguas guardan entre sí un contraste de 3:1 y se
  distinguen con protanopía, deuteranopía y tritanopía (:data:`PALETTE`). Barras y sectores
  llevan un borde oscuro, que separa del papel los colores claros, y la etiqueta de cada sector
  lleva el color de texto que se lee sobre él. El análisis está en
  ``informes/paleta-graficos.md``.
- **Autónoma** (RF-GRA-06): la figura lleva su plantilla, para que la vista del navegador y la
  imagen exportada no apliquen cada una la suya.
- **Líneas** (CU-06 3a): por el orden de las filas, con un hueco en cada valor ausente; por otra
  variable métrica u ordinal, sin los casos a los que les falta alguno de los dos valores; o por
  el orden declarado de las categorías de una ordinal, con sus frecuencias.
- **«Otros»** (CU-06 3b): el pastel de más de 8 categorías puede reunir las menos frecuentes;
  se conservan 7, así que el pastel agrupado tiene 8 sectores y ya no advierte.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from app.errors import ApiError
from app.resources import text
from app.schemas.analyses import BoxPlotResult, FrequencyTableResult, OrdinalBoxPlotResult
from app.schemas.charts import CORE_LINE_ORDER, Chart, ChartRequest, LineSeriesData
from app.schemas.charts import LineOrder as ApiLineOrder
from app.schemas.common import CORE_CHART
from app.schemas.errors import ErrorDetail
from app.schemas.normality import QQPlotData
from app.services.presentation import present_number
from app.services.results import (
    box_plot_result,
    core_intervals,
    core_options,
    frequency_table_result,
    ordinal_box_plot_result,
    rejection_detail,
)
from core.analysis import ManualIntervals, request_measure
from core.compatibility import (
    PIE_CATEGORY_LIMIT,
    Rejection,
    check_chart,
    check_order_variable,
    pie_warning,
)
from core.explain import MAX_ENUMERATED, NO_VALID_DATA, format_number
from core.frequency import group_others
from core.models import (
    BoxPlot,
    CalcOptions,
    ChartType,
    FrequencyMode,
    FrequencyTable,
    LineOrder,
    OrdinalBoxPlot,
    Result,
    Scalar,
    Scale,
    Variable,
)
from core.scales import TypedVariable, category_text
from core.version import ENGINE_VERSION

__all__ = [
    "MARKERS_UP_TO",
    "OUTLINE",
    "PALETTE",
    "QQChart",
    "chart_id",
    "chart_response",
    "frequency_listing",
    "point_listing",
    "qq_chart",
    "sector_colors",
]

PALETTE: Final = (
    "#0072B2",  # azul, el de Okabe e Ito
    "#FFE375",  # amarillo claro
    "#9F4783",  # púrpura rojizo
    "#ABF5EB",  # aguamarina clara
    "#9E2C00",  # teja
    "#C1CDFF",  # lavanda
    "#00604A",  # verde azulado oscuro
    "#FBC3A4",  # melocotón
)
"""Los colores de las series, en su orden (RF-GRA-08).

Alternan dos niveles de luminancia: los de posición par son medios, con una luminancia relativa
de 0.152 como mucho, y los de posición impar, claros, de 0.62 como poco. Así, cualquier medio y
cualquier claro guardan un contraste de más de 3:1 (WCAG 2.2), y sus tonos, distintos, se siguen
distinguiendo con protanopía, deuteranopía y tritanopía (Machado, Oliveira y Fernandes, 2009).
Los medios se ven solos sobre el papel, a 5:1 o más; el primero, el azul de Okabe e Ito, es el de
las barras, las líneas y la caja. Los claros se separan del papel con su borde.
"""

_CLOSING: Final = "#440016"
"""Granate muy oscuro: el último sector de un pastel impar.

Con un número impar de sectores, el último sería un medio junto al primero, que también lo es.
Este tercer nivel, de luminancia 0.013, guarda más de 3:1 con el azul del primer sector y con
cualquier claro, que es lo que puede tener al otro lado.
"""

OUTLINE: Final = "#1A1A1A"
"""Borde de barras y sectores: separa del papel los colores claros, con un contraste de 11:1 o más
con ellos y de 17:1 con el papel, y las barras contiguas de un histograma, de 3.36:1 con el azul."""

_LABEL_INKS: Final = ("#FFFFFF", OUTLINE)
"""El texto dentro de un sector: de estos dos, el que más contraste con su color (WCAG 2.2, 1.4.3)."""

_SEPARATORS: Final = ". "
"""Punto decimal (Tabla 17) y espacio de miles, para que 1,550 no se lea como 1.55."""

_TITLES: Final = {
    ChartType.HISTOGRAM: "titulo_histograma",
    ChartType.BAR: "titulo_barras",
    ChartType.BOX: "titulo_caja",
    ChartType.LINE: "titulo_lineas",
    ChartType.PIE: "titulo_pastel",
}

_FREQUENCY_HOVER: Final = "%{x}<br>fᵢ = %{y}<br>hᵢ = %{customdata}<extra></extra>"

ChartData = FrequencyTableResult | BoxPlotResult | OrdinalBoxPlotResult | LineSeriesData


def sector_colors(count: int) -> list[str]:
    """Un color por sector, en el orden de la paleta, y el último con el primero también contiguos.

    Dos sectores contiguos son siempre un medio y un claro, o el granate de cierre, que con un
    número impar de sectores sustituye al último: si no, el último y el primero serían dos medios.
    """
    colors = [PALETTE[index % len(PALETTE)] for index in range(count)]
    if count > 1 and count % 2 == 1:
        colors[-1] = _CLOSING
    return colors


def _relative_luminance(color: str) -> float:
    """La luminancia relativa de un color ``#RRGGBB``, como la define WCAG 2.2 sobre sRGB."""
    channels = (int(color[index : index + 2], 16) / 255 for index in (1, 3, 5))
    red, green, blue = (
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: str, second: str) -> float:
    """La relación de contraste de WCAG 2.2 entre dos colores."""
    lighter, darker = sorted(
        (_relative_luminance(first), _relative_luminance(second)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _label_colors(colors: Sequence[str]) -> list[str]:
    """El color del texto dentro de cada sector, el que se lee sobre él.

    Lo fija la figura, y no cada representación: Plotly lo elegiría por su cuenta (RF-GRA-06).
    """
    return [max(_LABEL_INKS, key=lambda ink: _contrast(ink, color)) for color in colors]


def _template() -> dict[str, Any]:
    """La plantilla vacía de Plotly (``none``), escrita en la figura (RF-GRA-06)."""
    return {"data": {"scatter": [{"type": "scatter"}]}}


# ─────────────────────────────── rechazos ───────────────────────────────


def _invalid(detail: ErrorDetail) -> ApiError:
    return ApiError(422, "validacion", text("errores", "validacion"), [detail])


def _rejected(rejection: Rejection) -> ApiError:
    return _invalid(rejection_detail(rejection))


def _not_computable(variable: Variable, reason: str) -> ApiError:
    """CU-06 E1: el motivo del núcleo, y no se genera el gráfico."""
    return _invalid(
        ErrorDetail(
            location=["body", "variable"],
            column=variable.name,
            type="grafico_no_calculable",
            message=reason[:1].upper() + reason[1:],
        )
    )


def _typed(variables: Mapping[str, TypedVariable], name: str, field_name: str) -> Variable:
    if name not in variables:
        raise _invalid(
            ErrorDetail(
                location=["body", field_name],
                type="variable_inexistente",
                message=text("validacion", "variable_inexistente"),
            )
        )
    return variables[name].variable


# ─────────────────────────────── piezas ───────────────────────────────


@dataclass(frozen=True, slots=True)
class _Context:
    body: ChartRequest
    variable: Variable
    options: CalcOptions
    intervals: ManualIntervals | None
    line_order: LineOrder | None = None
    order_variable: Variable | None = None


@dataclass(frozen=True, slots=True)
class _Drawing:
    traces: list[dict[str, Any]]
    x_label: str
    y_label: str
    case_count: int
    alt_text: str
    data: ChartData | None
    warnings: tuple[str, ...] = ()
    layout: dict[str, Any] = field(default_factory=dict)


def _axis_label(variable: Variable) -> str:
    if variable.unit:
        return text("graficos", "eje_con_unidad", variable=variable.name, unidad=variable.unit)
    return variable.name


def frequency_listing(labels: Sequence[str], counts: Sequence[int]) -> str:
    """«[30, 45): 1; [45, 60): 1; …», abreviado a partir de 20, como las explicaciones (RF-EXP-03)."""
    items = [
        text("graficos", "frecuencia", etiqueta=label, frecuencia=count)
        for label, count in zip(labels, counts, strict=True)
    ]
    if len(items) <= MAX_ENUMERATED:
        return "; ".join(items)
    return text(
        "graficos",
        "enumeracion_abreviada",
        lista="; ".join(items[:MAX_ENUMERATED]),
        resto=len(items) - MAX_ENUMERATED,
    )


def point_listing(xs: Sequence[Scalar], ys: Sequence[Scalar | None]) -> str:
    """«1: 62; 2: 71; 3: sin valor; …», abreviado a partir de 20, como las frecuencias (RF-EXP-03).

    Los valores se escriben como en la rejilla, con todas sus cifras: son los datos, no un
    resultado que se presente con los decimales del convenio. Solo se escriben los puntos que se
    enumeran: con 100 000, veinte.
    """
    items = [
        text("graficos", "punto_sin_valor", x=category_text(x))
        if y is None
        else text("graficos", "punto", x=category_text(x), y=category_text(y))
        for x, y in zip(xs[:MAX_ENUMERATED], ys[:MAX_ENUMERATED], strict=True)
    ]
    if len(xs) <= MAX_ENUMERATED:
        return "; ".join(items)
    return text(
        "graficos",
        "enumeracion_abreviada",
        lista="; ".join(items),
        resto=len(xs) - MAX_ENUMERATED,
    )


def _category_axis(labels: Sequence[str]) -> dict[str, Any]:
    return {"type": "category", "categoryorder": "array", "categoryarray": list(labels)}


def _value_axis(variable: Variable) -> dict[str, Any]:
    """El eje de los valores de una variable: con el orden declarado, si es ordinal."""
    if variable.scale is Scale.ORDINAL:
        return _category_axis(variable.category_order())
    return {}


def _bar_marker() -> dict[str, Any]:
    return {"color": PALETTE[0], "line": {"color": OUTLINE, "width": 1}}


def _table(
    variable: Variable, options: CalcOptions, intervals: ManualIntervals | None
) -> FrequencyTable:
    outcome = request_measure("tabla_frecuencias", variable, options, intervals=intervals)
    if isinstance(outcome, Result):
        raise _not_computable(variable, outcome.not_computable_reason or NO_VALID_DATA)
    assert isinstance(outcome, FrequencyTable)
    return outcome


def _grouped_table(context: _Context) -> FrequencyTable:
    """La tabla de barras y pastel. Una métrica, ya aceptado agruparla (CU-06 2a), por intervalos."""
    variable = context.variable
    if variable.scale is Scale.METRIC and variable.discrete:
        variable = dataclasses.replace(variable, discrete=False)
    return _table(variable, context.options, context.intervals)


def _rows(result: FrequencyTableResult) -> tuple[list[str], list[int], list[str]]:
    return (
        [row.label for row in result.classes],
        [row.absolute for row in result.classes],
        [row.relative_presented for row in result.classes],
    )


# ─────────────────────────────── gráficos ───────────────────────────────


def _histogram(context: _Context) -> _Drawing:
    variable = context.variable
    table = _table(variable, context.options, context.intervals)
    result = frequency_table_result(table)
    labels, counts, relatives = _rows(result)
    if table.mode is FrequencyMode.BY_INTERVAL:
        assert result.class_width is not None
        bounds = [row.lower for row in result.classes] + [result.classes[-1].upper]
        trace: dict[str, Any] = {
            "type": "bar",
            "x": [row.midpoint for row in result.classes],
            "y": counts,
            "width": [result.class_width] * len(counts),
            "customdata": [
                [label, relative] for label, relative in zip(labels, relatives, strict=True)
            ],
            "hovertemplate": "%{customdata[0]}<br>fᵢ = %{y}<br>hᵢ = %{customdata[1]}<extra></extra>",
            "marker": _bar_marker(),
        }
        axis = {
            "tickmode": "array",
            "tickvals": bounds,
            "ticktext": [format_number(bound) for bound in bounds if bound is not None],
        }
        alt = text(
            "graficos",
            "alt_histograma",
            variable=variable.name,
            casos=table.valid_n,
            clases=len(counts),
            amplitud=format_number(result.class_width),
            frecuencias=frequency_listing(labels, counts),
        )
    else:
        trace = {
            "type": "bar",
            "x": labels,
            "y": counts,
            "customdata": relatives,
            "hovertemplate": _FREQUENCY_HOVER,
            "marker": _bar_marker(),
        }
        axis = _category_axis(labels)
        alt = text(
            "graficos",
            "alt_histograma_valores",
            variable=variable.name,
            casos=table.valid_n,
            frecuencias=frequency_listing(labels, counts),
        )
    return _Drawing(
        traces=[trace],
        x_label=_axis_label(variable),
        y_label=text("graficos", "eje_frecuencia"),
        case_count=table.valid_n,
        alt_text=alt,
        data=result,
        warnings=table.warnings,
        layout={"xaxis": axis, "yaxis": {}, "bargap": 0, "showlegend": False},
    )


def _bars(context: _Context) -> _Drawing:
    table = _grouped_table(context)
    result = frequency_table_result(table)
    labels, counts, relatives = _rows(result)
    trace = {
        "type": "bar",
        "x": labels,
        "y": counts,
        "customdata": relatives,
        "hovertemplate": _FREQUENCY_HOVER,
        "marker": _bar_marker(),
    }
    return _Drawing(
        traces=[trace],
        x_label=_axis_label(context.variable),
        y_label=text("graficos", "eje_frecuencia"),
        case_count=table.valid_n,
        alt_text=text(
            "graficos",
            "alt_barras",
            variable=context.variable.name,
            casos=table.valid_n,
            frecuencias=frequency_listing(labels, counts),
        ),
        data=result,
        warnings=table.warnings,
        layout={"xaxis": _category_axis(labels), "yaxis": {}, "bargap": 0.2, "showlegend": False},
    )


def _pie(context: _Context) -> _Drawing:
    table = _grouped_table(context)
    if context.body.group_others and table.n_classes > PIE_CATEGORY_LIMIT:
        table = group_others(table, keep=PIE_CATEGORY_LIMIT - 1)
    result = frequency_table_result(table)
    labels, counts, relatives = _rows(result)
    warning = pie_warning(len(labels))
    colors = sector_colors(len(labels))
    trace = {
        "type": "pie",
        "labels": labels,
        "values": counts,
        "customdata": relatives,
        "sort": False,
        "direction": "clockwise",
        "marker": {"colors": colors, "line": {"color": OUTLINE, "width": 1}},
        "insidetextfont": {"color": _label_colors(colors)},
        "texttemplate": "%{label}<br>%{customdata}",
        "hovertemplate": "%{label}<br>fᵢ = %{value}<br>hᵢ = %{customdata}<extra></extra>",
    }
    return _Drawing(
        traces=[trace],
        x_label=_axis_label(context.variable),
        y_label=text("graficos", "eje_frecuencia"),
        case_count=table.valid_n,
        alt_text=text(
            "graficos",
            "alt_pastel",
            variable=context.variable.name,
            casos=table.valid_n,
            frecuencias=frequency_listing(labels, counts),
        ),
        data=result,
        warnings=(*table.warnings, *(() if warning is None else (warning,))),
    )


def _box(context: _Context) -> _Drawing:
    variable = context.variable
    outcome = request_measure("diagrama_caja", variable, context.options)
    if isinstance(outcome, Result):
        raise _not_computable(variable, outcome.not_computable_reason or NO_VALID_DATA)
    if isinstance(outcome, OrdinalBoxPlot):
        return _ordinal_box(context, outcome)
    assert isinstance(outcome, BoxPlot)

    result = box_plot_result(outcome, context.options.decimals)
    name = variable.name
    traces: list[dict[str, Any]] = [
        {
            "type": "box",
            "orientation": "h",
            "name": name,
            "y": [name],
            "q1": [result.q1],
            "median": [result.median],
            "q3": [result.q3],
            "lowerfence": [result.lower_whisker],
            "upperfence": [result.upper_whisker],
            "boxpoints": False,
            "hoverinfo": "skip",
            "line": {"color": PALETTE[0]},
        }
    ]
    if result.outliers:
        traces.append(
            {
                "type": "scatter",
                "mode": "markers",
                "name": text("graficos", "atipicos"),
                "x": list(result.outliers),
                "y": [name] * len(result.outliers),
                # La teja: un medio, que se ve solo sobre el papel, de tono lejano al de la caja.
                "marker": {
                    "color": PALETTE[4],
                    "size": 9,
                    "symbol": "circle-open",
                    "line": {"width": 2},
                },
                "hoverinfo": "skip",
            }
        )
    layout: dict[str, Any] = {"xaxis": {}, "yaxis": {"showticklabels": False}, "showlegend": False}
    fences = [
        (fence, text("graficos", key))
        for fence, key in (
            (result.lower_fence, "vallado_inferior"),
            (result.upper_fence, "vallado_superior"),
        )
        if fence is not None
    ]
    if fences:
        layout["shapes"] = [
            {
                "type": "line",
                "xref": "x",
                "yref": "paper",
                "x0": fence,
                "x1": fence,
                "y0": 0,
                "y1": 1,
                "line": {"color": OUTLINE, "width": 1, "dash": "dash"},
            }
            for fence, _ in fences
        ]
        layout["annotations"] = [
            {
                "x": fence,
                "xref": "x",
                "y": 1,
                "yref": "paper",
                "yanchor": "bottom",
                "text": label,
                "showarrow": False,
            }
            for fence, label in fences
        ]

    presented = result.presented
    if result.lower_fence is None:
        outliers = text("graficos", "alt_caja_sin_deteccion")
    elif presented.outliers:
        outliers = text("graficos", "alt_caja_atipicos", valores=", ".join(presented.outliers))
    else:
        outliers = text("graficos", "alt_caja_sin_atipicos")
    return _Drawing(
        traces=traces,
        x_label=_axis_label(variable),
        y_label="",
        case_count=result.valid_n,
        alt_text=text(
            "graficos",
            "alt_caja",
            variable=name,
            casos=result.valid_n,
            q1=presented.q1,
            mediana=presented.median,
            q3=presented.q3,
            bigote_inferior=presented.lower_whisker,
            bigote_superior=presented.upper_whisker,
            atipicos=outliers,
        ),
        data=result,
        warnings=outcome.warnings,
        layout=layout,
    )


def _ordinal_box(context: _Context, box: OrdinalBoxPlot) -> _Drawing:
    """Tabla 18: cuartiles de tipo 1, sin vallados ni atípicos; cada categoría, en su posición."""
    result = ordinal_box_plot_result(box)
    name = context.variable.name
    position = {category: index for index, category in enumerate(result.categories)}
    trace = {
        "type": "box",
        "orientation": "h",
        "name": name,
        "y": [name],
        "q1": [position[result.q1]],
        "median": [position[result.median]],
        "q3": [position[result.q3]],
        "lowerfence": [position[result.lower_whisker]],
        "upperfence": [position[result.upper_whisker]],
        "boxpoints": False,
        "hoverinfo": "skip",
        "line": {"color": PALETTE[0]},
    }
    axis = {
        "tickmode": "array",
        "tickvals": list(position.values()),
        "ticktext": list(result.categories),
        "range": [-0.5, len(result.categories) - 0.5],
    }
    return _Drawing(
        traces=[trace],
        x_label=_axis_label(context.variable),
        y_label="",
        case_count=result.valid_n,
        alt_text=text(
            "graficos",
            "alt_caja_ordinal",
            variable=name,
            casos=result.valid_n,
            q1=result.q1,
            mediana=result.median,
            q3=result.q3,
            bigote_inferior=result.lower_whisker,
            bigote_superior=result.upper_whisker,
        ),
        data=result,
        warnings=box.warnings,
        layout={"xaxis": axis, "yaxis": {"showticklabels": False}, "showlegend": False},
    )


MARKERS_UP_TO: Final = 1000
"""Puntos hasta los que un gráfico de líneas marca cada uno.

Decisión del usuario tras medir con 20 usuarios en sesión (Tabla 21): con 10 000 puntos, cada
marcador se solapa con los vecinos y no se distingue, y dibujarlos era casi la mitad del tiempo
del PDF de la prueba. Con más, se dibuja solo la línea.
"""


def _line_trace(xs: Sequence[Scalar | None], ys: Sequence[Scalar | int | None]) -> dict[str, Any]:
    trace: dict[str, Any] = {
        "type": "scatter",
        "mode": "lines+markers",
        "x": list(xs),
        "y": list(ys),
        "connectgaps": False,
        "line": {"color": PALETTE[0], "width": 2},
        "marker": {"color": PALETTE[0], "size": 6},
    }
    if len(ys) - list(ys).count(None) > MARKERS_UP_TO:
        trace["mode"] = "lines"
        del trace["marker"]
    return trace


def _order_key(variable: Variable) -> Callable[[tuple[Scalar, Scalar]], float]:
    """El orden de los casos por otra variable: numérico, o el declarado de sus categorías."""
    if variable.scale is Scale.ORDINAL:
        ranks = {category: index for index, category in enumerate(variable.category_order())}
        return lambda pair: ranks[str(pair[0])]
    return lambda pair: float(pair[0])


def _lines(context: _Context) -> _Drawing:
    variable = context.variable
    if context.line_order is LineOrder.CATEGORY_ORDER:
        table = _table(variable, context.options, None)
        result = frequency_table_result(table)
        labels, counts, relatives = _rows(result)
        trace = {
            **_line_trace(labels, counts),
            "customdata": relatives,
            "hovertemplate": _FREQUENCY_HOVER,
        }
        return _Drawing(
            traces=[trace],
            x_label=_axis_label(variable),
            y_label=text("graficos", "eje_frecuencia"),
            case_count=table.valid_n,
            alt_text=text(
                "graficos",
                "alt_lineas_categorias",
                variable=variable.name,
                frecuencias=frequency_listing(labels, counts),
            ),
            data=result,
            warnings=table.warnings,
            layout={"xaxis": _category_axis(labels), "yaxis": {}, "showlegend": False},
        )

    if context.line_order is LineOrder.ROW_INDEX:
        if variable.valid_n == 0:
            raise _not_computable(variable, NO_VALID_DATA)
        cases: list[Scalar] = list(range(1, len(variable.values) + 1))
        values: list[Scalar | None] = list(variable.values)
        return _Drawing(
            traces=[_line_trace(cases, values)],
            x_label=text("graficos", "eje_caso"),
            y_label=_axis_label(variable),
            case_count=variable.valid_n,
            alt_text=text(
                "graficos",
                "alt_lineas_filas",
                variable=variable.name,
                casos=variable.valid_n,
                valores=point_listing(cases, values),
            ),
            data=LineSeriesData(
                line_order=ApiLineOrder.ROW_INDEX,
                order_variable=None,
                x=cases,
                y=values,
                valid_n=variable.valid_n,
                missing_n=variable.missing_n,
            ),
            layout={"xaxis": {}, "yaxis": _value_axis(variable), "showlegend": False},
        )

    order = context.order_variable
    assert order is not None
    pairs = [
        (x, y)
        for x, y in zip(order.values, variable.values, strict=True)
        if x is not None and y is not None
    ]
    if not pairs:
        raise _not_computable(variable, NO_VALID_DATA)
    pairs.sort(key=_order_key(order))
    xs: list[Scalar] = [x for x, _ in pairs]
    ys: list[Scalar | None] = [y for _, y in pairs]
    return _Drawing(
        traces=[_line_trace(xs, ys)],
        x_label=_axis_label(order),
        y_label=_axis_label(variable),
        case_count=len(pairs),
        alt_text=text(
            "graficos",
            "alt_lineas_variable",
            variable=variable.name,
            casos=len(pairs),
            orden=order.name,
            valores=point_listing(xs, ys),
        ),
        data=LineSeriesData(
            line_order=ApiLineOrder.VARIABLE,
            order_variable=order.name,
            x=xs,
            y=ys,
            valid_n=len(pairs),
            missing_n=len(variable.values) - len(pairs),
        ),
        layout={"xaxis": _value_axis(order), "yaxis": _value_axis(variable), "showlegend": False},
    )


_BUILDERS: Final[Mapping[ChartType, Callable[[_Context], _Drawing]]] = {
    ChartType.HISTOGRAM: _histogram,
    ChartType.BAR: _bars,
    ChartType.BOX: _box,
    ChartType.LINE: _lines,
    ChartType.PIE: _pie,
}


_IDENTITY_FORMAT: Final = "ce-uda-grafico/1"


def chart_id(body: ChartRequest, *, dataset_modified_at: datetime) -> str:
    """El identificador de un gráfico, derivado de su contenido (RF-OUT-04, decisión 11 del E-28).

    Un gráfico no se registra como análisis: ``POST /api/v1/charts`` no escribe nada (RF-API-04).
    Su «identificador del análisis», el que llevan sus exportaciones, se calcula como el de un
    análisis (:func:`app.services.analyses.analysis_id`) y tampoco escribe nada: la huella SHA-256
    de la petición completa —el conjunto, la variable y la que ordena, el tipo de gráfico, sus
    convenios, sus agrupaciones y sus rótulos, con los valores por defecto ya aplicados—, de la
    última modificación del conjunto y de la versión del motor. Las imágenes que pida no cuentan:
    son cómo se entrega, no lo que se dibuja. La misma petición da siempre el mismo identificador,
    y eso es lo que permite rastrearla. Sus 24 cifras hexadecimales tienen la forma de un
    identificador de recurso.
    """
    identity = {
        "formato": _IDENTITY_FORMAT,
        "motorVersion": ENGINE_VERSION,
        "conjuntoModificadoEn": dataset_modified_at.astimezone(UTC).isoformat(
            timespec="milliseconds"
        ),
        "peticion": body.model_dump(mode="json", by_alias=True, exclude={"renderings"}),
    }
    canonical = json.dumps(
        identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


# ─────────────────────────────── el gráfico Q-Q normal ───────────────────────────────


@dataclass(frozen=True, slots=True)
class QQChart:
    """La figura del gráfico Q-Q normal de una variable, con sus rótulos y su descripción."""

    title: str
    x_label: str
    y_label: str
    case_count: int
    specification: dict[str, Any]
    alt_text: str


def qq_chart(variable: Variable, qq: QQPlotData, *, decimals: int) -> QQChart:
    """El gráfico Q-Q normal que acompaña a la prueba de normalidad (Anexo A.8, ERS v1.8).

    Como los demás gráficos, la figura se construye en el servidor y Plotly solo la dibuja
    (RF-GRA-06): los puntos son los cuantiles teóricos y los datos ordenados que dio el núcleo, y
    la recta de la normal ajustada se traza entre los dos extremos que también dio el núcleo. La
    descripción alternativa (RF-GRA-09) dice la recta con los decimales del convenio.
    """
    case_count = len(qq.observed)
    title = text("graficos", "titulo_qq", variable=variable.name)
    x_label = text("graficos", "eje_qq_teorico")
    y_label = _axis_label(variable)
    mean = present_number(qq.intercept, decimals)
    deviation = present_number(qq.slope, decimals)
    points = {
        "type": "scatter",
        "mode": "markers",
        "name": text("graficos", "qq_puntos"),
        "x": list(qq.theoretical),
        "y": list(qq.observed),
        "marker": {"color": PALETTE[0], "size": 7, "line": {"color": OUTLINE, "width": 0.5}},
        "hovertemplate": "z = %{x:.3f}<br>%{y}<extra></extra>",
    }
    line = {
        "type": "scatter",
        "mode": "lines",
        "name": text("graficos", "qq_recta", media=mean, desviacion=deviation),
        "x": list(qq.line_x),
        "y": list(qq.line_y),
        "line": {"color": PALETTE[4], "width": 2},
        "hoverinfo": "skip",
    }
    layout: dict[str, Any] = {
        "template": _template(),
        "title": {"text": title, "subtitle": {"text": text("graficos", "casos", casos=case_count)}},
        "separators": _SEPARATORS,
        "xaxis": {"automargin": True, "title": {"text": x_label}, "zeroline": False},
        "yaxis": {"automargin": True, "title": {"text": y_label}},
        # Arriba a la izquierda, donde un gráfico Q-Q no tiene puntos.
        "legend": {
            "x": 0.01,
            "y": 0.99,
            "xanchor": "left",
            "yanchor": "top",
            "bgcolor": "#FFFFFF",
            "bordercolor": OUTLINE,
            "borderwidth": 1,
        },
    }
    return QQChart(
        title=title,
        x_label=x_label,
        y_label=y_label,
        case_count=case_count,
        specification={"data": [points, line], "layout": layout},
        alt_text=text(
            "graficos",
            "alt_qq",
            variable=variable.name,
            casos=case_count,
            media=mean,
            desviacion=deviation,
        ),
    )


def chart_response(body: ChartRequest, variables: Mapping[str, TypedVariable]) -> Chart:
    """El gráfico pedido, con la especificación de la figura y los datos que la sustentan.

    ``variables`` son las del conjunto que hacen falta: la representada y, en un gráfico de
    líneas ordenado por otra variable, esa otra.

    Raises:
        ApiError: 422, en el campo que lo resuelve, si una variable no existe, si el gráfico no
            procede para su escala (Tabla 18) o si no hay valores que representar (CU-06 E1).
    """
    variable = _typed(variables, body.variable, "variable")
    chart = CORE_CHART[body.kind]
    line_order = None if body.line_order is None else CORE_LINE_ORDER[body.line_order]
    rejection = check_chart(
        chart, variable, grouped=body.group_into_intervals, line_order=line_order
    )
    if rejection is not None:
        raise _rejected(rejection)
    order_variable = None
    if line_order is LineOrder.VARIABLE:
        assert body.order_variable is not None
        order_variable = _typed(variables, body.order_variable, "variableOrden")
        rejection = check_order_variable(order_variable)
        if rejection is not None:
            raise _rejected(rejection)

    options = core_options(body.options)
    drawing = _BUILDERS[chart](
        _Context(
            body=body,
            variable=variable,
            options=options,
            intervals=core_intervals(body.intervals),
            line_order=line_order,
            order_variable=order_variable,
        )
    )

    title = body.title or text("graficos", _TITLES[chart], variable=variable.name)
    x_label = body.x_label or drawing.x_label
    y_label = body.y_label or drawing.y_label
    layout: dict[str, Any] = {
        "template": _template(),
        "title": {
            "text": title,
            "subtitle": {"text": text("graficos", "casos", casos=drawing.case_count)},
        },
        "separators": _SEPARATORS,
        **drawing.layout,
    }
    if chart is ChartType.PIE:
        layout["legend"] = {"title": {"text": x_label}}
    else:
        # Con márgenes automáticos, una etiqueta larga, como «Ciencia y Tecnología», no se corta.
        layout["xaxis"] = {
            **layout.get("xaxis", {}),
            "automargin": True,
            "title": {"text": x_label},
        }
        layout["yaxis"] = {
            **layout.get("yaxis", {}),
            "automargin": True,
            "title": {"text": y_label},
        }

    return Chart(
        kind=body.kind,
        variable=variable.name,
        title=title,
        x_label=x_label,
        y_label=y_label,
        case_count=drawing.case_count,
        specification={"data": drawing.traces, "layout": layout},
        alt_text=drawing.alt_text,
        data=drawing.data,
        convention=options.describe(),
        warnings=list(drawing.warnings),
        png=None,
        svg=None,
        engine_version=ENGINE_VERSION,
    )
