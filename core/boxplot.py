"""Diagrama de caja: cuartiles, vallados, bigotes y valores atípicos.

Fórmulas en el Anexo A.5 de la ERS. El módulo existe para separar dos cosas que
se confunden con facilidad:

* El **vallado** es un umbral calculado, ``Q1 − k·RIC`` y ``Q3 + k·RIC``. No
  tiene por qué coincidir con ningún dato: con el conjunto del Anexo B vale
  44.75, y en esa variable no hay ninguna puntuación de 44.75.
* El **bigote** es un dato observado: el más extremo de los que quedan dentro
  del vallado. En el mismo conjunto vale 59.

Dibujar el bigote hasta el vallado es la equivocación más frecuente al
implementar este gráfico, y produce una caja que sugiere observaciones que no
existen. La Tabla 37 de la ERS distingue las dos columnas justamente para poder
detectarlo, y hay una prueba dedicada solo a comprobar que no coinciden.

Los cuartiles no se recalculan aquí: se piden a :func:`core.position.quartile`,
que aplica el método de cuantil activo. Si el diagrama tuviera su propio
cálculo, un cambio de convenio dejaría la caja describiendo algo distinto de lo
que muestra la tabla de resultados, y el usuario no tendría forma de saber cuál
de los dos números creer.

Una variable **ordinal** tiene su propia caja, :func:`ordinal_box_plot`, y su
propio tipo. No hay vallados ni atípicos, porque ambos exigen restar categorías.
Los cuartiles salen del tipo 1 y los bigotes llegan a las categorías mínima y
máxima observadas (Anexo A.5).
"""

from __future__ import annotations

import bisect
import math
from typing import cast

from core.catalog import measure_info
from core.compatibility import chart_warning, require_measure_scale
from core.explain import (
    NO_VALID_DATA,
    enumerate_values,
    format_category_order,
    format_cumulative,
    format_number,
    not_computable,
    size_warnings,
    with_abbreviation_note,
)
from core.models import (
    BoxPlot,
    CalcOptions,
    ChartType,
    DomainError,
    Explanation,
    OrdinalBoxPlot,
    Result,
    Scale,
    Variable,
)
from core.position import (
    maximum,
    minimum,
    ordinal_frequencies,
    ordinal_median,
    quantile_value,
    quartile,
    sorted_values,
)
from core.texts import text as _text

__all__ = ["box_plot", "not_computable_box", "ordinal_box_plot", "outlier_count"]

DEFAULT_OPTIONS = CalcOptions()

_FORMULA = (
    r"v_{\inf} = Q_1 - k \cdot RIC;\quad v_{\sup} = Q_3 + k \cdot RIC;\quad "
    r"b_{\inf} = \min\{x_i : x_i \ge v_{\inf}\};\quad "
    r"b_{\sup} = \max\{x_i : x_i \le v_{\sup}\}"
)

_DEFAULT_FACTOR = 1.5
"""Factor por defecto del criterio de Tukey (Tabla 17)."""

_WIDE_FACTOR = 3.0
"""Factor alternativo admitido por la Tabla 17."""


def _quartile_value(variable: Variable, k: int, options: CalcOptions) -> float:
    """Cuartil ``k`` tal y como lo devuelve el módulo de posición."""
    # Con valores válidos el cuartil siempre es un número: la ausencia de datos
    # se rechaza antes de llegar aquí.
    return cast(float, quartile(variable, k, options).value)


def _fences(q1: float, q3: float, factor: float) -> tuple[float, float]:
    """Vallados de Tukey a partir de los cuartiles y del factor vigente."""
    iqr = q3 - q1
    return q1 - factor * iqr, q3 + factor * iqr


def _split(
    values: tuple[float, ...], lower_fence: float | None, upper_fence: float | None
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Reparte los valores ordenados entre los que caen dentro y los atípicos."""
    if lower_fence is None or upper_fence is None:
        return values, ()
    inside = tuple(value for value in values if lower_fence <= value <= upper_fence)
    outliers = tuple(value for value in values if value < lower_fence or value > upper_fence)
    return inside, outliers


def outlier_count(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> int:
    """Cuántos valores de una variable señala como atípicos el criterio vigente. Anexo A.5.

    Son exactamente los que dibuja :func:`box_plot`: los que quedan fuera de los vallados
    Q1 − k·RIC y Q3 + k·RIC, con los cuartiles del método de cuantil del convenio. Con la detección
    desactivada no hay ninguno, y tampoco en una variable ordinal, cuya caja no tiene vallados. Si
    un vallado no cabe en doble precisión, el exacto queda más allá de cualquier dato y de ese lado
    no hay atípicos. Lo usan las advertencias de las medidas sensibles a los valores extremos
    (RF-CAL-10), así que no levanta excepciones: sin datos, cero.

    Referencia: Tukey (1977), criterio de los vallados; Lind, Marchal y Wathen, cap. 4.
    """
    factor = options.outlier_factor
    if factor is None or variable.scale is not Scale.METRIC:
        return 0
    values = sorted_values(variable)
    if not values:
        return 0

    def count() -> int:
        q1 = quantile_value(values, 0.25, options.quantile_type)
        q3 = quantile_value(values, 0.75, options.quantile_type)
        lower_fence, upper_fence = _fences(q1, q3, factor)
        below = bisect.bisect_left(values, lower_fence)
        above = len(values) - bisect.bisect_right(values, upper_fence)
        return below + above

    return variable.derived(f"outliers:{int(options.quantile_type)}:{factor!r}", count)


def _outlier_warning(outliers: tuple[float, ...]) -> tuple[str, ...]:
    """Aviso de RF-CAL-10. Los atípicos se señalan; no se excluyen de nada."""
    if not outliers:
        return ()
    listed, abbreviated = enumerate_values(outliers, separator=", ")
    key = "aviso_atipico" if len(outliers) == 1 else "aviso_atipicos"
    text = _text("caja", key, n=len(outliers), valores=listed)
    return (with_abbreviation_note(text, abbreviated, len(outliers)),)


def _convention(options: CalcOptions) -> str:
    """Convenio vigente, con el detalle que distingue vallado de bigote."""
    method = _text("caja", "metodo_de_los_cuartiles", tipo=int(options.quantile_type))
    if options.outlier_factor is None:
        return _text("caja", "convenio_sin_atipicos", metodo=method)
    return _text(
        "caja",
        "convenio_tukey",
        factor=format_number(options.outlier_factor),
        metodo=method,
    )


def _substitution(
    *,
    q1: float,
    q3: float,
    factor: float | None,
    lower_fence: float | None,
    upper_fence: float | None,
    lower_whisker: float,
    upper_whisker: float,
    outliers: tuple[float, ...],
) -> str:
    """Sustitución numérica que permite rehacer los vallados a mano (RF-EXP-02)."""
    iqr = q3 - q1
    head = (
        f"Q1 = {format_number(q1)}, Q3 = {format_number(q3)} ⇒ "
        f"RIC = {format_number(q3)} − {format_number(q1)} = {format_number(iqr)}"
    )
    if factor is None or lower_fence is None or upper_fence is None:
        return _text(
            "caja",
            "sustitucion_sin_vallados",
            cuartiles=head,
            inferior=format_number(lower_whisker),
            superior=format_number(upper_whisker),
        )
    listed, abbreviated = enumerate_values(outliers, separator=", ")
    tail = (
        _text("caja", "ninguno_queda_fuera")
        if not outliers
        else _text(
            "caja",
            "quedan_fuera",
            valores=with_abbreviation_note(listed, abbreviated, len(outliers)),
        )
    )
    return _text(
        "caja",
        "sustitucion_con_vallados",
        cuartiles=head,
        q1=format_number(q1),
        q3=format_number(q3),
        factor=format_number(factor),
        ric=format_number(iqr),
        vallado_inferior=format_number(lower_fence),
        vallado_superior=format_number(upper_fence),
        bigote_inferior=format_number(lower_whisker),
        bigote_superior=format_number(upper_whisker),
        atipicos=tail,
    )


def _alternative(values: tuple[float, ...], q1: float, q3: float, factor: float | None) -> str:
    """Qué habría salido con el otro criterio de la Tabla 17."""
    other = _DEFAULT_FACTOR if factor is None or factor != _DEFAULT_FACTOR else _WIDE_FACTOR
    lower_fence, upper_fence = _fences(q1, q3, other)
    if not (math.isfinite(lower_fence) and math.isfinite(upper_fence)):
        return _text("caja", "alternativa_sin_doble_precision", factor=format_number(other))
    _, outliers = _split(values, lower_fence, upper_fence)
    if not outliers:
        outcome = _text("caja", "habria_ningun_atipico")
    elif len(outliers) == 1:
        outcome = _text("caja", "habria_un_atipico")
    else:
        outcome = _text("caja", "habria_atipicos", n=len(outliers))
    return _text(
        "caja",
        "alternativa",
        factor=format_number(other),
        inferior=format_number(lower_fence),
        superior=format_number(upper_fence),
        atipicos=outcome,
    )


def box_plot(variable: Variable, options: CalcOptions = DEFAULT_OPTIONS) -> BoxPlot:
    """Elementos del diagrama de caja de una variable métrica. Anexo A.5.

    Args:
        variable: variable de escala métrica sobre la que se dibuja la caja.
        options: convenios vigentes. De ellos dependen tanto el método de
            cuantil con el que salen los cuartiles como el factor de los
            vallados, que puede ser ``None`` para no señalar atípicos.

    Raises:
        DomainError: si la escala no admite el gráfico o si no hay ningún valor
            válido sobre el que dibujarlo. Las variables ordinales tienen su
            propia caja, :func:`ordinal_box_plot`.

    Referencia: Lind, Marchal y Wathen, cap. 4; criterio de Tukey.
    """
    if variable.scale is Scale.ORDINAL:
        raise DomainError(_text("caja", "caja_de_una_ordinal", nombre=variable.name))
    require_measure_scale("diagrama_caja", variable)
    values = sorted_values(variable)
    if not values:
        raise DomainError(_text("caja", "sin_valores_validos", nombre=variable.name))

    q1 = _quartile_value(variable, 1, options)
    median = _quartile_value(variable, 2, options)
    q3 = _quartile_value(variable, 3, options)

    factor = options.outlier_factor
    lower_fence, upper_fence = (None, None) if factor is None else _fences(q1, q3, factor)
    representable = (q3 - q1, *(f for f in (lower_fence, upper_fence) if f is not None))
    if not all(math.isfinite(element) for element in representable):
        raise DomainError(_text("caja", "caja_sin_doble_precision", nombre=variable.name))
    inside, outliers = _split(values, lower_fence, upper_fence)
    warnings = size_warnings(len(values)) + _outlier_warning(outliers)

    if inside:
        lower_whisker, upper_whisker = inside[0], inside[-1]
    else:
        # Solo ocurre con factores por debajo de 0.5 sobre muestras muy
        # pequeñas: no queda ninguna observación dentro y no hay bigote que
        # dibujar, así que se reducen a la caja.
        lower_whisker, upper_whisker = q1, q3
        warnings += (
            _text("caja", "aviso_bigotes_en_la_caja", factor=format_number(cast(float, factor))),
        )

    info = measure_info("diagrama_caja")
    return BoxPlot(
        variable_name=variable.name,
        q1=q1,
        median=median,
        q3=q3,
        iqr=q3 - q1,
        lower_fence=lower_fence,
        upper_fence=upper_fence,
        lower_whisker=lower_whisker,
        upper_whisker=upper_whisker,
        outliers=outliers,
        outlier_factor=factor,
        valid_n=variable.valid_n,
        missing_n=variable.missing_n,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=_FORMULA,
            convention=_convention(options),
            substitution=_substitution(
                q1=q1,
                q3=q3,
                factor=factor,
                lower_fence=lower_fence,
                upper_fence=upper_fence,
                lower_whisker=lower_whisker,
                upper_whisker=upper_whisker,
                outliers=outliers,
            ),
            reference=info.reference,
            alternative=_alternative(values, q1, q3, factor),
        ),
        warnings=warnings,
    )


# ─────────────────────────────── escala ordinal ───────────────────────────────

_FORMULA_ORDINAL = (
    r"Q_k = \min\{\, c_i : H_i \ge k/4 \,\};\quad "
    r"b_{\inf} = c_{\min\{\, i \,:\, f_i > 0 \,\}};\quad "
    r"b_{\sup} = c_{\max\{\, i \,:\, f_i > 0 \,\}}"
)


def _ordinal_convention(categories: tuple[str, ...]) -> str:
    return _text("caja", "convenio_ordinal", orden=format_category_order(categories))


def _category(result: Result) -> str:
    """Categoría que devuelve una medida ordinal."""
    # Con valores válidos siempre es una categoría: la ausencia de datos se
    # rechaza antes de llegar aquí.
    return cast(str, result.value)


def ordinal_box_plot(variable: Variable) -> OrdinalBoxPlot:
    """Elementos del diagrama de caja de una variable ordinal. Anexo A.5 y Tabla 18.

    La caja no tiene ruta de cálculo propia: los cuartiles salen de
    :func:`core.position.quartile` y :func:`core.position.ordinal_median`, que
    aplican el tipo 1, y los bigotes de :func:`core.position.minimum` y
    :func:`core.position.maximum`. La mediana se pide como tal, y no como segundo
    cuartil, para que sus avisos la nombren como se la llama en una caja.

    Raises:
        DomainError: si la variable no es ordinal o no tiene ningún valor válido.

    Referencia: Lind, Marchal y Wathen, cap. 4; Hyndman y Fan (1996), tipo 1.
    """
    if variable.scale is Scale.METRIC:
        raise DomainError(_text("caja", "caja_de_una_no_ordinal", nombre=variable.name))
    require_measure_scale("diagrama_caja", variable)
    if variable.valid_n == 0:
        raise DomainError(_text("caja", "sin_valores_validos", nombre=variable.name))

    quartiles = [
        quartile(variable, 1, DEFAULT_OPTIONS),
        ordinal_median(variable),
        quartile(variable, 3, DEFAULT_OPTIONS),
    ]
    q1, median, q3 = (_category(result) for result in quartiles)
    lowest, highest = _category(minimum(variable)), _category(maximum(variable))
    categories = variable.category_order()
    listing, abbreviated = format_cumulative(ordinal_frequencies(variable), variable.valid_n)
    # Cada cuartil trae su aviso de límite, y los tres el de muestra pequeña, que
    # basta con dar una vez.
    # La Tabla 18 admite la caja ordinal con un aviso, y es la matriz quien lo da.
    ordinal_warning = chart_warning(ChartType.BOX, Scale.ORDINAL)
    assert ordinal_warning is not None
    warnings = (
        ordinal_warning,
        *dict.fromkeys(warning for result in quartiles for warning in result.warnings),
    )

    info = measure_info("diagrama_caja_ordinal")
    return OrdinalBoxPlot(
        variable_name=variable.name,
        categories=categories,
        q1=q1,
        median=median,
        q3=q3,
        lower_whisker=lowest,
        upper_whisker=highest,
        valid_n=variable.valid_n,
        missing_n=variable.missing_n,
        explanation=Explanation(
            definition=info.definition,
            formula_latex=_FORMULA_ORDINAL,
            convention=_ordinal_convention(categories),
            substitution=_text(
                "caja",
                "sustitucion_ordinal",
                acumuladas=with_abbreviation_note(listing, abbreviated, len(categories)),
                q1=q1,
                mediana=median,
                q3=q3,
                inferior=lowest,
                superior=highest,
            ),
            reference=info.reference,
        ),
        warnings=warnings,
    )


def not_computable_box(
    variable: Variable, options: CalcOptions = DEFAULT_OPTIONS, *, reason: str = NO_VALID_DATA
) -> Result:
    """La caja que no se puede dibujar: «no calculable», con su motivo (RF-CAL-12).

    :func:`box_plot` y :func:`ordinal_box_plot` no tienen caja que devolver sin datos, ni
    cuando sus elementos no caben en doble precisión; un análisis que la pide recibe esto
    en su lugar, con la explicación de la caja de su escala.

    Raises:
        DomainError: si la escala no admite diagrama de caja.
    """
    require_measure_scale("diagrama_caja", variable)
    if variable.scale is Scale.ORDINAL:
        return not_computable(
            "diagrama_caja_ordinal",
            used_n=0,
            missing_n=variable.missing_n,
            reason=reason,
            formula=_FORMULA_ORDINAL,
            convention=_ordinal_convention(variable.category_order()),
        )
    return not_computable(
        "diagrama_caja",
        used_n=0,
        missing_n=variable.missing_n,
        reason=reason,
        formula=_FORMULA,
        convention=_convention(options),
    )
