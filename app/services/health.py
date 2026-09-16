"""Comprobación de estado de la aplicación y de sus dependencias (RNF-FIA-02).

Cada dependencia es una sonda: una corrutina que termina si la dependencia está
operativa y levanta una excepción si no. Las sondas corren a la vez, cada una con
su plazo, y el fallo de una no impide comprobar las demás.

La respuesta nunca explica el fallo con el mensaje de la excepción, que traería
direcciones internas o nombres de servidores: da un texto genérico. El mensaje
va al registro, que es interno. Es el único sitio donde se registra el mensaje
de una excepción, y es seguro porque las sondas no manejan datos del usuario:
solo hablan con el motor y con el servidor de base de datos.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from app.logging_config import get_logger
from app.resources import text
from app.schemas.health import DependencyReport, HealthReport, HealthStatus
from core.descriptive import mean, variance
from core.models import Scale, Variable
from core.version import ENGINE_VERSION

__all__ = ["DependencyCheck", "EngineCheckError", "check_engine", "run_checks"]

_logger = get_logger(__name__)

Probe = Callable[[], Awaitable[None]]


@dataclass(frozen=True)
class DependencyCheck:
    """Una dependencia y la sonda que la comprueba."""

    name: str
    probe: Probe


class EngineCheckError(RuntimeError):
    """El motor de cálculo no reproduce un resultado conocido."""


async def check_engine() -> None:
    """El motor calcula: media 2 y varianza muestral 1 para 1, 2 y 3.

    No basta con que el paquete se importe. Si algo rompe el cálculo, la
    comprobación de estado debe decirlo antes que el primer usuario.
    """
    values = Variable(name="comprobacion", scale=Scale.METRIC, values=(1.0, 2.0, 3.0))
    if (mean(values).value, variance(values).value) != (2.0, 1.0):
        raise EngineCheckError("el motor no reproduce la media y la varianza de 1, 2 y 3")


async def _run(check: DependencyCheck, timeout: float) -> DependencyReport:
    start = time.perf_counter()
    try:
        await asyncio.wait_for(check.probe(), timeout)
    except Exception as error:  # cualquier fallo de la sonda, plazo incluido, es una caída
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        _logger.warning(
            "dependencia_no_operativa",
            dependency=check.name,
            error_type=type(error).__name__,
            error=str(error),
            duration_ms=duration_ms,
        )
        reason = "fallo_interno" if isinstance(error, EngineCheckError) else "no_responde"
        return DependencyReport(
            name=check.name,
            status=HealthStatus.DOWN,
            duration_ms=duration_ms,
            detail=text("salud", reason),
        )
    return DependencyReport(
        name=check.name,
        status=HealthStatus.UP,
        duration_ms=round((time.perf_counter() - start) * 1000, 2),
        detail=None,
    )


async def run_checks(checks: Sequence[DependencyCheck], timeout: float) -> HealthReport:
    """Ejecuta todas las sondas a la vez. Operativo solo si lo están todas."""
    reports = await asyncio.gather(*(_run(check, timeout) for check in checks))
    overall = (
        HealthStatus.UP if all(r.status is HealthStatus.UP for r in reports) else HealthStatus.DOWN
    )
    return HealthReport(status=overall, engine_version=ENGINE_VERSION, dependencies=list(reports))
