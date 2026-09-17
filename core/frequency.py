"""Tabla de frecuencias e intervalos de clase.

Fórmulas y reglas en el Anexo A.4 de la ERS. Dos modos, y el que se aplica lo
decide la escala de la variable, no quien llama:

* **Por valores distintos**, para nominales, ordinales y métricas declaradas
  discretas (RF-FRE-02).
* **Por intervalos de clase**, para métricas continuas (RF-FRE-03).

Sobre el orden de las filas, que no es un detalle cosmético: en una variable
ordinal se respeta el orden que declaró el usuario, nunca el alfabético ni el
de frecuencia (RF-FRE-06). «Bajo, medio, alto» ordenado alfabéticamente da
«alto, bajo, medio», y una tabla así induce a leer mal la distribución.

**Redondeo de la amplitud (Anexo A.4).** La ERS v1.0 decía que la amplitud se
redondea al alza «hasta un valor de lectura cómoda (múltiplo de 1, 2, 5, 10 o de
la potencia de diez correspondiente)», lo que para una amplitud bruta de 12.6
admitía tanto 15 como 20, mientras el Anexo B.4 fija 15. La v1.1 adopta la regla
precisa que produce ese valor, y es la que aquí se implementa: **el paso es la
mitad de la potencia de diez correspondiente**, y la amplitud es el menor
múltiplo de ese paso que alcanza la amplitud bruta. Con 12.6 el paso vale 5 y la
amplitud 15.

**Límites de clase en aritmética exacta.** Amplitud y límites son múltiplos de
potencias de diez, que en binario no son exactos: 0.3 / 0.1 vale
2.9999999999999996 en coma flotante. Repartir los valores con esa división
contaba el 0.6 en [0.4, 0.6), contra la propia etiqueta de la clase, y redondear
los límites a doce decimales, para limpiar el residuo, los anulaba con valores
diminutos. Por eso los límites se calculan con fracciones exactas, a partir de
los datos tal como se escriben, y cada valor se cuenta en la clase cuyos límites
lo contienen: es el criterio de pertenencia del Anexo A.4.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from core.catalog import MeasureInfo, measure_info
from core.explain import (
    NO_VALID_DATA,
    enumerate_terms,
    enumerate_texts,
    format_number,
    not_computable,
    size_warnings,
    with_abbreviation_note,
)
from core.models import (
    BinningRule,
    CalcOptions,
    DomainError,
    Explanation,
    FrequencyClass,
    FrequencyMode,
    FrequencyTable,
    QuantileType,
    Result,
    Scalar,
    Scale,
    Variable,
)
from core.position import quantile_value, sorted_values

__all__ = [
    "MAX_CLASSES",
    "OTHERS_LABEL",
    "RELATIVE_DECIMALS",
    "frequency_table",
    "group_others",
    "not_computable_table",
]

RELATIVE_DECIMALS = 4
"""Decimales con los que se presentan las frecuencias relativas.

Es independiente de :attr:`CalcOptions.decimals`, que gobierna los valores de
las medidas. Las Tablas 38 y 39 de la ERS muestran cuatro decimales, que es lo
habitual en una proporción y lo que hace visible el ajuste de RF-FRE-07.
"""

MAX_CLASSES = 100_000
"""Máximo de clases de una tabla por intervalos.

Nunca hacen falta más clases que filas admite un conjunto de datos (RNF-REN-02).
Unos ajustes manuales que pidan más se rechazan indicando el límite y el valor
recibido, antes que agotar la memoria del servidor (RNF-REN-04).
"""

DEFAULT_OPTIONS = CalcOptions()

# ─────────────────────────────── amplitud de clase ───────────────────────────────


def _as_written(value: float) -> Fraction:
    """El valor exacto del decimal más corto que representa el doble: 0.3 y no 0.29999999999999998…

    Es el número que escribió el usuario, y respecto de él se decide si un valor
    es múltiplo de la amplitud.
    """
    return Fraction(Decimal(repr(value)))


def _nice_width_exact(raw_width: float) -> Fraction:
    """Amplitud redondeada al alza, en aritmética exacta. Véase :func:`_nice_width`."""
    if not raw_width > 0:
        raise DomainError(f"La amplitud bruta debe ser positiva; se recibió {raw_width}.")
    step = Fraction(5) * Fraction(10) ** (math.floor(math.log10(raw_width)) - 1)
    multiple = math.ceil(Fraction(raw_width) / step - Fraction(1, 10**12))
    return multiple * step


def _nice_width(raw_width: float) -> float:
    """Redondea la amplitud al alza hasta un valor de lectura cómoda.

    El paso es la mitad de la potencia de diez correspondiente al orden de
    magnitud, y la amplitud es el menor múltiplo de ese paso que alcanza la
    amplitud bruta::

        12.6  → paso 5      → 15
        63    → paso 5      → 65
        2.3   → paso 0.5    → 2.5
        0.026 → paso 0.005  → 0.03

    Es la regla del Anexo A.4 desde la ERS v1.1; el porqué está en la cabecera
    del módulo.
    """
    return float(_nice_width_exact(raw_width))


def _pow2_class_count(n: int) -> int:
    """Menor k tal que 2ᵏ ≥ n. Regla del Anexo A.4 y de la obra de referencia."""
    k = 1
    while 2**k < n:
        k += 1
    return k


@dataclass(frozen=True, slots=True)
class _FreedmanDiaconis:
    """La regla de Freedman-Diaconis aplicada a unos datos, con los pasos que la explican."""

    class_count: int | None
    """El número de clases, o ``None`` si la regla no dice nada útil de estos datos."""

    steps: str
    """La sustitución: los cuartiles, el RIC, la amplitud a y, si se aplica, k."""

    not_applicable: str = ""
    """Por qué no se aplica, cuando ``class_count`` es ``None``."""


def _freedman_diaconis(
    sorted_values: tuple[float, ...], quantile_type: QuantileType
) -> _FreedmanDiaconis:
    """k = ⌈(xmáx − xmín)/a⌉ con a = 2·RIC·n^(−1/3). Anexo A.4.

    Más robusta ante valores atípicos que la regla 2ᵏ, porque el rango
    intercuartílico no se deja arrastrar por un único valor extremo. El RIC se
    calcula con el método de cuantil del convenio vigente, el mismo con el que
    se calculan Q1 y Q3 (Anexo A.3): con el tipo 6 y los datos 0, 1, 2, 3 y 100,
    la regla da 2 clases, y con el tipo 7, que da otros cuartiles, 43.

    La regla no dice nada útil, y se devuelve sin número de clases y con el
    motivo, cuando la mitad central está concentrada en un punto, porque el RIC
    vale cero, o cuando un atípico extremo deja la amplitud a tan pequeña que
    daría más clases que observaciones.
    """
    n = len(sorted_values)
    lowest, highest = sorted_values[0], sorted_values[-1]
    spread = highest - lowest
    q1 = quantile_value(sorted_values, 0.25, quantile_type)
    q3 = quantile_value(sorted_values, 0.75, quantile_type)
    interquartile = q3 - q1
    quartiles = (
        f"con los cuartiles de tipo {int(quantile_type)}, RIC = Q3 − Q1 = "
        f"{format_number(q3)} − {format_number(q1)} = {format_number(interquartile)}"
    )
    if interquartile <= 0 or spread <= 0:
        return _FreedmanDiaconis(
            None, quartiles, f"{quartiles}: el rango intercuartílico vale cero"
        )
    bin_width = 2 * interquartile * float(n) ** (-1 / 3)
    classes = spread / bin_width
    width_step = (
        f"{quartiles}; a = 2 × {format_number(interquartile)} × {n}^(−1/3) = "
        f"{format_number(bin_width)}"
    )
    if not classes <= n:
        count = (
            f"{_thousands(math.ceil(classes))} clases"
            if math.isfinite(classes)
            else "más clases de las que caben en doble precisión"
        )
        return _FreedmanDiaconis(
            None, width_step, f"{width_step}: daría {count} para {n} observaciones"
        )
    class_count = int(max(1, math.ceil(classes)))
    return _FreedmanDiaconis(
        class_count,
        f"{width_step} ⇒ k = ⌈({format_number(highest)} − {format_number(lowest)}) / "
        f"{format_number(bin_width)}⌉ = {class_count}",
    )


# ─────────────────────────────── modos ───────────────────────────────


def _mode_for(variable: Variable) -> FrequencyMode:
    """La escala decide el modo, no quien llama (RF-FRE-02 y RF-FRE-03)."""
    if variable.scale is Scale.METRIC and not variable.discrete:
        return FrequencyMode.BY_INTERVAL
    return FrequencyMode.BY_VALUE


def _ordered_categories(variable: Variable, values: Sequence[Scalar]) -> list[Scalar]:
    """Etiquetas de las filas, en el orden en que deben presentarse.

    * Ordinal: el orden declarado por el usuario, incluidas las categorías sin
      observaciones, que valen cero y no se omiten (RF-FRE-06).
    * Métrica discreta: orden numérico ascendente.
    * Nominal: frecuencia descendente, con desempate alfabético para que el
      resultado no dependa del orden de entrada (INV-8).
    """
    if variable.scale is Scale.ORDINAL:
        return list(variable.category_order())

    frequencies = Counter(values)
    if variable.scale is Scale.METRIC:
        return sorted(frequencies, key=lambda v: float(v))
    return sorted(frequencies, key=lambda v: (-frequencies[v], str(v)))


def _label_for(value: Scalar, variable: Variable) -> str:
    if variable.scale is Scale.METRIC:
        return format_number(float(value))
    return str(value)


# ─────────────────────────────── construcción ───────────────────────────────


def _accumulate(counts: Sequence[int], n: int) -> list[tuple[float, int, float]]:
    """Devuelve (relativa, absoluta acumulada, relativa acumulada) por clase."""
    rows: list[tuple[float, int, float]] = []
    running = 0
    for count in counts:
        running += count
        rows.append((count / n, running, running / n))
    return rows


def _by_value(variable: Variable, values: Sequence[Scalar]) -> list[FrequencyClass]:
    frequencies = Counter(values)
    labels = _ordered_categories(variable, values)
    counts = [frequencies.get(label, 0) for label in labels]
    accumulated = _accumulate(counts, len(values))
    return [
        FrequencyClass(
            label=_label_for(label, variable),
            absolute=count,
            relative=relative,
            cumulative_absolute=cumulative_absolute,
            cumulative_relative=cumulative_relative,
        )
        for label, count, (relative, cumulative_absolute, cumulative_relative) in zip(
            labels, counts, accumulated, strict=True
        )
    ]


def _by_value_substitution(variable: Variable, classes: Sequence[FrequencyClass], n: int) -> str:
    """La sustitución de una tabla por valores: fᵢ, hᵢ, Fᵢ y Hᵢ de cada clase (RF-EXP-02).

    Con cada división a la vista, para reproducir las relativas a mano. Con más de 20 clases se
    enumeran las tres primeras y la última, y se dice (RF-EXP-03).
    """

    def term(item: FrequencyClass) -> str:
        return (
            f"{item.label} (f = {item.absolute}, h = {item.absolute}/{n} = "
            f"{format_number(item.relative)}, F = {item.cumulative_absolute}, "
            f"H = {item.cumulative_absolute}/{n} = {format_number(item.cumulative_relative)})"
        )

    listing, abbreviated = enumerate_terms(classes, term, "; ")
    return with_abbreviation_note(
        f"{len(classes)} clases sobre n = {n} observaciones válidas de «{variable.name}»: "
        f"{listing}.",
        abbreviated,
        len(classes),
    )


def _by_interval(values: Sequence[float], layout: _Layout) -> list[FrequencyClass]:
    """Reparte los valores en clases [Lᵢ, Uᵢ), con la última cerrada (RF-FRE-05).

    Cada valor se cuenta en la clase cuyos límites lo contienen, comparándolo
    con esos mismos límites: nunca por una división que el redondeo pueda
    desplazar a la clase de al lado.
    """
    k = layout.class_count
    exact = [layout.lower_bound + i * layout.width for i in range(k + 1)]
    try:
        bounds = [float(bound) for bound in exact]
    except OverflowError:
        raise DomainError(
            "Los límites de las clases superan el mayor valor representable en doble "
            "precisión: no se pueden formar los intervalos."
        ) from None
    if any(a == b for a, b in itertools.pairwise(bounds)):
        raise DomainError(
            f"La amplitud {format_number(float(layout.width))} es menor que la resolución de "
            "la doble precisión a la escala de los datos: dos límites de clase consecutivos "
            "serían el mismo número."
        )

    counts = [0] * k
    for value in values:
        index = bisect.bisect_right(bounds, value, 0, k) - 1
        if index < 0 or value > bounds[-1]:  # pragma: no cover - lo impiden L₁ ≤ mínimo y k
            raise DomainError(
                f"El valor {format_number(value)} queda fuera de las clases, de "
                f"{format_number(bounds[0])} a {format_number(bounds[-1])} (Anexo A.4)."
            )
        counts[index] += 1

    accumulated = _accumulate(counts, len(values))
    classes: list[FrequencyClass] = []
    for i, (count, (relative, cumulative_absolute, cumulative_relative)) in enumerate(
        zip(counts, accumulated, strict=True)
    ):
        lower, upper = bounds[i], bounds[i + 1]
        closing = "]" if i == k - 1 else ")"
        classes.append(
            FrequencyClass(
                label=f"[{format_number(lower)}, {format_number(upper)}{closing}",
                absolute=count,
                relative=relative,
                cumulative_absolute=cumulative_absolute,
                cumulative_relative=cumulative_relative,
                lower=lower,
                upper=upper,
                midpoint=float((exact[i] + exact[i + 1]) / 2),
            )
        )
    return classes


def frequency_table(
    variable: Variable,
    options: CalcOptions = DEFAULT_OPTIONS,
    *,
    class_count: int | None = None,
    width: float | None = None,
    lower_bound: float | None = None,
) -> FrequencyTable:
    """Construye la tabla de frecuencias de una variable. Anexo A.4.

    Args:
        variable: la variable a tabular. Su escala decide el modo.
        options: convenios de cálculo; solo se usa la regla de intervalos.
        class_count: número de clases fijado a mano (RF-FRE-04).
        width: amplitud fijada a mano (RF-FRE-04).
        lower_bound: límite inferior de la primera clase, fijado a mano.

    Raises:
        DomainError: si la variable no tiene valores válidos; si los parámetros
            manuales no son positivos, dejan fuera el mínimo o piden más de
            :data:`MAX_CLASSES` clases; o si los intervalos no caben en doble
            precisión.

    Referencia: Lind, Marchal y Wathen, cap. 2, para las frecuencias, la regla 2ᵏ y la
    amplitud de clase; Freedman y Diaconis (1981), para la regla alternativa.
    """
    values = variable.valid_values()
    if not values:
        raise DomainError(
            f"La variable {variable.name!r} no tiene ningún valor válido: no hay "
            "distribución que tabular."
        )
    if class_count is not None and class_count <= 0:
        raise DomainError(f"El número de clases debe ser positivo; se recibió {class_count}.")
    if width is not None and width <= 0:
        raise DomainError(f"La amplitud debe ser positiva; se recibió {width}.")

    info = measure_info("tabla_frecuencias")
    n = len(values)
    warnings = list(size_warnings(n))

    if _mode_for(variable) is FrequencyMode.BY_VALUE:
        classes = _by_value(variable, values)
        order = {
            Scale.ORDINAL: "el orden de categorías declarado por el usuario (RF-FRE-06)",
            Scale.METRIC: "orden numérico ascendente",
        }.get(variable.scale, "frecuencia descendente, con desempate alfabético")
        explanation = Explanation(
            definition=info.definition,
            formula_latex=_BY_VALUE_FORMULA,
            convention=f"Una clase por valor distinto, presentadas en {order}.",
            substitution=_by_value_substitution(variable, classes, n),
            reference=info.reference,
        )
        table = FrequencyTable(
            variable_name=variable.name,
            mode=FrequencyMode.BY_VALUE,
            classes=tuple(classes),
            valid_n=variable.valid_n,
            missing_n=variable.missing_n,
            explanation=explanation,
            warnings=tuple(warnings),
        )
        note = table.rounding_note(RELATIVE_DECIMALS)
        return table if note is None else _with_warning(table, note)

    numbers = sorted_values(variable)
    overrides = _Overrides(class_count=class_count, width=width, lower_bound=lower_bound)
    return _interval_table(variable, numbers, options, overrides, warnings, info)


@dataclass(frozen=True, slots=True)
class _Overrides:
    """Ajustes manuales de los intervalos (RF-FRE-04). ``None`` significa «decídelo tú»."""

    class_count: int | None = None
    width: float | None = None
    lower_bound: float | None = None

    @property
    def any_set(self) -> bool:
        return any(v is not None for v in (self.class_count, self.width, self.lower_bound))


@dataclass(frozen=True, slots=True)
class _Layout:
    """Cómo se reparten los intervalos, con los pasos que lo justifican.

    Amplitud y límite inferior van en fracciones exactas: son múltiplos de
    potencias de diez, y de ellos salen los límites de cada clase.
    """

    class_count: int
    width: Fraction
    lower_bound: Fraction
    steps: tuple[str, ...]
    warnings: tuple[str, ...] = ()


_BY_VALUE_FORMULA = r"f_i,\quad h_i = f_i/n,\quad F_i = \sum_{j\le i} f_j,\quad H_i = F_i/n"

_RULE_CONVENTION = {
    BinningRule.POW2: "Número de clases por la regla 2^k ≥ n (Tabla 17).",
    BinningRule.FREEDMAN_DIACONIS: (
        "Número de clases por la regla de Freedman-Diaconis (Tabla 17), con el rango "
        "intercuartílico del método de cuantil tipo {tipo} del convenio (Anexo A.3)."
    ),
    BinningRule.MANUAL: "Clases ajustadas a mano (RF-FRE-04); lo no fijado se calcula.",
}


def _rule_convention(rule: BinningRule, options: CalcOptions) -> str:
    """El convenio de la regla aplicada, con el criterio de cierre de los intervalos."""
    rule_text = _RULE_CONVENTION[rule].format(tipo=int(options.quantile_type))
    return f"{rule_text} {_CLOSURE}"


_RULE_NAME = {
    BinningRule.POW2: "la regla 2^k ≥ n",
    BinningRule.FREEDMAN_DIACONIS: "la regla de Freedman-Diaconis",
}

_RULE_FORMULA = {
    BinningRule.POW2: r"k = \min\{k \in \mathbb{N} : 2^k \ge n\};\quad ",
    BinningRule.FREEDMAN_DIACONIS: (
        r"a = 2\,RIC\,n^{-1/3};\quad k = \left\lceil \frac{x_{\max} - x_{\min}}{a} \right\rceil;\quad "
    ),
    BinningRule.MANUAL: r"k,\ i,\ L_1:\ \text{los fijados a mano};\quad ",
}

_COMMON_FORMULA = (
    r"i_0 = \frac{x_{\max} - x_{\min}}{k};\quad u = \frac{10^{\lfloor \log_{10} i_0 \rfloor}}{2};\quad "
    r"i = \left\lceil \frac{i_0}{u} \right\rceil u;\quad L_1 = \left\lfloor \frac{x_{\min}}{i} \right\rfloor i;"
    r"\quad m_i = \frac{L_i + U_i}{2}"
)

_CLOSURE = (
    "Intervalos cerrados por la izquierda y abiertos por la derecha, salvo el último, "
    "cerrado por ambos extremos (RF-FRE-05)."
)


def _thousands(number: int) -> str:
    return f"{number:_}".replace("_", " ")


def _to_float(value: Fraction, what: str) -> float:
    """Un límite o una amplitud exactos, como doble; si no cabe, rechazo con el motivo (Tabla 31)."""
    try:
        return float(value)
    except OverflowError:
        raise DomainError(
            f"{what} supera el mayor valor representable en doble precisión: no se pueden "
            "formar intervalos de clase."
        ) from None


def _too_many_classes(requested: int, reason: str) -> DomainError:
    """Rechazo de RNF-REN-04: con el límite y el valor recibido."""
    amount = _thousands(int(requested)) if requested < 10**15 else "más de 10¹⁵"
    return DomainError(
        f"Una tabla de frecuencias admite como máximo {_thousands(MAX_CLASSES)} clases "
        f"(RNF-REN-04); {reason} {amount}."
    )


def _layout(
    numbers: tuple[float, ...],
    rule: BinningRule,
    overrides: _Overrides,
    quantile_type: QuantileType,
) -> _Layout:
    """Número de clases, amplitud y límite inferior. Anexo A.4.

    ``rule`` es la regla que decide el número de clases cuando no se ha fijado a
    mano; con cualquier ajuste manual llega como ``MANUAL`` y se usa la regla 2ᵏ.
    ``quantile_type`` es el método de cuantil del convenio, con el que la regla de
    Freedman-Diaconis calcula el rango intercuartílico (Anexo A.3).
    """
    class_count = overrides.class_count
    n = len(numbers)
    lowest, highest = numbers[0], numbers[-1]
    spread = highest - lowest

    if not math.isfinite(spread):
        raise DomainError(
            f"El recorrido de los datos, de {format_number(lowest)} a {format_number(highest)}, "
            "supera el mayor valor representable en doble precisión: no se pueden formar "
            "intervalos de clase."
        )
    if overrides.lower_bound is not None and overrides.lower_bound > lowest:
        raise DomainError(
            f"El límite inferior fijado a mano, {format_number(overrides.lower_bound)}, deja fuera "
            f"el mínimo observado, {format_number(lowest)}: toda observación tiene que caer en "
            "alguna clase (Anexo A.4)."
        )
    if class_count is not None and class_count > MAX_CLASSES:
        raise _too_many_classes(class_count, "se han pedido")

    warnings: tuple[str, ...] = ()
    if class_count is not None:
        effective_count = class_count
        steps = [f"Número de clases fijado a mano: k = {class_count}."]
    elif spread == 0:
        # Todos los valores iguales: no hay nada que repartir (Tabla 31).
        effective_count = 1
        steps = ["Todos los valores coinciden: una sola clase."]
    elif rule is BinningRule.FREEDMAN_DIACONIS:
        freedman_diaconis = _freedman_diaconis(numbers, quantile_type)
        if freedman_diaconis.class_count is not None:
            effective_count = freedman_diaconis.class_count
            steps = [f"Regla de Freedman-Diaconis, {freedman_diaconis.steps}."]
        else:
            effective_count = _pow2_class_count(n)
            fallback = (
                "La regla de Freedman-Diaconis no es aplicable a estos datos: "
                f"{freedman_diaconis.not_applicable}. Se usa la regla 2^k ≥ n."
            )
            steps = [
                fallback,
                f"Regla 2^k ≥ n: 2^{effective_count} = {2**effective_count} ≥ {n} "
                f"⇒ k = {effective_count}.",
            ]
            warnings = (fallback,)
    else:
        effective_count = _pow2_class_count(n)
        steps = [
            f"Regla 2^k ≥ n: 2^{effective_count} = {2**effective_count} ≥ {n} "
            f"⇒ k = {effective_count}."
        ]

    if overrides.width is not None:
        width = _as_written(overrides.width)
        steps.append(f"Amplitud fijada a mano: i = {format_number(overrides.width)}.")
    elif spread == 0:
        width = Fraction(1)
    else:
        raw_width = spread / effective_count
        width = _nice_width_exact(raw_width)
        steps.append(
            f"Amplitud mínima ({format_number(highest)} − {format_number(lowest)}) / "
            f"{effective_count} = {format_number(raw_width)}, redondeada al alza a "
            f"{format_number(_to_float(width, 'La amplitud de clase'))}."
        )

    if overrides.lower_bound is not None:
        lower = _as_written(overrides.lower_bound)
        steps.append(f"Límite inferior fijado a mano: L₁ = {format_number(overrides.lower_bound)}.")
    elif spread == 0:
        lower = _as_written(lowest)
    else:
        lower = math.floor(_as_written(lowest) / width) * width
        shown_width = format_number(float(width))
        steps.append(
            f"Límite inferior L₁ = ⌊{format_number(lowest)} / {shown_width}⌋ × {shown_width} = "
            f"{format_number(_to_float(lower, 'El límite inferior de la primera clase'))}."
        )
    # Las clases de la regla, o las fijadas a mano, pueden no llegar al máximo: L₁ se redondea a la
    # baja y la amplitud, o la fija el usuario. Se amplían hasta cubrirlo, para no perder
    # observaciones (Anexo A.4, decisión 6 del E-28), y la sustitución lo dice.
    needed = math.ceil((_as_written(highest) - lower) / width)
    if needed > MAX_CLASSES:
        raise _too_many_classes(needed, "estos ajustes necesitarían")
    total_classes = max(effective_count, needed, 1)
    if total_classes > effective_count:
        steps.append(_expansion_step(effective_count, width, lower, highest, total_classes))

    return _Layout(
        class_count=total_classes,
        width=width,
        lower_bound=lower,
        steps=tuple(steps),
        warnings=warnings,
    )


def _expansion_step(
    count: int, width: Fraction, lower: Fraction, highest: float, total: int
) -> str:
    """Por qué la tabla tiene más clases que las de la regla o las fijadas a mano (Anexo A.4).

    ``count`` clases de amplitud ``width`` desde ``lower`` no llegan a ``highest``, el máximo
    observado: se añaden hasta ``total``, ⌈(xmáx − L₁) / i⌉, las que lo cubren.
    """
    shown_width = format_number(_to_float(width, "La amplitud de clase"))
    shown_lower = format_number(_to_float(lower, "El límite inferior de la primera clase"))
    reach = format_number(_to_float(lower + count * width, "El límite de la última clase"))
    maximum = format_number(highest)
    widened = (
        f"a k = ⌈({maximum} − {shown_lower}) / {shown_width}⌉ = {total} clases, para que ninguna "
        "observación quede fuera (Anexo A.4)."
    )
    if count == 1:
        return (
            f"La única clase, de amplitud {shown_width} desde L₁ = {shown_lower}, llega hasta "
            f"{reach} y deja fuera el máximo, {maximum}: se amplía {widened}"
        )
    return (
        f"Las {count} clases de amplitud {shown_width} desde L₁ = {shown_lower} llegan hasta "
        f"{reach} y dejan fuera el máximo, {maximum}: se amplían {widened}"
    )


def _alternative(
    numbers: tuple[float, ...], rule: BinningRule, options: CalcOptions, layout: _Layout
) -> str:
    """Qué división habría dado la otra regla de la Tabla 17 (RF-EXP-05)."""
    if rule is BinningRule.MANUAL and options.binning_rule is not BinningRule.MANUAL:
        other = options.binning_rule
        prefix = f"Sin los ajustes manuales, {_RULE_NAME[other]} del convenio"
    else:
        # Sin regla automática en el convenio se reparte con 2^k, que es la vigente.
        current = BinningRule.POW2 if rule is BinningRule.MANUAL else rule
        other = BinningRule.FREEDMAN_DIACONIS if current is BinningRule.POW2 else BinningRule.POW2
        prefix = f"Con {_RULE_NAME[other]}"
    alternative = _layout(numbers, other, _Overrides(), options.quantile_type)
    if (alternative.class_count, alternative.width) == (layout.class_count, layout.width):
        return f"{prefix} saldría la misma división."
    classes = "1 clase" if alternative.class_count == 1 else f"{alternative.class_count} clases"
    return f"{prefix} daría {classes} de amplitud {format_number(float(alternative.width))}."


def _interval_table(
    variable: Variable,
    numbers: tuple[float, ...],
    options: CalcOptions,
    overrides: _Overrides,
    warnings: list[str],
    info: MeasureInfo,
) -> FrequencyTable:
    rule = BinningRule.MANUAL if overrides.any_set else options.binning_rule
    layout = _layout(numbers, rule, overrides, options.quantile_type)

    classes = _by_interval(numbers, layout)
    explanation = Explanation(
        definition=info.definition,
        formula_latex=_RULE_FORMULA[rule] + _COMMON_FORMULA,
        convention=_rule_convention(rule, options),
        substitution=" ".join(layout.steps),
        reference=info.reference,
        alternative=_alternative(numbers, rule, options, layout),
    )
    table = FrequencyTable(
        variable_name=variable.name,
        mode=FrequencyMode.BY_INTERVAL,
        classes=tuple(classes),
        valid_n=variable.valid_n,
        missing_n=variable.missing_n,
        explanation=explanation,
        binning_rule=rule,
        class_width=float(layout.width),
        lower_bound=float(layout.lower_bound),
        warnings=(*warnings, *layout.warnings),
    )
    note = table.rounding_note(RELATIVE_DECIMALS)
    return table if note is None else _with_warning(table, note)


def _with_warning(table: FrequencyTable, note: str) -> FrequencyTable:
    """Añade la constancia del ajuste por redondeo que exige RF-FRE-07."""
    return FrequencyTable(
        variable_name=table.variable_name,
        mode=table.mode,
        classes=table.classes,
        valid_n=table.valid_n,
        missing_n=table.missing_n,
        explanation=table.explanation,
        binning_rule=table.binning_rule,
        class_width=table.class_width,
        lower_bound=table.lower_bound,
        warnings=(*table.warnings, note),
        engine_version=table.engine_version,
    )


def not_computable_table(
    variable: Variable, options: CalcOptions = DEFAULT_OPTIONS, *, reason: str = NO_VALID_DATA
) -> Result:
    """La tabla que no se puede construir: «no calculable», con su motivo (RF-CAL-12).

    :func:`frequency_table` no puede construir una tabla sin clases, ni con unos intervalos
    que dejan observaciones fuera; un análisis que la pide recibe esto en su lugar, con la
    fórmula y el convenio de la tabla que tocaría.
    """
    if _mode_for(variable) is FrequencyMode.BY_VALUE:
        formula, convention = _BY_VALUE_FORMULA, "Una clase por valor distinto."
    else:
        rule = options.binning_rule
        formula = _RULE_FORMULA[rule] + _COMMON_FORMULA
        convention = _rule_convention(rule, options)
    return not_computable(
        "tabla_frecuencias",
        used_n=0,
        missing_n=variable.missing_n,
        reason=reason,
        formula=formula,
        convention=convention,
    )


# ─────────────────────────────── «Otros» del gráfico de pastel ───────────────────────────────

OTHERS_LABEL = "Otros"
"""Etiqueta de la clase que reúne las menos frecuentes (Tabla 18, CU-06 3b)."""


def group_others(table: FrequencyTable, keep: int) -> FrequencyTable:
    """La tabla con las ``keep`` clases más frecuentes y las demás reunidas en «Otros».

    Es la agrupación que ofrece el gráfico de pastel cuando tiene más sectores de los que
    se pueden leer (Tabla 18, CU-06 3b). Una tabla que ya cabe se devuelve tal cual.

    - **Cuáles se quedan.** Las de mayor frecuencia absoluta; a igual frecuencia, la que va
      antes en la tabla, así que el resultado no depende del orden de llegada de los datos
      (INV-8). Se quedan en el orden de la tabla: el declarado en una ordinal (RF-FRE-06).
    - **«Otros»** va al final, con la suma de sus frecuencias absolutas. Las relativas y las
      acumuladas se vuelven a obtener de los recuentos, como en cualquier tabla (Anexo A.4).
    - **La nota de redondeo** (RF-FRE-07) se recalcula con las clases nuevas.

    Raises:
        DomainError: si ``keep`` no es al menos 1.

    Referencia: Lind, Marchal y Wathen, cap. 2.
    """
    if keep < 1:
        raise DomainError(f"Se conserva al menos una clase; se recibió {keep}.")
    if table.n_classes <= keep:
        return table

    ranked = sorted(range(table.n_classes), key=lambda i: (-table.classes[i].absolute, i))
    kept = [table.classes[i] for i in sorted(ranked[:keep])]
    grouped = [table.classes[i] for i in sorted(ranked[keep:])]
    others_count = sum(item.absolute for item in grouped)
    label = (
        OTHERS_LABEL
        if all(item.label != OTHERS_LABEL for item in kept)
        else f"{OTHERS_LABEL} ({len(grouped)} clases)"
    )

    accumulated = _accumulate([*(item.absolute for item in kept), others_count], table.valid_n)
    classes = [
        FrequencyClass(
            label=item.label,
            absolute=item.absolute,
            relative=relative,
            cumulative_absolute=cumulative_absolute,
            cumulative_relative=cumulative_relative,
            lower=item.lower,
            upper=item.upper,
            midpoint=item.midpoint,
        )
        for item, (relative, cumulative_absolute, cumulative_relative) in zip(
            kept, accumulated[:-1], strict=True
        )
    ]
    relative, cumulative_absolute, cumulative_relative = accumulated[-1]
    classes.append(
        FrequencyClass(
            label=label,
            absolute=others_count,
            relative=relative,
            cumulative_absolute=cumulative_absolute,
            cumulative_relative=cumulative_relative,
        )
    )

    members, abbreviated = enumerate_texts([f"{item.label} ({item.absolute})" for item in grouped])
    grouping = with_abbreviation_note(
        f"«{label}» reúne {len(grouped)} clases: {members} = {others_count}.",
        abbreviated,
        len(grouped),
    )
    explanation = Explanation(
        definition=table.explanation.definition,
        formula_latex=table.explanation.formula_latex,
        convention=(
            f"{table.explanation.convention} Se conservan las {keep} clases más frecuentes, "
            f"con desempate por su orden en la tabla, y las demás se reúnen en «{OTHERS_LABEL}» "
            "(Tabla 18)."
        ),
        substitution=f"{table.explanation.substitution} {grouping}",
        reference=table.explanation.reference,
        alternative=table.explanation.alternative,
    )
    old_note = table.rounding_note(RELATIVE_DECIMALS)
    result = FrequencyTable(
        variable_name=table.variable_name,
        mode=table.mode,
        classes=tuple(classes),
        valid_n=table.valid_n,
        missing_n=table.missing_n,
        explanation=explanation,
        binning_rule=table.binning_rule,
        class_width=table.class_width,
        lower_bound=table.lower_bound,
        warnings=tuple(warning for warning in table.warnings if warning != old_note),
        engine_version=table.engine_version,
    )
    note = result.rounding_note(RELATIVE_DECIMALS)
    return result if note is None else _with_warning(result, note)
