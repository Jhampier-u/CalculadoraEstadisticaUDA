"""Casos límite de la Tabla 31 de la ERS (apartado 7.3.4): una prueba por fila.

Cada prueba se llama como la fila y comprueba el comportamiento exigido en ella.
Dos precisiones sobre el alcance:

* **Variable con una sola categoría.** La fila exige también que el gráfico de
  pastel se genere con un único sector. Los gráficos no forman parte del núcleo:
  esa mitad se comprueba en el servicio de gráficos (prompt E-21).
* **Números muy grandes o muy pequeños.** La fila dice que se verifica con la
  serie NumAcc, y así se hace, con los criterios de la Tabla 29. Pero «sin
  desbordamiento» se comprueba además con magnitudes próximas a los límites de la
  doble precisión, que es donde podría desbordarse algo.
"""

from __future__ import annotations

import math
import sys
from fractions import Fraction

import pytest
from nist import leer

from core.boxplot import box_plot
from core.descriptive import MEASURES as DESCRIPTIVAS
from core.descriptive import cv, mean, median, mode, std_dev, total, value_range, variance
from core.frequency import frequency_table
from core.models import (
    CalcOptions,
    DomainError,
    QuantileType,
    Result,
    Scale,
    Variable,
    VarianceBasis,
)
from core.position import MEASURES as DE_POSICION
from core.position import iqr, maximum, minimum, percentile, quantile, quartile

pytestmark = pytest.mark.validation

MUESTRAL = CalcOptions()
POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)


def metrica(*valores: float | None) -> Variable:
    return Variable(name="X", scale=Scale.METRIC, values=valores)


def todas_las_medidas(v: Variable) -> list[Result]:
    """Todas las medidas del núcleo que devuelven un resultado, con los dos convenios de cada una."""
    resultados = [
        calcula(v, opciones)
        for calcula in (*DESCRIPTIVAS.values(), *DE_POSICION.values())
        for opciones in (MUESTRAL, POBLACIONAL, TIPO_6)
    ]
    return [*resultados, quantile(v, 0.3), quantile(v, 0.3, TIPO_6), percentile(v, 90)]


# ───────────────────────── 1. Conjunto vacío o sin valores válidos ─────────────────────────


@pytest.mark.parametrize(
    "celdas", [(), (None,), (None, None, None)], ids=["sin celdas", "una vacía", "todas vacías"]
)
def test_conjunto_vacio_o_sin_valores_validos(celdas: tuple[None, ...]) -> None:
    """«No calculable» explícito, con motivo. Nunca cero, nunca excepción sin controlar."""
    v = Variable(name="X", scale=Scale.METRIC, values=celdas)
    for resultado in todas_las_medidas(v):
        if resultado.key == "n":
            assert resultado.value == 0
        elif resultado.key == "n_omitido":
            assert resultado.value == len(celdas)
        else:
            assert resultado.value is None, resultado.key
            assert resultado.not_computable_reason, resultado.key
    # La tabla y la caja no son resultados: se rechazan con el motivo.
    with pytest.raises(DomainError, match="ningún valor válido"):
        frequency_table(v)
    with pytest.raises(DomainError, match="ningún valor válido"):
        box_plot(v)


# ───────────────────────── 2. Una sola observación ─────────────────────────


def test_una_sola_observacion() -> None:
    v = metrica(7.5)
    for calcula in (mean, median, minimum, maximum):
        assert calcula(v).value == 7.5
    for calcula in (variance, std_dev):
        resultado = calcula(v, MUESTRAL)
        assert resultado.value is None
        assert "n ≥ 2" in (resultado.not_computable_reason or "")
    assert variance(v, POBLACIONAL).value == 0.0
    assert std_dev(v, POBLACIONAL).value == 0.0


# ───────────────────────── 3. Todos los valores iguales ─────────────────────────


def test_todos_los_valores_iguales() -> None:
    v = metrica(*([12.25] * 9))
    for opciones in (MUESTRAL, POBLACIONAL):
        assert variance(v, opciones).value == 0.0
        assert std_dev(v, opciones).value == 0.0
        assert cv(v, opciones).value == 0.0
    histograma = frequency_table(v)
    assert histograma.n_classes == 1
    assert histograma.classes[0].absolute == 9


# ───────────────────────── 4. Todas las frecuencias iguales a uno ─────────────────────────


@pytest.mark.parametrize(
    "v",
    [metrica(3.0, 1.0, 2.0), Variable(name="G", scale=Scale.NOMINAL, values=("b", "a", "c"))],
    ids=["métrica", "nominal"],
)
def test_todas_las_frecuencias_iguales_a_uno(v: Variable) -> None:
    """Informa de que no hay moda; no devuelve el primer valor."""
    resultado = mode(v)
    assert resultado.value == ()
    assert any("Sin moda" in aviso for aviso in resultado.warnings)


# ───────────────────────── 5. Distribución multimodal ─────────────────────────


def test_distribucion_multimodal() -> None:
    assert mode(metrica(5.0, 2.0, 9.0, 5.0, 2.0)).value == (2.0, 5.0)
    nominal = Variable(name="G", scale=Scale.NOMINAL, values=("y", "x", "z", "x", "y"))
    assert mode(nominal).value == ("x", "y")


# ───────────────────────── 6. Media igual a cero ─────────────────────────


def test_media_igual_a_cero() -> None:
    v = metrica(-2.0, 0.0, 2.0)
    for opciones in (MUESTRAL, POBLACIONAL):
        resultado = cv(v, opciones)
        assert resultado.value is None
        assert "media vale cero" in (resultado.not_computable_reason or "")


# ───────────────────────── 7. Valores ausentes mayoritarios ─────────────────────────


def test_valores_ausentes_mayoritarios() -> None:
    """Sobre los válidos, con el n empleado, los omitidos y la advertencia de n < 5."""
    v = metrica(*([None] * 9), 4.0, *([None] * 5), 6.0, 8.0, *([None] * 3))
    assert mean(v).value == 6.0
    for resultado in todas_las_medidas(v):
        assert (resultado.used_n, resultado.missing_n) == (3, 17), resultado.key
        if resultado.value is not None and resultado.key not in {"n", "n_omitido"}:
            assert any("n < 5" in aviso for aviso in resultado.warnings), resultado.key


# ───────────────────────── 8. Valores atípicos extremos ─────────────────────────


def test_valores_atipicos_extremos() -> None:
    """Se calcula todo y se señalan los atípicos, sin excluirlos del cálculo."""
    datos = (10.0, 12.0, 11.0, 13.0, 12.0, 11.0, 1e6)
    v = metrica(*datos)
    for resultado in todas_las_medidas(v):
        assert resultado.value is not None, (resultado.key, resultado.not_computable_reason)
    caja = box_plot(v)
    assert caja.outliers == (1e6,)
    assert any("atípico" in aviso for aviso in caja.warnings)
    assert mean(v).value == math.fsum(datos) / len(datos)
    assert maximum(v).value == 1e6


# ───────────────────────── 9. Variable con una sola categoría ─────────────────────────


def test_variable_con_una_sola_categoria() -> None:
    """Una fila con frecuencia relativa 1. El sector único del pastel se prueba en E-21."""
    v = Variable(name="Sede", scale=Scale.NOMINAL, values=("Cuenca",) * 6 + (None,))
    tabla = frequency_table(v)
    assert tabla.n_classes == 1
    clase = tabla.classes[0]
    assert (clase.label, clase.absolute, clase.relative, clase.cumulative_relative) == (
        "Cuenca",
        6,
        1.0,
        1.0,
    )


# ───────────────────────── 10. Números muy grandes o muy pequeños ─────────────────────────


@pytest.mark.parametrize(
    ("nombre", "cifras"), [("NumAcc1", 12), ("NumAcc2", 12), ("NumAcc3", 9), ("NumAcc4", 8)]
)
def test_numeros_muy_grandes_serie_numacc(nombre: str, cifras: int) -> None:
    """La verificación que nombra la fila, con los criterios de la Tabla 29."""
    conjunto = leer(nombre)
    obtenido = std_dev(metrica(*conjunto.datos)).value
    assert isinstance(obtenido, float)
    certificado = Fraction(conjunto.desviacion_certificada)
    error = abs(Fraction(obtenido) - certificado) / certificado
    assert error == 0 or -math.log10(error) >= cifras


@pytest.mark.parametrize("escala", [1e300, 1e200, 1e160, 1e-160, 1e-200, 1e-300])
def test_numeros_muy_grandes_o_muy_pequenos_conservan_la_precision(escala: float) -> None:
    """Con 1·e, 2·e, 3·e y 4·e, cada medida vale e veces la de 1, 2, 3 y 4.

    Los productos k·e se redondean una sola vez, así que las medidas lineales
    tienen que coincidir con su valor exacto hasta unos pocos ulp relativos. La
    varianza escala con e² y se sale del rango en ambos sentidos: por arriba no
    cabe, y por abajo se redondearía a cero, que es tanto como afirmar que los
    datos no varían. En los dos casos lo exigido es declararla no calculable con
    su motivo. Con 10⁻¹⁶⁰ queda en los subnormales, donde el propio formato solo
    distingue múltiplos de 4.9 × 10⁻³²⁴: se admite ese error y ninguno más.
    """
    v = metrica(1 * escala, 2 * escala, 3 * escala, 4 * escala)
    esperado = {
        "media": 2.5 * escala,
        "mediana": 2.5 * escala,
        "rango": 3 * escala,
        "desv_tipica": math.sqrt(5 / 3) * escala,
        "q1": 1.75 * escala,
        "q3": 3.25 * escala,
        "ric": 1.5 * escala,
    }
    obtenido = {
        "media": mean(v).value,
        "mediana": median(v).value,
        "rango": value_range(v).value,
        "desv_tipica": std_dev(v).value,
        "q1": quartile(v, 1).value,
        "q3": quartile(v, 3).value,
        "ric": iqr(v).value,
    }
    for clave, valor in esperado.items():
        assert isinstance(obtenido[clave], float), (clave, obtenido[clave])
        assert math.isclose(obtenido[clave], valor, rel_tol=1e-14), (clave, obtenido[clave], valor)  # type: ignore[arg-type]
    assert math.isclose(cv(v).value, math.sqrt(5 / 3) / 2.5 * 100, rel_tol=1e-14)  # type: ignore[arg-type]

    varianza = variance(v)
    exacta = Fraction(5, 3) * Fraction(escala) ** 2
    if exacta > Fraction(sys.float_info.max) or exacta < Fraction(math.ulp(0.0)) / 2:
        assert varianza.value is None
        assert "doble precisión" in (varianza.not_computable_reason or "")
    else:
        assert isinstance(varianza.value, float)
        error = abs(Fraction(varianza.value) - exacta)
        assert error <= max(exacta * Fraction(1, 10**14), Fraction(math.ulp(0.0)))


def test_sumas_y_recorridos_que_no_caben_en_la_doble_precision() -> None:
    """La media se calcula aunque la suma no quepa; lo que no cabe se declara no calculable."""
    positivos = metrica(1.5e308, 1.7e308, 1.6e308)
    exacta = (Fraction(1.5e308) + Fraction(1.7e308) + Fraction(1.6e308)) / 3
    assert mean(positivos).value == float(exacta)
    assert median(positivos).value == 1.6e308
    no_cabe = total(positivos)
    assert no_cabe.value is None
    assert "doble precisión" in (no_cabe.not_computable_reason or "")

    opuestos = metrica(1.7e308, -1.6e308, 1.5e308)
    no_cabe = value_range(opuestos)
    assert no_cabe.value is None
    assert "doble precisión" in (no_cabe.not_computable_reason or "")

    for v in (positivos, opuestos):
        for resultado in todas_las_medidas(v):
            valor = resultado.value
            if isinstance(valor, float):
                assert math.isfinite(valor), resultado.key
            elif valor is None:
                assert resultado.not_computable_reason, resultado.key
