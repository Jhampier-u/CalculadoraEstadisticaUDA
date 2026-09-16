"""Traducción de los resultados del núcleo a los esquemas de la interfaz.

La interfaz no calcula nada (RES-06): recibe los objetos de ``core`` y los viste con
los nombres del contrato. Aquí solo hay correspondencias de campos y la presentación
de los valores; ningún número se obtiene de otro modo que leyéndolo del resultado, y
ninguna decisión sobre lo que admite una escala se toma de otro modo que preguntando a
la matriz de compatibilidad del núcleo.
"""

from __future__ import annotations

from typing import Literal

from app.schemas.analyses import (
    BoxPlotPresentation,
    BoxPlotResult,
    FrequencyMode,
    FrequencyRow,
    FrequencyTableResult,
    MeasureComputed,
    MeasureNotAdmitted,
    MeasureNotComputable,
    OrdinalBoxPlotResult,
)
from app.schemas.common import (
    API_ADMISSION,
    API_BINNING_RULE,
    API_CHART,
    API_ESTIMATION_TARGET,
    API_REJECTION_KIND,
    API_SCALE,
    CORE_BINNING_RULE,
    CORE_VARIANCE_BASE,
    OUTLIER_FACTORS,
    CalculationOptions,
    ChartAdmission,
    ExplanationBlock,
    ManualIntervals,
    OrdinalQuantileBlock,
    OutlierRule,
    QuantileInterpolationBlock,
)
from app.schemas.datasets import (
    AdmittedChart,
    VariableSummary,
    VariableUpdateResult,
    WithdrawnChart,
    WithdrawnMeasure,
)
from app.schemas.errors import ErrorDetail
from app.schemas.sampling import MarginOfErrorResult, SampleSizeResult
from app.services.presentation import present_number, present_value
from core.analysis import AnalysisEntry
from core.analysis import ManualIntervals as CoreManualIntervals
from core.catalog import measure_info
from core.compatibility import Rejection, RejectionKind, admitted_charts, admitted_measures
from core.frequency import RELATIVE_DECIMALS
from core.models import (
    BoxPlot,
    CalcOptions,
    ChartType,
    EstimatedParameter,
    Explanation,
    FrequencyTable,
    MarginOfErrorCalculation,
    OrdinalBoxPlot,
    OrdinalQuantileStep,
    QuantileInterpolation,
    QuantileType,
    Result,
    SampleSizeCalculation,
)
from core.models import (
    FrequencyMode as CoreFrequencyMode,
)
from core.scales import TypedVariable, Withdrawals

__all__ = [
    "AnalysisItemResult",
    "analysis_item",
    "box_plot_result",
    "core_intervals",
    "core_options",
    "explanation_block",
    "frequency_table_result",
    "margin_of_error_result",
    "measure_item",
    "not_admitted_item",
    "ordinal_box_plot_result",
    "rejection_detail",
    "sample_size_result",
    "variable_change_result",
    "variable_summary",
]

_FREQUENCY_MODES = {
    CoreFrequencyMode.BY_VALUE: FrequencyMode.BY_VALUE,
    CoreFrequencyMode.BY_INTERVAL: FrequencyMode.BY_INTERVAL,
}


def core_options(options: CalculationOptions) -> CalcOptions:
    """Los convenios de la petición, en los tipos del núcleo."""
    return CalcOptions(
        variance_basis=CORE_VARIANCE_BASE[options.variance_base],
        quantile_type=QuantileType(options.quantile_type),
        binning_rule=CORE_BINNING_RULE[options.interval_rule],
        outlier_factor=OUTLIER_FACTORS[options.outlier_rule],
        decimals=options.decimals,
    )


def core_intervals(intervals: ManualIntervals | None) -> CoreManualIntervals | None:
    """Los intervalos fijados a mano de la petición, en los tipos del núcleo."""
    if intervals is None:
        return None
    return CoreManualIntervals(
        class_count=intervals.class_count, width=intervals.width, lower_bound=intervals.lower_bound
    )


def _quantile_step_block(
    step: QuantileInterpolation | OrdinalQuantileStep | None,
) -> QuantileInterpolationBlock | OrdinalQuantileBlock | None:
    if isinstance(step, QuantileInterpolation):
        return QuantileInterpolationBlock(
            order=step.order,
            formula_position=step.formula_position,
            position=step.position,
            lower_rank=step.lower_rank,
            lower_value=step.lower_value,
            upper_rank=step.upper_rank,
            upper_value=step.upper_value,
            fraction=step.fraction,
        )
    if isinstance(step, OrdinalQuantileStep):
        return OrdinalQuantileBlock(
            order=step.order,
            position=step.position,
            category=step.category,
            cumulative_relative=step.cumulative_relative,
            boundary_with=step.boundary_with,
        )
    return None


def explanation_block(explanation: Explanation) -> ExplanationBlock:
    return ExplanationBlock(
        definition=explanation.definition,
        formula_latex=explanation.formula_latex,
        convention=explanation.convention,
        substitution=explanation.substitution,
        reference=explanation.reference,
        alternative=explanation.alternative,
        quantile_step=_quantile_step_block(explanation.quantile_step),
    )


def measure_item(
    result: Result, decimals: int, order: float | None = None
) -> MeasureComputed | MeasureNotComputable:
    """Una medida calculada, o no calculable con su motivo (RF-CAL-12)."""
    if result.value is None:
        assert result.not_computable_reason is not None
        return MeasureNotComputable(
            key=result.key,
            label=result.label,
            order=order,
            reason=result.not_computable_reason,
            used_n=result.used_n,
            missing_n=result.missing_n,
            warnings=list(result.warnings),
            explanation=explanation_block(result.explanation),
        )
    value = list(result.value) if isinstance(result.value, tuple) else result.value
    return MeasureComputed(
        key=result.key,
        label=result.label,
        order=order,
        value=value,
        presented=present_value(result.value, decimals),
        used_n=result.used_n,
        missing_n=result.missing_n,
        warnings=list(result.warnings),
        explanation=explanation_block(result.explanation),
    )


def frequency_table_result(table: FrequencyTable) -> FrequencyTableResult:
    """Tabla de frecuencias con las relativas presentadas con cuatro decimales (RF-FRE-07)."""
    return FrequencyTableResult(
        label=measure_info("tabla_frecuencias").label,
        mode=_FREQUENCY_MODES[table.mode],
        interval_rule=None if table.binning_rule is None else API_BINNING_RULE[table.binning_rule],
        class_width=table.class_width,
        lower_bound=table.lower_bound,
        classes=[
            FrequencyRow(
                label=row.label,
                lower=row.lower,
                upper=row.upper,
                midpoint=row.midpoint,
                absolute=row.absolute,
                relative=row.relative,
                cumulative_absolute=row.cumulative_absolute,
                cumulative_relative=row.cumulative_relative,
                relative_presented=present_number(row.relative, RELATIVE_DECIMALS),
                cumulative_relative_presented=present_number(
                    row.cumulative_relative, RELATIVE_DECIMALS
                ),
            )
            for row in table.classes
        ],
        total_relative_presented=present_number(1.0, RELATIVE_DECIMALS),
        rounding_note=table.rounding_note(RELATIVE_DECIMALS),
        valid_n=table.valid_n,
        missing_n=table.missing_n,
        warnings=list(table.warnings),
        explanation=explanation_block(table.explanation),
    )


def _outlier_rule(factor: float | None) -> OutlierRule:
    (rule,) = [rule for rule, value in OUTLIER_FACTORS.items() if value == factor]
    return rule


def box_plot_result(box: BoxPlot, decimals: int) -> BoxPlotResult:
    """Diagrama de caja métrico (Anexo A.5)."""

    def optional(value: float | None) -> str | None:
        return None if value is None else present_number(value, decimals)

    return BoxPlotResult(
        label=measure_info("diagrama_caja").label,
        q1=box.q1,
        median=box.median,
        q3=box.q3,
        iqr=box.iqr,
        lower_fence=box.lower_fence,
        upper_fence=box.upper_fence,
        lower_whisker=box.lower_whisker,
        upper_whisker=box.upper_whisker,
        outliers=list(box.outliers),
        outlier_rule=_outlier_rule(box.outlier_factor),
        presented=BoxPlotPresentation(
            q1=present_number(box.q1, decimals),
            median=present_number(box.median, decimals),
            q3=present_number(box.q3, decimals),
            iqr=present_number(box.iqr, decimals),
            lower_fence=optional(box.lower_fence),
            upper_fence=optional(box.upper_fence),
            lower_whisker=present_number(box.lower_whisker, decimals),
            upper_whisker=present_number(box.upper_whisker, decimals),
            outliers=[present_number(value, decimals) for value in box.outliers],
        ),
        valid_n=box.valid_n,
        missing_n=box.missing_n,
        warnings=list(box.warnings),
        explanation=explanation_block(box.explanation),
    )


def ordinal_box_plot_result(box: OrdinalBoxPlot) -> OrdinalBoxPlotResult:
    """Diagrama de caja ordinal, sin vallados ni atípicos (Anexo A.5)."""
    return OrdinalBoxPlotResult(
        label=measure_info("diagrama_caja_ordinal").label,
        categories=list(box.categories),
        q1=box.q1,
        median=box.median,
        q3=box.q3,
        lower_whisker=box.lower_whisker,
        upper_whisker=box.upper_whisker,
        valid_n=box.valid_n,
        missing_n=box.missing_n,
        warnings=list(box.warnings),
        explanation=explanation_block(box.explanation),
    )


def sample_size_result(
    calculation: SampleSizeCalculation, *, proportion_assumed: bool
) -> SampleSizeResult:
    """Tamaño de muestra, con el caso de la Tabla 19 al que corresponde."""
    finite = calculation.population_size is not None
    case: Literal["M-1", "M-2", "M-3", "M-4"]
    if calculation.parameter is EstimatedParameter.PROPORTION:
        case = "M-2" if finite else "M-1"
    else:
        case = "M-4" if finite else "M-3"
    return SampleSizeResult(
        case=case,
        parameter=API_ESTIMATION_TARGET[calculation.parameter],
        confidence=calculation.confidence,
        z=calculation.z,
        margin_of_error=calculation.margin_of_error,
        proportion=calculation.proportion,
        proportion_assumed=proportion_assumed,
        std_dev=calculation.std_dev,
        population_size=calculation.population_size,
        n0=calculation.n0,
        unrounded_n=calculation.unrounded_n,
        n=calculation.n,
        fpc_applied=calculation.fpc_applied,
        fpc=calculation.fpc,
        warnings=list(calculation.warnings),
        explanation=explanation_block(calculation.explanation),
        engine_version=calculation.engine_version,
    )


def margin_of_error_result(
    calculation: MarginOfErrorCalculation, *, proportion_assumed: bool
) -> MarginOfErrorResult:
    """Margen de error alcanzable: caso M-5 de la Tabla 19."""
    return MarginOfErrorResult(
        parameter=API_ESTIMATION_TARGET[calculation.parameter],
        confidence=calculation.confidence,
        z=calculation.z,
        sample_size=calculation.sample_size,
        margin_of_error=calculation.margin_of_error,
        proportion=calculation.proportion,
        proportion_assumed=proportion_assumed,
        std_dev=calculation.std_dev,
        population_size=calculation.population_size,
        fpc_applied=calculation.fpc_applied,
        fpc=calculation.fpc,
        warnings=list(calculation.warnings),
        explanation=explanation_block(calculation.explanation),
        engine_version=calculation.engine_version,
    )


# ─────────────────────────────── compatibilidad y tipificación ───────────────────────────────

AnalysisItemResult = (
    MeasureComputed
    | MeasureNotComputable
    | MeasureNotAdmitted
    | FrequencyTableResult
    | BoxPlotResult
    | OrdinalBoxPlotResult
)
"""Lo que da una medida pedida al núcleo, en el esquema de su tipo."""


def not_admitted_item(rejection: Rejection, order: float | None = None) -> MeasureNotAdmitted:
    """Una medida que la matriz de compatibilidad rechaza, con su motivo (RF-CAL-03)."""
    return MeasureNotAdmitted(
        key=rejection.subject,
        label=rejection.label,
        order=order,
        reason=rejection.reason,
        admitted_scales=[API_SCALE[scale] for scale in rejection.admitted_scales],
    )


def analysis_item(entry: AnalysisEntry, decimals: int) -> AnalysisItemResult:
    """Lo que ha devuelto una medida pedida al núcleo (:func:`core.analysis.analyze`)."""
    outcome = entry.outcome
    if isinstance(outcome, Rejection):
        return not_admitted_item(outcome, entry.order)
    if isinstance(outcome, FrequencyTable):
        return frequency_table_result(outcome)
    if isinstance(outcome, BoxPlot):
        return box_plot_result(outcome, decimals)
    if isinstance(outcome, OrdinalBoxPlot):
        return ordinal_box_plot_result(outcome)
    return measure_item(outcome, decimals, order=entry.order)


_REJECTION_FIELDS = {
    RejectionKind.MEASURE_NOT_ADMITTED: "medidas",
    RejectionKind.CHART_NOT_ADMITTED: "tipo",
    RejectionKind.GROUPING_REQUIRED: "agruparEnIntervalos",
    RejectionKind.LINE_ORDER_REQUIRED: "criterioOrden",
    RejectionKind.LINE_ORDER_NOT_APPLICABLE: "criterioOrden",
    RejectionKind.ORDER_VARIABLE_WITHOUT_ORDER: "variableOrden",
    RejectionKind.IDENTIFIER_EXCLUDED: "variable",
}
"""El campo de la petición que resuelve cada rechazo, para señalarlo en el error."""


def rejection_detail(rejection: Rejection) -> ErrorDetail:
    """Un rechazo de la matriz como detalle de un error 422, en el campo que lo resuelve."""
    return ErrorDetail(
        location=["body", _REJECTION_FIELDS[rejection.kind]],
        row=None,
        column=rejection.variable_name,
        type=API_REJECTION_KIND[rejection.kind],
        message=rejection.reason,
    )


def variable_summary(typed: TypedVariable) -> VariableSummary:
    """Escala, recuentos y lo que admite una variable (RF-TIP-07, RF-IUS-04, Tablas 16 y 18)."""
    variable = typed.variable
    return VariableSummary(
        name=variable.name,
        scale=API_SCALE[variable.scale],
        scale_inferred=typed.inferred,
        identifier=variable.identifier,
        categories=None if variable.categories is None else list(variable.categories),
        unit=variable.unit,
        discrete=variable.discrete,
        valid_n=typed.valid_n,
        missing_n=typed.empty_n,
        uninterpretable_n=typed.incompatible_n,
        categories_n=typed.categories_n,
        admitted_measures=list(admitted_measures(variable.scale)),
        admitted_charts=[
            AdmittedChart(kind=API_CHART[chart], admission=admission_in_api)
            for chart, admission in admitted_charts(variable.scale)
            # admitted_charts nunca da «No»; la condición solo se lo dice al comprobador de tipos.
            if (admission_in_api := API_ADMISSION[admission]) is not ChartAdmission.NOT_ADMITTED
        ],
    )


def variable_change_result(after: TypedVariable, withdrawals: Withdrawals) -> VariableUpdateResult:
    """La variable con su nueva tipificación y lo que el cambio retira, con su motivo (RF-TIP-04)."""
    return VariableUpdateResult(
        variable=variable_summary(after),
        withdrawn_measures=[
            WithdrawnMeasure(key=rejection.subject, reason=rejection.reason)
            for rejection in withdrawals.measures
        ],
        withdrawn_charts=[
            WithdrawnChart(kind=API_CHART[ChartType(rejection.subject)], reason=rejection.reason)
            for rejection in withdrawals.charts
        ],
    )
