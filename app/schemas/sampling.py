"""Tamaño de muestra y cálculo inverso del margen de error.

Ruta ``POST /api/v1/sample-size`` de la Tabla 14. Requisitos RF-MUE-01 a RF-MUE-09,
Tabla 19, Anexo A.6 y CU-07. No necesita ningún conjunto de datos (RF-MUE-09).

La petición es un único modelo plano: ``calculo`` y ``parametro`` deciden qué datos
son obligatorios y cuáles no intervienen, y cada incoherencia se señala en su campo.
Una unión de modelos lo expresaría en el esquema, pero sus errores llevarían en la
ubicación el nombre de la variante, que no es un campo de la petición.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StrictFloat, StrictInt, ValidationInfo, field_validator, model_validator

from app.schemas.common import (
    EstimationTarget,
    ExplanationBlock,
    RequestModel,
    ResponseModel,
    contract_error,
    fill_omitted,
)
from core.sampling import MAX_CONFIDENCE, MIN_CONFIDENCE

__all__ = [
    "MarginOfErrorResult",
    "SampleSizeRequest",
    "SampleSizeResult",
    "SamplingCalculation",
    "SamplingResult",
]


class SamplingCalculation(StrEnum):
    """Cálculo directo del tamaño o inverso del margen de error (Tabla 19)."""

    SAMPLE_SIZE = "tamano_muestra"
    MARGIN_OF_ERROR = "margen_error"


def _target(info: ValidationInfo) -> EstimationTarget | None:
    target = info.data.get("parameter")
    return target if isinstance(target, EstimationTarget) else None


def _calculation(info: ValidationInfo) -> SamplingCalculation | None:
    calculation = info.data.get("calculation")
    return calculation if isinstance(calculation, SamplingCalculation) else None


class SampleSizeRequest(RequestModel):
    """Datos de un cálculo de muestreo.

    Tamaño de muestra: ``margenError`` y, para una media, ``desviacionTipica``.
    Margen de error: ``tamanoMuestra`` y, para una media, ``desviacionTipica``.
    En ambos, ``tamanoPoblacion`` activa la corrección por población finita.
    """

    calculation: SamplingCalculation = Field(alias="calculo")
    parameter: EstimationTarget = Field(alias="parametro")
    confidence: StrictFloat = Field(
        alias="nivelConfianza",
        description=(
            "Nivel de confianza en tanto por uno, de 0.5 a 0.999 (RF-MUE-02). Los habituales: "
            "0.80, 0.85, 0.90, 0.95, 0.98 y 0.99."
        ),
    )
    margin_of_error: StrictFloat | None = Field(
        default=None,
        alias="margenError",
        description=(
            "Margen de error pedido. En una proporción, en tanto por uno y entre 0 y 1 "
            "(0.05 es un 5 %); en una media, mayor que 0 y en las unidades de la variable."
        ),
    )
    proportion: StrictFloat | None = Field(
        default=None,
        alias="proporcion",
        description=(
            "Proporción estimada, entre 0 y 1. Si se omite se usa 0.5, que maximiza el "
            "tamaño y es la opción más conservadora (RF-MUE-08)."
        ),
    )
    std_dev: StrictFloat | None = Field(
        default=None,
        alias="desviacionTipica",
        description="Desviación típica estimada, mayor que 0. Solo en una media.",
    )
    population_size: StrictInt | None = Field(
        default=None,
        alias="tamanoPoblacion",
        ge=2,
        description="Tamaño N de la población; si se indica, se corrige por población finita (RF-MUE-06).",
    )
    sample_size: StrictInt | None = Field(
        default=None,
        alias="tamanoMuestra",
        description="Tamaño de la muestra disponible, en el cálculo del margen de error.",
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_cross_checked(cls, data: object) -> object:
        return fill_omitted(
            data,
            {
                "margenError": None,
                "proporcion": None,
                "desviacionTipica": None,
                "tamanoMuestra": None,
            },
        )

    @field_validator("confidence")
    @classmethod
    def _confidence_in_range(cls, confidence: float) -> float:
        if not MIN_CONFIDENCE <= confidence <= MAX_CONFIDENCE:
            raise contract_error(
                "fuera_de_rango_cerrado", minimo=MIN_CONFIDENCE, maximo=MAX_CONFIDENCE
            )
        return confidence

    @field_validator("margin_of_error")
    @classmethod
    def _margin_for_sample_size(cls, margin: float | None, info: ValidationInfo) -> float | None:
        calculation, target = _calculation(info), _target(info)
        if calculation is SamplingCalculation.MARGIN_OF_ERROR and margin is not None:
            raise contract_error("no_aplicable")
        if calculation is not SamplingCalculation.SAMPLE_SIZE:
            return margin
        if margin is None:
            raise contract_error("requerido")
        if target is EstimationTarget.PROPORTION and not 0 < margin < 1:
            raise contract_error("fuera_de_rango", minimo=0, maximo=1)
        if target is EstimationTarget.MEAN and margin <= 0:
            raise contract_error("greater_than", gt=0)
        return margin

    @field_validator("proportion")
    @classmethod
    def _proportion_only_for_proportions(
        cls, proportion: float | None, info: ValidationInfo
    ) -> float | None:
        if proportion is None:
            return None
        if _target(info) is EstimationTarget.MEAN:
            raise contract_error("no_aplicable")
        if not 0 < proportion < 1:
            raise contract_error("fuera_de_rango", minimo=0, maximo=1)
        return proportion

    @field_validator("std_dev")
    @classmethod
    def _std_dev_only_for_means(cls, std_dev: float | None, info: ValidationInfo) -> float | None:
        target = _target(info)
        if target is EstimationTarget.PROPORTION and std_dev is not None:
            raise contract_error("no_aplicable")
        if target is EstimationTarget.MEAN:
            if std_dev is None:
                raise contract_error("requerido")
            if std_dev <= 0:
                raise contract_error("greater_than", gt=0)
        return std_dev

    @field_validator("sample_size")
    @classmethod
    def _sample_for_margin(cls, sample: int | None, info: ValidationInfo) -> int | None:
        calculation = _calculation(info)
        if calculation is SamplingCalculation.SAMPLE_SIZE and sample is not None:
            raise contract_error("no_aplicable")
        if calculation is not SamplingCalculation.MARGIN_OF_ERROR:
            return sample
        if sample is None:
            raise contract_error("requerido")
        if sample < 1:
            raise contract_error("greater_than_equal", ge=1)
        population = info.data.get("population_size")
        if population is not None and sample > population:
            raise contract_error("muestra_mayor_que_poblacion")
        return sample


class SampleSizeResult(ResponseModel):
    """Tamaño de muestra necesario: casos M-1 a M-4 de la Tabla 19."""

    calculation: Literal["tamano_muestra"] = Field(default="tamano_muestra", alias="calculo")
    case: Literal["M-1", "M-2", "M-3", "M-4"] = Field(
        alias="caso", description="Caso de la Tabla 19."
    )
    parameter: EstimationTarget = Field(alias="parametro")
    confidence: float = Field(alias="nivelConfianza")
    z: float = Field(
        description="Puntuación z, calculada con la normal inversa (RF-MUE-03, RF-MUE-04)."
    )
    margin_of_error: float = Field(alias="margenError")
    proportion: float | None = Field(
        alias="proporcion", description="Proporción empleada; null en una media."
    )
    proportion_assumed: bool = Field(
        alias="proporcionSupuesta",
        description="true si se ha usado 0.5 por no indicarse (RF-MUE-08).",
    )
    std_dev: float | None = Field(alias="desviacionTipica")
    population_size: int | None = Field(alias="tamanoPoblacion")
    n0: float = Field(description="Tamaño para población infinita, sin redondear.")
    unrounded_n: float = Field(
        alias="nSinRedondear",
        description="Tamaño sin redondear, corregido si hay población (RF-MUE-05).",
    )
    n: int = Field(description="Tamaño exigido: el entero superior (RF-MUE-05).")
    fpc_applied: bool = Field(
        alias="fcpAplicado", description="Si se ha corregido por población finita (RF-MUE-06)."
    )
    fpc: float | None = Field(
        alias="fcp",
        description="Factor √[(N − n)/(N − 1)] con el tamaño exigido; null sin población.",
    )
    warnings: list[str] = Field(
        alias="advertencias", description="Por ejemplo, n > 50 % de N (RF-MUE-07)."
    )
    explanation: ExplanationBlock = Field(alias="explicacion")
    engine_version: str = Field(alias="motorVersion")


class MarginOfErrorResult(ResponseModel):
    """Margen de error alcanzable con una muestra dada: caso M-5 de la Tabla 19."""

    calculation: Literal["margen_error"] = Field(default="margen_error", alias="calculo")
    case: Literal["M-5"] = Field(default="M-5", alias="caso")
    parameter: EstimationTarget = Field(alias="parametro")
    confidence: float = Field(alias="nivelConfianza")
    z: float
    sample_size: int = Field(alias="tamanoMuestra")
    margin_of_error: float = Field(
        alias="margenError", description="Margen alcanzable; en una proporción, en tanto por uno."
    )
    proportion: float | None = Field(alias="proporcion")
    proportion_assumed: bool = Field(alias="proporcionSupuesta")
    std_dev: float | None = Field(alias="desviacionTipica")
    population_size: int | None = Field(alias="tamanoPoblacion")
    fpc_applied: bool = Field(alias="fcpAplicado")
    fpc: float | None = Field(alias="fcp")
    warnings: list[str] = Field(alias="advertencias")
    explanation: ExplanationBlock = Field(alias="explicacion")
    engine_version: str = Field(alias="motorVersion")


SamplingResult = Annotated[
    SampleSizeResult | MarginOfErrorResult,
    Field(discriminator="calculation"),
]
