"""Nivel 2 de la batería: referencia independiente, SciPy y R (apartado 7.3.2)."""

from __future__ import annotations

import math

import pytest
from bateria import (
    MEDIDAS_NIVEL_2,
    TAMANO_MAXIMO,
    TOLERANCIA_NIVEL_2,
    discrepancia,
    error_relativo,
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


def test_la_bateria_detecta_un_convenio_equivocado() -> None:
    """Un motor que devuelve el Q3 del tipo 6 al pedirle el del tipo 7 tiene que fallar.

    Y solo en esa medida: el resto de las comparaciones no debe verse afectado.
    """
    sensibilidad = resultados().sensibilidad
    assert sensibilidad.problema_r is None, sensibilidad.problema_r
    assert sensibilidad.convenio_equivocado == ("q3_t7",)
