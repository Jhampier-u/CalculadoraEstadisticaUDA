"""Tamaño de muestra y cálculo inverso del margen de error (Anexo A.6, Tabla 40).

Criterio de cierre de E-07: los cinco casos de la Tabla 40 se reproducen y el
invariante INV-10 se cumple para N entre 50 y 10 000 000.

**Por qué la Tabla 40 cambió en la ERS v1.2.** Hasta la v1.1, sus valores sin
redondear se habían calculado con z = 1.96, el valor redondeado de las tablas
impresas, aunque RF-MUE-03 y el Anexo A.6 exigen la normal tipificada inversa y
la propia tabla anotaba z = 1.959964. Con esa z, M-1 vale 384.145882 y no
384.160000; los tamaños exigidos no cambian. La discrepancia salió al
implementar este módulo, y la v1.2 enmendó el Anexo B.6.

Además de los literales de la tabla, los valores sin redondear se contrastan con
una implementación independiente de las fórmulas del Anexo A.6 con la z de SciPy.

Escritas antes que la implementación.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from scipy.stats import norm

from core.models import (
    DomainError,
    EstimatedParameter,
    MarginOfErrorCalculation,
    SampleSizeCalculation,
)
from core.sampling import (
    margin_of_error_for_mean,
    margin_of_error_for_proportion,
    sample_size_for_mean,
    sample_size_for_proportion,
    z_score,
)
from core.version import ENGINE_VERSION

N_POBLACION = 8500


def z_referencia(confianza: float) -> float:
    """z de SciPy: la referencia independiente con la que se contrasta."""
    return float(norm.ppf((1 + confianza) / 2))


def m1() -> SampleSizeCalculation:
    return sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=0.5)


def m2() -> SampleSizeCalculation:
    return sample_size_for_proportion(
        confidence=0.95, margin_of_error=0.05, proportion=0.5, population_size=N_POBLACION
    )


def m3() -> SampleSizeCalculation:
    return sample_size_for_mean(confidence=0.95, margin_of_error=2, std_dev=15)


def m4() -> SampleSizeCalculation:
    return sample_size_for_mean(
        confidence=0.95, margin_of_error=2, std_dev=15, population_size=N_POBLACION
    )


def m5() -> MarginOfErrorCalculation:
    return margin_of_error_for_proportion(confidence=0.95, sample_size=384, proportion=0.5)


# ─────────────────── Tabla 40, caso a caso ───────────────────


def test_m1_proporcion_con_poblacion_infinita() -> None:
    calculo = m1()
    assert calculo.n == 385
    assert round(calculo.z, 6) == 1.959964
    assert not calculo.fpc_applied
    assert calculo.parameter is EstimatedParameter.PROPORTION
    assert calculo.unrounded_n == pytest.approx(0.25 * (z_referencia(0.95) / 0.05) ** 2, rel=1e-12)


def test_m2_proporcion_con_poblacion_finita() -> None:
    calculo = m2()
    n0 = 0.25 * (z_referencia(0.95) / 0.05) ** 2
    assert calculo.n == 368
    assert calculo.fpc_applied
    assert calculo.n < 385
    assert calculo.unrounded_n == pytest.approx(
        n0 * N_POBLACION / (N_POBLACION + n0 - 1), rel=1e-12
    )


def test_m3_media_con_poblacion_infinita() -> None:
    calculo = m3()
    assert calculo.n == 217
    assert round(calculo.z, 6) == 1.959964
    assert not calculo.fpc_applied
    assert calculo.parameter is EstimatedParameter.MEAN
    assert calculo.unrounded_n == pytest.approx((z_referencia(0.95) * 15 / 2) ** 2, rel=1e-12)


def test_m4_media_con_poblacion_finita() -> None:
    calculo = m4()
    n0 = (z_referencia(0.95) * 15 / 2) ** 2
    assert calculo.n == 211
    assert calculo.fpc_applied
    assert calculo.n < 217
    assert calculo.unrounded_n == pytest.approx(
        n0 * N_POBLACION / (N_POBLACION + n0 - 1), rel=1e-12
    )


def test_m5_calculo_inverso_de_proporcion() -> None:
    calculo = m5()
    assert calculo.margin_of_error == pytest.approx(
        z_referencia(0.95) * math.sqrt(0.25 / 384), rel=1e-12
    )
    assert round(calculo.z, 6) == 1.959964


def test_m5_es_coherente_con_m1() -> None:
    """Con 384, una menos de las 385 que pide M-1, el margen supera por poco el 5 %."""
    assert m5().margin_of_error > 0.05
    con_385 = margin_of_error_for_proportion(confidence=0.95, sample_size=385, proportion=0.5)
    assert con_385.margin_of_error <= 0.05


@pytest.mark.parametrize(
    ("caso", "esperado"),
    [("M-1", 384.145882), ("M-2", 367.576987), ("M-3", 216.082059), ("M-4", 210.749306),
     ("M-5", 0.050009)],
)  # fmt: skip
def test_valores_sin_redondear_de_la_tabla_40(caso: str, esperado: float) -> None:
    """Tabla 40 de la ERS v1.2, hasta el sexto decimal. Con z = 1.96 no saldrían."""
    valor = {
        "M-1": lambda: m1().unrounded_n,
        "M-2": lambda: m2().unrounded_n,
        "M-3": lambda: m3().unrounded_n,
        "M-4": lambda: m4().unrounded_n,
        "M-5": lambda: m5().margin_of_error,
    }[caso]()
    assert round(valor, 6) == esperado


# ─────────────────── la puntuación z (RF-MUE-02, RF-MUE-03) ───────────────────


@pytest.mark.parametrize("confianza", [0.50, 0.80, 0.85, 0.90, 0.95, 0.98, 0.99, 0.999])
def test_z_procede_de_la_normal_tipificada_inversa(confianza: float) -> None:
    assert z_score(confianza) == pytest.approx(z_referencia(confianza), rel=1e-14)


def test_z_admite_un_nivel_arbitrario_dentro_del_rango() -> None:
    assert z_score(0.9123) == pytest.approx(z_referencia(0.9123), rel=1e-14)


def test_z_no_se_lee_de_una_tabla() -> None:
    """El error que tenía la Tabla 40 hasta la ERS v1.1."""
    assert z_score(0.95) != 1.96


@pytest.mark.parametrize("confianza", [0.4999, 0.9991, 1.0, 0.0, -0.95, 95.0, math.nan])
def test_un_nivel_de_confianza_fuera_de_rango_se_rechaza(confianza: float) -> None:
    with pytest.raises(DomainError, match=r"0\.50 y 0\.999"):
        z_score(confianza)


# ─────────────────── corrección por población finita ───────────────────


@pytest.mark.parametrize("confianza", [0.80, 0.95, 0.99])
@pytest.mark.parametrize("margen", [0.01, 0.05, 0.1])
@pytest.mark.parametrize("p", [0.1, 0.5, 0.7])
@pytest.mark.parametrize("poblacion", [50, 1000, 123_457])
def test_la_correccion_coincide_con_la_forma_cerrada_de_cochran(
    confianza: float, margen: float, p: float, poblacion: int
) -> None:
    """Anexo A.6: n₀N/(N + n₀ − 1) = z²pqN / [E²(N − 1) + z²pq]."""
    calculo = sample_size_for_proportion(
        confidence=confianza, margin_of_error=margen, proportion=p, population_size=poblacion
    )
    z, q = calculo.z, 1 - p
    cerrada = z * z * p * q * poblacion / (margen * margen * (poblacion - 1) + z * z * p * q)
    assert calculo.unrounded_n == pytest.approx(cerrada, rel=1e-12)


def _poblaciones() -> list[int]:
    """N entre 50 y 10 000 000, en progresión geométrica y con los dos extremos."""
    return sorted({round(50 * (200_000 ** (i / 300))) for i in range(301)} | {50, 10_000_000})


@pytest.mark.parametrize(
    "calcular",
    [
        lambda n: sample_size_for_proportion(
            confidence=0.95, margin_of_error=0.05, population_size=n
        ),
        lambda n: sample_size_for_mean(
            confidence=0.95, margin_of_error=2, std_dev=15, population_size=n
        ),
    ],
    ids=["proporcion", "media"],
)
def test_invariante_inv10(calcular: object) -> None:
    """INV-10: el corregido nunca supera al no corregido y tiende a él cuando N crece."""
    calculos = [calcular(n) for n in _poblaciones()]  # type: ignore[operator]
    sin_corregir = calculos[0].n0
    anteriores = 0.0
    for calculo in calculos:
        assert calculo.unrounded_n <= sin_corregir
        assert calculo.n <= math.ceil(sin_corregir)
        assert calculo.unrounded_n >= anteriores
        anteriores = calculo.unrounded_n
    assert calculos[-1].unrounded_n == pytest.approx(sin_corregir, rel=1e-4)
    assert calculos[-1].n == math.ceil(sin_corregir)


def test_el_factor_de_correccion_acompana_al_resultado_corregido() -> None:
    """Anexo A.6: FCP = √[(N − n)/(N − 1)], con el tamaño exigido."""
    calculo = m2()
    assert calculo.fpc == pytest.approx(
        math.sqrt((N_POBLACION - calculo.n) / (N_POBLACION - 1)), rel=1e-15
    )


def test_sin_poblacion_no_hay_correccion_ni_factor() -> None:
    calculo = m1()
    assert calculo.population_size is None
    assert calculo.fpc is None
    assert calculo.unrounded_n == calculo.n0


def test_la_correccion_aplicada_queda_dicha_en_el_convenio() -> None:
    """RF-MUE-06: señalar de forma visible si se ha aplicado.

    La revisión E-28 vio que esta prueba no distinguía: buscaba «población finita», que también
    dice el convenio de M-1, sin corrección. Ahora cada caso tiene que decir lo suyo y no lo otro.
    """
    con_correccion, sin_correccion = m2().explanation.convention, m1().explanation.convention
    aplicada = "Corrección por población finita de Cochran aplicada, con N = "
    no_aplicada = (
        "Sin corrección por población finita: no se ha indicado el tamaño de la población."
    )
    assert aplicada in con_correccion and no_aplicada not in con_correccion
    assert no_aplicada in sin_correccion and aplicada not in sin_correccion


# ─────────────────── reglas del prompt E-07 ───────────────────


def test_el_tamano_es_siempre_el_entero_superior() -> None:
    """RF-MUE-05."""
    for calculo in (m1(), m2(), m3(), m4()):
        assert calculo.n == math.ceil(calculo.unrounded_n)


def test_se_advierte_cuando_la_muestra_supera_la_mitad_de_la_poblacion() -> None:
    """RF-MUE-07 y CU-07 E2: se calcula igualmente, pero conviene plantearse un censo."""
    calculo = sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, population_size=300)
    assert calculo.n > 150
    assert any("50 %" in aviso and "censo" in aviso for aviso in calculo.warnings)


def test_por_debajo_de_la_mitad_no_se_advierte() -> None:
    assert not any("50 %" in aviso for aviso in m2().warnings)


def test_sin_estimacion_de_p_se_usa_0_5_y_se_explica_por_que() -> None:
    """RF-MUE-08 y CU-07 4a."""
    calculo = sample_size_for_proportion(confidence=0.95, margin_of_error=0.05)
    assert calculo.proportion == 0.5
    assert calculo.n == 385
    assert "maximiza" in calculo.explanation.convention


def test_p_igual_a_0_5_es_la_opcion_mas_conservadora() -> None:
    maximo = m1().unrounded_n
    for i in range(1, 20):
        otro = sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=i / 20)
        assert otro.unrounded_n <= maximo


@pytest.mark.parametrize("margen", [0.0, -0.05, 1.0, 1.5])
def test_un_margen_de_proporcion_fuera_de_rango_se_rechaza_con_el_rango(margen: float) -> None:
    """CU-07 E1 y Anexo B.7: se rechaza indicando el rango admisible."""
    with pytest.raises(DomainError, match="entre 0 y 1"):
        sample_size_for_proportion(confidence=0.95, margin_of_error=margen)


@pytest.mark.parametrize("margen", [0.0, -2.0])
def test_un_margen_de_media_nulo_o_negativo_se_rechaza_con_el_rango(margen: float) -> None:
    with pytest.raises(DomainError, match="mayor que 0"):
        sample_size_for_mean(confidence=0.95, margin_of_error=margen, std_dev=15)


@pytest.mark.parametrize("p", [0.0, 1.0, -0.1, 1.5])
def test_una_proporcion_estimada_fuera_de_rango_se_rechaza(p: float) -> None:
    with pytest.raises(DomainError, match="entre 0 y 1"):
        sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=p)


@pytest.mark.parametrize("s", [0.0, -1.0])
def test_una_desviacion_tipica_no_positiva_se_rechaza(s: float) -> None:
    with pytest.raises(DomainError, match="desviación típica"):
        sample_size_for_mean(confidence=0.95, margin_of_error=2, std_dev=s)


@pytest.mark.parametrize("poblacion", [1, 0, -5])
def test_una_poblacion_menor_que_dos_se_rechaza(poblacion: int) -> None:
    with pytest.raises(DomainError, match="población"):
        sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, population_size=poblacion)


def test_una_poblacion_no_entera_se_rechaza() -> None:
    with pytest.raises(DomainError, match="entero"):
        sample_size_for_proportion(
            confidence=0.95,
            margin_of_error=0.05,
            population_size=8500.5,  # type: ignore[arg-type]
        )


def test_un_margen_no_finito_se_rechaza() -> None:
    with pytest.raises(DomainError):
        sample_size_for_mean(confidence=0.95, margin_of_error=math.inf, std_dev=15)


# ─────────────────── cálculo inverso ───────────────────


def test_inverso_de_media_es_coherente_con_m3() -> None:
    con_217 = margin_of_error_for_mean(confidence=0.95, sample_size=217, std_dev=15)
    con_216 = margin_of_error_for_mean(confidence=0.95, sample_size=216, std_dev=15)
    assert con_217.margin_of_error <= 2 < con_216.margin_of_error
    assert con_217.parameter is EstimatedParameter.MEAN


def test_inverso_con_poblacion_finita_multiplica_por_el_factor() -> None:
    infinita = margin_of_error_for_proportion(confidence=0.95, sample_size=368, proportion=0.5)
    finita = margin_of_error_for_proportion(
        confidence=0.95, sample_size=368, proportion=0.5, population_size=N_POBLACION
    )
    factor = math.sqrt((N_POBLACION - 368) / (N_POBLACION - 1))
    assert finita.fpc_applied
    assert not infinita.fpc_applied
    assert finita.fpc == pytest.approx(factor, rel=1e-15)
    assert finita.margin_of_error == pytest.approx(infinita.margin_of_error * factor, rel=1e-12)


def test_un_censo_no_tiene_error_de_muestreo() -> None:
    censo = margin_of_error_for_mean(
        confidence=0.95, sample_size=500, std_dev=15, population_size=500
    )
    assert censo.margin_of_error == 0.0


def test_inverso_rechaza_una_muestra_mayor_que_la_poblacion() -> None:
    with pytest.raises(DomainError, match="población"):
        margin_of_error_for_proportion(confidence=0.95, sample_size=501, population_size=500)


@pytest.mark.parametrize("n", [0, -3])
def test_inverso_rechaza_tamanos_no_positivos(n: int) -> None:
    with pytest.raises(DomainError, match="tamaño de muestra"):
        margin_of_error_for_mean(confidence=0.95, sample_size=n, std_dev=15)


@pytest.mark.parametrize("poblacion", [None, 2000])
def test_ida_y_vuelta_con_el_tamano_exigido_se_alcanza_el_margen(poblacion: int | None) -> None:
    for margen in (0.01, 0.03, 0.05, 0.1):
        n = sample_size_for_proportion(
            confidence=0.9, margin_of_error=margen, population_size=poblacion
        ).n
        vuelta = margin_of_error_for_proportion(
            confidence=0.9, sample_size=n, population_size=poblacion
        )
        assert vuelta.margin_of_error <= margen * (1 + 1e-12)


# ─────────────────── explicación (PR-2, RF-MUE-04) ───────────────────


def test_el_tamano_lleva_explicacion_completa_y_version_del_motor() -> None:
    for calculo in (m1(), m2(), m3(), m4()):
        explicacion = calculo.explanation
        assert explicacion.definition.strip()
        assert explicacion.formula_latex.strip()
        assert explicacion.convention.strip()
        assert explicacion.substitution.strip()
        assert explicacion.reference.strip()
        assert calculo.engine_version == ENGINE_VERSION


def test_la_sustitucion_muestra_z_y_permite_rehacer_el_calculo() -> None:
    sustitucion = m2().explanation.substitution
    for fragmento in ("1.959964", "0.05", "8500", "368"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_el_convenio_dice_que_z_no_sale_de_una_tabla() -> None:
    assert "normal tipificada inversa" in m1().explanation.convention


def test_con_poblacion_la_alternativa_da_el_tamano_sin_corregir() -> None:
    assert "385" in (m2().explanation.alternative or "")


def test_el_inverso_lleva_explicacion_y_muestra_el_margen() -> None:
    calculo = m5()
    assert calculo.explanation.formula_latex.strip()
    assert "384" in calculo.explanation.substitution
    assert calculo.engine_version == ENGINE_VERSION


# ─────────────────── el tipo no admite cálculos imposibles ───────────────────


def test_un_tamano_que_no_es_el_entero_superior_se_rechaza() -> None:
    with pytest.raises(DomainError, match="entero superior"):
        replace(m1(), n=384)


def test_una_proporcion_sin_p_se_rechaza() -> None:
    with pytest.raises(DomainError, match="proporción"):
        replace(m1(), proportion=None)


def test_una_correccion_que_aumenta_el_tamano_se_rechaza() -> None:
    """INV-10 comprobado en el propio tipo."""
    calculo = m2()
    mayor = calculo.n0 + 1
    with pytest.raises(DomainError, match="INV-10"):
        replace(calculo, unrounded_n=mayor, n=math.ceil(mayor))


def test_una_media_sin_desviacion_tipica_se_rechaza() -> None:
    with pytest.raises(DomainError, match="desviación típica"):
        replace(m3(), std_dev=None)


def test_sin_poblacion_no_puede_haber_factor_de_correccion() -> None:
    with pytest.raises(DomainError, match="población"):
        replace(m1(), fpc=0.5)


def test_con_poblacion_el_factor_de_correccion_es_obligatorio() -> None:
    with pytest.raises(DomainError, match="factor"):
        replace(m2(), fpc=None)


def test_un_margen_alcanzable_negativo_no_se_puede_construir() -> None:
    with pytest.raises(DomainError, match="negativo"):
        replace(m5(), margin_of_error=-0.01)


def test_con_un_margen_enorme_la_correccion_tampoco_aumenta_el_tamano() -> None:
    """Si n₀ < 1, n₀N/(N + n₀ − 1) superaría a n₀: la fórmula supone n₀ ≥ 1.

    Basta una observación en cualquier caso, así que la corrección no se deja
    aumentar el tamaño y se mantiene INV-10.
    """
    calculo = sample_size_for_proportion(
        confidence=0.95, margin_of_error=0.9, proportion=0.1, population_size=100
    )
    assert calculo.n0 < 1
    assert calculo.unrounded_n <= calculo.n0
    assert calculo.n == 1
