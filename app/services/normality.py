"""Prueba de normalidad: de la petición a los resultados por variable (Anexo A.8, ERS v1.8).

Como el de análisis, el servicio no calcula nada: pide cada prueba al núcleo
(:func:`core.normality.normality_test`) y el gráfico Q-Q (:func:`core.normality.qq_plot`), y viste
lo que devuelven con los esquemas de la interfaz. Antes pregunta a la matriz de compatibilidad
(:func:`core.compatibility.check_normality`): una variable que no es métrica se rechaza con su
motivo, en su posición de la petición, y no se calcula nada.

No guarda nada: como un gráfico, el resultado solo depende del conjunto y de la petición
(RF-API-04).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

from app.errors import ApiError
from app.resources import text
from app.schemas.common import API_REJECTION_KIND
from app.schemas.errors import ErrorDetail
from app.schemas.normality import (
    NormalityRequest,
    NormalityResponse,
    NormalityTestResult,
    NormalityVariableResult,
    QQPlotData,
)
from app.services.presentation import present_number
from app.services.results import explanation_block
from core.compatibility import check_normality
from core.models import Variable
from core.normality import NormalityTest, normality_test, qq_plot, recommended_tests
from core.scales import TypedVariable
from core.version import ENGINE_VERSION

__all__ = [
    "check_normality_request",
    "normality_id",
    "normality_response",
    "normality_test_result",
]

_IDENTITY_FORMAT: Final = "ce-uda-normalidad/1"


def normality_id(body: NormalityRequest, *, dataset_modified_at: datetime) -> str:
    """El identificador de una prueba de normalidad, derivado de su contenido (RF-OUT-04).

    Como un gráfico (:func:`app.services.charts.chart_id`), la prueba no se registra: la ruta no
    escribe nada (RF-API-04). Su identificador, el que llevan sus exportaciones, es la huella
    SHA-256 de la petición completa, de la última modificación del conjunto y de la versión del
    motor: la misma petición sobre los mismos datos da siempre el mismo.
    """
    identity = {
        "formato": _IDENTITY_FORMAT,
        "motorVersion": ENGINE_VERSION,
        "conjuntoModificadoEn": dataset_modified_at.astimezone(UTC).isoformat(
            timespec="milliseconds"
        ),
        "peticion": body.model_dump(mode="json", by_alias=True),
    }
    canonical = json.dumps(
        identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def check_normality_request(body: NormalityRequest, variables: Mapping[str, TypedVariable]) -> None:
    """Rechaza las variables que el conjunto no tiene y las que no son métricas.

    Las tres pruebas admiten las mismas escalas, así que basta preguntar por una.

    Raises:
        ApiError: 422, con un detalle por cada variable rechazada, en su posición de la petición.
    """
    details: list[ErrorDetail] = []
    for index, name in enumerate(body.variables):
        location: list[str | int] = ["body", "variables", index]
        typed = variables.get(name)
        if typed is None:
            details.append(
                ErrorDetail(
                    location=location,
                    type="variable_inexistente",
                    message=text("validacion", "variable_inexistente"),
                )
            )
            continue
        rejection = check_normality(body.tests[0], typed.variable)
        if rejection is not None:
            details.append(
                ErrorDetail(
                    location=location,
                    column=name,
                    type=API_REJECTION_KIND[rejection.kind],
                    message=rejection.reason,
                )
            )
    if details:
        raise ApiError(422, "validacion", text("errores", "validacion"), details)


def _presented(value: float | None, decimals: int) -> str | None:
    return None if value is None else present_number(value, decimals)


def normality_test_result(result: NormalityTest, decimals: int) -> NormalityTestResult:
    """Una prueba del núcleo con los nombres del contrato y sus valores presentados."""
    return NormalityTestResult(
        test=result.key,
        name=result.label,
        symbol=result.statistic_symbol,
        statistic=result.statistic,
        adjusted_statistic=result.adjusted_statistic,
        p_value=result.p_value,
        presented_statistic=_presented(result.statistic, decimals),
        presented_p_value=_presented(result.p_value, decimals),
        alpha=result.alpha,
        rejects_normality=result.rejects_normality,
        conclusion=result.conclusion,
        recommended=result.recommended,
        valid_n=result.used_n,
        missing_n=result.missing_n,
        mean=result.mean,
        std_dev=result.std_dev,
        warnings=list(result.warnings),
        not_computable_reason=result.not_computable_reason,
        explanation=explanation_block(result.explanation),
        engine_version=result.engine_version,
    )


def _qq(variable: Variable) -> QQPlotData | None:
    plot = qq_plot(variable)
    if plot is None:
        return None
    return QQPlotData(
        theoretical=list(plot.theoretical),
        observed=list(plot.observed),
        intercept=plot.intercept,
        slope=plot.slope,
        line_x=list(plot.line_x),
        line_y=list(plot.line_y),
        explanation=explanation_block(plot.explanation),
    )


def normality_response(
    body: NormalityRequest, variables: Mapping[str, TypedVariable]
) -> NormalityResponse:
    """Las pruebas pedidas de cada variable, en el orden de la petición, con su gráfico Q-Q.

    Raises:
        ApiError: 422 si pide variables que el conjunto no tiene o que no son métricas.
    """
    check_normality_request(body, variables)
    results: list[NormalityVariableResult] = []
    for name in body.variables:
        variable = variables[name].variable
        results.append(
            NormalityVariableResult(
                variable=name,
                recommended_tests=list(recommended_tests(variable.valid_n)),
                results=[
                    normality_test_result(normality_test(variable, key), body.decimals)
                    for key in body.tests
                ],
                qq=_qq(variable),
            )
        )
    return NormalityResponse(
        dataset_id=body.dataset_id, engine_version=ENGINE_VERSION, variables=results
    )
