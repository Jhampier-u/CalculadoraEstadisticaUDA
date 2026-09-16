"""Límites de la doble precisión: el núcleo no se desborda ni pierde la precisión (Tabla 31).

Las propiedades de ``tests/property`` y los casos límite de la batería de
validación encontraron que, con magnitudes próximas a los límites de la doble
precisión, el núcleo levantaba excepciones sin controlar o devolvía infinitos y
ceros. Estas pruebas fijan cada corrección con un caso mínimo, en la parte rápida
de la suite.

Política común: si el valor exacto de una medida no cabe en la doble precisión
—supera 1.797693 × 10³⁰⁸ o, siendo distinto de cero, se redondearía a cero—, la
medida es no calculable y el motivo lo dice (RF-CAL-12). Lo que sí cabe se
calcula sin desbordamientos intermedios.

Escritas antes que la corrección.
"""

from __future__ import annotations

import math
from fractions import Fraction

import pytest

from core.boxplot import box_plot
from core.descriptive import cv, mean, median, standard_error, std_dev, total, value_range, variance
from core.explain import format_number
from core.frequency import frequency_table
from core.models import CalcOptions, DomainError, Scale, Variable, VarianceBasis
from core.position import iqr, quartile
from core.sampling import (
    margin_of_error_for_mean,
    margin_of_error_for_proportion,
    sample_size_for_mean,
    sample_size_for_proportion,
)

POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)
MAXIMO = 1.7976931348623157e308


def metrica(*valores: float) -> Variable:
    return Variable(name="X", scale=Scale.METRIC, values=valores)


def no_cabe(resultado: object) -> None:
    assert resultado.value is None  # type: ignore[attr-defined]
    assert "doble precisión" in (resultado.not_computable_reason or "")  # type: ignore[attr-defined]


# ─────────────────────────── sumas y medias ───────────────────────────


def test_la_suma_que_no_cabe_se_declara_no_calculable() -> None:
    no_cabe(total(metrica(1.5e308, 1.7e308)))


def test_la_media_se_calcula_aunque_la_suma_no_quepa() -> None:
    resultado = mean(metrica(1.5e308, 1.7e308))
    exacta = (Fraction(1.5e308) + Fraction(1.7e308)) / 2
    assert resultado.value == float(exacta)
    assert "3.2 × 10³⁰⁸" in resultado.explanation.substitution


def test_la_mediana_no_se_desborda_al_promediar() -> None:
    exacta = (Fraction(1.5e308) + Fraction(1.7e308)) / 2
    assert median(metrica(1.5e308, 1.7e308)).value == float(exacta)


# ─────────────────────────── dispersión ───────────────────────────


def test_la_desviacion_tipica_de_valores_enormes_conserva_la_precision() -> None:
    v = metrica(1e200, 2e200, 3e200)
    assert math.isclose(std_dev(v).value, 1e200, rel_tol=1e-15)  # type: ignore[arg-type]
    assert math.isclose(standard_error(v).value, 1e200 / math.sqrt(3), rel_tol=1e-15)  # type: ignore[arg-type]
    assert math.isclose(cv(v).value, 50.0, rel_tol=1e-14)  # type: ignore[arg-type]
    no_cabe(variance(v))


def test_la_desviacion_tipica_de_valores_diminutos_conserva_la_precision() -> None:
    v = metrica(1e-200, 2e-200, 3e-200)
    assert math.isclose(std_dev(v).value, 1e-200, rel_tol=1e-15)  # type: ignore[arg-type]
    assert math.isclose(std_dev(v, POBLACIONAL).value, 1e-200 * math.sqrt(2 / 3), rel_tol=1e-15)  # type: ignore[arg-type]
    # 10⁻⁴⁰⁰ se redondearía a cero, que es tanto como decir que los datos no varían.
    no_cabe(variance(v))


def test_la_desviacion_que_no_cabe_se_declara_no_calculable() -> None:
    no_cabe(std_dev(metrica(-MAXIMO, MAXIMO)))


def test_el_escalado_no_cambia_ni_un_bit_los_resultados_ordinarios() -> None:
    """Varianza de Puntaje por doble pasada corregida, antes de la corrección: 175.41847826086956."""
    puntajes = metrica(62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip
    assert variance(puntajes).value == 175.41847826086956
    assert std_dev(puntajes).value == math.sqrt(175.41847826086956)


# ─────────────────────────── posición ───────────────────────────


def test_los_cuartiles_interpolan_entre_extremos_opuestos_sin_desbordarse() -> None:
    v = metrica(-MAXIMO, MAXIMO)
    q1, q2, q3 = (quartile(v, k).value for k in (1, 2, 3))
    assert isinstance(q1, float) and isinstance(q3, float)
    assert math.isclose(q1, -MAXIMO / 2, rel_tol=1e-15)
    assert q2 == 0.0
    assert q3 == -q1


def test_el_rango_y_el_ric_que_no_caben_se_declaran_no_calculables() -> None:
    no_cabe(value_range(metrica(-MAXIMO, MAXIMO)))
    no_cabe(iqr(metrica(-MAXIMO, -1e308, 1e308, MAXIMO)))


# ─────────────────────────── tablas y cajas ───────────────────────────


def test_la_tabla_de_valores_diminutos_se_construye() -> None:
    tabla = frequency_table(metrica(1e-160, 2e-160, 3e-160))
    assert sum(clase.absolute for clase in tabla.classes) == 3
    assert tabla.classes[0].lower is not None and tabla.classes[0].lower <= 1e-160
    assert "× 10⁻¹⁶⁰" in tabla.classes[0].label


def test_la_tabla_de_valores_enormes_se_construye() -> None:
    tabla = frequency_table(metrica(1e300, 2e300, 3e300, 5e300))
    assert sum(clase.absolute for clase in tabla.classes) == 4
    assert all(math.isfinite(c.midpoint) for c in tabla.classes)  # type: ignore[arg-type]


def test_la_tabla_cuyo_recorrido_no_cabe_se_rechaza() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        frequency_table(metrica(-MAXIMO, MAXIMO))


def test_la_caja_cuyos_vallados_no_caben_se_rechaza() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        box_plot(metrica(-MAXIMO, 0.0, MAXIMO))


def test_la_caja_de_valores_enormes_se_dibuja() -> None:
    caja = box_plot(metrica(1e300, 2e300, 3e300, 4e300, 1e302))
    assert caja.outliers == (1e302,)


# ─────────────────────────── muestreo ───────────────────────────


def test_un_tamano_de_muestra_que_no_cabe_se_rechaza() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        sample_size_for_proportion(confidence=0.95, margin_of_error=1e-200)
    with pytest.raises(DomainError, match="doble precisión"):
        sample_size_for_mean(confidence=0.95, margin_of_error=1e-10, std_dev=1e300)


def test_la_muestra_corregida_nunca_supera_la_poblacion() -> None:
    """Contraejemplo de INV-10: con n₀ ≈ 10³² el redondeo dejaba n = N + 1 y FCP = √(−ε)."""
    calculo = sample_size_for_mean(
        confidence=0.765625, margin_of_error=0.75, std_dev=7342731874790055.0, population_size=5379
    )
    assert calculo.n <= 5379
    assert calculo.fpc is not None and calculo.fpc >= 0


def test_una_poblacion_mayor_que_la_doble_precision_no_desborda_la_correccion() -> None:
    sin_corregir = sample_size_for_proportion(confidence=0.95, margin_of_error=0.05)
    corregido = sample_size_for_proportion(
        confidence=0.95, margin_of_error=0.05, population_size=10**400
    )
    assert corregido.unrounded_n == sin_corregir.unrounded_n

    enorme = sample_size_for_proportion(
        confidence=0.95, margin_of_error=0.5 * 1.959963984540054 / 1e154
    )
    n_poblacion = 10**309
    corregido = sample_size_for_proportion(
        confidence=0.95, margin_of_error=enorme.margin_of_error, population_size=n_poblacion
    )
    n0 = Fraction(enorme.n0)
    assert corregido.unrounded_n == float(n0 * n_poblacion / (n_poblacion + n0 - 1))


def test_el_margen_con_una_muestra_mayor_que_la_doble_precision_se_calcula() -> None:
    proporcion = margin_of_error_for_proportion(confidence=0.95, sample_size=10**400)
    media = margin_of_error_for_mean(confidence=0.95, sample_size=10**400, std_dev=1.0)
    assert math.isclose(proporcion.margin_of_error, 0.5 * proporcion.z * 1e-200, rel_tol=1e-15)
    assert math.isclose(media.margin_of_error, media.z * 1e-200, rel_tol=1e-15)


# ─────────────────────────── presentación y entrada ───────────────────────────


@pytest.mark.parametrize(
    ("valor", "texto"),
    [
        (1.5e-160, "1.5 × 10⁻¹⁶⁰"),
        (-2.5e-8, "-2.5 × 10⁻⁸"),
        (5e-7, "5 × 10⁻⁷"),
        (1e308, "1 × 10³⁰⁸"),
        (9.603647051735306e17, "9.603647 × 10¹⁷"),
        (0.000001, "0.000001"),
        (123.456789123, "123.456789"),
        (-74.125, "-74.125"),
        (0.0, "0"),
    ],
)
def test_format_number_nunca_muestra_cero_ni_cientos_de_cifras(valor: float, texto: str) -> None:
    assert format_number(valor) == texto


def test_un_entero_que_no_cabe_en_la_doble_precision_se_rechaza_al_construir() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        Variable(name="X", scale=Scale.METRIC, values=(10**400,))


# ─────────────────────────── salvaguardas de cada camino ───────────────────────────


def test_la_desviacion_se_calcula_aunque_la_suma_de_los_datos_se_desborde() -> None:
    """fsum se desborda con 1.5e308 + 1.7e308: la dispersión se calcula escalada."""
    esperada = (1.7e308 - 1.5e308) / math.sqrt(2)
    assert math.isclose(std_dev(metrica(1.5e308, 1.7e308)).value, esperada, rel_tol=1e-15)  # type: ignore[arg-type]


def test_el_cv_y_el_error_tipico_que_no_caben_se_declaran_no_calculables() -> None:
    no_cabe(cv(metrica(-1e307, 1e307, 0.003)))  # s / x̄ · 100 ≈ 10³¹² %
    no_cabe(cv(metrica(-MAXIMO, MAXIMO, MAXIMO)))  # la propia desviación no cabe
    no_cabe(standard_error(metrica(-MAXIMO, MAXIMO, MAXIMO)))


def test_el_cv_con_una_media_que_se_redondea_a_cero_no_es_calculable() -> None:
    no_cabe(cv(metrica(5e-324, 5e-324, -5e-324)))


def test_la_alternativa_de_la_caja_avisa_si_sus_vallados_no_caben() -> None:
    """Con 1.5 × RIC los vallados caben; con 3 × RIC ya no."""
    caja = box_plot(metrica(-0.4 * MAXIMO, 0.0, 0.4 * MAXIMO))
    assert "no cabrían en doble precisión" in (caja.explanation.alternative or "")


def test_la_tabla_cuya_amplitud_o_cuyos_limites_no_caben_se_rechaza() -> None:
    with pytest.raises(DomainError, match="amplitud de clase supera"):
        frequency_table(metrica(0.0, 1.7e308))
    with pytest.raises(DomainError, match="límites de las clases superan"):
        frequency_table(metrica(0.95e308, 1.7e308))


def test_una_amplitud_menor_que_la_resolucion_de_los_datos_se_rechaza() -> None:
    """Hacia 10¹⁶ los dobles van de 2 en 2: una amplitud de 0.5 daría límites repetidos."""
    with pytest.raises(DomainError, match="resolución de la doble precisión"):
        frequency_table(metrica(1e16, 1e16 + 2), width=0.5)


def test_un_tamano_de_muestra_cuyo_cuadrado_se_desborda_se_rechaza() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        sample_size_for_mean(confidence=0.95, margin_of_error=1.0, std_dev=1e200)


def test_un_margen_de_error_que_no_cabe_se_rechaza() -> None:
    with pytest.raises(DomainError, match="doble precisión"):
        margin_of_error_for_mean(confidence=0.95, sample_size=1, std_dev=MAXIMO)
    with pytest.raises(DomainError, match="doble precisión"):
        margin_of_error_for_mean(confidence=0.95, sample_size=10**400, std_dev=5e-324)


@pytest.mark.parametrize(
    ("valor", "decimales", "texto"),
    [(1.5e20, 0, "2 × 10²⁰"), (74.0, 0, "74"), (3e-7, 3, "3 × 10⁻⁷")],
)
def test_format_number_con_pocos_decimales(valor: float, decimales: int, texto: str) -> None:
    assert format_number(valor, decimales) == texto
