"""``GET /api/v1/health``: estado del servicio y de sus dependencias (Tabla 14, RNF-FIA-02)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api import API_PREFIX
from app.api.responses import COMMON_RESPONSES
from app.schemas.health import HealthReport, HealthStatus
from app.services.health import run_checks

__all__ = ["router"]

router = APIRouter(prefix=API_PREFIX, tags=["Estado"], responses=COMMON_RESPONSES)


@router.get(
    "/health",
    response_model=HealthReport,
    summary="Comprobación de estado",
    description=(
        "Comprueba el motor de cálculo y la base de datos, con las credenciales de la "
        "aplicación. Responde 200 si todo está operativo y 503 si alguna dependencia no lo "
        "está, con el estado de cada una. Es la que consulta la comprobación de estado del "
        "contenedor: tras varios fallos seguidos, el vigilante del contenedor termina la "
        "aplicación para que se reinicie."
    ),
    responses={
        503: {"model": HealthReport, "description": "Alguna dependencia no está operativa."}
    },
)
async def health(request: Request, response: Response) -> HealthReport:
    report = await run_checks(request.app.state.health_checks, request.app.state.health_timeout)
    if report.status is HealthStatus.DOWN:
        response.status_code = 503
    return report
