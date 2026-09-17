"""Conjuntos de datos: de la petición al documento, y del documento a la respuesta (E-15).

La tipificación la hace el núcleo (``core.scales``). Aquí se decide qué se guarda y qué se
responde:

- **Se guardan las celdas tal como llegaron**, con la tipificación de cada columna. Lo que se
  deriva de ellas, como los números leídos de «74,5» o las celdas incompatibles, se vuelve a
  calcular al leer: cambiar la escala nunca pierde lo que el usuario escribió, y «01»
  vuelve a ser «01» si la columna pasa a nominal.
- **Se responden las filas interpretadas** (RF-DAT-05): números con punto decimal, ``null`` en
  las celdas vacías y, en las incompatibles, lo que se escribió, señalado en «incidencias»
  (RF-DAT-07) para que la rejilla lo muestre.
- **Caducidad** (RF-SES-02, decisión 16 del E-28): 24 horas, o las de
  ``CE_HORAS_CADUCIDAD_SESION``, desde la última modificación de un conjunto, sea de una sesión
  anónima o de una cuenta. Una cuenta conserva lo que guarda: el conjunto que respalda un
  análisis guardado no caduca, y eso lo decide el repositorio al escribir
  (:class:`app.repositories.datasets.DatasetRepository`).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from bson import ObjectId

from app.config import Settings
from app.errors import ApiError, not_found
from app.repositories.datasets import StoredDataset
from app.repositories.documents import ColumnDocument, DatasetDocument
from app.resources import text
from app.schemas.common import API_SCALE, CORE_SCALE
from app.schemas.datasets import (
    CellIssue,
    DataOrigin,
    Dataset,
    DatasetCreate,
    VariableUpdate,
    VariableUpdateResult,
)
from app.schemas.errors import ErrorDetail
from app.services.importing import ImportResult
from app.services.results import variable_change_result, variable_summary
from core.models import CellValue, DomainError, Scale
from core.scales import (
    IncompatibilityKind,
    TypedVariable,
    Typing,
    infer_typing,
    type_variable,
    withdrawn_by_change,
)

__all__ = [
    "Limits",
    "VariableChange",
    "apply_variable_update",
    "change_variable",
    "check_limits",
    "column_document",
    "dataset_response",
    "expiry",
    "field_error",
    "new_dataset_document",
    "stored_rows",
    "typed_columns",
    "typed_from_columns",
    "typed_from_import",
    "typed_from_request",
    "typed_from_stored",
]

_ISSUE_KINDS = {
    IncompatibilityKind.NOT_NUMERIC: "no_numerico",
    IncompatibilityKind.NOT_REPRESENTABLE: "no_representable",
    IncompatibilityKind.UNDECLARED_CATEGORY: "categoria_no_declarada",
}


def _thousands(number: int) -> str:
    return f"{number:,}".replace(",", "\u00a0")  # espacio duro: 100 000 no se parte


def field_error(field: str, kind: str, message: str | None = None) -> ApiError:
    """422 de validación en un campo del cuerpo, con el mensaje de su tipo en ``es.toml``."""
    detail = ErrorDetail(
        location=["body", field], type=kind, message=message or text("validacion", kind)
    )
    return ApiError(422, "validacion", text("errores", "validacion"), [detail])


class Limits(Protocol):
    """Los límites de tamaño de un conjunto (RNF-REN-02): los de la configuración o la rejilla."""

    @property
    def max_rows(self) -> int: ...

    @property
    def max_columns(self) -> int: ...


def check_limits(row_count: int, column_count: int, settings: Limits) -> None:
    """Rechaza un conjunto que supera los límites, con el límite y lo recibido (RNF-REN-04)."""
    details: list[ErrorDetail] = []
    if row_count > settings.max_rows:
        message = text(
            "validacion",
            "demasiadas_filas",
            recibido=_thousands(row_count),
            limite=_thousands(settings.max_rows),
        )
        details.append(
            ErrorDetail(location=["body", "filas"], type="demasiadas_filas", message=message)
        )
    if column_count > settings.max_columns:
        message = text(
            "validacion", "demasiadas_columnas", recibido=column_count, limite=settings.max_columns
        )
        details.append(
            ErrorDetail(location=["body", "columnas"], type="demasiadas_columnas", message=message)
        )
    if details:
        raise ApiError(422, "validacion", text("errores", "validacion"), details)


def expiry(now: datetime, settings: Settings) -> datetime:
    """Caducidad de lo que se modifica ahora, con cuenta o sin ella (RF-SES-02, decisión 16).

    Lo único que no caduca es lo que una cuenta guarda: un análisis con nombre y su conjunto.
    """
    return now + timedelta(hours=settings.session_hours)


def _column_cells(rows: Sequence[Sequence[CellValue]], width: int) -> list[tuple[CellValue, ...]]:
    return [tuple(row[index] for row in rows) for index in range(width)]


def stored_rows(rows: Sequence[Sequence[CellValue]]) -> list[list[CellValue]]:
    """Las filas que se guardan: las recibidas, con las celdas en blanco como ausentes."""
    return [
        [None if isinstance(cell, str) and not cell.strip() else cell for cell in row]
        for row in rows
    ]


def typed_from_request(body: DatasetCreate) -> list[TypedVariable]:
    """Las columnas de una petición, con su escala declarada o inferida (RF-TIP-01)."""
    typed: list[TypedVariable] = []
    rows = stored_rows(body.rows)
    for column, cells in zip(body.columns, _column_cells(rows, len(body.columns)), strict=True):
        if column.scale is None:
            typing = infer_typing(cells).changed(discrete=column.discrete)
            typed.append(type_variable(column.name, cells, typing, unit=column.unit, inferred=True))
            continue
        typing = Typing(
            scale=CORE_SCALE[column.scale],
            categories=None if column.categories is None else tuple(column.categories),
            discrete=column.discrete,
        )
        typed.append(type_variable(column.name, cells, typing, unit=column.unit))
    return typed


def typed_from_import(result: ImportResult) -> tuple[list[TypedVariable], list[list[CellValue]]]:
    """Las columnas y las filas de una importación confirmada, con la escala de su vista previa.

    La declarada o, si no la hay, la inferida al leer el archivo, que no se vuelve a inferir: la
    rejilla lee «74,5» como número con cualquier separador, y la importación con el elegido
    (RF-IMP-05). Lo que se crea es lo que mostraba la vista previa (RF-IMP-07).
    """
    typed = [
        type_variable(
            column.name,
            column.values,
            column.typing
            or Typing(scale=column.inference.scale, identifier=column.inference.identifier),
            inferred=column.typing is None,
        )
        for column in result.columns
    ]
    row_count = result.preview.row_count
    if not result.columns:
        return typed, [[] for _ in range(row_count)]
    # Las filas, con zip en C: celda a celda eran casi medio segundo en 10 MB (medida de rendimiento).
    columns = [column.values for column in result.columns]
    rows = [list(row) for row in zip(*columns, strict=True)]
    return typed, rows


def typed_from_columns(
    columns: Sequence[ColumnDocument], rows: Sequence[Sequence[CellValue]]
) -> list[TypedVariable]:
    """Unas columnas con sus filas, leídas con la tipificación que tiene cada columna."""
    return [
        type_variable(
            column.name, cells, column.typing(), unit=column.unit, inferred=column.inferred
        )
        for column, cells in zip(columns, _column_cells(rows, len(columns)), strict=True)
    ]


def typed_from_stored(stored: StoredDataset) -> list[TypedVariable]:
    """Las columnas de un conjunto guardado, leídas con la tipificación que tienen."""
    return typed_from_columns(stored.document.columns, stored.rows)


def typed_columns(stored: StoredDataset, names: Iterable[str]) -> dict[str, TypedVariable]:
    """Solo las columnas pedidas de un conjunto guardado, leídas con su tipificación.

    Un análisis o un gráfico usan unas pocas variables de un conjunto que puede tener 50: las
    demás no se leen. Las que no existen no se incluyen; quien llama decide cómo rechazarlas.
    """
    wanted = set(names)
    return {
        column.name: type_variable(
            column.name,
            [row[index] for row in stored.rows],
            column.typing(),
            unit=column.unit,
            inferred=column.inferred,
        )
        for index, column in enumerate(stored.document.columns)
        if column.name in wanted
    }


def column_document(typed: TypedVariable) -> ColumnDocument:
    typing = typed.typing
    return ColumnDocument.model_validate(
        {
            "nombre": typed.variable.name,
            "escala": API_SCALE[typing.scale],
            "categorias": None if typing.categories is None else list(typing.categories),
            "discreta": typing.discrete,
            "identificador": typing.identifier,
            "inferida": typed.inferred,
            "unidad": typed.variable.unit,
        }
    )


def new_dataset_document(
    *,
    name: str,
    origin: DataOrigin,
    owner: str,
    typed: Sequence[TypedVariable],
    row_count: int,
    now: datetime,
    settings: Settings,
) -> DatasetDocument:
    """Los metadatos de un conjunto nuevo, validados antes de escribirse (RNF-BDD-03)."""
    return DatasetDocument.model_validate(
        {
            "nombre": name,
            "origen": origin,
            "propietario": owner,
            "columnas": [column_document(column).to_mongo() for column in typed],
            "nFilas": row_count,
            "nBloques": 0,
            "creadoEn": now,
            "modificadoEn": now,
            "expiraEn": expiry(now, settings),
        }
    )


def _interpreted_rows(typed: Sequence[TypedVariable], row_count: int) -> list[list[CellValue]]:
    columns: list[list[CellValue]] = []
    for column in typed:
        incompatible = {problem.position for problem in column.incompatible}
        columns.append(
            [
                column.cells[index] if index in incompatible else column.variable.values[index]
                for index in range(row_count)
            ]
        )
    return [[column[index] for column in columns] for index in range(row_count)]


def dataset_response(
    dataset_id: ObjectId, document: DatasetDocument, typed: Sequence[TypedVariable]
) -> Dataset:
    """El conjunto como lo muestra la rejilla: variables resumidas y filas interpretadas."""
    return Dataset(
        id=str(dataset_id),
        name=document.name,
        origin=document.origin,
        row_count=document.row_count,
        column_count=len(document.columns),
        created_at=document.created_at,
        modified_at=document.modified_at,
        expires_at=document.expires_at,
        variables=[variable_summary(column) for column in typed],
        rows=_interpreted_rows(typed, document.row_count),
        issues=[
            CellIssue(
                row=problem.position + 1,
                column=column.variable.name,
                kind=_ISSUE_KINDS[problem.kind],
                message=problem.reason,
            )
            for column in typed
            for problem in column.incompatible
        ],
    )


@dataclass(frozen=True, slots=True)
class VariableChange:
    """Un cambio de variable ya aplicado: las columnas que se guardan y lo que se responde."""

    columns: tuple[ColumnDocument, ...]
    result: VariableUpdateResult


def apply_variable_update(
    stored: StoredDataset, name: str, update: VariableUpdate
) -> VariableChange:
    """Aplica un cambio a una variable y dice qué retira (RF-TIP-04 a RF-TIP-06, RF-DAT-03).

    Raises:
        ApiError: 404 si la variable no existe; 422, en el campo que lo causa, si el cambio
            es imposible sobre la variable tal como está.
    """
    return change_variable(stored.document.columns, stored.rows, name, update)


def change_variable(
    columns: Sequence[ColumnDocument],
    rows: Sequence[Sequence[CellValue]],
    name: str,
    update: VariableUpdate,
) -> VariableChange:
    """:func:`apply_variable_update` sobre unas columnas y sus filas, sin el conjunto guardado.

    La rejilla de datos corrige escalas y nombres con las mismas reglas y los mismos mensajes
    que la interfaz de programación (E-18).
    """
    typed = typed_from_columns(columns, rows)
    index = next((i for i, column in enumerate(typed) if column.variable.name == name), None)
    if index is None:
        raise not_found("variable_inexistente", ["path", "nombre"], column=name)
    before = typed[index]

    new_name = before.variable.name if update.name is None else update.name
    if new_name != before.variable.name and any(
        column.variable.name == new_name for column in typed
    ):
        raise field_error("nombre", "nombre_repetido")
    new_scale = before.typing.scale if update.scale is None else CORE_SCALE[update.scale]
    if update.categories is not None and new_scale is not Scale.ORDINAL:
        raise field_error("categorias", "categorias_sin_escala_ordinal")
    if update.identifier and new_scale is not Scale.NOMINAL:
        raise field_error("identificador", "identificador_solo_nominal")
    try:
        typing = before.typing.changed(
            scale=new_scale,
            categories=update.categories,
            discrete=update.discrete,
            identifier=update.identifier,
        )
    except DomainError as error:
        raise field_error("escala", "tipificacion", str(error)) from None

    unit = update.unit if "unit" in update.model_fields_set else before.variable.unit
    changed = typing != before.typing
    after = type_variable(
        new_name, before.cells, typing, unit=unit, inferred=before.inferred and not changed
    )
    typed[index] = after
    return VariableChange(
        columns=tuple(column_document(column) for column in typed),
        result=variable_change_result(after, withdrawn_by_change(before, after)),
    )
