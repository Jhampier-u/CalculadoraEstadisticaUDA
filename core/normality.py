"""Pruebas de normalidad: Anderson-Darling, Kolmogórov-Smirnov (Lilliefors) y Shapiro-Wilk.

Las pidió el solicitante en la reunión de avance del 30 de septiembre de 2026, como un tipo de
cálculo más: una prueba de inferencia que dice si unos datos muestrales se ajustan a una
distribución normal. Se hace por variable, no por grupos, y lo que importa es el valor p: si es
menor que 0.05 se rechaza la normalidad. Las fórmulas están en el Anexo A.8 de la ERS v1.8 y los
valores esperados, en el Anexo B.9.

Las tres comparten la hipótesis nula —los datos proceden de una normal— y la media y la desviación
típica muestral, con n − 1, que se calculan con la doble pasada corregida del Anexo A.2, las mismas
que da la tarjeta de descriptivos. Difieren en lo que miden:

* **Anderson-Darling** compara las distribuciones acumuladas pesando más las colas. El valor p
  sale del estadístico ajustado A*² con las fórmulas de D'Agostino y Stephens (1986), como en
  ``nortest::ad.test`` de R y en Minitab.
* **Kolmogórov-Smirnov** mide la mayor distancia entre las dos acumuladas. Como la media y la
  desviación se estiman de la propia muestra, el valor p de la prueba clásica, que las da por
  conocidas, sería demasiado alto; el correcto es el de Lilliefors (1967), con la aproximación de
  Dallal y Wilkinson (1986) y la de Stephens (1974) cuando pasa de 0.1, como ``nortest::lillie.test``.
* **Shapiro-Wilk** mide cuánto se parecen los datos ordenados a los esperables de una normal. Es
  el algoritmo AS R94 de Royston (1995), portado del ``swilk.c`` de R, que trabaja en doble
  precisión. SciPy calcula parte de él en precisión simple y discrepa de R en la décima cifra; por
  eso no se usa ``scipy.stats.shapiro``.

El acta recomienda Anderson-Darling con más de 30 datos, Kolmogórov-Smirnov con más de 50 y
Shapiro-Wilk con menos de 50. Se recomiendan, no se imponen: las tres se ofrecen siempre y el
resultado dice si es la recomendada para su n. Lo que sí se impide es lo que no tiene sentido
matemático: fuera de su dominio, la prueba no es calculable y dice por qué (RF-CAL-12).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, get_args

from scipy.special import log_ndtr, ndtr, ndtri

from core.catalog import measure_info
from core.compatibility import require_normality_scale
from core.descriptive import sample_mean_and_std_dev
from core.explain import format_number
from core.models import Explanation, Variable
from core.texts import text as _text
from core.version import ENGINE_VERSION

__all__ = [
    "NORMALITY_TESTS",
    "SIGNIFICANCE_LEVEL",
    "NormalityTest",
    "NormalityTestKey",
    "QQPlot",
    "normality_test",
    "qq_plot",
    "recommendation_ranges",
    "recommended_tests",
]

NormalityTestKey = Literal["anderson_darling", "kolmogorov_smirnov", "shapiro_wilk"]
NORMALITY_TESTS: Final[tuple[NormalityTestKey, ...]] = get_args(NormalityTestKey)
"""Las tres pruebas, en el orden en que las presenta el selector."""

SIGNIFICANCE_LEVEL: Final = 0.05
"""Nivel de significación α. El del acta: «si es < 0.05 no es normal»."""

_MINIMUM_N: Final[Mapping[NormalityTestKey, int]] = MappingProxyType(
    {"anderson_darling": 8, "kolmogorov_smirnov": 5, "shapiro_wilk": 3}
)
"""Menos datos de los que admiten las fórmulas del valor p (Anexo A.8)."""

_SHAPIRO_MAXIMUM_N: Final = 5000
"""Royston (1995) no garantiza el valor p del algoritmo AS R94 más allá."""

_RECOMMENDED: Final[Mapping[NormalityTestKey, Callable[[int], bool]]] = MappingProxyType(
    {
        "anderson_darling": lambda n: n > 30,
        "kolmogorov_smirnov": lambda n: n > 50,
        "shapiro_wilk": lambda n: n < 50,
    }
)
"""Cuándo recomienda cada prueba el acta de la reunión del 30 de septiembre de 2026."""


@dataclass(frozen=True, slots=True)
class NormalityTest:
    """El resultado de una prueba de normalidad sobre una variable, con todo lo que la audita.

    Es lo que muestra Minitab, que es lo que el solicitante enseñó en la reunión —n, media,
    desviación típica, estadístico y valor p—, más la conclusión con α = 0.05, si la prueba es la
    recomendada para ese n y la explicación, que como en toda medida es obligatoria (PR-2).
    """

    key: NormalityTestKey
    label: str
    statistic_symbol: str
    statistic: float | None
    p_value: float | None
    rejects_normality: bool | None
    """``True`` si p < α; ``None`` si la prueba no es calculable."""

    conclusion: str
    recommended: bool
    used_n: int
    missing_n: int
    mean: float | None
    std_dev: float | None
    explanation: Explanation
    warnings: tuple[str, ...] = ()
    not_computable_reason: str | None = None
    alpha: float = SIGNIFICANCE_LEVEL
    engine_version: str = ENGINE_VERSION
    adjusted_statistic: float | None = None
    """En Anderson-Darling, A*², del que sale el valor p. ``None`` en las otras dos."""


@dataclass(frozen=True, slots=True)
class QQPlot:
    """Los puntos del gráfico Q-Q normal y su recta de referencia.

    Los cuantiles teóricos son los de ``qqnorm`` de R: Φ⁻¹ de ``ppoints(n)``. La recta es la de la
    normal ajustada, y = x̄ + s·z, la línea roja del gráfico de probabilidad de Minitab: si los
    datos son normales, los puntos caen sobre ella.
    """

    theoretical: tuple[float, ...]
    observed: tuple[float, ...]
    intercept: float
    slope: float
    line_x: tuple[float, float]
    """Los extremos de la recta en el eje teórico: el menor y el mayor cuantil."""

    line_y: tuple[float, float]
    """x̄ + s·z en esos extremos: la pantalla dibuja la recta sin calcular nada."""

    explanation: Explanation
    used_n: int
    missing_n: int = 0


# ─────────────────────────────── las recomendaciones ───────────────────────────────


def recommended_tests(n: int) -> tuple[NormalityTestKey, ...]:
    """Las pruebas que el acta recomienda para n datos, en su orden. Siempre hay al menos una."""
    return tuple(key for key in NORMALITY_TESTS if _RECOMMENDED[key](n))


def recommendation_ranges() -> str:
    """Cuándo recomienda cada prueba el acta, en una frase: la misma que cierran sus advertencias."""
    return _text("normalidad", "rangos")


_TEXT_KEYS: Final[Mapping[NormalityTestKey, tuple[str, str, str]]] = MappingProxyType(
    {
        "anderson_darling": (
            "nombre_anderson_darling",
            "simbolo_anderson_darling",
            "criterio_anderson_darling",
        ),
        "kolmogorov_smirnov": (
            "nombre_kolmogorov_smirnov",
            "simbolo_kolmogorov_smirnov",
            "criterio_kolmogorov_smirnov",
        ),
        "shapiro_wilk": ("nombre_shapiro_wilk", "simbolo_shapiro_wilk", "criterio_shapiro_wilk"),
    }
)
"""Las claves de ``[normalidad]`` en ``core/es.toml`` de cada prueba: nombre, símbolo y criterio."""


def _short_name(key: NormalityTestKey) -> str:
    return _text("normalidad", _TEXT_KEYS[key][0])


def _symbol(key: NormalityTestKey) -> str:
    return _text("normalidad", _TEXT_KEYS[key][1])


def _recommendation_warning(key: NormalityTestKey, n: int) -> tuple[str, ...]:
    if _RECOMMENDED[key](n):
        return ()
    names = [_short_name(other) for other in recommended_tests(n)]
    listed = names[0] if len(names) == 1 else f" {_text('normalidad', 'y')} ".join(names)
    return (
        _text(
            "normalidad",
            "no_recomendada",
            n=n,
            recomendadas=listed,
            rangos=_text("normalidad", "rangos"),
        ),
    )


# ─────────────────────────────── Shapiro-Wilk: AS R94 ───────────────────────────────

_SW_G: Final = (-2.273, 0.459)
_SW_C1: Final = (0.0, 0.221157, -0.147981, -2.07119, 4.434685, -2.706056)
_SW_C2: Final = (0.0, 0.042981, -0.293762, -1.752461, 5.682633, -3.582633)
_SW_C3: Final = (0.544, -0.39978, 0.025054, -6.714e-4)
_SW_C4: Final = (1.3822, -0.77857, 0.062767, -0.0020322)
_SW_C5: Final = (-1.5861, -0.31082, -0.083751, 0.0038915)
_SW_C6: Final = (-0.4803, -0.082676, 0.0030302)
_SW_PI6: Final = 1.90985931710274
"""6/π, con las cifras de ``swilk.c``: el valor p exacto de n = 3 depende de ellas."""
_SW_STQR: Final = 1.04719755119660
"""asin(√(3/4)) = π/3, con las cifras de ``swilk.c``."""


def _poly(coefficients: Sequence[float], x: float) -> float:
    """El polinomio de ``swilk.c``, evaluado en su mismo orden, que fija sus redondeos."""
    result = coefficients[0]
    order = len(coefficients)
    if order > 1:
        partial = x * coefficients[order - 1]
        for j in range(order - 2, 0, -1):
            partial = (partial + coefficients[j]) * x
        result += partial
    return result


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def _shapiro_wilk(sorted_values: Sequence[float]) -> tuple[float, float]:
    """W y su valor p para 3 ≤ n ≤ 5000 valores ordenados con rango positivo.

    Es el ``swilk`` de R (Royston 1995, AS R94), con sus coeficientes y su orden de operaciones,
    incluido el reescalado previo de ``shapiro.test`` cuando el rango es menor que 1. El primer
    paso calcula los coeficientes aᵢ a partir de los cuantiles normales mᵢ = Φ⁻¹((i − 3/8)/(n + 1/4));
    W es el cuadrado de la correlación entre los datos y esos coeficientes; el valor p sale de una
    normal ajustada a ln(1 − W).

    Referencia: Royston, P. (1995), Remark AS R94, Applied Statistics 44(4), 547-551.
    """
    x = list(sorted_values)
    n = len(x)
    spread = x[-1] - x[0]
    if spread < 1.0:
        x = [value / spread for value in x]
    half = n // 2
    a = [0.0] * (half + 1)  # 1-based, como en el original
    size = float(n)
    if n == 3:
        a[1] = math.sqrt(0.5)
    else:
        shifted = size + 0.25
        summ2 = 0.0
        for i in range(1, half + 1):
            # mᵢ con su signo, negativo en la primera mitad: las fórmulas de a₁, a₂ y la
            # normalización cuentan con él (AS R94).
            quantile = float(ndtri((i - 0.375) / shifted))
            a[i] = quantile
            summ2 += quantile * quantile
        summ2 *= 2.0
        ssumm2 = math.sqrt(summ2)
        rsn = 1.0 / math.sqrt(size)
        a1 = _poly(_SW_C1, rsn) - a[1] / ssumm2
        if n > 5:
            first = 3
            a2 = -a[2] / ssumm2 + _poly(_SW_C2, rsn)
            factor = math.sqrt(
                (summ2 - 2.0 * (a[1] * a[1]) - 2.0 * (a[2] * a[2]))
                / (1.0 - 2.0 * (a1 * a1) - 2.0 * (a2 * a2))
            )
            a[2] = a2
        else:
            first = 2
            factor = math.sqrt((summ2 - 2.0 * (a[1] * a[1])) / (1.0 - 2.0 * (a1 * a1)))
        a[1] = a1
        for i in range(first, half + 1):
            a[i] /= -factor

    spread = x[-1] - x[0]
    sx = x[0] / spread
    sa = -a[1]
    i, j = 1, n - 1
    while i < n:
        sx += x[i] / spread
        i += 1
        if i != j:
            sa += _sign(i - j) * a[min(i, j)]
        j -= 1
    sa /= n
    sx /= n
    ssa = ssx = sax = 0.0
    for i in range(n):
        j = n - 1 - i
        asa = _sign(i - j) * a[1 + min(i, j)] - sa if i != j else -sa
        xsx = x[i] / spread - sx
        ssa += asa * asa
        ssx += xsx * xsx
        sax += asa * xsx

    # w1 = 1 − W, calculado así para no perder cifras con W muy cerca de 1.
    ssassx = math.sqrt(ssa * ssx)
    w1 = (ssassx - sax) * (ssassx + sax) / (ssa * ssx)
    w = 1.0 - w1

    if n == 3:
        p_value = _SW_PI6 * (math.asin(math.sqrt(w)) - _SW_STQR)
        return w, max(p_value, 0.0)
    y = math.log(w1)
    log_n = math.log(size)
    if n <= 11:
        gamma = _poly(_SW_G, size)
        if y >= gamma:
            return w, 1e-99
        y = -math.log(gamma - y)
        location = _poly(_SW_C3, size)
        scale = math.exp(_poly(_SW_C4, size))
    else:
        location = _poly(_SW_C5, log_n)
        scale = math.exp(_poly(_SW_C6, log_n))
    return w, float(ndtr(-(y - location) / scale))


# ─────────────────────────────── Anderson-Darling ───────────────────────────────


def _anderson_darling(z: Sequence[float]) -> tuple[float, float, float]:
    """A², A*² y el valor p, sobre los valores tipificados y ordenados.

    A² = −n − (1/n) Σ (2i − 1)[ln Φ(z₍ᵢ₎) + ln(1 − Φ(z₍ₙ₊₁₋ᵢ₎))], con los logaritmos de la cola
    calculados directamente (ln Φ(−z)) para no perder cifras en los extremos. El valor p sale de
    A*² = A²(1 + 0.75/n + 2.25/n²), por tramos.

    Referencia: D'Agostino, R. B. y Stephens, M. A. (1986), Goodness-of-Fit Techniques, tabla 4.9.
    """
    n = len(z)
    lower = [float(log_ndtr(value)) for value in z]
    upper = [float(log_ndtr(-value)) for value in z]
    terms = [(2 * (i + 1) - 1) * (lower[i] + upper[n - 1 - i]) for i in range(n)]
    statistic = -n - math.fsum(terms) / n
    adjusted = (1 + 0.75 / n + 2.25 / n**2) * statistic
    if adjusted < 0.2:
        p_value = 1 - math.exp(-13.436 + 101.14 * adjusted - 223.73 * adjusted**2)
    elif adjusted < 0.34:
        p_value = 1 - math.exp(-8.318 + 42.796 * adjusted - 59.938 * adjusted**2)
    elif adjusted < 0.6:
        p_value = math.exp(0.9177 - 4.279 * adjusted - 1.38 * adjusted**2)
    elif adjusted < 10:
        p_value = math.exp(1.2937 - 5.709 * adjusted + 0.0186 * adjusted**2)
    else:
        p_value = 3.7e-24
    return statistic, adjusted, p_value


# ─────────────────────────────── Kolmogórov-Smirnov (Lilliefors) ───────────────────────────────


def _lilliefors(z: Sequence[float]) -> tuple[float, float, float, float]:
    """D⁺, D⁻, D = max(D⁺, D⁻) y el valor p de Lilliefors, sobre los valores tipificados y ordenados.

    D⁺ = maxᵢ(i/n − Φ(z₍ᵢ₎)) y D⁻ = maxᵢ(Φ(z₍ᵢ₎) − (i − 1)/n). El valor p es la aproximación de
    Dallal y Wilkinson (1986), con n acotado a 100 y D reescalado por (n/100)^0.49 por encima; si
    pasa de 0.1, se sustituye por la de Stephens (1974) sobre el estadístico modificado.

    Referencias: Lilliefors, H. W. (1967), JASA 62, 399-402; Dallal, G. E. y Wilkinson, L. (1986),
    The American Statistician 40, 294-296; Stephens, M. A. (1974), JASA 69, 730-737.
    """
    n = len(z)
    cumulative = [float(ndtr(value)) for value in z]
    d_plus = max((i + 1) / n - cumulative[i] for i in range(n))
    d_minus = max(cumulative[i] - i / n for i in range(n))
    statistic = max(d_plus, d_minus)
    if n <= 100:
        scaled, bounded = statistic, n
    else:
        scaled, bounded = statistic * (n / 100) ** 0.49, 100
    p_value = math.exp(
        -7.01256 * scaled**2 * (bounded + 2.78019)
        + 2.99587 * scaled * math.sqrt(bounded + 2.78019)
        - 0.122119
        + 0.974598 / math.sqrt(bounded)
        + 1.67997 / bounded
    )
    if p_value > 0.1:
        modified = (math.sqrt(n) - 0.01 + 0.85 / math.sqrt(n)) * statistic
        if modified <= 0.302:
            p_value = 1.0
        elif modified <= 0.5:
            p_value = (
                2.76773
                - 19.828315 * modified
                + 80.709644 * modified**2
                - 138.55152 * modified**3
                + 81.218052 * modified**4
            )
        elif modified <= 0.9:
            p_value = (
                -4.901232
                + 40.662806 * modified
                - 97.490286 * modified**2
                + 94.029866 * modified**3
                - 32.355711 * modified**4
            )
        elif modified <= 1.31:
            p_value = (
                6.198765
                - 19.558097 * modified
                + 23.186922 * modified**2
                - 12.234627 * modified**3
                + 2.423045 * modified**4
            )
        else:
            p_value = 0.0
    return d_plus, d_minus, statistic, p_value


# ─────────────────────────────── la prueba ───────────────────────────────

_FORMULAS: Final[Mapping[NormalityTestKey, str]] = MappingProxyType(
    {
        "anderson_darling": (
            r"A^2 = -n - \frac{1}{n}\sum_{i=1}^{n}(2i-1)\left[\ln\Phi(z_{(i)})"
            r" + \ln\left(1-\Phi(z_{(n+1-i)})\right)\right],\quad z = \frac{x-\bar{x}}{s}"
        ),
        "kolmogorov_smirnov": (
            r"D = \max_{i}\left\{\frac{i}{n}-\Phi(z_{(i)}),\ \Phi(z_{(i)})-\frac{i-1}{n}\right\},"
            r"\quad z = \frac{x-\bar{x}}{s}"
        ),
        "shapiro_wilk": (
            r"W = \frac{\left(\sum_{i=1}^{n} a_i\,x_{(i)}\right)^2}{\sum_{i=1}^{n}(x_i-\bar{x})^2}"
        ),
    }
)


_QQ_FORMULA: Final = (
    r"z_{(i)} = \Phi^{-1}\left(\frac{i-a}{n+1-2a}\right),\quad a = \begin{cases}"
    r" 3/8 & n \le 10 \\ 1/2 & n > 10 \end{cases},\qquad y = \bar{x} + s\,z"
)


def _convention(key: NormalityTestKey) -> str:
    return _text("normalidad", _TEXT_KEYS[key][2], comun=_text("normalidad", "criterio_comun"))


def _not_computable(
    key: NormalityTestKey, variable: Variable, reason: str, n: int
) -> NormalityTest:
    info = measure_info(key)
    return NormalityTest(
        key=key,
        label=info.label,
        statistic_symbol=_symbol(key),
        statistic=None,
        p_value=None,
        rejects_normality=None,
        conclusion="",
        recommended=_RECOMMENDED[key](n),
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        mean=None,
        std_dev=None,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=_FORMULAS[key],
            convention=_convention(key),
            substitution=_text("explicacion", "sin_sustitucion", motivo=reason),
            reference=info.reference,
        ),
        not_computable_reason=reason,
    )


def _domain_reason(key: NormalityTestKey, n: int) -> str | None:
    minimum = _MINIMUM_N[key]
    if n < minimum:
        return _text(
            "normalidad", "fuera_de_dominio_minimo", prueba=_short_name(key), minimo=minimum, n=n
        )
    if key == "shapiro_wilk" and n > _SHAPIRO_MAXIMUM_N:
        return _text("normalidad", "fuera_de_dominio_maximo", maximo=_SHAPIRO_MAXIMUM_N, n=n)
    return None


def normality_test(variable: Variable, key: NormalityTestKey) -> NormalityTest:
    """La prueba de normalidad ``key`` sobre una variable métrica. Anexo A.8.

    Referencia: Shapiro y Wilk (1965) y Royston (1995), para Shapiro-Wilk; D'Agostino y Stephens
    (1986), para Anderson-Darling; Lilliefors (1967), Dallal y Wilkinson (1986) y Stephens (1974),
    para Kolmogórov-Smirnov.

    Raises:
        DomainError: si la variable no es métrica. La interfaz pregunta antes a la matriz de
            compatibilidad (:func:`core.compatibility.check_normality`).
    """
    require_normality_scale(key, variable)
    values = sorted(variable.numeric_values())
    n = len(values)
    reason = _domain_reason(key, n)
    if reason is not None:
        return _not_computable(key, variable, reason, n)
    moments = sample_mean_and_std_dev(variable)
    if moments is None:
        return _not_computable(key, variable, _text("normalidad", "no_representable"), n)
    mean_value, deviation = moments
    if deviation == 0.0 or values[-1] == values[0]:
        return _not_computable(key, variable, _text("normalidad", "sin_variacion"), n)

    info = measure_info(key)
    symbol = _symbol(key)
    adjusted: float | None = None
    header = f"n = {n} ; x̄ = {format_number(mean_value)} ; s = {format_number(deviation)}"
    if key == "shapiro_wilk":
        statistic, p_value = _shapiro_wilk(values)
        detail = f"{symbol} = {format_number(statistic)}"
    else:
        z = [(value - mean_value) / deviation for value in values]
        if key == "anderson_darling":
            statistic, adjusted, p_value = _anderson_darling(z)
            detail = (
                f"{symbol} = {format_number(statistic)} ; A*² = {format_number(statistic)} · "
                f"(1 + 0.75/{n} + 2.25/{n}²) = {format_number(adjusted)}"
            )
        else:
            d_plus, d_minus, statistic, p_value = _lilliefors(z)
            detail = (
                f"D⁺ = {format_number(d_plus)} ; D⁻ = {format_number(d_minus)} ; "
                f"{symbol} = max(D⁺, D⁻) = {format_number(statistic)}"
            )
    rejects = p_value < SIGNIFICANCE_LEVEL
    p_text = format_number(p_value)
    conclusion = _text(
        "normalidad", "conclusion_rechaza" if rejects else "conclusion_no_rechaza", p=p_text
    )
    return NormalityTest(
        key=key,
        label=info.label,
        statistic_symbol=symbol,
        statistic=statistic,
        p_value=p_value,
        rejects_normality=rejects,
        conclusion=conclusion,
        recommended=_RECOMMENDED[key](n),
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        mean=mean_value,
        std_dev=deviation,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=_FORMULAS[key],
            convention=_convention(key),
            substitution=f"{header} ; {detail} ; p = {p_text}",
            reference=info.reference,
        ),
        warnings=_recommendation_warning(key, n),
        adjusted_statistic=adjusted,
    )


# ─────────────────────────────── el gráfico Q-Q ───────────────────────────────


def qq_plot(variable: Variable) -> QQPlot | None:
    """Los puntos del gráfico Q-Q normal de una variable métrica; ``None`` sin variación.

    Los cuantiles teóricos son Φ⁻¹((i − a)/(n + 1 − 2a)), con a = 3/8 hasta n = 10 y a = 1/2 por
    encima: los ``ppoints`` de R, que es lo que dibuja ``qqnorm``.

    Referencia: Blom (1958); R Core Team, ``stats::ppoints``.
    """
    require_normality_scale("shapiro_wilk", variable)
    values = sorted(variable.numeric_values())
    n = len(values)
    moments = sample_mean_and_std_dev(variable)
    if n < 2 or moments is None or moments[1] == 0.0:
        return None
    mean_value, deviation = moments
    offset = 3 / 8 if n <= 10 else 1 / 2
    theoretical = tuple(float(ndtri((i - offset) / (n + 1 - 2 * offset))) for i in range(1, n + 1))
    line_x = (theoretical[0], theoretical[-1])
    a = "3/8" if n <= 10 else "1/2"
    substitution = (
        f"n = {n} ; a = {a} ; z₁ = Φ⁻¹((1 − {a}) / ({n} + 1 − 2·{a})) = "
        f"{format_number(theoretical[0])} ; z₍ₙ₎ = {format_number(theoretical[-1])} ; "
        f"y = x̄ + s·z = {format_number(mean_value)} + {format_number(deviation)}·z"
    )
    return QQPlot(
        theoretical=theoretical,
        observed=tuple(values),
        intercept=mean_value,
        slope=deviation,
        line_x=line_x,
        line_y=(mean_value + deviation * line_x[0], mean_value + deviation * line_x[1]),
        explanation=Explanation(
            definition=_text("normalidad", "qq_definicion"),
            formula_latex=_QQ_FORMULA,
            convention=_text("normalidad", "qq_criterio"),
            substitution=substitution,
            reference=_text("normalidad", "qq_referencia"),
        ),
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
    )
