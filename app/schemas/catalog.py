"""Catálogo de estadísticos y de gráficos, con lo que admite cada escala.

Ruta ``GET /api/v1/catalog`` de la Tabla 14. Es la fuente del panel de explicación,
del glosario y del selector de medidas (RF-EXP-06, RF-IUS-04). Su contenido editorial
vive en la colección ``catalogo_estadisticos`` y lo edita el administrador (Tabla 22);
las escalas admitidas proceden de la matriz de compatibilidad del núcleo (E-14).
"""

from __future__ import annotations

from pydantic import Field

from app.schemas.common import ChartAdmission, ChartKind, MeasurementScale, ResponseModel

__all__ = ["Catalog", "CatalogChart", "CatalogMeasure", "ChartAdmissionByScale"]


class CatalogMeasure(ResponseModel):
    """Una medida del catálogo (Tabla 16)."""

    key: str = Field(alias="clave", description="Clave con la que se pide en un análisis.")
    name: str = Field(alias="nombre")
    definition: str = Field(alias="definicion", description="Qué es, en lenguaje llano.")
    formula_latex: str = Field(
        alias="formulaLatex",
        description=(
            "Fórmula del Anexo A con los convenios por defecto. La explicación de cada "
            "resultado da la del convenio con que se calculó."
        ),
    )
    admitted_scales: list[MeasurementScale] = Field(
        alias="escalasAdmitidas",
        description="Escalas en las que la medida tiene sentido (Tabla 16).",
    )
    reference: str = Field(alias="referencia", description="Referencia bibliográfica del Anexo A.")


class ChartAdmissionByScale(ResponseModel):
    """Qué admite un gráfico en cada escala (Tabla 18)."""

    metric: ChartAdmission = Field(alias="metrica")
    ordinal: ChartAdmission
    nominal: ChartAdmission


class CatalogChart(ResponseModel):
    """Un tipo de gráfico del catálogo (Tabla 18)."""

    kind: ChartKind = Field(alias="tipo")
    name: str = Field(alias="nombre")
    admission: ChartAdmissionByScale = Field(alias="admision")
    conditions: str = Field(
        alias="condiciones", description="Condiciones y advertencias de la Tabla 18."
    )


class Catalog(ResponseModel):
    """El catálogo completo."""

    measures: list[CatalogMeasure] = Field(alias="medidas")
    charts: list[CatalogChart] = Field(alias="graficos")
