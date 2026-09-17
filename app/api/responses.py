"""Respuestas documentadas que comparten las rutas de la interfaz (RF-API-03).

Todas las respuestas de error se declaran con el cuerpo común y con un ejemplo, de
modo que la especificación no enseñe nunca el formato de error por defecto de
FastAPI, que la aplicación no devuelve.
"""

from __future__ import annotations

from typing import Any

from app.api.examples import error_examples, validation_examples
from app.schemas.errors import ErrorBody

__all__ = [
    "ANALYSIS_NOT_FOUND",
    "BODY_DATASET_NOT_FOUND",
    "CHART_SERVICES_UNAVAILABLE",
    "COMMON_RESPONSES",
    "DATABASE_UNAVAILABLE",
    "DATASET_NOT_FOUND",
    "EXPORT_ITEM_NOT_FOUND",
    "VARIABLE_NOT_FOUND",
    "error_doc",
    "success_doc",
    "validation_doc",
]

Responses = dict[int | str, dict[str, Any]]

_DESCRIPTIONS = {
    404: "El recurso no existe o no pertenece a la sesión (RF-SES-10).",
    413: "El archivo supera el tamaño máximo configurado (RF-IMP-08).",
    415: "El archivo no es CSV, TSV ni XLSX (RF-IMP-01).",
    422: (
        "La petición no es válida. Cada detalle localiza el problema por campo y, en los "
        "datos, por fila y columna (RF-API-03)."
    ),
    429: "Se ha superado el límite de peticiones por minuto de la dirección de origen (RF-API-05).",
    500: "Error interno. La respuesta no contiene trazas ni detalles del servidor (RNF-SEG-06).",
    501: "Operación definida en el contrato y pendiente de implementación.",
    503: "La base de datos no responde. La respuesta no contiene su dirección ni detalles del servidor.",
}


def error_doc(
    status: int, examples: dict[str, Any], *, description: str | None = None
) -> Responses:
    return {
        status: {
            "model": ErrorBody,
            "description": description or _DESCRIPTIONS[status],
            "content": {"application/json": {"examples": examples}},
        }
    }


def validation_doc(*names: str) -> Responses:
    """El 422 con los ejemplos indicados."""
    return error_doc(422, validation_examples(*names))


def success_doc(
    status: int,
    description: str,
    examples: dict[str, Any],
    *,
    location: bool = False,
) -> Responses:
    """Una respuesta correcta con sus ejemplos y, si crea un recurso, la cabecera Location."""
    doc: dict[str, Any] = {
        "description": description,
        "content": {"application/json": {"examples": examples}},
    }
    if location:
        doc["headers"] = {
            "Location": {
                "description": "Ruta del recurso creado.",
                "schema": {"type": "string"},
            }
        }
    return {status: doc}


COMMON_RESPONSES: Responses = {
    **error_doc(429, error_examples(429, "limite")),
    **error_doc(500, error_examples(500, "interno")),
}
# El 404 de cada ruta, con lo que no existe localizado donde lo cita esa ruta (RF-API-03).
DATASET_NOT_FOUND: Responses = error_doc(404, error_examples(404, "conjunto_en_la_ruta"))
VARIABLE_NOT_FOUND: Responses = error_doc(
    404,
    {**error_examples(404, "conjunto_en_la_ruta"), **error_examples(404, "variable_en_la_ruta")},
)
BODY_DATASET_NOT_FOUND: Responses = error_doc(404, error_examples(404, "conjunto_en_el_cuerpo"))
ANALYSIS_NOT_FOUND: Responses = error_doc(404, error_examples(404, "analisis_en_la_ruta"))
EXPORT_ITEM_NOT_FOUND: Responses = error_doc(
    404,
    {
        **error_examples(404, "analisis_de_un_elemento"),
        **error_examples(404, "conjunto_de_un_elemento"),
    },
)
DATABASE_UNAVAILABLE: Responses = error_doc(503, error_examples(503, "base_de_datos"))
CHART_SERVICES_UNAVAILABLE: Responses = error_doc(
    503,
    {**error_examples(503, "base_de_datos"), **error_examples(503, "imagenes")},
    description=(
        "No responde un servicio del que depende la operación: la base de datos o, si se piden "
        "imágenes, el navegador sin interfaz que las dibuja. La respuesta no contiene detalles "
        "del servidor."
    ),
)
