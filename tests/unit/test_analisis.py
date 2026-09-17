"""Petición de medidas al núcleo: la compatibilidad se consulta antes de calcular (E-14).

``core.analysis`` es la puerta por la que se piden las medidas de un análisis. Lo que la
escala de la variable no admite no llega a calcularse: vuelve como un rechazo explicado.
Lo demás devuelve exactamente lo mismo que la función que lo calcula.

Escritas antes que la implementación.
"""

from __future__ import annotations

import sys

import pytest

from core import boxplot, descriptive, frequency, position
from core.analysis import ManualIntervals, MeasureSelection, analyze, request_measure
from core.compatibility import (
    Rejection,
    RejectionKind,
    admitted_measures,
    chart_warning,
    check_measure,
)
from core.explain import NO_VALID_DATA
from core.models import (
    BinningRule,
    BoxPlot,
    CalcOptions,
    ChartType,
    DomainError,
    FrequencyTable,
    OrdinalBoxPlot,
    QuantileType,
    Result,
    Scale,
    Variable,
)

PUNTAJE = Variable(
    name="Puntaje",
    scale=Scale.METRIC,
    values=(62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip
FACULTAD = Variable(
    name="Facultad",
    scale=Scale.NOMINAL,
    values=(
        "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
        "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
        "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
        "Administración", "Medicina", "Filosofía", "Administración",
        "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
        "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
    ),
)  # fmt: skip
ORDEN = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
SATISFACCION = Variable(
    name="Satisfacción",
    scale=Scale.ORDINAL,
    values=("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta"),
    categories=ORDEN,
)  # fmt: skip
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)


def test_pedir_la_media_de_facultad_devuelve_un_rechazo_explicado_no_un_numero() -> None:
    """Prueba obligatoria del E-14, primera fila de la Tabla 41."""
    respuesta = request_measure("media", FACULTAD)
    assert isinstance(respuesta, Rejection)
    assert not isinstance(respuesta, Result)
    assert respuesta.kind is RejectionKind.MEASURE_NOT_ADMITTED
    assert respuesta.reason.startswith(
        "La media aritmética exige escala métrica, y «Facultad» es nominal: "
    )


def test_una_medida_admitida_devuelve_lo_mismo_que_su_funcion() -> None:
    assert request_measure("media", PUNTAJE) == descriptive.mean(PUNTAJE)
    assert request_measure("q3", PUNTAJE, TIPO_6) == position.quartile(PUNTAJE, 3, TIPO_6)
    assert request_measure("mediana", SATISFACCION) == descriptive.median(SATISFACCION)


@pytest.mark.parametrize("escala", list(Scale))
def test_toda_medida_que_admite_una_escala_se_puede_pedir(escala: Scale) -> None:
    """La matriz no ofrece nada que el núcleo no sepa calcular."""
    variable = {Scale.METRIC: PUNTAJE, Scale.ORDINAL: SATISFACCION, Scale.NOMINAL: FACULTAD}[escala]
    for clave in admitted_measures(escala):
        percentil = 90.0 if clave == "percentil" else None
        respuesta = request_measure(clave, variable, percentile=percentil)
        assert not isinstance(respuesta, Rejection), clave


def test_el_percentil_se_pide_con_su_orden() -> None:
    assert request_measure("percentil", PUNTAJE, percentile=90) == position.percentile(PUNTAJE, 90)
    with pytest.raises(DomainError, match="orden"):
        request_measure("percentil", PUNTAJE)


def test_una_clave_fuera_de_la_matriz_es_un_error_de_programacion() -> None:
    with pytest.raises(DomainError, match="coeficiente_gini"):
        request_measure("coeficiente_gini", PUNTAJE)


def test_la_tabla_de_frecuencias_respeta_los_intervalos_fijados_a_mano() -> None:
    intervalos = ManualIntervals(class_count=3)
    tabla = request_measure("tabla_frecuencias", PUNTAJE, intervals=intervalos)
    assert isinstance(tabla, FrequencyTable)
    assert tabla == frequency.frequency_table(PUNTAJE, class_count=3)


def test_el_diagrama_de_caja_se_construye_segun_la_escala() -> None:
    assert request_measure("diagrama_caja", PUNTAJE) == boxplot.box_plot(PUNTAJE, CalcOptions())
    ordinal = request_measure("diagrama_caja", SATISFACCION)
    assert isinstance(ordinal, OrdinalBoxPlot)
    assert chart_warning(ChartType.BOX, Scale.ORDINAL) in ordinal.warnings
    nominal = request_measure("diagrama_caja", FACULTAD)
    assert isinstance(nominal, Rejection) and nominal.kind is RejectionKind.MEASURE_NOT_ADMITTED


@pytest.mark.parametrize(
    ("variable", "clave_caja"),
    [
        (Variable(name="Vacía", scale=Scale.METRIC, values=(None, None)), "diagrama_caja"),
        (
            Variable(name="Vacía", scale=Scale.ORDINAL, values=(None,), categories=ORDEN),
            "diagrama_caja_ordinal",
        ),
    ],
    ids=["metrica", "ordinal"],
)
def test_sin_valores_validos_la_tabla_y_la_caja_no_son_calculables(
    variable: Variable, clave_caja: str
) -> None:
    """RF-CAL-12: un resultado explícito de «no calculable», nunca un error sin explicación.

    La caja ordinal no calculable lleva la clave y la definición de la caja ordinal, como
    la que sí se calcula.
    """
    for pedida, devuelta in (
        ("tabla_frecuencias", "tabla_frecuencias"),
        ("diagrama_caja", clave_caja),
    ):
        respuesta = request_measure(pedida, variable)
        assert isinstance(respuesta, Result), pedida
        assert (respuesta.key, respuesta.value, respuesta.not_computable_reason) == (
            devuelta,
            None,
            NO_VALID_DATA,
        )
        assert (respuesta.used_n, respuesta.missing_n) == (0, variable.missing_n)


def test_unos_intervalos_imposibles_dan_una_tabla_no_calculable_con_su_motivo() -> None:
    """RF-CAL-12 y RNF-FIA-03: el motivo del núcleo, no un error que tumbe el análisis entero.

    Un límite inferior por encima del mínimo deja observaciones fuera de toda clase (Anexo
    A.4). En un análisis de varias variables, los mismos intervalos pueden servir para unas
    y no para otras, y las demás medidas se tienen que poder calcular igualmente.
    """
    manual = CalcOptions(binning_rule=BinningRule.MANUAL)
    respuesta = request_measure(
        "tabla_frecuencias", PUNTAJE, manual, intervals=ManualIntervals(lower_bound=40.0)
    )
    assert isinstance(respuesta, Result)
    assert respuesta.not_computable_reason == (
        "el límite inferior fijado a mano, 40, deja fuera el mínimo observado, 32: toda "
        "observación tiene que caer en alguna clase (Anexo A.4)."
    )
    assert respuesta == frequency.not_computable_table(
        PUNTAJE, manual, reason=respuesta.not_computable_reason
    )


def test_una_caja_cuyos_vallados_no_caben_en_doble_precision_no_es_calculable() -> None:
    """Tabla 31: el motivo del núcleo, con el nombre de la variable como lo lee el usuario."""
    extremos = Variable(
        name="Extremos", scale=Scale.METRIC, values=(-sys.float_info.max, 0.0, sys.float_info.max)
    )
    respuesta = request_measure("diagrama_caja", extremos)
    assert isinstance(respuesta, Result)
    assert respuesta.not_computable_reason == (
        "el rango intercuartílico o los vallados de «Extremos» superan el mayor valor "
        "representable en doble precisión: no se puede dibujar la caja (Tabla 31)."
    )
    assert respuesta == boxplot.not_computable_box(
        extremos, CalcOptions(), reason=respuesta.not_computable_reason
    )


def test_analizar_devuelve_una_entrada_por_medida_y_percentil_en_el_orden_pedido() -> None:
    seleccion = MeasureSelection(
        measures=("n", "media", "percentil", "tabla_frecuencias", "diagrama_caja"),
        percentiles=(90.0, 50.0),
    )
    entradas = analyze(SATISFACCION, seleccion)
    assert [(e.key, e.order) for e in entradas] == [
        ("n", None),
        ("media", None),
        ("percentil", 90.0),
        ("percentil", 50.0),
        ("tabla_frecuencias", None),
        ("diagrama_caja", None),
    ]
    tipos = [type(e.outcome) for e in entradas]
    assert tipos == [Result, Rejection, Result, Result, FrequencyTable, OrdinalBoxPlot]
    assert entradas[1].outcome == check_measure("media", SATISFACCION)
    assert entradas[2].outcome == position.percentile(SATISFACCION, 90.0)


def test_analizar_con_percentil_exige_al_menos_un_orden() -> None:
    with pytest.raises(DomainError, match="orden"):
        analyze(PUNTAJE, MeasureSelection(measures=("percentil",)))


def test_una_variable_marcada_como_identificador_no_se_analiza() -> None:
    estudiante = Variable(
        name="Estudiante",
        scale=Scale.NOMINAL,
        values=tuple(f"E{i:02d}" for i in range(20)),
        identifier=True,
    )
    entradas = analyze(estudiante, MeasureSelection(measures=("n", "moda", "tabla_frecuencias")))
    assert {e.outcome.kind for e in entradas if isinstance(e.outcome, Rejection)} == {
        RejectionKind.IDENTIFIER_EXCLUDED
    }
    assert all(isinstance(e.outcome, Rejection) for e in entradas)


def test_las_funciones_de_calculo_rechazan_con_el_motivo_de_la_matriz() -> None:
    """Llamadas directamente, sin pasar por el análisis, tampoco llevan su propia regla."""
    casos = [
        (descriptive.mean, "media", FACULTAD),
        (descriptive.variance, "varianza", SATISFACCION),
        (descriptive.median, "mediana", FACULTAD),
        (position.iqr, "ric", SATISFACCION),
        (position.minimum, "minimo", FACULTAD),
    ]
    for funcion, clave, variable in casos:
        rechazo = check_measure(clave, variable)
        assert rechazo is not None
        with pytest.raises(DomainError) as error:
            funcion(variable)
        assert str(error.value) == rechazo.reason, clave

    rechazo_caja = check_measure("diagrama_caja", FACULTAD)
    assert rechazo_caja is not None
    for funcion_caja in (lambda v: boxplot.box_plot(v, CalcOptions()), boxplot.ordinal_box_plot):
        with pytest.raises(DomainError) as error:
            funcion_caja(FACULTAD)
        assert str(error.value) == rechazo_caja.reason


def test_la_caja_metrica_sigue_dirigiendo_las_ordinales_a_la_suya() -> None:
    with pytest.raises(DomainError, match="ordinal_box_plot"):
        boxplot.box_plot(SATISFACCION, CalcOptions())


def test_la_caja_ordinal_sigue_dirigiendo_las_metricas_a_la_suya() -> None:
    with pytest.raises(DomainError, match="box_plot"):
        boxplot.ordinal_box_plot(PUNTAJE)


def test_una_caja_del_analisis_es_una_caja() -> None:
    assert isinstance(request_measure("diagrama_caja", PUNTAJE), BoxPlot)
