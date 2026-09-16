"""Construcción de resultados explicados y utilidades de presentación.

Todo módulo de cálculo del núcleo compone sus resultados aquí, de modo que la
forma de la explicación sea la misma venga de donde venga: la parte editorial
—nombre, definición y referencia— se toma del catálogo, y quien calcula solo
aporta lo que depende de los datos y del convenio.

Que exista este módulo es consecuencia de PR-2: si la explicación se ensamblara
en cada sitio, tarde o temprano alguno devolvería un resultado a medias.

El convenio es obligatorio incluso en los resultados «no calculables»: un
marcador como «—» no explica nada, y la prueba del registro de explicabilidad
(``tests/unit/test_explicabilidad.py``) lo trata como un campo vacío.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal, localcontext

from core.catalog import measure_info
from core.models import Explanation, QuantileStep, Result, Scalar

__all__ = [
    "ABOVE_RANGE",
    "BELOW_RANGE",
    "MAX_ENUMERATED",
    "SMALL_SAMPLE",
    "build_result",
    "enumerate_terms",
    "enumerate_texts",
    "enumerate_values",
    "format_category_order",
    "format_cumulative",
    "format_number",
    "format_scaled",
    "not_computable",
    "size_warnings",
    "with_abbreviation_note",
]

SMALL_SAMPLE = 5
"""Por debajo de este tamaño se advierte, sin impedir el cálculo (RF-CAL-10)."""

MAX_ENUMERATED = 20
"""A partir de aquí la sustitución numérica se abrevia, indicándolo (RF-EXP-03)."""

NO_VALID_DATA = "no hay ningún valor válido sobre el que calcular."
"""Motivo de «no calculable» más frecuente. Se comparte para no reescribirlo."""

ABOVE_RANGE = (
    "el resultado supera el mayor valor representable en doble precisión (1.797693 × 10³⁰⁸)."
)
"""Motivo de «no calculable» cuando el valor exacto no cabe en un doble (Tabla 31)."""

BELOW_RANGE = (
    "el resultado es distinto de cero, pero menor que el menor valor representable en "
    "doble precisión, y se redondearía a cero."
)
"""Motivo de «no calculable» cuando el valor exacto se redondearía a cero (Tabla 31).

Devolver ese cero sería afirmar, por ejemplo, que unos datos que varían no varían.
"""

SCIENTIFIC_FROM = 1e15
"""A partir de esta magnitud un número se escribe en notación científica.

Más allá, la notación fija enseña cifras que el doble no tiene: 10³⁰⁸ ocuparía
309 caracteres.
"""

_SUPERSCRIPTS = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def _scientific(text: str) -> str:
    """Pasa ``3.200000e+308`` a ``3.2 × 10³⁰⁸``, la notación de la ERS."""
    mantissa, exponent = text.split("e")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    return f"{mantissa} × 10{str(int(exponent)).translate(_SUPERSCRIPTS)}"


def format_number(value: float, decimals: int = 6) -> str:
    """Formatea un número para la explicación, sin ceros de relleno.

    En notación fija salvo cuando esta mentiría: un valor distinto de cero que
    con esos decimales se leería «0», o uno tan grande que exhibiría cifras que
    el doble no guarda. Esos van en notación científica, con siete cifras
    significativas.

    Solo afecta al texto: el valor que devuelve el resultado conserva toda la
    precisión del cálculo (RF-CAL-11).
    """
    magnitude = abs(value)
    if (
        value != 0
        and math.isfinite(value)
        and (magnitude >= SCIENTIFIC_FROM or magnitude < 10.0**-decimals)
    ):
        return _scientific(f"{value:.{decimals}e}")
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def format_scaled(mantissa: float, exponent: int, decimals: int = 6) -> str:
    """Formatea ``mantissa · 2^exponent``, quepa o no en doble precisión.

    Sirve para que la sustitución numérica muestre una suma de cuadrados o una
    suma que se ha calculado escalada, sin desbordamiento, aunque su valor no
    sea representable como doble.
    """
    try:
        value = math.ldexp(mantissa, exponent)
    except OverflowError:
        value = math.inf
    if mantissa == 0 or (math.isfinite(value) and abs(value) >= sys.float_info.min):
        return format_number(value, decimals)
    with localcontext() as context:
        context.prec = decimals + 10
        exact = Decimal(mantissa) * Decimal(2) ** exponent
    return _scientific(f"{exact:.{decimals}e}")


def enumerate_values(values: Sequence[float], separator: str = " + ") -> tuple[str, bool]:
    """Enumera valores para la sustitución, abreviando cuando son muchos.

    Returns:
        El texto y si se ha abreviado, para que quien lo use pueda decirlo
        expresamente, como exige RF-EXP-03.
    """
    return enumerate_terms(values, format_number, separator)


def enumerate_terms(
    values: Sequence[float], term: Callable[[float], str], separator: str = " + "
) -> tuple[str, bool]:
    """Como :func:`enumerate_values`, pero cada valor se escribe con ``term``.

    Solo se escriben los términos que se muestran: con 100 000 valores, cuatro.
    """
    if len(values) <= MAX_ENUMERATED:
        return separator.join(map(term, values)), False
    head = separator.join(map(term, values[:3]))
    return f"{head}{separator}…{separator}{term(values[-1])}", True


def enumerate_texts(items: Sequence[str], separator: str = " + ") -> tuple[str, bool]:
    """Como :func:`enumerate_values`, pero con textos ya formateados (RF-EXP-03)."""
    if len(items) <= MAX_ENUMERATED:
        return separator.join(items), False
    return f"{separator.join(items[:3])}{separator}…{separator}{items[-1]}", True


def format_category_order(categories: Sequence[str]) -> str:
    """Orden declarado de una variable ordinal, tal como se muestra en el convenio."""
    text, abbreviated = enumerate_texts(categories, " < ")
    return f"{text} ({len(categories)} categorías)" if abbreviated else text


def format_cumulative(frequencies: Sequence[tuple[str, int]], n: int) -> tuple[str, bool]:
    """Frecuencias acumuladas de una variable ordinal, en la forma «Baja 3/12 = 0.25».

    Returns:
        El texto y si se ha abreviado (RF-EXP-03).
    """
    items: list[str] = []
    running = 0
    for category, frequency in frequencies:
        running += frequency
        items.append(f"{category} {running}/{n} = {format_number(running / n)}")
    return enumerate_texts(items, ", ")


def with_abbreviation_note(text: str, abbreviated: bool, n: int) -> str:
    """Añade la nota que RF-EXP-03 exige cuando la enumeración se ha recortado."""
    if not abbreviated:
        return text
    return f"{text}   [enumeración abreviada: {n} valores en total]"


def size_warnings(n: int) -> tuple[str, ...]:
    """Advertencia por muestra pequeña (RF-CAL-10). No impide el cálculo."""
    if 0 < n < SMALL_SAMPLE:
        return (f"n < {SMALL_SAMPLE}: con {n} observaciones la estimación es poco estable.",)
    return ()


def build_result(
    key: str,
    *,
    value: Scalar | tuple[Scalar, ...],
    used_n: int,
    missing_n: int,
    formula: str,
    convention: str,
    substitution: str,
    alternative: str | None = None,
    warnings: tuple[str, ...] = (),
    quantile_step: QuantileStep | None = None,
) -> Result:
    """Compone un resultado con su explicación completa."""
    info = measure_info(key)
    return Result(
        key=key,
        label=info.label,
        value=value,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=formula,
            convention=convention,
            substitution=substitution,
            reference=info.reference,
            alternative=alternative,
            quantile_step=quantile_step,
        ),
        used_n=used_n,
        missing_n=missing_n,
        warnings=warnings,
    )


def not_computable(
    key: str,
    *,
    used_n: int,
    missing_n: int,
    reason: str,
    formula: str,
    convention: str,
) -> Result:
    """Resultado explícito de «no calculable», nunca cero ni excepción (RF-CAL-12)."""
    info = measure_info(key)
    return Result(
        key=key,
        label=info.label,
        value=None,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=formula,
            convention=convention,
            substitution=f"No se ha podido sustituir: {reason}",
            reference=info.reference,
        ),
        used_n=used_n,
        missing_n=missing_n,
        not_computable_reason=reason,
    )
