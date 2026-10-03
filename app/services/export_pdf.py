"""El PDF de una exportación (E-23, RF-OUT-01, RF-OUT-04, RF-OUT-05, RF-EXP-07).

Lo escribe reportlab en el propio proceso: **no hace falta ofimática instalada en el servidor**,
ni ningún proceso externo, ni red.

- **Portada** con la fecha y la hora de generación, la versión del motor, los análisis que
  contiene y el identificador de la exportación (RF-OUT-04), el resumen de los datos de origen y
  los convenios aplicados (RF-OUT-01).
- **Una sección por tarjeta**, con las tablas de medidas y de frecuencias tal como las muestra el
  lienzo y los gráficos ya dibujados (RF-OUT-01). Ninguna cifra se calcula ni se redondea aquí:
  se escribe el texto que la pantalla muestra (RF-OUT-05). Una tarjeta de normalidad lleva, por
  cada variable, la tabla de sus pruebas y, detrás, su gráfico Q-Q.
- **Las explicaciones** solo si se piden (RF-EXP-07). Se escriben con la fórmula en LaTeX, tal
  como la enseña el panel en su desplegable: el PDF no compone notación matemática.
- **Una fuente incrustada con cobertura matemática.** Las explicaciones usan Σ, x̄, subíndices y
  los corchetes de parte entera, que las fuentes básicas de PDF no tienen; se incrusta DejaVu
  Sans, que sí, para que ningún carácter salga como un hueco.
- **Los gráficos, con sus píxeles tal cual y sobre el blanco del papel.** Sin compresión con
  pérdida, sin máscara de transparencia y sin ASCII85: véase :class:`_Picture`.
"""

from __future__ import annotations

import hashlib
import io
import zlib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfdoc, pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.resources import text
from app.services.canvas import (
    CARD_MODULES,
    CardModule,
    CardView,
    ExplanationView,
    FigureView,
    FrequencyTableView,
    NormalityBlock,
    SeriesTableView,
)
from app.services.exports import (
    CardExport,
    ExportDocument,
    Picture,
    SamplingView,
    card_explanations,
)

__all__ = ["PDF_FONTS", "PDF_PICTURE_WIDTH", "build_pdf", "prepare_picture"]

_FONT_DIR: Final = Path(__file__).resolve().parents[1] / "resources" / "fuentes"

PDF_FONTS: Final[Mapping[str, Path]] = MappingProxyType(
    {
        "DejaVuSans": _FONT_DIR / "DejaVuSans-2.37.ttf",
        "DejaVuSans-Bold": _FONT_DIR / "DejaVuSans-Bold-2.37.ttf",
    }
)
"""Las fuentes que se incrustan, por el nombre con el que se registran."""

_REGULAR: Final = "DejaVuSans"
_BOLD: Final = "DejaVuSans-Bold"

_INK: Final = colors.HexColor("#1a1a1a")
_SOFT: Final = colors.HexColor("#555555")
_RULE: Final = colors.HexColor("#b0b0b0")
_BAND: Final = colors.HexColor("#f2f2f2")

_MARGIN: Final = 18 * mm
_PAGE_WIDTH: Final = A4[0] - 2 * _MARGIN
_FIGURE_RATIO: Final = 600 / 960
"""La proporción de las figuras que dibuja el servidor: 960 × 600 píxeles (E-21)."""

PDF_PICTURE_WIDTH: Final = round(_PAGE_WIDTH / 72 * 300)
"""Ancho en píxeles de los gráficos del PDF: 300 ppp del ancho de la página al que se imprimen,
174 mm, que son 2055 píxeles y no los 3000 del PNG suelto, que mide 10 pulgadas.

Decisión del usuario tras medir con 20 usuarios en sesión (Tabla 21): impresos se ven igual, y
dibujarlos y prepararlos cuesta un 25 % menos por PDF.
"""

_registered = False

# Los flujos de las imágenes van en binario. ASCII85 los agranda un 25 % para que el PDF sea
# texto de siete bits, que un archivo que se descarga no necesita, y reportlab lo escribe en
# Python puro: 130 ms en cada PDF de cinco gráficos (medida de rendimiento, Tabla 21).
rl_config.useA85 = 0


def _register_fonts() -> None:
    global _registered
    if _registered:
        return
    for name, path in PDF_FONTS.items():
        pdfmetrics.registerFont(TTFont(name, str(path)))
    pdfmetrics.registerFontFamily(_REGULAR, normal=_REGULAR, bold=_BOLD, italic=_REGULAR, boldItalic=_BOLD)  # fmt: skip
    _registered = True


def _style(name: str, size: float, **options: Any) -> ParagraphStyle:
    defaults: dict[str, Any] = {
        "fontName": _REGULAR,
        "fontSize": size,
        "leading": size * 1.35,
        "textColor": _INK,
        "alignment": TA_LEFT,
    }
    return ParagraphStyle(name, **{**defaults, **options})


_LETTERHEAD: Final = _style("membrete", 9, fontName=_BOLD, textColor=_SOFT, spaceAfter=2)
_TITLE: Final = _style("titulo", 22, fontName=_BOLD, spaceAfter=10)
_MODULE: Final = _style("tipo", 17, fontName=_BOLD, spaceBefore=4, spaceAfter=8)
"""El apartado de cada tipo de cálculo: por encima del título de cada tarjeta."""
_SECTION: Final = _style("seccion", 14, fontName=_BOLD, spaceBefore=12, spaceAfter=5)
_SUBSECTION: Final = _style("subseccion", 11, fontName=_BOLD, spaceBefore=9, spaceAfter=3)
_ITEM: Final = _style("apartado", 10, fontName=_BOLD, spaceBefore=7, spaceAfter=2)
_BODY: Final = _style("cuerpo", 9.5, spaceAfter=3)
_NOTE: Final = _style("nota", 8.5, textColor=_SOFT, spaceAfter=3)
_CELL: Final = _style("celda", 8.5, leading=11)
_CELL_HEAD: Final = _style("celda_cabecera", 8.5, fontName=_BOLD, leading=11)
_FORMULA: Final = _style("formula", 9, leading=12, leftIndent=8, spaceAfter=3)

_TABLE_STYLE: Final = TableStyle(
    [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("BACKGROUND", (0, 0), (-1, 0), _BAND),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, _RULE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.25, _RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, _RULE),
    ]
)


def _p(written: str, style: ParagraphStyle = _BODY) -> Paragraph:
    return Paragraph(escape(written), style)


def _table(header: Sequence[str], rows: Iterable[Sequence[str]], widths: Sequence[float]) -> Table:
    data = [[_p(cell, _CELL_HEAD) for cell in header]]
    data += [[_p(cell, _CELL) for cell in row] for row in rows]
    table = Table(data, colWidths=list(widths), repeatRows=1, hAlign="LEFT")
    table.setStyle(_TABLE_STYLE)
    return table


def _pairs(rows: Sequence[tuple[str, str]], header: tuple[str, str]) -> Table:
    return _table(header, rows, (0.34 * _PAGE_WIDTH, 0.66 * _PAGE_WIDTH))


# ─────────────────────────────── la portada ───────────────────────────────


def _cover(document: ExportDocument) -> list[Any]:
    parts: list[Any] = [
        _p(text("exportacion", "membrete"), _LETTERHEAD),
        _p(text("exportacion", "titulo"), _TITLE),
        _pairs(
            list(document.provenance),
            (text("exportacion", "columna_dato"), text("exportacion", "columna_valor")),
        ),
    ]
    if document.sources:
        parts.append(_p(text("exportacion", "datos_de_origen"), _SECTION))
    for source in document.sources:
        parts.append(
            _p(
                text(
                    "exportacion",
                    "origen_resumen",
                    nombre=source.name,
                    origen=source.origin,
                    filas=source.row_count,
                    variables=len(source.variables),
                )
            )
        )
        parts.append(
            _table(
                (text("exportacion", "columna_variable"), text("exportacion", "columna_escala")),
                source.variables,
                (0.5 * _PAGE_WIDTH, 0.5 * _PAGE_WIDTH),
            )
        )
    if document.conventions:
        # Uno por párrafo: los análisis de un documento pueden llevar convenios distintos (RF-CAL-05).
        parts.append(_p(text("exportacion", "convenios_aplicados"), _SECTION))
        parts += [_p(convention) for convention in document.conventions]
    return parts


# ─────────────────────────────── las tarjetas ───────────────────────────────


def _frequency_table(table: FrequencyTableView) -> list[Any]:
    """La tabla de frecuencias con su título de filas, y debajo sus notas: el criterio de cierre de
    los intervalos (RF-FRE-05), el ajuste por redondeo (RF-FRE-07) y las advertencias."""
    header = [table.heading]
    if table.by_interval:
        header.append(text("pantalla", "frecuencias_marca"))
    header += [text("pantalla", f"frecuencias_{column}") for column in ("fi", "hi", "fa", "ha")]
    rows = [
        [
            row.label,
            *([row.midpoint or ""] if table.by_interval else []),
            str(row.absolute),
            row.relative,
            str(row.cumulative_absolute),
            row.cumulative_relative,
        ]
        for row in table.rows
    ]
    rows.append(
        [
            text("pantalla", "frecuencias_total"),
            *([""] if table.by_interval else []),
            str(table.total_absolute),
            table.total_relative,
            "",
            "",
        ]
    )
    first = 0.34 if table.by_interval else 0.4
    rest = (1 - first) / (len(header) - 1)
    parts: list[Any] = [
        _p(table.label, _ITEM),
        _table(header, rows, [first * _PAGE_WIDTH] + [rest * _PAGE_WIDTH] * (len(header) - 1)),
    ]
    if table.closure_note:
        parts.append(_p(table.closure_note, _NOTE))
    if table.rounding_note:
        parts.append(_p(table.rounding_note, _NOTE))
    parts += [_p(warning, _NOTE) for warning in table.warnings]
    return parts


def _measures(card: CardView) -> list[Any]:
    parts: list[Any] = []
    for block in card.blocks:
        parts.append(_p(block.name, _SUBSECTION))
        parts.append(
            _p(
                text(
                    "pantalla",
                    "tarjeta_recuentos",
                    escala=text("pantalla", f"escala_{block.scale.value}"),
                    validos=block.valid_n,
                    omitidos=block.missing_n,
                ),
                _NOTE,
            )
        )
        if block.measures:
            rows = []
            for row in block.measures:
                value = row.value if row.value is not None else _unavailable(row.state, row.reason)
                rows.append([row.label, "  ".join((value, *row.warnings)).strip()])
            parts.append(
                _pairs(
                    [(name, value) for name, value in rows],
                    (
                        text("pantalla", "tabla_medidas_medida"),
                        text("pantalla", "tabla_medidas_valor"),
                    ),
                )
            )
        for table in block.tables:
            parts += _frequency_table(table)
    return parts


def _normality_table(block: NormalityBlock) -> list[Any]:
    """Las pruebas de una variable con las cifras y la conclusión de la tarjeta (RF-OUT-05)."""
    if block.rejection is not None:
        return [_p(block.name, _SUBSECTION), _p(block.rejection, _NOTE)]
    parts: list[Any] = [
        _p(block.name, _SUBSECTION),
        _p(
            text(
                "pantalla",
                "tarjeta_recuentos",
                escala=text("pantalla", "escala_metrica"),
                validos=block.valid_n,
                omitidos=block.missing_n,
            ),
            _NOTE,
        ),
    ]
    if block.mean is not None:
        summary = text("pantalla", "normalidad_resumen", media=block.mean, desviacion=block.std_dev)
        parts.append(_p(summary, _NOTE))
    recommended = ", ".join(block.recommended)
    parts.append(_p(text("pantalla", "normalidad_recomendadas", n=block.valid_n, pruebas=recommended), _NOTE))  # fmt: skip
    rows = []
    for row in block.rows:
        label = (
            text(
                "exportacion",
                "prueba_recomendada",
                prueba=row.label,
                marca=text("pantalla", "normalidad_recomendada"),
            )
            if row.recommended
            else row.label
        )
        if row.reason is None:
            assert row.statistic is not None and row.p_value is not None and row.verdict is not None
            # La conclusión y, detrás, sus advertencias, cada una como una frase.
            conclusion = " ".join((f"{row.verdict}.", *row.warnings))
            rows.append([label, row.statistic, row.p_value, conclusion])
        else:
            rows.append([label, "", "", _unavailable("no_calculable", row.reason)])
    header = [
        text("pantalla", key)
        for key in (
            "normalidad_prueba",
            "normalidad_estadistico",
            "normalidad_valor_p",
            "normalidad_conclusion",
        )
    ]
    widths = [share * _PAGE_WIDTH for share in (0.3, 0.16, 0.13, 0.41)]
    parts.append(_table(header, rows, widths))
    return parts


def _normality(card: CardExport) -> list[Any]:
    """Cada variable de una tarjeta de normalidad: su tabla y, detrás, su gráfico Q-Q."""
    view = card.view
    parts: list[Any] = []
    for block in view.normality:
        parts += _normality_table(block)
        if block.figure_index is not None:
            figure = view.figures[block.figure_index]
            parts += _figure(figure, card.images.get((figure.variable, figure.chart)))
    return parts


def _unavailable(state: str, reason: str | None) -> str:
    return " ".join(part for part in (text("pantalla", f"resultado_{state}"), reason) if part)


def prepare_picture(png: bytes) -> Picture:
    """Un gráfico ya dibujado (E-21), listo para incrustar: sus píxeles tal cual, sobre blanco.

    Kaleido entrega un PNG con canal alfa, y reportlab lo incrustaría como dos imágenes, la de
    color y su máscara de transparencia, con una huella de cada una. Los gráficos se dibujan
    sobre fondo blanco, así que la máscara es opaca y no cambia nada de lo que se ve: se aplana
    antes. Si alguna vez llegara transparencia, se pinta sobre blanco, que es lo que enseñaría
    la página.

    Es trabajo de CPU que no depende del documento: la exportación lo hace con cada imagen en
    cuanto se dibuja, mientras el navegador dibuja la siguiente (medida de rendimiento).
    """
    image = _on_paper(png)
    pixels = zlib.compress(image.tobytes())
    name = f"grafico{hashlib.sha256(pixels).hexdigest()[:32]}"
    return Picture(width=image.width, height=image.height, pixels=pixels, name=name)


class _Picture(Flowable):  # type: ignore[misc]  # reportlab no publica tipos
    """Un gráfico preparado, a lo ancho de la página.

    Se escribe como objeto de imagen del PDF con sus píxeles ya comprimidos. ``drawImage`` los
    volvería a sacar de la imagen, a sacar su huella MD5 y a comprimir: unos 70 ms por gráfico de
    3000 × 1875 píxeles. Lo que se escribe es lo que él escribiría: ``/Filter /FlateDecode``, RGB
    de 8 bits y sin máscara.
    """

    def __init__(self, picture: Picture, width: float, height: float) -> None:
        super().__init__()
        self._picture = picture
        self.width = width
        self.height = height

    def wrap(self, available_width: float, available_height: float) -> tuple[float, float]:
        return self.width, self.height

    def draw(self) -> None:
        canvas = self.canv
        picture = self._picture
        reference = canvas._doc.getXObjectName(picture.name)
        if not canvas._doc.idToObject.get(reference):
            image = pdfdoc.PDFImageXObject(picture.name)
            image.width, image.height = picture.width, picture.height
            image.bitsPerComponent = 8
            image.colorSpace = "DeviceRGB"
            image._filters = ("FlateDecode",)
            image.streamContent = picture.pixels
            image.mask = None
            canvas._setXObjects(image)
            canvas._doc.Reference(image, reference)
            canvas._doc.addForm(picture.name, image)
        canvas.saveState()
        canvas.scale(self.width, self.height)
        canvas._code.append(f"/{reference} Do")
        canvas.restoreState()
        canvas._formsinuse.append(picture.name)


def _on_paper(png: bytes) -> PILImage.Image:
    """La imagen en RGB: lo transparente, pintado sobre blanco."""
    image = PILImage.open(io.BytesIO(png))
    if image.mode == "RGB":
        return image
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")
    if rgba.getchannel("A").getextrema() == (255, 255):
        return rgba.convert("RGB")
    paper = PILImage.new("RGBA", rgba.size, (255, 255, 255, 255))
    return PILImage.alpha_composite(paper, rgba).convert("RGB")


def _series(series: SeriesTableView) -> list[Any]:
    """Los puntos de unas líneas por filas o por otra variable (RNF-ACC-05).

    Solo si la tabla está entera, con la misma cifra de cada punto que la pantalla (RF-OUT-05). Con
    más puntos de los que lista la pantalla (:data:`app.services.canvas.SERIES_ROWS_SHOWN`), la
    tabla parcial ocuparía decenas de páginas y alargaría la operación más justa de la Tabla 21: el
    documento dice cuántos son y dónde están.
    """
    if not series.complete:
        return [
            _p(
                text(
                    "exportacion",
                    "puntos_sin_tabla",
                    total=series.total,
                    maximo=len(series.rows),
                ),
                _NOTE,
            )
        ]
    return [
        _p(series.label, _ITEM),
        _table(
            (series.x_heading, series.y_heading),
            series.rows,
            (0.5 * _PAGE_WIDTH, 0.5 * _PAGE_WIDTH),
        ),
    ]


def _figure(figure: FigureView, image: bytes | Picture | None) -> list[Any]:
    parts: list[Any] = [_p(figure.title, _SUBSECTION)]
    if figure.error is not None:
        parts.append(_p(figure.error, _NOTE))
        return parts
    if figure.case_count is not None:
        parts.append(_p(text("pantalla", "grafico_casos", casos=figure.case_count), _NOTE))
    if image is not None:
        width = _PAGE_WIDTH
        picture = image if isinstance(image, Picture) else prepare_picture(image)
        parts.append(_Picture(picture, width=width, height=width * _FIGURE_RATIO))
    if figure.alt_text:
        parts.append(_p(figure.alt_text, _NOTE))
    parts += [_p(warning, _NOTE) for warning in figure.warnings]
    if figure.table is not None:
        parts += _frequency_table(figure.table)
    elif figure.series is not None:
        parts += _series(figure.series)
    elif figure.box:
        parts += [
            _p(figure.data_label or "", _ITEM),
            _pairs(
                list(figure.box),
                (
                    text("pantalla", "tabla_medidas_medida"),
                    text("pantalla", "tabla_medidas_valor"),
                ),
            ),
        ]
    return parts


def _explanation(label: str, variable: str, view: ExplanationView) -> list[Any]:
    heading = (
        text("exportacion", "explicacion_de", medida=label, variable=variable)
        if variable
        else label
    )
    parts: list[Any] = [
        _p(heading, _ITEM),
        _p(view.definition),
        _p(view.formula_latex, _FORMULA),
        _p(text("exportacion", "explicacion_convenio", convenio=view.convention), _NOTE),
        _p(view.substitution, _FORMULA),
    ]
    if view.ordering is not None:
        parts.append(_p(view.ordering.title, _NOTE))
        parts += [_p(f"{name}: {value}", _NOTE) for name, value in view.ordering.rows]
    if view.result:
        parts.append(_p(text("exportacion", "explicacion_resultado", valor=view.result), _NOTE))
    if view.alternative:
        parts.append(_p(view.alternative, _NOTE))
    parts.append(_p(view.reference, _NOTE))
    return [KeepTogether(parts)]


def _card(card: CardExport, document: ExportDocument) -> list[Any]:
    view = card.view
    parts: list[Any] = [_p(view.title, _SECTION), _p(view.convention, _NOTE)]
    if view.failure:
        parts.append(_p(view.failure, _NOTE))
    if view.without_data:
        parts.append(_p(text("pantalla", "tarjeta_sin_datos"), _NOTE))
    parts += [_p(text("pantalla", "tarjeta_variable_ausente", variable=name), _NOTE) for name in view.absent]  # fmt: skip
    parts += _measures(view)
    if view.normality:
        parts += _normality(card)
    else:
        for figure in view.figures:
            parts += _figure(figure, card.images.get((figure.variable, figure.chart)))
    if document.explanations:
        explained = list(card_explanations(card, editorial=document.editorial))
        if explained:
            parts.append(_p(text("exportacion", "explicacion_titulo"), _SUBSECTION))
            for result in explained:
                parts += _explanation(result.label, result.variable, result.view)
    return parts


def _sampling(sampling: SamplingView, document: ExportDocument) -> list[Any]:
    parts: list[Any] = [
        _p(sampling.title, _SECTION),
        _pairs(
            list(sampling.rows),
            (text("exportacion", "columna_dato"), text("exportacion", "columna_valor")),
        ),
    ]
    parts += [_p(warning, _NOTE) for warning in sampling.warnings]
    if document.explanations:
        parts.append(_p(text("exportacion", "explicacion_titulo"), _SUBSECTION))
        parts += _explanation(sampling.title, "", sampling.explanation)
    return parts


def _by_module(document: ExportDocument) -> list[tuple[CardModule, list[Any]]]:
    """Lo que se exporta, repartido por tipo de cálculo y en el orden de la barra de módulos.

    El lienzo acumula las tarjetas según se piden, así que un Descriptivo, unos Gráficos y otro
    Descriptivo salían intercalados en el informe. El cliente pidió verlos por tipo (bitácora del
    23-sep-2026). El tamaño de muestra no tiene tarjetas: son las vistas de ``samplings``.
    """
    reparto: list[tuple[CardModule, list[Any]]] = []
    for module in CARD_MODULES:
        cards = [card for card in document.cards if card.view.recipe.module == module]
        samplings = list(document.samplings) if module == "muestra" else []
        if cards or samplings:
            reparto.append((module, [*cards, *samplings]))
    return reparto


def _index(reparto: Sequence[tuple[CardModule, list[Any]]]) -> list[Any]:
    """El índice de la portada: qué tipos trae el informe y cuántos resultados hay de cada uno."""
    if not reparto:
        return []
    partes: list[Any] = [_p(text("exportacion", "indice_titulo"), _SECTION)]
    for module, piezas in reparto:
        tipo = text("pantalla", f"modulo_{module}")
        clave = "indice_entrada_uno" if len(piezas) == 1 else "indice_entrada_varios"
        partes.append(_p(text("exportacion", clave, tipo=tipo, cuantos=len(piezas)), _BODY))
    return partes


def build_pdf(document: ExportDocument) -> bytes:
    """El documento PDF de una exportación, en memoria.

    No lanza ningún proceso ni consulta nada: escribe lo que ya trae ``document``.
    """
    _register_fonts()
    buffer = io.BytesIO()
    template = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
        title=text("exportacion", "titulo"),
        author=text("exportacion", "membrete"),
        subject=document.identifier,
        creator=text("exportacion", "membrete"),
        # Sin fecha ni identificador aleatorios: la misma exportación da el mismo archivo.
        invariant=1,
    )
    reparto = _by_module(document)
    story: list[Any] = [*_cover(document), *_index(reparto)]
    for module, piezas in reparto:
        story.append(PageBreak())
        story.append(_p(text("pantalla", f"modulo_{module}"), _MODULE))
        for numero, pieza in enumerate(piezas):
            if numero:
                story.append(PageBreak())
            story += (
                _sampling(pieza, document)
                if isinstance(pieza, SamplingView)
                else _card(pieza, document)
            )
    if not document.cards and not document.samplings:
        story += [Spacer(1, 6), _p(text("exportacion", "sin_resultados"), _NOTE)]
    template.build(story)
    return buffer.getvalue()
