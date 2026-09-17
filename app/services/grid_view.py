"""Lo que la rejilla muestra de su contenido: celdas, cabeceras y páginas (E-18).

Las plantillas no calculan nada: reciben aquí cada texto ya compuesto.

- **Cada celda muestra lo que interpreta el servidor** con la escala de su columna (RF-DAT-05,
  RF-DAT-07): un número con punto decimal y todas sus cifras, sin redondeo de presentación;
  en una celda incompatible, lo que se escribió, con el motivo por el que no se usa.
- **Siempre queda sitio para seguir escribiendo**: al menos 30 filas y 8 columnas (RF-DAT-01),
  y una fila y una columna vacías tras las que tienen datos.
- **Las columnas vacías de la derecha** todavía no son variables: no tienen nombre ni escala,
  y su marcador dice el nombre que tomarán, el de :func:`app.services.grid.default_name`.
- **Por páginas** de 100 filas, porque un conjunto importado puede tener 100 000.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.common import MeasurementScale
from app.services.grid import MIN_COLUMNS, MIN_ROWS, PAGE_ROWS, GridContent, default_name
from core.models import CellValue
from core.scales import TypedVariable, category_text

__all__ = [
    "CellView",
    "ColumnView",
    "GridView",
    "RowView",
    "cell_text",
    "cell_values",
    "grid_view",
]


@dataclass(frozen=True, slots=True)
class CellView:
    """Una celda: su texto y, si no encaja en la escala de su columna, el motivo."""

    row: int
    """Fila, desde 1."""

    column: int
    """Columna, desde 1."""

    text: str
    issue: str | None


@dataclass(frozen=True, slots=True)
class ColumnView:
    """La cabecera de una columna: su nombre y su escala, o el hueco de una columna futura."""

    position: int
    """Desde 1."""

    name: str | None
    """``None`` en una columna vacía de la derecha, que todavía no es una variable."""

    placeholder: str
    """El nombre que tomará la columna si se escribe en ella sin nombrarla."""

    scale: MeasurementScale | None
    declared: bool
    """Si la escala la declaró el usuario; ``False`` si la infirió el sistema."""

    identifier: bool
    """Texto con más de 15 valores distintos, fuera del análisis (RF-TIP-02)."""

    discrete: bool | None = None
    """Si la métrica es discreta o continua (RF-TIP-06); ``None`` en lo que no es una métrica.

    Solo elige la tabla de frecuencias, por valores o por intervalos, así que la cabecera solo lo
    ofrece en las métricas: en una nominal, una ordinal o una columna vacía no significaría nada.
    """

    @property
    def label(self) -> str:
        """Cómo se llama la columna para un lector de pantalla."""
        return self.placeholder if self.name is None else self.name


@dataclass(frozen=True, slots=True)
class RowView:
    number: int
    """Desde 1."""

    cells: tuple[CellView, ...]


@dataclass(frozen=True, slots=True)
class GridView:
    """Una página de la rejilla."""

    columns: tuple[ColumnView, ...]
    rows: tuple[RowView, ...]
    page: int
    page_count: int
    first_row: int
    last_row: int
    data_rows: int
    """Filas del conjunto: los casos, sin las vacías del final."""

    variables: int


def cell_text(value: CellValue) -> str:
    """El texto de un valor en su celda, con todas sus cifras: 62, 74.5, 1e-07."""
    return "" if value is None else category_text(value)


def cell_values(variable: TypedVariable) -> tuple[CellValue, ...]:
    """Lo que muestra la rejilla en cada celda de una columna, con los números como números.

    Es lo que escribe la hoja de datos del libro exportado (RF-OUT-05, RNF-I18N-02): una celda
    compatible, el valor con el que se calcula, que en una métrica es el número, así que «74,5» es
    74.5 y no el texto que se guardó; una incompatible, lo que se escribió, como la enseña la
    rejilla con su marca; y una en blanco, nada. Un número de una columna categórica sigue siendo
    un número, aunque la rejilla lo escriba como texto.
    """
    incompatible = {problem.position: problem.value for problem in variable.incompatible}
    return tuple(
        incompatible[position]
        if position in incompatible
        else cell
        if value is not None and isinstance(cell, int | float)
        else value
        for position, (cell, value) in enumerate(
            zip(variable.cells, variable.variable.values, strict=True)
        )
    )


def grid_view(
    content: GridContent, *, page: int = 1, typed: Sequence[TypedVariable] | None = None
) -> GridView:
    """La página ``page`` de la rejilla, o la última si no hay tantas.

    Args:
        typed: las columnas ya leídas con su tipificación, si quien llama las tiene; si no,
            se leen aquí.
    """
    row_total = max(MIN_ROWS, content.row_count + 1)
    column_total = max(MIN_COLUMNS, content.column_count + 1)
    page_count = -(-row_total // PAGE_ROWS)
    page = min(max(page, 1), page_count)
    first = (page - 1) * PAGE_ROWS
    last = min(first + PAGE_ROWS, row_total)

    typed = content.typed() if typed is None else typed
    texts: list[list[str]] = []
    issues: dict[tuple[int, int], str] = {}
    for index, variable in enumerate(typed):
        incompatible = {problem.position: problem for problem in variable.incompatible}
        texts.append(
            [
                cell_text(
                    incompatible[row].value
                    if row in incompatible
                    else variable.variable.values[row]
                )
                for row in range(first, min(last, content.row_count))
            ]
        )
        issues.update(
            {(problem.position, index): problem.reason for problem in variable.incompatible}
        )

    columns: list[ColumnView] = []
    taken = {column.name for column in content.columns}
    for index in range(column_total):
        if index < content.column_count:
            column = content.columns[index]
            columns.append(
                ColumnView(
                    position=index + 1,
                    name=column.name,
                    placeholder=column.name,
                    scale=column.scale,
                    declared=not column.inferred,
                    identifier=column.identifier,
                    discrete=column.discrete if column.scale is MeasurementScale.METRIC else None,
                )
            )
            continue
        placeholder = default_name(index + 1, taken)
        taken.add(placeholder)
        columns.append(
            ColumnView(
                position=index + 1,
                name=None,
                placeholder=placeholder,
                scale=None,
                declared=False,
                identifier=False,
            )
        )

    rows = tuple(
        RowView(
            number=row + 1,
            cells=tuple(
                CellView(
                    row=row + 1,
                    column=index + 1,
                    text=texts[index][row - first]
                    if row < content.row_count and index < len(texts)
                    else "",
                    issue=issues.get((row, index)),
                )
                for index in range(column_total)
            ),
        )
        for row in range(first, last)
    )
    return GridView(
        columns=tuple(columns),
        rows=rows,
        page=page,
        page_count=page_count,
        first_row=first + 1,
        last_row=last,
        data_rows=content.row_count,
        variables=content.column_count,
    )
