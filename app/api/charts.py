"""Gráficos: ``/api/v1/charts`` (Tabla 14).

Contrato definido en el E-12. El E-16 implementa la especificación de la figura sobre los
datos del conjunto de la sesión (``app/services/charts.py``), y el E-21, sus imágenes PNG y SVG
(``app/services/chart_images.py``), dibujadas de esa misma especificación.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Body, Request
from starlette.concurrency import run_in_threadpool

from app.api import API_PREFIX
from app.api.dependencies import Owner, database_of, not_found, now
from app.api.examples import CHART_REQUESTS, CHART_RESPONSES
from app.api.responses import (
    BODY_DATASET_NOT_FOUND,
    CHART_SERVICES_UNAVAILABLE,
    COMMON_RESPONSES,
    success_doc,
    validation_doc,
)
from app.errors import ApiError
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.resources import text
from app.schemas.charts import Chart, ChartRequest, ImageFormat
from app.services.chart_images import ChartImageError, ChartRenderer
from app.services.charts import chart_response
from app.services.datasets import typed_columns

__all__ = ["router"]

router = APIRouter(prefix=f"{API_PREFIX}/charts", tags=["Gráficos"], responses=COMMON_RESPONSES)


@router.post(
    "",
    response_model=Chart,
    summary="Generar un gráfico",
    description=(
        "Genera en el servidor la especificación de la figura, de la que derivan la vista "
        "interactiva y las imágenes PNG y SVG (RF-GRA-06, RF-GRA-10). La respuesta trae "
        "los datos que la sustentan con su explicación: el histograma usa la misma tabla "
        "de frecuencias que se pediría por separado (RF-GRA-04). Solo se generan los "
        "gráficos que la escala admite (Tabla 18, RF-GRA-02): un gráfico no admitido se "
        "rechaza con su motivo; barras y pastel de una variable métrica exigen agrupar en "
        "intervalos, y el gráfico de líneas, un criterio de orden (Tabla 41). No modifica "
        "nada en el servidor (RF-API-04).\n\n"
        "Las imágenes pedidas en «representaciones» las dibuja Plotly, con el mismo plotly.js "
        "que la vista de la pantalla, sobre la misma especificación: el PNG a 300 ppp, de "
        "3000 × 1875 píxeles, y el SVG a 960 × 600. La misma petición da las mismas imágenes."
    ),
    responses={
        **success_doc(200, "El gráfico.", CHART_RESPONSES),
        **BODY_DATASET_NOT_FOUND,
        **validation_doc(
            "histograma_de_facultad",
            "pastel_sin_agrupar",
            "lineas_sin_orden",
            "variable_de_grafico_inexistente",
        ),
        **CHART_SERVICES_UNAVAILABLE,
    },
)
async def create_chart(
    request: Request,
    body: Annotated[ChartRequest, Body(openapi_examples=CHART_REQUESTS)],
    owner: Owner,
) -> Chart:
    stored = await DatasetRepository(await database_of(request)).get(
        body.dataset_id, owner, now=now()
    )
    if stored is None:
        raise not_found("conjunto_inexistente", ["body", "conjuntoId"])
    names = [body.variable] if body.order_variable is None else [body.variable, body.order_variable]
    # Leer las variables también es trabajo de CPU (RNF-REN-06).
    chart = await run_in_threadpool(_chart, body, stored, names)
    if not body.renderings:
        return chart
    renderer: ChartRenderer = request.app.state.chart_renderer
    try:
        images = {
            image_format: await renderer.render(chart.specification, image_format)
            for image_format in body.renderings
        }
    except ChartImageError:
        raise ApiError(
            503,
            "imagenes_no_disponibles",
            text("errores", "imagenes_no_disponibles"),
            headers={"Retry-After": "30"},
        ) from None
    png = images.get(ImageFormat.PNG)
    svg = images.get(ImageFormat.SVG)
    return chart.model_copy(
        update={
            "png": None if png is None else base64.b64encode(png).decode("ascii"),
            "svg": None if svg is None else svg.decode("utf-8"),
        }
    )


def _chart(body: ChartRequest, stored: StoredDataset, names: Sequence[str]) -> Chart:
    return chart_response(body, typed_columns(stored, names))
