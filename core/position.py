"""Medidas de posición: cuantiles, cuartiles, rango intercuartílico y percentiles.

Fórmulas en el Anexo A.3 de la ERS. Es el punto donde más difieren las
herramientas estadísticas: con el conjunto del Anexo B, el tercer cuartil vale
83.5 con el método tipo 7 y 84.5 con el tipo 6. Ninguno de los dos es
incorrecto; lo incorrecto es no decir cuál se ha usado.

La interpolación se escribe a mano en lugar de delegar en ``numpy.quantile``
por una razón concreta: el panel de explicación tiene que mostrar la posición
``h``, su parte entera, la fracción y los dos valores ordenados entre los que
interpola (RF-EXP-04). Una llamada a NumPy devolvería el número sin ninguno de
esos pasos intermedios, y habría que recalcularlos aparte, con el riesgo de que
la explicación describiera un cálculo distinto del que realmente se hizo.

NumPy sí actúa como red de seguridad: hay una prueba que compara ambos métodos
sobre 500 conjuntos generados con semilla fija.

**Escala ordinal.** Entre «bajo» y «medio» no hay nada que interpolar, así que
las ordinales usan siempre el tipo 1 de Hyndman y Fan, sin que intervenga el
convenio: la primera categoría, en el orden declarado, cuya frecuencia relativa
acumulada alcanza p (Anexo A.3). Dos detalles de esa regla están cuidados a
propósito:

* La posición ⌈np⌉ se calcula en aritmética exacta. La regla es discontinua, y
  el error de redondeo de 100 × 0.07 = 7.000000000000001 bastaría para saltar
  de categoría. NumPy, con ``inverted_cdf``, comete ese error.
* Cuando la frecuencia acumulada coincide exactamente con p, el resultado está
  en el límite entre dos categorías, y se advierte (RF-EXP-04).

El rango intercuartílico se rechaza en escala ordinal: exige restar categorías.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType

from core.catalog import measure_info
from core.compatibility import require_measure_scale
from core.explain import (
    ABOVE_RANGE,
    NO_VALID_DATA,
    build_result,
    format_category_order,
    format_cumulative,
    format_number,
    not_computable,
    size_warnings,
    with_abbreviation_note,
)
from core.models import (
    CalcOptions,
    DomainError,
    OrdinalQuantileStep,
    QuantileInterpolation,
    QuantileType,
    Result,
    Scale,
    Variable,
)
from core.texts import text as _text

__all__ = [
    "MEASURES",
    "compute",
    "iqr",
    "maximum",
    "minimum",
    "ordinal_frequencies",
    "ordinal_median",
    "percentile",
    "quantile",
    "quantile_value",
    "quartile",
    "sorted_values",
]

DEFAULT_OPTIONS = CalcOptions()

_FORMULA_TYPE_7 = (
    r"h = (n - 1)\,p + 1;\quad "
    r"Q(p) = x_{(\lfloor h \rfloor)} + (h - \lfloor h \rfloor)"
    r"\left(x_{(\lfloor h \rfloor + 1)} - x_{(\lfloor h \rfloor)}\right)"
)
_FORMULA_TYPE_6 = (
    r"h = (n + 1)\,p;\quad "
    r"Q(p) = x_{(\lfloor h \rfloor)} + (h - \lfloor h \rfloor)"
    r"\left(x_{(\lfloor h \rfloor + 1)} - x_{(\lfloor h \rfloor)}\right)"
)


def _formula(quantile_type: QuantileType) -> str:
    return _FORMULA_TYPE_7 if quantile_type is QuantileType.TYPE_7 else _FORMULA_TYPE_6


def _other_type(quantile_type: QuantileType) -> QuantileType:
    return QuantileType.TYPE_6 if quantile_type is QuantileType.TYPE_7 else QuantileType.TYPE_7


# ─────────────────────────────── interpolación ───────────────────────────────


@dataclass(frozen=True, slots=True)
class _Interpolation:
    """Todos los pasos intermedios del cálculo de un cuantil.

    Se conservan para que la explicación pueda mostrarlos, que es la razón de no
    delegar en NumPy.
    """

    raw_h: float
    """Posición según la fórmula, antes de recortarla al rango válido."""

    h: float
    """Posición efectiva, recortada a [1, n]."""

    floor_h: int
    """Parte entera de la posición, en índice de base 1."""

    fraction: float
    """Parte fraccionaria: el peso del valor superior en la interpolación."""

    lower: float
    """Valor ordenado en la posición ⌊h⌋."""

    upper: float
    """Valor ordenado en la posición ⌊h⌋ + 1, o el mismo si ⌊h⌋ es el último."""

    value: float
    """Resultado de la interpolación."""

    clipped: bool
    """Si la posición cayó fuera de [1, n] y hubo que recortarla."""


def _position(n: int, p: float, quantile_type: QuantileType) -> float:
    """Posición h, en índice de base 1, según el Anexo A.3."""
    if quantile_type is QuantileType.TYPE_7:
        return (n - 1) * p + 1
    return (n + 1) * p


def _interpolate(sorted_values: tuple[float, ...], p: float, qt: QuantileType) -> _Interpolation:
    """Aplica literalmente la fórmula del Anexo A.3.

    El método tipo 6 puede dar posiciones fuera de [1, n] en las colas: con
    n = 2 y p = 0.25, h vale 0.75. En ese caso se recorta al extremo, que es lo
    que hace también ``numpy.quantile`` con ``method='weibull'``.
    """
    n = len(sorted_values)
    raw_h = _position(n, p, qt)
    h = min(max(raw_h, 1.0), float(n))
    floor_h = math.floor(h)
    fraction = h - floor_h
    lower = sorted_values[floor_h - 1]
    upper = sorted_values[floor_h] if floor_h < n else lower
    difference = upper - lower
    if math.isfinite(difference):
        value = lower + fraction * difference
    else:
        # Extremos de signo contrario próximos al mayor doble: la diferencia no
        # cabe, pero el cuantil sí, porque queda entre los dos (Tabla 31).
        value = lower * (1 - fraction) + upper * fraction
    return _Interpolation(
        raw_h=raw_h,
        h=h,
        floor_h=floor_h,
        fraction=fraction,
        lower=lower,
        upper=upper,
        value=value,
        clipped=raw_h != h,
    )


def quantile_value(values: tuple[float, ...], p: float, quantile_type: QuantileType) -> float:
    """El cuantil de orden ``p`` de unos valores métricos ya ordenados, sin su explicación. Anexo A.3.

    Es exactamente la interpolación de :func:`quantile`, con el recorte a [1, n] del tipo 6, para
    quien necesita el número dentro de otro cálculo: la regla de Freedman-Diaconis toma el rango
    intercuartílico con el método de cuantil del convenio vigente (Anexo A.4).

    Raises:
        DomainError: si ``p`` no está entre 0 y 1 o si no hay ningún valor.

    Referencia: Hyndman y Fan (1996).
    """
    _check_probability(p)
    if not values:
        raise DomainError(_text("posicion", "cuantil_sin_valores"))
    return _interpolate(values, p, quantile_type).value


def _interpolation_data(step: _Interpolation, p: float) -> QuantileInterpolation:
    """Los pasos del cálculo, tal como los muestra el panel de explicación (RF-EXP-04).

    Con una posición exacta el valor superior no interviene, y no se enseña.
    """
    exact = step.fraction == 0
    return QuantileInterpolation(
        order=p,
        formula_position=step.raw_h,
        position=step.h,
        lower_rank=step.floor_h,
        lower_value=step.lower,
        upper_rank=step.floor_h if exact else step.floor_h + 1,
        upper_value=step.lower if exact else step.upper,
        fraction=step.fraction,
    )


def _substitution(step: _Interpolation, n: int, p: float, qt: QuantileType) -> str:
    formula = (
        f"({n} − 1) × {format_number(p)} + 1"
        if qt is QuantileType.TYPE_7
        else (f"({n} + 1) × {format_number(p)}")
    )
    clip_note = (
        _text("posicion", "posicion_recortada", posicion=format_number(step.h), n=n)
        if step.clipped
        else ""
    )
    header = _text(
        "posicion",
        "sustitucion_posicion",
        formula=formula,
        posicion=format_number(step.raw_h),
        recorte=clip_note,
        suelo=step.floor_h,
        fraccion=format_number(step.fraction),
    )
    if step.fraction == 0:
        return f"{header} ; Q = x₍{step.floor_h}₎ = {format_number(step.value)}"
    return _text(
        "posicion",
        "sustitucion_interpolacion",
        posicion=header,
        suelo=step.floor_h,
        siguiente=step.floor_h + 1,
        inferior=format_number(step.lower),
        fraccion=format_number(step.fraction),
        superior=format_number(step.upper),
        valor=format_number(step.value),
    )


# ─────────────────────────────── acceso a los datos ───────────────────────────────


def sorted_values(variable: Variable) -> tuple[float, ...]:
    """Valores numéricos válidos, ordenados de forma no decreciente.

    Es pública porque ``core.boxplot`` levanta la caja métrica sobre estas
    mismas medidas de posición, y la usan también la mediana y la tabla de
    frecuencias. Se ordenan una sola vez por variable (:meth:`Variable.derived`).

    Raises:
        DomainError: si la variable no es métrica. Las ordinales se ordenan por
            categorías: véase :func:`ordinal_frequencies`.
    """
    values = variable.numeric_values()
    return variable.derived("sorted_values", lambda: tuple(sorted(values)))


def _check_probability(p: float) -> None:
    if not 0.0 <= p <= 1.0:
        raise DomainError(_text("posicion", "probabilidad_fuera_de_rango", p=p))


# ─────────────────────────────── escala ordinal ───────────────────────────────

_FORMULA_ORDINAL = r"Q(p) = x_{(\lceil np \rceil)} = \min\{\, c_i : H_i \ge p \,\}"


def ordinal_frequencies(variable: Variable) -> tuple[tuple[str, int], ...]:
    """Frecuencia absoluta de cada categoría en el orden declarado, vacías incluidas.

    Son las fᵢ del Anexo A.4, con las que el cuantil de tipo 1 acumula la frecuencia relativa.

    Raises:
        DomainError: si la variable no es ordinal.

    Referencia: Lind, Marchal y Wathen, cap. 2.
    """
    counts = Counter(variable.valid_values())
    return tuple((category, counts[category]) for category in variable.category_order())


def _exact(p: float) -> Fraction:
    """Orden ``p`` como fracción exacta, leído como el decimal que se escribió.

    La regla del tipo 1 es discontinua, así que un error de redondeo cambia de
    categoría: en coma flotante, 100 × 0.07 vale 7.000000000000001, y redondear
    al alza saltaría a la octava observación en lugar de la séptima.
    """
    return Fraction(str(p))


@dataclass(frozen=True, slots=True)
class _OrdinalStep:
    """Pasos del cuantil tipo 1 en escala ordinal, para la explicación (RF-EXP-04)."""

    n: int
    """Observaciones válidas."""

    position: int
    """Número de orden de la observación elegida: ⌈np⌉, o 1 si p = 0."""

    frequencies: tuple[tuple[str, int], ...]
    """Frecuencias de las categorías declaradas hasta la elegida, incluida."""

    category: str
    """Categoría de la observación elegida: el resultado."""

    next_category: str | None
    """Siguiente categoría observada, si el resultado cae justo en el límite."""


def _ordinal_step(variable: Variable, p: Fraction) -> _OrdinalStep:
    """Primera categoría cuya frecuencia acumulada alcanza p. Anexo A.3.

    Exige al menos un valor válido.
    """
    frequencies = ordinal_frequencies(variable)
    n = variable.valid_n
    target = p * n
    position = max(1, math.ceil(target))
    running = list(itertools.accumulate(frequency for _, frequency in frequencies))
    index = next(i for i, total in enumerate(running) if total >= position)
    at_boundary = running[index] == target and running[index] < n
    next_category = (
        next(category for category, frequency in frequencies[index + 1 :] if frequency > 0)
        if at_boundary
        else None
    )
    return _OrdinalStep(
        n=n,
        position=position,
        frequencies=frequencies[: index + 1],
        category=frequencies[index][0],
        next_category=next_category,
    )


def _ordinal_substitution(step: _OrdinalStep, p: Fraction) -> str:
    p_text = format_number(float(p))
    if p == 0:
        return _text("posicion", "sustitucion_ordinal_p_cero", categoria=step.category)
    listing, abbreviated = format_cumulative(step.frequencies, step.n)
    return _text(
        "posicion",
        "sustitucion_ordinal",
        n=step.n,
        p=p_text,
        posicion=step.position,
        acumuladas=with_abbreviation_note(listing, abbreviated, len(step.frequencies)),
        categoria=step.category,
    )


def _boundary_warning(key: str, step: _OrdinalStep, p: Fraction) -> tuple[str, ...]:
    """Aviso de RF-EXP-04 cuando Hᵢ = p exactamente.

    Empieza por el nombre de la medida: en la caja conviven tres cuartiles, y
    «el valor» a secas no diría de cuál se habla.
    """
    if step.next_category is None:
        return ()
    return (
        _text(
            "posicion",
            "aviso_limite_entre_categorias",
            medida=measure_info(key).label,
            categoria=step.category,
            p=format_number(float(p)),
            siguiente=step.next_category,
        ),
    )


def _ordinal_quantile_result(
    key: str, variable: Variable, p: Fraction, *, extra_convention: str = ""
) -> Result:
    """Cuantil tipo 1 de una variable ordinal. Anexo A.3."""
    convention = _text(
        "posicion",
        "convenio_ordinal",
        percentil=extra_convention,
        orden=format_category_order(variable.category_order()),
    )
    if variable.valid_n == 0:
        return not_computable(
            key,
            used_n=0,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=_FORMULA_ORDINAL,
            convention=convention,
        )
    step = _ordinal_step(variable, p)
    reached = sum(frequency for _, frequency in step.frequencies)
    return build_result(
        key,
        value=step.category,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=_FORMULA_ORDINAL,
        convention=convention,
        substitution=_ordinal_substitution(step, p),
        warnings=size_warnings(step.n) + _boundary_warning(key, step, p),
        quantile_step=OrdinalQuantileStep(
            order=float(p),
            position=step.position,
            category=step.category,
            cumulative_relative=reached / step.n,
            boundary_with=step.next_category,
        ),
    )


def ordinal_median(variable: Variable) -> Result:
    """Mediana de una variable ordinal: el cuantil tipo 1 de orden 1/2. Anexos A.1 y A.3.

    Es pública porque :func:`core.descriptive.median` delega aquí la escala ordinal.

    Referencia: Hyndman y Fan (1996), tipo 1; Lind, Marchal y Wathen, cap. 3.
    """
    return _ordinal_quantile_result("mediana", variable, Fraction(1, 2))


def _ordinal_extreme(key: str, variable: Variable, *, last: bool) -> Result:
    """Primera o última categoría observada, en el orden declarado. Anexo A.3."""
    formula = (
        r"x_{\max} = c_{\max\{\, i \,:\, f_i > 0 \,\}}"
        if last
        else r"x_{\min} = c_{\min\{\, i \,:\, f_i > 0 \,\}}"
    )
    convention = _text(
        "posicion",
        "convenio_extremo_ordinal",
        orden=format_category_order(variable.category_order()),
    )
    if variable.valid_n == 0:
        return not_computable(
            key,
            used_n=0,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )
    observed = [category for category, frequency in ordinal_frequencies(variable) if frequency > 0]
    category = observed[-1] if last else observed[0]
    return build_result(
        key,
        value=category,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=_text(
            "posicion",
            "sustitucion_ultima_categoria" if last else "sustitucion_primera_categoria",
            categoria=category,
        ),
        warnings=size_warnings(variable.valid_n),
    )


# ─────────────────────────────── medidas ───────────────────────────────


def minimum(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Valor más pequeño; en escala ordinal, la primera categoría observada. Anexo A.3.

    Referencia: Lind, Marchal y Wathen, cap. 4.
    """
    del options
    require_measure_scale("minimo", variable)
    if variable.scale is Scale.ORDINAL:
        return _ordinal_extreme("minimo", variable, last=False)
    values = sorted_values(variable)
    formula = r"x_{\min} = \min_i x_i"
    convention = _text("posicion", "convenio_valores_validos")
    if not values:
        return not_computable(
            "minimo",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )
    return build_result(
        "minimo",
        value=values[0],
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=_text(
            "posicion", "sustitucion_minimo", n=len(values), valor=format_number(values[0])
        ),
        warnings=size_warnings(len(values)),
    )


def maximum(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Valor más grande; en escala ordinal, la última categoría observada. Anexo A.3.

    Referencia: Lind, Marchal y Wathen, cap. 4.
    """
    del options
    require_measure_scale("maximo", variable)
    if variable.scale is Scale.ORDINAL:
        return _ordinal_extreme("maximo", variable, last=True)
    values = sorted_values(variable)
    formula = r"x_{\max} = \max_i x_i"
    convention = _text("posicion", "convenio_valores_validos")
    if not values:
        return not_computable(
            "maximo",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )
    return build_result(
        "maximo",
        value=values[-1],
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=_text(
            "posicion", "sustitucion_maximo", n=len(values), valor=format_number(values[-1])
        ),
        warnings=size_warnings(len(values)),
    )


def _quantile_result(
    key: str,
    variable: Variable,
    p: float,
    options: CalcOptions,
    *,
    extra_convention: str = "",
) -> Result:
    """Núcleo común de cuantiles, cuartiles y percentiles de una variable métrica."""
    values = sorted_values(variable)
    qt = options.quantile_type
    formula = _formula(qt)
    convention = _text("posicion", "convenio_metrico", tipo=int(qt), percentil=extra_convention)

    if not values:
        return not_computable(
            key,
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    step = _interpolate(values, p, qt)
    other = _interpolate(values, p, _other_type(qt))
    alternative = (
        _text(
            "posicion",
            "alternativa_metodo",
            tipo=int(_other_type(qt)),
            valor=format_number(other.value),
        )
        if other.value != step.value
        else _text("posicion", "alternativa_metodo_igual", tipo=int(_other_type(qt)))
    )

    return build_result(
        key,
        value=step.value,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=_substitution(step, n, p, qt),
        alternative=alternative,
        warnings=size_warnings(n),
        quantile_step=_interpolation_data(step, p),
    )


def quantile(variable: Variable, p: float, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Cuantil de orden ``p``. Anexo A.3.

    En escala métrica, con el método activo en las opciones; en escala ordinal,
    siempre con el tipo 1, que no interpola (RF-CAL-08).

    Referencia: Hyndman y Fan (1996); Lind, Marchal y Wathen, cap. 4.
    """
    _check_probability(p)
    if variable.scale is Scale.ORDINAL:
        return _ordinal_quantile_result("cuantil", variable, _exact(p))
    return _quantile_result("cuantil", variable, p, options)


def quartile(variable: Variable, k: int, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Cuartil ``k`` de tres, con el método activo o, en escala ordinal, el tipo 1. Anexo A.3.

    Raises:
        DomainError: si ``k`` no es 1, 2 o 3.

    Referencia: Lind, Marchal y Wathen, cap. 4; el método de cuantil, Hyndman y Fan (1996).
    """
    if k not in (1, 2, 3):
        raise DomainError(_text("posicion", "cuartil_invalido", k=k))
    require_measure_scale(f"q{k}", variable)
    if variable.scale is Scale.ORDINAL:
        return _ordinal_quantile_result(f"q{k}", variable, Fraction(k, 4))
    return _quantile_result(f"q{k}", variable, k / 4, options)


def percentile(variable: Variable, p: float, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Percentil de orden ``p``, con ``p`` entre 0 y 100. Anexo A.3.

    Raises:
        DomainError: si ``p`` cae fuera de [0, 100].

    Referencia: Lind, Marchal y Wathen, cap. 4; el método de cuantil, Hyndman y Fan (1996).
    """
    if not 0.0 <= p <= 100.0:
        raise DomainError(_text("posicion", "percentil_fuera_de_rango", p=p))
    require_measure_scale("percentil", variable)
    extra_convention = _text("posicion", "convenio_percentil", orden=format_number(p))
    if variable.scale is Scale.ORDINAL:
        return _ordinal_quantile_result(
            "percentil", variable, _exact(p) / 100, extra_convention=extra_convention
        )
    return _quantile_result(
        "percentil", variable, p / 100, options, extra_convention=extra_convention
    )


def iqr(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Rango intercuartílico: Q3 − Q1, con el mismo método de cuantil. Anexo A.3.

    Raises:
        DomainError: si la variable no es métrica, con el motivo de la matriz de
            compatibilidad: en una ordinal exigiría restar categorías (Tabla 16).

    Referencia: Lind, Marchal y Wathen, cap. 4.
    """
    require_measure_scale("ric", variable)
    values = sorted_values(variable)
    qt = options.quantile_type
    formula = r"RIC = Q_3 - Q_1"
    convention = _text("posicion", "convenio_ric", tipo=int(qt))

    if not values:
        return not_computable(
            "ric",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    q1 = _interpolate(values, 0.25, qt)
    q3 = _interpolate(values, 0.75, qt)
    result = q3.value - q1.value
    if not math.isfinite(result):
        return not_computable(
            "ric",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=ABOVE_RANGE,
            formula=formula,
            convention=convention,
        )
    other_qt = _other_type(qt)
    other = _interpolate(values, 0.75, other_qt).value - _interpolate(values, 0.25, other_qt).value
    alternative = (
        _text("posicion", "alternativa_metodo", tipo=int(other_qt), valor=format_number(other))
        if math.isfinite(other)
        else _text("posicion", "alternativa_metodo_sin_doble", tipo=int(other_qt))
    )

    return build_result(
        "ric",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"RIC = {format_number(q3.value)} − {format_number(q1.value)} = {format_number(result)}"
        ),
        alternative=alternative,
        warnings=size_warnings(len(values)),
    )


# ─────────────────────────────── registro ───────────────────────────────

MeasureFn = Callable[[Variable, CalcOptions], Result]

_REGISTRY: dict[str, MeasureFn] = {
    "minimo": minimum,
    "maximo": maximum,
    "q1": lambda v, o: quartile(v, 1, o),
    "q2": lambda v, o: quartile(v, 2, o),
    "q3": lambda v, o: quartile(v, 3, o),
    "ric": iqr,
}
"""El registro de las funciones de este módulo. Solo se escribe aquí; el resto lee :data:`MEASURES`."""

MEASURES: Mapping[str, MeasureFn] = MappingProxyType(_REGISTRY)
"""Medidas de posición de parámetro fijo, indexadas por su clave. De solo lectura.

El percentil no aparece: necesita que el usuario indique el orden, así que la
capa de API lo expone aparte (Tabla 14).
"""


def compute(key: str, variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Calcula una medida de posición por su clave.

    Raises:
        DomainError: si la clave no corresponde a ninguna medida de posición.
    """
    try:
        function = MEASURES[key]
    except KeyError:
        raise DomainError(
            _text("posicion", "medida_desconocida", clave=key, disponibles=sorted(MEASURES))
        ) from None
    return function(variable, options)
