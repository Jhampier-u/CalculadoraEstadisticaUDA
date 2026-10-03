"""Lo que lleva dentro una exportación, sea cual sea su formato (E-23, RF-OUT-01 a RF-OUT-07).

Una exportación **no vuelve a calcular nada**: imprime lo que la pantalla muestra. Por eso lo
que aquí se reúne son las mismas vistas del lienzo (:mod:`app.services.canvas`) que pintan las
tarjetas, con sus valores ya presentados: mientras el documento salga de aquí, ninguna cifra
puede discrepar de la pantalla (RF-OUT-05).

- **Un documento, tres formatos.** :class:`ExportDocument` reúne las tarjetas, los cálculos de
  muestreo y el resumen de los datos de origen; el PDF (:mod:`app.services.export_pdf`) y el
  XLSX (:mod:`app.services.export_xlsx`) solo lo escriben, cada uno a su manera.
- **Todo documento dice de dónde sale** (RF-OUT-04): la fecha y la hora de generación, la
  versión del motor, los análisis que contiene y su propio identificador. Esas mismas filas van
  en la portada del PDF, en la hoja de metadatos del XLSX y dentro de cada imagen.
- **El identificador se deriva del contenido**, como el de un análisis (RF-API-04): la huella
  de las tarjetas, del convenio y de lo que se pidió incluir. No depende de la hora, así que
  exportar dos veces lo mismo da el mismo identificador.
- **Las imágenes no se dibujan aquí.** Las dibuja :class:`app.services.chart_images.ChartRenderer`
  de la misma especificación de figura que dibuja la pantalla (E-21), y llegan ya dibujadas.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Final

from app.repositories.datasets import StoredDataset
from app.resources import text
from app.schemas.analyses import Analysis
from app.schemas.common import CalculationOptions
from app.schemas.sampling import MarginOfErrorResult, SampleSizeResult
from app.services.canvas import (
    CardView,
    Editorial,
    ExplanationView,
    SamplingBlock,
    explanation_view,
    sampling_block,
)
from app.services.grid_view import cell_values
from core.models import CellValue
from core.scales import Typing, type_variable
from core.version import ENGINE_VERSION

__all__ = [
    "SAMPLING_DECIMALS",
    "CardExport",
    "ExplainedResult",
    "ExportDocument",
    "SamplingView",
    "SourceView",
    "card_explanations",
    "export_identifier",
    "sampling_export",
    "sampling_view",
    "source_view",
]


@dataclass(frozen=True, slots=True)
class Picture:
    """Un gráfico listo para incrustar en el PDF: sus píxeles RGB sobre blanco, ya comprimidos."""

    width: int
    height: int
    pixels: bytes
    """Los píxeles, fila a fila, comprimidos con deflate."""

    name: str
    """Por su contenido: dos imágenes iguales se incrustan una sola vez."""


_NO_IMAGES: Final[Mapping[tuple[str, str], bytes | Picture]] = MappingProxyType({})
_NO_EDITORIAL: Final[Mapping[str, Editorial]] = MappingProxyType({})

_IDENTITY_FORMAT: Final = "ce-uda-exportacion/1"
_IDENTIFIER_LENGTH: Final = 16


# ─────────────────────────────── las piezas ───────────────────────────────


@dataclass(frozen=True, slots=True)
class SourceView:
    """Los datos de origen de una exportación (RF-OUT-01, RF-OUT-02).

    El PDF resume el conjunto —cómo se cargó, cuántas filas y qué variables— y el XLSX escribe
    además sus filas en la hoja de datos, como las muestra la rejilla (:meth:`shown_rows`).
    """

    name: str
    origin: str
    row_count: int
    variables: tuple[tuple[str, str], ...]
    """Cada variable con su escala, ya en texto."""

    columns: tuple[str, ...]
    rows: tuple[tuple[CellValue, ...], ...]
    """Las filas tal como se guardaron: «74,5» es el texto que se escribió en la rejilla."""

    typings: tuple[Typing, ...] = ()
    """La tipificación de cada columna, con la que se leen sus celdas; sin ella, las filas se
    escriben tal como se guardaron."""

    def shown_rows(self) -> Iterator[tuple[CellValue, ...]]:
        """Las filas como las muestra la rejilla, con los números como números (RF-OUT-05).

        Cada columna se lee con su escala (:func:`app.services.grid_view.cell_values`): «74,5»,
        guardado como se escribió, es el número 74.5, con punto (RNF-I18N-02). Se leen al
        escribir la hoja de datos, y solo entonces: el PDF resume el conjunto y no las necesita.
        """
        if not self.typings:
            yield from self.rows
            return
        columns = [
            cell_values(type_variable(name, [row[index] for row in self.rows], typing))
            for index, (name, typing) in enumerate(zip(self.columns, self.typings, strict=True))
        ]
        yield from zip(*columns, strict=True)


@dataclass(frozen=True, slots=True)
class SamplingView:
    """Un cálculo de muestreo que se exporta (CU-07, Tabla 19)."""

    title: str
    rows: tuple[tuple[str, str], ...]
    warnings: tuple[str, ...]
    explanation: ExplanationView


@dataclass(frozen=True, slots=True)
class CardExport:
    """Una tarjeta del lienzo tal como se exporta.

    ``analysis`` es el análisis registrado que presenta, del que salen las explicaciones si se
    piden (RF-EXP-07); una tarjeta de gráficos no tiene ninguno, porque sus figuras no registran
    análisis, y lleva la explicación de sus datos en la propia figura.
    """

    view: CardView
    analysis: Analysis | None = None
    images: Mapping[tuple[str, str], bytes | Picture] = field(default=_NO_IMAGES)
    """La imagen de cada figura, por su variable y su tipo de gráfico: el PNG dibujado, o ya
    preparada para el PDF (:func:`app.services.export_pdf.prepare_picture`)."""


@dataclass(frozen=True, slots=True)
class ExplainedResult:
    """Una explicación que entra en el documento, con el resultado al que pertenece."""

    variable: str
    label: str
    view: ExplanationView


@dataclass(frozen=True, slots=True)
class ExportDocument:
    """Todo lo que se exporta, sin decidir todavía en qué formato."""

    generated_at: datetime
    cards: tuple[CardExport, ...] = ()
    sources: tuple[SourceView, ...] = ()
    samplings: tuple[SamplingView, ...] = ()
    convention: str = ""
    decimals: int = 3
    explanations: bool = False
    """Si el documento incluye la explicación de cada resultado (RF-EXP-07). Solo el PDF."""

    editorial: Mapping[str, Editorial] = field(default=_NO_EDITORIAL)

    @property
    def generated_on(self) -> str:
        """La fecha y la hora de generación, como las escribe el documento (RF-OUT-04)."""
        return text(
            "exportacion", "generado_valor", fecha=self.generated_at.strftime("%d/%m/%Y %H:%M")
        )

    @property
    def analysis_ids(self) -> tuple[str, ...]:
        """Los análisis que contiene, sin repetir y en su orden (RF-OUT-04).

        Los registrados, por su identificador; cada gráfico generado, que no registra análisis, por
        el suyo, la huella de su petición (decisión 11 del E-28), y cada prueba de normalidad, igual.
        """
        found: list[str] = []
        for card in self.cards:
            if card.analysis is not None:
                found.append(card.analysis.id)
            if card.view.identifier is not None:
                found.append(card.view.identifier)
            found += [figure.identifier for figure in card.view.figures if figure.identifier]
        return tuple(dict.fromkeys(found))

    @property
    def conventions(self) -> tuple[str, ...]:
        """Los convenios con que se calculó lo que contiene, sin repetir y en su orden (RF-CAL-05).

        Los de sus tarjetas, que pueden ser distintos: con la interfaz de programación se exportan
        análisis calculados con convenios diferentes. Sin tarjetas, el del documento, si lo trae.
        """
        found = [card.view.convention for card in self.cards if card.view.convention]
        if not found and self.convention:
            found.append(self.convention)
        return tuple(dict.fromkeys(found))

    @property
    def identifier(self) -> str:
        return export_identifier(self)

    @property
    def provenance(self) -> tuple[tuple[str, str], ...]:
        """De dónde sale el documento, en filas de nombre y valor (RF-OUT-04): la fecha y la hora
        de generación, la versión del motor, los análisis y el identificador de la exportación."""
        rows = [
            (text("exportacion", "metadato_generado"), self.generated_on),
            (text("exportacion", "metadato_motor"), ENGINE_VERSION),
        ]
        if self.analysis_ids:
            rows.append((text("exportacion", "metadato_analisis"), ", ".join(self.analysis_ids)))
        rows.append((text("exportacion", "metadato_identificador"), self.identifier))
        return tuple(rows)

    @property
    def metadata(self) -> tuple[tuple[str, str], ...]:
        """Lo que lleva toda exportación: su procedencia (RF-OUT-04) y los convenios aplicados, uno
        por fila (RF-CAL-05). Son las filas de la hoja de metadatos del XLSX y las que van dentro
        de cada imagen, PNG o SVG; la portada del PDF dice los convenios en su propio apartado."""
        applied = text("exportacion", "convenios_aplicados")
        conventions = tuple((applied, convention) for convention in self.conventions)
        *head, last = self.provenance
        return (*head, *conventions, last)

    @property
    def file_stem(self) -> str:
        """El nombre del archivo, sin extensión: solo ASCII, para la cabecera de descarga."""
        return f"ce-uda-{self.generated_at:%Y%m%d-%H%M}-{self.identifier[:8]}"


def export_identifier(document: ExportDocument) -> str:
    """La huella del contenido de una exportación, no de su hora (RF-API-04, RF-OUT-04).

    Las tarjetas se resumen por su huella, que es la de sus resultados: dos exportaciones de lo
    mismo se nombran igual, y cualquier cambio en una cifra cambia el identificador.
    """
    content = {
        "formato": _IDENTITY_FORMAT,
        "tarjetas": [
            {
                "titulo": card.view.title,
                "huella": card.view.recipe.fingerprint,
                "analisis": None if card.analysis is None else card.analysis.id,
                "graficos": [figure.identifier for figure in card.view.figures],
                "imagenes": sorted(f"{variable}/{kind}" for variable, kind in card.images),
            }
            for card in document.cards
        ],
        "muestreos": [[list(row) for row in sampling.rows] for sampling in document.samplings],
        "origenes": [
            {"nombre": source.name, "filas": source.row_count, "columnas": list(source.columns)}
            for source in document.sources
        ],
        "convenio": document.convention,
        "decimales": document.decimals,
        "explicaciones": document.explanations,
    }
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:_IDENTIFIER_LENGTH]


# ─────────────────────────────── de dónde salen las piezas ───────────────────────────────


def source_view(stored: StoredDataset) -> SourceView:
    """El resumen y las filas de un conjunto de datos, para el documento (RF-OUT-01, RF-OUT-02)."""
    document = stored.document
    return SourceView(
        name=document.name,
        origin=text("exportacion", f"origen_{document.origin.value}"),
        row_count=document.row_count,
        variables=tuple(
            (column.name, text("pantalla", f"escala_{column.scale.value}"))
            for column in document.columns
        ),
        columns=tuple(column.name for column in document.columns),
        rows=tuple(tuple(row) for row in stored.rows),
        typings=tuple(column.typing() for column in document.columns),
    )


def card_explanations(
    card: CardExport, *, editorial: Mapping[str, Editorial] = _NO_EDITORIAL
) -> Iterator[ExplainedResult]:
    """Cada resultado explicado de una tarjeta, en el orden en que la tarjeta los muestra.

    De un análisis registrado sale la misma explicación que abre el panel «¿Cómo se calculó?»
    (E-22); de una figura, la que ya trae, porque su cálculo no registra análisis. En una tarjeta de
    normalidad, las de las pruebas de cada variable y, detrás, la de su gráfico Q-Q.
    """
    if card.view.normality:
        yield from _normality_explanations(card.view)
        return
    analysis = card.analysis
    if analysis is not None:
        for block in card.view.blocks:
            for result in block.explained:
                view = explanation_view(
                    analysis, block.position, result.result_index, editorial=editorial
                )
                if view is not None:
                    yield ExplainedResult(block.name, result.label, view)
    for figure in card.view.figures:
        if figure.explanation is not None and figure.data_label is not None:
            yield ExplainedResult(figure.variable, figure.data_label, figure.explanation)


def _normality_explanations(view: CardView) -> Iterator[ExplainedResult]:
    """Las pruebas de cada variable de una tarjeta de normalidad y, detrás, su gráfico Q-Q."""
    for tested in view.normality:
        for row in tested.rows:
            yield ExplainedResult(tested.name, row.label, row.explanation)
        if tested.figure_index is not None:
            figure = view.figures[tested.figure_index]
            if figure.explanation is not None and figure.data_label is not None:
                yield ExplainedResult(figure.variable, figure.data_label, figure.explanation)


def sampling_export(block: SamplingBlock) -> SamplingView:
    """Una tarjeta de muestreo tal como se exporta: las mismas filas que muestra (RF-OUT-05).

    Las advertencias y la nota de la proporción van detrás de las filas, como en la tarjeta.
    """
    return SamplingView(
        title=block.title, rows=block.rows, warnings=block.notes, explanation=block.explanation
    )


SAMPLING_DECIMALS: Final[int] = CalculationOptions().decimals
"""Los decimales de un muestreo de ``POST /api/v1/exports/{formato}``: los de la Tabla 17.

Un elemento «muestra» no trae convenio, así que se presenta con el de por defecto. Nunca con los
del elemento anterior, como antes de la revisión E-28: lo exportado de un cálculo no puede
depender de lo que se exporte a su lado (RF-OUT-05).
"""


def sampling_view(
    result: SampleSizeResult | MarginOfErrorResult,
    *,
    decimals: int = SAMPLING_DECIMALS,
    editorial: Mapping[str, Editorial] = _NO_EDITORIAL,
) -> SamplingView:
    """Un cálculo de muestreo de la interfaz de programación, presentado como su tarjeta (Tabla 19).

    La z lleva seis decimales, como en la pantalla (RF-MUE-04); lo demás, ``decimals``.
    """
    return sampling_export(sampling_block(result, decimals=decimals, editorial=editorial))
