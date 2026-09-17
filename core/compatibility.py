"""Matriz de compatibilidad entre escala de medida, medidas y gráficos (Tablas 16 y 18).

Fuente única de verdad de lo que admite cada escala. La consultan las funciones de
cálculo del núcleo, la interfaz de programación, la interfaz de usuario y las pruebas; no
debe duplicarse en ningún otro sitio (RF-CAL-03, RF-GRA-02).

Dos preguntas, dos funciones: qué medidas admite una escala (:func:`admitted_measures`) y
qué gráficos admite una escala (:func:`admitted_charts`). Lo que no se admite no se
calcula ni se dibuja: vuelve como un :class:`Rejection` que explica qué escala exige, qué
escala tiene la variable y por qué, y, cuando lo hay, qué puede hacer el usuario.

Qué recoge:

- **Tabla 16**: todas sus medidas, en su orden; desde el motor 1.1.0, también las de
  prioridad C, la asimetría y la curtosis (Anexo A.7).
- La **tabla de frecuencias**, que se pide en un análisis como una medida más y admite
  cualquier escala (RF-FRE-01).
- El **diagrama de caja** como elemento de un análisis, que admite lo que admita su fila
  de la Tabla 18.
- **Tabla 18**: los cinco gráficos con sus condiciones. Las barras y el pastel de una
  variable métrica exigen agruparla antes en intervalos, la caja ordinal lleva un aviso y
  el gráfico de líneas exige decir qué ordena su eje.

Una variable marcada como identificador queda fuera del análisis mientras no se desmarque
(RF-TIP-02): cualquier medida o gráfico se rechaza con ese motivo. Esa exclusión es del
análisis, no del cálculo, así que :func:`require_measure_scale`, la comprobación que usan
las funciones de cálculo, solo mira la escala.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from core.catalog import measure_info
from core.models import ChartType, DomainError, LineOrder, Scale, Variable

__all__ = [
    "CHART_RULES",
    "MEASURE_RULES",
    "PIE_CATEGORY_LIMIT",
    "Admission",
    "ChartRule",
    "MeasureRule",
    "Rejection",
    "RejectionKind",
    "Remedy",
    "admitted_charts",
    "admitted_measures",
    "chart_admission",
    "chart_warning",
    "check_chart",
    "check_measure",
    "check_order_variable",
    "measure_scales",
    "pie_warning",
    "require_measure_scale",
    "scale_name",
]


class Admission(StrEnum):
    """Qué admite un gráfico en una escala, con los términos de la Tabla 18."""

    ADMITTED = "admitted"
    """«Sí»."""

    GROUPED_ONLY = "grouped_only"
    """«Solo agrupada»: exige agrupar antes la variable en intervalos."""

    WITH_WARNING = "with_warning"
    """«Con aviso»: se genera, acompañado de un aviso que explica sus límites."""

    NOT_ADMITTED = "not_admitted"
    """«No»."""


class RejectionKind(StrEnum):
    """Por qué se rechaza una medida o un gráfico."""

    MEASURE_NOT_ADMITTED = "measure_not_admitted"
    CHART_NOT_ADMITTED = "chart_not_admitted"
    GROUPING_REQUIRED = "grouping_required"
    LINE_ORDER_REQUIRED = "line_order_required"
    LINE_ORDER_NOT_APPLICABLE = "line_order_not_applicable"
    ORDER_VARIABLE_WITHOUT_ORDER = "order_variable_without_order"
    IDENTIFIER_EXCLUDED = "identifier_excluded"


class Remedy(StrEnum):
    """Lo que el usuario puede hacer para obtener lo que ha pedido."""

    DECLARE_ORDINAL = "declare_ordinal"
    GROUP_INTO_INTERVALS = "group_into_intervals"
    CHOOSE_LINE_ORDER = "choose_line_order"
    UNMARK_IDENTIFIER = "unmark_identifier"


@dataclass(frozen=True, slots=True)
class Rejection:
    """Una medida o un gráfico que no procede, con su explicación. Nunca un número."""

    kind: RejectionKind
    subject: str
    """Clave de la medida (``media``) o tipo de gráfico (``histogram``)."""

    label: str
    """Nombre de lo rechazado, tal como lo ve el usuario."""

    variable_name: str
    reason: str
    """Explicación completa: qué exige, qué tiene la variable, por qué y qué hacer."""

    admitted_scales: tuple[Scale, ...]
    """Escalas en las que lo rechazado sí se admite."""

    remedy: Remedy | None = None


@dataclass(frozen=True, slots=True)
class MeasureRule:
    """Una fila de la Tabla 16: qué escalas admite una medida y por qué."""

    key: str
    scales: tuple[Scale, ...]
    subject: str
    """Cómo se nombra la medida dentro de una frase, con su artículo."""

    basis: str | None
    """Por qué las demás escalas no la admiten; ``None`` si la admiten todas."""


@dataclass(frozen=True, slots=True)
class ChartRule:
    """Una fila de la Tabla 18: qué admite un gráfico en cada escala y en qué condiciones."""

    chart: ChartType
    name: str
    subject: str
    admissions: Mapping[Scale, Admission]
    conditions: str
    """Columna «Condiciones y advertencias» de la Tabla 18."""

    basis: str | None = None
    """Por qué no lo admiten las escalas en las que la tabla dice «No»."""

    grouping: str | None = None
    """Por qué exige agrupar antes la variable, donde la tabla dice «Solo agrupada»."""

    warning: str | None = None
    """El aviso que acompaña al gráfico donde la tabla dice «Con aviso»."""


_SCALES: Final = (Scale.METRIC, Scale.ORDINAL, Scale.NOMINAL)
_SCALE_NAMES: Final = {Scale.METRIC: "métrica", Scale.ORDINAL: "ordinal", Scale.NOMINAL: "nominal"}

_A, _G, _W, _N = (
    Admission.ADMITTED,
    Admission.GROUPED_ONLY,
    Admission.WITH_WARNING,
    Admission.NOT_ADMITTED,
)

# ─────────────────────────────── Tabla 18 ───────────────────────────────


def _chart(
    chart: ChartType,
    name: str,
    subject: str,
    admissions: tuple[Admission, Admission, Admission],
    conditions: str,
    **explanations: str,
) -> ChartRule:
    return ChartRule(
        chart=chart,
        name=name,
        subject=subject,
        admissions=MappingProxyType(dict(zip(_SCALES, admissions, strict=True))),
        conditions=conditions,
        **explanations,
    )


_ORDERLESS = "y las categorías de una variable nominal no tienen orden."

CHART_RULES: Mapping[ChartType, ChartRule] = MappingProxyType(
    {
        rule.chart: rule
        for rule in (
            _chart(
                ChartType.HISTOGRAM,
                "Histograma",
                "el histograma",
                (_A, _N, _N),
                "Se construye sobre los intervalos de la tabla de frecuencias. Las barras "
                "se dibujan contiguas, sin separación.",
                basis="se dibuja sobre intervalos de valores numéricos, y las categorías no "
                "forman intervalos.",
            ),
            _chart(
                ChartType.BAR,
                "Gráfico de barras",
                "el gráfico de barras",
                (_G, _A, _A),
                "Barras separadas. Sobre una variable métrica exige agrupación previa en "
                "intervalos.",
                grouping="con una barra por cada valor distinto, la distribución no se aprecia.",
            ),
            _chart(
                ChartType.BOX,
                "Diagrama de caja",
                "el diagrama de caja",
                (_A, _W, _N),
                "Muestra mediana, cuartiles, vallados y valores atípicos. En variables "
                "ordinales, los cuartiles se obtienen por el método tipo 1 y la caja se "
                "dibuja sin vallados ni atípicos, con los bigotes en las categorías mínima y "
                "máxima, porque ambos exigen restar categorías; el aviso lo explica.",
                basis=f"se construye con los cuartiles, que ordenan las observaciones, {_ORDERLESS}",
                warning="Escala ordinal: la distancia entre categorías no es interpretable, así "
                "que la caja no tiene vallados ni valores atípicos y los bigotes llegan a las "
                "categorías extremas observadas (Tabla 18).",
            ),
            _chart(
                ChartType.LINE,
                "Gráfico de líneas",
                "el gráfico de líneas",
                (_A, _A, _N),
                "Exige un orden con significado: el índice de fila, una variable temporal o "
                "el orden declarado de categorías. El sistema debe pedir cuál usar.",
                basis=f"une las observaciones en un orden con significado, {_ORDERLESS}",
            ),
            _chart(
                ChartType.PIE,
                "Gráfico de pastel",
                "el gráfico de pastel",
                (_G, _A, _A),
                "Advertencia si hay más de 8 categorías, con opción de agrupar el resto en "
                "«Otros». No admite frecuencias negativas.",
                grouping="con un sector por cada valor distinto, el gráfico no se puede leer.",
            ),
        )
    }
)
"""Las cinco filas de la Tabla 18, en su orden."""


# ─────────────────────────────── Tabla 16 ───────────────────────────────

_ALL: Final = _SCALES
_METRIC_ORDINAL: Final = (Scale.METRIC, Scale.ORDINAL)
_METRIC: Final = (Scale.METRIC,)

_ORDERS = f"ordena las observaciones de menor a mayor, {_ORDERLESS}"
_SUBTRACTS = (
    "restar categorías no tiene sentido, porque la distancia entre dos de ellas no está definida."
)
_SUMS = "y las categorías no se pueden sumar."
_DISTANCES = "mide distancias a la media, y la distancia entre dos categorías no está definida."

_BOX = CHART_RULES[ChartType.BOX]

_MEASURE_RULES: dict[str, MeasureRule] = {
    rule.key: rule
    for rule in (
        MeasureRule("n", _ALL, "el recuento de casos válidos", None),
        MeasureRule("n_omitido", _ALL, "el recuento de casos omitidos", None),
        MeasureRule("suma", _METRIC, "la suma", f"suma los valores, {_SUMS}"),
        MeasureRule(
            "media",
            _METRIC,
            "la media aritmética",
            f"reparte la suma de los valores entre las observaciones, {_SUMS}",
        ),
        MeasureRule("mediana", _METRIC_ORDINAL, "la mediana", _ORDERS),
        MeasureRule("moda", _ALL, "la moda", None),
        MeasureRule("varianza", _METRIC, "la varianza", _DISTANCES),
        MeasureRule("desv_tipica", _METRIC, "la desviación típica", _DISTANCES),
        MeasureRule("minimo", _METRIC_ORDINAL, "el mínimo", _ORDERS),
        MeasureRule("maximo", _METRIC_ORDINAL, "el máximo", _ORDERS),
        MeasureRule("rango", _METRIC, "el rango", f"resta el mínimo del máximo, y {_SUBTRACTS}"),
        MeasureRule("q1", _METRIC_ORDINAL, "el primer cuartil", _ORDERS),
        MeasureRule("q2", _METRIC_ORDINAL, "el segundo cuartil", _ORDERS),
        MeasureRule("q3", _METRIC_ORDINAL, "el tercer cuartil", _ORDERS),
        MeasureRule(
            "ric",
            _METRIC,
            "el rango intercuartílico",
            f"resta el primer cuartil del tercero, y {_SUBTRACTS}",
        ),
        MeasureRule("percentil", _METRIC_ORDINAL, "el percentil", _ORDERS),
        MeasureRule(
            "cv",
            _METRIC,
            "el coeficiente de variación",
            "divide la desviación típica entre la media, y ninguna de las dos existe sin "
            "valores numéricos.",
        ),
        MeasureRule(
            "error_tipico",
            _METRIC,
            "el error típico de la media",
            "se obtiene de la desviación típica, que exige valores numéricos.",
        ),
        MeasureRule("asimetria", _METRIC, "el coeficiente de asimetría", _DISTANCES),
        MeasureRule("curtosis", _METRIC, "el coeficiente de curtosis", _DISTANCES),
        MeasureRule("tabla_frecuencias", _ALL, "la tabla de frecuencias", None),
        MeasureRule(
            "diagrama_caja",
            tuple(s for s in _SCALES if _BOX.admissions[s] is not Admission.NOT_ADMITTED),
            _BOX.subject,
            _BOX.basis,
        ),
    )
}
"""El registro de la matriz de medidas. Solo se escribe aquí; el resto lee :data:`MEASURE_RULES`."""

MEASURE_RULES: Mapping[str, MeasureRule] = MappingProxyType(_MEASURE_RULES)
"""Las medidas de la Tabla 16 y los dos elementos de un análisis que no son medidas.

Es de solo lectura. Una medida nueva añade aquí su fila, que es parte de su registro en el
núcleo (RNF-MAN-06): véase :mod:`core.catalog`.
"""


# ─────────────────────────────── consultas ───────────────────────────────


def scale_name(scale: Scale) -> str:
    """Nombre de la escala tal como lo lee el usuario: «métrica», «ordinal», «nominal»."""
    return _SCALE_NAMES[scale]


def _measure_rule(key: str) -> MeasureRule:
    try:
        return MEASURE_RULES[key]
    except KeyError:
        raise DomainError(
            f"{key!r} no es una medida que el motor calcule. Disponibles: {list(MEASURE_RULES)}."
        ) from None


def measure_scales(key: str) -> tuple[Scale, ...]:
    """Escalas que admite una medida (Tabla 16).

    Raises:
        DomainError: si la clave no es de ninguna medida del motor.
    """
    return _measure_rule(key).scales


def admitted_measures(scale: Scale) -> tuple[str, ...]:
    """Qué medidas admite una escala, en el orden de la Tabla 16."""
    return tuple(key for key, rule in MEASURE_RULES.items() if scale in rule.scales)


def chart_admission(chart: ChartType, scale: Scale) -> Admission:
    """Qué dice la Tabla 18 de un gráfico en una escala."""
    return CHART_RULES[chart].admissions[scale]


def admitted_charts(scale: Scale) -> tuple[tuple[ChartType, Admission], ...]:
    """Qué gráficos admite una escala, con la condición de cada uno (Tabla 18)."""
    return tuple(
        (chart, rule.admissions[scale])
        for chart, rule in CHART_RULES.items()
        if rule.admissions[scale] is not Admission.NOT_ADMITTED
    )


def chart_warning(chart: ChartType, scale: Scale) -> str | None:
    """El aviso con el que la Tabla 18 admite un gráfico en una escala, si lo lleva."""
    rule = CHART_RULES[chart]
    return rule.warning if rule.admissions[scale] is Admission.WITH_WARNING else None


PIE_CATEGORY_LIMIT: Final = 8
"""Sectores a partir de los cuales el gráfico de pastel advierte (Tabla 18)."""


def pie_warning(category_count: int) -> str | None:
    """El aviso de la Tabla 18 para un pastel de más de 8 sectores, o ``None``."""
    if category_count <= PIE_CATEGORY_LIMIT:
        return None
    return (
        f"El gráfico de pastel tiene {category_count} sectores, más de {PIE_CATEGORY_LIMIT}: "
        "los pequeños no se distinguen. Puede reunir las categorías menos frecuentes en "
        "«Otros» (Tabla 18)."
    )


# ─────────────────────────────── rechazos ───────────────────────────────


def _alternatives(scales: Sequence[Scale]) -> str:
    """«métrica», «métrica u ordinal»: la conjunción es «u» ante una palabra que empieza por o."""
    names = [_SCALE_NAMES[scale] for scale in scales]
    if len(names) == 1:
        return names[0]
    conjunction = "u" if names[-1].startswith("o") else "o"
    return f"{', '.join(names[:-1])} {conjunction} {names[-1]}"


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


_DECLARE_ORDINAL = "Si sus categorías siguen un orden natural, declárela ordinal."


def _not_admitted(
    kind: RejectionKind,
    subject_key: str,
    label: str,
    subject: str,
    basis: str | None,
    scales: tuple[Scale, ...],
    variable: Variable,
) -> Rejection:
    assert basis is not None, f"{subject_key} rechaza una escala sin explicar por qué"
    reason = (
        f"{_sentence(subject)} exige escala {_alternatives(scales)}, y «{variable.name}» es "
        f"{_SCALE_NAMES[variable.scale]}: {basis}"
    )
    remedy = None
    if variable.scale is Scale.NOMINAL and Scale.ORDINAL in scales:
        remedy = Remedy.DECLARE_ORDINAL
        reason = f"{reason} {_DECLARE_ORDINAL}"
    return Rejection(kind, subject_key, label, variable.name, reason, scales, remedy)


def _identifier_excluded(
    subject_key: str, label: str, scales: tuple[Scale, ...], variable: Variable
) -> Rejection:
    reason = (
        f"«{variable.name}» está marcada como identificador, así que queda fuera del análisis. "
        "Desmárquela para incluirla."
    )
    return Rejection(
        RejectionKind.IDENTIFIER_EXCLUDED,
        subject_key,
        label,
        variable.name,
        reason,
        scales,
        Remedy.UNMARK_IDENTIFIER,
    )


def _measure_scale_rejection(rule: MeasureRule, variable: Variable) -> Rejection | None:
    if variable.scale in rule.scales:
        return None
    return _not_admitted(
        RejectionKind.MEASURE_NOT_ADMITTED,
        rule.key,
        measure_info(rule.key).label,
        rule.subject,
        rule.basis,
        rule.scales,
        variable,
    )


def check_measure(key: str, variable: Variable) -> Rejection | None:
    """``None`` si la medida procede sobre la variable; si no, el rechazo explicado (RF-CAL-03).

    Raises:
        DomainError: si la clave no es de ninguna medida del motor.
    """
    rule = _measure_rule(key)
    if variable.identifier:
        return _identifier_excluded(key, measure_info(key).label, rule.scales, variable)
    return _measure_scale_rejection(rule, variable)


def require_measure_scale(key: str, variable: Variable) -> None:
    """Comprobación de escala de las funciones de cálculo, con el motivo de la matriz.

    Raises:
        DomainError: si la escala de la variable no admite la medida. Llamar a una
            función de cálculo con una escala que no la admite es un error de
            programación: la interfaz pregunta antes con :func:`check_measure`.
    """
    rejection = _measure_scale_rejection(_measure_rule(key), variable)
    if rejection is not None:
        raise DomainError(rejection.reason)


def check_chart(
    chart: ChartType,
    variable: Variable,
    *,
    grouped: bool = False,
    line_order: LineOrder | None = None,
) -> Rejection | None:
    """``None`` si el gráfico procede sobre la variable; si no, el rechazo explicado (RF-GRA-02).

    Args:
        chart: el gráfico pedido.
        variable: la variable que representaría.
        grouped: si la variable se agrupa antes en intervalos. Solo cuenta donde la
            Tabla 18 dice «Solo agrupada»; en una variable categórica no cambia nada.
        line_order: qué ordena el eje de un gráfico de líneas. Obligatorio en él.
    """
    rule = CHART_RULES[chart]
    scales = tuple(s for s in _SCALES if rule.admissions[s] is not Admission.NOT_ADMITTED)
    if variable.identifier:
        return _identifier_excluded(chart.value, rule.name, scales, variable)

    admission = rule.admissions[variable.scale]
    if admission is Admission.NOT_ADMITTED:
        return _not_admitted(
            RejectionKind.CHART_NOT_ADMITTED,
            chart.value,
            rule.name,
            rule.subject,
            rule.basis,
            scales,
            variable,
        )
    if admission is Admission.GROUPED_ONLY and not grouped:
        reason = (
            f"«{variable.name}» es {_SCALE_NAMES[variable.scale]}, y {rule.subject} de una "
            f"variable métrica exige agruparla antes en intervalos: {rule.grouping} Agrúpela en "
            "intervalos para generarlo."
        )
        return Rejection(
            RejectionKind.GROUPING_REQUIRED,
            chart.value,
            rule.name,
            variable.name,
            reason,
            scales,
            Remedy.GROUP_INTO_INTERVALS,
        )
    if chart is ChartType.LINE:
        if line_order is None:
            reason = (
                f"Para dibujar {rule.subject} de «{variable.name}» hay que indicar qué ordena el "
                "eje: el orden de las filas, otra variable, como una fecha, o, en una variable "
                "ordinal, el orden declarado de sus categorías."
            )
            return Rejection(
                RejectionKind.LINE_ORDER_REQUIRED,
                chart.value,
                rule.name,
                variable.name,
                reason,
                scales,
                Remedy.CHOOSE_LINE_ORDER,
            )
        if line_order is LineOrder.CATEGORY_ORDER and variable.scale is not Scale.ORDINAL:
            reason = (
                "El orden declarado de categorías solo existe en las variables ordinales, y "
                f"«{variable.name}» es {_SCALE_NAMES[variable.scale]}: ordene el eje por las "
                "filas o por otra variable."
            )
            return Rejection(
                RejectionKind.LINE_ORDER_NOT_APPLICABLE,
                chart.value,
                rule.name,
                variable.name,
                reason,
                (Scale.ORDINAL,),
                Remedy.CHOOSE_LINE_ORDER,
            )
    return None


def check_order_variable(variable: Variable) -> Rejection | None:
    """``None`` si la variable puede ordenar el eje de un gráfico de líneas; si no, el rechazo.

    La Tabla 18 exige al gráfico de líneas «un orden con significado», como el de una
    variable temporal. Una variable métrica u ordinal lo tiene; las categorías de una
    nominal, no.
    """
    if variable.scale is not Scale.NOMINAL:
        return None
    rule = CHART_RULES[ChartType.LINE]
    reason = (
        f"«{variable.name}» es nominal: sus categorías no tienen orden, así que no pueden "
        f"ordenar el eje de {rule.subject}. Ordénelo por las filas o por una variable "
        "métrica u ordinal, como una fecha."
    )
    return Rejection(
        RejectionKind.ORDER_VARIABLE_WITHOUT_ORDER,
        ChartType.LINE.value,
        rule.name,
        variable.name,
        reason,
        (Scale.METRIC, Scale.ORDINAL),
        Remedy.CHOOSE_LINE_ORDER,
    )
