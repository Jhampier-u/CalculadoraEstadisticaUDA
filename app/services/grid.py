"""Rejilla de datos: las operaciones de edición sobre el contenido de un conjunto (E-18).

RF-DAT-01 a RF-DAT-08, con RF-TIP-01 y RF-IUS-02.

La rejilla no valida nada por su cuenta: envía cada edición al servidor, que la aplica aquí
sobre el contenido del conjunto de la sesión y guarda el resultado. Las operaciones son
funciones puras sobre :class:`GridContent`, que no sabe nada de la base de datos ni de la
pantalla; lo que la pantalla muestra de él lo compone :mod:`app.services.grid_view`.

**Rango usado.** El contenido es la parte usada de la rejilla, como en una hoja de cálculo:

- Las filas en blanco del final no son casos. Las de en medio sí lo son, con todos sus
  valores ausentes, como en la importación. Arriba no se recorta nada: la rejilla no mueve lo
  que se ha escrito en la fila 3.
- Una columna existe desde que se escribe, se pega, se nombra o se tipifica en ella. Las que
  quedan en medio se crean vacías y con nombre propio, «Columna 4», como en la importación.
  Una columna no desaparece al vaciarse: se elimina.

**Celdas** (RF-DAT-05, RF-DAT-06). Lo escrito se guarda como texto, tal como llegó y sin los
espacios de los extremos, y una celda en blanco es un valor ausente, nunca un cero. El número
que dice «74,5» lo lee :mod:`core.scales` con la escala de la columna.

**Escalas** (RF-TIP-01, RF-DAT-07). La escala que infirió el sistema se vuelve a inferir de los
datos tras cada edición: en la rejilla, los datos se cargan celda a celda. La que declaró el
usuario no cambia, y lo que no encaja en ella queda señalado. Las correcciones de escala
siguen las reglas de ``PATCH /api/v1/datasets/{id}/variables/{nombre}``.

**Pegado** (RF-DAT-04). El tabulador separa columnas y el salto de línea filas. Una celda
entre comillas puede llevar tabuladores o saltos de línea, que es como la copia una hoja de
cálculo.

Las posiciones de filas y columnas cuentan desde 0.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.repositories.datasets import StoredDataset
from app.repositories.documents import ColumnDocument
from app.resources import anexo_b, ejemplos, text
from app.schemas.common import API_SCALE, MeasurementScale
from app.schemas.datasets import VariableUpdate, VariableUpdateResult
from app.services.datasets import change_variable, check_limits, field_error, typed_from_columns
from core.models import CellValue
from core.scales import TypedVariable, category_text, infer_typing

__all__ = [
    "EXAMPLES",
    "MIN_COLUMNS",
    "MIN_ROWS",
    "PAGE_ROWS",
    "GridContent",
    "GridLimits",
    "Pasted",
    "categories_in_order",
    "cell_value",
    "change_typing",
    "default_name",
    "delete_column",
    "delete_row",
    "example_content",
    "insert_column",
    "insert_row",
    "move_category",
    "parse_block",
    "paste",
    "rename_column",
    "set_cell",
]

MIN_ROWS: Final = 30
"""Filas visibles al iniciar (RF-DAT-01)."""

MIN_COLUMNS: Final = 8
"""Columnas visibles al iniciar (RF-DAT-01)."""

PAGE_ROWS: Final = 100
"""Filas que se muestran a la vez. Un conjunto importado puede tener 100 000 (RNF-REN-02)."""


@dataclass(frozen=True, slots=True)
class GridLimits:
    """Los límites de un conjunto: los de ``CE_MAX_FILAS`` y ``CE_MAX_COLUMNAS`` (RNF-REN-02)."""

    max_rows: int
    max_columns: int


@dataclass(frozen=True, slots=True)
class GridContent:
    """El contenido de la rejilla: las columnas del conjunto y sus filas, tal como se guardan."""

    columns: tuple[ColumnDocument, ...] = ()
    rows: tuple[tuple[CellValue, ...], ...] = ()

    @classmethod
    def of(cls, stored: StoredDataset | None) -> GridContent:
        """El contenido de un conjunto guardado, o el de la rejilla vacía."""
        if stored is None:
            return cls()
        return cls(columns=stored.document.columns, rows=stored.rows)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return len(self.columns)

    def has_data(self) -> bool:
        """Si alguna celda tiene un valor: vaciar la rejilla perdería algo."""
        return any(cell is not None for row in self.rows for cell in row)

    def filled_in_row(self, row: int) -> int:
        """Celdas con valor de una fila."""
        return sum(cell is not None for cell in self.rows[row]) if row < self.row_count else 0

    def filled_in_column(self, column: int) -> int:
        """Celdas con valor de una columna."""
        if column >= self.column_count:
            return 0
        return sum(row[column] is not None for row in self.rows)

    def values_in_row(self, row: int) -> tuple[str, ...]:
        """Los valores de una fila, como se escribieron, para decir qué se perdería."""
        if row >= self.row_count:
            return ()
        return tuple(category_text(cell) for cell in self.rows[row] if cell is not None)

    def typed(self) -> list[TypedVariable]:
        """Las columnas leídas con su tipificación, como las lee el cálculo."""
        return typed_from_columns(self.columns, self.rows)


# ─────────────────────────────── celdas y bloques ───────────────────────────────


def cell_value(entered: str | None) -> str | None:
    """Lo que se guarda de lo escrito en una celda: el texto sin los espacios de los extremos,
    o ``None`` si queda en blanco (RF-DAT-06)."""
    if entered is None:
        return None
    return entered.strip() or None


_LINE_BREAK = re.compile(r"\r\n|\n|\r")


def _records(block: str) -> list[list[str]]:
    try:
        return list(csv.reader(io.StringIO(block, newline=""), delimiter="\t", strict=False))
    except csv.Error:
        # Una comilla sin cerrar se come el resto del bloque en un solo campo, y un campo
        # tan largo no cabe en el lector. Entonces, sin comillas.
        lines = _LINE_BREAK.split(block)
        if lines and lines[-1] == "":
            lines.pop()
        return [line.split("\t") if line else [] for line in lines]


def parse_block(block: str) -> list[list[str | None]]:
    """Las filas de un bloque pegado desde el portapapeles, todas con el mismo número de celdas.

    El tabulador separa columnas y el salto de línea, filas; el salto de línea final que añade
    una hoja de cálculo no es otra fila (RF-DAT-04). Una línea en blanco entre otras es una
    fila con todas sus celdas vacías.
    """
    records = _records(block)
    width = max((len(record) for record in records), default=0)
    if width == 0:
        return []
    return [
        [cell_value(entry) for entry in record] + [None] * (width - len(record))
        for record in records
    ]


# ─────────────────────────────── columnas ───────────────────────────────


def default_name(position: int, taken: Collection[str]) -> str:
    """El nombre de una columna creada sin nombre: el de la importación, «Columna 4».

    Si ya lo lleva otra, se le añade el número de aparición, «Columna 4 (2)» (RF-DAT-03).
    ``position`` cuenta desde 1.
    """
    base = text("importacion", "columna_sin_nombre", numero=position)
    candidate, suffix = base, 2
    while candidate in taken:
        candidate, suffix = f"{base} ({suffix})", suffix + 1
    return candidate


def _new_column(name: str) -> ColumnDocument:
    # Métrica por vacuidad (core.inference): la escala real se infiere al llegar los datos.
    return ColumnDocument.model_validate({"nombre": name, "escala": "metrica", "inferida": True})


def _with_typing(column: ColumnDocument, cells: Sequence[CellValue]) -> ColumnDocument:
    """La columna con la escala que se infiere de sus celdas, si su escala es inferida."""
    if not column.inferred:
        return column
    typing = infer_typing(cells).changed(discrete=column.discrete)
    if typing == column.typing():
        return column
    return ColumnDocument.model_validate(
        {
            **column.to_mongo(),
            "escala": API_SCALE[typing.scale],
            "categorias": None,
            "identificador": typing.identifier,
        }
    )


@dataclass(slots=True)
class _Draft:
    """Una copia modificable del contenido, que al terminar vuelve a ser un contenido."""

    columns: list[ColumnDocument] = field(default_factory=list)
    rows: list[list[CellValue]] = field(default_factory=list)

    @classmethod
    def of(cls, content: GridContent) -> _Draft:
        return cls(list(content.columns), [list(row) for row in content.rows])

    def grow(self, rows: int, columns: int, limits: GridLimits) -> None:
        """Amplía el contenido hasta ``rows`` filas y ``columns`` columnas, si hace falta."""
        new_rows, new_columns = max(rows, len(self.rows)), max(columns, len(self.columns))
        if new_rows > len(self.rows) or new_columns > len(self.columns):
            _check(new_rows, new_columns, limits)
        while len(self.columns) < new_columns:
            taken = {column.name for column in self.columns}
            self.columns.append(_new_column(default_name(len(self.columns) + 1, taken)))
        for row in self.rows:
            row.extend([None] * (new_columns - len(row)))
        while len(self.rows) < new_rows:
            self.rows.append([None] * new_columns)

    def done(self) -> GridContent:
        """El contenido resultante: sin filas en blanco al final y con las escalas inferidas al día."""
        rows = self.rows if self.columns else []
        while rows and all(cell is None for cell in rows[-1]):
            rows.pop()
        columns = tuple(
            _with_typing(column, [row[index] for row in rows])
            for index, column in enumerate(self.columns)
        )
        return GridContent(columns=columns, rows=tuple(tuple(row) for row in rows))


def _check(rows: int, columns: int, limits: GridLimits) -> None:
    check_limits(rows, columns, limits)


# ─────────────────────────────── edición ───────────────────────────────


def set_cell(
    content: GridContent, row: int, column: int, entered: str, *, limits: GridLimits
) -> GridContent:
    """Escribe en una celda. Borrar una celda fuera del rango usado no crea nada."""
    value = cell_value(entered)
    if value is None and (row >= content.row_count or column >= content.column_count):
        return content
    draft = _Draft.of(content)
    draft.grow(row + 1, column + 1, limits)
    draft.rows[row][column] = value
    return draft.done()


@dataclass(frozen=True, slots=True)
class Pasted:
    """Un bloque pegado: el contenido resultante y lo que sustituye."""

    content: GridContent
    rows: int
    """Líneas del bloque, con la de los nombres si la había."""

    columns: int
    overwritten: int
    """Celdas que tenían un valor y lo pierden o lo cambian: lo que pide confirmar el pegado."""


def _same(old: CellValue, new: str | None) -> bool:
    return old is None if new is None else old is not None and category_text(old) == new


def paste(
    content: GridContent,
    row: int,
    column: int,
    block: str,
    *,
    names: bool,
    limits: GridLimits,
) -> Pasted:
    """Pega un bloque con su primera celda en ``row`` y ``column`` (RF-DAT-04).

    Con ``names``, el bloque se ha pegado en los nombres de las columnas: su primera línea son
    los nombres y el resto, los datos desde la primera fila. Un nombre en blanco conserva el
    de la columna.

    Raises:
        ApiError: 422 si dos columnas acabarían con el mismo nombre (RF-DAT-03) o si el bloque
            se sale de los límites (RNF-REN-04). Entonces no cambia nada.
    """
    lines = parse_block(block)
    if not lines:
        return Pasted(content, 0, 0, 0)
    width = len(lines[0])
    header, data = (lines[0], lines[1:]) if names else (None, lines)
    first_row = 0 if names else row

    written_columns = [
        index
        for index in range(width)
        if (header is not None and header[index] is not None)
        or any(line[index] is not None for line in data)
    ]
    written_rows = [
        index for index, line in enumerate(data) if any(cell is not None for cell in line)
    ]
    draft = _Draft.of(content)
    draft.grow(
        first_row + (written_rows[-1] + 1 if written_rows else 0),
        column + (written_columns[-1] + 1 if written_columns else 0),
        limits,
    )

    overwritten = 0
    for offset, line in enumerate(data):
        target_row = first_row + offset
        if target_row >= len(draft.rows):
            break
        for index, value in enumerate(line[: len(draft.columns) - column]):
            old = draft.rows[target_row][column + index]
            overwritten += old is not None and not _same(old, value)
            draft.rows[target_row][column + index] = value

    if header is not None:
        for index, name in enumerate(header[: len(draft.columns) - column]):
            if name is not None:
                draft.columns[column + index] = draft.columns[column + index].model_copy(
                    update={"name": name}
                )
        _check_unique(column.name for column in draft.columns)
    return Pasted(draft.done(), len(lines), width, overwritten)


def _check_unique(names: Iterable[str]) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise field_error("nombre", "nombre_repetido")
        seen.add(name)


def rename_column(
    content: GridContent, column: int, entered: str, *, limits: GridLimits
) -> GridContent:
    """Renombra una columna (RF-DAT-03). Nombrar una columna vacía de la derecha la crea.

    Raises:
        ApiError: 422 si el nombre queda en blanco o ya lo lleva otra columna.
    """
    name = cell_value(entered)
    if name is None:
        raise field_error("nombre", "texto_vacio")
    draft = _Draft.of(content)
    draft.grow(len(draft.rows), column + 1, limits)
    if any(other.name == name for index, other in enumerate(draft.columns) if index != column):
        raise field_error("nombre", "nombre_repetido")
    draft.columns[column] = draft.columns[column].model_copy(update={"name": name})
    return draft.done()


def change_typing(
    content: GridContent, column: int, update: VariableUpdate, *, limits: GridLimits
) -> tuple[GridContent, VariableUpdateResult]:
    """Corrige la escala de una columna con las reglas de la interfaz de programación (RF-TIP-04).

    Raises:
        ApiError: 422 si el cambio es imposible sobre la columna tal como está.
    """
    draft = _Draft.of(content)
    draft.grow(len(draft.rows), column + 1, limits)
    change = change_variable(draft.columns, draft.rows, draft.columns[column].name, update)
    draft.columns = list(change.columns)
    return draft.done(), change.result


def categories_in_order(content: GridContent, column: int) -> tuple[str, ...]:
    """Las categorías de una columna en el orden en que aparecen, para que el usuario las ordene.

    Nunca en orden alfabético, que sería un orden falso (RF-TIP-03): el de aparición no
    pretende ser ninguno.
    """
    if column >= content.column_count:
        return ()
    seen: dict[str, None] = {}
    for row in content.rows:
        cell = row[column]
        if cell is not None:
            seen.setdefault(category_text(cell), None)
    return tuple(seen)


def move_category(order: Sequence[str], index: int, offset: int) -> tuple[str, ...]:
    """El orden con una categoría movida ``offset`` puestos: hacia arriba si es negativo.

    Los botones ↑ y ↓ la mueven uno (RF-TIP-03); el arrastre, los que se haya llevado al soltarla
    (RF-TIP-05). La categoría deja su puesto y ocupa el nuevo, y las que quedan entre los dos se
    corren uno. Un puesto fuera de la lista no cambia nada.
    """
    moved = list(order)
    target = index + offset
    if 0 <= index < len(moved) and 0 <= target < len(moved):
        moved.insert(target, moved.pop(index))
    return tuple(moved)


def insert_row(content: GridContent, before: int, *, limits: GridLimits) -> GridContent:
    """Inserta una fila vacía encima de ``before``: un caso más, con sus valores ausentes."""
    if before >= content.row_count:
        return content
    _check(content.row_count + 1, content.column_count, limits)
    draft = _Draft.of(content)
    draft.rows.insert(before, [None] * content.column_count)
    return draft.done()


def delete_row(content: GridContent, row: int) -> GridContent:
    """Elimina una fila: el caso desaparece y los de debajo suben."""
    if row >= content.row_count:
        return content
    draft = _Draft.of(content)
    del draft.rows[row]
    return draft.done()


def insert_column(content: GridContent, before: int, *, limits: GridLimits) -> GridContent:
    """Inserta una columna vacía, con nombre propio, a la izquierda de ``before``."""
    if before >= content.column_count:
        return content
    _check(content.row_count, content.column_count + 1, limits)
    draft = _Draft.of(content)
    taken = {column.name for column in draft.columns}
    draft.columns.insert(before, _new_column(default_name(before + 1, taken)))
    for row in draft.rows:
        row.insert(before, None)
    return draft.done()


def delete_column(content: GridContent, column: int) -> GridContent:
    """Elimina una columna con sus valores. Sin columnas, la rejilla queda vacía."""
    if column >= content.column_count:
        return content
    draft = _Draft.of(content)
    del draft.columns[column]
    for row in draft.rows:
        del row[column]
    return draft.done()


# ─────────────────────────────── ejemplos (RF-DAT-08) ───────────────────────────────


def _column(name: str, scale: MeasurementScale, **fields: object) -> ColumnDocument:
    return ColumnDocument.model_validate(
        {"nombre": name, "escala": scale, "inferida": True, **fields}
    )


def _anexo_b1() -> tuple[str, GridContent]:
    columns = (
        _column("Puntaje", MeasurementScale.METRIC),
        _column("Facultad", MeasurementScale.NOMINAL),
    )
    rows = tuple(zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True))
    return anexo_b.B1_NAME, GridContent(columns=columns, rows=rows)


def _anexo_b8() -> tuple[str, GridContent]:
    column = _column(
        "Satisfacción",
        MeasurementScale.ORDINAL,
        categorias=list(anexo_b.B8_SATISFACCION_ORDER),
        inferida=False,
    )
    rows = tuple((value,) for value in anexo_b.B8_SATISFACCION)
    return anexo_b.B8_NAME, GridContent(columns=(column,), rows=rows)


def _michelson() -> tuple[str, GridContent]:
    column = _column(
        ejemplos.MICHELSON_VARIABLE, MeasurementScale.METRIC, unidad=ejemplos.MICHELSON_UNIT
    )
    rows = tuple((value,) for value in ejemplos.MICHELSON_SPEED)
    return ejemplos.MICHELSON_NAME, GridContent(columns=(column,), rows=rows)


_EXAMPLE_BUILDERS: Final[dict[str, Callable[[], tuple[str, GridContent]]]] = {
    "anexo_b1": _anexo_b1,
    "anexo_b8": _anexo_b8,
    "michelson": _michelson,
}

EXAMPLES: Final[tuple[str, ...]] = tuple(_EXAMPLE_BUILDERS)
"""Los conjuntos de ejemplo que se cargan con una sola acción, por su clave (RF-DAT-08)."""


def example_content(key: str) -> tuple[str, GridContent]:
    """El nombre y el contenido de un conjunto de ejemplo.

    Raises:
        KeyError: si no hay ningún ejemplo con esa clave.
    """
    return _EXAMPLE_BUILDERS[key]()
