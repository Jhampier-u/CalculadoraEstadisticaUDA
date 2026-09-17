"""Medidas de tendencia central y dispersión, contrastadas con el Anexo B.2.

El criterio de cierre de E-03 es literal: todos los valores de la Tabla 36 de la
ERS deben reproducirse hasta el sexto decimal, en las dos bases de varianza.
Estas pruebas se escribieron antes que la implementación.

Dos pruebas merecen más atención que las demás, y ninguna comprueba un valor de
la tabla:

* :func:`test_la_varianza_sobrevive_a_la_cancelacion_catastrofica` descarta la
  fórmula por suma de cuadrados sin centrar, y además verifica que el caso de
  prueba sigue siendo exigente: comprueba que esa fórmula falla de verdad.
* :func:`test_una_traslacion_no_altera_la_varianza` fija la exactitud bajo
  traslaciones de hasta 10¹². Es la que obligó a descartar el algoritmo de
  Welford; el razonamiento está en la cabecera de :mod:`core.descriptive`.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import pytest

from core.catalog import measure_info
from core.descriptive import (
    MEASURES,
    compute,
    count,
    cv,
    kurtosis,
    mean,
    median,
    missing_count,
    mode,
    skewness,
    standard_error,
    std_dev,
    total,
    value_range,
    variance,
)
from core.models import (
    CalcOptions,
    DomainError,
    QuantileInterpolation,
    Result,
    Scale,
    Variable,
    VarianceBasis,
)
from core.version import ENGINE_VERSION

# ─────────────────────────── datos del Anexo B ───────────────────────────

#: Los 24 puntajes del Anexo B.1. Contienen una moda clara (68, tres veces),
#: un valor atípico detectable (32) y un n par, que ejercita la mediana.
PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip

#: Las 24 facultades del Anexo B.1, para la moda de una variable nominal.
FACULTADES: tuple[str, ...] = (
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
)  # fmt: skip

MUESTRAL = CalcOptions()
POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)


@pytest.fixture
def puntaje() -> Variable:
    return Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES, unit="puntos")


@pytest.fixture
def facultad() -> Variable:
    return Variable(name="Facultad", scale=Scale.NOMINAL, values=FACULTADES)


def redondeado(resultado: Result) -> float:
    """El valor con seis decimales, que es la precisión que exige el Anexo B."""
    assert isinstance(resultado.value, float), f"{resultado.key} no devolvió un escalar"
    return round(resultado.value, 6)


# ─────────────────── Tabla 36: los valores esperados, uno a uno ───────────────────


def test_recuento_de_casos_validos(puntaje: Variable) -> None:
    assert count(puntaje).value == 24


def test_recuento_de_casos_omitidos(puntaje: Variable) -> None:
    assert missing_count(puntaje).value == 0


def test_suma(puntaje: Variable) -> None:
    assert redondeado(total(puntaje)) == 1779.0


def test_media_aritmetica(puntaje: Variable) -> None:
    assert redondeado(mean(puntaje)) == 74.125000


def test_mediana(puntaje: Variable) -> None:
    """n = 24 es par: la mediana es la media de x₍12₎ = 73 y x₍13₎ = 74."""
    assert redondeado(median(puntaje)) == 73.500000


def test_la_mediana_lleva_su_posicion_y_los_valores_que_promedia(puntaje: Variable) -> None:
    """E-22 y RF-EXP-04: posición (n + 1)/2 = 12.5, a medio camino entre x₍12₎ y x₍13₎."""
    assert median(puntaje).explanation.quantile_step == QuantileInterpolation(
        order=0.5,
        formula_position=12.5,
        position=12.5,
        lower_rank=12,
        lower_value=73.0,
        upper_rank=13,
        upper_value=74.0,
        fraction=0.5,
    )


def test_con_n_impar_la_mediana_es_una_posicion_exacta() -> None:
    edades = Variable(name="Edad", scale=Scale.METRIC, values=(19, 21, 22, 20, 23))
    assert median(edades).explanation.quantile_step == QuantileInterpolation(
        order=0.5,
        formula_position=3.0,
        position=3.0,
        lower_rank=3,
        lower_value=21.0,
        upper_rank=3,
        upper_value=21.0,
        fraction=0.0,
    )


def test_las_medidas_que_no_ordenan_no_llevan_posicion(puntaje: Variable) -> None:
    for resultado in (mean(puntaje), variance(puntaje), mode(puntaje), value_range(puntaje)):
        assert resultado.explanation.quantile_step is None, resultado.key


def test_moda(puntaje: Variable) -> None:
    """Distribución unimodal: el 68 aparece tres veces."""
    assert mode(puntaje).value == (68.0,)


def test_varianza_muestral(puntaje: Variable) -> None:
    assert redondeado(variance(puntaje, MUESTRAL)) == 175.418478


def test_desviacion_tipica_muestral(puntaje: Variable) -> None:
    assert redondeado(std_dev(puntaje, MUESTRAL)) == 13.244564


def test_varianza_poblacional(puntaje: Variable) -> None:
    assert redondeado(variance(puntaje, POBLACIONAL)) == 168.109375


def test_desviacion_tipica_poblacional(puntaje: Variable) -> None:
    assert redondeado(std_dev(puntaje, POBLACIONAL)) == 12.965700


def test_rango(puntaje: Variable) -> None:
    """R = 95 − 32."""
    assert redondeado(value_range(puntaje)) == 63.0


def test_coeficiente_de_variacion(puntaje: Variable) -> None:
    """Sobre la desviación muestral, expresado en porcentaje."""
    assert redondeado(cv(puntaje)) == 17.867877


def test_error_tipico_de_la_media(puntaje: Variable) -> None:
    assert redondeado(standard_error(puntaje)) == 2.703535


def test_coeficiente_de_asimetria(puntaje: Variable) -> None:
    """Asimetría negativa, causada por el valor atípico 32 (Tabla 36)."""
    assert redondeado(skewness(puntaje)) == -1.098989


def test_coeficiente_de_curtosis(puntaje: Variable) -> None:
    """Exceso de curtosis (Tabla 36)."""
    assert redondeado(kurtosis(puntaje)) == 2.388923


# ─────────────────── asimetría y curtosis: el Anexo A.7 ───────────────────


def test_la_forma_usa_siempre_el_estimador_sesgado(puntaje: Variable) -> None:
    """Anexo A.7: momentos divididos entre n, sea cual sea la base de la varianza del convenio."""
    for medida in (skewness, kurtosis):
        assert medida(puntaje, POBLACIONAL).value == medida(puntaje, MUESTRAL).value


#: g₁ de 1, 2 y 6 en aritmética exacta: 6 / (14/3)^(3/2) = 9√42 / 98 = 0.59517006413949736…
G1_DE_1_2_6 = 0.5951700641394974

#: Los resultados que pasan por la raíz y por varias divisiones acumulan unos pocos redondeos de
#: medio ulp (2⁻⁵³ ≈ 1.1 × 10⁻¹⁶) cada uno: 10⁻¹⁴ es una cota holgada, y un error de algoritmo se
#: mide en cifras, no en ulp.
REDONDEO = 1e-14


def test_la_forma_se_calcula_con_los_momentos_centrales_divididos_entre_n() -> None:
    """Con 1, 2 y 6: x̄ = 3, m₂ = 14/3, m₃ = 6 y m₄ = 98/3, en aritmética exacta.

    g₁ = m₃ / m₂^(3/2) y g₂ = m₄ / m₂² − 3 = (98/3) / (14/3)² − 3 = −1.5, que se obtiene exacto.
    """
    variable = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 6.0))
    assert skewness(variable).value == pytest.approx(G1_DE_1_2_6, rel=REDONDEO)
    assert kurtosis(variable).value == -1.5


def test_con_dos_valores_distintos_la_asimetria_es_cero_y_la_curtosis_menos_dos() -> None:
    """Dos observaciones simétricas respecto de su media: m₃ = 0 y m₄ = m₂²."""
    variable = Variable(name="X", scale=Scale.METRIC, values=(1.0, 3.0))
    assert skewness(variable).value == 0.0
    assert kurtosis(variable).value == -2.0


@pytest.mark.parametrize("medida", [skewness, kurtosis], ids=["asimetria", "curtosis"])
@pytest.mark.parametrize(
    "valores", [(5.0,), (7.0, 7.0, 7.0), (0.1, 0.1, 0.1)], ids=["una", "iguales", "decimales"]
)
def test_sin_variacion_la_forma_no_es_calculable(
    medida: Callable[[Variable], Result], valores: tuple[float, ...]
) -> None:
    """m₂ = 0: el coeficiente exigiría dividir entre cero.

    Con 0.1 repetido tres veces, la media en coma flotante no tiene por qué ser exactamente 0.1:
    las desviaciones que quedarían serían ruido de redondeo, no variación de los datos.
    """
    resultado = medida(Variable(name="X", scale=Scale.METRIC, values=valores))
    assert resultado.value is None
    assert "m₂ = 0" in (resultado.not_computable_reason or "")


@pytest.mark.parametrize("desplazamiento", [1e3, 1e6, 1e9, 1e12])
def test_una_traslacion_no_altera_la_forma(desplazamiento: float) -> None:
    """INV-6 en los momentos de orden 3 y 4, con la tolerancia de la prueba de la varianza.

    Con los datos desplazados, la media tiene error de redondeo; sin corregirlo, se propaga a
    los momentos de orden 3 y 4 multiplicado por la desviación típica.
    """
    base = Variable(name="Base", scale=Scale.METRIC, values=PUNTAJES)
    desplazada = Variable(
        name="Desplazada", scale=Scale.METRIC, values=tuple(v + desplazamiento for v in PUNTAJES)
    )
    assert skewness(desplazada).value == pytest.approx(skewness(base).value, rel=1e-14)
    assert kurtosis(desplazada).value == pytest.approx(kurtosis(base).value, rel=1e-14)


def test_negar_los_datos_cambia_el_signo_de_la_asimetria_y_no_la_curtosis(
    puntaje: Variable,
) -> None:
    negada = Variable(name="Negada", scale=Scale.METRIC, values=tuple(-v for v in PUNTAJES))
    assert skewness(negada).value == -skewness(puntaje).value  # type: ignore[operator]
    assert kurtosis(negada).value == kurtosis(puntaje).value


def test_la_forma_de_valores_extremos_no_se_desborda() -> None:
    """Con −M, M y M, siendo M el mayor doble: g₁ = −1/√2 y g₂ = −1.5, sin desbordamiento."""
    maximo = 1.7976931348623157e308
    variable = Variable(name="X", scale=Scale.METRIC, values=(-maximo, maximo, maximo))
    assert skewness(variable).value == pytest.approx(-1 / math.sqrt(2), rel=REDONDEO)
    assert kurtosis(variable).value == pytest.approx(-1.5, rel=REDONDEO)
    diminutos = Variable(name="X", scale=Scale.METRIC, values=(1e-300, 2e-300, 6e-300))
    assert skewness(diminutos).value == pytest.approx(G1_DE_1_2_6, rel=REDONDEO)
    assert kurtosis(diminutos).value == pytest.approx(-1.5, rel=REDONDEO)


def test_la_forma_explica_el_convenio_la_sustitucion_y_la_alternativa(puntaje: Variable) -> None:
    """RF-EXP-02, RF-EXP-03 y RF-EXP-05: estimador sesgado, momentos con los valores reales
    abreviados y lo que daría el estimador corregido por sesgo (Excel y SPSS)."""
    asimetria = skewness(puntaje).explanation
    assert "sesgado" in asimetria.convention and "entre n" in asimetria.convention
    for fragmento in (
        "x̄ = 74.125",
        "(62 − 74.125)³",
        "enumeración abreviada",
        "m₂ = 4034.625 / 24 = 168.109375",
        "-1.098989",
    ):
        assert fragmento in asimetria.substitution, (
            f"falta {fragmento!r} en: {asimetria.substitution}"
        )
    assert "G₁" in (asimetria.alternative or "") and "-1.173654" in (asimetria.alternative or "")

    curtosis = kurtosis(puntaje).explanation
    assert "sesgado" in curtosis.convention and "normal" in curtosis.convention
    for fragmento in ("(62 − 74.125)⁴", "168.109375", "2.388923"):
        assert fragmento in curtosis.substitution, (
            f"falta {fragmento!r} en: {curtosis.substitution}"
        )
    assert "G₂" in (curtosis.alternative or "") and "3.271928" in (curtosis.alternative or "")


def test_con_pocos_datos_el_estimador_corregido_no_esta_definido() -> None:
    """G₁ exige n ≥ 3 y G₂, n ≥ 4: la alternativa lo dice en lugar de dar un número."""
    dos = Variable(name="X", scale=Scale.METRIC, values=(1.0, 3.0))
    tres = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 6.0))
    assert "n ≥ 3" in (skewness(dos).explanation.alternative or "")
    assert "n ≥ 4" in (kurtosis(tres).explanation.alternative or "")
    assert any("n < 5" in aviso for aviso in skewness(tres).warnings)


# ─────────────────── el algoritmo de la varianza ───────────────────


def test_la_varianza_sobrevive_a_la_cancelacion_catastrofica() -> None:
    """La fórmula prohibida frente a la que se ha implementado.

    Cuatro valores enormes cuyas desviaciones respecto de la media son 6, 3, 3 y
    6, de modo que la varianza muestral vale exactamente 90 / 3 = 30. Los valores
    rondan 1e9, así que la suma de sus cuadrados ronda 4e18: en doble precisión,
    la unidad en el último lugar de esa magnitud es de varios centenares, y los
    90 que buscamos desaparecen por completo.

    La fórmula ingenua no da un resultado «algo peor»: da basura, a veces
    negativa. Es exactamente lo que detectan los conjuntos NumAcc del NIST.
    """
    valores = (1e9 + 4, 1e9 + 7, 1e9 + 13, 1e9 + 16)
    variable = Variable(name="Grande", scale=Scale.METRIC, values=valores)

    assert variance(variable, MUESTRAL).value == pytest.approx(30.0, abs=1e-9)

    # Y la comprobación que da sentido a la prueba: la fórmula prohibida falla aquí.
    n = len(valores)
    suma = math.fsum(valores)
    suma_cuadrados = math.fsum(v * v for v in valores)
    ingenua = (suma_cuadrados - suma * suma / n) / (n - 1)
    assert abs(ingenua - 30.0) > 1.0, (
        "La fórmula por suma de cuadrados debería fallar con estos datos. Si no "
        "falla, el caso de prueba ha dejado de ser exigente y hay que endurecerlo."
    )


@pytest.mark.parametrize("desplazamiento", [1e3, 1e6, 1e9, 1e12])
def test_una_traslacion_no_altera_la_varianza(desplazamiento: float) -> None:
    """Invariante INV-6, y la prueba clásica de estabilidad numérica.

    La tolerancia es exigente a propósito. Con el algoritmo de Welford que
    prescribía RF-CAL-06 esta prueba fallaba ya a partir de 1e6, y a 1e12
    conservaba menos de seis dígitos; con la doble pasada corregida el resultado
    es exacto. Si alguien vuelve a Welford, esta prueba se pone en rojo, que es
    justo lo que debe pasar.
    """
    base = Variable(name="Base", scale=Scale.METRIC, values=PUNTAJES)
    desplazada = Variable(
        name="Desplazada",
        scale=Scale.METRIC,
        values=tuple(v + desplazamiento for v in PUNTAJES),
    )
    assert variance(desplazada, MUESTRAL).value == pytest.approx(
        variance(base, MUESTRAL).value, rel=1e-14
    )


def test_la_varianza_nunca_es_negativa_con_datos_casi_constantes() -> None:
    """Invariante INV-3. Es el síntoma clásico de la cancelación catastrófica."""
    casi_constante = Variable(
        name="X", scale=Scale.METRIC, values=tuple(1e8 + (i % 2) * 1e-6 for i in range(50))
    )
    resultado = variance(casi_constante, MUESTRAL)
    assert isinstance(resultado.value, float)
    assert resultado.value >= 0.0


def test_las_dos_bases_guardan_la_relacion_esperada(puntaje: Variable) -> None:
    """Invariante INV-9: σ / s = √((n − 1) / n). Detecta confundir las bases."""
    muestral = std_dev(puntaje, MUESTRAL).value
    poblacional = std_dev(puntaje, POBLACIONAL).value
    assert isinstance(muestral, float)
    assert isinstance(poblacional, float)
    assert poblacional < muestral
    assert poblacional / muestral == pytest.approx(math.sqrt(23 / 24), rel=1e-12)


def test_el_orden_de_entrada_no_altera_ningun_resultado(puntaje: Variable) -> None:
    """Invariante INV-8, y también PR-1: el determinismo no depende del orden."""
    revuelto = Variable(name="Puntaje", scale=Scale.METRIC, values=tuple(reversed(PUNTAJES)))
    for medida in TODAS_LAS_METRICAS:
        original = medida(puntaje).value
        alterado = medida(revuelto).value
        assert isinstance(original, float)
        assert alterado == pytest.approx(original, rel=1e-12), (
            f"{medida.__name__} depende del orden"
        )


def test_no_hay_redondeo_intermedio(puntaje: Variable) -> None:
    """RF-CAL-11: los decimales son de presentación, no de cálculo."""
    con_cero_decimales = variance(puntaje, CalcOptions(decimals=0))
    assert con_cero_decimales.value == pytest.approx(175.41847826086956, rel=1e-15)


# ─────────────────── la moda ───────────────────


def test_la_moda_devuelve_todos_los_valores_empatados() -> None:
    """RF-CAL-07: una distribución bimodal tiene dos modas, no una."""
    bimodal = Variable(name="X", scale=Scale.METRIC, values=(1.0, 1.0, 2.0, 2.0, 3.0))
    assert mode(bimodal).value == (1.0, 2.0)


def test_sin_moda_cuando_todas_las_frecuencias_valen_uno() -> None:
    """El fallo típico es devolver el primer valor. Aquí no hay moda y se dice."""
    resultado = mode(Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 3.0)))
    assert resultado.value == ()
    assert any("sin moda" in aviso.lower() for aviso in resultado.warnings)


def test_sin_moda_tambien_se_advierte_de_la_muestra_pequena() -> None:
    """Tabla 31, valores ausentes mayoritarios: todo resultado calculado con n < 5 lo advierte."""
    resultado = mode(Variable(name="X", scale=Scale.METRIC, values=(None, 4.0, None, 6.0, 8.0)))
    assert any("n < 5" in aviso for aviso in resultado.warnings)


def test_la_moda_de_una_variable_nominal_es_una_categoria(facultad: Variable) -> None:
    """Anexo B.5: la moda de Facultad es Administración, con frecuencia 8."""
    assert mode(facultad).value == ("Administración",)


def test_la_moda_es_determinista_ante_empates() -> None:
    """Con empate, el orden de salida no puede depender del orden de entrada."""
    uno = Variable(name="X", scale=Scale.NOMINAL, values=("b", "b", "a", "a", "c"))
    otro = Variable(name="X", scale=Scale.NOMINAL, values=("a", "c", "b", "a", "b"))
    assert mode(uno).value == mode(otro).value == ("a", "b")


# ─────────────────── casos límite de la Tabla 31 ───────────────────


def test_un_conjunto_sin_valores_validos_no_es_calculable() -> None:
    """RF-CAL-12: nunca cero, nunca una excepción sin controlar."""
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    resultado = mean(vacia)
    assert resultado.value is None
    assert resultado.is_computable is False
    assert "válido" in (resultado.not_computable_reason or "")


def test_una_variable_sin_ninguna_celda_no_es_calculable() -> None:
    resultado = mean(Variable(name="X", scale=Scale.METRIC, values=()))
    assert resultado.value is None


def test_con_una_sola_observacion_la_varianza_muestral_no_es_calculable() -> None:
    """Tabla 31. Requiere n ≥ 2 y el sistema lo explica en lugar de fallar."""
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    resultado = variance(unica, MUESTRAL)
    assert resultado.value is None
    assert "2" in (resultado.not_computable_reason or "")


def test_con_una_sola_observacion_la_varianza_poblacional_vale_cero() -> None:
    """Tabla 31: la poblacional sí está definida, y vale cero."""
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    assert variance(unica, POBLACIONAL).value == 0.0


def test_con_una_sola_observacion_la_media_y_el_rango_estan_definidos() -> None:
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    assert mean(unica).value == 5.0
    assert value_range(unica).value == 0.0


def test_con_todos_los_valores_iguales_la_dispersion_es_cero() -> None:
    """Tabla 31: varianza, desviación y coeficiente de variación valen cero."""
    constante = Variable(name="X", scale=Scale.METRIC, values=(7.0,) * 5)
    assert variance(constante, MUESTRAL).value == 0.0
    assert std_dev(constante, MUESTRAL).value == 0.0
    assert cv(constante).value == 0.0


def test_el_coeficiente_de_variacion_no_se_calcula_con_media_cero() -> None:
    """Sin división por cero: se devuelve no calculable con el motivo."""
    simetrica = Variable(name="X", scale=Scale.METRIC, values=(-2.0, -1.0, 1.0, 2.0))
    resultado = cv(simetrica)
    assert resultado.value is None
    assert "cero" in (resultado.not_computable_reason or "")


def test_las_medidas_metricas_rechazan_una_variable_nominal(facultad: Variable) -> None:
    """RF-CAL-03. Pedir la media de una facultad es un error de programación."""
    for medida in TODAS_LAS_METRICAS:
        with pytest.raises(DomainError):
            medida(facultad)


def test_se_advierte_cuando_la_muestra_es_muy_pequena() -> None:
    """RF-CAL-10: advertir sin impedir el cálculo."""
    pocos = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 3.0, 4.0))
    resultado = mean(pocos)
    assert resultado.value == 2.5
    assert any("n < 5" in aviso for aviso in resultado.warnings)


# ─────────────────── trazabilidad de cada resultado ───────────────────


def test_toda_medida_devuelve_una_explicacion_completa(puntaje: Variable) -> None:
    """PR-2: la explicación forma parte de la estructura del resultado."""
    for medida in (
        count, missing_count, total, mean, median, mode,
        variance, std_dev, value_range, cv, standard_error, skewness, kurtosis,
    ):  # fmt: skip
        resultado = medida(puntaje)
        explicacion = resultado.explanation
        assert explicacion.definition.strip()
        assert explicacion.formula_latex.strip()
        assert explicacion.convention.strip()
        assert explicacion.substitution.strip()
        assert explicacion.reference.strip()
        assert resultado.engine_version == ENGINE_VERSION
        assert resultado.used_n == 24
        assert resultado.missing_n == 0


def test_la_varianza_declara_su_base_y_la_alternativa(puntaje: Variable) -> None:
    """RF-EXP-05: qué habría salido con el otro convenio."""
    muestral = variance(puntaje, MUESTRAL)
    assert "n − 1" in muestral.explanation.convention
    assert "168.109375" in (muestral.explanation.alternative or "")

    poblacional = variance(puntaje, POBLACIONAL)
    assert "175.418478" in (poblacional.explanation.alternative or "")


def test_la_sustitucion_se_abrevia_y_lo_dice(puntaje: Variable) -> None:
    """RF-EXP-03: con más de 20 observaciones se abrevia, indicándolo."""
    sustitucion = total(puntaje).explanation.substitution
    assert "abrevia" in sustitucion.lower()
    assert "62" in sustitucion
    assert "1779" in sustitucion


def test_la_sustitucion_no_se_abrevia_con_pocos_valores() -> None:
    pocos = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 3.0))
    sustitucion = total(pocos).explanation.substitution
    assert "abrevia" not in sustitucion.lower()


def test_los_recuentos_reflejan_los_valores_ausentes() -> None:
    """RF-CAL-09: todo resultado dice sobre cuántos casos se ha calculado."""
    con_huecos = Variable(name="X", scale=Scale.METRIC, values=(1.0, None, 3.0, None, 5.0))
    resultado = mean(con_huecos)
    assert resultado.value == 3.0
    assert resultado.used_n == 3
    assert resultado.missing_n == 2


# ─────────────────── cobertura de todas las medidas, no solo de la media ───────────────────

TODAS_LAS_METRICAS = (
    total, mean, median, variance, std_dev, value_range, cv, standard_error, skewness, kurtosis,
)  # fmt: skip


@pytest.mark.parametrize("medida", TODAS_LAS_METRICAS, ids=lambda f: f.__name__)
def test_ninguna_medida_devuelve_cero_ante_un_conjunto_vacio(
    medida: Callable[[Variable], Result],
) -> None:
    """RF-CAL-12 se aplica a todas las medidas, no solo a la media."""
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None, None))
    resultado = medida(vacia)
    assert resultado.value is None
    assert resultado.not_computable_reason
    assert resultado.explanation.substitution.strip()


@pytest.mark.parametrize("medida", TODAS_LAS_METRICAS, ids=lambda f: f.__name__)
def test_ninguna_medida_falla_con_una_sola_observacion(
    medida: Callable[[Variable], Result],
) -> None:
    """Con n = 1, cada medida decide: valor o «no calculable» con motivo, nunca error."""
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    resultado = medida(unica)
    assert resultado.value is not None or resultado.not_computable_reason


def test_la_moda_sin_datos_tampoco_es_calculable() -> None:
    resultado = mode(Variable(name="X", scale=Scale.NOMINAL, values=(None,)))
    assert resultado.value is None
    assert resultado.not_computable_reason


def test_la_desviacion_poblacional_si_esta_definida_con_una_observacion() -> None:
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    assert std_dev(unica, POBLACIONAL).value == 0.0
    assert cv(unica, POBLACIONAL).value == 0.0


def test_se_advierte_cuando_el_coeficiente_de_variacion_supera_el_cien_por_cien() -> None:
    """En ese régimen la media deja de servir como referencia para relativizar."""
    dispersa = Variable(name="X", scale=Scale.METRIC, values=(1.0, 1.0, 1.0, 1.0, 100.0))
    resultado = cv(dispersa)
    assert isinstance(resultado.value, float)
    assert resultado.value > 100
    assert any("100 %" in aviso for aviso in resultado.warnings)


# ─────────────────── el registro de medidas ───────────────────


def test_el_registro_cubre_las_once_medidas_del_prompt_y_las_dos_de_forma() -> None:
    """Las once del prompt E-03 y, desde el motor 1.1.0, la asimetría y la curtosis (Anexo A.7)."""
    assert set(MEASURES) == {
        "n", "n_omitido", "suma", "media", "mediana", "moda",
        "varianza", "desv_tipica", "rango", "cv", "error_tipico", "asimetria", "curtosis",
    }  # fmt: skip


def test_se_puede_calcular_por_clave(puntaje: Variable) -> None:
    """RF-CAL-02: la API pide varias medidas por su clave en una sola petición."""
    assert compute("media", puntaje).value == mean(puntaje).value
    assert compute("varianza", puntaje, POBLACIONAL).value == variance(puntaje, POBLACIONAL).value


def test_una_clave_desconocida_enumera_las_disponibles() -> None:
    variable = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0))
    with pytest.raises(DomainError, match="media"):
        compute("promedio", variable)


def test_toda_medida_del_registro_esta_catalogada(puntaje: Variable) -> None:
    """Sin ficha en el catálogo no habría explicación completa posible."""
    for clave in MEASURES:
        assert measure_info(clave).key == clave
        assert compute(clave, puntaje).label == measure_info(clave).label


def test_una_medida_no_catalogada_se_detecta() -> None:
    with pytest.raises(KeyError, match="media"):
        measure_info("inexistente")


# ─────────────────── valores no finitos ───────────────────


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), float("-inf")])
def test_una_variable_metrica_rechaza_valores_no_finitos(valor: float) -> None:
    """Un NaN contaminaría en silencio la media, la varianza y todo lo demás."""
    with pytest.raises(DomainError, match="no finito"):
        Variable(name="X", scale=Scale.METRIC, values=(1.0, valor, 3.0))
