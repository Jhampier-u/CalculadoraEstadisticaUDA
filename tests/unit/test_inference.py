"""Inferencia de la escala de medida (RF-TIP-01 a RF-TIP-03).

Reglas, en este orden: si todos los valores no vacíos son numéricos, la variable es
métrica; si son textuales con 15 valores distintos o menos, nominal; con más de 15, se
marca como identificador. La escala ordinal nunca se infiere.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from core.inference import IDENTIFIER_DISTINCT_LIMIT, infer_scale
from core.models import Scale

PUNTAJE = [
    62,
    71,
    68,
    85,
    74,
    79,
    91,
    68,
    32,
    77,
    83,
    68,
    90,
    72,
    64,
    88,
    76,
    81,
    70,
    95,
    59,
    73,
    86,
    67,
]
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip
SATISFACCION = [
    "Alta",
    "Media",
    "Muy alta",
    "Baja",
    None,
    "Alta",
    "Muy baja",
    "Media",
    "Alta",
    "Baja",
    "Muy alta",
    "Media",
    "Alta",
]


def test_una_columna_numerica_es_metrica() -> None:
    """Anexo B.1: Puntaje es métrica."""
    inferida = infer_scale(PUNTAJE)
    assert (inferida.scale, inferida.identifier, inferida.categories_n) == (
        Scale.METRIC,
        False,
        None,
    )


def test_una_columna_de_texto_con_pocas_categorias_es_nominal() -> None:
    """Anexo B.1: Facultad es nominal, con 5 categorías."""
    inferida = infer_scale(FACULTAD)
    assert (inferida.scale, inferida.identifier, inferida.categories_n) == (Scale.NOMINAL, False, 5)


def test_la_escala_ordinal_nunca_se_infiere() -> None:
    """RF-TIP-03: el orden «Muy baja < … < Muy alta» no se deduce de los datos."""
    inferida = infer_scale(SATISFACCION)
    assert inferida.scale is Scale.NOMINAL
    assert inferida.categories_n == 5


def test_las_celdas_vacias_no_cuentan_ni_como_numero_ni_como_texto() -> None:
    assert infer_scale([62, None, 71, None]).scale is Scale.METRIC
    assert infer_scale(["Alta", None]).categories_n == 1


@pytest.mark.parametrize(
    ("distintos", "identificador"),
    [(IDENTIFIER_DISTINCT_LIMIT, False), (IDENTIFIER_DISTINCT_LIMIT + 1, True)],
)
def test_mas_de_15_textos_distintos_marcan_un_identificador(
    distintos: int, identificador: bool
) -> None:
    """RF-TIP-02: con 15 distintos es nominal; con 16, identificador."""
    valores = [f"Estudiante {i:02d}" for i in range(distintos)] * 2
    inferida = infer_scale(valores)
    assert inferida.scale is Scale.NOMINAL
    assert inferida.identifier is identificador
    assert inferida.categories_n == distintos


def test_el_limite_de_la_regla_es_el_de_la_ers() -> None:
    assert IDENTIFIER_DISTINCT_LIMIT == 15


def test_basta_un_texto_para_que_la_columna_no_sea_metrica() -> None:
    """RF-TIP-02 exige que todos los valores no vacíos sean numéricos."""
    inferida = infer_scale([*PUNTAJE, "N/A"])
    assert inferida.scale is Scale.NOMINAL
    assert inferida.identifier is True  # 23 valores distintos: 22 puntajes y «N/A»
    assert inferida.categories_n == 23


def test_un_valor_logico_no_es_un_numero() -> None:
    """``bool`` hereda de ``int`` en Python, pero verdadero y falso no son cantidades."""
    assert infer_scale([True, False, True]).scale is Scale.NOMINAL


def test_una_columna_sin_ningun_valor_es_metrica_por_vacuidad() -> None:
    """«Todos los valores no vacíos son numéricos» se cumple si no hay ninguno.

    Una columna vacía no tiene medidas calculables, y tratarla como identificador
    la sacaría del análisis sin motivo.
    """
    inferida = infer_scale([None, None])
    assert (inferida.scale, inferida.identifier, inferida.categories_n) == (
        Scale.METRIC,
        False,
        None,
    )
