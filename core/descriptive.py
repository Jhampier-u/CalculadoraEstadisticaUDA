"""Medidas de tendencia central, de dispersión y de forma.

Fórmulas y convenios en los Anexos A.1, A.2 y A.7 de la ERS. Cada función recibe una
:class:`~core.models.Variable` y las opciones de cálculo, y devuelve un
:class:`~core.models.Result` completo, con su explicación.

Dos decisiones de implementación merecen justificarse, porque en ambas la
fórmula del libro admite más de una traducción a coma flotante y la elección
cambia el resultado:

* **La suma usa ``math.fsum``**, que da el redondeo correcto del total exacto.
  Es la misma fórmula del Anexo A.1, ``Σxᵢ``, implementada sin acumular error.

* **La varianza se calcula con doble pasada corregida sobre sumas exactas**, que
  es lo que prescriben RF-CAL-06 y el Anexo A.2 desde la ERS v1.1. La v1.0
  prescribía el algoritmo de Welford, y se sustituyó porque se midió. Error
  relativo frente al valor exacto calculado con aritmética racional, sobre los
  datos del Anexo B desplazados:

  ==============  ==========  ===========  =============
  desplazamiento  Welford     2 pasadas    2 pas. corr.
  ==============  ==========  ===========  =============
  10⁶             2.1e-12     exacta       exacta
  10⁹             5.2e-10     exacta       exacta
  10¹²            1.3e-06     exacta       exacta
  ==============  ==========  ===========  =============

  Con 10⁹, el coeficiente de variación calculado sobre la desviación de Welford
  se aparta del de SciPy en 2.6e-10, por encima del 1e-10 del apartado 7.3.2. Y,
  lo que es más grave para PR-1, el resultado de Welford depende del orden de
  los datos: 1000 reordenaciones de esos 24 valores dieron 15 varianzas
  distintas en las últimas cifras, lo que rompe INV-8. La doble pasada corregida
  da un único resultado, exacto en todos los casos medidos, y cumple la fórmula
  que el Anexo A.2 da como definición, ``s² = Σ(xᵢ − x̄)²/(n − 1)``, sin más
  añadido que sumar de forma exacta y restar el residuo de la media.

  Sigue descartada la fórmula que el requisito prohíbe: ``Σx² − (Σx)²/n`` sobre
  los valores sin centrar, que con valores grandes y varianza pequeña destruye
  todas las cifras significativas y puede devolver una varianza negativa. Hay
  una prueba que lo demuestra.

* **La asimetría y la curtosis siguen la misma disciplina** (Anexo A.7). Las
  sumas de orden 3 y 4 de las desviaciones se hacen con ``math.fsum`` y se
  corrigen del error de redondeo de la media como la de orden 2: si la media
  calculada se aparta δ de la exacta, cada desviación arrastra ese δ, y las
  fórmulas binomiales que pasan de momentos respecto de un punto a momentos
  centrales lo restan de forma exacta. Frente al valor exacto, calculado con
  aritmética racional, sobre los 500 conjuntos del nivel 2 de la batería, el
  error relativo máximo de g₁ baja así de 2 × 10⁻¹² a 5 × 10⁻¹⁴.

**Números muy grandes o muy pequeños (Tabla 31).** Con magnitudes próximas a
los límites de la doble precisión, ``math.fsum`` se desborda aunque la media
quepa, el cuadrado de una desviación de 10²⁰⁰ vale infinito y el de 10⁻²⁰⁰ vale
cero. En esos casos, y solo en esos, el cálculo se hace sobre los valores
divididos por una potencia de dos y la división se deshace al final. Dividir por
2ᵉ es exacto en coma flotante, así que el resultado es el mismo que se obtendría
sin desbordamiento; con datos corrientes el camino no se toma y no cambia ni un
bit. Si el valor exacto de una medida no cabe en un doble, la medida se declara
no calculable con ese motivo, en lugar de devolver un infinito o un cero.

Ningún valor se redondea aquí. Los decimales de :class:`CalcOptions` son de
presentación y solo intervienen en el texto de la explicación (RF-CAL-11).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from core.boxplot import outlier_count
from core.compatibility import require_measure_scale
from core.explain import (
    ABOVE_RANGE,
    BELOW_RANGE,
    NO_VALID_DATA,
    build_result,
    enumerate_terms,
    enumerate_texts,
    enumerate_values,
    format_number,
    format_scaled,
    not_computable,
    size_warnings,
    with_abbreviation_note,
)
from core.models import (
    CalcOptions,
    DomainError,
    QuantileInterpolation,
    Result,
    Scalar,
    Scale,
    Variable,
    VarianceBasis,
)
from core.position import ordinal_median, sorted_values

__all__ = [
    "MEASURES",
    "compute",
    "count",
    "cv",
    "kurtosis",
    "mean",
    "median",
    "missing_count",
    "mode",
    "skewness",
    "standard_error",
    "std_dev",
    "total",
    "value_range",
    "variance",
]

DEFAULT_OPTIONS = CalcOptions()
"""Convenios de la Tabla 17. Se usa cuando quien llama no especifica otros."""


# ─────────────────────────────── núcleo numérico ───────────────────────────────


_SAFE_HIGH = 2.0**480
"""Hasta esta magnitud, las desviaciones se elevan al cuadrado y se suman sin
desbordamiento, aun con muchos más casos de los 100 000 de RNF-REN-02."""

_SAFE_LOW = 2.0**-480
"""Desde esta magnitud, el cuadrado de la mayor desviación es un doble normal.

Los cuadrados más pequeños que caen en los subnormales pesan menos de 2⁻⁶⁰ en la
suma, muy por debajo de la resolución del resultado.
"""


def _binary_exponent(values: Sequence[float]) -> int:
    """Exponente e tal que los valores divididos por 2ᵉ quedan en (−1, 1)."""
    return math.frexp(max(abs(value) for value in values))[1]


def _representable(mantissa: float, exponent: int) -> tuple[float | None, str]:
    """``mantissa · 2^exponent`` si cabe en un doble; si no, ``None`` y el motivo.

    Tampoco cabe un valor distinto de cero que se redondearía a cero.
    """
    try:
        value = math.ldexp(mantissa, exponent)
    except OverflowError:
        return None, ABOVE_RANGE
    if value == 0.0 and mantissa != 0.0:
        return None, BELOW_RANGE
    return value, ""


def _exact_sum(values: Sequence[float]) -> tuple[float, int]:
    """Suma exactamente redondeada, como ``(m, e)`` con suma = m · 2ᵉ.

    ``math.fsum`` levanta ``OverflowError`` en cuanto se desborda una suma
    parcial, aunque la media sí quepa en un doble. En ese caso suma los valores
    divididos por 2ᵉ, lo que es exacto, y deja la división por deshacer.
    """
    try:
        return math.fsum(values), 0
    except OverflowError:
        exponent = _binary_exponent(values)
        return math.fsum(math.ldexp(value, -exponent) for value in values), exponent


def _centered_sum_of_squares(values: Sequence[float]) -> tuple[float, float]:
    """Media y Σ(xᵢ − x̄)², por doble pasada corregida.

    Calcula ``x̄`` con suma exacta, después ``Σ(xᵢ − x̄)²`` también con suma
    exacta, y le resta ``(Σ(xᵢ − x̄))²/n``. Ese término correctivo vale cero en
    aritmética exacta y absorbe, en coma flotante, el error residual de la
    media. Es lo que hace que el resultado coincida con el valor exacto incluso
    con datos desplazados 10¹², donde Welford pierde diez cifras.

    Es el método de RF-CAL-06 desde la ERS v1.1; la cabecera del módulo resume
    por qué sustituyó a Welford.
    """
    n = len(values)
    mean_value = math.fsum(values) / n
    deviations = [value - mean_value for value in values]
    sum_of_squares = math.fsum(d * d for d in deviations) - math.fsum(deviations) ** 2 / n
    # Por Cauchy-Schwarz la resta nunca es negativa en aritmética exacta, pero en
    # coma flotante podría quedar en −1 ulp. La varianza no puede ser negativa
    # jamás (invariante INV-3), así que se recorta en cero.
    return mean_value, max(0.0, sum_of_squares)


@dataclass(frozen=True, slots=True)
class _Dispersion:
    """Media x̄ = ``scaled_mean · 2^exponent`` y suma de cuadrados Sₙ = ``scaled · 2^(2·exponent)``.

    El exponente vale cero salvo con magnitudes extremas: véase la cabecera.
    """

    scaled_mean: float
    scaled: float
    exponent: int

    def mean_text(self) -> str:
        return format_scaled(self.scaled_mean, self.exponent)

    def variance(self, divisor: int) -> tuple[float | None, str]:
        """Sₙ/divisor, o ``None`` y el motivo si no cabe en un doble."""
        return _representable(self.scaled / divisor, 2 * self.exponent)

    def std_dev(self, divisor: int) -> tuple[float | None, str]:
        """√(Sₙ/divisor), o ``None`` y el motivo. Cabe aunque la varianza no quepa."""
        return _representable(math.sqrt(self.scaled / divisor), self.exponent)

    def sum_of_squares_text(self) -> str:
        return format_scaled(self.scaled, 2 * self.exponent)

    def variance_text(self, divisor: int) -> str:
        return format_scaled(self.scaled / divisor, 2 * self.exponent)


def _dispersion(values: Sequence[float]) -> _Dispersion:
    """Media y suma de cuadrados sin desbordamiento ni subdesbordamiento intermedios.

    Con datos corrientes es exactamente :func:`_centered_sum_of_squares`. Si las
    sumas se desbordan, o la mayor desviación es tan grande o tan pequeña que su
    cuadrado no cabe en un doble normal, se repite sobre los valores divididos
    por 2ᵉ; como esa división es exacta, el resultado es el mismo que daría una
    doble precisión sin límites, deshecho el escalado.
    """
    try:
        mean_value, sum_of_squares = _centered_sum_of_squares(values)
    except OverflowError:
        # Una suma parcial se desborda. No pueden aparecer desviaciones infinitas de
        # los dos signos, porque la media queda entre el mínimo y el máximo.
        mean_value = math.inf
    if math.isfinite(mean_value):
        largest = max(abs(value - mean_value) for value in values)
        if largest == 0.0 or _SAFE_LOW <= largest <= _SAFE_HIGH:
            return _Dispersion(mean_value, sum_of_squares, 0)

    exponent = _binary_exponent(values)
    scaled_mean, scaled = _centered_sum_of_squares([math.ldexp(v, -exponent) for v in values])
    return _Dispersion(scaled_mean, scaled, exponent)


def _variable_dispersion(variable: Variable) -> _Dispersion:
    """La de :func:`_dispersion` sobre los valores numéricos, una sola vez por variable.

    La comparten la varianza, la desviación típica, el coeficiente de variación y el
    error típico (:meth:`Variable.derived`).
    """
    values = variable.numeric_values()
    return variable.derived("dispersion", lambda: _dispersion(values))


def _sum_of_squares_text(values: Sequence[float], dispersion: _Dispersion) -> str:
    """Media y suma de cuadrados con los valores reales, abreviada si son más de 20.

    La comparten la varianza y la desviación típica, para que cada una se
    explique sin remitir a la otra (RF-EXP-02, RF-EXP-03). Solo se escriben los
    términos que se muestran.
    """
    mean_text = dispersion.mean_text()
    terms, abbreviated = enumerate_terms(
        values, lambda value: f"({format_number(value)} − {mean_text})²"
    )
    squares = with_abbreviation_note(
        f"Σ(xᵢ − x̄)² = {terms} = {dispersion.sum_of_squares_text()}", abbreviated, len(values)
    )
    return f"x̄ = {mean_text} ; {squares}"


def _metric_values(key: str, variable: Variable) -> tuple[float, ...]:
    """Valores numéricos de la variable sobre la que se calcula la medida ``key``.

    Raises:
        DomainError: si la escala no admite la medida, con el motivo de la matriz de
            compatibilidad. Pedir la media de una variable nominal por esta vía es
            un error de programación: el análisis pregunta antes a la matriz y
            devuelve un rechazo explicado (RF-CAL-03).
    """
    require_measure_scale(key, variable)
    return variable.numeric_values()


def _sort_key(value: Scalar) -> tuple[int, float, str]:
    """Orden total y determinista sobre valores de celda.

    Una variable es homogénea, así que en la práctica solo se usa una de las dos
    ramas; la clave mixta existe para que ordenar nunca dependa del orden de
    entrada (invariante INV-8).
    """
    if isinstance(value, str):
        return (1, 0.0, value)
    return (0, float(value), "")


def _basis_label(basis: VarianceBasis) -> str:
    return "muestral (n − 1)" if basis is VarianceBasis.SAMPLE else "poblacional (n)"


def _outlier_warnings(variable: Variable, options: CalcOptions) -> tuple[str, ...]:
    """Advertencia de RF-CAL-10 en una medida sensible a los valores extremos. No impide el cálculo.

    La llevan la media, la varianza, la desviación típica, el rango, el coeficiente de variación,
    el error típico, la asimetría y la curtosis, cuando el criterio de atípicos vigente detecta
    alguno: los mismos que dibuja el diagrama de caja (:func:`core.boxplot.outlier_count`). Con la
    detección desactivada no se advierte, y en escala ordinal no aplica.
    """
    count = outlier_count(variable, options)
    if count == 0 or options.outlier_factor is None:
        return ()
    factor = format_number(options.outlier_factor)
    if count == 1:
        return (
            f"Hay 1 valor atípico según el criterio de Tukey con {factor} × RIC. Esta medida es "
            "sensible a los valores extremos, así que ese valor influye en el resultado.",
        )
    return (
        f"Hay {count} valores atípicos según el criterio de Tukey con {factor} × RIC. Esta medida "
        "es sensible a los valores extremos, así que esos valores influyen en el resultado.",
    )


# ─────────────────────────────── recuentos ───────────────────────────────


def count(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Número de observaciones válidas. Admite cualquier escala.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    del options
    return build_result(
        "n",
        value=variable.valid_n,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=r"n = \#\{\,x_i : x_i \neq \varnothing\,\}",
        convention="Se cuentan las celdas con dato; las vacías se excluyen.",
        substitution=(
            f"De las {variable.n_rows} celdas de «{variable.name}», {variable.valid_n} tienen dato."
        ),
    )


def missing_count(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Número de celdas vacías. Admite cualquier escala.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    del options
    return build_result(
        "n_omitido",
        value=variable.missing_n,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=r"n_{\varnothing} = N - n",
        convention="Una celda vacía es un valor ausente, nunca un cero (RF-DAT-06).",
        substitution=(
            f"{variable.n_rows} celdas − {variable.valid_n} con dato = "
            f"{variable.missing_n} ausentes."
        ),
    )


# ─────────────────────────────── tendencia central ───────────────────────────────


def total(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Suma de los valores válidos. Anexo A.1.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    del options
    values = _metric_values("suma", variable)
    formula = r"\sum_{i=1}^{n} x_i"
    convention = "Sobre valores válidos, excluyendo los ausentes."
    if not values:
        return not_computable(
            "suma",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    result, reason = _representable(*_exact_sum(values))
    if result is None:
        return not_computable(
            "suma",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=reason,
            formula=formula,
            convention=convention,
        )
    listing, abbreviated = enumerate_values(values)
    return build_result(
        "suma",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=with_abbreviation_note(
            f"Σxᵢ = {listing} = {format_number(result)}", abbreviated, len(values)
        ),
        warnings=size_warnings(len(values)),
    )


def mean(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Media aritmética. Anexo A.1.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    values = _metric_values("media", variable)
    formula = r"\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i"
    convention = "Sobre valores válidos, excluyendo los ausentes."
    if not values:
        return not_computable(
            "media",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    sum_mantissa, exponent = _exact_sum(values)
    scaled_mean = sum_mantissa / n
    if exponent:
        # La media queda entre el mínimo y el máximo. Acotarla impide que el
        # redondeo la empuje un ulp más allá del mayor doble al deshacer la escala.
        lowest, highest = (math.ldexp(extreme, -exponent) for extreme in (min(values), max(values)))
        scaled_mean = min(max(scaled_mean, lowest), highest)
    result = math.ldexp(scaled_mean, exponent)
    listing, abbreviated = enumerate_values(values)
    return build_result(
        "media",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=with_abbreviation_note(
            f"x̄ = ({listing}) / {n} = {format_scaled(sum_mantissa, exponent)} / {n} = "
            f"{format_number(result)}",
            abbreviated,
            n,
        ),
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


def median(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Mediana. Anexo A.1.

    Equivale al cuantil de orden 0.50, idéntico en los tipos 6 y 7, de modo que
    no depende del convenio de cuantil. En escala ordinal no se promedia: es el
    cuantil tipo 1 de orden 1/2, que calcula :mod:`core.position` (Anexo A.3).

    Referencia: Lind, Marchal y Wathen, cap. 3; en escala ordinal, Hyndman y Fan (1996), tipo 1.
    """
    del options
    if variable.scale is Scale.ORDINAL:
        return ordinal_median(variable)
    values = _metric_values("mediana", variable)
    formula = (
        r"Me = x_{\left(\frac{n+1}{2}\right)} \;\text{si } n \text{ impar};\quad "
        r"Me = \frac{x_{(n/2)} + x_{(n/2+1)}}{2} \;\text{si } n \text{ par}"
    )
    convention = "Sobre los valores válidos ordenados de forma no decreciente."
    if not values:
        return not_computable(
            "mediana",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    ordered = sorted_values(variable)
    n = len(ordered)
    if n % 2 == 1:
        position = (n + 1) // 2
        result = ordered[position - 1]
        substitution = f"n = {n} es impar ⇒ Me = x₍{position}₎ = {format_number(result)}"
        step = QuantileInterpolation(
            order=0.5,
            formula_position=float(position),
            position=float(position),
            lower_rank=position,
            lower_value=result,
            upper_rank=position,
            upper_value=result,
            fraction=0.0,
        )
    else:
        left, right = ordered[n // 2 - 1], ordered[n // 2]
        result = (left + right) / 2
        if not math.isfinite(result):
            # Dos valores próximos al mayor doble: su suma se desborda, su media no.
            result = left / 2 + right / 2
        substitution = (
            f"n = {n} es par ⇒ Me = (x₍{n // 2}₎ + x₍{n // 2 + 1}₎) / 2 = "
            f"({format_number(left)} + {format_number(right)}) / 2 = {format_number(result)}"
        )
        # La media de los dos centrales es interpolar a medio camino: posición (n + 1) / 2.
        step = QuantileInterpolation(
            order=0.5,
            formula_position=(n + 1) / 2,
            position=(n + 1) / 2,
            lower_rank=n // 2,
            lower_value=left,
            upper_rank=n // 2 + 1,
            upper_value=right,
            fraction=0.5,
        )

    return build_result(
        "mediana",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=substitution,
        warnings=size_warnings(n),
        quantile_step=step,
    )


def mode(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Moda. Anexo A.1. Admite cualquier escala.

    Devuelve siempre una tupla, aunque haya una sola moda, para que quien la
    consuma no tenga que distinguir casos. Si ningún valor se repite, la tupla
    va vacía y el resultado lleva la advertencia correspondiente: devolver el
    primer valor sería inventarse una moda que no existe (RF-CAL-07).

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    del options
    values = variable.valid_values()
    formula = r"Mo = \{\, x : f(x) = \max f \,\}"
    convention = "Se devuelven todos los valores empatados en la frecuencia máxima."
    if not values:
        return not_computable(
            "moda",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    frequencies: Counter[Scalar] = Counter(values)
    highest = max(frequencies.values())

    if highest == 1:
        return build_result(
            "moda",
            value=(),
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            formula=formula,
            convention=convention,
            substitution=(
                f"Los {len(values)} valores válidos aparecen una sola vez cada uno: "
                "la distribución no tiene moda."
            ),
            warnings=(*size_warnings(len(values)), "Sin moda: todas las frecuencias valen 1."),
        )

    tied = [value for value, frequency in frequencies.items() if frequency == highest]
    if variable.scale is Scale.ORDINAL:
        # RF-TIP-05: el orden declarado también rige al enumerar modas empatadas.
        rank = {category: i for i, category in enumerate(variable.category_order())}
        modes = tuple(sorted(tied, key=lambda value: rank[str(value)]))
    else:
        modes = tuple(sorted(tied, key=_sort_key))
    shown = [m if isinstance(m, str) else format_number(m) for m in modes]
    listing, abbreviated = enumerate_texts(shown, ", ")
    if len(modes) > 1:
        sentence = f"Los valores {listing} aparecen {highest} veces cada uno"
    else:
        sentence = f"El valor {listing} aparece {highest} veces"
    return build_result(
        "moda",
        value=modes,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=with_abbreviation_note(
            f"{sentence}, que es la frecuencia máxima entre los {len(values)} valores válidos.",
            abbreviated,
            len(modes),
        ),
        warnings=size_warnings(len(values)),
    )


# ─────────────────────────────── dispersión ───────────────────────────────


def variance(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Varianza, en la base indicada por las opciones. Anexo A.2.

    La fórmula es la de la obra de referencia; la doble pasada corregida con sumas exactas es
    cómo se evalúa en coma flotante (RF-CAL-06), y la cabecera del módulo explica por qué.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    values = _metric_values("varianza", variable)
    sample_active = options.variance_basis is VarianceBasis.SAMPLE
    formula = (
        r"s^2 = \frac{\sum_{i=1}^{n}(x_i - \bar{x})^2}{n - 1}"
        if sample_active
        else r"\sigma^2 = \frac{\sum_{i=1}^{N}(x_i - \mu)^2}{N}"
    )
    convention = f"Base {_basis_label(options.variance_basis)}, sumas exactas con corrección."

    if not values:
        return not_computable(
            "varianza",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    if sample_active and n < 2:
        return not_computable(
            "varianza",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=f"la varianza muestral requiere n ≥ 2; se recibió n = {n}.",
            formula=formula,
            convention=convention,
        )

    dispersion = _variable_dispersion(variable)
    divisor = n - 1 if sample_active else n
    result, reason = dispersion.variance(divisor)
    if result is None:
        return not_computable(
            "varianza",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=reason,
            formula=formula,
            convention=convention,
        )

    other_divisor = n if sample_active else n - 1
    other_label = "poblacional (n)" if sample_active else "muestral (n − 1)"
    alternative = None
    if other_divisor >= 1:
        other, _ = dispersion.variance(other_divisor)
        alternative = (
            f"Con la base {other_label} valdría {format_number(other)}."
            if other is not None
            else f"Con la base {other_label} no cabría en doble precisión."
        )

    return build_result(
        "varianza",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"{_sum_of_squares_text(values, dispersion)} ; "
            f"{'s²' if sample_active else 'σ²'} = {dispersion.sum_of_squares_text()} / {divisor} = "
            f"{format_number(result)}"
        ),
        alternative=alternative,
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


def std_dev(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Desviación típica: raíz de la varianza, en la misma base. Anexo A.2.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    values = _metric_values("desv_tipica", variable)
    sample_active = options.variance_basis is VarianceBasis.SAMPLE
    formula = r"s = \sqrt{s^2}" if sample_active else r"\sigma = \sqrt{\sigma^2}"
    convention = (
        f"Base {_basis_label(options.variance_basis)}. "
        "Nunca se mezcla con la otra base dentro del mismo resultado."
    )

    if not values:
        return not_computable(
            "desv_tipica",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    if sample_active and n < 2:
        return not_computable(
            "desv_tipica",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=f"la desviación típica muestral requiere n ≥ 2; se recibió n = {n}.",
            formula=formula,
            convention=convention,
        )

    dispersion = _variable_dispersion(variable)
    divisor = n - 1 if sample_active else n
    result, reason = dispersion.std_dev(divisor)
    if result is None:
        return not_computable(
            "desv_tipica",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=reason,
            formula=formula,
            convention=convention,
        )

    other_divisor = n if sample_active else n - 1
    other_label = "poblacional (n)" if sample_active else "muestral (n − 1)"
    alternative = None
    if other_divisor >= 1:
        other, _ = dispersion.std_dev(other_divisor)
        alternative = (
            f"Con la base {other_label} valdría {format_number(other)}."
            if other is not None
            else f"Con la base {other_label} no cabría en doble precisión."
        )

    variance_text = dispersion.variance_text(divisor)
    # «√1 × 10⁴⁰⁰» se leería como (√1) × 10⁴⁰⁰: en notación científica, con paréntesis.
    root = f"√({variance_text})" if " × " in variance_text else f"√{variance_text}"
    return build_result(
        "desv_tipica",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"{_sum_of_squares_text(values, dispersion)} ; "
            f"{'s' if sample_active else 'σ'} = √({dispersion.sum_of_squares_text()} / "
            f"{divisor}) = {root} = {format_number(result)}"
        ),
        alternative=alternative,
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


def value_range(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Rango: distancia entre el máximo y el mínimo. Anexo A.2.

    El mínimo y el máximo por separado son medidas de posición y se exponen en
    :mod:`core.position`; aquí solo se usan para componer el rango.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    values = _metric_values("rango", variable)
    formula = r"R = x_{\max} - x_{\min}"
    convention = "Sobre valores válidos. Un único valor atípico lo determina por completo."
    if not values:
        return not_computable(
            "rango",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    lowest, highest = min(values), max(values)
    result = highest - lowest
    if not math.isfinite(result):
        return not_computable(
            "rango",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=ABOVE_RANGE,
            formula=formula,
            convention=convention,
        )
    return build_result(
        "rango",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"R = {format_number(highest)} − {format_number(lowest)} = {format_number(result)}"
        ),
        warnings=size_warnings(len(values)) + _outlier_warnings(variable, options),
    )


def cv(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Coeficiente de variación, en porcentaje. Anexo A.2.

    Se calcula sobre la desviación típica de la base activa. No es calculable
    con media cero, y se advierte cuando supera el 100 %, porque en ese régimen
    la media deja de ser una referencia útil para relativizar la dispersión.

    También se advierte cuando la media está próxima a cero (RF-CAL-10): cuando,
    en valor absoluto, es menor que su propio error típico, |x̄| < s/√n, con la
    desviación muestral como en el error típico (Anexo A.2). Entonces la media no
    se distingue de cero con la precisión de los datos, y el coeficiente, que
    divide entre ella, puede cambiar mucho con una pequeña variación de los datos.

    Referencia: Lind, Marchal y Wathen, cap. 3.
    """
    values = _metric_values("cv", variable)
    formula = r"CV = \frac{s}{\bar{x}} \times 100"
    convention = (
        f"Desviación en base {_basis_label(options.variance_basis)}, expresado en porcentaje."
    )

    if not values:
        return not_computable(
            "cv",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    sample_active = options.variance_basis is VarianceBasis.SAMPLE
    if sample_active and n < 2:
        return not_computable(
            "cv",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=(
                f"requiere la desviación típica muestral, que exige n ≥ 2; se recibió n = {n}."
            ),
            formula=formula,
            convention=convention,
        )

    sum_mantissa, exponent = _exact_sum(values)
    if sum_mantissa == 0.0:
        return not_computable(
            "cv",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason="la media vale cero y el coeficiente de variación exigiría dividir por ella.",
            formula=formula,
            convention=convention,
        )
    mean_value = math.ldexp(sum_mantissa / n, exponent)

    dispersion = _variable_dispersion(variable)
    divisor = n - 1 if sample_active else n
    deviation, reason = dispersion.std_dev(divisor)
    if mean_value == 0.0:
        # La suma no es cero, pero la media se redondea a cero: no cabe.
        deviation, reason = None, BELOW_RANGE
    result = math.inf if deviation is None else deviation / mean_value * 100
    if deviation is None or not math.isfinite(result):
        return not_computable(
            "cv",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=reason or ABOVE_RANGE,
            formula=formula,
            convention=convention,
        )

    other_divisor = n if sample_active else n - 1
    alternative = None
    if other_divisor >= 1:
        other_label = "poblacional (n)" if sample_active else "muestral (n − 1)"
        other_deviation, _ = dispersion.std_dev(other_divisor)
        other = math.inf if other_deviation is None else other_deviation / mean_value * 100
        alternative = (
            f"Con la desviación en base {other_label} valdría {format_number(other)} %."
            if math.isfinite(other)
            else f"Con la desviación en base {other_label} no cabría en doble precisión."
        )

    warnings = size_warnings(n) + _outlier_warnings(variable, options)
    if n >= 2:
        sample_deviation, _ = dispersion.std_dev(n - 1)
        standard = None if sample_deviation is None else sample_deviation / math.sqrt(n)
        if standard is not None and abs(mean_value) < standard:
            warnings = (
                *warnings,
                f"La media, {format_number(mean_value)}, está próxima a cero: en valor absoluto "
                f"es menor que su error típico, {format_number(standard)}, así que no se "
                "distingue de cero con la precisión de los datos, y el coeficiente de variación, "
                "que divide entre ella, puede cambiar mucho con una pequeña variación de los datos.",
            )
    if abs(result) > 100:
        warnings = (
            *warnings,
            "El coeficiente de variación supera el 100 %: la dispersión es mayor que la "
            "media y la medida pierde capacidad interpretativa.",
        )

    return build_result(
        "cv",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"CV = ({format_number(deviation)} / {format_number(mean_value)}) × 100 = "
            f"{format_number(result)} %"
        ),
        alternative=alternative,
        warnings=warnings,
    )


def standard_error(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Error típico de la media. Anexo A.2.

    Emplea siempre la desviación típica muestral, con independencia de la base
    activa, tal y como fija el Anexo A.2. Es coherente con su naturaleza: el
    error típico describe la variabilidad de la media entre muestras, de modo
    que la base poblacional no le corresponde.

    Referencia: Lind, Marchal y Wathen, cap. 8.
    """
    values = _metric_values("error_tipico", variable)
    formula = r"SE = \frac{s}{\sqrt{n}}"
    convention = "Base muestral (n − 1) siempre, sea cual sea el convenio activo. Lind, cap. 8."

    if not values:
        return not_computable(
            "error_tipico",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=NO_VALID_DATA,
            formula=formula,
            convention=convention,
        )

    n = len(values)
    if n < 2:
        return not_computable(
            "error_tipico",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=(
                f"requiere la desviación típica muestral, que exige n ≥ 2; se recibió n = {n}."
            ),
            formula=formula,
            convention=convention,
        )

    deviation, reason = _variable_dispersion(variable).std_dev(n - 1)
    if deviation is None:
        return not_computable(
            "error_tipico",
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason=reason,
            formula=formula,
            convention=convention,
        )
    result = deviation / math.sqrt(n)
    return build_result(
        "error_tipico",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=f"SE = {format_number(deviation)} / √{n} = {format_number(result)}",
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


# ─────────────────────────────── forma (Anexo A.7) ───────────────────────────────


@dataclass(frozen=True, slots=True)
class _Shape:
    """Media y sumas centrales de orden 2, 3 y 4 de los valores divididos por 2ᵉ.

    Con x̄ = ``scaled_mean · 2^exponent``, la suma de orden r es Σ(xᵢ − x̄)ʳ =
    ``sr · 2^(r·exponent)``, donde ``sr`` es el campo ``s2``, ``s3`` o ``s4``. Los coeficientes
    de forma no dependen de la escala de los datos, así que se obtienen de las sumas escaladas
    sin deshacer nada; solo la sustitución numérica, que enseña los momentos, deshace el escalado.
    """

    scaled_mean: float
    s2: float
    s3: float
    s4: float
    exponent: int

    def text(self, order: int, divisor: int = 1) -> str:
        """Σ(xᵢ − x̄)ʳ, o el momento mᵣ con ``divisor`` = n, quepa o no en doble precisión."""
        scaled = {2: self.s2, 3: self.s3, 4: self.s4}[order]
        return format_scaled(scaled / divisor, order * self.exponent)


def _shape(values: Sequence[float]) -> _Shape:
    """Sumas centrales de orden 2 a 4 con sumas exactas y corrección de la media (Anexo A.7).

    Los valores se dividen por la potencia de dos que deja el mayor en [0.5, 1): es exacto, no
    cambia los coeficientes y evita que la cuarta potencia de una desviación se desborde. Después
    se calculan x̄, las desviaciones dᵢ = xᵢ − x̄ y las sumas Sᵣ = Σdᵢʳ con ``math.fsum``. Como
    la media calculada se aparta δ de la exacta, las dᵢ son desviaciones respecto de otro punto,
    y las sumas centrales se recuperan con las identidades binomiales, que valen en aritmética
    exacta para cualquier punto de referencia:

    Σ(xᵢ − x̄)² = S₂ − S₁²/n
    Σ(xᵢ − x̄)³ = S₃ − 3S₁S₂/n + 2S₁³/n²
    Σ(xᵢ − x̄)⁴ = S₄ − 4S₁S₃/n + 6S₁²S₂/n² − 3S₁⁴/n³

    Con la media exacta, S₁ = 0 y no cambia nada. Es la corrección de la varianza del Anexo A.2
    llevada a los órdenes 3 y 4.
    """
    exponent = _binary_exponent(values)
    scaled = [math.ldexp(value, -exponent) for value in values]
    n = len(scaled)
    scaled_mean = math.fsum(scaled) / n
    deviations = [value - scaled_mean for value in scaled]
    squares = [deviation * deviation for deviation in deviations]
    s1 = math.fsum(deviations)
    s2 = math.fsum(squares)
    s3 = math.fsum(
        square * deviation for square, deviation in zip(squares, deviations, strict=True)
    )
    s4 = math.fsum(square * square for square in squares)
    return _Shape(
        scaled_mean=scaled_mean,
        # Por Cauchy-Schwarz no es negativa en aritmética exacta; en coma flotante podría quedar
        # en −1 ulp, como la suma de cuadrados de la varianza.
        s2=max(0.0, math.fsum((s2, -s1 * s1 / n))),
        s3=math.fsum((s3, -3 * s1 * s2 / n, 2 * s1**3 / n**2)),
        s4=math.fsum((s4, -4 * s1 * s3 / n, 6 * s1 * s1 * s2 / n**2, -3 * s1**4 / n**3)),
        exponent=exponent,
    )


_SHAPE_CONVENTION = (
    "Estimador sesgado: momentos centrales divididos entre n, sea cual sea la base de la varianza "
    "del convenio (Anexo A.7). Sumas exactas con corrección del error de redondeo de la media."
)

_SHAPE_NOT_COMPUTABLE = (
    "los valores válidos no varían (m₂ = 0) y el coeficiente exigiría dividir entre cero."
)


def _shape_or_reason(
    key: str, variable: Variable, formula: str, convention: str
) -> tuple[tuple[float, ...], _Shape] | Result:
    """Los valores y sus sumas centrales, o el «no calculable» de la medida de forma ``key``."""
    values = _metric_values(key, variable)
    reason = None
    if not values:
        reason = NO_VALID_DATA
    elif min(values) == max(values):
        # Sin comparar los valores, 0.1 repetido tres veces dejaría desviaciones de ruido de
        # redondeo, porque la media en coma flotante no es exactamente 0.1.
        reason = _SHAPE_NOT_COMPUTABLE
    else:
        shape = variable.derived("shape", lambda: _shape(values))
        if shape.s2 > 0:
            return values, shape
        reason = _SHAPE_NOT_COMPUTABLE  # pragma: no cover - con valores distintos, S₂ > 0
    return not_computable(
        key,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        reason=reason,
        formula=formula,
        convention=convention,
    )


_SUPERSCRIPTS = {3: "³", 4: "⁴"}


def _base(text: str) -> str:
    """Un número que se eleva a una potencia: «1.5 × 10⁴⁰⁰²» se leería 1.5 × (10⁴⁰⁰)², así que
    en notación científica va entre paréntesis, como la raíz de la desviación típica."""
    return f"({text})" if " × " in text else text


def _power_terms(values: Sequence[float], shape: _Shape, order: int) -> str:
    """Σ(xᵢ − x̄)ʳ con los valores reales, abreviada si son más de 20 (RF-EXP-03)."""
    mean_text = format_scaled(shape.scaled_mean, shape.exponent)
    power = _SUPERSCRIPTS[order]
    terms, abbreviated = enumerate_terms(
        values, lambda value: f"({format_number(value)} − {mean_text}){power}"
    )
    return with_abbreviation_note(
        f"Σ(xᵢ − x̄){power} = {terms} = {shape.text(order)}", abbreviated, len(values)
    )


def skewness(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Coeficiente de asimetría g₁ = m₃ / m₂^(3/2), con mᵣ = Σ(xᵢ − x̄)ʳ / n. Anexo A.7.

    Es el estimador sesgado, con los momentos divididos entre n, y no depende de la base de la
    varianza del convenio. No es calculable si los valores no varían (m₂ = 0). La explicación da
    como alternativa el estimador corregido por sesgo, G₁, el de Excel y SPSS: con los datos del
    Anexo B.1, −1.1737 frente a −1.0990, y es la causa de que las dos cifras no coincidan.

    Referencia: Lind, Marchal y Wathen, cap. 4, para el sesgo de una distribución; Joanes y Gill
    (1998), para el estimador g₁; NIST/SEMATECH, e-Handbook of Statistical Methods, 1.3.5.11.
    """
    formula = r"g_1 = \frac{m_3}{m_2^{3/2}},\quad m_r = \frac{1}{n}\sum_{i=1}^{n}(x_i - \bar{x})^r"
    outcome = _shape_or_reason("asimetria", variable, formula, _SHAPE_CONVENTION)
    if isinstance(outcome, Result):
        return outcome
    values, shape = outcome
    n = len(values)
    # g₁ = (S₃/n) / (S₂/n)^(3/2) = (S₃/S₂)·√(n/S₂): tres redondeos en lugar de cinco.
    result = shape.s3 / shape.s2 * math.sqrt(n / shape.s2)
    if n >= 3:
        adjusted = result * math.sqrt(n * (n - 1)) / (n - 2)
        alternative = (
            "Con el estimador corregido por sesgo, G₁ = g₁ √(n(n − 1)) / (n − 2), el que dan Excel "
            f"(COEFICIENTE.ASIMETRIA) y SPSS, valdría {format_number(adjusted)}."
        )
    else:
        alternative = (
            "El estimador corregido por sesgo, G₁ = g₁ √(n(n − 1)) / (n − 2), el que dan Excel "
            "(COEFICIENTE.ASIMETRIA) y SPSS, exige n ≥ 3."
        )
    m2, m3 = shape.text(2, n), shape.text(3, n)
    return build_result(
        "asimetria",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=_SHAPE_CONVENTION,
        substitution=(
            f"x̄ = {format_scaled(shape.scaled_mean, shape.exponent)} ; "
            f"Σ(xᵢ − x̄)² = {shape.text(2)} ; {_power_terms(values, shape, 3)} ; "
            f"m₂ = {shape.text(2)} / {n} = {m2} ; m₃ = {shape.text(3)} / {n} = {m3} ; "
            f"g₁ = m₃ / m₂^(3/2) = {m3} / {_base(m2)}^(3/2) = {format_number(result)}"
        ),
        alternative=alternative,
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


def kurtosis(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Coeficiente de curtosis g₂ = m₄ / m₂² − 3, el exceso de curtosis. Anexo A.7.

    Vale 0 en la distribución normal. Como la asimetría, es el estimador sesgado, con los
    momentos divididos entre n, y no depende de la base de la varianza del convenio. La
    explicación da como alternativa el estimador corregido por sesgo, G₂, el de Excel y SPSS.

    Referencia: Joanes y Gill (1998), para el estimador g₂; NIST/SEMATECH, e-Handbook of
    Statistical Methods, 1.3.5.11.
    """
    formula = (
        r"g_2 = \frac{m_4}{m_2^{2}} - 3,\quad m_r = \frac{1}{n}\sum_{i=1}^{n}(x_i - \bar{x})^r"
    )
    convention = f"Exceso de curtosis, que vale 0 en la distribución normal. {_SHAPE_CONVENTION}"
    outcome = _shape_or_reason("curtosis", variable, formula, convention)
    if isinstance(outcome, Result):
        return outcome
    values, shape = outcome
    n = len(values)
    # g₂ = (S₄/n) / (S₂/n)² − 3 = n·S₄ / S₂² − 3.
    result = n * shape.s4 / (shape.s2 * shape.s2) - 3
    if n >= 4:
        adjusted = ((n + 1) * result + 6) * (n - 1) / ((n - 2) * (n - 3))
        alternative = (
            "Con el estimador corregido por sesgo, G₂ = ((n + 1) g₂ + 6)(n − 1) / ((n − 2)(n − 3)), "
            f"el que dan Excel (CURTOSIS) y SPSS, valdría {format_number(adjusted)}."
        )
    else:
        alternative = (
            "El estimador corregido por sesgo, G₂ = ((n + 1) g₂ + 6)(n − 1) / ((n − 2)(n − 3)), "
            "el que dan Excel (CURTOSIS) y SPSS, exige n ≥ 4."
        )
    m2, m4 = shape.text(2, n), shape.text(4, n)
    return build_result(
        "curtosis",
        value=result,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=formula,
        convention=convention,
        substitution=(
            f"x̄ = {format_scaled(shape.scaled_mean, shape.exponent)} ; "
            f"Σ(xᵢ − x̄)² = {shape.text(2)} ; {_power_terms(values, shape, 4)} ; "
            f"m₂ = {shape.text(2)} / {n} = {m2} ; m₄ = {shape.text(4)} / {n} = {m4} ; "
            f"g₂ = m₄ / m₂² − 3 = {m4} / {_base(m2)}² − 3 = {format_number(result)}"
        ),
        alternative=alternative,
        warnings=size_warnings(n) + _outlier_warnings(variable, options),
    )


# ─────────────────────────────── registro de medidas ───────────────────────────────

MeasureFn = Callable[[Variable, CalcOptions], Result]

_REGISTRY: dict[str, MeasureFn] = {
    "n": count,
    "n_omitido": missing_count,
    "suma": total,
    "media": mean,
    "mediana": median,
    "moda": mode,
    "varianza": variance,
    "desv_tipica": std_dev,
    "rango": value_range,
    "cv": cv,
    "error_tipico": standard_error,
    "asimetria": skewness,
    "curtosis": kurtosis,
}
"""El registro de las funciones de este módulo. Solo se escribe aquí; el resto lee :data:`MEASURES`."""

MEASURES: Mapping[str, MeasureFn] = MappingProxyType(_REGISTRY)
"""Medidas de este módulo, indexadas por la clave que lleva el resultado.

Es de solo lectura. Una medida nueva añade aquí su función, que es parte de su registro en el
núcleo (RNF-MAN-06): véase :mod:`core.catalog`.
"""


def compute(key: str, variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> Result:
    """Calcula una medida por su clave.

    Raises:
        DomainError: si la clave no corresponde a ninguna medida descriptiva.
    """
    try:
        function = MEASURES[key]
    except KeyError:
        raise DomainError(
            f"{key!r} no es una medida descriptiva. Disponibles: {sorted(MEASURES)}."
        ) from None
    return function(variable, options)
