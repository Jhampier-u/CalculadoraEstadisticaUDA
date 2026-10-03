"""Pruebas de normalidad: Anderson-Darling, Kolmogorov-Smirnov (Lilliefors) y Shapiro-Wilk.

Petición del solicitante en la reunión de avance del 30 de septiembre de 2026: un tipo de cálculo
más, por variable y no por grupos, en el que lo importante es el valor p.

Los valores esperados son los del Anexo B.9 de la ERS v1.8, obtenidos con R 4.5.3:

* Shapiro-Wilk, ``stats::shapiro.test`` (Royston 1995, algoritmo AS R94, en doble precisión);
* Anderson-Darling, ``nortest::ad.test`` 1.0.4 (D'Agostino y Stephens 1986);
* Kolmogorov-Smirnov con la media y la desviación típica estimadas de la muestra,
  ``nortest::lillie.test`` 1.0.4 (Lilliefors 1967; valor p de Dallal y Wilkinson 1986 y de
  Stephens 1974).

SciPy da los mismos estadísticos, salvo Shapiro-Wilk, que calcula en parte en precisión simple
y discrepa de R en la décima cifra. Los conjuntos son el Puntaje del Anexo B.1 (n = 24) y dos de
los certificados del NIST que ya usa la batería: Mavro (n = 50, en la frontera de las
recomendaciones) y Michelson (n = 100).

Escritas antes que la implementación.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import cast

import pytest

from core.models import DomainError, Scale, Variable
from core.normality import (
    NORMALITY_TESTS,
    SIGNIFICANCE_LEVEL,
    NormalityTestKey,
    normality_test,
    qq_plot,
    recommended_tests,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation"))

from nist import leer

PUNTAJES = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip

TOLERANCIA = 1e-12
"""Error relativo admitido frente a R. Las tres pruebas usan las mismas fórmulas que R en doble
precisión; lo único que difiere es la cuarta o quinta decimal más allá de la decimoquinta cifra de
la media, la desviación típica y la función de distribución normal."""

ANEXO_B9: dict[str, dict[str, object]] = {
    "B1_Puntaje": {
        "n": 24,
        "media": 74.125,
        "desv_tipica": 13.244564102335326,
        "shapiro_wilk": (0.91648248632029827, 0.048860008850896704),
        "anderson_darling": (0.44551987560449291, 0.25944457857778441),
        "kolmogorov_smirnov": (0.12863685658654031, 0.3842318476128046),
    },
    "NIST_Mavro": {
        "n": 50,
        "media": 2.0018560000000001,
        "desv_tipica": 0.0004291234540030854,
        "shapiro_wilk": (0.90079739425487326, 0.00051056555396677516),
        "anderson_darling": (1.6684654846579363, 0.00024127255156922091),
        "kolmogorov_smirnov": (0.14460105170473742, 0.010646222478320741),
    },
    "NIST_Michelso": {
        "n": 100,
        "media": 299.85239999999999,
        "desv_tipica": 0.079010547819050661,
        "shapiro_wilk": (0.98807432991317967, 0.51370392614669547),
        "anderson_darling": (0.46076385565196176, 0.25495663334009594),
        "kolmogorov_smirnov": (0.083424374273951885, 0.08289042847667448),
    },
}


def _conjunto(nombre: str) -> Variable:
    if nombre == "B1_Puntaje":
        return Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
    datos = tuple(float(v) for v in leer(nombre.removeprefix("NIST_")).datos)
    return Variable(name=nombre, scale=Scale.METRIC, values=datos)


def _cerca(obtenido: float | None, esperado: float) -> bool:
    assert obtenido is not None
    return abs(obtenido - esperado) <= TOLERANCIA * abs(esperado)


# ─────────────────────────────── los valores del Anexo B.9 ───────────────────────────────


@pytest.mark.parametrize("conjunto", sorted(ANEXO_B9))
@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_el_estadistico_y_el_valor_p_son_los_del_anexo_b9(
    conjunto: str, prueba: NormalityTestKey
) -> None:
    esperado = ANEXO_B9[conjunto]
    estadistico, valor_p = cast(tuple[float, float], esperado[prueba])
    resultado = normality_test(_conjunto(conjunto), prueba)
    assert resultado.not_computable_reason is None
    assert _cerca(resultado.statistic, estadistico), (resultado.statistic, estadistico)
    assert _cerca(resultado.p_value, valor_p), (resultado.p_value, valor_p)


@pytest.mark.parametrize("conjunto", sorted(ANEXO_B9))
def test_cada_prueba_da_tambien_n_la_media_y_la_desviacion_tipica(conjunto: str) -> None:
    """Como Minitab, que es lo que el solicitante enseñó en la reunión: N, media, desviación
    típica, el estadístico y el valor p. La desviación es la muestral, con n − 1, sea cual sea el
    criterio de la base de la varianza: así la definen las tres pruebas."""
    esperado = ANEXO_B9[conjunto]
    for prueba in NORMALITY_TESTS:
        resultado = normality_test(_conjunto(conjunto), prueba)
        assert resultado.used_n == esperado["n"]
        assert _cerca(resultado.mean, esperado["media"])  # type: ignore[arg-type]
        assert _cerca(resultado.std_dev, esperado["desv_tipica"])  # type: ignore[arg-type]


def test_los_simbolos_de_los_estadisticos() -> None:
    assert [
        normality_test(_conjunto("B1_Puntaje"), p).statistic_symbol for p in NORMALITY_TESTS
    ] == [
        "A²",
        "D",
        "W",
    ]


# ─────────────────────────────── la conclusión ───────────────────────────────


def test_el_nivel_de_significacion_es_el_del_acta() -> None:
    """«Lo importante es el valor p. Si es < 0.05 no es normal» (reunión del 30-sep-2026)."""
    assert SIGNIFICANCE_LEVEL == 0.05


def test_con_el_puntaje_shapiro_wilk_rechaza_la_normalidad_y_las_otras_dos_no() -> None:
    """El dato atípico 32 del Anexo B.1 basta para que Shapiro-Wilk, la de más potencia, rechace
    la normalidad (p = 0,0489), mientras Anderson-Darling y Kolmogorov-Smirnov no lo hacen. Es el
    caso que comprueba la conclusión en los dos sentidos con el mismo conjunto."""
    puntaje = _conjunto("B1_Puntaje")
    assert normality_test(puntaje, "shapiro_wilk").rejects_normality is True
    assert normality_test(puntaje, "anderson_darling").rejects_normality is False
    assert normality_test(puntaje, "kolmogorov_smirnov").rejects_normality is False


def test_la_conclusion_dice_lo_que_permite_decir_la_prueba() -> None:
    """Un valor p alto no prueba que los datos sean normales: solo dice que no hay motivo para
    rechazarlo. La conclusión lo dice así, y la del rechazo nombra el umbral."""
    puntaje = _conjunto("B1_Puntaje")
    rechazo = normality_test(puntaje, "shapiro_wilk").conclusion
    no_rechazo = normality_test(puntaje, "anderson_darling").conclusion
    assert "0.05" in rechazo and "se rechaza" in rechazo
    assert "no se rechaza" in no_rechazo


# ─────────────────────────────── la recomendación por tamaño ───────────────────────────────


@pytest.mark.parametrize(
    ("n", "recomendadas"),
    [
        (10, ("shapiro_wilk",)),
        (30, ("shapiro_wilk",)),
        (31, ("anderson_darling", "shapiro_wilk")),
        (49, ("anderson_darling", "shapiro_wilk")),
        (50, ("anderson_darling",)),
        (51, ("anderson_darling", "kolmogorov_smirnov")),
        (100, ("anderson_darling", "kolmogorov_smirnov")),
    ],
)
def test_la_recomendacion_por_tamano_es_la_del_acta(n: int, recomendadas: tuple[str, ...]) -> None:
    """Anderson-Darling con más de 30 datos, Kolmogorov-Smirnov con más de 50 y Shapiro-Wilk con
    menos de 50. Se recomiendan, no se imponen: las tres se ofrecen siempre."""
    assert recommended_tests(n) == recomendadas


def test_una_prueba_fuera_de_su_recomendacion_se_calcula_y_lo_advierte() -> None:
    resultado = normality_test(_conjunto("B1_Puntaje"), "anderson_darling")
    assert resultado.p_value is not None
    assert resultado.recommended is False
    assert any("Shapiro-Wilk" in aviso for aviso in resultado.warnings)


def test_la_prueba_recomendada_no_lleva_esa_advertencia() -> None:
    resultado = normality_test(_conjunto("B1_Puntaje"), "shapiro_wilk")
    assert resultado.recommended is True
    assert resultado.warnings == ()


# ─────────────────────────────── lo que no tiene sentido ───────────────────────────────


@pytest.mark.parametrize(
    ("prueba", "n"),
    [
        ("shapiro_wilk", 2),
        ("shapiro_wilk", 5001),
        ("anderson_darling", 7),
        ("kolmogorov_smirnov", 4),
    ],
)
def test_fuera_de_su_dominio_la_prueba_no_es_calculable_y_dice_por_que(
    prueba: NormalityTestKey, n: int
) -> None:
    """Shapiro-Wilk exige de 3 a 5000 datos (Royston 1995); Anderson-Darling, al menos 8, y
    Kolmogorov-Smirnov, al menos 5, para que valgan sus valores p (D'Agostino y Stephens 1986;
    Dallal y Wilkinson 1986). Fuera de ahí no se devuelve un número: se dice por qué (RF-CAL-12)."""
    variable = Variable(name="X", scale=Scale.METRIC, values=tuple(float(i % 7) for i in range(n)))
    resultado = normality_test(variable, prueba)
    assert resultado.statistic is None and resultado.p_value is None
    assert resultado.rejects_normality is None
    assert resultado.not_computable_reason
    assert str(n) in resultado.not_computable_reason


@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_sin_variacion_no_hay_prueba(prueba: NormalityTestKey) -> None:
    variable = Variable(name="X", scale=Scale.METRIC, values=(5.0,) * 20)
    resultado = normality_test(variable, prueba)
    assert resultado.p_value is None
    assert resultado.not_computable_reason


@pytest.mark.parametrize("escala", [Scale.ORDINAL, Scale.NOMINAL])
def test_solo_se_prueba_la_normalidad_de_una_variable_metrica(escala: Scale) -> None:
    """La distribución normal es de una variable métrica. Ofrecerla para otra escala es un error
    de programación: la aplicación pregunta antes a la matriz de compatibilidad."""
    orden = ("a", "b", "c") if escala is Scale.ORDINAL else None
    variable = Variable(
        name="X", scale=escala, values=("a", "b", "c", "a", "b", "c", "a", "b"), categories=orden
    )
    with pytest.raises(DomainError):
        normality_test(variable, "shapiro_wilk")


# ─────────────────────────────── determinismo y ausentes ───────────────────────────────


@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_el_orden_de_los_datos_no_cambia_nada(prueba: NormalityTestKey) -> None:
    """Regla invariable 1: mismos datos, mismo resultado, sin depender del orden de llegada."""
    barajados = list(PUNTAJES)
    random.Random(20260930).shuffle(barajados)
    original = normality_test(_conjunto("B1_Puntaje"), prueba)
    otro = normality_test(
        Variable(name="Puntaje", scale=Scale.METRIC, values=tuple(barajados)), prueba
    )
    assert (otro.statistic, otro.p_value) == (original.statistic, original.p_value)


@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_los_ausentes_se_omiten_y_se_cuentan(prueba: NormalityTestKey) -> None:
    con_huecos = Variable(
        name="Puntaje", scale=Scale.METRIC, values=(None, *PUNTAJES[:12], None, *PUNTAJES[12:])
    )
    resultado = normality_test(con_huecos, prueba)
    completo = normality_test(_conjunto("B1_Puntaje"), prueba)
    assert (resultado.used_n, resultado.missing_n) == (24, 2)
    assert (resultado.statistic, resultado.p_value) == (completo.statistic, completo.p_value)


# ─────────────────────────────── la explicación ───────────────────────────────


@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_la_explicacion_dice_como_se_obtuvo(prueba: NormalityTestKey) -> None:
    """Regla invariable 2: ningún resultado sin su fórmula, su criterio y su sustitución."""
    resultado = normality_test(_conjunto("B1_Puntaje"), prueba)
    explicacion = resultado.explanation
    assert explicacion.formula_latex and explicacion.reference and explicacion.definition
    assert "0.05" in explicacion.convention
    assert "n = 24" in explicacion.substitution
    assert resultado.statistic_symbol in explicacion.substitution


# ─────────────────────────────── el gráfico Q-Q ───────────────────────────────


def test_el_grafico_q_q_coincide_con_qqnorm_de_r() -> None:
    """Los cuantiles teóricos son los de ``qqnorm`` de R: Φ⁻¹ de los puntos de ``ppoints``, que
    son (i − 3/8)/(n + 1/4) hasta n = 10 y (i − 1/2)/n a partir de ahí. La recta de referencia es
    la de la normal ajustada, x̄ + s·z, como la línea roja de Minitab."""
    grafico = qq_plot(_conjunto("B1_Puntaje"))
    assert grafico is not None
    esperados_inicio = (
        -2.0368341317013887,
        -1.5341205443525459,
        -1.2581615610630965,
        -1.0544724517700528,
    )
    esperados_final = (
        1.0544724517700528,
        1.2581615610630972,
        1.5341205443525459,
        2.0368341317013874,
    )
    for obtenido, esperado in zip(
        grafico.theoretical[:4] + grafico.theoretical[-4:],
        esperados_inicio + esperados_final,
        strict=True,
    ):
        assert abs(obtenido - esperado) <= 1e-12 * abs(esperado)
    assert grafico.observed == tuple(sorted(float(v) for v in PUNTAJES))
    assert grafico.intercept == pytest.approx(74.125, rel=1e-15)
    assert grafico.slope == pytest.approx(13.244564102335326, rel=1e-12)


def test_con_pocos_datos_los_puntos_son_los_de_blom() -> None:
    """Con n ≤ 10, ``ppoints`` usa a = 3/8: el primer punto de ocho datos es 0,625/8,25."""
    grafico = qq_plot(
        Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0))
    )
    assert grafico is not None
    from scipy.special import ndtri

    assert grafico.theoretical[0] == pytest.approx(float(ndtri(0.625 / 8.25)), rel=1e-15)


def test_la_recta_del_grafico_q_q_va_del_menor_al_mayor_cuantil_teorico() -> None:
    """Los extremos de la recta de referencia se calculan en el núcleo: la pantalla solo dibuja."""
    grafico = qq_plot(_conjunto("B1_Puntaje"))
    assert grafico is not None
    assert grafico.line_x == (grafico.theoretical[0], grafico.theoretical[-1])
    assert grafico.line_y == tuple(grafico.intercept + grafico.slope * z for z in grafico.line_x)


@pytest.mark.parametrize(("valores", "a"), [(PUNTAJES, "1/2"), (PUNTAJES[:8], "3/8")])
def test_el_grafico_q_q_explica_como_se_obtuvieron_sus_puntos(
    valores: tuple[int, ...], a: str
) -> None:
    """Regla invariable 2: ningún resultado sin su fórmula, su criterio y su sustitución."""
    grafico = qq_plot(Variable(name="X", scale=Scale.METRIC, values=valores))
    assert grafico is not None
    explicacion = grafico.explanation
    assert r"\Phi^{-1}" in explicacion.formula_latex
    assert "3/8" in explicacion.convention and "1/2" in explicacion.convention
    assert explicacion.substitution.startswith(f"n = {len(valores)} ; a = {a} ; z₁ = Φ⁻¹(")
    assert "Blom (1958)" in explicacion.reference
    assert explicacion.definition


# ─────────────────────────────── los tramos del valor p ───────────────────────────────


def _cuantiles_de_blom(n: int) -> tuple[float, ...]:
    """Los datos de ``qnorm(ppoints(n))`` de R."""
    from scipy.special import ndtri

    a = 3 / 8 if n <= 10 else 1 / 2
    return tuple(float(ndtri((i - a) / (n + 1 - 2 * a))) for i in range(1, n + 1))


TRAMOS: list[tuple[str, NormalityTestKey, tuple[float, ...], float, float]] = [
    ("shapiro_tres_datos", "shapiro_wilk", (1.0, 2.0, 4.0), 0.96428571428571419, 0.6368868450289632),
    ("shapiro_cinco_datos", "shapiro_wilk", (1.0, 2.0, 3.0, 5.0, 9.0), 0.91240065615881294, 0.48215053017339193),
    ("anderson_z_menor_que_0_2", "anderson_darling", _cuantiles_de_blom(20), 0.044267321063344411, 0.99990319128112581),
    ("anderson_z_desde_10", "anderson_darling", tuple(float(i**3) for i in range(1, 201)), 12.724154917880014, 3.7e-24),
    ("lilliefors_mas_de_100", "kolmogorov_smirnov", tuple(z**3 for z in _cuantiles_de_blom(150)), 0.23732215062487527, 3.8364545268662246e-23),
    ("lilliefors_p_uno", "kolmogorov_smirnov", _cuantiles_de_blom(5), 0.10857487408514555, 1.0),
]  # fmt: skip
"""Los tramos de los valores p que no recorren los conjuntos del Anexo B.9, con los valores de R 4.5.3
y nortest 1.0.4: el valor p exacto de Shapiro-Wilk con 3 datos y su rama de 4 y 5 datos; los dos
extremos de Anderson-Darling; y Kolmogórov-Smirnov con más de 100 datos y con K ≤ 0.302, donde
Stephens da p = 1."""


@pytest.mark.parametrize(
    ("prueba", "valores", "estadistico", "valor_p"),
    [tramo[1:] for tramo in TRAMOS],
    ids=[tramo[0] for tramo in TRAMOS],
)
def test_los_tramos_del_valor_p_que_no_recorre_el_anexo_b9_coinciden_con_r(
    prueba: NormalityTestKey, valores: tuple[float, ...], estadistico: float, valor_p: float
) -> None:
    resultado = normality_test(Variable(name="X", scale=Scale.METRIC, values=valores), prueba)
    assert resultado.statistic is not None and resultado.p_value is not None
    assert abs(resultado.statistic - estadistico) <= TOLERANCIA * abs(estadistico)
    assert abs(resultado.p_value - valor_p) <= TOLERANCIA * abs(valor_p)


@pytest.mark.parametrize("prueba", NORMALITY_TESTS)
def test_sin_media_o_desviacion_representables_la_prueba_no_es_calculable(
    prueba: NormalityTestKey,
) -> None:
    """La desviación típica de estos datos pasa del mayor doble: no hay valores tipificados."""
    resultado = normality_test(
        Variable(name="X", scale=Scale.METRIC, values=(1.79e308, -1.79e308) * 5), prueba
    )
    assert resultado.statistic is None and resultado.p_value is None
    assert resultado.not_computable_reason is not None
    assert "doble precisión" in resultado.not_computable_reason
