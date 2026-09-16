"""Cuerpo de error común a toda la interfaz: ``{codigo, mensaje, detalles}`` (RF-API-03)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["ErrorBody", "ErrorDetail"]


class ErrorDetail(BaseModel):
    """Localiza un problema en los datos de entrada, sin repetir el valor recibido.

    El problema se sitúa por campo, con ``ubicacion``, y además por fila y columna
    cuando está en los datos tabulares, que es como lo busca quien los escribió
    (RF-IUS-07).
    """

    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    location: list[str | int] = Field(
        alias="ubicacion",
        description="Ruta del campo afectado, por ejemplo ['body', 'filas', 8].",
    )
    row: int | None = Field(
        default=None,
        alias="fila",
        description="Fila de los datos, contada desde 1 sin el encabezado; null si no procede.",
    )
    column: str | None = Field(
        default=None,
        alias="columna",
        description="Nombre de la columna de los datos; null si no procede.",
    )
    type: str = Field(alias="tipo", description="Tipo de problema, estable y apto para programas.")
    message: str = Field(alias="mensaje", description="Descripción del problema, en español.")


class ErrorBody(BaseModel):
    """Toda respuesta de error tiene esta forma, sea cual sea su origen."""

    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    code: str = Field(alias="codigo", description="Código estable del error, apto para programas.")
    message: str = Field(
        alias="mensaje", description="Explicación en español, apta para mostrarla."
    )
    details: list[ErrorDetail] = Field(
        alias="detalles",
        description="Problemas concretos en los datos de entrada; vacío si no los hay.",
    )
