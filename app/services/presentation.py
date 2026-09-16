"""Presentación de valores con los decimales del convenio (Tabla 17, RF-OUT-05).

Es el único sitio donde se redondea, y solo para mostrar: el valor calculado viaja
siempre completo al lado del presentado (RF-CAL-11). La pantalla y las exportaciones
toman el texto de aquí, así que no pueden discrepar.

Dos decisiones que la ERS no fija:

- Los empates se redondean hacia fuera del cero, como una hoja de cálculo: 72.5 con
  0 decimales es 73. Se redondea el valor exacto del número en doble precisión, así
  que 2.675, que en binario es algo menos, queda en 2.67.
- Un número que con esos decimales se leería 0 sin serlo, o que es tan grande que
  enseñaría cifras que el doble no guarda, se escribe en notación científica, como
  en las explicaciones del núcleo.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from core.explain import SCIENTIFIC_FROM, format_number

__all__ = ["present_number", "present_value"]


def present_number(value: float, decimals: int) -> str:
    """Un número con ``decimals`` decimales, o en notación científica si fija mentiría."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if value == 0:
        return f"{0:.{decimals}f}"
    magnitude = abs(value)
    if not math.isfinite(value) or magnitude >= SCIENTIFIC_FROM or magnitude < 10.0**-decimals:
        return format_number(value, decimals)
    quantum = Decimal(1).scaleb(-decimals)
    return str(Decimal(value).quantize(quantum, rounding=ROUND_HALF_UP))


def present_value(
    value: int | float | str | Sequence[int | float | str], decimals: int
) -> str | list[str]:
    """El valor de un resultado para mostrarlo: número, categoría o lista de ellos."""
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence):
        return [item if isinstance(item, str) else present_number(item, decimals) for item in value]
    return present_number(value, decimals)
