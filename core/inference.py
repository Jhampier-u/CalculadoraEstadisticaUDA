"""Inferencia de la escala de medida de una variable (RF-TIP-01 a RF-TIP-03).

La escala se asigna al cargar o importar los datos, con estas reglas y en este orden
(RF-TIP-02):

1. Si todos los valores no vacíos son numéricos, la variable es métrica.
2. Si son textuales y hay 15 valores distintos o menos, es nominal.
3. Si son textuales y hay más de 15, es nominal y se marca como identificador, que
   queda fuera del análisis salvo que el usuario indique lo contrario.

La escala ordinal nunca se infiere (RF-TIP-03): «bajo, medio, alto» no es deducible
de los datos, y el orden alfabético sería falso. Solo la declara el usuario.

La regla 1 se aplica al pie de la letra: basta un texto para que la columna no sea
métrica. Una columna de números con algún «N/A» se infiere nominal, y quien la conoce
la declara métrica después; sus textos quedan entonces señalados como incompatibles
con la escala (RF-DAT-07).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from core.models import CellValue, Scale

__all__ = ["IDENTIFIER_DISTINCT_LIMIT", "ScaleInference", "infer_scale"]

IDENTIFIER_DISTINCT_LIMIT: Final = 15
"""Hasta este número de valores distintos, una variable de texto es nominal (RF-TIP-02)."""

_NUMBER_TYPES: Final = frozenset({int, float})


@dataclass(frozen=True, slots=True)
class ScaleInference:
    """La escala inferida de una variable y lo que la justifica."""

    scale: Scale
    """Métrica o nominal: la ordinal nunca se infiere."""

    identifier: bool
    """Si es un texto con más de 15 valores distintos (RF-TIP-02)."""

    categories_n: int | None
    """Valores distintos de una variable de texto; ``None`` en las métricas (RF-TIP-07)."""


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def infer_scale(values: Sequence[CellValue | bool]) -> ScaleInference:
    """Escala de una variable a partir de sus valores. ``None`` es una celda vacía.

    Una variable sin ningún valor es métrica: «todos los valores no vacíos son
    numéricos» se cumple por vacuidad, y así no se la trata como identificador.

    Referencia: RF-TIP-02 y RF-TIP-03 de la ERS.
    """
    kinds = set(map(type, values))
    kinds.discard(type(None))
    # Por tipos antes que valor a valor: una columna de 100 000 números se resuelve en C.
    if kinds <= _NUMBER_TYPES or all(_is_number(value) for value in values if value is not None):
        return ScaleInference(scale=Scale.METRIC, identifier=False, categories_n=None)
    distinct = len(set(values) - {None})
    return ScaleInference(
        scale=Scale.NOMINAL,
        identifier=distinct > IDENTIFIER_DISTINCT_LIMIT,
        categories_n=distinct,
    )
