"""Casos negativos de la Tabla 41 de la ERS (Anexo B.7): una prueba por fila.

«El sistema no solo debe calcular bien: debe negarse a calcular lo que no procede.» Cada
prueba se llama como la fila y comprueba la respuesta exigida: un rechazo explicado o un
«no calculable» con su motivo, nunca un número.

La tabla tiene nueve filas. El criterio de cierre del E-14 en la guía de prompts habla
de ocho: la novena, la de Satisfacción, llegó con la enmienda de la escala ordinal de la
versión 1.1 de la ERS, y la guía no se actualizó. Manda la ERS.

Todo pasa por las puertas del núcleo que usa la interfaz de programación: la petición de
medidas (``core.analysis``), la matriz de compatibilidad (``core.compatibility``) y el
módulo de muestreo.
"""

from __future__ import annotations

import pytest
from bateria import FACULTADES, ORDEN_SATISFACCION, PUNTAJES, SATISFACCION

from core.analysis import request_measure
from core.compatibility import Rejection, RejectionKind, Remedy, check_chart
from core.models import (
    CalcOptions,
    ChartType,
    DomainError,
    OrdinalBoxPlot,
    Result,
    Scale,
    Variable,
    VarianceBasis,
)
from core.sampling import sample_size_for_mean, sample_size_for_proportion

pytestmark = pytest.mark.validation

PUNTAJE = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
FACULTAD = Variable(name="Facultad", scale=Scale.NOMINAL, values=FACULTADES)
SATISFACCION_B8 = Variable(
    name="Satisfacción", scale=Scale.ORDINAL, values=SATISFACCION, categories=ORDEN_SATISFACCION
)


def _rechazo(respuesta: object) -> Rejection:
    assert isinstance(respuesta, Rejection), f"se esperaba un rechazo y llegó {respuesta!r}"
    assert respuesta.reason.strip(), "un rechazo sin explicación"
    return respuesta


def _no_calculable(respuesta: object) -> Result:
    assert isinstance(respuesta, Result), f"se esperaba un resultado y llegó {respuesta!r}"
    assert respuesta.value is None and respuesta.not_computable_reason
    return respuesta


def test_media_de_la_variable_facultad() -> None:
    """«Rechazo. La media exige escala métrica; Facultad es nominal (RF-CAL-03).»"""
    rechazo = _rechazo(request_measure("media", FACULTAD))
    assert rechazo.kind is RejectionKind.MEASURE_NOT_ADMITTED
    assert "exige escala métrica" in rechazo.reason and "«Facultad» es nominal" in rechazo.reason


def test_grafico_de_pastel_de_la_variable_puntaje_sin_agrupar() -> None:
    """«Rechazo, con oferta de agrupar previamente en intervalos (Tabla 18, RF-GRA-02).»"""
    rechazo = _rechazo(check_chart(ChartType.PIE, PUNTAJE))
    assert (rechazo.kind, rechazo.remedy) == (
        RejectionKind.GROUPING_REQUIRED,
        Remedy.GROUP_INTO_INTERVALS,
    )
    assert check_chart(ChartType.PIE, PUNTAJE, grouped=True) is None


def test_histograma_de_la_variable_facultad() -> None:
    """«Rechazo. El histograma exige escala métrica.»"""
    rechazo = _rechazo(check_chart(ChartType.HISTOGRAM, FACULTAD))
    assert rechazo.kind is RejectionKind.CHART_NOT_ADMITTED
    assert "El histograma exige escala métrica" in rechazo.reason


def test_diagrama_de_caja_de_la_variable_facultad() -> None:
    """«Rechazo.» Se rechaza como gráfico y como elemento de un análisis.

    La fila dice «Exige escala métrica», escrita antes de la enmienda ordinal: desde la
    versión 1.1, la Tabla 18 admite también la caja ordinal con aviso, y el motivo lo dice.
    """
    for rechazo in (
        _rechazo(check_chart(ChartType.BOX, FACULTAD)),
        _rechazo(request_measure("diagrama_caja", FACULTAD)),
    ):
        assert "exige escala métrica u ordinal" in rechazo.reason
        assert "«Facultad» es nominal" in rechazo.reason


def test_grafico_de_lineas_sin_indicar_el_criterio_de_orden() -> None:
    """«Solicitud del criterio de orden antes de generar el gráfico (CU-06, flujo alternativo 3a).»"""
    rechazo = _rechazo(check_chart(ChartType.LINE, PUNTAJE))
    assert (rechazo.kind, rechazo.remedy) == (
        RejectionKind.LINE_ORDER_REQUIRED,
        Remedy.CHOOSE_LINE_ORDER,
    )


def test_varianza_muestral_de_un_conjunto_con_una_sola_observacion() -> None:
    """«"No calculable", con la explicación de que requiere n ≥ 2. La varianza poblacional sí vale 0.»"""
    una = Variable(name="Puntaje", scale=Scale.METRIC, values=(62,))
    muestral = _no_calculable(request_measure("varianza", una))
    assert "n ≥ 2" in (muestral.not_computable_reason or "")
    poblacional = request_measure(
        "varianza", una, CalcOptions(variance_basis=VarianceBasis.POPULATION)
    )
    assert isinstance(poblacional, Result) and poblacional.value == 0.0


def test_coeficiente_de_variacion_con_media_igual_a_cero() -> None:
    """«"No calculable", sin división por cero.»"""
    simetrica = Variable(name="Desviación", scale=Scale.METRIC, values=(-2.0, 2.0))
    _no_calculable(request_measure("cv", simetrica))


@pytest.mark.parametrize(
    "calcula", [sample_size_for_proportion, sample_size_for_mean], ids=["proporcion", "media"]
)
def test_tamano_de_muestra_con_margen_de_error_igual_a_0(calcula: object) -> None:
    """«Rechazo, indicando el rango admisible del margen de error.»"""
    argumentos: dict[str, float] = {"confidence": 0.95, "margin_of_error": 0.0}
    if calcula is sample_size_for_mean:
        argumentos["std_dev"] = 15.0
    with pytest.raises(DomainError, match=r"entre 0 y 1|mayor que 0"):
        calcula(**argumentos)  # type: ignore[operator]


@pytest.mark.parametrize("clave", ["media", "rango", "ric"])
def test_media_rango_o_rango_intercuartilico_de_la_variable_satisfaccion(clave: str) -> None:
    """«Rechazo. Exigen operar aritméticamente con categorías (Tabla 16, RF-CAL-03).
    El diagrama de caja sí se genera, sin vallados (Tabla 18).»"""
    rechazo = _rechazo(request_measure(clave, SATISFACCION_B8))
    assert "«Satisfacción» es ordinal" in rechazo.reason
    caja = request_measure("diagrama_caja", SATISFACCION_B8)
    assert isinstance(caja, OrdinalBoxPlot)
    assert (caja.lower_whisker, caja.upper_whisker) == ("Muy baja", "Muy alta")
