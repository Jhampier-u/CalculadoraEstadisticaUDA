"""Análisis: ``/api/v1/analyses`` (Tabla 14).

Contrato definido en el E-12 e implementado en el E-16. Las rutas son capas finas: leen el
conjunto de la sesión, piden las medidas al núcleo a través de ``app/services/analyses.py`` y
guardan el análisis con ``app/repositories/analyses.py``. Ninguna aritmética estadística ocurre
aquí.

El cálculo es trabajo de CPU, así que corre fuera del bucle de eventos, como la importación.

El lienzo de resultados de la pantalla (E-20) registra sus análisis con la misma función,
:func:`register_analysis`: una tarjeta es el análisis que devolvería esta ruta.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Path, Request, Response
from pymongo.asynchronous.database import AsyncDatabase
from starlette.concurrency import run_in_threadpool

from app.api import API_PREFIX
from app.api.dependencies import Owner, database_of, not_found, now, request_id_of, settings_of
from app.api.examples import (
    ANALYSIS_REQUESTS,
    ANALYSIS_RESPONSES,
    PUNTAJE_ANALYSIS_ID,
    STORED_ANALYSIS_RESPONSES,
)
from app.api.responses import (
    ANALYSIS_NOT_FOUND,
    BODY_DATASET_NOT_FOUND,
    COMMON_RESPONSES,
    DATABASE_UNAVAILABLE,
    success_doc,
    validation_doc,
)
from app.logging_config import get_logger
from app.repositories.analyses import AnalysisRepository
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.schemas.analyses import Analysis, AnalysisRequest, StoredAnalysis, VariableAnalysis
from app.schemas.common import RESOURCE_ID_PATTERN
from app.services.analyses import (
    analysis_document,
    analysis_id,
    build_analysis,
    check_request,
    compute_variables,
    snapshot_bytes,
    stored_analysis,
)
from app.services.datasets import expiry, typed_columns

__all__ = ["register_analysis", "router"]

_logger = get_logger(__name__)

router = APIRouter(prefix=f"{API_PREFIX}/analyses", tags=["Análisis"], responses=COMMON_RESPONSES)

AnalysisId = Annotated[
    str,
    Path(
        alias="id",
        pattern=RESOURCE_ID_PATTERN,
        description="Identificador del análisis.",
        openapi_examples={
            "puntaje": {"summary": "Análisis de Puntaje", "value": PUNTAJE_ANALYSIS_ID}
        },
    ),
]


@router.post(
    "",
    status_code=201,
    response_model=Analysis,
    summary="Ejecutar un análisis",
    description=(
        "Calcula varias medidas de varias variables en una sola petición y devuelve una "
        "tabla de medidas por variable (RF-CAL-02), cada medida con su explicación: "
        "definición, fórmula, convenio, sustitución numérica, referencia y lo que daría "
        "el convenio alternativo (RF-EXP-02, RF-EXP-05). Además de las medidas de la "
        "Tabla 16 admite tabla_frecuencias y diagrama_caja.\n\n"
        "Cada medida pedida produce un resultado, en el mismo orden: calculada, no "
        "calculable con su motivo (RF-CAL-12), no admitida por la escala con su motivo "
        "(RF-CAL-03) o fallida (RNF-FIA-03). Un rechazo o un fallo no impide devolver "
        "las demás.\n\n"
        "El análisis queda registrado (CU-04) con los convenios y la versión del motor, y "
        "caduca con su conjunto de datos. Su identificador se deriva del contenido, así que "
        "repetir la petición con los mismos datos devuelve la misma respuesta y no crea nada "
        "nuevo (RF-API-04). Solo lo ve la sesión que lo pidió (RF-SES-10)."
    ),
    responses={
        **success_doc(201, "Análisis calculado y registrado.", ANALYSIS_RESPONSES, location=True),
        **BODY_DATASET_NOT_FOUND,
        **validation_doc("percentil_sin_orden", "variable_inexistente"),
        **DATABASE_UNAVAILABLE,
    },
)
async def run_analysis(
    request: Request,
    response: Response,
    body: Annotated[AnalysisRequest, Body(openapi_examples=ANALYSIS_REQUESTS)],
    owner: Owner,
) -> Analysis:
    db = await database_of(request)
    stored = await DatasetRepository(db).get(body.dataset_id, owner, now=now())
    if stored is None:
        raise not_found("conjunto_inexistente", ["body", "conjuntoId"])
    analysis = await register_analysis(request, db, stored, body, owner=owner)
    response.headers["Location"] = f"{API_PREFIX}/analyses/{analysis.id}"
    return analysis


async def register_analysis(
    request: Request,
    database: AsyncDatabase[dict[str, Any]],
    stored: StoredDataset,
    body: AnalysisRequest,
    *,
    owner: str,
) -> Analysis:
    """Calcula el análisis de un conjunto y lo registra en la sesión (CU-04, RF-API-04).

    Raises:
        ApiError: 422 si pide variables que el conjunto no tiene o medidas que no existen.
    """
    check_request(body, [column.name for column in stored.document.columns])
    identifier = analysis_id(body, owner=owner, dataset_modified_at=stored.document.modified_at)
    created_at = now()
    variables, analysis, snapshot = await run_in_threadpool(
        _computed,
        body,
        stored,
        analysis_id=identifier,
        created_at=created_at,
        request_id=request_id_of(request),
    )
    # Caduca con su conjunto; sobre la copia de los datos de un análisis guardado, que no caduca,
    # a las 24 horas de calcularse: solo se conserva lo que se guarda (decisión 16 del E-28).
    expires_at = stored.document.expires_at or expiry(created_at, settings_of(request))
    document = analysis_document(
        body,
        owner=owner,
        created_at=created_at,
        expires_at=expires_at,
        dataset_modified_at=stored.document.modified_at,
    )
    saved = await AnalysisRepository(database).save(identifier, document, snapshot)
    _logger.info(
        "analisis_registrado",
        variables=len(body.variables),
        medidas=sum(len(variable.results) for variable in variables),
        fallidas=sum(
            result.kind == "fallida" for variable in variables for result in variable.results
        ),
    )
    return analysis.model_copy(update={"created_at": saved.created_at})


def _computed(
    body: AnalysisRequest,
    stored: StoredDataset,
    *,
    analysis_id: str,
    created_at: datetime,
    request_id: str,
) -> tuple[list[VariableAnalysis], Analysis, bytes]:
    """Leer las variables, calcular y escribir la instantánea: trabajo de CPU, fuera del bucle de
    eventos (RNF-REN-06)."""
    variables = compute_variables(
        body, typed_columns(stored, body.variables), request_id=request_id
    )
    analysis = build_analysis(body, variables, analysis_id=analysis_id, created_at=created_at)
    return variables, analysis, snapshot_bytes(analysis)


@router.get(
    "/{id}",
    response_model=StoredAnalysis,
    summary="Recuperar un análisis guardado",
    description=(
        "Devuelve el análisis tal como se registró: los mismos resultados con los "
        "convenios de entonces (RF-SES-06). Si la versión del motor ha cambiado desde "
        "entonces, motorVersion y motorVersionVigente difieren, y el cliente puede "
        "ofrecer recalcularlo (RF-SES-07). Solo lo ve la sesión que lo pidió (RF-SES-10)."
    ),
    responses={
        **success_doc(200, "El análisis guardado.", STORED_ANALYSIS_RESPONSES),
        **ANALYSIS_NOT_FOUND,
        **validation_doc("identificador"),
        **DATABASE_UNAVAILABLE,
    },
)
async def get_analysis(request: Request, analysis_id: AnalysisId, owner: Owner) -> StoredAnalysis:
    stored = await AnalysisRepository(await database_of(request)).get(analysis_id, owner, now=now())
    if stored is None:
        raise not_found("analisis_inexistente", ["path", "id"])
    return stored_analysis(stored.snapshot, created_at=stored.document.created_at)
