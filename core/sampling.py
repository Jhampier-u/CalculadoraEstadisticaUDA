"""Tamaño de muestra y cálculo inverso del margen de error.

Fórmulas en el Anexo A.6 de la ERS, conforme al capítulo 9 de Lind y a
Cochran (1977). No depende del resto del núcleo: funciona sin conjunto de
datos cargado (RF-MUE-09).

Cubre los cinco casos de la Tabla 19: proporción y media, con y sin población
finita, y el cálculo inverso del margen de error alcanzable.

**La puntuación z no sale de una tabla.** Se calcula con la normal tipificada
inversa (RF-MUE-03), mediante :class:`statistics.NormalDist`, de la biblioteca
estándar; las pruebas la contrastan con SciPy. La diferencia con el 1.96 de las
tablas impresas llega a la quinta cifra: con él, M-1 daría 384.160000 y no
384.145882. Es el error que tenía la Tabla 40 de la ERS hasta la v1.1, que se
detectó al escribir este módulo y corrigió la v1.2; los tamaños exigidos
coinciden con ambas z.

Todas las funciones reciben argumentos solo por nombre: en una llamada con el
margen de error y la proporción en posiciones intercambiables, confundirlos no
daría ningún error, solo un tamaño de muestra equivocado.

**Números muy grandes o muy pequeños (Tabla 31).** Un margen diminuto frente a
la desviación típica, o una población o una muestra de más de 10³⁰⁸ elementos,
desbordaban los cálculos intermedios. Cuando ocurre, las fórmulas se evalúan en
aritmética racional exacta, que da el mismo resultado sin límite de magnitud; si
el resultado final no cabe en doble precisión, se rechaza con ese motivo.
"""

from __future__ import annotations

import math
from decimal import Decimal, localcontext
from fractions import Fraction
from statistics import NormalDist

from core.catalog import measure_info
from core.explain import format_number
from core.models import (
    DomainError,
    EstimatedParameter,
    Explanation,
    MarginOfErrorCalculation,
    SampleSizeCalculation,
)

__all__ = [
    "DEFAULT_PROPORTION",
    "MAX_CONFIDENCE",
    "MIN_CONFIDENCE",
    "margin_of_error_for_mean",
    "margin_of_error_for_proportion",
    "sample_size_for_mean",
    "sample_size_for_proportion",
    "z_score",
]

MIN_CONFIDENCE = 0.50
"""Nivel de confianza mínimo admitido (RF-MUE-02)."""

MAX_CONFIDENCE = 0.999
"""Nivel de confianza máximo admitido (RF-MUE-02)."""

DEFAULT_PROPORTION = 0.5
"""Proporción que se usa sin estimación previa: maximiza n (RF-MUE-08)."""

CENSUS_SHARE = 0.5
"""Fracción de la población a partir de la cual conviene plantearse un censo (RF-MUE-07)."""

_STANDARD_NORMAL = NormalDist()

_NO_POPULATION = "Sin corrección por población finita: no se ha indicado el tamaño de la población."

_SAMPLE_SIZE_OUT_OF_RANGE = (
    "El tamaño de muestra resultante supera el mayor valor representable en doble "
    "precisión: el margen de error es demasiado pequeño para los demás parámetros."
)


# ─────────────────────────────── puntuación z ───────────────────────────────


def z_score(confidence: float) -> float:
    """Puntuación z para un nivel de confianza: Φ⁻¹(1 − α/2). Anexo A.6, RF-MUE-03.

    Raises:
        DomainError: si el nivel de confianza no está entre 0.50 y 0.999.

    Referencia: Lind, cap. 9.
    """
    if not MIN_CONFIDENCE <= confidence <= MAX_CONFIDENCE:
        raise DomainError(
            f"El nivel de confianza debe estar entre 0.50 y 0.999; se recibió {confidence}."
        )
    return _STANDARD_NORMAL.inv_cdf((1 + confidence) / 2)


# ─────────────────────────────── validación ───────────────────────────────


def _check_proportion_margin(margin_of_error: float) -> None:
    if not (math.isfinite(margin_of_error) and 0 < margin_of_error < 1):
        raise DomainError(
            "El margen de error de una proporción debe estar entre 0 y 1, sin incluirlos "
            f"(0.05 equivale a un 5 %); se recibió {margin_of_error}."
        )


def _check_mean_margin(margin_of_error: float) -> None:
    if not (math.isfinite(margin_of_error) and margin_of_error > 0):
        raise DomainError(
            "El margen de error de una media debe ser un número mayor que 0, en las "
            f"unidades de la variable; se recibió {margin_of_error}."
        )


def _resolve_proportion(proportion: float | None) -> tuple[float, bool]:
    """Devuelve la proporción que se usará y si se ha supuesto por falta de estimación."""
    if proportion is None:
        return DEFAULT_PROPORTION, True
    if not (math.isfinite(proportion) and 0 < proportion < 1):
        raise DomainError(
            f"La proporción estimada debe estar entre 0 y 1, sin incluirlos; se recibió {proportion}."
        )
    return proportion, False


def _check_std_dev(std_dev: float) -> None:
    if not (math.isfinite(std_dev) and std_dev > 0):
        raise DomainError(
            f"La desviación típica estimada debe ser un número mayor que 0; se recibió {std_dev}."
        )


def _check_population(population_size: int | None) -> None:
    if population_size is None:
        return
    if isinstance(population_size, bool) or not isinstance(population_size, int):
        raise DomainError(
            f"El tamaño de la población N debe ser un número entero; se recibió {population_size!r}."
        )
    if population_size < 2:
        raise DomainError(
            "El tamaño de la población N debe ser un entero mayor o igual que 2; se "
            f"recibió {population_size}."
        )


def _check_sample_size(sample_size: int, population_size: int | None) -> None:
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 1:
        raise DomainError(
            f"El tamaño de muestra debe ser un entero positivo; se recibió {sample_size!r}."
        )
    if population_size is not None and sample_size > population_size:
        raise DomainError(
            f"El tamaño de muestra, {sample_size}, no puede superar el de la población, "
            f"{population_size}."
        )


# ─────────────────────────────── piezas comunes ───────────────────────────────


def _exact_n0(exact: Fraction) -> float:
    """n₀ evaluado en aritmética exacta, cuando en doble precisión se desborda o se anula.

    Raises:
        DomainError: si n₀ no cabe en doble precisión (Tabla 31).
    """
    try:
        n0 = float(exact)
    except OverflowError:
        raise DomainError(_SAMPLE_SIZE_OUT_OF_RANGE) from None
    # Un n₀ positivo que se redondea a cero dejaría n = 0. El menor doble positivo
    # conserva n = ⌈n₀⌉ = 1, que es el valor exacto.
    return n0 if n0 > 0 else math.ulp(0.0)


def _square_root(n: int) -> float:
    """√n de un entero positivo, aunque n no quepa en doble precisión."""
    try:
        return math.sqrt(n)
    except OverflowError:
        with localcontext() as context:
            context.prec = 40
            return float(Decimal(n).sqrt())


def _fpc(population_size: int, n: int) -> float:
    """Factor de corrección de población finita, √[(N − n)/(N − 1)]. Anexo A.6."""
    return math.sqrt((population_size - n) / (population_size - 1))


def _z_substitution(confidence: float, z: float) -> str:
    return f"z = Φ⁻¹({format_number((1 + confidence) / 2)}) = {format_number(z)}"


def _z_convention(confidence: float) -> str:
    return (
        f"Nivel de confianza del {format_number(confidence * 100)} %, con z = Φ⁻¹(1 − α/2) "
        "calculada con la normal tipificada inversa, no leída de una tabla (RF-MUE-03)."
    )


def _assumed_proportion_note(assumed: bool) -> str:
    if not assumed:
        return ""
    return (
        " Sin estimación previa de la proporción se usa p = 0.5, que maximiza el tamaño "
        "de muestra: es la opción más conservadora (RF-MUE-08)."
    )


# ─────────────────────────────── tamaño de muestra ───────────────────────────────


def _sample_size_result(
    parameter: EstimatedParameter,
    *,
    confidence: float,
    z: float,
    margin_of_error: float,
    n0: float,
    n0_formula: str,
    n0_substitution: str,
    population_size: int | None,
    note: str,
    proportion: float | None = None,
    std_dev: float | None = None,
) -> SampleSizeCalculation:
    """Aplica la corrección, redondea y compone la explicación. Común a M-1 a M-4."""
    z_text = _z_substitution(confidence, z)
    if population_size is None:
        unrounded_n = n0
        n = math.ceil(unrounded_n)
        fpc = None
        formula = n0_formula
        substitution = f"{z_text} ; {n0_substitution} ⇒ n = ⌈{format_number(n0)}⌉ = {n}"
        correction = _NO_POPULATION
        alternative = None
        warnings: tuple[str, ...] = ()
    else:
        # La fórmula de Cochran supone n₀ ≥ 1. Con n₀ < 1 «corregir» aumentaría el
        # tamaño, cuando basta una observación en cualquier caso: se mantiene INV-10.
        try:
            corrected = n0 * population_size / (population_size + n0 - 1)
        except OverflowError:
            corrected = math.inf
        if not math.isfinite(corrected):
            # N no cabe en doble precisión, o n₀·N se desborda: aritmética exacta.
            exact_n0 = Fraction(n0)
            corrected = float(exact_n0 * population_size / (population_size + exact_n0 - 1))
        unrounded_n = min(n0, corrected)
        if unrounded_n > population_size:
            # En aritmética exacta n < N siempre. Con n₀ mucho mayor que N, el redondeo
            # puede dejarlo en N + ε, y FCP sería la raíz de un negativo.
            unrounded_n = float(population_size)
        n = math.ceil(unrounded_n)
        fpc = _fpc(population_size, n)
        formula = rf"{n0_formula};\quad n = \frac{{n_0\,N}}{{N + n_0 - 1}}"
        substitution = (
            f"{z_text} ; {n0_substitution} ; n = {format_number(n0)} × {population_size} / "
            f"({population_size} + {format_number(n0)} − 1) = {format_number(unrounded_n)} ⇒ "
            f"n = ⌈{format_number(unrounded_n)}⌉ = {n} ; FCP = √(({population_size} − {n}) / "
            f"({population_size} − 1)) = {format_number(fpc)}"
        )
        correction = (
            f"Corrección por población finita de Cochran aplicada, con N = {population_size} "
            "(RF-MUE-06)."
        )
        alternative = f"Sin la corrección por población finita harían falta {math.ceil(n0)}."
        warnings = (
            (
                f"El tamaño exigido, {n}, supera el 50 % de la población (N = "
                f"{population_size}): conviene plantearse un censo (RF-MUE-07).",
            )
            if n > Fraction(CENSUS_SHARE) * population_size
            else ()
        )

    info = measure_info("tamano_muestra")
    return SampleSizeCalculation(
        parameter=parameter,
        confidence=confidence,
        z=z,
        margin_of_error=margin_of_error,
        n0=n0,
        unrounded_n=unrounded_n,
        n=n,
        proportion=proportion,
        std_dev=std_dev,
        population_size=population_size,
        fpc=fpc,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=formula,
            convention=(
                f"{_z_convention(confidence)} Redondeo al entero superior (RF-MUE-05). "
                f"{correction}{note}"
            ),
            substitution=substitution,
            reference=info.reference,
            alternative=alternative,
        ),
        warnings=warnings,
    )


def sample_size_for_proportion(
    *,
    confidence: float,
    margin_of_error: float,
    proportion: float | None = None,
    population_size: int | None = None,
) -> SampleSizeCalculation:
    """Tamaño de muestra para estimar una proporción. Casos M-1 y M-2, Anexo A.6.

    Args:
        confidence: nivel de confianza, entre 0.50 y 0.999.
        margin_of_error: margen de error en tanto por uno: 0.05 es un 5 %.
        proportion: proporción estimada; sin ella se usa 0.5 (RF-MUE-08).
        population_size: tamaño de la población, si se conoce; activa la
            corrección por población finita (RF-MUE-06).

    Raises:
        DomainError: si algún parámetro cae fuera de su rango admisible.

    Referencia: Lind, fórmula 9-5; Cochran (1977) para la corrección.
    """
    z = z_score(confidence)
    _check_proportion_margin(margin_of_error)
    p, assumed = _resolve_proportion(proportion)
    _check_population(population_size)

    try:
        n0 = p * (1 - p) * (z / margin_of_error) ** 2
    except OverflowError:
        n0 = math.inf
    if not (math.isfinite(n0) and n0 > 0):
        n0 = _exact_n0(
            Fraction(p) * Fraction(1 - p) * (Fraction(z) / Fraction(margin_of_error)) ** 2
        )
    return _sample_size_result(
        EstimatedParameter.PROPORTION,
        confidence=confidence,
        z=z,
        margin_of_error=margin_of_error,
        n0=n0,
        n0_formula=r"n_0 = p\,(1 - p)\left(\frac{z}{E}\right)^2",
        n0_substitution=(
            f"n₀ = {format_number(p)} × {format_number(1 - p)} × ({format_number(z)} / "
            f"{format_number(margin_of_error)})² = {format_number(n0)}"
        ),
        population_size=population_size,
        note=_assumed_proportion_note(assumed),
        proportion=p,
    )


def sample_size_for_mean(
    *,
    confidence: float,
    margin_of_error: float,
    std_dev: float,
    population_size: int | None = None,
) -> SampleSizeCalculation:
    """Tamaño de muestra para estimar una media. Casos M-3 y M-4, Anexo A.6.

    Args:
        confidence: nivel de confianza, entre 0.50 y 0.999.
        margin_of_error: margen de error absoluto, en las unidades de la variable.
        std_dev: desviación típica estimada.
        population_size: tamaño de la población, si se conoce (RF-MUE-06).

    Raises:
        DomainError: si algún parámetro cae fuera de su rango admisible.

    Referencia: Lind, fórmula 9-4; Cochran (1977) para la corrección.
    """
    z = z_score(confidence)
    _check_mean_margin(margin_of_error)
    _check_std_dev(std_dev)
    _check_population(population_size)

    try:
        n0 = (z * std_dev / margin_of_error) ** 2
    except OverflowError:
        n0 = math.inf
    if not (math.isfinite(n0) and n0 > 0):
        n0 = _exact_n0((Fraction(z) * Fraction(std_dev) / Fraction(margin_of_error)) ** 2)
    return _sample_size_result(
        EstimatedParameter.MEAN,
        confidence=confidence,
        z=z,
        margin_of_error=margin_of_error,
        n0=n0,
        n0_formula=r"n_0 = \left(\frac{z\,s}{E}\right)^2",
        n0_substitution=(
            f"n₀ = ({format_number(z)} × {format_number(std_dev)} / "
            f"{format_number(margin_of_error)})² = {format_number(n0)}"
        ),
        population_size=population_size,
        note="",
        std_dev=std_dev,
    )


# ─────────────────────────────── cálculo inverso ───────────────────────────────

_MARGIN_OUT_OF_RANGE = (
    "El margen de error resultante no es representable en doble precisión con estos "
    "parámetros: supera el mayor valor representable o se redondearía a cero."
)


def _checked_margin(margin: float) -> float:
    if not math.isfinite(margin) or margin == 0.0:
        raise DomainError(_MARGIN_OUT_OF_RANGE)
    return margin


def _proportion_margin(z: float, p: float, sample_size: int) -> float:
    """z·√(p(1 − p)/n), también con n mayor que el mayor doble."""
    try:
        return _checked_margin(z * math.sqrt(p * (1 - p) / sample_size))
    except OverflowError:
        return _checked_margin(z * math.sqrt(p * (1 - p)) / _square_root(sample_size))


def _margin_result(
    parameter: EstimatedParameter,
    *,
    confidence: float,
    z: float,
    sample_size: int,
    infinite_margin: float,
    formula: str,
    margin_substitution: str,
    population_size: int | None,
    note: str,
    proportion: float | None = None,
    std_dev: float | None = None,
) -> MarginOfErrorCalculation:
    """Aplica el factor de corrección y compone la explicación. Común al caso M-5."""
    if population_size is None:
        fpc = None
        margin = infinite_margin
        substitution = f"{margin_substitution} = {format_number(margin)}"
        correction = _NO_POPULATION
    else:
        fpc = _fpc(population_size, sample_size)
        margin = infinite_margin * fpc
        formula = rf"{formula} \cdot \sqrt{{\frac{{N - n}}{{N - 1}}}}"
        substitution = (
            f"{margin_substitution} × √(({population_size} − {sample_size}) / "
            f"({population_size} − 1)) = {format_number(infinite_margin)} × "
            f"{format_number(fpc)} = {format_number(margin)}"
        )
        correction = (
            "Margen multiplicado por el factor de corrección de población finita, con "
            f"N = {population_size} (Anexo A.6)."
        )
    if parameter is EstimatedParameter.PROPORTION:
        substitution += f" ({format_number(margin * 100, 4)} %)"

    info = measure_info("margen_error")
    return MarginOfErrorCalculation(
        parameter=parameter,
        confidence=confidence,
        z=z,
        sample_size=sample_size,
        margin_of_error=margin,
        proportion=proportion,
        std_dev=std_dev,
        population_size=population_size,
        fpc=fpc,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=formula,
            convention=f"{_z_convention(confidence)} {correction}{note}",
            substitution=f"{_z_substitution(confidence, z)} ; {substitution}",
            reference=info.reference,
        ),
    )


def margin_of_error_for_proportion(
    *,
    confidence: float,
    sample_size: int,
    proportion: float | None = None,
    population_size: int | None = None,
) -> MarginOfErrorCalculation:
    """Margen de error alcanzable al estimar una proporción. Caso M-5, Anexo A.6.

    Raises:
        DomainError: si algún parámetro cae fuera de su rango admisible o la
            muestra supera a la población.

    Referencia: Lind, cap. 9; Cochran (1977).
    """
    z = z_score(confidence)
    p, assumed = _resolve_proportion(proportion)
    _check_population(population_size)
    _check_sample_size(sample_size, population_size)

    return _margin_result(
        EstimatedParameter.PROPORTION,
        confidence=confidence,
        z=z,
        sample_size=sample_size,
        infinite_margin=_proportion_margin(z, p, sample_size),
        formula=r"E = z\sqrt{\frac{p\,(1 - p)}{n}}",
        margin_substitution=(
            f"E = {format_number(z)} × √({format_number(p)} × {format_number(1 - p)} / "
            f"{sample_size})"
        ),
        population_size=population_size,
        note=_assumed_proportion_note(assumed),
        proportion=p,
    )


def margin_of_error_for_mean(
    *,
    confidence: float,
    sample_size: int,
    std_dev: float,
    population_size: int | None = None,
) -> MarginOfErrorCalculation:
    """Margen de error alcanzable al estimar una media. Caso M-5, Anexo A.6.

    Raises:
        DomainError: si algún parámetro cae fuera de su rango admisible o la
            muestra supera a la población.

    Referencia: Lind, cap. 9; Cochran (1977).
    """
    z = z_score(confidence)
    _check_std_dev(std_dev)
    _check_population(population_size)
    _check_sample_size(sample_size, population_size)

    return _margin_result(
        EstimatedParameter.MEAN,
        confidence=confidence,
        z=z,
        sample_size=sample_size,
        infinite_margin=_checked_margin(z * std_dev / _square_root(sample_size)),
        formula=r"E = \frac{z\,s}{\sqrt{n}}",
        margin_substitution=(f"E = {format_number(z)} × {format_number(std_dev)} / √{sample_size}"),
        population_size=population_size,
        note="",
        std_dev=std_dev,
    )
