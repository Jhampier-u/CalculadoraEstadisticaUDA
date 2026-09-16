"""Análisis: medidas, tabla de frecuencias y diagrama de caja de varias variables.

Rutas ``/api/v1/analyses`` de la Tabla 14. Requisitos RF-CAL, RF-FRE, RF-EXP y
RF-API-02 a RF-API-04.

La respuesta es una tabla de medidas por variable (RF-CAL-02). Cada medida pedida
produce exactamente un resultado, en el orden de la petición, con uno de siete
tipos: una medida calculada, una tabla de frecuencias, un diagrama de caja métrico
u ordinal, una medida no calculable (RF-CAL-12), una medida que la escala no admite
(RF-CAL-03) o una medida fallida (RNF-FIA-03). Así, un rechazo o un fallo en una
medida no impide devolver las demás.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    Field,
    StrictFloat,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.schemas.common import (
    CalculationOptions,
    ExplanationBlock,
    IntervalRule,
    ManualIntervals,
    MeasurementScale,
    NonBlankText,
    OutlierRule,
    RequestModel,
    ResourceId,
    ResponseModel,
    contract_error,
    fill_omitted,
)

__all__ = [
    "Analysis",
    "AnalysisItem",
    "AnalysisRequest",
    "BoxPlotPresentation",
    "BoxPlotResult",
    "FrequencyMode",
    "FrequencyRow",
    "FrequencyTableResult",
    "MeasureComputed",
    "MeasureFailed",
    "MeasureKey",
    "MeasureNotAdmitted",
    "MeasureNotComputable",
    "OrdinalBoxPlotResult",
    "StoredAnalysis",
    "VariableAnalysis",
]

PERCENTILE_KEY = "percentil"

MeasureKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
"""Clave de una medida del catálogo (``GET /api/v1/catalog``).

No es un enumerado cerrado a propósito: añadir una medida requiere solo una entrada
en el catálogo y una función en el núcleo, sin cambiar la interfaz (RNF-MAN-06).
Una clave que el catálogo no conoce se rechaza al atender la petición.
"""

ScalarValue = int | float | str


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise contract_error("valor_repetido")
    return values


class AnalysisRequest(RequestModel):
    """Qué calcular: conjunto, variables, medidas y convenios (``POST /api/v1/analyses``)."""

    dataset_id: ResourceId = Field(
        alias="conjuntoId", description="Conjunto de datos que se analiza."
    )
    variables: list[NonBlankText] = Field(
        min_length=1, description="Nombres de las variables, sin repetir."
    )
    measures: list[MeasureKey] = Field(
        alias="medidas",
        min_length=1,
        description=(
            "Claves del catálogo, sin repetir. Además de las medidas de la Tabla 16 admite "
            "tabla_frecuencias y diagrama_caja."
        ),
    )
    percentiles: list[Annotated[StrictFloat, Field(ge=0, le=100)]] = Field(
        default_factory=list,
        description="Órdenes, entre 0 y 100, de la medida percentil; obligatorios si se pide.",
    )
    options: CalculationOptions = Field(
        default_factory=CalculationOptions,
        alias="opciones",
        description="Convenios de cálculo; lo omitido toma el valor de la Tabla 17.",
    )
    intervals: ManualIntervals | None = Field(
        default=None,
        alias="intervalos",
        description="Intervalos fijados a mano; solo con la regla de intervalos manual.",
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_cross_checked(cls, data: object) -> object:
        return fill_omitted(data, {"percentiles": [], "intervalos": None})

    @field_validator("variables", "measures")
    @classmethod
    def _without_repetitions(cls, values: list[str]) -> list[str]:
        return _unique(values)

    @field_validator("percentiles")
    @classmethod
    def _percentiles_follow_measures(
        cls, percentiles: list[float], info: ValidationInfo
    ) -> list[float]:
        if len(set(percentiles)) != len(percentiles):
            raise contract_error("valor_repetido")
        if "measures" not in info.data:
            return percentiles
        requested = PERCENTILE_KEY in info.data["measures"]
        if requested and not percentiles:
            raise contract_error("percentiles_requeridos")
        if percentiles and not requested:
            raise contract_error("percentiles_sin_medida")
        return percentiles

    @field_validator("intervals")
    @classmethod
    def _intervals_follow_rule(
        cls, intervals: ManualIntervals | None, info: ValidationInfo
    ) -> ManualIntervals | None:
        options = info.data.get("options")
        if options is None:
            return intervals
        manual = options.interval_rule is IntervalRule.MANUAL
        if manual and intervals is None:
            raise contract_error("intervalos_requeridos")
        if intervals is not None and not manual:
            raise contract_error("intervalos_sin_regla_manual")
        return intervals


# ─────────────────────────────── resultados ───────────────────────────────


class MeasureComputed(ResponseModel):
    """Una medida calculada, con su valor y su explicación."""

    kind: Literal["medida"] = Field(default="medida", alias="tipo")
    key: str = Field(alias="clave", description="Clave del catálogo.")
    label: str = Field(alias="etiqueta", description="Nombre de la medida para mostrar.")
    order: float | None = Field(
        alias="orden", description="Orden del percentil, entre 0 y 100; null en las demás medidas."
    )
    value: ScalarValue | list[ScalarValue] = Field(
        alias="valor",
        description=(
            "Valor con toda su precisión (RF-CAL-11): un número, una categoría o, en la moda, "
            "una lista, vacía si no hay moda (RF-CAL-07)."
        ),
    )
    presented: str | list[str] = Field(
        alias="valorPresentado",
        description=(
            "Valor redondeado a los decimales del convenio para mostrarlo; coincide con el "
            "de las exportaciones (RF-OUT-05)."
        ),
    )
    used_n: int = Field(alias="nUsado", description="Valores válidos empleados (RF-CAL-09).")
    missing_n: int = Field(
        alias="nOmitido",
        description="Valores no usados: celdas vacías o incompatibles con la escala (RF-CAL-09).",
    )
    warnings: list[str] = Field(
        alias="advertencias", description="Advertencias que no impiden el cálculo (RF-CAL-10)."
    )
    explanation: ExplanationBlock = Field(alias="explicacion")


class MeasureNotComputable(ResponseModel):
    """Una medida que no se puede calcular con estos datos, con el motivo (RF-CAL-12)."""

    kind: Literal["no_calculable"] = Field(default="no_calculable", alias="tipo")
    key: str = Field(alias="clave")
    label: str = Field(alias="etiqueta")
    order: float | None = Field(alias="orden")
    reason: str = Field(alias="motivo", description="Por qué no es calculable. Nunca un cero.")
    used_n: int = Field(alias="nUsado")
    missing_n: int = Field(alias="nOmitido")
    warnings: list[str] = Field(alias="advertencias")
    explanation: ExplanationBlock = Field(alias="explicacion")


class MeasureNotAdmitted(ResponseModel):
    """Una medida que la escala de la variable no admite: se explica y no se calcula (RF-CAL-03)."""

    kind: Literal["no_admitida"] = Field(default="no_admitida", alias="tipo")
    key: str = Field(alias="clave")
    label: str = Field(alias="etiqueta")
    order: float | None = Field(alias="orden")
    reason: str = Field(
        alias="motivo", description="Qué escala exige la medida y cuál tiene la variable."
    )
    admitted_scales: list[MeasurementScale] = Field(
        alias="escalasAdmitidas", description="Escalas que admite la medida (Tabla 16)."
    )


class MeasureFailed(ResponseModel):
    """Una medida cuyo cálculo ha fallado; las demás se devuelven igualmente (RNF-FIA-03)."""

    kind: Literal["fallida"] = Field(default="fallida", alias="tipo")
    key: str = Field(alias="clave")
    label: str = Field(alias="etiqueta")
    order: float | None = Field(alias="orden")
    reason: str = Field(
        alias="motivo",
        description="Mensaje genérico con el identificador de la petición; sin detalles internos.",
    )


class FrequencyMode(StrEnum):
    """Cómo se forman las clases de una tabla de frecuencias (RF-FRE-02, RF-FRE-03)."""

    BY_VALUE = "por_valores"
    BY_INTERVAL = "por_intervalos"


class FrequencyRow(ResponseModel):
    """Una fila de la tabla de frecuencias (RF-FRE-01)."""

    label: str = Field(
        alias="etiqueta",
        description="La categoría, o el intervalo con su cierre: [Lᵢ, Uᵢ), y [Lₖ, Uₖ] el último (RF-FRE-05).",
    )
    lower: float | None = Field(
        alias="limiteInferior", description="null en las tablas por valores."
    )
    upper: float | None = Field(
        alias="limiteSuperior", description="null en las tablas por valores."
    )
    midpoint: float | None = Field(
        alias="marcaClase", description="Punto medio del intervalo; null en las tablas por valores."
    )
    absolute: int = Field(alias="frecuenciaAbsoluta", description="fᵢ")
    relative: float = Field(alias="frecuenciaRelativa", description="hᵢ, con toda su precisión.")
    cumulative_absolute: int = Field(alias="frecuenciaAbsolutaAcumulada", description="Fᵢ")
    cumulative_relative: float = Field(
        alias="frecuenciaRelativaAcumulada", description="Hᵢ, con toda su precisión."
    )
    relative_presented: str = Field(
        alias="frecuenciaRelativaPresentada", description="hᵢ con cuatro decimales."
    )
    cumulative_relative_presented: str = Field(
        alias="frecuenciaRelativaAcumuladaPresentada", description="Hᵢ con cuatro decimales."
    )


class FrequencyTableResult(ResponseModel):
    """Tabla de frecuencias de una variable (RF-FRE-01 a RF-FRE-07, Anexo A.4)."""

    kind: Literal["tabla_frecuencias"] = Field(default="tabla_frecuencias", alias="tipo")
    key: Literal["tabla_frecuencias"] = Field(default="tabla_frecuencias", alias="clave")
    label: str = Field(alias="etiqueta")
    mode: FrequencyMode = Field(alias="modo")
    interval_rule: IntervalRule | None = Field(
        alias="reglaIntervalos", description="Regla aplicada; null en las tablas por valores."
    )
    class_width: float | None = Field(alias="amplitud")
    lower_bound: float | None = Field(
        alias="limiteInferior", description="Límite inferior de la primera clase."
    )
    classes: list[FrequencyRow] = Field(
        alias="clases",
        description=(
            "En las ordinales, en el orden declarado (RF-FRE-06); en las nominales, por "
            "frecuencia descendente; en las métricas, en orden ascendente."
        ),
    )
    total_relative_presented: str = Field(
        alias="totalRelativoPresentado", description="Total de las relativas: siempre 1.0000."
    )
    rounding_note: str | None = Field(
        alias="notaRedondeo",
        description="Constancia del ajuste cuando las relativas redondeadas no suman 1 (RF-FRE-07).",
    )
    valid_n: int = Field(alias="nValido")
    missing_n: int = Field(alias="nOmitido")
    warnings: list[str] = Field(alias="advertencias")
    explanation: ExplanationBlock = Field(alias="explicacion")


class BoxPlotPresentation(ResponseModel):
    """Los elementos del diagrama de caja con los decimales del convenio."""

    q1: str
    median: str = Field(alias="mediana")
    q3: str
    iqr: str = Field(alias="ric")
    lower_fence: str | None = Field(alias="valladoInferior")
    upper_fence: str | None = Field(alias="valladoSuperior")
    lower_whisker: str = Field(alias="bigoteInferior")
    upper_whisker: str = Field(alias="bigoteSuperior")
    outliers: list[str] = Field(alias="atipicos")


class BoxPlotResult(ResponseModel):
    """Diagrama de caja de una variable métrica (Anexo A.5, RF-GRA-05)."""

    kind: Literal["diagrama_caja"] = Field(default="diagrama_caja", alias="tipo")
    key: Literal["diagrama_caja"] = Field(default="diagrama_caja", alias="clave")
    label: str = Field(alias="etiqueta")
    q1: float
    median: float = Field(alias="mediana")
    q3: float
    iqr: float = Field(alias="ric")
    lower_fence: float | None = Field(
        alias="valladoInferior", description="Q1 − k·RIC; null con la detección desactivada."
    )
    upper_fence: float | None = Field(
        alias="valladoSuperior", description="Q3 + k·RIC; null con la detección desactivada."
    )
    lower_whisker: float = Field(
        alias="bigoteInferior", description="Dato observado más bajo dentro del vallado."
    )
    upper_whisker: float = Field(
        alias="bigoteSuperior", description="Dato observado más alto dentro del vallado."
    )
    outliers: list[float] = Field(
        alias="atipicos",
        description="Valores fuera de los vallados, ordenados; no se excluyen de nada.",
    )
    outlier_rule: OutlierRule = Field(alias="criterioAtipicos")
    presented: BoxPlotPresentation = Field(alias="presentados")
    valid_n: int = Field(alias="nValido")
    missing_n: int = Field(alias="nOmitido")
    warnings: list[str] = Field(alias="advertencias")
    explanation: ExplanationBlock = Field(alias="explicacion")


class OrdinalBoxPlotResult(ResponseModel):
    """Diagrama de caja de una variable ordinal: sin vallados ni atípicos (Anexo A.5)."""

    kind: Literal["diagrama_caja_ordinal"] = Field(default="diagrama_caja_ordinal", alias="tipo")
    key: Literal["diagrama_caja"] = Field(default="diagrama_caja", alias="clave")
    label: str = Field(alias="etiqueta")
    categories: list[str] = Field(
        alias="categorias", description="Orden declarado, para dibujar el eje."
    )
    q1: str
    median: str = Field(alias="mediana")
    q3: str
    lower_whisker: str = Field(alias="bigoteInferior", description="Categoría mínima observada.")
    upper_whisker: str = Field(alias="bigoteSuperior", description="Categoría máxima observada.")
    valid_n: int = Field(alias="nValido")
    missing_n: int = Field(alias="nOmitido")
    warnings: list[str] = Field(alias="advertencias")
    explanation: ExplanationBlock = Field(alias="explicacion")


AnalysisItem = Annotated[
    MeasureComputed
    | FrequencyTableResult
    | BoxPlotResult
    | OrdinalBoxPlotResult
    | MeasureNotComputable
    | MeasureNotAdmitted
    | MeasureFailed,
    Field(discriminator="kind"),
]


class VariableAnalysis(ResponseModel):
    """Los resultados de una variable, uno por medida pedida y en el mismo orden."""

    name: str = Field(alias="nombre")
    scale: MeasurementScale = Field(alias="escala")
    valid_n: int = Field(alias="nValido")
    missing_n: int = Field(alias="nOmitido")
    results: list[AnalysisItem] = Field(alias="resultados")


class Analysis(ResponseModel):
    """Un análisis registrado, con sus resultados y su explicación (CU-04)."""

    id: ResourceId = Field(
        description=(
            "Identificador del análisis. Se deriva del contenido: los mismos datos con la "
            "misma petición dan el mismo análisis (RF-API-04)."
        )
    )
    dataset_id: ResourceId = Field(alias="conjuntoId")
    engine_version: str = Field(alias="motorVersion", description="Versión del motor (RF-API-02).")
    created_at: datetime = Field(alias="creadoEn")
    options: CalculationOptions = Field(
        alias="opciones", description="Convenios aplicados, completos."
    )
    convention: str = Field(
        alias="convenio", description="Resumen legible del convenio vigente (RF-IUS-03, RF-CAL-05)."
    )
    variables: list[VariableAnalysis]


class StoredAnalysis(Analysis):
    """Un análisis guardado, con la versión vigente del motor para compararla (RF-SES-07)."""

    current_engine_version: str = Field(
        alias="motorVersionVigente",
        description="Si difiere de motorVersion, el análisis se calculó con otra versión del motor.",
    )
