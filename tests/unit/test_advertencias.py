"""Advertencias que no impiden el cálculo (RF-CAL-10).

«El sistema deberá emitir una advertencia, sin impedir el cálculo, cuando n sea menor que 5, cuando
el coeficiente de variación se solicite con media próxima a cero, o cuando se detecten valores
atípicos.» La de n < 5 existía en todas las medidas; estas pruebas fijan las otras dos, con la
decisión del responsable del proyecto:

- **Media próxima a cero.** Al pedir el coeficiente de variación, se advierte cuando la media es
  menor, en valor absoluto, que su propio error típico, |x̄| < s/√n: no se distingue de cero con la
  precisión de los datos. Siguen el aviso de |CV| > 100 % y el «no calculable» con media cero.
- **Valores atípicos.** En una variable métrica, cuando el criterio de atípicos vigente (1.5 × RIC
  o 3 × RIC; desactivado, sin aviso) los detecta, advierten las medidas sensibles a los valores
  extremos: media, varianza, desviación típica, rango, coeficiente de variación, error típico,
  asimetría y curtosis. El aviso dice cuántos hay y con qué criterio.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from core.analysis import request_measure
from core.boxplot import box_plot, outlier_count
from core.compatibility import MEASURE_RULES
from core.descriptive import cv, mean
from core.models import CalcOptions, QuantileType, Result, Scale, Variable, VarianceBasis

PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip
PUNTAJE = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
SATISFACCION = Variable(
    name="Satisfacción",
    scale=Scale.ORDINAL,
    values=("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta"),
    categories=("Muy baja", "Baja", "Media", "Alta", "Muy alta"),
)

SENSIBLES = (
    "media",
    "varianza",
    "desv_tipica",
    "rango",
    "cv",
    "error_tipico",
    "asimetria",
    "curtosis",
)
"""Las medidas sensibles a los valores extremos, según la decisión del responsable."""

TUKEY_1_5 = CalcOptions()
TUKEY_3 = CalcOptions(outlier_factor=3.0)
SIN_DETECCION = CalcOptions(outlier_factor=None)


def _medida(clave: str, variable: Variable, opciones: CalcOptions) -> Result:
    resultado = request_measure(clave, variable, opciones, percentile=90.0)
    assert isinstance(resultado, Result), clave
    return resultado


def _de_atipicos(resultado: Result) -> list[str]:
    return [aviso for aviso in resultado.warnings if "atípico" in aviso]


# ─────────────────────────────── valores atípicos ───────────────────────────────


def test_la_media_de_puntaje_advierte_del_atipico_del_anexo_b1() -> None:
    """Anexo B.1: con 1.5 × RIC, el 32 es atípico (Tabla 37)."""
    (aviso,) = _de_atipicos(mean(PUNTAJE))
    assert "Hay 1 valor atípico" in aviso
    assert "1.5 × RIC" in aviso
    assert mean(PUNTAJE).value == 74.125  # advierte, no impide


@pytest.mark.parametrize("clave", SENSIBLES)
def test_cada_medida_sensible_a_los_extremos_advierte(clave: str) -> None:
    (aviso,) = _de_atipicos(_medida(clave, PUNTAJE, TUKEY_1_5))
    assert "Hay 1 valor atípico" in aviso and "1.5 × RIC" in aviso


@pytest.mark.parametrize(
    "clave",
    [
        clave
        for clave in MEASURE_RULES
        if clave not in (*SENSIBLES, "tabla_frecuencias", "diagrama_caja")
    ],
)
def test_las_medidas_robustas_no_advierten_de_los_atipicos(clave: str) -> None:
    """La mediana, los cuartiles, el RIC, la moda, los extremos y los recuentos: el aviso no dice nada
    de ellas. La suma queda fuera de la lista de la decisión."""
    assert _de_atipicos(_medida(clave, PUNTAJE, TUKEY_1_5)) == []


def test_con_3_ric_el_32_no_es_atipico_y_no_se_advierte() -> None:
    """Vallados 68 − 3 × 15.5 = 21.5 y 83.5 + 3 × 15.5 = 130: nada queda fuera."""
    for clave in SENSIBLES:
        assert _de_atipicos(_medida(clave, PUNTAJE, TUKEY_3)) == [], clave


def test_con_la_deteccion_desactivada_no_se_advierte() -> None:
    for clave in SENSIBLES:
        assert _de_atipicos(_medida(clave, PUNTAJE, SIN_DETECCION)) == [], clave


def test_el_aviso_dice_cuantos_hay_y_con_que_criterio() -> None:
    datos = Variable(
        name="X", scale=Scale.METRIC, values=(10.0, 12.0, 11.0, 13.0, 12.0, 11.0, 1e6, -1e6)
    )
    (aviso,) = _de_atipicos(mean(datos, TUKEY_3))
    assert "Hay 2 valores atípicos" in aviso and "3 × RIC" in aviso


@pytest.mark.parametrize(
    "opciones",
    [
        TUKEY_1_5,
        TUKEY_3,
        CalcOptions(quantile_type=QuantileType.TYPE_6),
        CalcOptions(outlier_factor=0.5),
    ],
    ids=["1.5", "3", "tipo6", "0.5"],
)
@pytest.mark.parametrize(
    "valores",
    [
        PUNTAJES,
        (1.0, 1.0, 1.0, 1.0, 100.0),
        (5.0,),
        (-50.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 100.0),
        tuple(float(i * i) for i in range(30)),
    ],
    ids=["anexo_b1", "casi_constante", "una", "dos_colas", "cuadrados"],
)
def test_los_atipicos_del_aviso_son_los_del_diagrama_de_caja(
    opciones: CalcOptions, valores: tuple[float, ...]
) -> None:
    """Un solo criterio: el aviso cuenta exactamente los que dibuja la caja (Anexo A.5)."""
    variable = Variable(name="X", scale=Scale.METRIC, values=valores)
    assert outlier_count(variable, opciones) == len(box_plot(variable, opciones).outliers)


def test_en_una_ordinal_no_hay_aviso_de_atipicos() -> None:
    """Sin vallados ni atípicos en escala ordinal (Anexo A.5): no aplica."""
    assert outlier_count(SATISFACCION, TUKEY_1_5) == 0
    for clave in ("mediana", "moda", "minimo", "q3"):
        assert _de_atipicos(_medida(clave, SATISFACCION, TUKEY_1_5)) == [], clave


def test_lo_no_calculable_no_advierte() -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    for clave in SENSIBLES:
        resultado = _medida(clave, vacia, TUKEY_1_5)
        assert resultado.value is None and resultado.warnings == (), clave


# ─────────────────────────────── media próxima a cero ───────────────────────────────

#: x̄ = 0.2 y s² = 18.8 / 4 = 4.7: el error típico, √4.7 / √5 = 0.9695, supera a la media.
CASI_CERO = Variable(name="X", scale=Scale.METRIC, values=(-3.0, 1.0, 2.0, -1.0, 2.0))


def _de_media_cero(resultado: Result) -> list[str]:
    return [aviso for aviso in resultado.warnings if "próxima a cero" in aviso]


def test_el_cv_advierte_de_una_media_menor_que_su_error_tipico() -> None:
    resultado = cv(CASI_CERO)
    (aviso,) = _de_media_cero(resultado)
    assert "0.2" in aviso and "0.969536" in aviso
    assert resultado.value is not None  # advierte, no impide
    # Y conserva el aviso de |CV| > 100 %, que acompaña siempre a este: si |x̄| < s/√n, s/|x̄| > √n.
    assert any("100 %" in otro for otro in resultado.warnings)


def test_el_aviso_de_media_proxima_a_cero_tambien_con_la_base_poblacional() -> None:
    """El error típico usa siempre la desviación muestral (Anexo A.2), sea cual sea la base."""
    assert _de_media_cero(cv(CASI_CERO, CalcOptions(variance_basis=VarianceBasis.POPULATION)))


@pytest.mark.parametrize(
    "valores",
    [PUNTAJES, (10.0, 12.0), (1.0, 1.0, 1.0, 1.0, 100.0)],
    ids=["anexo_b1", "dos", "cv_grande"],
)
def test_el_cv_no_advierte_si_la_media_supera_su_error_tipico(valores: tuple[float, ...]) -> None:
    """Con 1, 1, 1, 1 y 100, el CV pasa del 100 % pero la media, 20.8, supera su error típico, 19.8."""
    assert _de_media_cero(cv(Variable(name="X", scale=Scale.METRIC, values=valores))) == []


def test_con_media_cero_el_cv_sigue_sin_calcularse() -> None:
    resultado = cv(Variable(name="X", scale=Scale.METRIC, values=(-2.0, -1.0, 1.0, 2.0)))
    assert resultado.value is None and "media vale cero" in (resultado.not_computable_reason or "")


def test_con_una_observacion_no_hay_error_tipico_con_que_comparar() -> None:
    """Con n = 1 el error típico no está definido: sin aviso, y el CV poblacional vale 0."""
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    resultado = cv(unica, CalcOptions(variance_basis=VarianceBasis.POPULATION))
    assert resultado.value == 0.0 and _de_media_cero(resultado) == []
