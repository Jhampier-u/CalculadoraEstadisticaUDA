"""Selector de variables de la zona D: lo que se ofrece para elegir y por qué no lo demás (E-19).

RF-IUS-04, RF-CAL-02, RF-CAL-03, RF-GRA-02 y los casos de uso CU-04 y CU-06, con el principio
PR-3: es preferible impedir una operación sin sentido a permitirla y advertir después.

- **Variables agrupadas por escala**, con sus recuentos (RF-TIP-07). Un identificador aparece
  en su grupo, atenuado y con el motivo por el que queda fuera del análisis (RF-TIP-02); no se
  puede elegir.
- **Solo lo que admiten todas las elegidas.** Una medida o un gráfico se ofrece si lo admiten
  todas las variables elegidas. Si una sola no lo admite, no aparece como opción activa: una
  tabla de medidas por variable (RF-CAL-02) no puede tener una casilla sin sentido.
- **Lo demás se consulta.** Lo que no se ofrece queda en una lista aparte, y consultarlo da el
  motivo de cada variable que no lo admite: qué escala exige y por qué la variable no la tiene.
- **Lo elegido que deja de admitirse se retira**, con el mismo motivo. Pasa cuando cambia la
  escala de una variable o la selección.
- **Lo que se calcula** (E-20) es lo elegido de lo que se ofrece, en el orden de la Tabla 16, y
  solo se ofrece calcular cuando hay algo: una variable y, en Descriptivos, una medida.
- **El tamaño de muestra** (CU-07) no elige variables ni necesita datos (RF-MUE-09): la zona D es
  su formulario (:mod:`app.services.sampling_form`), y se ofrece calcular en cuanto da la petición.
  Con datos cargados, ofrece además tomar la desviación típica de una variable métrica (RF-MUE-10).
- **La prueba de normalidad** (ERS v1.8) ofrece sus tres pruebas cuando todas las variables elegidas
  son métricas, cada una diciendo si el acta la recomienda para su n: se recomienda, no se impone.

Qué se admite, y por qué no, lo dice solo la matriz de compatibilidad del núcleo
(:mod:`core.compatibility`, E-14). Aquí únicamente se cruza con lo elegido. Qué medidas ofrece el
módulo de descriptivos, y en qué familia, lo dicen el catálogo y la matriz del núcleo
(:func:`measure_groups`): una medida nueva llega al selector sin tocar este módulo (RNF-MAN-06).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, Literal, get_args

from app.resources import text
from app.schemas.charts import CORE_LINE_ORDER
from app.schemas.charts import LineOrder as ApiLineOrder
from app.schemas.common import API_CHART, CORE_CHART, ChartKind
from app.services.sampling_form import (
    SamplingEntry,
    SamplingForm,
    StdDevTake,
    build_sampling_form,
)
from core.catalog import MeasureFamily, measure_info
from core.compatibility import (
    CHART_RULES,
    MEASURE_RULES,
    Admission,
    chart_admission,
    chart_warning,
    check_chart,
    check_measure,
    check_normality,
    check_order_variable,
)
from core.models import ChartType, LineOrder, Scale
from core.normality import NORMALITY_TESTS, recommendation_ranges, recommended_tests
from core.scales import TypedVariable, parse_decimal

__all__ = [
    "MEASURE_GROUP_ORDER",
    "MODULES",
    "Module",
    "Option",
    "OptionGroup",
    "SelectionError",
    "SelectionRequest",
    "SelectionView",
    "VariableGroup",
    "VariableOption",
    "Withdrawn",
    "build_selection",
    "chart_reasons",
    "measure_groups",
    "measure_reasons",
    "normality_reasons",
    "parse_percentiles",
]

Module = Literal["descriptivos", "frecuencias", "graficos", "normalidad", "muestra"]
MODULES: Final[tuple[Module, ...]] = get_args(Module)
"""Los cinco tipos de cálculo de la zona C, en su orden (Tabla 13 de la ERS v1.8)."""


def measure_groups() -> Mapping[str, MeasureFamily]:
    """Las medidas que ofrece el módulo de descriptivos, con su familia en la obra de referencia.

    Se derivan en cada llamada de los metadatos del núcleo: la matriz de compatibilidad da las
    medidas y su orden, el de la Tabla 16, y el catálogo, su familia. Son todas las que tienen
    familia, es decir, todas salvo el diagrama de caja, que se ofrece en el módulo de gráficos.
    Una medida nueva con su familia llega sola al selector, sin tocar la aplicación (RNF-MAN-06).
    """
    return MappingProxyType(
        {key: family for key in MEASURE_RULES if (family := measure_info(key).family) is not None}
    )


MEASURE_GROUP_ORDER: Final[tuple[MeasureFamily, ...]] = tuple(MeasureFamily)
"""Las familias en el orden en que las presenta el selector: el de su declaración en el núcleo."""

_SCALE_ORDER: Final = (Scale.METRIC, Scale.ORDINAL, Scale.NOMINAL)
_PERCENTILE: Final = "percentil"
_FREQUENCY_TABLE: Final = "tabla_frecuencias"


class SelectionError(ValueError):
    """Algo elegido que no se puede usar tal como está, con el mensaje para el usuario."""


@dataclass(frozen=True, slots=True)
class SelectionRequest:
    """Lo que la zona D tiene elegido: variables, medidas, órdenes del percentil y gráficos.

    Con los gráficos, lo que el caso de uso CU-06 pide antes de dibujarlos: si se acepta agrupar
    en intervalos una variable métrica (2a) y qué ordena el eje de un gráfico de líneas (3a).
    """

    variables: tuple[str, ...] = ()
    measures: tuple[str, ...] = ()
    percentiles: str = ""
    charts: tuple[str, ...] = ()
    grouped: bool = False
    line_order: str | None = None
    order_variable: str | None = None
    sampling: SamplingEntry = field(default_factory=SamplingEntry)
    """Lo escrito en el formulario del tamaño de muestra (CU-07)."""

    tests: tuple[str, ...] = ()
    """Las pruebas de normalidad elegidas (ERS v1.8)."""

    def kept(self, module: Module) -> tuple[tuple[str, str], ...]:
        """Lo elegido en los demás módulos, con el nombre de su campo, para no perderlo al cambiar.

        Con el tamaño de muestra, la selección de variables, medidas y gráficos; con los demás, lo
        escrito en el formulario del muestreo. Cambiar de módulo conserva lo elegido.
        """
        if module != "muestra":
            return self.sampling.fields()
        return (
            *(("variables", name) for name in self.variables),
            *(("medidas", key) for key in self.measures),
            *((("percentiles", self.percentiles),) if self.percentiles else ()),
            *(("graficos", key) for key in self.charts),
            *(("pruebas", key) for key in self.tests),
            *((("agruparEnIntervalos", "true"),) if self.grouped else ()),
            *((("criterioOrden", self.line_order),) if self.line_order else ()),
            *((("variableOrden", self.order_variable),) if self.order_variable else ()),
        )


@dataclass(frozen=True, slots=True)
class VariableOption:
    """Una variable del conjunto, tal como se ofrece para elegirla."""

    position: int
    """Su columna en la rejilla, desde 1."""

    name: str
    scale: Scale
    checked: bool
    valid_n: int
    missing_n: int
    uninterpretable_n: int
    categories_n: int | None
    excluded: str | None
    """Por qué no se puede elegir, si queda fuera del análisis; ``None`` si se puede."""


@dataclass(frozen=True, slots=True)
class VariableGroup:
    scale: Scale
    options: tuple[VariableOption, ...]


@dataclass(frozen=True, slots=True)
class Option:
    """Una medida o un gráfico: su clave de la interfaz, su nombre y si está elegido."""

    key: str
    label: str
    checked: bool = False
    note: str | None = None
    """La condición con la que se admite, cuando la tiene (Tabla 18)."""


@dataclass(frozen=True, slots=True)
class OptionGroup:
    key: str
    options: tuple[Option, ...]


@dataclass(frozen=True, slots=True)
class Withdrawn:
    """Algo elegido que la selección ya no admite, con el motivo de cada variable."""

    label: str
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SelectionView:
    """Lo que muestra la zona D para un módulo."""

    module: Module
    groups: tuple[VariableGroup, ...] = ()
    selected: tuple[str, ...] = ()
    """Las variables elegidas que se pueden usar, en el orden de la rejilla."""

    measures: tuple[OptionGroup, ...] = ()
    unavailable_measures: tuple[Option, ...] = ()
    charts: tuple[Option, ...] = ()
    unavailable_charts: tuple[Option, ...] = ()
    withdrawn: tuple[Withdrawn, ...] = ()
    percentiles: str = ""
    percentile_error: str | None = None
    chosen_measures: tuple[str, ...] = ()
    """Lo que se calcula al pedirlo (E-20): lo elegido de lo que se ofrece, en el orden de la
    Tabla 16. En el módulo de frecuencias, la tabla de frecuencias de cada variable."""

    chosen_charts: tuple[str, ...] = ()
    """Los gráficos que se dibujan al pedirlo (E-21): lo elegido de lo que se ofrece, en el orden
    de la Tabla 18."""

    needs_grouping: bool = False
    """Si hay que aceptar agrupar en intervalos una variable métrica (CU-06 2a)."""

    grouped: bool = False
    needs_line_order: bool = False
    """Si hay que decir qué ordena el eje de un gráfico de líneas (CU-06 3a)."""

    line_orders: tuple[Option, ...] = ()
    """Los órdenes que admiten todas las variables elegidas."""

    line_order: str | None = None
    order_variables: tuple[Option, ...] = ()
    """Las variables que pueden ordenar el eje: las que tienen un orden con significado."""

    order_variable: str | None = None
    pending: str | None = None
    """Lo que falta decidir para dibujar lo elegido, si falta algo."""

    sampling: SamplingForm | None = None
    """El formulario del tamaño de muestra, en ese módulo (CU-07)."""

    tests: tuple[Option, ...] = ()
    """Las pruebas de normalidad que se ofrecen, cada una con su recomendación para el n."""

    unavailable_tests: tuple[Option, ...] = ()
    chosen_tests: tuple[str, ...] = ()
    """Las pruebas que se calculan al pedirlo: lo elegido de lo que se ofrece, en su orden."""

    tests_note: str | None = None
    """Cuándo recomienda cada prueba el acta, junto a las pruebas."""

    @property
    def calculable(self) -> bool:
        """Si hay algo que calcular o dibujar: al menos una variable y algo que hacer con ella, o,
        en el tamaño de muestra, lo que pide su formulario."""
        if self.sampling is not None:
            return self.sampling.calculable
        if not self.selected:
            return False
        if self.chosen_measures or self.chosen_tests:
            return True
        return bool(self.chosen_charts) and self.pending is None


# ─────────────────────────────── motivos ───────────────────────────────


def measure_reasons(
    typed: Sequence[TypedVariable], variables: Sequence[str], key: str
) -> tuple[str, ...]:
    """Por qué no se ofrece una medida: el motivo de cada variable elegida que no la admite.

    Raises:
        SelectionError: si la clave no es de ninguna medida del selector.
    """
    if key not in measure_groups():
        raise SelectionError(text("validacion", "medida_inexistente"))
    chosen = set(variables)
    return tuple(
        rejection.reason
        for column in typed
        if column.variable.name in chosen
        and (rejection := check_measure(key, column.variable)) is not None
    )


def normality_reasons(
    typed: Sequence[TypedVariable], variables: Sequence[str], key: str
) -> tuple[str, ...]:
    """Por qué no se ofrece una prueba de normalidad: el motivo de cada variable que no la admite.

    Raises:
        SelectionError: si la clave no es de ninguna prueba de normalidad.
    """
    if key not in NORMALITY_TESTS:
        raise SelectionError(text("validacion", "medida_inexistente"))
    chosen = set(variables)
    return tuple(
        rejection.reason
        for column in typed
        if column.variable.name in chosen
        and (rejection := check_normality(key, column.variable)) is not None
    )


def _check_chart(chart: ChartType, column: TypedVariable) -> str | None:
    """El motivo por el que la variable no admite el gráfico, o ``None``.

    Agrupar una métrica y decir qué ordena las líneas se pregunta al pedir el gráfico, no al
    elegirlo (CU-06), así que aquí se dan por hechos.
    """
    rejection = check_chart(chart, column.variable, grouped=True, line_order=LineOrder.ROW_INDEX)
    return None if rejection is None else rejection.reason


def _excluded(column: TypedVariable) -> str | None:
    """Por qué una variable no se puede elegir: solo un identificador queda fuera (RF-TIP-02)."""
    if not column.variable.identifier:
        return None
    # El motivo de un identificador es el mismo para cualquier medida.
    rejection = check_measure("n", column.variable)
    return None if rejection is None else rejection.reason


def chart_reasons(
    typed: Sequence[TypedVariable], variables: Sequence[str], chart: ChartType
) -> tuple[str, ...]:
    """Por qué no se ofrece un gráfico: el motivo de cada variable elegida que no lo admite."""
    chosen = set(variables)
    return tuple(
        reason
        for column in typed
        if column.variable.name in chosen and (reason := _check_chart(chart, column)) is not None
    )


def parse_percentiles(entered: str) -> tuple[float, ...]:
    """Los órdenes del percentil, separados por punto y coma, con punto o coma decimal.

    Raises:
        SelectionError: si un orden no es un número entre 0 y 100, o se repite.
    """
    if not entered.strip():
        return ()
    orders: list[float] = []
    for token in entered.split(";"):
        number = parse_decimal(token) if token.strip() else None
        if number is None:
            raise SelectionError(text("pantalla", "percentiles_formato"))
        if not 0 <= number <= 100:
            raise SelectionError(text("validacion", "fuera_de_rango_cerrado", minimo=0, maximo=100))
        orders.append(float(number))
    if len(set(orders)) != len(orders):
        raise SelectionError(text("validacion", "valor_repetido"))
    return tuple(orders)


# ─────────────────────────────── selección ───────────────────────────────


def _variable_groups(
    typed: Sequence[TypedVariable], selected: set[str]
) -> tuple[VariableGroup, ...]:
    groups: list[VariableGroup] = []
    for scale in _SCALE_ORDER:
        options = tuple(
            VariableOption(
                position=index + 1,
                name=column.variable.name,
                scale=scale,
                checked=column.variable.name in selected,
                valid_n=column.valid_n,
                missing_n=column.empty_n,
                uninterpretable_n=column.incompatible_n,
                categories_n=column.categories_n,
                excluded=_excluded(column),
            )
            for index, column in enumerate(typed)
            if column.variable.scale is scale
        )
        if options:
            groups.append(VariableGroup(scale, options))
    return tuple(groups)


def _unique(keys: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(keys))


def _measures(
    typed: Sequence[TypedVariable],
    chosen: Sequence[TypedVariable],
    request: SelectionRequest,
    labels: Mapping[str, str],
) -> tuple[tuple[OptionGroup, ...], tuple[Option, ...], list[Withdrawn]]:
    def label(key: str) -> str:
        return labels.get(key, measure_info(key).label)

    families = measure_groups()
    offered = [
        key
        for key in families
        if all(check_measure(key, column.variable) is None for column in chosen)
    ]
    requested = set(request.measures)
    groups = tuple(
        OptionGroup(
            group,
            tuple(
                Option(key, label(key), checked=key in requested)
                for key in offered
                if families[key] == group
            ),
        )
        for group in MEASURE_GROUP_ORDER
        if any(families[key] == group for key in offered)
    )
    unavailable = tuple(Option(key, label(key)) for key in families if key not in offered)
    names = [column.variable.name for column in chosen]
    withdrawn = [
        Withdrawn(label(key), measure_reasons(typed, names, key))
        for key in _unique(request.measures)
        if key in families and key not in offered
    ]
    return groups, unavailable, withdrawn


def _recommendation(key: str, chosen: Sequence[TypedVariable]) -> str:
    """Si el acta recomienda la prueba para el n de las variables elegidas, y para cuáles."""
    counts = [(column.variable.name, column.valid_n) for column in chosen]
    yes = [(name, n) for name, n in counts if key in recommended_tests(n)]
    no = [(name, n) for name, n in counts if key not in recommended_tests(n)]
    if len(counts) == 1:
        ((_, n),) = counts
        return text(
            "pantalla", "prueba_recomendada_una" if yes else "prueba_no_recomendada_una", n=n
        )
    if not no:
        return text("pantalla", "prueba_recomendada_todas")
    if not yes:
        return text("pantalla", "prueba_no_recomendada_ninguna")

    def listed(pairs: Sequence[tuple[str, int]]) -> str:
        return ", ".join(
            text("pantalla", "variable_con_n", variable=name, n=n) for name, n in pairs
        )

    return text("pantalla", "prueba_recomendada_algunas", si=listed(yes), no=listed(no))


def _tests(
    typed: Sequence[TypedVariable],
    chosen: Sequence[TypedVariable],
    request: SelectionRequest,
    labels: Mapping[str, str],
) -> tuple[tuple[Option, ...], tuple[Option, ...], list[Withdrawn]]:
    def label(key: str) -> str:
        return labels.get(key, measure_info(key).label)

    offered = [
        key
        for key in NORMALITY_TESTS
        if all(check_normality(key, column.variable) is None for column in chosen)
    ]
    requested = set(request.tests)
    options = tuple(
        Option(key, label(key), checked=key in requested, note=_recommendation(key, chosen))
        for key in offered
    )
    unavailable = tuple(Option(key, label(key)) for key in NORMALITY_TESTS if key not in offered)
    names = [column.variable.name for column in chosen]
    withdrawn = [
        Withdrawn(label(key), normality_reasons(typed, names, key))
        for key in _unique(request.tests)
        if key in NORMALITY_TESTS and key not in offered
    ]
    return options, unavailable, withdrawn


def _chart_note(chart: ChartType, chosen: Sequence[TypedVariable]) -> str | None:
    rule = CHART_RULES[chart]
    scales = {column.variable.scale for column in chosen}
    notes: list[str] = []
    if any(chart_admission(chart, scale) is Admission.GROUPED_ONLY for scale in scales):
        assert rule.grouping is not None
        notes.append(text("pantalla", "grafico_agrupado", motivo=rule.grouping))
    notes.extend(
        warning
        for scale in _SCALE_ORDER
        if scale in scales and (warning := chart_warning(chart, scale))
    )
    if chart is ChartType.LINE:
        notes.append(text("pantalla", "grafico_lineas_orden"))
    return " ".join(notes) or None


def _charts(
    typed: Sequence[TypedVariable], chosen: Sequence[TypedVariable], request: SelectionRequest
) -> tuple[tuple[Option, ...], tuple[Option, ...], list[Withdrawn]]:
    offered = [
        chart
        for chart in CHART_RULES
        if all(_check_chart(chart, column) is None for column in chosen)
    ]
    requested = set(request.charts)
    options = tuple(
        Option(
            API_CHART[chart].value,
            CHART_RULES[chart].name,
            checked=API_CHART[chart].value in requested,
            note=_chart_note(chart, chosen),
        )
        for chart in offered
    )
    unavailable = tuple(
        Option(API_CHART[chart].value, CHART_RULES[chart].name)
        for chart in CHART_RULES
        if chart not in offered
    )
    names = [column.variable.name for column in chosen]
    kinds = {kind.value: CORE_CHART[kind] for kind in ChartKind}
    withdrawn = [
        Withdrawn(CHART_RULES[kinds[key]].name, chart_reasons(typed, names, kinds[key]))
        for key in _unique(request.charts)
        if key in kinds and kinds[key] not in offered
    ]
    return options, unavailable, withdrawn


def build_selection(
    typed: Sequence[TypedVariable],
    module: Module,
    request: SelectionRequest,
    labels: Mapping[str, str],
    *,
    take: StdDevTake | None = None,
    loaded: bool = True,
) -> SelectionView:
    """Lo que la zona D ofrece en un módulo para el conjunto y lo que tiene elegido.

    Args:
        typed: las variables del conjunto, en el orden de la rejilla.
        module: el módulo activo de la zona C.
        request: lo que estaba elegido.
        labels: el nombre de cada medida en el catálogo, que el administrador puede editar;
            lo que falte se nombra como en el núcleo.
        take: con el tamaño de muestra, la desviación típica que se pide tomar de una variable
            (RF-MUE-10).
        loaded: si ``typed`` son las variables de la sesión; ``False`` si no se han leído.
    """
    if module == "muestra":
        # La zona D es el formulario del muestreo, que no necesita datos (RF-MUE-09); con ellos,
        # ofrece tomar la desviación típica de una variable métrica (RF-MUE-10).
        variables = typed if loaded else None
        form = build_sampling_form(request.sampling, variables, take)
        return SelectionView(module=module, sampling=form)
    requested = set(request.variables)
    chosen = [
        column
        for column in typed
        if column.variable.name in requested and not column.variable.identifier
    ]
    selected = tuple(column.variable.name for column in chosen)
    view = SelectionView(
        module=module,
        groups=_variable_groups(typed, set(selected)),
        selected=selected,
        percentiles=request.percentiles,
    )
    if not chosen:
        return view
    if module == "descriptivos":
        groups, unavailable, withdrawn = _measures(typed, chosen, request, labels)
        percentile_error = None
        checked = {option.key for group in groups for option in group.options if option.checked}
        if _PERCENTILE in checked:
            try:
                if not parse_percentiles(request.percentiles):
                    percentile_error = text("validacion", "percentiles_requeridos")
            except SelectionError as error:
                percentile_error = str(error)
        return SelectionView(
            module=module,
            groups=view.groups,
            selected=selected,
            measures=groups,
            unavailable_measures=unavailable,
            withdrawn=tuple(withdrawn),
            percentiles=request.percentiles,
            percentile_error=percentile_error,
            chosen_measures=tuple(key for key in MEASURE_RULES if key in checked),
        )
    if module == "frecuencias":
        return SelectionView(
            module=module,
            groups=view.groups,
            selected=selected,
            percentiles=request.percentiles,
            chosen_measures=(_FREQUENCY_TABLE,),
        )
    if module == "normalidad":
        tests, unavailable_tests, withdrawn = _tests(typed, chosen, request, labels)
        return SelectionView(
            module=module,
            groups=view.groups,
            selected=selected,
            withdrawn=tuple(withdrawn),
            percentiles=request.percentiles,
            tests=tests,
            unavailable_tests=unavailable_tests,
            chosen_tests=tuple(option.key for option in tests if option.checked),
            tests_note=text("pantalla", "seleccion_pruebas_ayuda", rangos=recommendation_ranges()),
        )
    # Queda el módulo de gráficos.
    charts, unavailable_charts, withdrawn = _charts(typed, chosen, request)
    chosen_charts = tuple(option.key for option in charts if option.checked)
    choices = _chart_choices(typed, chosen, chosen_charts, request)
    return SelectionView(
        module=module,
        groups=view.groups,
        selected=selected,
        charts=charts,
        unavailable_charts=unavailable_charts,
        withdrawn=tuple(withdrawn),
        percentiles=request.percentiles,
        chosen_charts=chosen_charts,
        needs_grouping=choices.needs_grouping,
        grouped=choices.grouped,
        needs_line_order=choices.needs_line_order,
        line_orders=choices.line_orders,
        line_order=choices.line_order,
        order_variables=choices.order_variables,
        order_variable=choices.order_variable,
        pending=choices.pending,
    )


@dataclass(frozen=True, slots=True)
class _ChartChoices:
    needs_grouping: bool
    grouped: bool
    needs_line_order: bool
    line_orders: tuple[Option, ...]
    line_order: str | None
    order_variables: tuple[Option, ...]
    order_variable: str | None
    pending: str | None


def _chart_choices(
    typed: Sequence[TypedVariable],
    chosen: Sequence[TypedVariable],
    chosen_charts: Sequence[str],
    request: SelectionRequest,
) -> _ChartChoices:
    """Lo que CU-06 pide decidir antes de dibujar lo elegido, y lo que falta por decidir."""
    charts = [CORE_CHART[ChartKind(key)] for key in chosen_charts]
    needs_grouping = any(
        chart_admission(chart, column.variable.scale) is Admission.GROUPED_ONLY
        for chart in charts
        for column in chosen
    )
    grouped = needs_grouping and request.grouped
    needs_line_order = ChartType.LINE in charts
    line_orders: tuple[Option, ...] = ()
    order_variables: tuple[Option, ...] = ()
    line_order: str | None = None
    order_variable: str | None = None
    pending: str | None = None
    if needs_line_order:
        offered = [
            order.value
            for order in ApiLineOrder
            if all(
                check_chart(ChartType.LINE, column.variable, line_order=CORE_LINE_ORDER[order])
                is None
                for column in chosen
            )
        ]
        line_order = request.line_order if request.line_order in offered else None
        labels = {order.value: f"orden_{order.value}" for order in ApiLineOrder}
        line_orders = tuple(
            Option(key, text("pantalla", labels[key]), checked=key == line_order) for key in offered
        )
        names = [
            column.variable.name
            for column in typed
            if not column.variable.identifier and check_order_variable(column.variable) is None
        ]
        order_variable = request.order_variable if request.order_variable in names else None
        order_variables = tuple(
            Option(name, name, checked=name == order_variable) for name in names
        )
    if needs_grouping and not grouped:
        pending = text("pantalla", "grafico_falta_agrupar")
    elif needs_line_order and line_order is None:
        pending = text("pantalla", "grafico_falta_orden")
    elif line_order == ApiLineOrder.VARIABLE.value and order_variable is None:
        pending = text("pantalla", "grafico_falta_variable_orden")
    return _ChartChoices(
        needs_grouping=needs_grouping,
        grouped=grouped,
        needs_line_order=needs_line_order,
        line_orders=line_orders,
        line_order=line_order,
        order_variables=order_variables,
        order_variable=order_variable,
        pending=pending,
    )
