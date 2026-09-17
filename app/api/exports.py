"""Exportación: ``/api/v1/exports/{formato}`` (Tabla 14).

Contrato definido en el E-12 e implementado en el E-23. La ruta es una capa fina: reúne lo que
se pide —análisis registrados, gráficos y cálculos de muestreo—, lo presenta con las mismas
vistas del lienzo que pinta la pantalla (:mod:`app.services.canvas`) y lo entrega a quien
escribe cada formato (:mod:`app.services.export_pdf`, :mod:`app.services.export_xlsx`).

Ninguna cifra se calcula aquí, y ninguna se redondea: el documento lleva el texto que la
pantalla muestra (RF-OUT-05). Los gráficos se dibujan de la misma especificación de figura que
dibuja el navegador (E-21), así que la imagen exportada es la que se está viendo.
"""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, Path, Request, Response
from pymongo.asynchronous.database import AsyncDatabase
from starlette.concurrency import run_in_threadpool

from app.api import API_PREFIX
from app.api.dependencies import Owner, database_of, not_found, now
from app.api.examples import EXPORT_REQUESTS
from app.api.responses import (
    CHART_SERVICES_UNAVAILABLE,
    COMMON_RESPONSES,
    EXPORT_ITEM_NOT_FOUND,
    validation_doc,
)
from app.capacity import PDF_PICTURE_BYTES, reserve_memory
from app.errors import ApiError, NotFound
from app.repositories.analyses import AnalysisRepository
from app.repositories.catalog import load_catalog
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.resources import text
from app.schemas.charts import ChartRequest, ImageFormat
from app.schemas.errors import ErrorDetail
from app.schemas.exports import EXPORT_MEDIA_TYPES, ExportFormat, ExportRequest
from app.services.analyses import stored_analysis
from app.services.canvas import (
    CardView,
    Editorial,
    FigureSettings,
    Recipe,
    build_chart_card,
    card_from_analysis,
)
from app.services.catalog import stored_editorial
from app.services.chart_images import (
    IMAGE_WIDTH,
    ChartImageError,
    ChartRenderer,
    RenderPriority,
    png_with_text,
    svg_with_metadata,
)
from app.services.conventions import Conventions
from app.services.datasets import typed_columns
from app.services.export_pdf import PDF_PICTURE_WIDTH, build_pdf, prepare_picture
from app.services.export_xlsx import build_xlsx
from app.services.exports import (
    CardExport,
    ExportDocument,
    Picture,
    SamplingView,
    sampling_view,
    source_view,
)
from app.services.sampling import sampling_result

__all__ = ["export_response", "router"]

router = APIRouter(prefix=f"{API_PREFIX}/exports", tags=["Exportación"], responses=COMMON_RESPONSES)

Database = AsyncDatabase[dict[str, Any]]

FormatPath = Annotated[
    ExportFormat,
    Path(
        alias="formato",
        description="Formato del documento.",
        openapi_examples={"pdf": {"summary": "PDF", "value": "pdf"}},
    ),
]

_EXTENSION = {
    ExportFormat.PDF: "pdf",
    ExportFormat.XLSX: "xlsx",
    ExportFormat.PNG: "png",
    ExportFormat.SVG: "svg",
}


def _check_format(export_format: ExportFormat, request: ExportRequest) -> None:
    """Combinaciones que dependen del formato (RF-OUT-02, RF-OUT-03, RF-EXP-07)."""
    details: list[ErrorDetail] = []
    kinds = [item.kind for item in request.items]
    if export_format in (ExportFormat.PNG, ExportFormat.SVG) and kinds != ["grafico"]:
        details.append(
            ErrorDetail(
                location=["body", "elementos"],
                type="un_grafico_por_imagen",
                message=text("validacion", "un_grafico_por_imagen", formato=export_format.upper()),
            )
        )
    if export_format is ExportFormat.XLSX and "analisis" not in kinds:
        details.append(
            ErrorDetail(
                location=["body", "elementos"],
                type="hoja_de_calculo_sin_analisis",
                message=text("validacion", "hoja_de_calculo_sin_analisis"),
            )
        )
    if request.include_explanations and export_format is not ExportFormat.PDF:
        details.append(
            ErrorDetail(
                location=["body", "incluirExplicaciones"],
                type="explicaciones_solo_pdf",
                message=text("validacion", "explicaciones_solo_pdf"),
            )
        )
    if details:
        raise ApiError(422, "validacion", text("errores", "validacion"), details)


# ─────────────────────────────── lo que se exporta ───────────────────────────────


def chart_card(
    body: ChartRequest,
    stored: StoredDataset,
    *,
    number: int,
    labels: dict[str, str],
    editorial: dict[str, Editorial],
) -> CardView:
    """La tarjeta de un gráfico pedido por la interfaz, la misma que pintaría el lienzo."""
    settings = FigureSettings(
        variable=body.variable,
        chart=body.kind.value,
        title=body.title,
        x_label=body.x_label,
        y_label=body.y_label,
        group_others=body.group_others,
    )
    recipe = Recipe(
        number=number,
        module="graficos",
        variables=(body.variable,),
        measures=(),
        charts=(body.kind.value,),
        grouped=body.group_into_intervals,
        line_order=None if body.line_order is None else body.line_order.value,
        order_variable=body.order_variable,
        figures=(settings,),
    )
    conventions = Conventions(options=body.options, intervals=body.intervals)
    names = [body.variable] if body.order_variable is None else [body.variable, body.order_variable]
    return build_chart_card(
        recipe,
        typed_columns(stored, names),
        dataset_id=body.dataset_id,
        dataset_modified_at=stored.document.modified_at,
        conventions=conventions,
        labels=labels,
        convention=conventions.describe(),
        editorial=editorial,
    )


async def _dataset(
    database: Database, dataset_id: str, owner: str, kind: NotFound, location: list[str | int]
) -> StoredDataset:
    """El conjunto que cita un elemento; si no existe, el 404 lo localiza en ese elemento."""
    stored = await DatasetRepository(database).get(dataset_id, owner, now=now())
    if stored is None:
        raise not_found(kind, location)
    return stored


async def _collect(
    database: Database, body: ExportRequest, owner: str, moment: Any
) -> ExportDocument:
    """Todo lo que pide la petición, ya presentado como lo presenta el lienzo."""
    editorial = stored_editorial(await load_catalog(database))
    labels = {key: entry.name for key, entry in editorial.items()}
    cards: list[CardExport] = []
    samplings: list[SamplingView] = []
    sources: dict[str, Any] = {}
    convention = ""
    decimals = 3

    loaded: dict[str, StoredDataset] = {}

    async def source_of(
        dataset_id: str, kind: NotFound, location: list[str | int]
    ) -> StoredDataset:
        # Un análisis y cinco gráficos del mismo conjunto lo leían seis veces, con todas sus
        # filas (medida de rendimiento, Tabla 21).
        if dataset_id not in loaded:
            loaded[dataset_id] = stored = await _dataset(
                database, dataset_id, owner, kind, location
            )
            sources[dataset_id] = source_view(stored)
        return loaded[dataset_id]

    for number, item in enumerate(body.items, start=1):
        # Lo que no existe se señala en su elemento, por su posición (RF-API-03).
        element: list[str | int] = ["body", "elementos", number - 1]
        if item.kind == "analisis":
            assert item.analysis_id is not None
            saved = await AnalysisRepository(database).get(item.analysis_id, owner, now=moment)
            if saved is None:
                raise not_found("analisis_inexistente", [*element, "analisisId"])
            analysis = stored_analysis(saved.snapshot, created_at=saved.document.created_at)
            await source_of(
                analysis.dataset_id, "conjunto_del_analisis_inexistente", [*element, "analisisId"]
            )
            cards.append(
                CardExport(
                    view=card_from_analysis(analysis, number=number, labels=labels),
                    analysis=analysis,
                )
            )
            convention = convention or analysis.convention
            decimals = analysis.options.decimals
        elif item.kind == "grafico":
            assert item.chart is not None
            stored = await source_of(
                item.chart.dataset_id, "conjunto_inexistente", [*element, "grafico", "conjuntoId"]
            )
            view = await run_in_threadpool(
                chart_card,
                item.chart,
                stored,
                number=number,
                labels=labels,
                editorial=editorial,
            )
            cards.append(CardExport(view=view))
            convention = convention or view.convention
            decimals = item.chart.options.decimals
        else:
            assert item.sampling is not None
            # Con sus decimales, los de la Tabla 17: no trae convenio, y no toma el del elemento
            # anterior (RF-OUT-05). La z, con seis, como en la pantalla (RF-MUE-04).
            samplings.append(sampling_view(sampling_result(item.sampling), editorial=editorial))

    return ExportDocument(
        generated_at=moment,
        cards=tuple(cards),
        sources=tuple(sources.values()),
        samplings=tuple(samplings),
        convention=convention,
        decimals=decimals,
        explanations=body.include_explanations,
        editorial=editorial,
    )


async def _render(
    renderer: ChartRenderer,
    specification: str,
    image_format: ImageFormat,
    priority: RenderPriority = RenderPriority.SINGLE,
    document: int | None = None,
    scale: float | None = None,
) -> bytes:
    try:
        return await renderer.render(
            json.loads(specification),
            image_format,
            priority=priority,
            document=document,
            scale=scale,
        )
    except ChartImageError:
        raise ApiError(
            503,
            "imagenes_no_disponibles",
            text("errores", "imagenes_no_disponibles"),
            headers={"Retry-After": "30"},
        ) from None


async def _with_pictures(renderer: ChartRenderer, document: ExportDocument) -> ExportDocument:
    """El documento con la imagen de cada figura dibujada y preparada para el PDF (RF-OUT-01).

    Cada imagen se prepara en cuanto se dibuja, en un hilo, mientras el navegador dibuja la
    siguiente (:func:`app.services.export_pdf.prepare_picture`). De una en una: prepararla la
    descomprime entera, y eso es lo que se reserva de memoria, una vez y ya dibujada la primera,
    porque esperar turno del navegador no la necesita (RNF-REN-04).
    """
    ticket: int | None = None
    priority = RenderPriority.DOCUMENT_START
    preparing: asyncio.Task[Picture] | None = None
    pending: list[tuple[CardExport, dict[tuple[str, str], asyncio.Task[Picture]]]] = []
    try:
        for card in document.cards:
            tasks: dict[tuple[str, str], asyncio.Task[Picture]] = {}
            pending.append((card, tasks))
            for figure in card.view.figures:
                if figure.specification is None:
                    continue
                if ticket is None:
                    ticket = renderer.new_document()
                png = await _render(
                    renderer,
                    figure.specification,
                    ImageFormat.PNG,
                    priority,
                    ticket,
                    scale=PDF_PICTURE_WIDTH / IMAGE_WIDTH,
                )
                preparing = asyncio.ensure_future(
                    _prepared(
                        png, after=preparing, reserve=priority is RenderPriority.DOCUMENT_START
                    )
                )
                tasks[(figure.variable, figure.chart)] = preparing
                # Empezado el documento, sus imágenes siguientes pasan delante de otros.
                priority = RenderPriority.DOCUMENT_NEXT
        cards = [
            CardExport(
                view=card.view,
                analysis=card.analysis,
                images={key: await task for key, task in tasks.items()},
            )
            for card, tasks in pending
        ]
    except BaseException:
        for _, tasks in pending:
            for task in tasks.values():
                task.cancel()
        raise
    return ExportDocument(
        generated_at=document.generated_at,
        cards=tuple(cards),
        sources=document.sources,
        samplings=document.samplings,
        convention=document.convention,
        decimals=document.decimals,
        explanations=document.explanations,
        editorial=document.editorial,
    )


async def _prepared(png: bytes, *, after: asyncio.Task[Picture] | None, reserve: bool) -> Picture:
    if after is not None:
        await asyncio.wait([after])
    if reserve:
        await reserve_memory(PDF_PICTURE_BYTES)
    return await run_in_threadpool(prepare_picture, png)


async def _image(
    renderer: ChartRenderer, document: ExportDocument, image_format: ImageFormat
) -> bytes:
    """La imagen del único gráfico que exporta, con su procedencia dentro (RF-OUT-03, RF-OUT-04)."""
    figures = [figure for card in document.cards for figure in card.view.figures]
    if not figures or figures[0].specification is None:
        # El motivo lo escribió el servicio de gráficos al rechazarlo (RF-GRA-02, CU-06 E1).
        reason = figures[0].error if figures else None
        raise ApiError(
            422,
            "validacion",
            text("errores", "validacion"),
            [
                ErrorDetail(
                    location=["body", "elementos", 0, "grafico"],
                    type="grafico_no_generado",
                    message=reason or text("validacion", "grafico_no_generado"),
                )
            ],
        )
    image = await _render(renderer, figures[0].specification, image_format)
    if image_format is ImageFormat.PNG:
        return png_with_text(image, document.metadata)
    return svg_with_metadata(image, document.metadata)


async def export_response(
    request: Request, export_format: ExportFormat, document: ExportDocument
) -> Response:
    """El documento ya escrito, con el tipo de contenido y el nombre de archivo de su formato.

    Lo usan la ruta de la interfaz y la barra de exportación de la pantalla (Tabla 13, zona G):
    una sola forma de escribir cada formato.
    """
    renderer: ChartRenderer = request.app.state.chart_renderer
    if export_format is ExportFormat.PDF:
        content = await run_in_threadpool(build_pdf, await _with_pictures(renderer, document))
    elif export_format is ExportFormat.XLSX:
        content = await run_in_threadpool(build_xlsx, document)
    else:
        content = await _image(renderer, document, ImageFormat(export_format.value))
    name = f"{document.file_stem}.{_EXTENSION[export_format]}"
    return Response(
        content=content,
        media_type=EXPORT_MEDIA_TYPES[export_format],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post(
    "/{formato}",
    response_class=Response,
    summary="Exportar resultados",
    description=(
        "Genera un documento con tarjetas del lienzo: análisis registrados, gráficos y "
        "cálculos de muestreo. PDF: portada con fecha y hora, datos de origen resumidos, "
        "convenios, tablas, gráficos y, si se piden, las explicaciones (RF-OUT-01, "
        "RF-EXP-07). XLSX: hojas de datos, estadísticos, tablas de frecuencias y "
        "metadatos, con los textos que empiezan por =, +, - o @ neutralizados (RF-OUT-02, "
        "RF-IMP-11). PNG a 300 ppp y SVG: exactamente un gráfico (RF-OUT-03). Todo "
        "documento lleva la fecha y hora de generación, la versión del motor y los "
        "identificadores de los análisis (RF-OUT-04), y sus cifras coinciden con las de "
        "pantalla (RF-OUT-05)."
    ),
    responses={
        200: {
            "description": "El documento, para descargar.",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in EXPORT_MEDIA_TYPES.values()
            },
        },
        **EXPORT_ITEM_NOT_FOUND,
        **validation_doc("imagen_con_varios_elementos"),
        **CHART_SERVICES_UNAVAILABLE,
    },
)
async def export_results(
    request: Request,
    export_format: FormatPath,
    body: Annotated[ExportRequest, Body(openapi_examples=EXPORT_REQUESTS)],
    owner: Owner,
) -> Response:
    _check_format(export_format, body)
    database = await database_of(request)
    document = await _collect(database, body, owner, now())
    return await export_response(request, export_format, document)
