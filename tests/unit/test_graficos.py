"""Gráficos: la figura se construye con lo que calcula el núcleo (E-16, Tabla 18, RF-GRA).

La especificación de la figura se genera en el servidor (RF-GRA-06), y ningún cálculo
estadístico ocurre en el navegador (regla invariable 1 de CLAUDE.md): ninguna traza pide a
Plotly que agrupe, cuente, calcule cuartiles o porcentajes. Plotly recibe las clases, los
recuentos y los cuartiles ya calculados y solo los dibuja.

Cada figura se valida con el propio Plotly, que rechaza cualquier propiedad que no exista.
Estas pruebas no necesitan la base de datos: el servicio recibe las variables ya leídas.

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

import plotly.graph_objects as go
import plotly.io as pio
import pytest

from app.errors import ApiError
from app.schemas.charts import Chart, ChartRequest, LineSeriesData
from app.services import charts
from app.services.charts import OUTLINE, PALETTE, chart_id, chart_response, sector_colors
from app.services.results import (
    box_plot_result,
    frequency_table_result,
    ordinal_box_plot_result,
    rejection_detail,
)
from core.boxplot import box_plot, ordinal_box_plot
from core.compatibility import chart_warning, check_chart, check_order_variable, pie_warning
from core.frequency import frequency_table
from core.models import CalcOptions, ChartType, LineOrder, Scale
from core.scales import TypedVariable, Typing, type_variable
from core.version import ENGINE_VERSION

ID = "6650a1b2c3d4e5f6a7b8c9d0"
ORDEN = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")

PUNTAJE = type_variable(
    "Puntaje",
    (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip
FACULTAD = type_variable(
    "Facultad",
    (
        "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
        "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
        "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
        "Administración", "Medicina", "Filosofía", "Administración",
        "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
        "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
    ),
)  # fmt: skip
SATISFACCION = type_variable(
    "Satisfacción",
    ("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta"),
    Typing(scale=Scale.ORDINAL, categories=ORDEN),
)  # fmt: skip
CARRERA = type_variable(
    "Carrera",
    tuple(c for c, f in zip("ABCDEFGHIJ", range(10, 0, -1), strict=True) for _ in range(f)),
)
ANIO = type_variable("Año", (2022, 2020, 2021, None, 2023))
VENTAS = type_variable("Ventas", (5, 3, None, 7, "sin dato"), Typing(scale=Scale.METRIC))
VACIA = type_variable("Vacía", (None, None, None), Typing(scale=Scale.METRIC))

VARIABLES: dict[str, TypedVariable] = {
    t.variable.name: t for t in (PUNTAJE, FACULTAD, SATISFACCION, CARRERA, ANIO, VENTAS, VACIA)
}

TIPOS_QUE_CALCULAN = {"histogram", "histogram2d", "histogram2dcontour", "violin", "densitymap"}


def _grafico(**campos: Any) -> Chart:
    grafico = chart_response(ChartRequest.model_validate({"conjuntoId": ID, **campos}), VARIABLES)
    go.Figure(grafico.specification)  # Plotly rechaza cualquier propiedad que no exista.
    return grafico


def _rechazo(**campos: Any) -> dict[str, Any]:
    with pytest.raises(ApiError) as error:
        chart_response(ChartRequest.model_validate({"conjuntoId": ID, **campos}), VARIABLES)
    assert error.value.status_code == 422
    (detalle,) = error.value.details
    return detalle.model_dump(by_alias=True)


def _trazas(grafico: Chart) -> list[dict[str, Any]]:
    trazas: list[dict[str, Any]] = grafico.specification["data"]
    return trazas


# ─────────────────────────────── histograma (RF-GRA-04) ───────────────────────────────


def test_el_histograma_usa_las_mismas_clases_que_la_tabla_de_frecuencias() -> None:
    """RF-GRA-04 y Tabla 38: ambos resultados no pueden discrepar."""
    grafico = _grafico(variable="Puntaje", tipo="histograma")
    (traza,) = _trazas(grafico)
    assert traza["type"] == "bar"
    assert traza["x"] == [37.5, 52.5, 67.5, 82.5, 97.5]
    assert traza["y"] == [1, 1, 11, 8, 3]
    assert traza["width"] == [15.0] * 5
    layout = grafico.specification["layout"]
    assert layout["bargap"] == 0
    assert layout["xaxis"]["tickvals"] == [30.0, 45.0, 60.0, 75.0, 90.0, 105.0]
    assert grafico.data == frequency_table_result(frequency_table(PUNTAJE.variable))


def test_todo_grafico_se_rotula_con_titulo_variable_ejes_y_casos() -> None:
    """RF-GRA-03."""
    grafico = _grafico(variable="Puntaje", tipo="histograma")
    assert (grafico.kind, grafico.variable, grafico.case_count) == ("histograma", "Puntaje", 24)
    assert (grafico.title, grafico.x_label, grafico.y_label) == (
        "Histograma de Puntaje",
        "Puntaje",
        "Frecuencia absoluta",
    )
    layout = grafico.specification["layout"]
    assert layout["title"] == {"text": "Histograma de Puntaje", "subtitle": {"text": "n = 24"}}
    assert layout["xaxis"]["title"]["text"] == "Puntaje"
    assert layout["yaxis"]["title"]["text"] == "Frecuencia absoluta"
    assert (grafico.convention, grafico.engine_version) == (
        CalcOptions().describe(),
        ENGINE_VERSION,
    )
    assert (grafico.png, grafico.svg, grafico.warnings) == (None, None, [])


def test_el_titulo_y_las_etiquetas_de_los_ejes_se_pueden_cambiar() -> None:
    """RF-GRA-07. El número de casos sigue en la figura: lo exige RF-GRA-03."""
    grafico = _grafico(
        variable="Puntaje",
        tipo="histograma",
        titulo="Puntajes del examen",
        etiquetaEjeX="Puntaje (sobre 100)",
        etiquetaEjeY="Estudiantes",
    )
    layout = grafico.specification["layout"]
    assert (grafico.title, grafico.x_label, grafico.y_label) == (
        "Puntajes del examen",
        "Puntaje (sobre 100)",
        "Estudiantes",
    )
    assert layout["title"] == {"text": "Puntajes del examen", "subtitle": {"text": "n = 24"}}
    assert layout["xaxis"]["title"]["text"] == "Puntaje (sobre 100)"
    assert layout["yaxis"]["title"]["text"] == "Estudiantes"


def test_la_descripcion_alternativa_resume_lo_que_representa() -> None:
    """RF-GRA-09: con los valores del núcleo, sin calcular nada más."""
    grafico = _grafico(variable="Puntaje", tipo="histograma")
    assert grafico.alt_text == (
        "Histograma de Puntaje con 24 casos en 5 intervalos de amplitud 15. Frecuencias por "
        "intervalo: [30, 45): 1; [45, 60): 1; [60, 75): 11; [75, 90): 8; [90, 105]: 3."
    )


def test_la_figura_lleva_su_propia_plantilla_para_verse_igual_en_pantalla_y_en_imagen() -> None:
    """RF-GRA-06: sin plantilla, cada representación aplicaría la suya por defecto."""
    layout = _grafico(variable="Puntaje", tipo="histograma").specification["layout"]
    assert layout["template"] == pio.templates["none"].to_plotly_json()


# ─────────────────────────────── diagrama de caja (RF-GRA-05) ───────────────────────────────


def test_la_caja_de_puntaje_dibuja_los_elementos_de_la_tabla_37() -> None:
    """Bigotes hasta el dato más extremo dentro de los vallados; atípicos como puntos."""
    grafico = _grafico(variable="Puntaje", tipo="caja")
    caja, atipicos = _trazas(grafico)
    assert caja["type"] == "box" and caja["orientation"] == "h"
    assert (caja["q1"], caja["median"], caja["q3"]) == ([68.0], [73.5], [83.5])
    assert (caja["lowerfence"], caja["upperfence"]) == ([59.0], [95.0])
    assert caja["boxpoints"] is False
    assert (atipicos["type"], atipicos["mode"], atipicos["x"]) == ("scatter", "markers", [32.0])
    vallados = [
        forma["x0"]
        for forma in grafico.specification["layout"]["shapes"]
        if forma["type"] == "line"
    ]
    assert vallados == [44.75, 106.75]
    assert grafico.data == box_plot_result(box_plot(PUNTAJE.variable, CalcOptions()), 3)
    assert "mediana 73.500" in grafico.alt_text and "Valores atípicos: 32.000." in grafico.alt_text


def test_la_caja_sin_deteccion_de_atipicos_no_dibuja_vallados() -> None:
    grafico = _grafico(
        variable="Puntaje", tipo="caja", opciones={"criterioAtipicos": "desactivado"}
    )
    (caja,) = _trazas(grafico)
    assert (caja["lowerfence"], caja["upperfence"]) == ([32.0], [95.0])
    assert "shapes" not in grafico.specification["layout"]
    assert "Sin detección de valores atípicos." in grafico.alt_text


def test_la_caja_ordinal_no_tiene_vallados_ni_atipicos_y_lleva_el_aviso() -> None:
    """Tabla 18 y Tabla 44: tipo 1, bigotes en las categorías extremas observadas."""
    grafico = _grafico(variable="Satisfacción", tipo="caja")
    (caja,) = _trazas(grafico)
    assert (caja["q1"], caja["median"], caja["q3"]) == ([1], [2], [3])
    assert (caja["lowerfence"], caja["upperfence"]) == ([0], [4])
    eje = grafico.specification["layout"]["xaxis"]
    assert (eje["tickvals"], eje["ticktext"]) == ([0, 1, 2, 3, 4], list(ORDEN))
    assert "shapes" not in grafico.specification["layout"]
    warning = chart_warning(ChartType.BOX, Scale.ORDINAL)
    assert warning is not None and warning in grafico.warnings
    assert grafico.data == ordinal_box_plot_result(ordinal_box_plot(SATISFACCION.variable))
    assert grafico.case_count == 12


# ─────────────────────────────── barras y pastel ───────────────────────────────


def test_las_barras_de_facultad_siguen_la_tabla_39_separadas() -> None:
    grafico = _grafico(variable="Facultad", tipo="barras")
    (traza,) = _trazas(grafico)
    etiquetas = ["Administración", "Filosofía", "Ciencia y Tecnología", "Medicina", "Diseño"]
    assert (traza["type"], traza["x"], traza["y"]) == ("bar", etiquetas, [8, 6, 5, 3, 2])
    assert traza["customdata"] == ["0.3333", "0.2500", "0.2083", "0.1250", "0.0833"]
    layout = grafico.specification["layout"]
    assert layout["bargap"] > 0
    assert layout["xaxis"]["categoryarray"] == etiquetas


def test_barras_y_pastel_de_una_metrica_agrupada_usan_los_intervalos_de_la_tabla() -> None:
    """CU-06 2a: aceptado agrupar, se generan sobre los intervalos de la Tabla 38."""
    intervalos = ["[30, 45)", "[45, 60)", "[60, 75)", "[75, 90)", "[90, 105]"]
    barras = _grafico(variable="Puntaje", tipo="barras", agruparEnIntervalos=True)
    assert _trazas(barras)[0]["x"] == intervalos
    pastel = _grafico(variable="Puntaje", tipo="pastel", agruparEnIntervalos=True)
    assert _trazas(pastel)[0]["labels"] == intervalos


def test_el_pastel_no_calcula_porcentajes_en_el_navegador() -> None:
    grafico = _grafico(variable="Facultad", tipo="pastel")
    (traza,) = _trazas(grafico)
    assert traza["type"] == "pie" and traza["sort"] is False
    assert traza["values"] == [8, 6, 5, 3, 2]
    assert traza["customdata"] == ["0.3333", "0.2500", "0.2083", "0.1250", "0.0833"]
    assert "%{customdata}" in traza["texttemplate"] and "percent" not in traza["texttemplate"]
    assert "textinfo" not in traza
    assert len(set(traza["marker"]["colors"])) == 5


def test_el_pastel_de_mas_de_ocho_categorias_advierte_y_puede_agrupar_en_otros() -> None:
    """Tabla 18 y CU-06 3b: el pastel agrupado no pasa de 8 sectores, así que ya no advierte."""
    sin_agrupar = _grafico(variable="Carrera", tipo="pastel")
    assert len(_trazas(sin_agrupar)[0]["labels"]) == 10
    assert pie_warning(10) in sin_agrupar.warnings

    agrupado = _grafico(variable="Carrera", tipo="pastel", agruparOtros=True)
    (traza,) = _trazas(agrupado)
    assert traza["labels"] == [*"ABCDEFG", "Otros"]
    assert traza["values"] == [10, 9, 8, 7, 6, 5, 4, 6]
    assert pie_warning(10) not in agrupado.warnings and pie_warning(8) is None
    assert agrupado.data is not None and agrupado.data.kind == "tabla_frecuencias"
    assert (
        "«Otros» reúne 3 clases: H (3) + I (2) + J (1) = 6."
        in agrupado.data.explanation.substitution
    )


def test_la_paleta_mantiene_el_contraste_y_no_repite_colores_contiguos() -> None:
    """RF-GRA-08: 3:1 entre series adyacentes, que en barras y sectores están separadas por el borde.

    La paleta es la de Okabe e Ito, pensada para distinguirse con las formas más frecuentes
    de daltonismo, más un gris.
    """

    def luminancia(color: str) -> float:
        canales = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        lineales = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
        return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]

    def contraste(a: str, b: str) -> float:
        claro, oscuro = sorted((luminancia(a), luminancia(b)), reverse=True)
        return (claro + 0.05) / (oscuro + 0.05)

    assert len(set(PALETTE)) == len(PALETTE) == 8
    assert all(contraste(color, OUTLINE) >= 3 for color in PALETTE)
    for sectores in range(1, 30):
        colores = sector_colors(sectores)
        assert len(colores) == sectores
        if sectores > 1:
            vecinos = zip(colores, [*colores[1:], colores[0]], strict=True)
            assert all(a != b for a, b in vecinos), sectores


# ─────────────────────────────── líneas (CU-06 3a) ───────────────────────────────


def test_las_lineas_por_indice_de_fila_dejan_un_hueco_en_cada_ausente() -> None:
    grafico = _grafico(variable="Satisfacción", tipo="lineas", criterioOrden="indice_fila")
    (traza,) = _trazas(grafico)
    assert traza["x"] == list(range(1, 14))
    assert traza["y"][4] is None and traza["y"][:4] == ["Alta", "Media", "Muy alta", "Baja"]
    assert traza["connectgaps"] is False
    assert grafico.specification["layout"]["yaxis"]["categoryarray"] == list(ORDEN)
    assert (grafico.x_label, grafico.case_count) == ("Número de caso", 12)


def test_las_lineas_por_otra_variable_se_ordenan_por_ella_sin_los_casos_incompletos() -> None:
    grafico = _grafico(
        variable="Ventas", tipo="lineas", criterioOrden="variable", variableOrden="Año"
    )
    (traza,) = _trazas(grafico)
    assert (traza["x"], traza["y"]) == ([2020, 2022], [3, 5])
    assert (grafico.x_label, grafico.y_label, grafico.case_count) == ("Año", "Ventas", 2)


def test_las_lineas_por_indice_de_fila_llevan_como_datos_los_puntos_que_dibujan() -> None:
    """RNF-ACC-05: la tabla de datos que sustenta el gráfico. Hasta la revisión de los requisitos
    B y C estas líneas no traían datos, y su descripción no daba ningún valor. Son los valores tal
    cual, con el hueco de cada ausente: no se calcula nada, así que no llevan explicación."""
    grafico = _grafico(variable="Satisfacción", tipo="lineas", criterioOrden="indice_fila")
    (traza,) = _trazas(grafico)
    assert isinstance(grafico.data, LineSeriesData)
    valores = [*SATISFACCION.variable.values]
    assert valores[4] is None
    assert grafico.data.model_dump(by_alias=True) == {
        "tipo": "serie",
        "criterioOrden": "indice_fila",
        "variableOrden": None,
        "x": list(range(1, 14)),
        "y": valores,
        "nValido": 12,
        "nOmitido": 1,
    }
    assert (grafico.data.x, grafico.data.y) == (traza["x"], traza["y"])
    assert grafico.alt_text == (
        "Gráfico de líneas de Satisfacción con 12 casos, en el orden de las filas. Valores por "
        "número de caso: 1: Alta; 2: Media; 3: Muy alta; 4: Baja; 5: sin valor; 6: Alta; "
        "7: Muy baja; 8: Media; 9: Alta; 10: Baja; 11: Muy alta; 12: Media; 13: Alta."
    )


def test_las_lineas_por_otra_variable_llevan_como_datos_los_pares_que_dibujan() -> None:
    """RNF-ACC-05: en el orden del eje y sin los casos a los que les falta alguno de los dos
    valores, que se cuentan como omitidos."""
    grafico = _grafico(
        variable="Ventas", tipo="lineas", criterioOrden="variable", variableOrden="Año"
    )
    (traza,) = _trazas(grafico)
    assert isinstance(grafico.data, LineSeriesData)
    assert grafico.data.model_dump(by_alias=True) == {
        "tipo": "serie",
        "criterioOrden": "variable",
        "variableOrden": "Año",
        "x": [2020, 2022],
        "y": [3, 5],
        "nValido": 2,
        "nOmitido": 3,
    }
    assert (grafico.data.x, grafico.data.y) == (traza["x"], traza["y"])
    assert grafico.alt_text == (
        "Gráfico de líneas de Ventas con 2 casos, ordenados por Año. Valores por Año: 2020: 3; "
        "2022: 5."
    )


def test_las_lineas_por_el_orden_de_categorias_dibujan_la_tabla_43() -> None:
    grafico = _grafico(variable="Satisfacción", tipo="lineas", criterioOrden="orden_categorias")
    (traza,) = _trazas(grafico)
    assert (traza["x"], traza["y"]) == (list(ORDEN), [1, 2, 3, 4, 2])
    assert grafico.data == frequency_table_result(frequency_table(SATISFACCION.variable))
    assert grafico.y_label == "Frecuencia absoluta"


def _grafico_de_lineas(n: int, **campos: Any) -> Chart:
    serie = type_variable("Serie", tuple(float(i % 97) for i in range(n)))
    orden = type_variable("Orden", tuple(range(n)))
    peticion = ChartRequest.model_validate(
        {"conjuntoId": ID, "variable": "Serie", "tipo": "lineas", **campos}
    )
    grafico = chart_response(peticion, {"Serie": serie, "Orden": orden})
    go.Figure(grafico.specification)
    return grafico


def _lineas_de(n: int, **campos: Any) -> dict[str, Any]:
    (traza,) = _trazas(_grafico_de_lineas(n, **campos))
    return traza


@pytest.mark.parametrize(
    "campos",
    [{"criterioOrden": "indice_fila"}, {"criterioOrden": "variable", "variableOrden": "Orden"}],
    ids=["indice_fila", "otra_variable"],
)
def test_con_mas_de_1000_puntos_las_lineas_se_dibujan_sin_marcadores(
    campos: dict[str, Any],
) -> None:
    """Decisión del usuario tras medir con 20 usuarios en sesión (Tabla 21): con 10 000 puntos,
    cada marcador se solapa con los vecinos y no se distingue, y dibujarlos era casi la mitad del
    tiempo del PDF de la prueba, 450 ms de 1 s. Hasta 1000 puntos, cada uno lleva su marcador."""
    hasta = _lineas_de(1000, **campos)
    assert (hasta["mode"], hasta["marker"]) == ("lines+markers", {"color": PALETTE[0], "size": 6})
    mas = _lineas_de(1001, **campos)
    assert mas["mode"] == "lines"
    assert "marker" not in mas
    assert mas["line"] == hasta["line"]


@pytest.mark.parametrize(
    ("campos", "primero"),
    [
        ({"criterioOrden": "indice_fila"}, "Valores por número de caso: 1: 0; 2: 1;"),
        ({"criterioOrden": "variable", "variableOrden": "Orden"}, "Valores por Orden: 0: 0; 1: 1;"),
    ],
    ids=["indice_fila", "otra_variable"],
)
def test_con_miles_de_puntos_los_datos_los_llevan_todos_y_la_descripcion_se_abrevia(
    campos: dict[str, Any], primero: str
) -> None:
    """RNF-ACC-05 con muchos datos, como las demás descripciones: se enumeran los 20 primeros y se
    dice cuántos más hay (RF-EXP-03). Los datos de la interfaz de programación no se recortan."""
    grafico = _grafico_de_lineas(1001, **campos)
    (traza,) = _trazas(grafico)
    assert isinstance(grafico.data, LineSeriesData)
    assert (grafico.data.x, grafico.data.y) == (traza["x"], traza["y"])
    assert len(grafico.data.x) == 1001
    assert primero in grafico.alt_text
    assert grafico.alt_text.endswith(": 19 y 981 más.")


# ─────────────────────────────── nada que el navegador calcule ───────────────────────────────

TODOS: list[dict[str, Any]] = [
    {"variable": "Puntaje", "tipo": "histograma"},
    {"variable": "Puntaje", "tipo": "caja"},
    {"variable": "Puntaje", "tipo": "barras", "agruparEnIntervalos": True},
    {"variable": "Puntaje", "tipo": "pastel", "agruparEnIntervalos": True},
    {"variable": "Puntaje", "tipo": "lineas", "criterioOrden": "indice_fila"},
    {"variable": "Facultad", "tipo": "barras"},
    {"variable": "Facultad", "tipo": "pastel"},
    {"variable": "Satisfacción", "tipo": "caja"},
    {"variable": "Satisfacción", "tipo": "lineas", "criterioOrden": "orden_categorias"},
    {"variable": "Carrera", "tipo": "pastel", "agruparOtros": True},
]


@pytest.mark.parametrize("campos", TODOS, ids=[f"{c['tipo']}-{c['variable']}" for c in TODOS])
def test_ninguna_traza_pide_al_navegador_un_calculo_estadistico(campos: dict[str, Any]) -> None:
    for traza in _trazas(_grafico(**campos)):
        assert traza["type"] not in TIPOS_QUE_CALCULAN
        if traza["type"] == "box":
            assert {"q1", "median", "q3", "lowerfence", "upperfence"} <= set(traza)
            assert "x" not in traza and traza.get("boxmean") in (None, False)
        if traza["type"] == "pie":
            assert "textinfo" not in traza


# ─────────────────────────────── lo que no procede (Tabla 41) ───────────────────────────────


@pytest.mark.parametrize(
    ("campos", "grafico", "variable", "opciones"),
    [
        ({"variable": "Facultad", "tipo": "histograma"}, ChartType.HISTOGRAM, FACULTAD, {}),
        ({"variable": "Facultad", "tipo": "caja"}, ChartType.BOX, FACULTAD, {}),
        ({"variable": "Puntaje", "tipo": "pastel"}, ChartType.PIE, PUNTAJE, {}),
        ({"variable": "Facultad", "tipo": "lineas", "criterioOrden": "indice_fila"}, ChartType.LINE, FACULTAD, {"line_order": LineOrder.ROW_INDEX}),
        ({"variable": "Puntaje", "tipo": "lineas", "criterioOrden": "orden_categorias"}, ChartType.LINE, PUNTAJE, {"line_order": LineOrder.CATEGORY_ORDER}),
    ],
    ids=["histograma_facultad", "caja_facultad", "pastel_puntaje", "lineas_facultad", "categorias_puntaje"],
)  # fmt: skip
def test_un_grafico_que_no_procede_se_rechaza_con_el_motivo_de_la_matriz(
    campos: dict[str, Any], grafico: ChartType, variable: TypedVariable, opciones: dict[str, Any]
) -> None:
    rechazo = check_chart(grafico, variable.variable, **opciones)
    assert rechazo is not None
    assert _rechazo(**campos) == rejection_detail(rechazo).model_dump(by_alias=True)


def test_una_variable_nominal_no_ordena_un_grafico_de_lineas() -> None:
    rechazo = check_order_variable(FACULTAD.variable)
    assert rechazo is not None
    detalle = _rechazo(
        variable="Puntaje", tipo="lineas", criterioOrden="variable", variableOrden="Facultad"
    )
    assert detalle == rejection_detail(rechazo).model_dump(by_alias=True)
    assert detalle["ubicacion"] == ["body", "variableOrden"]


@pytest.mark.parametrize(
    ("campos", "campo"),
    [
        ({"variable": "Edad", "tipo": "histograma"}, "variable"),
        ({"variable": "Puntaje", "tipo": "lineas", "criterioOrden": "variable", "variableOrden": "Fecha"}, "variableOrden"),
    ],
    ids=["variable", "variable_orden"],
)  # fmt: skip
def test_una_variable_que_no_existe_se_senala_en_su_campo(
    campos: dict[str, Any], campo: str
) -> None:
    detalle = _rechazo(**campos)
    assert (detalle["ubicacion"], detalle["tipo"], detalle["columna"]) == (
        ["body", campo],
        "variable_inexistente",
        None,
    )
    assert detalle["mensaje"] == "El conjunto de datos no tiene ninguna variable con este nombre."


def test_sin_valores_validos_no_se_genera_el_grafico() -> None:
    """CU-06 E1: «el sistema lo indica y no genera la tarjeta»."""
    for campos in (
        {"variable": "Vacía", "tipo": "histograma"},
        {"variable": "Vacía", "tipo": "caja"},
        {"variable": "Vacía", "tipo": "lineas", "criterioOrden": "indice_fila"},
    ):
        detalle = _rechazo(**campos)
        assert (detalle["ubicacion"], detalle["tipo"], detalle["columna"]) == (
            ["body", "variable"],
            "grafico_no_calculable",
            "Vacía",
        )
        assert detalle["mensaje"] == "No hay ningún valor válido sobre el que calcular."


def test_unos_intervalos_que_dejan_fuera_el_minimo_no_generan_el_histograma() -> None:
    detalle = _rechazo(
        variable="Puntaje",
        tipo="histograma",
        opciones={"reglaIntervalos": "manual"},
        intervalos={"limiteInferior": 40.0},
    )
    assert detalle["tipo"] == "grafico_no_calculable"
    assert detalle["mensaje"].startswith("El límite inferior fijado a mano, 40, deja fuera")


# ─────────────────────────────── otros casos ───────────────────────────────

HIJOS = type_variable(
    "Hijos", (0, 1, 1, 2, 2, 2, 5), Typing(scale=Scale.METRIC, discrete=True), unit="personas"
)
SIN_ATIPICOS = type_variable("Nota", (6, 7, 7, 8, 8, 9))
CODIGOS = type_variable(
    "Código", tuple(f"C{i:02d}" for i in range(25)), Typing(scale=Scale.NOMINAL)
)
TRIMESTRE = type_variable(
    "Trimestre",
    ("T3", "T1", "T4", "T2"),
    Typing(scale=Scale.ORDINAL, categories=("T1", "T2", "T3", "T4")),
)
INGRESOS = type_variable("Ingresos", (30, 10, 40, 20))
SIN_PAREJA = type_variable("Sin pareja", (None, None, None, None), Typing(scale=Scale.METRIC))
OTRAS: dict[str, TypedVariable] = {
    t.variable.name: t for t in (HIJOS, SIN_ATIPICOS, CODIGOS, TRIMESTRE, INGRESOS, SIN_PAREJA)
}


def _otro(**campos: Any) -> Chart:
    grafico = chart_response(ChartRequest.model_validate({"conjuntoId": ID, **campos}), OTRAS)
    go.Figure(grafico.specification)
    return grafico


def test_el_histograma_de_una_metrica_discreta_tiene_una_barra_por_valor() -> None:
    """RF-GRA-04: la tabla de una discreta es por valores (RF-FRE-02), y el histograma también."""
    grafico = _otro(variable="Hijos", tipo="histograma")
    (traza,) = _trazas(grafico)
    assert (traza["x"], traza["y"]) == (["0", "1", "2", "5"], [1, 2, 3, 1])
    assert grafico.specification["layout"]["bargap"] == 0
    assert grafico.x_label == "Hijos (personas)"
    assert grafico.alt_text.startswith("Histograma de Hijos con 7 casos, con una barra por valor.")


def test_las_barras_de_una_metrica_discreta_agrupada_usan_intervalos() -> None:
    """CU-06 2a: aceptado agrupar, una discreta también se agrupa en intervalos."""
    grafico = _otro(variable="Hijos", tipo="barras", agruparEnIntervalos=True)
    assert all(etiqueta.startswith("[") for etiqueta in _trazas(grafico)[0]["x"])


def test_una_caja_sin_atipicos_lo_dice() -> None:
    grafico = _otro(variable="Nota", tipo="caja")
    assert len(_trazas(grafico)) == 1
    assert grafico.alt_text.endswith("Sin valores atípicos.")


def test_la_descripcion_de_muchas_clases_se_abrevia() -> None:
    """RF-EXP-03: a partir de 20 elementos, como las explicaciones."""
    grafico = _otro(variable="Código", tipo="barras")
    assert grafico.alt_text.endswith("C19: 1 y 5 más.")


def test_las_lineas_ordenadas_por_una_ordinal_siguen_su_orden_declarado() -> None:
    grafico = _otro(
        variable="Ingresos", tipo="lineas", criterioOrden="variable", variableOrden="Trimestre"
    )
    (traza,) = _trazas(grafico)
    assert (traza["x"], traza["y"]) == (["T1", "T2", "T3", "T4"], [10, 20, 30, 40])
    assert grafico.specification["layout"]["xaxis"]["categoryarray"] == ["T1", "T2", "T3", "T4"]


def test_sin_casos_con_los_dos_valores_no_se_genera_el_grafico_de_lineas() -> None:
    with pytest.raises(ApiError) as error:
        chart_response(
            ChartRequest.model_validate(
                {
                    "conjuntoId": ID,
                    "variable": "Ingresos",
                    "tipo": "lineas",
                    "criterioOrden": "variable",
                    "variableOrden": "Sin pareja",
                }
            ),
            OTRAS,
        )
    (detalle,) = error.value.details
    assert detalle.type == "grafico_no_calculable"


# ─────────────────── el identificador de un gráfico (RF-OUT-04, decisión 11 del E-28) ───────────────────

MODIFICADO = datetime(2026, 9, 16, 12, 0, tzinfo=UTC)


def _identificador(momento: datetime = MODIFICADO, **campos: Any) -> str:
    return chart_id(
        ChartRequest.model_validate({"conjuntoId": ID, **campos}), dataset_modified_at=momento
    )


def test_el_identificador_de_un_grafico_es_la_huella_de_lo_que_se_pide(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decisión 11: un gráfico no registra análisis, así que su «identificador del análisis» es una
    huella de su contenido, calculada como la de un análisis y sin escribir nada: el conjunto y su
    versión, las variables, el tipo de gráfico, sus opciones y la versión del motor."""
    histograma = _identificador(variable="Puntaje", tipo="histograma")
    assert re.fullmatch(r"[0-9a-f]{24}", histograma)
    # La misma petición da siempre el mismo, también si pide sus imágenes o escribe lo de siempre.
    assert _identificador(variable="Puntaje", tipo="histograma") == histograma
    assert (
        _identificador(
            variable="Puntaje", tipo="histograma", representaciones=["png"], agruparOtros=False
        )
        == histograma
    )
    distintos = {
        "otro gráfico": _identificador(variable="Puntaje", tipo="caja"),
        "otra variable": _identificador(variable="Facultad", tipo="barras"),
        "otro convenio": _identificador(
            variable="Puntaje", tipo="histograma", opciones={"tipoCuartil": 6}
        ),
        "otro título": _identificador(variable="Puntaje", tipo="histograma", titulo="Puntajes"),
        "otra versión de los datos": _identificador(
            MODIFICADO + timedelta(milliseconds=1), variable="Puntaje", tipo="histograma"
        ),
        "otro conjunto": chart_id(
            ChartRequest.model_validate(
                {
                    "conjuntoId": "6650a1b2c3d4e5f6a7b8c9d1",
                    "variable": "Puntaje",
                    "tipo": "histograma",
                }
            ),
            dataset_modified_at=MODIFICADO,
        ),
    }
    monkeypatch.setattr(charts, "ENGINE_VERSION", "2.0.0")
    distintos["otra versión del motor"] = _identificador(variable="Puntaje", tipo="histograma")
    assert histograma not in distintos.values()
    assert len(set(distintos.values())) == len(distintos)
