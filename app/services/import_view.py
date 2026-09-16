"""La importación de un archivo en la zona B, tal como la pinta la pantalla (CU-02).

La vista previa la calcula la importación (:mod:`app.services.importing`), la misma que usa
``POST /api/v1/datasets/import``: aquí solo se decide cómo se pinta y cómo se leen de vuelta las
correcciones del formulario. El formulario viaja entero con el archivo en cada petición, porque el
servidor no guarda el archivo entre una y otra (RNF-SEG-03).

**Escalas** (CU-02, 7a). Cada columna envía su nombre, la escala elegida en su desplegable y la
inferida. Solo se declara lo que el usuario ha cambiado: una escala igual a la inferida sigue
siendo inferida, como en la rejilla. Una ordinal envía además su orden. Si al cambiar la lectura
del archivo aparecen categorías que el orden no nombra, se añaden al final para que el usuario
las coloque: ninguna se pierde sin que se vea.

**Orden de las categorías** (RF-TIP-03). Se mueve con ↑ y ↓, como en la rejilla. El orden de
cada columna es un formulario propio, fuera del de la vista previa: mover una categoría envía
solo ese orden, sin el archivo, y lo que ocupa la respuesta crece con las categorías, no con su
cuadrado. El formulario de la vista previa recoge de cada uno solo el campo ``orden``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.resources import text
from app.schemas.common import CORE_SCALE, MeasurementScale
from app.schemas.datasets import ImportPreview
from app.services.grid_view import cell_text
from app.services.importing import ScaleDeclaration, thousands
from core.models import Scale

__all__ = [
    "Direction",
    "ImportColumnView",
    "ImportFailure",
    "ImportView",
    "OrderItem",
    "OrderView",
    "declarations",
    "import_view",
    "limits_text",
    "moved_focus",
    "order_view",
]

Direction = Literal["subir", "bajar"]


class _Order(BaseModel):
    """El orden de una ordinal tal como lo envía el formulario de la vista previa."""

    model_config = ConfigDict(extra="forbid")

    column: str = Field(alias="columna", min_length=1)
    categories: list[str] = Field(alias="categorias", min_length=1)


_ORDER = TypeAdapter(_Order)


def _orders(raw: Sequence[str]) -> dict[str, tuple[str, ...]]:
    """Los órdenes que envía el formulario, por columna. Uno mal formado no viene de la pantalla
    y se descarta: la columna recibe el orden de aparición, como si acabara de declararse."""
    orders: dict[str, tuple[str, ...]] = {}
    for value in raw:
        try:
            order = _ORDER.validate_json(value)
        except ValidationError:
            continue
        if len(set(order.categories)) == len(order.categories):
            orders[order.column] = tuple(order.categories)
    return orders


def declarations(
    columns: Sequence[str],
    scales: Sequence[MeasurementScale],
    inferred: Sequence[MeasurementScale],
    orders: Sequence[str],
) -> tuple[ScaleDeclaration, ...]:
    """Las escalas que el usuario ha corregido en la vista previa (CU-02, 7a).

    Una escala igual a la inferida no se declara; una ordinal, siempre, con su orden si lo trae.
    """
    declared_orders = _orders(orders)
    result: list[ScaleDeclaration] = []
    for name, scale, inferred_scale in zip(columns, scales, inferred, strict=False):
        if scale is MeasurementScale.ORDINAL:
            result.append(
                ScaleDeclaration(name, Scale.ORDINAL, declared_orders.get(name), complete=True)
            )
        elif scale is not inferred_scale:
            result.append(ScaleDeclaration(name, CORE_SCALE[scale]))
    return tuple(result)


# ─────────────────────────────── lo que se pinta ───────────────────────────────


@dataclass(frozen=True, slots=True)
class OrderItem:
    """Una categoría del orden, con lo que añaden sus botones ↑ y ↓ a su formulario (``hx-vals``)."""

    category: str
    up: str | None
    """``None`` en la primera, que no puede subir."""

    down: str | None
    """``None`` en la última, que no puede bajar."""


@dataclass(frozen=True, slots=True)
class OrderView:
    """El orden de las categorías de una columna declarada ordinal en la vista previa."""

    position: int
    column: str
    value: str
    """Lo que envía el formulario para esta columna: su nombre y sus categorías, en JSON."""

    categories: tuple[str, ...]
    items: tuple[OrderItem, ...]
    focus: tuple[int, Direction] | None = None
    """El botón que conserva el foco tras mover una categoría: el de la categoría movida."""


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def order_view(
    position: int,
    column: str,
    categories: Sequence[str],
    *,
    focus: tuple[int, Direction] | None = None,
) -> OrderView:
    """El orden de una columna, con lo que añade cada botón para mover su categoría."""

    def move(index: int, offset: int) -> str:
        return _json({"mover": index, "desplazamiento": offset})

    last = len(categories) - 1
    items = tuple(
        OrderItem(
            category=category,
            up=None if index == 0 else move(index, -1),
            down=None if index == last else move(index, 1),
        )
        for index, category in enumerate(categories)
    )
    value = _json({"columna": column, "categorias": list(categories)})
    return OrderView(
        position=position,
        column=column,
        value=value,
        categories=tuple(categories),
        items=items,
        focus=focus,
    )


def moved_focus(
    before: Sequence[str], after: Sequence[str], index: int, offset: int
) -> tuple[int, Direction]:
    """El botón que se queda con el foco tras mover una categoría.

    El de la categoría movida y en el mismo sentido; si ya no puede seguir en ese sentido, el
    contrario, para que el foco no caiga en un botón desactivado.
    """
    moved = index + offset if tuple(after) != tuple(before) else index
    direction: Direction = "subir" if offset < 0 else "bajar"
    if (direction == "subir" and moved == 0) or (direction == "bajar" and moved == len(after) - 1):
        direction = "bajar" if direction == "subir" else "subir"
    return moved, direction


@dataclass(frozen=True, slots=True)
class ImportColumnView:
    """Una columna de la vista previa: su nombre, su escala y sus recuentos (RF-IMP-07, RF-IMP-09)."""

    position: int
    name: str
    scale: str
    inferred_scale: str
    declared: bool
    identifier: bool
    missing_n: int
    uninterpretable_n: int
    order: OrderView | None


@dataclass(frozen=True, slots=True)
class ImportView:
    """La vista previa de un archivo en la zona B, con lo que se puede corregir antes de importarlo."""

    filename: str
    row_count: int
    shown: int
    columns: tuple[ImportColumnView, ...]
    rows: tuple[tuple[str, ...], ...]
    delimiter: str | None
    """El delimitador con el que se ha leído; ``None`` en un XLSX, que no tiene."""

    encoding: str | None
    decimal_separator: str | None
    """``auto`` si está pendiente de elegir; ``None`` si el archivo no tiene decimales."""

    decimal_pending: tuple[str, ...]
    """Los avisos de las columnas cuyo separador decimal hay que elegir (RF-IMP-05)."""

    header: bool
    sheets: tuple[str, ...]
    sheet: str
    """La hoja leída, o vacío si hay que elegirla (RF-IMP-06)."""

    sheet_pending: str | None
    sheet_choice: bool
    """Si hay que ofrecer la hoja: solo en un libro con más de una."""

    replaces_data: bool
    """Si importar sustituye los datos que hay en la rejilla (RNF-USA-03)."""

    notice: str | None = None
    """Por qué no se ha importado todavía, al pulsar «Importar» con algo pendiente."""


@dataclass(frozen=True, slots=True)
class ImportFailure:
    """Un archivo que no se ha podido leer, con lo que dice la importación (CU-02, E1 a E3)."""

    filename: str
    messages: tuple[str, ...]


def limits_text(max_mb: int, max_rows: int) -> str:
    """Qué se puede importar, junto al botón: los formatos y los límites (RF-IMP-01, RF-IMP-08)."""
    return text("pantalla", "importacion_formatos", megas=max_mb, filas=thousands(max_rows))


def import_view(
    preview: ImportPreview, *, filename: str, replaces_data: bool, notice: str | None = None
) -> ImportView:
    """La vista previa de la importación, lista para pintarse."""
    decimal_pending = tuple(
        text("pantalla", "importacion_aviso_columna", columna=pending.column, aviso=pending.message)
        for pending in preview.pending
        if pending.kind == "separador_decimal_ambiguo"
    )
    sheet_pending = next(
        (pending.message for pending in preview.pending if pending.kind == "hoja_sin_elegir"),
        None,
    )
    columns = tuple(
        ImportColumnView(
            position=position,
            name=column.name,
            scale=column.scale.value,
            inferred_scale=column.inferred_scale.value,
            declared=column.scale is not column.inferred_scale
            or column.scale is MeasurementScale.ORDINAL,
            identifier=column.identifier,
            missing_n=column.missing_n,
            uninterpretable_n=column.uninterpretable_n,
            order=None
            if column.categories is None
            else order_view(position, column.name, column.categories),
        )
        for position, column in enumerate(preview.columns, start=1)
    )
    if decimal_pending:
        decimal: str | None = "auto"
    else:
        decimal = None if preview.decimal_separator is None else preview.decimal_separator.value
    return ImportView(
        filename=filename,
        row_count=preview.row_count,
        shown=len(preview.rows),
        columns=columns,
        rows=tuple(tuple(cell_text(value) for value in row) for row in preview.rows),
        delimiter=None if preview.delimiter is None else preview.delimiter.value,
        encoding=None if preview.encoding is None else preview.encoding.value,
        decimal_separator=decimal,
        decimal_pending=decimal_pending,
        header=preview.header,
        sheets=tuple(preview.sheets),
        sheet=preview.sheet or "",
        sheet_pending=sheet_pending,
        sheet_choice=len(preview.sheets) > 1,
        replaces_data=replaces_data,
        notice=notice,
    )
