"""Respuesta de la comprobación de estado, ``GET /api/v1/health`` (RNF-FIA-02)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["DependencyReport", "HealthReport", "HealthStatus"]


class HealthStatus(StrEnum):
    UP = "operativo"
    DOWN = "no_operativo"


class DependencyReport(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    name: str = Field(alias="nombre", description="Dependencia comprobada.")
    status: HealthStatus = Field(alias="estado")
    duration_ms: float = Field(alias="duracionMs", description="Duración de la comprobación.")
    detail: str | None = Field(
        alias="detalle",
        description="Por qué no está operativa, sin datos internos del servidor.",
    )


class HealthReport(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    status: HealthStatus = Field(
        alias="estado",
        description="Operativo solo si lo están todas las dependencias.",
    )
    engine_version: str = Field(alias="motorVersion", description="Versión del motor de cálculo.")
    dependencies: list[DependencyReport] = Field(alias="dependencias")
