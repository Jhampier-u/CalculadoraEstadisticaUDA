"""El catálogo de estadísticos que sirve la interfaz (``GET /api/v1/catalog``, RF-EXP-06).

Cada medida junta tres fuentes, cada una la única de lo suyo:

- el contenido editorial, que el administrador edita en ``catalogo_estadisticos``: nombre,
  definición y referencia;
- las escalas que admite, de la matriz de compatibilidad (``core/compatibility.py``);
- la fórmula, la que da el propio motor al calcular la medida con los convenios por defecto.

Los gráficos salen enteros de la Tabla 18 de la matriz.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache

from app.repositories.documents import CatalogEntryDocument
from app.resources.anexo_b import B1_PUNTAJE
from app.schemas.catalog import Catalog, CatalogChart, CatalogMeasure, ChartAdmissionByScale
from app.schemas.common import API_ADMISSION, API_CHART, API_SCALE
from core.analysis import request_measure
from core.catalog import CATALOG as CORE_CATALOG
from core.compatibility import CHART_RULES, MEASURE_RULES, Rejection
from core.models import CalcOptions, Scale, Variable

__all__ = ["Editorial", "catalog_response", "core_editorial", "default_formula", "stored_editorial"]


@dataclass(frozen=True, slots=True)
class Editorial:
    """Lo editable de una medida."""

    name: str
    definition: str
    reference: str


def core_editorial() -> dict[str, Editorial]:
    """El contenido editorial del núcleo, el que se vuelca a la base de datos."""
    return {
        key: Editorial(info.label, info.definition, info.reference)
        for key, info in CORE_CATALOG.items()
    }


def stored_editorial(documents: Mapping[str, CatalogEntryDocument]) -> dict[str, Editorial]:
    """El contenido editorial de la base de datos, tal como lo haya dejado el administrador."""
    return {
        key: Editorial(document.name, document.definition, document.reference)
        for key, document in documents.items()
    }


_REFERENCE = Variable(
    name="Puntaje", scale=Scale.METRIC, values=tuple(float(value) for value in B1_PUNTAJE)
)
"""El Puntaje del Anexo B.1: una variable métrica cualquiera sobre la que el motor da la fórmula."""


@cache
def default_formula(key: str) -> str:
    """La fórmula de una medida con los convenios por defecto, tal como la escribe el motor."""
    outcome = request_measure(key, _REFERENCE, CalcOptions(), percentile=90.0)
    assert not isinstance(outcome, Rejection), key
    return outcome.explanation.formula_latex


def catalog_response(editorial: Mapping[str, Editorial]) -> Catalog:
    """El catálogo completo. Lo que falte en ``editorial`` se toma del núcleo."""
    fallback = core_editorial()
    measures: list[CatalogMeasure] = []
    for key, rule in MEASURE_RULES.items():
        content = editorial.get(key, fallback[key])
        measures.append(
            CatalogMeasure(
                key=key,
                name=content.name,
                definition=content.definition,
                formula_latex=default_formula(key),
                admitted_scales=[API_SCALE[scale] for scale in rule.scales],
                reference=content.reference,
            )
        )
    charts = [
        CatalogChart(
            kind=API_CHART[chart],
            name=rule.name,
            admission=ChartAdmissionByScale(
                metric=API_ADMISSION[rule.admissions[Scale.METRIC]],
                ordinal=API_ADMISSION[rule.admissions[Scale.ORDINAL]],
                nominal=API_ADMISSION[rule.admissions[Scale.NOMINAL]],
            ),
            conditions=rule.conditions,
        )
        for chart, rule in CHART_RULES.items()
    ]
    return Catalog(measures=measures, charts=charts)
