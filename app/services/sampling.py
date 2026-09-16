"""Tamaño de muestra y margen de error: de la petición al núcleo (E-16, CU-07, Tabla 19).

El esquema de la petición ya comprueba qué datos exige cada cálculo y sus rangos. Lo único
que puede rechazar todavía el núcleo es un resultado que no cabe en doble precisión, como un
tamaño de muestra con un margen de error diminuto (Tabla 31): se responde 422 con su motivo.
"""

from __future__ import annotations

from app.errors import ApiError
from app.resources import text
from app.schemas.common import EstimationTarget
from app.schemas.errors import ErrorDetail
from app.schemas.sampling import (
    MarginOfErrorResult,
    SampleSizeRequest,
    SampleSizeResult,
    SamplingCalculation,
)
from app.services.results import margin_of_error_result, sample_size_result
from core import sampling
from core.models import DomainError

__all__ = ["sampling_result"]


def sampling_result(body: SampleSizeRequest) -> SampleSizeResult | MarginOfErrorResult:
    """El tamaño de muestra (M-1 a M-4) o el margen de error (M-5) que pide la petición.

    Raises:
        ApiError: 422, si el resultado no es representable en doble precisión.
    """
    proportion = body.parameter is EstimationTarget.PROPORTION
    assumed = proportion and body.proportion is None
    try:
        if body.calculation is SamplingCalculation.SAMPLE_SIZE:
            assert body.margin_of_error is not None
            if proportion:
                size = sampling.sample_size_for_proportion(
                    confidence=body.confidence,
                    margin_of_error=body.margin_of_error,
                    proportion=body.proportion,
                    population_size=body.population_size,
                )
            else:
                assert body.std_dev is not None
                size = sampling.sample_size_for_mean(
                    confidence=body.confidence,
                    margin_of_error=body.margin_of_error,
                    std_dev=body.std_dev,
                    population_size=body.population_size,
                )
            return sample_size_result(size, proportion_assumed=assumed)

        assert body.sample_size is not None
        if proportion:
            margin = sampling.margin_of_error_for_proportion(
                confidence=body.confidence,
                sample_size=body.sample_size,
                proportion=body.proportion,
                population_size=body.population_size,
            )
        else:
            assert body.std_dev is not None
            margin = sampling.margin_of_error_for_mean(
                confidence=body.confidence,
                sample_size=body.sample_size,
                std_dev=body.std_dev,
                population_size=body.population_size,
            )
        return margin_of_error_result(margin, proportion_assumed=assumed)
    except DomainError as error:
        detail = ErrorDetail(
            location=["body"], type="resultado_no_representable", message=str(error)
        )
        raise ApiError(422, "validacion", text("errores", "validacion"), [detail]) from None
