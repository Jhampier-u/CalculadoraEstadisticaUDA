"""Tamaño de muestra: ``/api/v1/sample-size`` (Tabla 14).

Contrato definido en el E-12 e implementado en el E-16. No usa la base de datos ni la
sesión: el cálculo solo depende de los datos de la petición (RF-MUE-09).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body

from app.api import API_PREFIX
from app.api.examples import SAMPLE_SIZE_REQUESTS, SAMPLE_SIZE_RESPONSES
from app.api.responses import COMMON_RESPONSES, success_doc, validation_doc
from app.schemas.sampling import (
    MarginOfErrorResult,
    SampleSizeRequest,
    SampleSizeResult,
    SamplingResult,
)
from app.services.sampling import sampling_result

__all__ = ["router"]

router = APIRouter(prefix=API_PREFIX, tags=["Muestreo"], responses=COMMON_RESPONSES)


@router.post(
    "/sample-size",
    response_model=SamplingResult,
    summary="Calcular el tamaño de muestra o el margen de error",
    description=(
        "Resuelve los cinco casos de la Tabla 19: el tamaño de muestra para estimar una "
        "proporción o una media, con población infinita o de tamaño N, y el margen de "
        "error alcanzable con una muestra dada (Anexo A.6). La puntuación z se calcula "
        "con la normal inversa, no se lee de una tabla (RF-MUE-03); el tamaño se redondea "
        "al entero superior y se devuelve también sin redondear (RF-MUE-05). No necesita "
        "ningún conjunto de datos (RF-MUE-09) ni modifica nada en el servidor (RF-API-04). "
        "Un resultado que no cabe en doble precisión se rechaza con su motivo."
    ),
    responses={
        **success_doc(200, "El resultado, con el caso de la Tabla 19.", SAMPLE_SIZE_RESPONSES),
        **validation_doc("margen_cero", "no_representable"),
    },
)
async def calculate_sample_size(
    body: Annotated[SampleSizeRequest, Body(openapi_examples=SAMPLE_SIZE_REQUESTS)],
) -> SampleSizeResult | MarginOfErrorResult:
    return sampling_result(body)
