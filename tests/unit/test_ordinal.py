"""Medidas sobre escala ordinal, contrastadas con el Anexo B.8 de la ERS v1.1.

En escala ordinal no se interpola. Los cuantiles se obtienen por el método tipo 1
de Hyndman y Fan: la primera categoría, en el orden declarado, cuya frecuencia
relativa acumulada alcanza p (Anexo A.3, RF-CAL-08). El convenio de cuantil de la
Tabla 17 no interviene.

La nota del Anexo B.8 señala los dos errores que este conjunto detecta, y cada
uno tiene aquí su prueba:

* interpolar sobre los códigos de las categorías, que daría 3.5 como mediana y
  2.75 como primer cuartil;
* ordenar las categorías alfabéticamente, que cambia los tres cuartiles.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

from core.descriptive import (
    count,
    cv,
    mean,
    median,
    missing_count,
    mode,
    standard_error,
    std_dev,
    total,
    value_range,
    variance,
)
from core.frequency import frequency_table
from core.models import (
    CalcOptions,
    DomainError,
    OrdinalQuantileStep,
    QuantileType,
    Result,
    Scale,
    Variable,
)
from core.position import compute, iqr, maximum, minimum, percentile, quantile, quartile

ORDEN: tuple[str, ...] = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")

#: Tabla 42: trece casos, el quinto vacío.
SATISFACCION: tuple[str | None, ...] = (
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
)  # fmt: skip

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)


@pytest.fixture
def satisfaccion() -> Variable:
    return Variable(name="Satisfacción", scale=Scale.ORDINAL, values=SATISFACCION, categories=ORDEN)


def ordinal(valores: tuple[str | None, ...], categorias: tuple[str, ...]) -> Variable:
    return Variable(name="X", scale=Scale.ORDINAL, values=valores, categories=categorias)


def avisos_de_limite(resultado: Result) -> list[str]:
    return [aviso for aviso in resultado.warnings if "límite" in aviso]


# ─────────────────── Tabla 43: tabla de frecuencias ───────────────────


def test_tabla_de_frecuencias_en_el_orden_declarado(satisfaccion: Variable) -> None:
    tabla = frequency_table(satisfaccion, TIPO_7)
    filas = [
        (
            c.label,
            c.absolute,
            round(c.relative, 4),
            c.cumulative_absolute,
            round(c.cumulative_relative, 4),
        )
        for c in tabla.classes
    ]
    assert filas == [
        ("Muy baja", 1, 0.0833, 1, 0.0833),
        ("Baja", 2, 0.1667, 3, 0.25),
        ("Media", 3, 0.25, 6, 0.5),
        ("Alta", 4, 0.3333, 10, 0.8333),
        ("Muy alta", 2, 0.1667, 12, 1.0),
    ]


# ─────────────────── Tabla 44, medida a medida ───────────────────


def test_casos_validos_y_omitidos(satisfaccion: Variable) -> None:
    assert count(satisfaccion).value == 12
    assert missing_count(satisfaccion).value == 1


def test_moda(satisfaccion: Variable) -> None:
    assert mode(satisfaccion).value == ("Alta",)


def test_minimo_y_maximo_son_las_categorias_extremas_observadas(satisfaccion: Variable) -> None:
    assert minimum(satisfaccion).value == "Muy baja"
    assert maximum(satisfaccion).value == "Muy alta"


@pytest.mark.parametrize(("k", "esperada"), [(1, "Baja"), (2, "Media"), (3, "Alta")])
def test_cuartiles(satisfaccion: Variable, k: int, esperada: str) -> None:
    assert quartile(satisfaccion, k, TIPO_7).value == esperada


def test_mediana(satisfaccion: Variable) -> None:
    resultado = median(satisfaccion)
    assert resultado.value == "Media"
    assert resultado.key == "mediana"


def test_percentil_90(satisfaccion: Variable) -> None:
    assert percentile(satisfaccion, 90, TIPO_7).value == "Muy alta"


def test_se_puede_calcular_por_clave(satisfaccion: Variable) -> None:
    assert compute("q1", satisfaccion, TIPO_7).value == "Baja"
    assert compute("minimo", satisfaccion, TIPO_7).value == "Muy baja"


# ─────────────────── los dos errores que detecta el Anexo B.8 ───────────────────


def test_no_se_interpola_sobre_los_codigos_de_las_categorias(satisfaccion: Variable) -> None:
    """Interpolando sobre los códigos 1 a 5 saldrían 2.75 y 3.5, que no son categorías."""
    for resultado in (quartile(satisfaccion, 1, TIPO_7), median(satisfaccion)):
        assert isinstance(resultado.value, str)
        assert resultado.value in ORDEN


def test_el_orden_alfabetico_cambiaria_los_tres_cuartiles() -> None:
    """Con el orden alfabético declarado salen otros tres cuartiles.

    Prueba que el cálculo usa el orden declarado y no ordena por su cuenta: si
    ordenara alfabéticamente, los cuartiles de la Tabla 44 no se reproducirían.
    """
    alfabetico = ordinal(SATISFACCION, tuple(sorted(ORDEN)))
    cuartiles = [quartile(alfabetico, k, TIPO_7).value for k in (1, 2, 3)]
    assert cuartiles == ["Alta", "Baja", "Media"]


def test_el_convenio_de_cuantil_no_interviene_en_escala_ordinal(satisfaccion: Variable) -> None:
    """Tabla 17: en escala ordinal se usa siempre el tipo 1."""
    for k in (1, 2, 3):
        assert quartile(satisfaccion, k, TIPO_6).value == quartile(satisfaccion, k, TIPO_7).value


# ─────────────────── explicación (RF-EXP-04) ───────────────────


def test_la_explicacion_muestra_la_frecuencia_acumulada_que_alcanza_p(
    satisfaccion: Variable,
) -> None:
    sustitucion = quartile(satisfaccion, 1, TIPO_7).explanation.substitution
    for fragmento in ("3/12", "0.25", "«Baja»"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_la_explicacion_declara_el_metodo_y_el_orden(satisfaccion: Variable) -> None:
    convenio = quartile(satisfaccion, 1, TIPO_7).explanation.convention
    assert "tipo 1" in convenio
    assert "Muy baja < Baja < Media < Alta < Muy alta" in convenio


def test_la_formula_no_interpola(satisfaccion: Variable) -> None:
    assert r"\lceil" in quartile(satisfaccion, 1, TIPO_7).explanation.formula_latex


def test_en_escala_ordinal_no_hay_convenio_alternativo(satisfaccion: Variable) -> None:
    assert quartile(satisfaccion, 1, TIPO_7).explanation.alternative is None


def test_se_advierte_cuando_el_cuartil_cae_en_el_limite(satisfaccion: Variable) -> None:
    """H(Baja) = 0.25 exactamente: el primer cuartil está entre «Baja» y «Media»."""
    avisos = avisos_de_limite(quartile(satisfaccion, 1, TIPO_7))
    assert len(avisos) == 1
    assert "«Baja»" in avisos[0]
    assert "«Media»" in avisos[0]


def test_la_mediana_tambien_advierte_del_limite(satisfaccion: Variable) -> None:
    avisos = avisos_de_limite(median(satisfaccion))
    assert len(avisos) == 1
    assert "«Media»" in avisos[0]
    assert "«Alta»" in avisos[0]


def test_sin_limite_no_hay_aviso(satisfaccion: Variable) -> None:
    """H(Alta) = 0.8333 > 0.75: el tercer cuartil no está en ningún límite."""
    assert avisos_de_limite(quartile(satisfaccion, 3, TIPO_7)) == []


@pytest.mark.parametrize(
    ("calcula", "esperado"),
    [
        (lambda v: quartile(v, 1, TIPO_7), OrdinalQuantileStep(order=0.25, position=3, category="Baja", cumulative_relative=0.25, boundary_with="Media")),
        (median, OrdinalQuantileStep(order=0.5, position=6, category="Media", cumulative_relative=0.5, boundary_with="Alta")),
        (lambda v: quartile(v, 3, TIPO_7), OrdinalQuantileStep(order=0.75, position=9, category="Alta", cumulative_relative=10 / 12, boundary_with=None)),
        (lambda v: percentile(v, 90, TIPO_7), OrdinalQuantileStep(order=0.9, position=11, category="Muy alta", cumulative_relative=1.0, boundary_with=None)),
        (lambda v: quantile(v, 0.0, TIPO_7), OrdinalQuantileStep(order=0.0, position=1, category="Muy baja", cumulative_relative=1 / 12, boundary_with=None)),
    ],
    ids=["q1_en_el_limite", "mediana_en_el_limite", "q3", "percentil_90", "orden_cero"],
)  # fmt: skip
def test_la_frecuencia_acumulada_que_alcanza_p_viaja_como_datos(
    satisfaccion: Variable, calcula: Callable[[Variable], Result], esperado: object
) -> None:
    """E-22: el panel la muestra aparte (RF-EXP-04), con el límite si lo hay (Anexo B.8)."""
    assert calcula(satisfaccion).explanation.quantile_step == esperado


def test_el_minimo_explica_que_sigue_el_orden_declarado(satisfaccion: Variable) -> None:
    explicacion = minimum(satisfaccion).explanation
    assert "orden declarado" in explicacion.convention
    assert "«Muy baja»" in explicacion.substitution


def test_con_muchas_categorias_la_explicacion_se_abrevia_y_lo_dice() -> None:
    """RF-EXP-03: pasadas veinte, se abrevia la enumeración, advirtiéndolo."""
    categorias = tuple(f"c{i:02d}" for i in range(25))
    explicacion = quantile(ordinal(categorias, categorias), 1.0, TIPO_7).explanation
    assert "…" in explicacion.substitution
    assert "enumeración abreviada" in explicacion.substitution
    assert "c00 < c01 < c02 < … < c24 (25 categorías)" in explicacion.convention


# ─────────────────── casos límite ───────────────────


def test_la_posicion_se_calcula_en_aritmetica_exacta() -> None:
    """Siete «A» y noventa y tres «B»: el percentil 7 es «A».

    La regla de la ERS es «primera categoría con Hᵢ ≥ p», y H(A) = 7/100 = 0.07.
    En coma flotante, 100 × 0.07 = 7.000000000000001, y redondear al alza
    llevaría a la octava observación, «B». NumPy, con ``inverted_cdf``, comete
    ese error; por eso aquí la posición no se calcula en coma flotante.
    """
    variable = ordinal(("A",) * 7 + ("B",) * 93, ("A", "B"))
    assert percentile(variable, 7, TIPO_7).value == "A"
    assert quantile(variable, 0.07, TIPO_7).value == "A"
    assert len(avisos_de_limite(percentile(variable, 7, TIPO_7))) == 1


def test_los_ordenes_extremos_dan_la_primera_y_la_ultima_categoria(satisfaccion: Variable) -> None:
    primero = quantile(satisfaccion, 0.0, TIPO_7)
    ultimo = quantile(satisfaccion, 1.0, TIPO_7)
    assert (primero.value, ultimo.value) == ("Muy baja", "Muy alta")
    assert avisos_de_limite(primero) == []
    assert avisos_de_limite(ultimo) == []


def test_las_categorias_sin_observaciones_se_saltan() -> None:
    """Con «A» y «C» observadas y «B» vacía, la mediana está entre «A» y «C»."""
    variable = ordinal(("C", "A"), ("A", "B", "C"))
    assert minimum(variable).value == "A"
    assert maximum(variable).value == "C"
    resultado = quartile(variable, 2, TIPO_7)
    assert resultado.value == "A"
    avisos = avisos_de_limite(resultado)
    assert len(avisos) == 1
    assert "«C»" in avisos[0]
    assert "«B»" not in avisos[0]


def test_con_una_sola_observacion_todo_vale_esa_categoria() -> None:
    unica = ordinal(("Media",), ORDEN)
    assert minimum(unica).value == maximum(unica).value == "Media"
    assert [quartile(unica, k, TIPO_7).value for k in (1, 2, 3)] == ["Media"] * 3


def test_sin_valores_validos_no_es_calculable() -> None:
    vacia = ordinal((None, None), ORDEN)
    for resultado in (
        quartile(vacia, 1, TIPO_7),
        median(vacia),
        minimum(vacia),
        maximum(vacia),
        percentile(vacia, 90, TIPO_7),
    ):
        assert resultado.value is None
        assert resultado.not_computable_reason


def test_las_modas_empatadas_siguen_el_orden_declarado() -> None:
    """RF-TIP-05: el orden declarado se conserva también al enumerar modas."""
    variable = ordinal(("alto", "bajo", "alto", "bajo", "medio"), ("bajo", "medio", "alto"))
    assert mode(variable).value == ("bajo", "alto")


# ─────────────────── invariantes y contraste con NumPy ───────────────────


def test_el_orden_de_entrada_no_altera_nada(satisfaccion: Variable) -> None:
    """INV-8."""
    revuelta = ordinal(tuple(reversed(SATISFACCION)), ORDEN)
    for medida in (minimum, maximum, median, mode):
        assert medida(revuelta).value == medida(satisfaccion).value
    for k in (1, 2, 3):
        assert quartile(revuelta, k, TIPO_7).value == quartile(satisfaccion, k, TIPO_7).value


def _conjuntos_aleatorios(cuantos: int) -> list[tuple[Variable, np.ndarray]]:
    """Variables ordinales con semilla fija, con categorías vacías y repeticiones."""
    generador = np.random.default_rng(20260912)
    conjuntos = []
    for _ in range(cuantos):
        k = int(generador.integers(2, 8))
        categorias = tuple(f"c{i}" for i in range(k))
        n = int(generador.integers(1, 80))
        posiciones = np.sort(generador.integers(1, k + 1, size=n))
        valores = tuple(categorias[p - 1] for p in generador.permutation(posiciones))
        conjuntos.append((ordinal(valores, categorias), posiciones))
    return conjuntos


def test_invariante_de_ordenacion_en_escala_ordinal() -> None:
    """INV-1, con el orden declarado: mínimo ≤ Q1 ≤ mediana ≤ Q3 ≤ máximo."""
    for variable, _ in _conjuntos_aleatorios(300):
        orden = variable.category_order()
        valores = [
            minimum(variable).value,
            quartile(variable, 1, TIPO_7).value,
            median(variable).value,
            quartile(variable, 3, TIPO_7).value,
            maximum(variable).value,
        ]
        indices = [orden.index(v) for v in valores if isinstance(v, str)]
        assert len(indices) == 5
        assert indices == sorted(indices)


def test_coincide_con_numpy_inverted_cdf() -> None:
    """Red de seguridad: NumPy implementa el tipo 1 como ``inverted_cdf``.

    Se contrasta con órdenes p que se representan exactamente en binario y con
    órdenes aleatorios, que no coinciden con un límite: en esos casos NumPy no
    arrastra el error de coma flotante que muestra la prueba de aritmética exacta.
    """
    generador = np.random.default_rng(7)
    fijos = (0.0, 0.125, 0.25, 0.5, 0.75, 0.875, 1.0)
    for variable, posiciones in _conjuntos_aleatorios(300):
        orden = variable.category_order()
        for p in (*fijos, *(float(x) for x in generador.random(3))):
            referencia = orden[int(np.quantile(posiciones, p, method="inverted_cdf")) - 1]
            assert quantile(variable, p, TIPO_7).value == referencia, f"n={len(posiciones)}, p={p}"


# ─────────────────── lo que la escala ordinal no admite (Anexo B.7) ───────────────────


def test_el_rango_intercuartilico_se_rechaza(satisfaccion: Variable) -> None:
    with pytest.raises(DomainError, match="restar categorías"):
        iqr(satisfaccion, TIPO_7)


@pytest.mark.parametrize(
    "medida",
    [total, mean, variance, std_dev, value_range, cv, standard_error],
    ids=["suma", "media", "varianza", "desv_tipica", "rango", "cv", "error_tipico"],
)
def test_las_medidas_aritmeticas_se_rechazan(
    satisfaccion: Variable, medida: Callable[[Variable], Result]
) -> None:
    """Tabla 16: exigen operar con las categorías como si fueran números."""
    with pytest.raises(DomainError, match="ordinal"):
        medida(satisfaccion)
