"""Invariantes de la Tabla 30 de la ERS, verificados con generación de datos (apartado 7.3.3).

Cada prueba lleva el identificador de su invariante. Genera los datos Hypothesis,
con la semilla fija del perfil «ce-uda» (``tests/conftest.py``), y cuando una
propiedad falla reduce el contraejemplo al caso mínimo antes de informar.

**Qué es una entrada admisible.** Se toma al pie de la letra: cualquier número de
doble precisión finito que acepte una variable métrica, incluidos los próximos a
±1.8 × 10³⁰⁸, los subnormales y el cero con signo, con y sin celdas vacías. Si el
valor exacto de una medida no cabe en la doble precisión, lo admisible es que el
motor lo declare no calculable con su motivo; nunca un infinito, un NaN ni una
excepción sin controlar (RF-CAL-12 y Tabla 31).

Solo INV-6 e INV-7 acotan los datos, y por una razón de la propia propiedad:
trasladar o escalar tiene que producir otro conjunto exacto, sin redondeo,
porque lo que se comprueba es el algoritmo y no la representación de los datos.

**Tolerancias.** Ninguna se ha elegido para que la prueba pase. Cada una es una
cota del error de redondeo de las operaciones que intervienen y se justifica
junto a la prueba que la usa.
"""

from __future__ import annotations

import bisect
import math
import sys
from collections.abc import Callable, Sequence
from functools import partial
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.boxplot import box_plot
from core.descriptive import (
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
from core.frequency import frequency_table
from core.models import (
    BinningRule,
    BoxPlot,
    CalcOptions,
    DomainError,
    FrequencyTable,
    QuantileType,
    Result,
    SampleSizeCalculation,
    Scale,
    Variable,
    VarianceBasis,
)
from core.position import iqr, maximum, minimum, percentile, quantile, quartile
from core.sampling import sample_size_for_mean, sample_size_for_proportion

pytestmark = pytest.mark.validation

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)
TIPOS = (TIPO_7, TIPO_6)
MUESTRAL = CalcOptions()
POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)
REGLAS = (BinningRule.POW2, BinningRule.FREEDMAN_DIACONIS)

MENOR_NORMAL = sys.float_info.min
"""Menor doble normal. Por debajo, en los subnormales, la precisión relativa se pierde."""

MOTIVOS_DE_RECHAZO = ("doble precisión", "como máximo")
"""Los únicos motivos por los que se admite que una tabla o una caja se rechacen."""


# ═══════════════════════════ generación de datos ═══════════════════════════

FINITOS = st.floats(allow_nan=False, allow_infinity=False)
"""Cualquier doble finito. Hypothesis genera a menudo extremos, subnormales y ±0."""

MODERADOS = st.floats(min_value=-1e9, max_value=1e9, allow_nan=False, allow_infinity=False)

DECIMALES = st.builds(lambda m, d: m / 10**d, st.integers(-(10**6), 10**6), st.integers(0, 4))
"""Valores con pocos decimales, como los que teclea un usuario: 8.6, 0.3, 12.25."""

EXTREMOS = st.sampled_from(
    [sys.float_info.max, 1e308, 1.4e154, 1e-154, sys.float_info.min, math.ulp(0.0), 0.0]
).flatmap(lambda x: st.sampled_from([x, -x]))
"""Los límites de la doble precisión, con los dos signos.

Los genera también ``FINITOS``, pero no con la frecuencia suficiente para que
aparezcan juntos un valor próximo a +1.8 × 10³⁰⁸ y otro próximo a −1.8 × 10³⁰⁸,
que es el caso en que se desbordan las diferencias.
"""

VALOR = st.one_of(FINITOS, MODERADOS, DECIMALES, EXTREMOS, st.integers(-20, 20).map(float))
"""Mezcla de extremos, valores corrientes y enteros pequeños, que fuerzan empates."""


def celdas(
    valor: st.SearchStrategy[float] = VALOR, maximo: int = 40
) -> st.SearchStrategy[list[float | None]]:
    """Celdas de una variable, con vacíos, y al menos un valor válido."""
    celda = st.one_of(valor, valor, valor, st.none())
    return st.lists(celda, min_size=1, max_size=maximo).filter(
        lambda c: any(v is not None for v in c)
    )


def metrica(valores: Sequence[float | None]) -> Variable:
    return Variable(name="X", scale=Scale.METRIC, values=tuple(valores))


def numero(resultado: Result) -> float:
    """Valor de un resultado que tiene que ser calculable y finito."""
    assert resultado.value is not None, (
        f"{resultado.key} no calculable: {resultado.not_computable_reason}"
    )
    assert isinstance(resultado.value, float), (resultado.key, resultado.value)
    assert math.isfinite(resultado.value), (resultado.key, resultado.value)
    return resultado.value


def explicito(resultado: Result) -> float | None:
    """Valor finito, o ``None`` con su motivo: nunca infinito ni NaN (RF-CAL-12)."""
    if resultado.value is None:
        assert resultado.not_computable_reason, resultado.key
        return None
    return numero(resultado)


def rechazo_admisible(error: DomainError) -> bool:
    return any(motivo in str(error) for motivo in MOTIVOS_DE_RECHAZO)


# ═══════════════════════════ INV-1 ═══════════════════════════


@given(celdas())
def test_inv1_minimo_cuartiles_mediana_y_maximo_estan_ordenados(
    valores: list[float | None],
) -> None:
    v = metrica(valores)
    minimo, maximo, mediana = numero(minimum(v)), numero(maximum(v)), numero(median(v))
    for opciones in TIPOS:
        q1, q2, q3 = (numero(quartile(v, k, opciones)) for k in (1, 2, 3))
        assert minimo <= q1 <= mediana <= q3 <= maximo
        assert q1 <= q2 <= q3


@st.composite
def ordinales(draw: st.DrawFn) -> Variable:
    orden = draw(
        st.lists(st.text("abcdxyz", min_size=1, max_size=3), min_size=1, max_size=6, unique=True)
    )
    categoria = st.sampled_from(orden)
    valores = draw(
        st.lists(st.one_of(categoria, categoria, st.none()), min_size=1, max_size=40).filter(
            lambda c: any(v is not None for v in c)
        )
    )
    return Variable(
        name="Nivel", scale=Scale.ORDINAL, values=tuple(valores), categories=tuple(orden)
    )


@given(ordinales())
def test_inv1_en_escala_ordinal_por_el_orden_declarado(v: Variable) -> None:
    assert v.categories is not None
    puesto = {categoria: i for i, categoria in enumerate(v.categories)}
    extremos = (minimum(v), quartile(v, 1), median(v), quartile(v, 3), maximum(v))
    puestos = [puesto[str(r.value)] for r in extremos]
    assert puestos == sorted(puestos)


# ═══════════════════════════ INV-2 ═══════════════════════════


def _diferencia_explicita(resultado: Result, mayor: float, menor: float) -> None:
    """Igual a la diferencia exacta en coma flotante o, si no cabe, no calculable."""
    diferencia = mayor - menor
    if math.isfinite(diferencia):
        assert resultado.value == diferencia, (resultado.key, resultado.value, diferencia)
    else:
        assert resultado.value is None
        assert "doble precisión" in (resultado.not_computable_reason or "")


@given(celdas())
def test_inv2_rango_y_rango_intercuartilico_son_diferencias(valores: list[float | None]) -> None:
    v = metrica(valores)
    _diferencia_explicita(value_range(v), numero(maximum(v)), numero(minimum(v)))
    for opciones in TIPOS:
        q1, q3 = numero(quartile(v, 1, opciones)), numero(quartile(v, 3, opciones))
        _diferencia_explicita(iqr(v, opciones), q3, q1)


# ═══════════════════════════ INV-3 ═══════════════════════════


def _dispersion_nunca_negativa(v: Variable) -> None:
    for opciones in (MUESTRAL, POBLACIONAL):
        for resultado in (variance(v, opciones), std_dev(v, opciones)):
            valor = explicito(resultado)
            assert valor is None or valor >= 0


@given(celdas())
def test_inv3_varianza_y_desviacion_tipica_nunca_son_negativas(valores: list[float | None]) -> None:
    _dispersion_nunca_negativa(metrica(valores))


@st.composite
def grandes_con_varianza_pequena(draw: st.DrawFn) -> list[float]:
    """Como la serie NumAcc: valores grandes que apenas difieren entre sí."""
    base = draw(st.floats(min_value=1e5, max_value=1e15))
    escala = draw(st.floats(min_value=1e-9, max_value=1e-1))
    desvios = draw(st.lists(st.floats(min_value=-1, max_value=1), min_size=2, max_size=60))
    return [base + d * escala for d in desvios]


@given(grandes_con_varianza_pequena())
def test_inv3_tambien_con_valores_grandes_y_varianza_pequena(valores: list[float]) -> None:
    _dispersion_nunca_negativa(metrica(valores))


# ═══════════════════════════ INV-4 e INV-5 ═══════════════════════════


def _frecuencias_completas(tabla: FrequencyTable, n: int) -> None:
    assert sum(clase.absolute for clase in tabla.classes) == n  # INV-4
    assert tabla.classes[-1].cumulative_absolute == n
    assert tabla.classes[-1].cumulative_relative == 1.0  # INV-5


@given(celdas(), st.sampled_from(REGLAS))
def test_inv4_inv5_tablas_por_intervalos(valores: list[float | None], regla: BinningRule) -> None:
    v = metrica(valores)
    try:
        tabla = frequency_table(v, CalcOptions(binning_rule=regla))
    except DomainError as error:
        assert rechazo_admisible(error), error
        return
    _frecuencias_completas(tabla, v.valid_n)


@given(
    celdas(),
    st.one_of(st.none(), st.integers(1, 200), st.integers(min_value=1)),
    st.one_of(st.none(), st.floats(min_value=0, exclude_min=True, allow_infinity=False)),
    st.one_of(st.none(), FINITOS),
)
def test_inv4_inv5_tablas_con_ajustes_manuales(
    valores: list[float | None], clases: int | None, amplitud: float | None, inferior: float | None
) -> None:
    v = metrica(valores)
    try:
        tabla = frequency_table(v, class_count=clases, width=amplitud, lower_bound=inferior)
    except DomainError as error:
        # Los ajustes manuales pueden pedir lo imposible: más clases de las que se
        # admiten, o un límite inferior que deja fuera el mínimo. Se rechaza con el
        # motivo, que es lo que exigen RNF-REN-04 y el Anexo A.4.
        assert any(motivo in str(error) for motivo in (*MOTIVOS_DE_RECHAZO, "deja fuera")), error
        return
    _frecuencias_completas(tabla, v.valid_n)


@given(ordinales())
def test_inv4_inv5_tablas_por_categorias(v: Variable) -> None:
    _frecuencias_completas(frequency_table(v), v.valid_n)


@given(
    st.lists(st.one_of(st.sampled_from(["A", "B", "C", "D"]), st.none()), min_size=1, max_size=40)
)
def test_inv4_inv5_tablas_nominales(valores: list[str | None]) -> None:
    v = Variable(name="Grupo", scale=Scale.NOMINAL, values=tuple(valores))
    if v.valid_n == 0:
        return
    _frecuencias_completas(frequency_table(v), v.valid_n)


# ═══════════════════════════ criterio de pertenencia del Anexo A.4 ═══════════════════════════


@given(celdas(st.one_of(DECIMALES, VALOR)), st.sampled_from(REGLAS))
def test_anexo_a4_cada_valor_se_cuenta_en_la_clase_cuyos_limites_lo_contienen(
    valores: list[float | None], regla: BinningRule
) -> None:
    """RF-FRE-05: [Lᵢ, Uᵢ), salvo la última, [Lₖ, Uₖ]. No es un invariante de la Tabla 30.

    Se añade porque INV-4 no lo detecta: una observación contada en la clase de
    al lado no se pierde ni se duplica, pero la tabla contradice sus propias
    etiquetas. El Anexo A.4 garantiza que cada observación pertenece a una sola
    clase según esos límites.
    """
    v = metrica(valores)
    try:
        tabla = frequency_table(v, CalcOptions(binning_rule=regla))
    except DomainError as error:
        assert rechazo_admisible(error), error
        return
    limites: list[float] = []
    for clase in tabla.classes:
        assert clase.lower is not None and clase.upper is not None
        limites.append(clase.lower)
    superior = tabla.classes[-1].upper
    assert superior is not None
    # Clases contiguas: el límite superior de cada una es el inferior de la siguiente.
    assert all(a.upper == b.lower for a, b in zip(tabla.classes, tabla.classes[1:], strict=False))
    esperado = [0] * tabla.n_classes
    for valor in (x for x in valores if x is not None):
        assert limites[0] <= valor <= superior, (valor, limites[0], superior)
        i = bisect.bisect_right(limites, valor) - 1
        esperado[min(i, tabla.n_classes - 1)] += 1
    assert [clase.absolute for clase in tabla.classes] == esperado


# ═══════════════════════════ INV-6 ═══════════════════════════


def _cerca(a: float, b: float, *magnitudes: float, ulps: int = 8) -> bool:
    """|a − b| dentro de unos pocos ulp de la mayor magnitud en juego.

    Una medida de posición trasladada pasa por, como mucho, tres operaciones
    redondeadas, cada una con un error de medio ulp sobre magnitudes de hasta el
    doble del mayor operando: menos de 3 ulp. Ocho dejan margen sin encubrir un
    error de algoritmo, que se mide en cifras, no en ulp.
    """
    escala = max(abs(x) for x in (a, b, *magnitudes))
    return abs(a - b) <= ulps * math.ulp(escala)


@st.composite
def diadicos_trasladados(draw: st.DrawFn) -> tuple[list[float], float]:
    """Datos m/2ᵏ y un desplazamiento entero con los que x + c es exacto (< 2⁵³)."""
    k = draw(st.integers(0, 12))
    valores = draw(
        st.lists(st.integers(-(2**40), 2**40).map(lambda m: m / 2**k), min_size=1, max_size=40)
    )
    c = float(draw(st.integers(-(2**40), 2**40)))
    return valores, c


@given(diadicos_trasladados())
def test_inv6_sumar_una_constante_desplaza_la_posicion_y_no_cambia_la_varianza(
    datos: tuple[list[float], float],
) -> None:
    valores, c = datos
    v, w = metrica(valores), metrica([x + c for x in valores])

    assert _cerca(numero(mean(w)), numero(mean(v)) + c, c)
    assert _cerca(numero(median(w)), numero(median(v)) + c, c)
    for opciones in TIPOS:
        for k in (1, 2, 3):
            assert _cerca(numero(quartile(w, k, opciones)), numero(quartile(v, k, opciones)) + c, c)

    # Varianza: con datos exactos, la doble pasada corregida acumula un error
    # relativo de unos pocos ulp relativos (2⁻⁵² ≈ 2.2 × 10⁻¹⁶). 10⁻¹² es una
    # cota holgada; un algoritmo sensible a la traslación falla por cifras enteras.
    for opciones in (MUESTRAL, POBLACIONAL):
        original, trasladada = explicito(variance(v, opciones)), explicito(variance(w, opciones))
        if original is None or trasladada is None:
            assert original is trasladada is None
            continue
        assert math.isclose(trasladada, original, rel_tol=1e-12, abs_tol=0.0)


# ═══════════════════════════ INV-7 ═══════════════════════════

NORMALES_ESCALABLES = st.one_of(
    st.just(0.0),
    st.floats(min_value=2.0**-900, max_value=2.0**900),
    st.floats(min_value=-(2.0**900), max_value=-(2.0**-900)),
)
"""Valores que siguen siendo normales al multiplicarlos por 2ʲ con |j| ≤ 60."""


@given(st.lists(NORMALES_ESCALABLES, min_size=1, max_size=40), st.integers(-60, 60))
def test_inv7_escalar_por_una_potencia_de_dos_es_exacto(valores: list[float], j: int) -> None:
    """Multiplicar por 2ʲ no redondea, así que la media y la varianza escalan exactamente.

    Exactitud bit a bit en todo el rango normal: si fallara, el algoritmo hace algo
    más que operar sobre los datos. La comparación se limita a los resultados
    normales, porque en los subnormales el propio formato redondea.
    """
    k = 2.0**j
    v, w = metrica(valores), metrica([x * k for x in valores])
    assert numero(mean(w)) == numero(mean(v)) * k
    for opciones in (MUESTRAL, POBLACIONAL):
        s_v, s_w = explicito(std_dev(v, opciones)), explicito(std_dev(w, opciones))
        if s_v is not None and s_w is not None and min(s_v, s_w) >= MENOR_NORMAL:
            assert s_w == s_v * abs(k)
        var_v, var_w = explicito(variance(v, opciones)), explicito(variance(w, opciones))
        if var_v is not None and var_w is not None and min(var_v, var_w) >= MENOR_NORMAL:
            assert var_w == var_v * k * k


@given(
    st.lists(st.integers(-(2**30), 2**30).map(float), min_size=1, max_size=40),
    st.integers(-1000, 1000).filter(lambda k: k != 0),
)
def test_inv7_escalar_por_cualquier_constante(valores: list[float], k: int) -> None:
    """Con enteros y k entero los productos son exactos (< 2⁵³); solo redondea el cálculo.

    La media multiplicada por k difiere de la media de los datos escalados en unos
    pocos ulp; la varianza, en un error relativo de unos pocos ulp relativos.
    """
    v, w = metrica(valores), metrica([x * k for x in valores])
    assert _cerca(numero(mean(w)), numero(mean(v)) * k)
    for opciones in (MUESTRAL, POBLACIONAL):
        original, escalada = explicito(variance(v, opciones)), explicito(variance(w, opciones))
        if original is None or escalada is None:
            assert original is escalada is None
            continue
        assert math.isclose(escalada, original * k * k, rel_tol=1e-12, abs_tol=0.0)


# ═══════════════════════════ INV-8 ═══════════════════════════


def _huella(calculo: Callable[[], object]) -> object:
    """Lo que un cálculo devuelve, o la excepción controlada que levanta, comparable."""
    try:
        salida = calculo()
    except DomainError as error:
        return ("DomainError", str(error))
    if isinstance(salida, Result):
        return (salida.value, salida.not_computable_reason, salida.warnings)
    if isinstance(salida, FrequencyTable):
        return tuple((c.label, c.absolute) for c in salida.classes), salida.warnings
    assert isinstance(salida, BoxPlot)
    return (
        salida.q1, salida.median, salida.q3, salida.lower_fence, salida.upper_fence,
        salida.lower_whisker, salida.upper_whisker, salida.outliers, salida.warnings,
    )  # fmt: skip


def _calculos(v: Variable) -> dict[str, Callable[[], object]]:
    calculos: dict[str, Callable[[], object]] = {
        "n": lambda: count(v),
        "n_omitido": lambda: missing_count(v),
        "suma": lambda: total(v),
        "media": lambda: mean(v),
        "mediana": lambda: median(v),
        "moda": lambda: mode(v),
        "rango": lambda: value_range(v),
        "error_tipico": lambda: standard_error(v),
        "asimetria": lambda: skewness(v),
        "curtosis": lambda: kurtosis(v),
        "minimo": lambda: minimum(v),
        "maximo": lambda: maximum(v),
    }
    for nombre, opciones in (("muestral", MUESTRAL), ("poblacional", POBLACIONAL)):
        calculos[f"varianza {nombre}"] = partial(variance, v, opciones)
        calculos[f"desviación {nombre}"] = partial(std_dev, v, opciones)
        calculos[f"cv {nombre}"] = partial(cv, v, opciones)
    for tipo, opciones in (("7", TIPO_7), ("6", TIPO_6)):
        for k in (1, 2, 3):
            calculos[f"q{k} tipo {tipo}"] = partial(quartile, v, k, opciones)
        calculos[f"ric tipo {tipo}"] = partial(iqr, v, opciones)
        calculos[f"cuantil 0.37 tipo {tipo}"] = partial(quantile, v, 0.37, opciones)
        calculos[f"percentil 90 tipo {tipo}"] = partial(percentile, v, 90, opciones)
        calculos[f"caja tipo {tipo}"] = partial(box_plot, v, opciones)
    for regla in REGLAS:
        calculos[f"tabla {regla}"] = partial(frequency_table, v, CalcOptions(binning_rule=regla))
    return calculos


@st.composite
def celdas_y_permutacion(draw: st.DrawFn) -> tuple[list[float | None], list[float | None]]:
    originales = draw(celdas())
    return originales, draw(st.permutations(originales))


@given(celdas_y_permutacion())
def test_inv8_reordenar_las_observaciones_no_altera_ningun_resultado(
    datos: tuple[list[float | None], list[float | None]],
) -> None:
    originales, reordenados = datos
    antes, despues = _calculos(metrica(originales)), _calculos(metrica(reordenados))
    for nombre, calculo in antes.items():
        assert _huella(calculo) == _huella(despues[nombre]), nombre


@given(ordinales(), st.randoms(use_true_random=False))
def test_inv8_tambien_en_escala_ordinal(v: Variable, azar: Random) -> None:
    valores = list(v.values)
    azar.shuffle(valores)
    w = Variable(name=v.name, scale=Scale.ORDINAL, values=tuple(valores), categories=v.categories)
    for calculo in (minimum, maximum, median, mode):
        assert _huella(partial(calculo, v)) == _huella(partial(calculo, w))
    for k in (1, 2, 3):
        assert _huella(partial(quartile, v, k)) == _huella(partial(quartile, w, k))
    assert _huella(partial(frequency_table, v)) == _huella(partial(frequency_table, w))


# ═══════════════════════════ forma del Anexo A.7 ═══════════════════════════
#
# No son invariantes de la Tabla 30, que es anterior a la asimetría y la curtosis: son las
# propiedades que definen a un coeficiente de forma. Negar los datos refleja la distribución, así
# que la asimetría cambia de signo y la curtosis no; trasladar o escalar con un factor positivo
# no cambia la forma.


def _forma(v: Variable) -> tuple[float | None, float | None]:
    return explicito(skewness(v)), explicito(kurtosis(v))


@given(celdas())
def test_forma_negar_los_datos_cambia_el_signo_de_la_asimetria_y_no_la_curtosis(
    valores: list[float | None],
) -> None:
    """Exacto bit a bit: negar un doble es exacto, y cada operación del cálculo es simétrica."""
    g1, g2 = _forma(metrica(valores))
    h1, h2 = _forma(metrica([None if x is None else -x for x in valores]))
    assert (g1 is None) is (h1 is None) and (g2 is None) is (h2 is None)
    if g1 is not None and h1 is not None:
        assert h1 == -g1
    assert h2 == g2


@given(st.lists(NORMALES_ESCALABLES, min_size=1, max_size=40), st.integers(-60, 60))
def test_forma_escalar_por_una_potencia_de_dos_no_cambia_ni_un_bit(
    valores: list[float], j: int
) -> None:
    """El cálculo ya divide los datos por la potencia de dos de su mayor magnitud: los datos
    escalados por 2ʲ dan exactamente los mismos valores escalados, y el mismo resultado."""
    k = 2.0**j
    assert _forma(metrica(valores)) == _forma(metrica([x * k for x in valores]))


def _cota_de_forma(n: int) -> float:
    """Error absoluto admisible entre dos evaluaciones de g₁ o de g₂ sobre n datos exactos.

    Con ε = 2⁻⁵²: cada desviación redondea medio ulp, y su cubo o su cuarta potencia, hechos con
    dos productos, acumulan como mucho 4ε de error relativo por término. Como Σ|dᵢ|³ ≤ S₂^(3/2) y
    Σdᵢ⁴ ≤ S₂², el error de g₁ = √n·S₃/S₂^(3/2) queda por debajo de unos 8√n·ε, y el de
    g₂ = n·S₄/S₂² − 3, de unos 8n·ε, contando los redondeos de S₂ y de las divisiones. Dos
    evaluaciones, el doble: 16n·ε. 32n·ε deja un margen de dos, y un error de algoritmo se mide en
    cifras, no en ulp.
    """
    return 32 * n * sys.float_info.epsilon


@given(diadicos_trasladados())
def test_forma_sumar_una_constante_no_la_cambia(datos: tuple[list[float], float]) -> None:
    """Datos m/2ᵏ y un desplazamiento entero: x + c es exacto, solo redondea el cálculo."""
    valores, c = datos
    original, trasladada = _forma(metrica(valores)), _forma(metrica([x + c for x in valores]))
    for antes, despues in zip(original, trasladada, strict=True):
        if antes is None or despues is None:
            assert antes is despues is None
            continue
        assert abs(despues - antes) <= _cota_de_forma(len(valores)), (antes, despues)


@given(
    st.lists(st.integers(-(2**30), 2**30).map(float), min_size=1, max_size=40),
    st.integers(1, 1000),
)
def test_forma_multiplicar_por_una_constante_positiva_no_la_cambia(
    valores: list[float], k: int
) -> None:
    """Enteros por un entero positivo: los productos son exactos (< 2⁵³); solo redondea el cálculo."""
    original, escalada = _forma(metrica(valores)), _forma(metrica([x * k for x in valores]))
    for antes, despues in zip(original, escalada, strict=True):
        if antes is None or despues is None:
            assert antes is despues is None
            continue
        assert abs(despues - antes) <= _cota_de_forma(len(valores)), (antes, despues)


# ═══════════════════════════ INV-9 ═══════════════════════════


@given(celdas())
def test_inv9_la_desviacion_poblacional_no_supera_la_muestral_y_su_cociente_es_fijo(
    valores: list[float | None],
) -> None:
    """σ = √(S/n) y s = √(S/(n − 1)) salen de la misma S: el cociente es √((n − 1)/n).

    Cada desviación lleva dos redondeos, la división y la raíz; el cociente,
    uno más. Error relativo por debajo de 4 × 2⁻⁵³: 10⁻¹² es una cota holgada.
    Solo con resultados normales: en los subnormales el formato no tiene cifras.
    """
    v = metrica(valores)
    s, sigma = explicito(std_dev(v, MUESTRAL)), explicito(std_dev(v, POBLACIONAL))
    if s is None or sigma is None:
        return
    assert sigma <= s
    n = v.valid_n
    if sigma >= MENOR_NORMAL:
        assert math.isclose(sigma / s, math.sqrt((n - 1) / n), rel_tol=1e-12)


# ═══════════════════════════ INV-10 ═══════════════════════════

CONFIANZA = st.floats(min_value=0.5, max_value=0.999)
POBLACION = st.one_of(st.integers(2, 10**12), st.integers(min_value=2))


def _tiende_al_no_corregido(calcula: Callable[[int | None], SampleSizeCalculation]) -> None:
    """Corregido ≤ no corregido para todo N, y la diferencia se desvanece al crecer N."""
    try:
        sin_corregir = calcula(None)
    except DomainError as error:
        assert "doble precisión" in str(error), error
        return
    n0 = sin_corregir.unrounded_n
    anterior = 0.0
    base = max(2, math.ceil(n0))
    for exponente in range(1, 10):
        corregido = calcula(base * 10**exponente)
        assert corregido.unrounded_n <= n0
        assert corregido.n <= sin_corregir.n
        assert corregido.unrounded_n >= anterior
        anterior = corregido.unrounded_n
    # Con N = 10⁹·⌈n₀⌉, la corrección vale n₀(n₀ − 1)/(N + n₀ − 1) < 10⁻⁹·n₀.
    assert n0 - anterior <= 2e-9 * n0


@given(CONFIANZA, st.floats(min_value=0, max_value=1, exclude_min=True, exclude_max=True),
       st.one_of(st.none(), st.floats(min_value=0, max_value=1, exclude_min=True, exclude_max=True)),
       POBLACION)  # fmt: skip
def test_inv10_la_correccion_por_poblacion_finita_nunca_aumenta_el_tamano_proporcion(
    confianza: float, margen: float, proporcion: float | None, poblacion: int
) -> None:
    def calcula(n_poblacion: int | None) -> SampleSizeCalculation:
        return sample_size_for_proportion(
            confidence=confianza,
            margin_of_error=margen,
            proportion=proporcion,
            population_size=n_poblacion,
        )

    _tiende_al_no_corregido(calcula)
    try:
        sin_corregir, corregido = calcula(None), calcula(poblacion)
    except DomainError as error:
        assert "doble precisión" in str(error), error
        return
    assert corregido.unrounded_n <= sin_corregir.unrounded_n
    assert corregido.n <= sin_corregir.n


@given(CONFIANZA,
       st.floats(min_value=0, exclude_min=True, allow_infinity=False),
       st.floats(min_value=0, exclude_min=True, allow_infinity=False),
       POBLACION)  # fmt: skip
def test_inv10_la_correccion_por_poblacion_finita_nunca_aumenta_el_tamano_media(
    confianza: float, margen: float, desviacion: float, poblacion: int
) -> None:
    def calcula(n_poblacion: int | None) -> SampleSizeCalculation:
        return sample_size_for_mean(
            confidence=confianza,
            margin_of_error=margen,
            std_dev=desviacion,
            population_size=n_poblacion,
        )

    _tiende_al_no_corregido(calcula)
    try:
        sin_corregir, corregido = calcula(None), calcula(poblacion)
    except DomainError as error:
        assert "doble precisión" in str(error), error
        return
    assert corregido.unrounded_n <= sin_corregir.unrounded_n
    assert corregido.n <= sin_corregir.n
