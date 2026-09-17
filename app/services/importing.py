"""Importación de archivos CSV, TSV y XLSX (RF-IMP-01 a RF-IMP-10, CU-02, E-13).

Cada decisión que suele salir mal al importar se toma aquí de forma explícita:

**Formato.** Por la extensión: .csv, .tsv o .xlsx. Un .xlsm, que puede traer macros,
no se admite (RF-IMP-01, RF-IMP-10).

**Codificación** (RF-IMP-03). La marca de orden de bytes identifica UTF-8 con BOM. Si
no la hay y el archivo se decodifica como UTF-8, es UTF-8. Si no se decodifica pero
contiene secuencias multibyte válidas, sigue siendo UTF-8 con algún byte dañado: leerlo
como Windows-1252 estropearía en silencio todas sus tildes. Si no las contiene, es
Windows-1252. Lo que no se puede decodificar no descarta el archivo: la celda queda
ilegible y se cuenta (RF-IMP-09).

**Delimitador** (RF-IMP-02). Se prueban el punto y coma, la coma y el tabulador sobre
las primeras filas, respetando las comillas, y gana el que da a más filas la misma
anchura, y a igualdad, más columnas. El usuario puede corregirlo.

**Separador decimal** (RF-IMP-05). Se decide columna a columna, cada una con todos sus
valores y solo con los suyos, nunca valor a valor. «74,5» solo puede ser un decimal, porque
un separador de miles va siempre seguido de tres cifras, pero «1,550» puede ser 1550 o 1.55.
Si ningún valor de la columna lo resuelve, o si la columna usa las dos convenciones, no se
decide: la vista previa pide confirmación por esa columna, aunque otra columna del archivo
muestre la convención (decisión 1 tras la revisión E-28). Se responde por columna, o para
todo el archivo de una vez.

**Celdas.** Se recortan los espacios; una celda vacía es un valor ausente, nunca un
cero (RF-DAT-06). Una fila en blanco entre filas con datos es un caso con todos sus
valores ausentes, porque así queda una celda vacía en un archivo de una columna (el
caso 5 del Anexo B.8); las del principio y el final del archivo no son casos. La escala
de cada columna se infiere con las reglas de RF-TIP-02 (``core.inference``).

**Límites** (RF-IMP-08, RNF-REN-04). Un envío que no puede caber ni siquiera se recibe
(``app.middleware.UploadSizeLimitMiddleware``), y el tamaño exacto del archivo se
comprueba antes de copiarlo. Las filas se cuentan todas, pero a partir del límite ya no
se guardan, así que el mensaje da el total sin agotar la memoria. Un libro que se
descomprimiría a más de veinte veces el tamaño máximo se rechaza antes de abrirlo.

**Seguridad** (RNF-SEG-03, RF-IMP-10). El archivo se copia a un directorio temporal
propio de la petición y se borra en cuanto termina, haya ido bien o mal. De un XLSX
solo se leen los valores guardados: ninguna fórmula se evalúa, ningún vínculo externo
se sigue y ninguna macro se carga. El XML se analiza con el expat de Python, que limita
la expansión de entidades.
"""

from __future__ import annotations

import codecs
import csv
import io
import math
import re
import shutil
import tempfile
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Final, cast

import openpyxl

from app.config import Settings
from app.errors import ApiError
from app.logging_config import get_logger
from app.resources import text
from app.schemas.common import API_SCALE
from app.schemas.datasets import (
    DataOrigin,
    DecimalSeparator,
    Delimiter,
    ImportFormat,
    ImportPreview,
    PendingDecision,
    PreviewColumn,
    TextEncoding,
)
from app.schemas.errors import ErrorDetail
from core.inference import ScaleInference, infer_scale
from core.models import DomainError, Scale
from core.scales import Typing, category_text, type_variable

__all__ = [
    "MIB",
    "PREVIEW_ROWS",
    "TEMPORARY_PREFIX",
    "UNREADABLE",
    "DecimalDecision",
    "ImportLimits",
    "ImportOptions",
    "ImportResult",
    "RawCell",
    "RawTable",
    "ScaleDeclaration",
    "TypedColumn",
    "Unreadable",
    "check_confirmable",
    "decide_decimal_separator",
    "decode_text",
    "detect_delimiter",
    "file_format",
    "file_too_large",
    "import_file",
    "import_upload",
    "megabytes",
    "parse_number",
    "read_delimited",
    "read_workbook",
    "thousands",
]

_logger = get_logger(__name__)

MIB: Final = 1024 * 1024
PREVIEW_ROWS: Final = 20
"""Filas de la vista previa (RF-IMP-07)."""

TEMPORARY_PREFIX: Final = "ce-uda-importacion-"
"""Prefijo del directorio temporal de cada importación."""

SAMPLE_CHARS: Final = 64 * 1024
SAMPLE_RECORDS: Final = 50
"""Muestra con la que se detecta el delimitador."""

XLSX_MAX_EXPANSION: Final = 20
"""Un libro no puede descomprimirse a más de este múltiplo del tamaño máximo de archivo.

Una hoja de cálculo real se comprime unas diez veces; el doble de margen deja pasar
cualquier libro legítimo y detiene una bomba de descompresión antes de abrirla.
"""


class Unreadable:
    """Una celda que no se ha podido leer: bytes que no decodifican o un error de hoja de cálculo."""

    _instance: Unreadable | None = None

    def __new__(cls) -> Unreadable:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "UNREADABLE"


UNREADABLE: Final = Unreadable()

RawCell = str | int | float | Unreadable | None
"""Una celda tal como sale del archivo: texto, número de hoja de cálculo, ilegible o vacía."""


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """Límites de importación, de la configuración (RF-IMP-08, RNF-REN-02)."""

    max_bytes: int
    max_rows: int
    max_columns: int

    @classmethod
    def from_settings(cls, settings: Settings) -> ImportLimits:
        return cls(
            max_bytes=settings.max_file_mb * MIB,
            max_rows=settings.max_rows,
            max_columns=settings.max_columns,
        )


@dataclass(frozen=True, slots=True)
class ScaleDeclaration:
    """La escala que el usuario declara para una columna antes de importarla (CU-02, 7a).

    Sustituye a la inferida con las mismas reglas que un cambio de escala posterior
    (RF-TIP-04). Una ordinal sin orden recibe el de aparición de sus categorías, para que el
    usuario lo corrija antes de confirmar: el sistema nunca lo deduce (RF-TIP-03).
    """

    column: str
    scale: Scale
    categories: tuple[str, ...] | None = None
    complete: bool = False
    """Si las categorías de la columna que el orden no nombra se añaden al final, en el orden en
    que aparecen. Lo pide la pantalla, para que ninguna se pierda al cambiar la lectura del
    archivo; en la interfaz de programación, lo que el orden no nombra no es interpretable."""


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """Cómo leer el archivo. Lo automático se detecta; lo demás lo ha corregido el usuario."""

    delimiter: Delimiter = Delimiter.AUTO
    encoding: TextEncoding = TextEncoding.AUTO
    header: bool = True
    decimal_separator: DecimalSeparator = DecimalSeparator.AUTO
    """El separador de todo el archivo; con ``AUTO``, el que digan los valores de cada columna."""

    sheet: str | None = None
    scales: tuple[ScaleDeclaration, ...] = ()
    """Escalas declaradas por el usuario; las columnas que no aparecen, con la inferida."""

    decimal_separators: Mapping[str, DecimalSeparator] = field(default_factory=dict)
    """El separador que responde el usuario para cada columna (RF-IMP-05, decisión 1 tras la
    revisión E-28). Manda, en su columna, sobre el de todo el archivo."""


@dataclass(frozen=True, slots=True)
class RawTable:
    """Las columnas de un archivo, con sus celdas sin interpretar."""

    names: list[str]
    columns: list[list[RawCell]]
    row_count: int


@dataclass(frozen=True, slots=True)
class TypedColumn:
    """Una columna interpretada: números si es métrica, textos si no."""

    name: str
    values: list[int | float | str | None]
    inference: ScaleInference
    missing_n: int
    uninterpretable_n: int
    typing: Typing | None = None
    """La tipificación declarada por el usuario; ``None`` si se importa con la inferida."""


@dataclass(frozen=True, slots=True)
class ImportResult:
    """La vista previa y todas las columnas leídas, para crear el conjunto al confirmar."""

    preview: ImportPreview
    columns: tuple[TypedColumn, ...]
    unknown_scales: tuple[str, ...] = ()
    """Columnas con una escala declarada que el archivo no tiene: no se ha aplicado."""

    unknown_separators: tuple[str, ...] = ()
    """Columnas con un separador decimal respondido que el archivo no tiene: no se ha aplicado."""


# ─────────────────────────────── errores ───────────────────────────────


def megabytes(size: int) -> str:
    """Tamaño en MB con dos decimales, hacia arriba: un archivo que no cabe nunca parece caber."""
    return f"{math.ceil(size * 100 / MIB) / 100:.2f}"


def file_too_large(size: int, max_bytes: int) -> ApiError:
    """Rechazo por tamaño, con el límite y el tamaño recibido (RF-IMP-08)."""
    return ApiError(
        413,
        "archivo_demasiado_grande",
        text(
            "errores", "archivo_demasiado_grande", recibido=megabytes(size), limite=max_bytes // MIB
        ),
    )


def _import_error(
    kind: str,
    message: str,
    *,
    row: int | None = None,
    column: str | None = None,
    location: Sequence[str] = ("body", "archivo"),
) -> ApiError:
    detail = ErrorDetail(
        location=list(location), row=row, column=column, type=kind, message=message
    )
    return ApiError(422, "importacion", text("errores", "importacion"), [detail])


def thousands(number: int) -> str:
    """Un número entero con espacios duros entre los miles: «100 000» no se parte."""
    return f"{number:,}".replace(",", "\u00a0")  # espacio duro: 100 000 no se parte


# ─────────────────────────────── formato y codificación ───────────────────────────────

_EXTENSIONS: Final[dict[str, ImportFormat]] = {
    ".csv": DataOrigin.CSV,
    ".tsv": DataOrigin.TSV,
    ".xlsx": DataOrigin.XLSX,
}

_UTF8_MULTIBYTE: Final = re.compile(
    rb"[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}"
)


def file_format(filename: str | None) -> ImportFormat:
    """Formato por la extensión (RF-IMP-01). Cualquier otro se rechaza con 415.

    El rechazo se señala en el archivo, y dice qué formatos se admiten y qué hacer (RF-IUS-07).
    """
    origin = _EXTENSIONS.get(Path(filename).suffix.lower()) if filename else None
    if origin is None:
        message = text("errores", "formato_no_admitido")
        detail = ErrorDetail(
            location=["body", "archivo"], type="formato_no_admitido", message=message
        )
        raise ApiError(415, "formato_no_admitido", message, [detail])
    return origin


def decode_text(data: bytes, choice: TextEncoding) -> tuple[str, TextEncoding]:
    """Texto del archivo y la codificación con que se ha leído (RF-IMP-03)."""
    has_bom = data.startswith(codecs.BOM_UTF8)
    body = data[len(codecs.BOM_UTF8) :] if has_bom else data
    if choice is TextEncoding.WINDOWS_1252:
        return data.decode("cp1252", errors="replace"), choice
    if choice in (TextEncoding.UTF8, TextEncoding.UTF8_BOM):
        return body.decode("utf-8", errors="replace"), choice
    if has_bom:
        return body.decode("utf-8", errors="replace"), TextEncoding.UTF8_BOM
    try:
        return data.decode("utf-8"), TextEncoding.UTF8
    except UnicodeDecodeError:
        if _UTF8_MULTIBYTE.search(data):
            return data.decode("utf-8", errors="replace"), TextEncoding.UTF8
        return data.decode("cp1252", errors="replace"), TextEncoding.WINDOWS_1252


# ─────────────────────────────── delimitador ───────────────────────────────

_CHARACTERS: Final = {Delimiter.COMMA: ",", Delimiter.SEMICOLON: ";", Delimiter.TAB: "\t"}


def _record_widths(sample: str, character: str, *, drop_last: bool) -> list[int]:
    reader = csv.reader(io.StringIO(sample, newline=""), delimiter=character)
    widths: list[int] = []
    try:
        for record in reader:
            if any(field.strip() for field in record):
                widths.append(len(record))
            if len(widths) > SAMPLE_RECORDS:
                break
    except csv.Error:
        pass
    if drop_last and widths:
        widths.pop()
    return widths[:SAMPLE_RECORDS]


def detect_delimiter(text_content: str, origin: DataOrigin) -> Delimiter:
    """Delimitador que da a más filas la misma anchura, con más de una columna (RF-IMP-02)."""
    if origin is DataOrigin.TSV:
        preference = (Delimiter.TAB, Delimiter.SEMICOLON, Delimiter.COMMA)
    else:
        preference = (Delimiter.SEMICOLON, Delimiter.COMMA, Delimiter.TAB)
    sample = text_content[:SAMPLE_CHARS]
    truncated = len(text_content) > SAMPLE_CHARS
    best: tuple[tuple[float, int, int], Delimiter] | None = None
    for rank, delimiter in enumerate(preference):
        widths = _record_widths(sample, _CHARACTERS[delimiter], drop_last=truncated)
        if not widths:
            continue
        width, occurrences = Counter(widths).most_common(1)[0]
        if width < 2:
            continue
        key = (occurrences / len(widths), width, -rank)
        if best is None or key > best[0]:
            best = (key, delimiter)
    if best is not None:
        return best[1]
    return Delimiter.TAB if origin is DataOrigin.TSV else Delimiter.COMMA


# ─────────────────────────────── números y separador decimal ───────────────────────────────

_NUMBER: Final = {
    DecimalSeparator.POINT: re.compile(
        r"[+-]?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
    ),
    DecimalSeparator.COMMA: re.compile(
        r"[+-]?(?:(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?|,[0-9]+)(?:[eE][+-]?[0-9]+)?"
    ),
}
_GROUPING: Final = {DecimalSeparator.POINT: ",", DecimalSeparator.COMMA: "."}


def parse_number(token: str, separator: DecimalSeparator) -> int | float | None:
    """Número finito escrito con ese separador decimal, o ``None`` si no lo es.

    Admite signo, separador de miles en grupos de tres y notación científica. Un
    entero sin decimales ni exponente se lee como entero.
    """
    pattern = _NUMBER.get(separator)
    if pattern is None or pattern.fullmatch(token) is None:
        return None
    normalized = token.replace(_GROUPING[separator], "")
    if separator is DecimalSeparator.COMMA:
        normalized = normalized.replace(",", ".")
    try:
        if "." not in normalized and "e" not in normalized.lower():
            return int(normalized)
        number = float(normalized)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


_TEXT_OR_EMPTY: Final = frozenset({str, type(None)})


class _Verdict(Enum):
    POINT = "punto"
    COMMA = "coma"
    AMBIGUOUS = "ambiguo"
    CONFLICT = "contradictorio"


@dataclass(frozen=True, slots=True)
class DecimalDecision:
    """El separador decimal de cada columna y las columnas que esperan confirmación (RF-IMP-05).

    ``separators`` tiene el de cada columna con decimales ya decidida: por sus propios valores,
    por lo que el usuario ha respondido para ella o por lo que ha elegido para todo el archivo.
    Una columna sin decimales no está, porque se lee igual con los dos. ``undecided`` son las
    que siguen siendo ambiguas.
    """

    separators: Mapping[str, DecimalSeparator] = field(default_factory=dict)
    undecided: tuple[str, ...] = ()

    @property
    def separator(self) -> DecimalSeparator | None:
        """El de todo el archivo: el de todas sus columnas con decimales, si coinciden.

        ``None`` si no hay decimales, si alguna columna espera confirmación o si no coinciden.
        """
        distinct = set(self.separators.values())
        if self.undecided or len(distinct) != 1:
            return None
        return distinct.pop()


def _column_verdict(cells: Sequence[RawCell]) -> _Verdict | None:
    """Qué dice una columna del separador decimal, o ``None`` si no dice nada.

    Solo opinan las columnas cuyos textos son todos números en alguna convención: las
    comas de «Calle 5, portal 2» no dicen nada. Los números guardados como número en
    una hoja de cálculo no tienen separador y tampoco opinan.

    Se decide por columnas y no celda a celda, que costaba unos 4 s en un archivo de 10 MB
    (medida de rendimiento), con dos observaciones sobre los dos patrones:

    - un texto sin coma ni punto es un número en las dos convenciones o en ninguna, así que una
      columna sin separadores no puede opinar: se sabe sin mirar sus celdas una a una;
    - un texto que es número en una convención y no en la otra lleva algún separador. Si todos
      lo son en la del punto y alguno no en la de la coma, la columna dice punto; si ninguna
      convención los cubre todos pero cada uno es número en alguna, dice las dos.
    """
    if _TEXT_OR_EMPTY.issuperset(map(type, cells)) and "" not in cells:
        # Solo textos y celdas vacías, como en todo CSV: se separan en C. Mirar la clase de cada
        # celda eran cinco millones de pasos en un archivo de 10 MB (medida de rendimiento).
        tokens = list(filter(None, cast("list[str | None]", cells)))
    else:
        tokens = [cell for cell in cells if isinstance(cell, str)]
    joined = "\n".join(tokens)
    if "," not in joined and "." not in joined:
        return None
    as_point = _NUMBER[DecimalSeparator.POINT].fullmatch
    as_comma = _NUMBER[DecimalSeparator.COMMA].fullmatch
    point = all(map(as_point, tokens))
    comma = all(map(as_comma, tokens))
    if point and comma:
        return _Verdict.AMBIGUOUS
    if point:
        return _Verdict.POINT
    if comma:
        return _Verdict.COMMA
    if all(as_point(token) or as_comma(token) for token in tokens):
        return _Verdict.CONFLICT
    return None


_DECIDED: Final = {_Verdict.POINT: DecimalSeparator.POINT, _Verdict.COMMA: DecimalSeparator.COMMA}


def decide_decimal_separator(
    columns: Sequence[tuple[str, Sequence[RawCell]]],
    *,
    chosen: DecimalSeparator = DecimalSeparator.AUTO,
    answers: Mapping[str, DecimalSeparator] | None = None,
) -> DecimalDecision:
    """El separador decimal de cada columna, con todos sus valores y solo con los suyos (RF-IMP-05).

    La evidencia de una columna no resuelve otra ambigua ni vuelve dudosa una decidida: «si la
    ambigüedad persiste, deberá solicitar confirmación al usuario en lugar de decidir por su
    cuenta», y se pregunta por cada columna (decisión 1 tras la revisión E-28). Lo que el usuario
    responde para una columna manda sobre lo elegido para todo el archivo, y esto, sobre lo que
    dicen los valores.

    Args:
        columns: el nombre y las celdas de cada columna, en su orden.
        chosen: el separador elegido para todo el archivo; ``AUTO`` si no se ha elegido.
        answers: el que se ha respondido para cada columna.
    """
    answered = answers or {}
    separators: dict[str, DecimalSeparator] = {}
    undecided: list[str] = []
    for name, cells in columns:
        verdict = _column_verdict(cells)
        if verdict is None:
            continue
        if name in answered:
            separators[name] = answered[name]
        elif chosen is not DecimalSeparator.AUTO:
            separators[name] = chosen
        elif verdict in _DECIDED:
            separators[name] = _DECIDED[verdict]
        else:
            undecided.append(name)
    return DecimalDecision(separators=separators, undecided=tuple(undecided))


# ─────────────────────────────── tabla ───────────────────────────────


class _UnreadableRecordError(Exception):
    """El lector no puede seguir: comillas sin cerrar, un carácter nulo, un libro roto."""


def _text_cell(field: str) -> RawCell:
    value = field.strip()
    if not value:
        return None
    if "�" in value:
        return UNREADABLE
    return value


def _generated_name(position: int) -> str:
    return text("importacion", "columna_sin_nombre", numero=position)


def _header_names(cells: Sequence[RawCell]) -> list[str]:
    """Nombres únicos a partir del encabezado (RF-DAT-03).

    Un encabezado vacío se llama por su posición, «Columna 2», y uno repetido lleva el
    número de su aparición, «Puntaje (3)», sin chocar con ningún nombre del archivo.
    """
    raw = [cell if isinstance(cell, str) else None for cell in cells]
    while raw and raw[-1] is None:
        raw.pop()
    originals = {name for name in raw if name is not None}
    used: set[str] = set()
    names: list[str] = []
    for position, original in enumerate(raw, start=1):
        base = original if original is not None else _generated_name(position)
        candidate, suffix = base, 2
        while candidate in used or (candidate != original and candidate in originals):
            candidate, suffix = f"{base} ({suffix})", suffix + 1
        used.add(candidate)
        names.append(candidate)
    return names


def _table(records: Iterable[list[RawCell]], *, header: bool, limits: ImportLimits) -> RawTable:
    """Columnas de los registros, con el encabezado, los límites y las filas en blanco.

    Una fila en blanco entre dos filas con datos es un caso con todos sus valores
    ausentes: en un archivo de una sola columna, así queda una celda vacía (Anexo B.8).
    Las filas en blanco antes de la primera fila con datos y después de la última no son
    casos, sino el principio y el final del archivo; por eso las del medio solo se
    añaden al llegar la siguiente fila con datos.

    Las filas se guardan tal cual y se reparten en columnas al final, todas a la vez: celda a
    celda, repartirlas costaba casi medio segundo en un archivo de 10 MB (medida de rendimiento).
    """
    names: list[str] | None = None
    rows: list[Sequence[RawCell]] = []
    row_count = 0
    blank_rows = 0

    def add_row(cells: Sequence[RawCell]) -> None:
        nonlocal row_count
        row_count += 1
        if row_count <= limits.max_rows:
            rows.append(cells)

    try:
        for cells in records:
            if all(cell is None for cell in cells):
                if names is not None:
                    blank_rows += 1
                continue
            if names is None:
                if header:
                    names = _header_names(cells)
                else:
                    width = max(index for index, cell in enumerate(cells) if cell is not None) + 1
                    names = [_generated_name(position) for position in range(1, width + 1)]
                if len(names) > limits.max_columns:
                    raise _import_error(
                        "demasiadas_columnas",
                        text(
                            "importacion",
                            "demasiadas_columnas",
                            recibido=len(names),
                            limite=limits.max_columns,
                        ),
                    )
                if header:
                    continue
            for _ in range(blank_rows):
                add_row(())
            blank_rows = 0
            if any(cell is not None for cell in cells[len(names) :]):
                raise _import_error(
                    "fila_con_celdas_de_mas",
                    text("importacion", "fila_con_celdas_de_mas", fila=row_count + 1),
                    row=row_count + 1,
                )
            add_row(cells)
    except _UnreadableRecordError:
        if names is None and header:
            raise _import_error(
                "archivo_danado", text("importacion", "archivo_danado_en_encabezado")
            ) from None
        row = row_count + blank_rows + 1
        raise _import_error(
            "archivo_danado", text("importacion", "archivo_danado_en_fila", fila=row), row=row
        ) from None
    if row_count > limits.max_rows:
        raise _import_error(
            "demasiadas_filas",
            text(
                "importacion",
                "demasiadas_filas",
                recibido=thousands(row_count),
                limite=thousands(limits.max_rows),
            ),
        )
    return RawTable(
        names=names or [], columns=_columns(rows, len(names or [])), row_count=row_count
    )


def _columns(rows: Sequence[Sequence[RawCell]], width: int) -> list[list[RawCell]]:
    """Las columnas de unas filas. Una fila corta se completa con celdas vacías, y lo que le
    sobra a una larga, que a estas alturas solo pueden ser celdas vacías, se descarta."""
    if not width:
        return []
    padding: tuple[RawCell, ...] = (None,) * width

    def rectangular(row: Sequence[RawCell]) -> Sequence[RawCell]:
        if len(row) == width:
            return row
        if len(row) > width:
            return row[:width]
        return (*row, *padding[len(row) :])

    if not rows:
        return [[] for _ in range(width)]
    return [list(column) for column in zip(*map(rectangular, rows), strict=True)]


def read_delimited(
    text_content: str, delimiter: Delimiter, *, header: bool, limits: ImportLimits
) -> RawTable:
    """Tabla de un texto delimitado (CSV o TSV), con comillas a la manera de una hoja de cálculo."""
    reader = csv.reader(
        io.StringIO(text_content, newline=""), delimiter=_CHARACTERS[delimiter], strict=True
    )
    # Lo que solo puede estar en una celda si está en el texto se busca una vez en el texto, y
    # no en cada celda: en un archivo de 10 MB son cuatro millones de búsquedas.
    has_null = "\x00" in text_content
    has_replacement = "�" in text_content

    def records() -> Iterator[list[RawCell]]:
        while True:
            try:
                record = next(reader)
            except StopIteration:
                return
            except csv.Error as error:
                raise _UnreadableRecordError from error
            # Desde Python 3.11 el lector acepta caracteres nulos, pero un texto no los
            # lleva: delatan un archivo binario o en UTF-16 con extensión de texto.
            if has_null and any("\x00" in field for field in record):
                raise _UnreadableRecordError
            if has_replacement:
                yield [_text_cell(field) for field in record]
                continue
            stripped: list[RawCell] = list(map(str.strip, record))
            # Casi ningún registro tiene celdas vacías: solo en esos se miran una a una.
            yield [field or None for field in stripped] if "" in stripped else stripped

    return _table(records(), header=header, limits=limits)


def _workbook_cell(cell: object) -> RawCell:
    value = getattr(cell, "value", None)
    if value is None:
        return None
    if getattr(cell, "data_type", None) == "e":
        return UNREADABLE
    if isinstance(value, bool):
        return text("importacion", "verdadero" if value else "falso")
    if isinstance(value, int | float):
        return value if math.isfinite(value) else UNREADABLE
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    return _text_cell(str(value))


def _damaged_workbook(error: BaseException) -> ApiError:
    _logger.info("libro_ilegible", error_type=type(error).__name__)
    return _import_error("archivo_danado", text("importacion", "archivo_danado", formato="XLSX"))


def _check_archive(stream: BinaryIO, limits: ImportLimits) -> None:
    """Un XLSX es un ZIP: se rechaza si está roto o si se descomprimiría en exceso."""
    try:
        with zipfile.ZipFile(stream) as archive:
            expanded = sum(info.file_size for info in archive.infolist())
    except (zipfile.BadZipFile, OSError, ValueError, EOFError) as error:
        raise _damaged_workbook(error) from None
    maximum = XLSX_MAX_EXPANSION * limits.max_bytes
    if expanded > maximum:
        raise _import_error(
            "contenido_demasiado_grande",
            text(
                "importacion",
                "contenido_demasiado_grande",
                recibido=megabytes(expanded),
                limite=maximum // MIB,
            ),
        )


def read_workbook(
    source: Path | bytes, *, sheet: str | None, header: bool, limits: ImportLimits
) -> tuple[list[str], RawTable | None]:
    """Hojas de un libro y la tabla de la elegida; ``None`` si hay que elegir (RF-IMP-06).

    Solo se leen los valores guardados de cada celda (RF-IMP-10). El archivo lo abre y
    lo cierra esta función, no openpyxl: si la biblioteca falla a medio leer, deja sus
    flujos abiertos, y en Windows un archivo abierto no se puede borrar del directorio
    temporal.
    """
    with io.BytesIO(source) if isinstance(source, bytes) else source.open("rb") as stream:
        return _read_workbook_stream(stream, sheet=sheet, header=header, limits=limits)


def _read_workbook_stream(
    stream: BinaryIO, *, sheet: str | None, header: bool, limits: ImportLimits
) -> tuple[list[str], RawTable | None]:
    _check_archive(stream, limits)
    stream.seek(0)
    try:
        workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True, keep_links=False)
    except Exception as error:  # cualquier fallo del lector significa que el libro no se puede leer
        raise _damaged_workbook(error) from None
    try:
        sheets = [worksheet.title for worksheet in workbook.worksheets]
        if not sheets:
            raise _import_error("sin_datos", text("importacion", "sin_datos"))
        if sheet is None and len(sheets) > 1:
            return sheets, None
        chosen = sheets[0] if sheet is None else sheet
        if chosen not in sheets:
            raise _import_error(
                "hoja_inexistente",
                text("importacion", "hoja_inexistente"),
                location=("body", "hoja"),
            )
        worksheet = workbook[chosen]
        # En modo de solo lectura, openpyxl solo devuelve el rango que la hoja declara, y
        # hay exportadores que declaran «A1» sea cual sea su tamaño: se lee la hoja entera.
        worksheet.reset_dimensions()
        rows = worksheet.iter_rows()

        def records() -> Iterator[list[RawCell]]:
            while True:
                try:
                    row = next(rows)
                except StopIteration:
                    return
                except Exception as error:  # el XML de la hoja está roto o es malicioso
                    _logger.info("hoja_ilegible", error_type=type(error).__name__)
                    raise _UnreadableRecordError from error
                yield [_workbook_cell(cell) for cell in row]

        return sheets, _table(records(), header=header, limits=limits)
    finally:
        workbook.close()


# ─────────────────────────────── columnas y vista previa ───────────────────────────────


def _as_text(cell: str | int | float) -> str:
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell)


def _parsed_tokens(tokens: Sequence[str], separator: DecimalSeparator) -> list[int | float] | None:
    """Los números de unos textos que ya son todos números en esa convención, como los lee
    :func:`parse_number`: enteros los que no llevan decimales ni exponente. ``None`` si alguno no
    cabe en doble precisión.

    Por columnas: con los textos juntos, quitar los separadores de miles y cambiar la coma decimal
    son dos sustituciones, y una columna de enteros o de decimales se convierte entera en C.
    """
    if not tokens:
        return []
    joined = "\n".join(tokens).replace(_GROUPING[separator], "")
    if separator is DecimalSeparator.COMMA:
        joined = joined.replace(",", ".")
    parts = joined.split("\n")
    try:
        if "." not in joined and "e" not in joined and "E" not in joined:
            return list(map(int, parts))
        if "e" not in joined and "E" not in joined and joined.count(".") == len(parts):
            decimals = list(map(float, parts))
            return decimals if all(map(math.isfinite, decimals)) else None
        numbers: list[int | float] = []
        for part in parts:
            if "." in part or "e" in part or "E" in part:
                number = float(part)
                if not math.isfinite(number):
                    return None
                numbers.append(number)
            else:
                numbers.append(int(part))
    except ValueError:
        # Un entero de más de 4300 cifras: Python se niega a leerlo, y no es un número útil.
        return None
    return numbers


def _typed_column(name: str, cells: Sequence[RawCell], decision: DecimalDecision) -> TypedColumn:
    # Contar lo que no está cuesta comparar cada celda: con las clases de las celdas a la vista,
    # solo se cuenta lo que hay (medida de rendimiento).
    cell_kinds = set(map(type, cells))
    missing = cells.count(None) if type(None) in cell_kinds else 0
    unreadable = cells.count(UNREADABLE) if Unreadable in cell_kinds else 0
    readable = cast(
        "list[str | int | float | None]",
        [None if isinstance(cell, Unreadable) else cell for cell in cells]
        if unreadable
        else list(cells),
    )
    if name in decision.undecided:
        # Todos sus textos son números en alguna convención: es métrica, pero sus
        # valores no se pueden leer hasta que el usuario elija. Se enseñan tal cual.
        placeholders = [0 if isinstance(cell, str) else cell for cell in readable]
        return TypedColumn(name, readable, infer_scale(placeholders), missing, unreadable)
    # Una columna sin separador no tiene decimales: se lee igual con los dos.
    separator = decision.separators.get(name, DecimalSeparator.POINT)
    kinds = cell_kinds - {type(None), Unreadable}
    if kinds <= {str} and "" not in readable:
        # Solo textos, ninguno vacío: se separan de las celdas vacías en C.
        tokens: list[str] = list(filter(None, cast("list[str | None]", readable)))
    else:
        tokens = [cell for cell in readable if isinstance(cell, str)]
    joined = "".join(tokens)
    numbers: list[int] | list[int | float] | None
    if joined.isascii() and joined.isdigit():
        # Todos son enteros sin signo ni separadores, que en las dos convenciones se leen igual.
        try:
            numbers = list(map(int, tokens))
        except ValueError:
            numbers = None
    elif all(map(_NUMBER[separator].fullmatch, tokens)):
        numbers = _parsed_tokens(tokens, separator)
    else:
        numbers = None
    values: list[int | float | str | None]
    if numbers is None and kinds <= {str}:
        # Un texto se enseña como texto: la columna ya es lo que se enseña.
        values = readable
    elif numbers is None:
        values = [None if cell is None else _as_text(cell) for cell in readable]
    elif len(numbers) == len(readable):
        values = list(numbers)
    else:
        parsed = iter(numbers)
        values = [next(parsed) if isinstance(cell, str) else cell for cell in readable]
    return TypedColumn(name, values, infer_scale(values), missing, unreadable)


def _categories_in_order(values: Sequence[int | float | str | None]) -> tuple[str, ...]:
    """Las categorías en el orden en que aparecen, nunca en el alfabético, que sería un orden
    falso (RF-TIP-03): el de aparición no pretende ser ninguno."""
    return tuple(dict.fromkeys(category_text(value) for value in values if value is not None))


def _declared_column(column: TypedColumn, declaration: ScaleDeclaration) -> TypedColumn:
    """La columna con la escala que declara el usuario, con las reglas de RF-TIP-04.

    Raises:
        ApiError: 422 si la escala no se puede declarar sobre la columna tal como está.
    """
    categories = declaration.categories
    if declaration.scale is Scale.ORDINAL and (categories is None or declaration.complete):
        declared = categories or ()
        known = set(declared)
        present = _categories_in_order(column.values)
        categories = (*declared, *(category for category in present if category not in known))
        if not categories:
            raise _declaration_error(declaration, text("validacion", "ordinal_sin_datos"))
    inferred = Typing(scale=column.inference.scale, identifier=column.inference.identifier)
    try:
        typing = inferred.changed(scale=declaration.scale, categories=categories)
    except DomainError as error:
        raise _declaration_error(declaration, str(error)) from None
    return replace(column, typing=typing)


def _declaration_error(declaration: ScaleDeclaration, message: str) -> ApiError:
    detail = ErrorDetail(
        location=["body", "escalas"],
        column=declaration.column,
        type="tipificacion",
        message=message,
    )
    return ApiError(422, "validacion", text("errores", "validacion"), [detail])


def _preview_column(
    column: TypedColumn, *, pending: bool, separator: DecimalSeparator | None
) -> PreviewColumn:
    """Una columna de la vista previa, con la escala y el separador con los que se importará.

    Con una escala declarada, los valores que no encajan en ella se cuentan con los que no
    se han podido leer (RF-IMP-09, RF-DAT-07). Los de una columna pendiente del separador
    decimal aún no se pueden leer: se cuentan cuando se elige.
    """
    typing = column.typing
    if typing is None:
        return PreviewColumn(
            name=column.name,
            inferred_scale=API_SCALE[column.inference.scale],
            scale=API_SCALE[column.inference.scale],
            categories=None,
            identifier=column.inference.identifier,
            missing_n=column.missing_n,
            uninterpretable_n=column.uninterpretable_n,
            decimal_separator=separator,
        )
    incompatible = (
        0 if pending else type_variable(column.name, column.values, typing).incompatible_n
    )
    return PreviewColumn(
        name=column.name,
        inferred_scale=API_SCALE[column.inference.scale],
        scale=API_SCALE[typing.scale],
        categories=None if typing.categories is None else list(typing.categories),
        identifier=typing.identifier,
        missing_n=column.missing_n,
        uninterpretable_n=column.uninterpretable_n + incompatible,
        decimal_separator=separator,
    )


def _pending_decimal(column: str) -> PendingDecision:
    return PendingDecision(
        kind="separador_decimal_ambiguo",
        column=column,
        options=[DecimalSeparator.POINT.value, DecimalSeparator.COMMA.value],
        message=text("importacion", "separador_decimal_ambiguo"),
    )


def import_file(
    source: Path | bytes,
    *,
    filename: str | None,
    name: str | None,
    options: ImportOptions,
    limits: ImportLimits,
) -> ImportResult:
    """Lee un archivo completo y prepara su vista previa (RF-IMP-01 a RF-IMP-09, CU-02)."""
    origin = file_format(filename)
    size = len(source) if isinstance(source, bytes) else source.stat().st_size
    if size > limits.max_bytes:
        raise file_too_large(size, limits.max_bytes)
    dataset_name = (name or "").strip() or Path(filename or "").stem

    sheets: list[str] = []
    encoding: TextEncoding | None = None
    delimiter: Delimiter | None = None
    if origin is DataOrigin.XLSX:
        sheets, table = read_workbook(
            source, sheet=options.sheet, header=options.header, limits=limits
        )
    else:
        data = source if isinstance(source, bytes) else source.read_bytes()
        content, encoding = decode_text(data, options.encoding)
        delimiter = (
            detect_delimiter(content, origin)
            if options.delimiter is Delimiter.AUTO
            else options.delimiter
        )
        table = read_delimited(content, delimiter, header=options.header, limits=limits)

    if table is None:
        pending = PendingDecision(
            kind="hoja_sin_elegir",
            column=None,
            options=sheets,
            message=text("importacion", "hoja_sin_elegir"),
        )
        preview = ImportPreview(
            name=dataset_name,
            format=origin,
            encoding=None,
            delimiter=None,
            decimal_separator=None,
            header=options.header,
            sheets=sheets,
            sheet=None,
            row_count=0,
            columns=[],
            rows=[],
            pending=[pending],
        )
        return ImportResult(preview=preview, columns=())

    if table.row_count == 0 or not any(
        isinstance(cell, str | int | float) for column in table.columns for cell in column
    ):
        raise _import_error("sin_datos", text("importacion", "sin_datos"))

    decision = decide_decimal_separator(
        list(zip(table.names, table.columns, strict=True)),
        chosen=options.decimal_separator,
        answers=options.decimal_separators,
    )
    declared = {declaration.column: declaration for declaration in options.scales}
    columns = tuple(
        _declared_column(_typed_column(column_name, cells, decision), declared[column_name])
        if column_name in declared
        else _typed_column(column_name, cells, decision)
        for column_name, cells in zip(table.names, table.columns, strict=True)
    )
    names = set(table.names)
    preview = ImportPreview(
        name=dataset_name,
        format=origin,
        encoding=encoding,
        delimiter=delimiter,
        decimal_separator=decision.separator,
        header=options.header,
        sheets=sheets,
        sheet=(sheets[0] if options.sheet is None else options.sheet) if sheets else None,
        row_count=table.row_count,
        columns=[
            _preview_column(
                column,
                pending=column.name in decision.undecided,
                separator=decision.separators.get(column.name),
            )
            for column in columns
        ],
        rows=[
            [column.values[index] for column in columns]
            for index in range(min(PREVIEW_ROWS, table.row_count))
        ],
        pending=[_pending_decimal(column) for column in decision.undecided],
    )
    return ImportResult(
        preview=preview,
        columns=columns,
        unknown_scales=tuple(name for name in declared if name not in names),
        unknown_separators=tuple(name for name in options.decimal_separators if name not in names),
    )


def import_upload(
    stream: BinaryIO,
    *,
    filename: str | None,
    size: int | None,
    name: str | None,
    options: ImportOptions,
    limits: ImportLimits,
) -> ImportResult:
    """Copia la subida a un directorio temporal propio, la lee y lo borra todo (RNF-SEG-03).

    El formato y el tamaño se comprueban antes de copiar nada.
    """
    file_format(filename)
    if size is not None and size > limits.max_bytes:
        raise file_too_large(size, limits.max_bytes)
    with tempfile.TemporaryDirectory(prefix=TEMPORARY_PREFIX) as directory:
        path = Path(directory) / f"importacion{Path(filename or '').suffix.lower()}"
        stream.seek(0)
        with path.open("wb") as destination:
            shutil.copyfileobj(stream, destination, MIB)
        result = import_file(path, filename=filename, name=name, options=options, limits=limits)
    preview = result.preview
    _logger.info(
        "importacion_leida",
        format=preview.format.value,
        rows=preview.row_count,
        columns=len(preview.columns),
        pending=len(preview.pending),
    )
    return result


def _answered_in(pending: PendingDecision) -> list[str | int]:
    """Dónde se responde una decisión pendiente: la hoja, o el separador de su columna."""
    if pending.kind == "hoja_sin_elegir" or pending.column is None:
        return ["body", "hoja"]
    return ["body", "separadoresDecimales", pending.column]


def check_confirmable(preview: ImportPreview) -> None:
    """Rechaza crear el conjunto mientras quede algo por decidir (RF-IMP-05, CU-02).

    Cada decisión pendiente se señala en el campo del formulario que la resuelve: el separador de
    una columna ambigua, en la respuesta para esa columna (decisión 1 tras la revisión E-28).
    """
    if not preview.pending:
        return
    details = [
        ErrorDetail(
            location=_answered_in(pending),
            column=pending.column,
            type=pending.kind,
            message=pending.message,
        )
        for pending in preview.pending
    ]
    raise ApiError(422, "importacion", text("errores", "importacion"), details)
