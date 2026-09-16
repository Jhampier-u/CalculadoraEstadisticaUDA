"""Exportación de resultados a PDF, XLSX, PNG y SVG.

Ruta ``POST /api/v1/exports/{formato}`` de la Tabla 14. Requisitos RF-OUT-01 a
RF-OUT-07, RF-EXP-07 y RF-IMP-11.

Una exportación reúne tarjetas del lienzo: análisis ya registrados, que se citan por
su identificador, y gráficos o cálculos de muestreo, que se describen con la misma
petición que los generó. Como todo cálculo es determinista, el servidor los vuelve a
generar y el documento coincide con lo mostrado en pantalla (RF-OUT-05, RF-GRA-06).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, StrictBool, ValidationInfo, field_validator, model_validator

from app.schemas.charts import ChartRequest
from app.schemas.common import RequestModel, ResourceId, contract_error, fill_omitted
from app.schemas.sampling import SampleSizeRequest

__all__ = ["EXPORT_MEDIA_TYPES", "ExportFormat", "ExportItem", "ExportRequest"]


class ExportFormat(StrEnum):
    """Formatos de exportación (Tabla 13, zona G)."""

    PDF = "pdf"
    XLSX = "xlsx"
    PNG = "png"
    SVG = "svg"


EXPORT_MEDIA_TYPES = {
    ExportFormat.PDF: "application/pdf",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ExportFormat.PNG: "image/png",
    ExportFormat.SVG: "image/svg+xml",
}
"""Tipo de contenido de la respuesta de cada formato."""

_CONTENT_FIELD = {"analisis": "analysis_id", "grafico": "chart", "muestra": "sampling"}


class ExportItem(RequestModel):
    """Una tarjeta del lienzo que entra en el documento.

    Lleva el campo de su tipo y ningún otro: ``analisisId`` en un análisis, ``grafico``
    en un gráfico y ``muestra`` en un cálculo de muestreo.
    """

    kind: Literal["analisis", "grafico", "muestra"] = Field(alias="tipo")
    analysis_id: ResourceId | None = Field(
        default=None, alias="analisisId", description="Análisis registrado."
    )
    chart: ChartRequest | None = Field(
        default=None, alias="grafico", description="Petición del gráfico."
    )
    sampling: SampleSizeRequest | None = Field(
        default=None, alias="muestra", description="Petición del cálculo de muestreo."
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_contents(cls, data: object) -> object:
        return fill_omitted(data, {"analisisId": None, "grafico": None, "muestra": None})

    @field_validator("analysis_id", "chart", "sampling")
    @classmethod
    def _content_matches_kind(cls, content: object, info: ValidationInfo) -> object:
        kind = info.data.get("kind")
        if kind is None:
            return content
        belongs = _CONTENT_FIELD[kind] == info.field_name
        if belongs and content is None:
            raise contract_error("elemento_sin_contenido")
        if not belongs and content is not None:
            raise contract_error("elemento_con_contenido_ajeno")
        return content


class ExportRequest(RequestModel):
    """Qué exportar. El formato va en la ruta.

    PNG y SVG exportan exactamente un gráfico (RF-OUT-03); XLSX necesita al menos un
    análisis (RF-OUT-02); las explicaciones solo se incluyen en PDF (RF-EXP-07). Todo
    documento lleva la fecha y hora de generación, la versión del motor y los
    identificadores de los análisis que contiene (RF-OUT-04).
    """

    items: list[ExportItem] = Field(
        alias="elementos", min_length=1, description="Tarjetas que se exportan, en su orden."
    )
    include_explanations: StrictBool = Field(
        default=False,
        alias="incluirExplicaciones",
        description="Incluir la explicación de cada resultado (RF-EXP-07). Solo en PDF.",
    )
