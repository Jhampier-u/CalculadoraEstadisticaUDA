"""Prueba de normalidad: ``/api/v1/normality`` (Tabla 14, ERS v1.8).

La pidió el solicitante en la reunión de avance del 30 de septiembre de 2026. Como un gráfico, lee
el conjunto de la sesión y no guarda nada (RF-API-04): el resultado solo depende de los datos y de
la petición. Las pruebas las calcula el núcleo (``core/normality.py``) a través de
``app/services/normality.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Body, Request
from starlette.concurrency import run_in_threadpool

from app.api import API_PREFIX
from app.api.dependencies import Owner, database_of, not_found, now
from app.api.examples import NORMALITY_REQUESTS, NORMALITY_RESPONSES
from app.api.responses import (
    BODY_DATASET_NOT_FOUND,
    COMMON_RESPONSES,
    success_doc,
    validation_doc,
)
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.schemas.normality import NormalityRequest, NormalityResponse
from app.services.datasets import typed_columns
from app.services.normality import normality_response

__all__ = ["router"]

router = APIRouter(prefix=API_PREFIX, tags=["Normalidad"], responses=COMMON_RESPONSES)


@router.post(
    "/normality",
    response_model=NormalityResponse,
    summary="Probar si los datos de una variable siguen una distribución normal",
    description=(
        "Aplica a cada variable métrica las pruebas pedidas: Anderson-Darling, Kolmogórov-Smirnov "
        "con la corrección de Lilliefors y Shapiro-Wilk (Anexo A.8). Cada variable se prueba por "
        "separado, sin agrupar. Cada prueba trae su estadístico, su valor p y la conclusión con "
        "α = 0.05 —si p < 0.05, se rechaza la normalidad—, con la media, la desviación típica y n "
        "de la muestra y su explicación: definición, fórmula, criterio, sustitución numérica y "
        "referencia (RF-EXP-02). Con cada variable van los puntos de su gráfico Q-Q normal.\n\n"
        "Las tres pruebas se ofrecen siempre y el resultado dice si es la recomendada para su n: "
        "Anderson-Darling con más de 30 datos, Kolmogórov-Smirnov con más de 50 y Shapiro-Wilk con "
        "menos de 50. Una prueba fuera de su dominio matemático —Shapiro-Wilk necesita entre 3 y "
        "5000 datos; Anderson-Darling, al menos 8; Kolmogórov-Smirnov, al menos 5— o sobre datos "
        "sin variación no es calculable y dice por qué (RF-CAL-12). Una variable que no es métrica "
        "se rechaza con su motivo. No modifica nada en el servidor (RF-API-04)."
    ),
    responses={
        **success_doc(
            200, "Las pruebas de cada variable, con su gráfico Q-Q.", NORMALITY_RESPONSES
        ),
        **BODY_DATASET_NOT_FOUND,
        **validation_doc("normalidad_de_facultad", "variable_inexistente"),
    },
)
async def run_normality_tests(
    request: Request,
    body: Annotated[NormalityRequest, Body(openapi_examples=NORMALITY_REQUESTS)],
    owner: Owner,
) -> NormalityResponse:
    stored = await DatasetRepository(await database_of(request)).get(
        body.dataset_id, owner, now=now()
    )
    if stored is None:
        raise not_found("conjunto_inexistente", ["body", "conjuntoId"])
    # Leer las variables y calcular las pruebas es trabajo de CPU (RNF-REN-06).
    return await run_in_threadpool(_normality, body, stored, body.variables)


def _normality(
    body: NormalityRequest, stored: StoredDataset, names: Sequence[str]
) -> NormalityResponse:
    return normality_response(body, typed_columns(stored, names))
