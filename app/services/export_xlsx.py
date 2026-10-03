"""El libro XLSX de una exportación (E-23, RF-OUT-02, RF-OUT-04, RF-OUT-05, RF-IMP-11).

Lo escribe openpyxl, el mismo paquete con el que se importan las hojas de cálculo (E-13).

- **Las hojas que pide la especificación** (RF-OUT-02): una para los datos de origen, una para
  los estadísticos, una por cada tabla de frecuencias y una para los metadatos; y, si hay pruebas
  de normalidad (ERS v1.8), una con ellas.
- **Ningún texto se convierte en fórmula** (RF-IMP-11). Un valor que empieza por ``=``, ``+``,
  ``-`` o ``@`` es la vía clásica de inyección de fórmulas en una hoja de cálculo. Aquí se
  escribe siempre como texto y con la marca de texto literal de la hoja (``quotePrefix``), que
  es lo que impide que la aplicación lo interprete **sin alterar el valor**: lo exportado sigue
  siendo, carácter a carácter, lo que había (RF-OUT-05).
- **Lo que se ve, y nada más** (RF-OUT-05). Cada cifra lleva el mismo texto que la pantalla, con
  los decimales del convenio: «las cifras exportadas deberán respetar el número de decimales
  configurado». Hasta la revisión E-28 los estadísticos llevaban al lado el valor sin redondear,
  que la ERS no pide y que no respetaba los decimales. El redondeo nunca lo hace esta capa.
- **Cada resultado con su convenio y sus recuentos** (RF-CAL-05, Tabla 16): un libro puede
  reunir análisis calculados con convenios distintos.
- **El mismo libro byte a byte.** Las fechas del archivo son las de la generación, no las del
  reloj de la máquina, así que exportar dos veces lo mismo da el mismo archivo (RF-API-04).
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.worksheet import Worksheet

from app.resources import text
from app.services.canvas import CardView, FrequencyTableView
from app.services.exports import ExportDocument
from core.models import CellValue

__all__ = ["DANGEROUS_PREFIXES", "SHEET_NAME_LIMIT", "build_xlsx", "neutral_text"]

DANGEROUS_PREFIXES: Final = ("=", "+", "-", "@")
"""Los signos con los que empieza una fórmula en una hoja de cálculo (RF-IMP-11, OWASP)."""

SHEET_NAME_LIMIT: Final = 31
"""Largo máximo del nombre de una hoja, y los caracteres que no admite."""

_FORBIDDEN: Final = str.maketrans(dict.fromkeys("[]:*?/\\", " "))
_HEADER_FONT: Final = Font(bold=True)
_WRAP: Final = Alignment(vertical="top", wrap_text=True)
_WIDE: Final = 28
_NARROW: Final = 14


def neutral_text(value: str) -> bool:
    """Si un texto empezaría una fórmula al abrir la hoja (RF-IMP-11)."""
    return value.startswith(DANGEROUS_PREFIXES)


def _cell(sheet: Worksheet, value: CellValue | int | float | str | None, *, header: bool = False) -> Any:  # fmt: skip
    """Una celda con su valor tal cual, escrita como texto si pudiera leerse como fórmula."""
    cell = WriteOnlyCell(sheet, value=value)
    if header:
        cell.font = _HEADER_FONT
    if isinstance(value, str):
        # openpyxl da por fórmula todo lo que empieza por «=»: se declara texto siempre.
        cell.data_type = "s"
        cell.alignment = _WRAP
        if neutral_text(value):
            cell.quotePrefix = True
    return cell


def _row(sheet: Worksheet, values: Sequence[Any], *, header: bool = False) -> None:
    sheet.append([_cell(sheet, value, header=header) for value in values])


def _sheet(book: Workbook, name: str, widths: Sequence[float]) -> Worksheet:
    """Una hoja con un nombre admisible y único."""
    clean = name.translate(_FORBIDDEN).strip()[:SHEET_NAME_LIMIT] or text("exportacion", "hoja_datos")  # fmt: skip
    candidate, number = clean, 1
    while candidate in book.sheetnames:
        number += 1
        suffix = f" ({number})"
        candidate = clean[: SHEET_NAME_LIMIT - len(suffix)] + suffix
    sheet: Worksheet = book.create_sheet(candidate)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(ord("A") + index - 1)].width = width
    return sheet


# ─────────────────────────────── las hojas ───────────────────────────────


def _data_sheets(book: Workbook, document: ExportDocument) -> None:
    """Una hoja por conjunto de origen, con sus columnas y sus filas (RF-OUT-02).

    Cada celda, como la muestra la rejilla, con los números como números y con punto (RF-OUT-05,
    RNF-I18N-02): antes se escribía tal como se guardó, y «74,5» salía como texto.
    """
    for source in document.sources:
        name = text("exportacion", "hoja_datos")
        sheet = _sheet(book, name, [_NARROW] * len(source.columns))
        _row(sheet, source.columns, header=True)
        for row in source.shown_rows():
            _row(sheet, row)


def _statistics_sheet(book: Workbook, document: ExportDocument) -> None:
    """Los estadísticos de todas las tarjetas (RF-OUT-02), cada uno con lo que lo acompaña.

    El valor, con el texto y los decimales de la pantalla (RF-OUT-05); los casos válidos y omitidos
    de su variable, que la Tabla 16 manda mostrar junto a cualquier resultado; y el convenio con el
    que se calculó, que puede ser distinto en cada análisis (RF-CAL-05).
    """
    sheet = _sheet(
        book,
        text("exportacion", "hoja_estadisticos"),
        [_WIDE, _WIDE, _NARROW, _NARROW, _NARROW, 60],
    )
    _row(
        sheet,
        (
            text("exportacion", "columna_variable"),
            text("exportacion", "columna_medida"),
            text("exportacion", "columna_valor"),
            text("exportacion", "columna_validos"),
            text("exportacion", "columna_omitidos"),
            text("exportacion", "columna_convenio"),
        ),
        header=True,
    )
    for card in document.cards:
        for block in card.view.blocks:
            for row in block.measures:
                if row.value is None:
                    continue
                _row(
                    sheet,
                    (
                        block.name,
                        row.label,
                        row.value,
                        block.valid_n,
                        block.missing_n,
                        card.view.convention,
                    ),
                )


def _normality_sheet(book: Workbook, document: ExportDocument) -> None:
    """Las pruebas de normalidad de todas las tarjetas, una fila por prueba y variable (ERS v1.8).

    Con las cifras y la conclusión de la pantalla (RF-OUT-05), si la prueba es la recomendada para su
    n, los casos válidos y omitidos, la media y la desviación típica muestral, sus advertencias y el
    criterio. Una
    prueba que no se puede calcular deja vacías sus cifras y dice por qué; una variable que ha dejado
    de ser métrica, también.
    """
    blocks = [(card.view, block) for card in document.cards for block in card.view.normality]
    if not blocks:
        return
    sheet = _sheet(
        book,
        text("exportacion", "hoja_normalidad"),
        [
            _WIDE,
            _WIDE,
            _NARROW,
            _NARROW,
            _WIDE,
            _NARROW,
            _NARROW,
            _NARROW,
            _NARROW,
            _NARROW,
            60,
            60,
        ],
    )
    _row(
        sheet,
        tuple(
            text("exportacion", key)
            for key in (
                "columna_variable",
                "columna_prueba",
                "columna_estadistico",
                "columna_valor_p",
                "columna_conclusion",
                "columna_recomendada",
                "columna_validos",
                "columna_omitidos",
                "columna_media",
                "columna_desviacion",
                "columna_advertencias",
                "columna_convenio",
            )
        ),
        header=True,
    )
    for view, block in blocks:
        if block.rejection is not None:
            _row(sheet, (block.name, None, None, None, block.rejection, None, block.valid_n, block.missing_n, None, None, None, view.convention))  # fmt: skip
            continue
        for row in block.rows:
            conclusion = (
                row.verdict
                if row.verdict is not None
                else f"{text('pantalla', 'resultado_no_calculable')} {row.reason}"
            )
            _row(
                sheet,
                (
                    block.name,
                    row.label,
                    row.statistic,
                    row.p_value,
                    conclusion,
                    text("exportacion", "si" if row.recommended else "no"),
                    block.valid_n,
                    block.missing_n,
                    block.mean,
                    block.std_dev,
                    " ".join(row.warnings) or None,
                    view.convention,
                ),
            )


def _frequency_sheets(book: Workbook, document: ExportDocument) -> None:
    """Una hoja por cada tabla de frecuencias, con las columnas de la pantalla (RF-OUT-02).

    La tabla empieza en la primera fila, con la marca de clase solo si es por intervalos
    (RF-FRE-01), y acaba en la del total. Debajo, tras una fila en blanco, lo que la tarjeta dice
    junto a ella: el criterio de cierre de los intervalos (RF-FRE-05), el ajuste por redondeo
    (RF-FRE-07) y las advertencias; y los casos válidos y omitidos (Tabla 16).
    """
    for card in document.cards:
        for variable, table in _frequency_tables(card.view):
            prefix = text("exportacion", "hoja_frecuencias")
            sheet = _sheet(
                book,
                text("exportacion", "hoja_frecuencias_de", prefijo=prefix, variable=variable),
                [_WIDE, _NARROW, _NARROW, _NARROW, _NARROW, _NARROW],
            )
            by_interval = table.by_interval
            _row(
                sheet,
                (
                    table.heading,
                    *((text("pantalla", "frecuencias_marca"),) if by_interval else ()),
                    text("pantalla", "frecuencias_fi"),
                    text("pantalla", "frecuencias_hi"),
                    text("pantalla", "frecuencias_fa"),
                    text("pantalla", "frecuencias_ha"),
                ),
                header=True,
            )
            for row in table.rows:
                _row(
                    sheet,
                    (
                        row.label,
                        *((row.midpoint,) if by_interval else ()),
                        row.absolute,
                        row.relative,
                        row.cumulative_absolute,
                        row.cumulative_relative,
                    ),
                )
            _row(
                sheet,
                (
                    text("pantalla", "frecuencias_total"),
                    *((None,) if by_interval else ()),
                    table.total_absolute,
                    table.total_relative,
                    None,
                    None,
                ),
            )
            _row(sheet, ())
            for note in (table.closure_note, table.rounding_note, *table.warnings):
                if note:
                    _row(sheet, (note,))
            _row(sheet, (text("exportacion", "columna_validos"), table.total_absolute))
            _row(sheet, (text("exportacion", "columna_omitidos"), table.missing))
            _row(sheet, (text("exportacion", "columna_convenio"), card.view.convention))


def _frequency_tables(card: CardView) -> Iterator[tuple[str, FrequencyTableView]]:
    for block in card.blocks:
        for table in block.tables:
            yield block.name, table
    for figure in card.figures:
        if figure.table is not None:
            yield figure.variable, figure.table


def _sampling_sheets(book: Workbook, document: ExportDocument) -> None:
    for sampling in document.samplings:
        sheet = _sheet(book, sampling.title, [_WIDE, _WIDE])
        _row(
            sheet,
            (text("exportacion", "columna_dato"), text("exportacion", "columna_valor")),
            header=True,
        )
        for name, value in sampling.rows:
            _row(sheet, (name, value))


def _metadata_sheet(book: Workbook, document: ExportDocument) -> None:
    """De dónde sale el libro (RF-OUT-04), con cada convenio con el que se calculó (RF-CAL-05)."""
    sheet = _sheet(book, text("exportacion", "hoja_metadatos"), [_WIDE, 60])
    _row(
        sheet,
        (text("exportacion", "columna_dato"), text("exportacion", "columna_valor")),
        header=True,
    )
    for name, value in document.metadata:
        _row(sheet, (name, value))


# ─────────────────────────────── el archivo ───────────────────────────────


def _repacked(data: bytes, moment: datetime) -> bytes:
    """El mismo archivo con la fecha de generación en todas sus entradas.

    Un ZIP guarda la hora del reloj en cada entrada, así que sin esto dos exportaciones iguales
    darían archivos distintos.
    """
    stamp = (moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second)
    source = io.BytesIO(data)
    target = io.BytesIO()
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as copy:  # fmt: skip
        for entry in original.infolist():
            fixed = zipfile.ZipInfo(entry.filename, date_time=stamp)
            fixed.compress_type = entry.compress_type
            fixed.external_attr = entry.external_attr
            fixed.create_system = entry.create_system
            copy.writestr(fixed, original.read(entry.filename))
    return target.getvalue()


def build_xlsx(document: ExportDocument) -> bytes:
    """El libro de una exportación, en memoria.

    Las hojas van en el orden de RF-OUT-02: datos, estadísticos, frecuencias y metadatos.
    """
    book = Workbook(write_only=True)
    _data_sheets(book, document)
    _statistics_sheet(book, document)
    _normality_sheet(book, document)
    _frequency_sheets(book, document)
    _sampling_sheets(book, document)
    _metadata_sheet(book, document)

    moment = document.generated_at.astimezone(UTC).replace(tzinfo=None, microsecond=0)
    book.properties.creator = text("exportacion", "membrete")
    book.properties.lastModifiedBy = text("exportacion", "membrete")
    book.properties.title = text("exportacion", "titulo")
    book.properties.description = document.identifier
    book.properties.created = moment
    book.properties.modified = moment
    buffer = io.BytesIO()
    book.save(buffer)
    return _repacked(buffer.getvalue(), moment)
