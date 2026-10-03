"""Nivel 2 de la batería: referencia independiente, SciPy y R (apartado 7.3.2)."""

from __future__ import annotations

import math

import pytest
from bateria import (
    MEDIDAS_NIVEL_2,
    TAMANO_MAXIMO,
    TOLERANCIA_NIVEL_2,
    discrepancia,
    discrepancia_ante_cero_exacto,
    error_relativo,
    forma_exactamente_nula,
    generar_conjuntos,
    resultados,
)

pytestmark = pytest.mark.validation


def test_r_se_ha_ejecutado_como_segunda_referencia() -> None:
    nivel = resultados().nivel2
    assert nivel.problema_r is None, nivel.problema_r
    assert nivel.version_r is not None
    assert nivel.version_r.startswith("R version")


def test_la_muestra_cubre_lo_que_exige_el_apartado_7_3_2() -> None:
    nivel = resultados().nivel2
    assert nivel.conjuntos >= 500
    assert nivel.tamano_minimo == 1
    assert nivel.tamano_maximo == TAMANO_MAXIMO
    assert 0 < nivel.con_repeticiones < nivel.conjuntos
    assert 0 < nivel.con_ausentes < nivel.conjuntos
    assert nivel.sin_repeticiones_ni_ausentes > 0


def test_la_muestra_es_reproducible_con_la_semilla() -> None:
    assert generar_conjuntos(20) == generar_conjuntos(20)


def test_las_medidas_de_posicion_se_comparan_con_los_dos_metodos() -> None:
    claves = {medida.clave for medida in MEDIDAS_NIVEL_2}
    for medida in ("q1", "q2", "q3", "ric", "cuantil", "percentil"):
        assert {f"{medida}_t7", f"{medida}_t6"} <= claves


@pytest.mark.parametrize("clave", [medida.clave for medida in MEDIDAS_NIVEL_2])
def test_la_medida_coincide_con_scipy_y_con_r(clave: str) -> None:
    contraste = next(c for c in resultados().nivel2.contrastes if c.medida.clave == clave)
    assert contraste.comparaciones >= 500
    assert contraste.cumple, (
        f"{contraste.medida.etiqueta}: error máximo {contraste.error_scipy} frente a SciPy "
        f"({contraste.peor_scipy}) y {contraste.error_r} frente a R ({contraste.peor_r}); "
        f"criterio: {contraste.criterio}."
    )


def test_el_error_relativo_sigue_el_criterio_de_1e_10() -> None:
    assert error_relativo(1.0 + 5e-11, 1.0) <= TOLERANCIA_NIVEL_2
    assert error_relativo(1.0 + 2e-10, 1.0) > TOLERANCIA_NIVEL_2
    assert error_relativo(None, None) == 0.0
    assert math.isinf(error_relativo(None, 3.5))
    assert math.isinf(error_relativo(3.5, None))
    assert math.isinf(error_relativo(1e-300, 0.0))
    assert discrepancia((1.0,), (1.0, 2.0), exacta=False) == math.inf
    assert discrepancia((68.0,), (), exacta=True) == math.inf


def test_la_asimetria_y_la_curtosis_se_comparan_con_scipy_y_con_r() -> None:
    """Apartado 7.3.2: son dos de las medidas que el NIST no certifica."""
    medidas = {medida.clave: medida for medida in MEDIDAS_NIVEL_2}
    assert medidas["asimetria"].funcion_scipy == "scipy.stats.skew(bias=True)"
    assert medidas["curtosis"].funcion_scipy == "scipy.stats.kurtosis(fisher=True, bias=True)"
    assert not medidas["asimetria"].exacta and not medidas["curtosis"].exacta


@pytest.mark.parametrize(
    ("validos", "asimetria", "curtosis"),
    [
        ((1.0, 3.0), True, False),  # dos valores: g₁ = 0 y g₂ = −2
        ((0.1, 0.1, 0.7, 0.7), True, False),  # simétricos
        ((1.0, 2.0, 6.0), False, False),
        ((5.0, 5.0), False, False),  # sin variación no hay coeficiente, ni nulo ni no nulo
        ((0.1, 0.2), True, False),  # la media en coma flotante no es exacta, el cero sí
    ],
)
def test_el_valor_exacto_nulo_se_decide_en_aritmetica_racional(
    validos: tuple[float, ...], asimetria: bool, curtosis: bool
) -> None:
    assert forma_exactamente_nula(validos) == {"asimetria": asimetria, "curtosis": curtosis}


def test_con_valor_exacto_cero_el_motor_tiene_que_quedar_tan_cerca_como_la_referencia() -> None:
    """Con un valor exacto nulo, el error relativo no está definido para ninguna implementación en
    coma flotante: SciPy y R devuelven ruido de redondeo, y no coinciden ni entre sí. Se exige lo
    único que tiene sentido, y no es más laxo: que el motor quede al menos tan cerca del valor
    exacto como la referencia. Con una referencia que da el cero exacto, el motor tiene que darlo."""
    assert discrepancia_ante_cero_exacto((1.8e-17,), (5.5e-15,)) == 0.0
    assert discrepancia_ante_cero_exacto((-1.8e-17,), (5.5e-15,)) == 0.0
    assert discrepancia_ante_cero_exacto((0.0,), (0.0,)) == 0.0
    assert math.isinf(discrepancia_ante_cero_exacto((1e-17,), (0.0,)))
    assert math.isinf(discrepancia_ante_cero_exacto((6e-15,), (5.5e-15,)))
    assert math.isinf(discrepancia_ante_cero_exacto((None,), (0.0,)))
    assert discrepancia_ante_cero_exacto((None,), (None,)) == 0.0


def test_la_muestra_ejercita_la_asimetria_de_valor_exacto_cero() -> None:
    """Los conjuntos de dos valores y los simétricos: si no hubiera ninguno, la regla no se probaría."""
    contraste = next(c for c in resultados().nivel2.contrastes if c.medida.clave == "asimetria")
    assert contraste.ceros_exactos > 0


def test_las_pruebas_de_normalidad_se_comparan_con_r() -> None:
    """Anexo A.8 de la ERS v1.8: estadístico y valor p de las tres pruebas, y los cuantiles teóricos
    del gráfico Q-Q, contra las implementaciones de R: stats::shapiro.test, nortest::ad.test,
    nortest::lillie.test y qnorm(ppoints(n))."""
    medidas = {medida.clave: medida for medida in MEDIDAS_NIVEL_2}
    funciones_r = {
        "shapiro_w": "shapiro.test",
        "shapiro_p": "shapiro.test",
        "anderson_a2": "nortest::ad.test",
        "anderson_p": "nortest::ad.test",
        "lilliefors_d": "nortest::lillie.test",
        "lilliefors_p": "nortest::lillie.test",
        "qq_teoricos": "qnorm(ppoints(n))",
    }
    for clave, funcion in funciones_r.items():
        assert medidas[clave].funcion_r == funcion
        assert not medidas[clave].exacta


def test_scipy_solo_cuenta_donde_es_una_referencia_valida() -> None:
    """Apartado 7.3.2 de la ERS v1.8. SciPy calcula Shapiro-Wilk en parte en precisión simple, así
    que su discrepancia se muestra sin contar; y no tiene el valor p de Anderson-Darling de
    D'Agostino y Stephens ni el de Lilliefors. Para esas medidas, la referencia es R."""
    medidas = {medida.clave: medida for medida in MEDIDAS_NIVEL_2}
    assert {
        clave: medidas[clave].scipy for clave in medidas if medidas[clave].scipy != "contrasta"
    } == {
        "shapiro_w": "informa",
        "shapiro_p": "informa",
        "anderson_p": "no",
        "lilliefors_p": "no",
    }
    for clave in ("anderson_a2", "lilliefors_d", "qq_teoricos"):
        assert medidas[clave].scipy == "contrasta"


def test_la_bateria_detecta_un_convenio_equivocado() -> None:
    """Un motor que devuelve el Q3 del tipo 6 al pedirle el del tipo 7 tiene que fallar.

    Y solo en esa medida: el resto de las comparaciones no debe verse afectado.
    """
    sensibilidad = resultados().sensibilidad
    assert sensibilidad.problema_r is None, sensibilidad.problema_r
    assert sensibilidad.convenio_equivocado == ("q3_t7",)
