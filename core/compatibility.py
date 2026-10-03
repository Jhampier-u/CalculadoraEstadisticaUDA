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
from core.texts import section as _section
from core.texts import text as _text

__all__ = [
    "CHART_RULES",
    "MEASURE_RULES",
    "NORMALITY_RULES",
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
    "check_normality",
    "check_order_variable",
    "measure_scales",
    "pie_warning",
    "require_measure_scale",
    "require_normality_scale",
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
_SCALE_NAMES: Final = {
    Scale.METRIC: _text("compatibilidad", "escala_metrica"),
    Scale.ORDINAL: _text("compatibilidad", "escala_ordinal"),
    Scale.NOMINAL: _text("compatibilidad", "escala_nominal"),
}

_A, _G, _W, _N = (
    Admission.ADMITTED,
    Admission.GROUPED_ONLY,
    Admission.WITH_WARNING,
    Admission.NOT_ADMITTED,
)

# Por qué una escala no admite una medida o un gráfico: los fundamentos que comparten varias filas.
# Sus textos, como los de cada fila, están en la sección [compatibilidad] de core/es.toml.
_ORDERLESS: Final = _text("compatibilidad", "sin_orden")
_ORDERS: Final = _text("compatibilidad", "ordena", sin_orden=_ORDERLESS)
_SUBTRACTS: Final = _text("compatibilidad", "resta")
_SUMS: Final = _text("compatibilidad", "suma")
_DISTANCES: Final = _text("compatibilidad", "distancias")
_NORMAL: Final = _text("compatibilidad", "normal")

_SHARED_BASES: Final = MappingProxyType(
    {
        "sin_orden": _ORDERLESS,
        "ordena": _ORDERS,
        "resta": _SUBTRACTS,
        "suma": _SUMS,
        "distancias": _DISTANCES,
        "normal": _NORMAL,
    }
)
"""Los fundamentos compartidos, por el nombre con el que los citan las filas."""

# ─────────────────────────────── Tabla 18 ───────────────────────────────


def _chart(
    chart: ChartType, texts_key: str, admissions: tuple[Admission, Admission, Admission]
) -> ChartRule:
    """Una fila de la Tabla 18, con sus textos de ``[compatibilidad.graficos]``."""
    texts = _section("compatibilidad")["graficos"][texts_key]
    explanations = {
        field: texts[name].format(**_SHARED_BASES)
        for field, name in (
            ("basis", "fundamento"),
            ("grouping", "agrupacion"),
            ("warning", "aviso"),
        )
        if name in texts
    }
    return ChartRule(
        chart=chart,
        name=texts["nombre"],
        subject=texts["sujeto"],
        admissions=MappingProxyType(dict(zip(_SCALES, admissions, strict=True))),
        conditions=texts["condiciones"],
        **explanations,
    )


CHART_RULES: Mapping[ChartType, ChartRule] = MappingProxyType(
    {
        rule.chart: rule
        for rule in (
            _chart(ChartType.HISTOGRAM, "histograma", (_A, _N, _N)),
            _chart(ChartType.BAR, "barras", (_G, _A, _A)),
            _chart(ChartType.BOX, "caja", (_A, _W, _N)),
            _chart(ChartType.LINE, "lineas", (_A, _A, _N)),
            _chart(ChartType.PIE, "pastel", (_G, _A, _A)),
        )
    }
)
"""Las cinco filas de la Tabla 18, en su orden."""


# ─────────────────────────────── Tabla 16 ───────────────────────────────

_ALL: Final = _SCALES
_METRIC_ORDINAL: Final = (Scale.METRIC, Scale.ORDINAL)
_METRIC: Final = (Scale.METRIC,)

_BOX = CHART_RULES[ChartType.BOX]


def _measure(key: str, scales: tuple[Scale, ...]) -> MeasureRule:
    """Una fila de la Tabla 16, con sus textos de ``[compatibilidad.medidas]``."""
    texts = _section("compatibilidad")["medidas"][key]
    basis = texts.get("fundamento")
    subject = texts["sujeto"]
    return MeasureRule(
        key, scales, subject, None if basis is None else basis.format(**_SHARED_BASES)
    )


_MEASURE_RULES: dict[str, MeasureRule] = {
    rule.key: rule
    for rule in (
        _measure("n", _ALL),
        _measure("n_omitido", _ALL),
        _measure("suma", _METRIC),
        _measure("media", _METRIC),
        _measure("mediana", _METRIC_ORDINAL),
        _measure("moda", _ALL),
        _measure("varianza", _METRIC),
        _measure("desv_tipica", _METRIC),
        _measure("minimo", _METRIC_ORDINAL),
        _measure("maximo", _METRIC_ORDINAL),
        _measure("rango", _METRIC),
        _measure("q1", _METRIC_ORDINAL),
        _measure("q2", _METRIC_ORDINAL),
        _measure("q3", _METRIC_ORDINAL),
        _measure("ric", _METRIC),
        _measure("percentil", _METRIC_ORDINAL),
        _measure("cv", _METRIC),
        _measure("error_tipico", _METRIC),
        _measure("asimetria", _METRIC),
        _measure("curtosis", _METRIC),
        _measure("tabla_frecuencias", _ALL),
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

_NORMALITY_RULES: dict[str, MeasureRule] = {
    rule.key: rule
    for rule in (
        _measure("anderson_darling", _METRIC),
        _measure("kolmogorov_smirnov", _METRIC),
        _measure("shapiro_wilk", _METRIC),
    )
}
"""El registro de las pruebas de normalidad (Anexo A.8 de la ERS v1.8). Solo se escribe aquí."""

NORMALITY_RULES: Mapping[str, MeasureRule] = MappingProxyType(_NORMALITY_RULES)
"""Qué escalas admite cada prueba de normalidad: solo la métrica.

Es una tabla aparte de :data:`MEASURE_RULES` para que ningún análisis descriptivo pueda pedir una
prueba como si fuera una medida: tienen su propio tipo de cálculo y su propio resultado.
"""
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
            _text(
                "compatibilidad", "medida_desconocida", clave=key, disponibles=list(MEASURE_RULES)
            )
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
    return _text(
        "compatibilidad", "aviso_pastel", sectores=category_count, limite=PIE_CATEGORY_LIMIT
    )


# ─────────────────────────────── rechazos ───────────────────────────────


def _alternatives(scales: Sequence[Scale]) -> str:
    """«métrica», «métrica u ordinal»: la conjunción es «u» ante una palabra que empieza por o."""
    names = [_SCALE_NAMES[scale] for scale in scales]
    if len(names) == 1:
        return names[0]
    conjunction = "conjuncion_ante_o" if names[-1].startswith("o") else "conjuncion"
    return _text(
        "compatibilidad",
        "alternativas",
        primeras=", ".join(names[:-1]),
        conjuncion=_text("compatibilidad", conjunction),
        ultima=names[-1],
    )


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


_DECLARE_ORDINAL = _text("compatibilidad", "declarar_ordinal")


def _not_admitted(
    kind: RejectionKind,
    subject_key: str,
    label: str,
    subject: str,
    basis: str | None,
    scales: tuple[Scale, ...],
    variable: Variable,
) -> Rejection:
    assert basis is not None, _text("compatibilidad", "sin_fundamento", clave=subject_key)
    reason = _text(
        "compatibilidad",
        "no_admitida",
        sujeto=_sentence(subject),
        escalas=_alternatives(scales),
        variable=variable.name,
        escala=_SCALE_NAMES[variable.scale],
        fundamento=basis,
    )
    remedy = None
    if variable.scale is Scale.NOMINAL and Scale.ORDINAL in scales:
        remedy = Remedy.DECLARE_ORDINAL
        reason = f"{reason} {_DECLARE_ORDINAL}"
    return Rejection(kind, subject_key, label, variable.name, reason, scales, remedy)


def _identifier_excluded(
    subject_key: str, label: str, scales: tuple[Scale, ...], variable: Variable
) -> Rejection:
    reason = _text("compatibilidad", "identificador", variable=variable.name)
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


def check_normality(key: str, variable: Variable) -> Rejection | None:
    """``None`` si la prueba de normalidad procede sobre la variable; si no, el rechazo explicado."""
    try:
        rule = NORMALITY_RULES[key]
    except KeyError:
        raise DomainError(
            _text(
                "compatibilidad",
                "medida_desconocida",
                clave=key,
                disponibles=list(NORMALITY_RULES),
            )
        ) from None
    return _measure_scale_rejection(rule, variable)


def require_normality_scale(key: str, variable: Variable) -> None:
    """Comprobación de escala de las pruebas de normalidad, con el motivo de la matriz.

    Raises:
        DomainError: si la variable no es métrica. Como con las medidas, llamar a una prueba con
            una escala que no la admite es un error de programación: la interfaz pregunta antes
            con :func:`check_normality`.
    """
    rejection = check_normality(key, variable)
    if rejection is not None:
        raise DomainError(rejection.reason)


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
        reason = _text(
            "compatibilidad",
            "agrupar",
            variable=variable.name,
            escala=_SCALE_NAMES[variable.scale],
            sujeto=rule.subject,
            motivo=rule.grouping,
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
            reason = _text(
                "compatibilidad", "orden_del_eje", sujeto=rule.subject, variable=variable.name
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
            reason = _text(
                "compatibilidad",
                "orden_declarado_sin_ordinal",
                variable=variable.name,
                escala=_SCALE_NAMES[variable.scale],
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
    reason = _text(
        "compatibilidad", "variable_de_orden_nominal", variable=variable.name, sujeto=rule.subject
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
