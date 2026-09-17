"""Rejilla de datos de la zona B: sus rutas y lo que pintan (E-18, RF-DAT-01 a RF-DAT-09).

**El servidor decide y la rejilla muestra.** Cada edición llega a una ruta de
``/fragmentos/rejilla``: el servicio de la rejilla (:mod:`app.services.grid`) la aplica sobre el
contenido del conjunto de la sesión, el repositorio lo guarda, y la respuesta es el HTML que
cambia. La rejilla no valida nada por su cuenta. Una escala, un nombre repetido o una celda
incompatible los decide el servidor, con las reglas y los mensajes de la interfaz de
programación.

**El conjunto de la rejilla** es el último que ha modificado la sesión. Cada edición se guarda
en el acto y con el mismo identificador (:meth:`DatasetRepository.replace`), así que una
recarga accidental no pierde nada (RF-DAT-09), y lo que se ve es lo que devuelve
``GET /api/v1/datasets/{id}``. Estas rutas no calculan ni forman parte de la Tabla 14. Hacen
lo que haría un cliente de la interfaz con ``POST`` y ``PATCH``, pero sin volver a crear el
conjunto en cada edición, lo que borraría sus análisis.

**Versión.** La rejilla envía con cada petición la versión del contenido que muestra. Si ya no
es la guardada, porque otra pestaña de la misma sesión se ha adelantado, la edición no se
aplica: la respuesta es un 409 con el contenido actual.

**Acciones destructivas** (RNF-USA-03). Eliminar una fila o una columna con datos, pegar sobre
celdas con datos, cargar un ejemplo sobre datos y vaciar la rejilla piden confirmación
explícita. La primera respuesta es un panel que dice qué se pierde, y solo su botón confirma.
Si no hay datos que perder, la acción se aplica directamente.

**Importar un archivo** (CU-02). «Importar archivo» envía el archivo a ``/importacion``, que
responde la vista previa en el panel. Cada corrección vuelve a enviar el archivo con el formulario:
el servidor lo lee y lo borra en la misma petición (RNF-SEG-03). La vista previa y el conjunto que
se crea son los de ``POST /api/v1/datasets/import``, con el mismo servicio. Importar sustituye el
conjunto de la rejilla, y la vista previa lo avisa antes: su botón «Importar» es la confirmación.
Cada columna de separador decimal ambiguo se responde en su propio desplegable, y no se importa
mientras quede alguna sin responder (RF-IMP-05).

**Respuestas.** Una celda cambia con sustituciones fuera de banda (``hx-swap-oob``) de las
celdas y cabeceras que cambian. Si cambia la forma de la rejilla, o tras pegar, insertar o
eliminar, vuelve la rejilla entera. Los mensajes van a una región de estado que nunca se
sustituye, para que los lectores de pantalla los anuncien.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import ConnectionFailure
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import Owner, account_owner, database_of, now, request_id_of, settings_of
from app.capacity import import_memory, reserve_memory
from app.config import Settings
from app.errors import ApiError
from app.logging_config import exception_summary, get_logger
from app.pages.templating import t, templates
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.repositories.documents import DatasetDocument
from app.resources import text
from app.schemas.common import MeasurementScale, contract_error
from app.schemas.datasets import (
    DataOrigin,
    DecimalSeparator,
    Delimiter,
    ImportPreview,
    TextEncoding,
    UploadedFile,
    VariableUpdate,
    VariableUpdateResult,
)
from app.services import grid as edits
from app.services import import_view
from app.services.datasets import expiry, new_dataset_document, typed_from_import
from app.services.grid import EXAMPLES, GridContent, GridLimits
from app.services.grid_view import CellView, ColumnView, GridView, grid_view
from app.services.importing import ImportLimits, ImportOptions, ImportResult, import_upload
from app.sessions import SESSION_COOKIE, cookie_options, is_valid_token, owner_id
from core.catalog import measure_info
from core.models import Scale
from core.scales import TypedVariable

__all__ = [
    "DATA_CHANGED",
    "IMPORT_PATH",
    "ScreenGrid",
    "existing_owner",
    "router",
    "work_screen_grid",
]

_logger = get_logger(__name__)

router = APIRouter(prefix="/fragmentos/rejilla", include_in_schema=False)

CELL_MAX_LENGTH: Final = 32_767
"""Lo que cabe en una celda de una hoja de cálculo: más no puede venir de pegar una."""

DATA_CHANGED: Final = "datos-cambiados"
"""El evento con el que la rejilla avisa de que ha guardado un cambio en los datos (E-19).

Lo escucha la zona D, que vuelve a pintar las variables con lo que tenga elegido.
"""

IMPORT_PATH: Final = "/fragmentos/rejilla/importacion"
"""Donde la zona B envía el archivo que se importa. Tiene el límite de la subida (Tabla 24)."""

_DELIMITERS: Final = tuple(d.value for d in Delimiter if d is not Delimiter.AUTO)
_ENCODINGS: Final = tuple(e.value for e in TextEncoding if e is not TextEncoding.AUTO)
_SEPARATORS: Final = tuple(s.value for s in DecimalSeparator if s is not DecimalSeparator.AUTO)

_VERSION_PATTERN: Final = r"^([0-9a-f]{24}([0-9a-f]{24})?)?$"
_SHOWN_VALUES: Final = 8
"""Valores de una fila que nombra la confirmación antes de abreviar."""


# ─────────────────────────────── formularios ───────────────────────────────


class _Form(BaseModel):
    # HTMX envía también el estado de la rejilla y la celda activa, que no todas las rutas usan.
    model_config = ConfigDict(extra="ignore")


class GridState(_Form):
    """Lo que la rejilla envía siempre: la versión del contenido que muestra y su página."""

    version: str = Field(default="", pattern=_VERSION_PATTERN)
    page: int = Field(default=1, alias="pagina", ge=1)


class CellForm(GridState):
    row: int = Field(alias="fila", ge=1)
    column: int = Field(alias="columna", ge=1)
    value: str = Field(default="", alias="valor", max_length=CELL_MAX_LENGTH)


class PasteForm(GridState):
    row: int = Field(default=1, alias="fila", ge=1)
    column: int = Field(alias="columna", ge=1)
    target: Literal["datos", "nombres"] = Field(default="datos", alias="destino")
    text: str = Field(alias="texto")
    confirmed: bool = Field(default=False, alias="confirmado")


class NameForm(GridState):
    column: int = Field(alias="columna", ge=1)
    name: str = Field(default="", alias="nombre", max_length=CELL_MAX_LENGTH)


class ScaleForm(GridState):
    column: int = Field(alias="columna", ge=1)
    scale: MeasurementScale = Field(alias="escala")
    categories: list[str] = Field(default_factory=list, alias="categoria")


class DiscreteForm(GridState):
    """El desplegable de una métrica que dice si es discreta o continua (RF-TIP-06)."""

    column: int = Field(alias="columna", ge=1)
    discrete: bool = Field(alias="discreta")


class OrderForm(_Form):
    """La categoría que se mueve en el panel del orden y cuántos puestos (RF-TIP-03, RF-TIP-05).

    Uno arriba o abajo con los botones ↑ y ↓; los que se haya llevado al soltarla, con el arrastre.
    """

    column: int = Field(alias="columna", ge=1)
    categories: list[str] = Field(default_factory=list, alias="categoria")
    move: int = Field(alias="mover", ge=0)
    offset: int = Field(alias="desplazamiento")


class RowForm(GridState):
    row: int = Field(alias="fila", ge=1)
    confirmed: bool = Field(default=False, alias="confirmado")


class ColumnForm(GridState):
    column: int = Field(alias="columna", ge=1)
    confirmed: bool = Field(default=False, alias="confirmado")


class ExampleForm(GridState):
    example: str = Field(alias="ejemplo")
    confirmed: bool = Field(default=False, alias="confirmado")

    @field_validator("example")
    @classmethod
    def _known(cls, example: str) -> str:
        if example not in EXAMPLES:
            raise contract_error("ejemplo_inexistente")
        return example


class ClearForm(GridState):
    confirmed: bool = Field(default=False, alias="confirmado")


class IdentifierForm(GridState):
    column: int = Field(alias="columna", ge=1)


class ImportForm(GridState):
    """El archivo y, desde la vista previa, sus correcciones (CU-02, 7a)."""

    file: UploadedFile = Field(alias="archivo")
    delimiter: Delimiter = Field(default=Delimiter.AUTO, alias="delimitador")
    encoding: TextEncoding = Field(default=TextEncoding.AUTO, alias="codificacion")
    header: bool = Field(default=True, alias="encabezado")
    decimal_separator: DecimalSeparator = Field(
        default=DecimalSeparator.AUTO, alias="separadorDecimal"
    )
    sheet: str = Field(default="", alias="hoja")
    confirm: bool = Field(default=False, alias="confirmar")
    columns: list[str] = Field(default_factory=list, alias="columna")
    scales: list[MeasurementScale] = Field(default_factory=list, alias="escala")
    inferred: list[MeasurementScale] = Field(default_factory=list, alias="inferida")
    orders: list[str] = Field(default_factory=list, alias="orden")
    # El desplegable del separador de cada columna ambigua: su columna y lo elegido (RF-IMP-05).
    separator_columns: list[str] = Field(default_factory=list, alias="separadorColumna")
    separator_answers: list[Literal["", "punto", "coma"]] = Field(
        default_factory=list, alias="separadorDeColumna"
    )


class ImportOrderForm(_Form):
    """El orden de una ordinal de la vista previa, con la categoría que se mueve y cuántos puestos."""

    position: int = Field(alias="posicion", ge=1)
    column: str = Field(alias="columna")
    categories: list[str] = Field(default_factory=list, alias="categoria")
    move: int = Field(alias="mover", ge=0)
    offset: int = Field(alias="desplazamiento")


# ─────────────────────────────── la rejilla guardada ───────────────────────────────


class _StaleGridError(Exception):
    """El conjunto ha cambiado desde que la rejilla lo mostró."""


@dataclass(frozen=True, slots=True)
class _Grid:
    """La rejilla de una sesión, tal como está guardada."""

    repository: DatasetRepository
    owner: str
    stored: StoredDataset | None

    @property
    def content(self) -> GridContent:
        return GridContent.of(self.stored)

    @property
    def version(self) -> str:
        return _version(self.stored)


def _version(stored: StoredDataset | None) -> str:
    """Identificador y generación del contenido: cambia con cada edición guardada."""
    if stored is None:
        return ""
    generation = stored.document.generation
    return f"{stored.id}{'' if generation is None else generation}"


def _limits(settings: Settings) -> GridLimits:
    return GridLimits(max_rows=settings.max_rows, max_columns=settings.max_columns)


async def _open(request: Request, owner: str) -> _Grid:
    repository = DatasetRepository(await database_of(request))
    return _Grid(repository, owner, await repository.latest(owner, now=now()))


async def _save(
    request: Request, grid: _Grid, content: GridContent, *, name: str | None = None
) -> StoredDataset | None:
    """Guarda el contenido como el conjunto de la rejilla y dice cómo queda.

    Sin columnas no queda conjunto: el que hubiera se elimina, con sus análisis.

    Raises:
        _StaleGridError: si otra escritura se ha adelantado.
    """
    if grid.stored is not None and content == grid.content:
        return grid.stored
    _mark_changed(request)
    moment = now()
    expires = expiry(moment, settings_of(request))
    if grid.stored is None:
        if not content.columns:
            return None
        document = DatasetDocument.model_validate(
            {
                "nombre": name or t("rejilla_nombre_conjunto"),
                "origen": DataOrigin.MANUAL,
                "propietario": grid.owner,
                "columnas": [column.to_mongo() for column in content.columns],
                "nFilas": content.row_count,
                "nBloques": 0,
                "creadoEn": moment,
                "modificadoEn": moment,
                "expiraEn": expires,
            }
        )
        dataset_id = await grid.repository.create(document, content.rows)
        return await grid.repository.get(str(dataset_id), grid.owner, now=moment)
    if not content.columns:
        await _delete(request, grid)
        return None
    updated = await grid.repository.replace(
        grid.stored.id,
        grid.owner,
        columns=content.columns,
        rows=content.rows,
        expected_generation=grid.stored.document.generation,
        modified_at=moment,
        expires_at=expires,
    )
    if updated is None:
        raise _StaleGridError
    return StoredDataset(id=grid.stored.id, document=updated, rows=content.rows)


def _mark_changed(request: Request) -> None:
    """Anota que la petición cambia los datos: su respuesta lo avisa con :data:`DATA_CHANGED`."""
    request.state.data_changed = True


async def _delete(request: Request, grid: _Grid) -> None:
    if grid.stored is not None:
        _mark_changed(request)
        await grid.repository.delete(str(grid.stored.id), grid.owner)


async def _replace_with_example(request: Request, grid: _Grid, key: str) -> StoredDataset | None:
    """El conjunto de ejemplo sustituye al de la rejilla, que se elimina (RF-DAT-08)."""
    name, content = edits.example_content(key)
    await _delete(request, grid)
    return await _save(request, replace(grid, stored=None), content, name=name)


# ─────────────────────────────── lo que se pinta ───────────────────────────────


def _scales() -> tuple[tuple[str, str], ...]:
    return tuple((scale.value, t(f"escala_{scale.value}")) for scale in MeasurementScale)


def _examples() -> tuple[dict[str, str], ...]:
    return tuple({"clave": key, "nombre": t(f"rejilla_ejemplo_{key}")} for key in EXAMPLES)


def _grid_context(
    stored: StoredDataset | None, view: GridView, *, invalid_names: dict[int, str] | None = None
) -> dict[str, Any]:
    """Lo que pintan las plantillas de la rejilla.

    Un nombre rechazado se deja escrito en su campo, señalado, para corregirlo; la columna
    sigue llamándose como está guardada, y así la nombran sus celdas y su desplegable.
    """
    return {
        "rejilla": view,
        "columnas": view.columns,
        "nombres_propuestos": dict(invalid_names or {}),
        "escalas": _scales(),
        "version": _version(stored),
        "conjunto": "" if stored is None else str(stored.id),
        "resumen": t("rejilla_resumen", filas=view.data_rows, variables=view.variables),
        "pagina_texto": t(
            "rejilla_pagina_de",
            pagina=view.page,
            paginas=view.page_count,
            primera=view.first_row,
            ultima=view.last_row,
        ),
        "pagina_anterior": view.page - 1 if view.page > 1 else None,
        "pagina_siguiente": view.page + 1 if view.page < view.page_count else None,
    }


@dataclass(frozen=True, slots=True)
class _Message:
    text: str = ""
    error: bool = False


_NO_MESSAGE: Final = _Message()


@dataclass(frozen=True, slots=True)
class _Panel:
    """Un panel que pide confirmar una acción destructiva (RNF-USA-03)."""

    text: str
    action: str
    confirm: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class _OrderPanel:
    """El panel que pide el orden de las categorías de una variable ordinal (RF-TIP-03)."""

    column: int
    name: str
    categories: tuple[str, ...]
    focus: tuple[int, Literal["subir", "bajar"]] | None = None
    """El botón que conserva el foco tras mover una categoría: el de la categoría movida."""


def _respond(
    request: Request,
    context: dict[str, Any],
    *,
    session: Response | None = None,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    response = templates.TemplateResponse(
        request, "fragmentos/rejilla_respuesta.html", context, status_code=status, headers=headers
    )
    if getattr(request.state, "data_changed", False):
        response.headers["HX-Trigger"] = DATA_CHANGED
    # Una respuesta devuelta tal cual no recoge la cookie de sesión que fija la dependencia.
    if session is not None and status < 400:
        for cookie in session.headers.getlist("set-cookie"):
            response.headers.append("set-cookie", cookie)
    return response


def _base(message: _Message) -> dict[str, Any]:
    return {
        "completa": False,
        "estado": False,
        "celdas": (),
        "cabeceras": (),
        "titulo": False,
        "panel": None,
        "orden": None,
        "vaciar_panel": False,
        "panel_principal": False,
        "mensaje": message.text,
        "mensaje_error": message.error,
        "con_mensaje": True,
        "reiniciar_archivo": False,
    }


def _full(
    request: Request,
    stored: StoredDataset | None,
    *,
    page: int,
    message: _Message = _NO_MESSAGE,
    session: Response | None = None,
    status: int = 200,
    retarget: bool = False,
    reset_upload: bool = False,
) -> HTMLResponse:
    """La rejilla entera, con su mensaje y sin panel. Tras importar, también el archivo vacío."""
    view = grid_view(GridContent.of(stored), page=page)
    context = {
        **_base(message),
        **_grid_context(stored, view),
        "completa": True,
        "vaciar_panel": True,
        "reiniciar_archivo": reset_upload,
    }
    headers = {"HX-Retarget": "#rejilla", "HX-Reswap": "outerHTML"} if retarget else None
    return _respond(request, context, session=session, status=status, headers=headers)


def _panel(
    request: Request,
    panel: _Panel | _OrderPanel,
    *,
    session: Response | None = None,
    status: int = 200,
    message: _Message | None = None,
) -> HTMLResponse:
    """Un panel en lugar de la acción, sin cambiar nada todavía.

    Con ``message``, la región de estado de la rejilla lo anuncia; sin él, se queda como estaba.
    """
    context = {
        **_base(message or _Message()),
        "con_mensaje": message is not None,
        "panel": panel if isinstance(panel, _Panel) else None,
        "orden": panel if isinstance(panel, _OrderPanel) else None,
    }
    headers = {"HX-Retarget": "#rejilla-panel", "HX-Reswap": "outerHTML"}
    return _respond(request, context, session=session, status=status, headers=headers)


def _message(request: Request, message: _Message, *, status: int) -> HTMLResponse:
    """Solo el mensaje, fuera de banda, y nada que sustituir.

    Quien lo pidió puede apuntar a la rejilla o al panel con ``outerHTML``, como «Insertar fila» o
    los botones y el arrastre del orden: sustituirlos por esta respuesta, que no trae nada más, los
    borraría de la página.
    """
    return _respond(request, _base(message), status=status, headers={"HX-Reswap": "none"})


def _changes(
    request: Request,
    before: GridContent,
    stored: StoredDataset | None,
    *,
    page: int,
    edited: tuple[int, int] | None,
    message: _Message = _NO_MESSAGE,
    session: Response | None = None,
    invalid_names: dict[int, str] | None = None,
    status: int = 200,
    close_panel: bool = False,
) -> HTMLResponse:
    """Solo lo que cambia: las celdas y las cabeceras, fuera de banda.

    Si cambia la forma de la rejilla, que gana una fila, una columna o una página, vuelve
    entera, en lugar de la rejilla que se está mostrando.
    """
    old = grid_view(before, page=page)
    new = grid_view(GridContent.of(stored), page=page)
    shape = (len(old.rows), len(old.columns), old.page, old.page_count)
    if shape != (len(new.rows), len(new.columns), new.page, new.page_count):
        return _full(request, stored, page=page, message=message, session=session, retarget=True)
    context = _grid_context(stored, new, invalid_names=invalid_names)
    cells: list[CellView] = [
        cell
        for old_row, new_row in zip(old.rows, new.rows, strict=True)
        for old_cell, cell in zip(old_row.cells, new_row.cells, strict=True)
        if cell != old_cell or (cell.row, cell.column) == edited
    ]
    headers: list[ColumnView] = [
        column
        for old_column, column in zip(old.columns, context["columnas"], strict=True)
        if column != old_column or (invalid_names and column.position in invalid_names)
    ]
    return _respond(
        request,
        {
            **_base(message),
            **context,
            "estado": True,
            "celdas": tuple(cells),
            "cabeceras": tuple(headers),
            "titulo": (old.data_rows, old.variables) != (new.data_rows, new.variables),
            "vaciar_panel": close_panel,
        },
        session=session,
        status=status,
    )


def _error_text(error: ApiError) -> str:
    return error.details[0].message if error.details else error.message


def _unavailable(request: Request, error: ConnectionFailure) -> HTMLResponse:
    _logger.error(
        "base_de_datos_no_disponible", request_id=request_id_of(request), **exception_summary(error)
    )
    return _message(
        request, _Message(text("errores", "base_de_datos_no_disponible"), error=True), status=503
    )


async def _edit(
    request: Request,
    owner: str,
    state: GridState,
    action: Callable[[_Grid], Awaitable[HTMLResponse]],
) -> HTMLResponse:
    """Abre la rejilla de la sesión, comprueba la versión y aplica la acción.

    Una versión que no es la guardada responde 409 con el contenido actual; un rechazo de
    los datos, 422 con su mensaje; y una base de datos que no responde, 503.
    """
    try:
        grid = await _open(request, owner)
        if state.version != grid.version:
            return _stale(request, grid.stored, page=state.page)
        try:
            return await action(grid)
        except _StaleGridError:
            return _stale(request, (await _open(request, owner)).stored, page=state.page)
        except ApiError as error:
            return _message(
                request, _Message(_error_text(error), error=True), status=error.status_code
            )
    except ConnectionFailure as error:
        return _unavailable(request, error)


def _stale(request: Request, stored: StoredDataset | None, *, page: int) -> HTMLResponse:
    return _full(
        request,
        stored,
        page=page,
        message=_Message(t("rejilla_desactualizada"), error=True),
        status=409,
        retarget=True,
    )


# ─────────────────────────────── la zona B en la pantalla ───────────────────────────────


@dataclass(frozen=True, slots=True)
class ScreenGrid:
    """Lo que la pantalla de trabajo necesita de la zona B."""

    context: dict[str, Any]
    token: str | None
    settings: Settings
    stored: StoredDataset | None = None
    """El conjunto de la sesión, que la zona D usa sin volver a leerlo."""

    available: bool = True
    """Si la base de datos ha respondido."""

    typed: Sequence[TypedVariable] = ()
    """Las columnas del conjunto ya leídas con su tipificación, que la zona D también usa."""

    def renew_session(self, response: Response) -> None:
        """Renueva la cookie de una sesión que ya existía; mirar no crea ninguna."""
        if self.token is not None:
            response.set_cookie(SESSION_COOKIE, self.token, **cookie_options(self.settings))


async def work_screen_grid(request: Request) -> ScreenGrid:
    """La zona B de la pantalla: la rejilla del conjunto de quien pide, o la vacía (RF-DAT-09).

    Sin sesión ni cuenta no hay nada que leer, así que no se consulta la base de datos. Con
    una y la base caída, no se pinta una rejilla vacía, que invitaría a empezar de nuevo.
    """
    settings = settings_of(request)
    token = request.cookies.get(SESSION_COOKIE)
    session = token if is_valid_token(token) else None
    owner = existing_owner(request)
    stored: StoredDataset | None = None
    if owner is not None:
        try:
            repository = DatasetRepository(await database_of(request))
            stored = await repository.latest(owner, now=now())
        except ConnectionFailure as error:
            _logger.error(
                "base_de_datos_no_disponible",
                request_id=request_id_of(request),
                **exception_summary(error),
            )
            return ScreenGrid({"rejilla_disponible": False}, None, settings, available=False)
    content = GridContent.of(stored)
    # Una sola lectura para la rejilla y la zona D: con 100 000 filas y 50 columnas son
    # segundos de CPU, que no deben parar el bucle de eventos (RNF-REN-06).
    typed = await run_in_threadpool(content.typed)
    view = grid_view(content, typed=typed)
    context = {
        "rejilla_disponible": True,
        "ejemplos": _examples(),
        "importacion_formatos": import_view.limits_text(settings.max_file_mb, settings.max_rows),
        **_grid_context(stored, view),
    }
    return ScreenGrid(context, session, settings, stored=stored, typed=typed)


def existing_owner(request: Request) -> str | None:
    """El propietario de la sesión que ya tiene la petición, sin crear ninguna.

    Con una cuenta iniciada, el propietario es el usuario (E-25).
    """
    account = account_owner(request)
    if account is not None:
        return account
    token = request.cookies.get(SESSION_COOKIE)
    if not is_valid_token(token):
        return None
    assert token is not None
    return owner_id(token, settings_of(request).session_secret)


# ─────────────────────────────── rutas ───────────────────────────────


@router.get("", response_class=HTMLResponse)
async def grid_page(request: Request, pagina: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    """Una página de la rejilla. Leer no crea ni renueva la sesión."""
    owner = existing_owner(request)
    try:
        grid = None if owner is None else await _open(request, owner)
    except ConnectionFailure as error:
        return _unavailable(request, error)
    return _full(request, None if grid is None else grid.stored, page=pagina)


@router.get("/panel", response_class=HTMLResponse)
async def close_panel(
    request: Request,
    columna: Annotated[int | None, Query(ge=1)] = None,
    pagina: Annotated[int, Query(ge=1)] = 1,
    importacion: Annotated[bool, Query()] = False,
) -> HTMLResponse:
    """Cierra el panel. Si pedía el orden de una columna, vuelve a pintar su cabecera tal como está.

    Si era la vista previa de una importación, también el archivo, vacío: cancelar no crea nada
    (CU-02, 7b), y elegir otra vez el mismo archivo vuelve a pedir su vista previa.
    """
    context = {
        **_base(_Message()),
        "con_mensaje": False,
        "panel_principal": True,
        "reiniciar_archivo": importacion,
    }
    owner = existing_owner(request)
    if columna is not None and owner is not None:
        try:
            grid = await _open(request, owner)
        except ConnectionFailure as error:
            return _unavailable(request, error)
        view = grid_view(grid.content, page=pagina)
        grid_context = _grid_context(grid.stored, view)
        context |= {
            **grid_context,
            "cabeceras": tuple(c for c in grid_context["columnas"] if c.position == columna),
        }
    return _respond(request, context)


@router.post("/celda", response_class=HTMLResponse)
async def edit_cell(
    request: Request, response: Response, form: Annotated[CellForm, Form()], owner: Owner
) -> HTMLResponse:
    """Escribe una celda (RF-DAT-02, RF-DAT-05 a RF-DAT-07)."""

    async def action(grid: _Grid) -> HTMLResponse:
        content = edits.set_cell(
            grid.content,
            form.row - 1,
            form.column - 1,
            form.value,
            limits=_limits(settings_of(request)),
        )
        stored = await _save(request, grid, content)
        return _changes(
            request,
            grid.content,
            stored,
            page=form.page,
            edited=(form.row, form.column),
            session=response,
        )

    return await _edit(request, owner, form, action)


@router.post("/pegado", response_class=HTMLResponse)
async def paste_block(
    request: Request, response: Response, form: Annotated[PasteForm, Form()], owner: Owner
) -> HTMLResponse:
    """Pega un bloque copiado de una hoja de cálculo (RF-DAT-04)."""

    async def action(grid: _Grid) -> HTMLResponse:
        names = form.target == "nombres"
        pasted = edits.paste(
            grid.content,
            0 if names else form.row - 1,
            form.column - 1,
            form.text,
            names=names,
            limits=_limits(settings_of(request)),
        )
        if pasted.overwritten and not form.confirmed:
            return _panel(
                request,
                _Panel(
                    text=t("rejilla_confirmar_pegado", celdas=pasted.overwritten),
                    action="/fragmentos/rejilla/pegado",
                    confirm=t("rejilla_sustituir"),
                    fields=(
                        ("fila", str(form.row)),
                        ("columna", str(form.column)),
                        ("destino", form.target),
                        ("texto", form.text),
                    ),
                ),
                session=response,
            )
        stored = await _save(request, grid, pasted.content)
        data_rows = pasted.rows - 1 if names else pasted.rows
        message = _Message(t("rejilla_pegado", filas=data_rows, columnas=pasted.columns))
        return _full(request, stored, page=form.page, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/nombre", response_class=HTMLResponse)
async def rename(
    request: Request, response: Response, form: Annotated[NameForm, Form()], owner: Owner
) -> HTMLResponse:
    """Renombra una columna; dos columnas no se llaman igual (RF-DAT-03)."""

    async def action(grid: _Grid) -> HTMLResponse:
        try:
            content = edits.rename_column(
                grid.content, form.column - 1, form.name, limits=_limits(settings_of(request))
            )
        except ApiError as error:
            return _changes(
                request,
                grid.content,
                grid.stored,
                page=form.page,
                edited=None,
                message=_Message(_error_text(error), error=True),
                invalid_names={form.column: form.name},
                status=error.status_code,
            )
        stored = await _save(request, grid, content)
        return _changes(
            request, grid.content, stored, page=form.page, edited=None, session=response
        )

    return await _edit(request, owner, form, action)


def _withdrawn_text(result: VariableUpdateResult) -> str:
    labels = [measure_info(measure.key).label for measure in result.withdrawn_measures]
    labels += [t(f"grafico_{chart.kind.value}") for chart in result.withdrawn_charts]
    # El diagrama de caja es a la vez una medida del catálogo y un gráfico: se nombra una vez.
    unique = list(dict.fromkeys(labels))
    return t("rejilla_retiradas", lista=", ".join(unique)) if unique else ""


@router.post("/escala", response_class=HTMLResponse)
async def change_scale(
    request: Request, response: Response, form: Annotated[ScaleForm, Form()], owner: Owner
) -> HTMLResponse:
    """Corrige la escala de una columna desde su desplegable (RF-IUS-02, RF-TIP-04).

    Para declararla ordinal hace falta el orden de sus categorías (RF-TIP-03): sin él, la
    respuesta es el panel que lo pide, y la escala no cambia hasta que se confirma.
    """

    async def action(grid: _Grid) -> HTMLResponse:
        content = grid.content
        index = form.column - 1
        if form.scale is MeasurementScale.ORDINAL and not form.categories:
            categories = edits.categories_in_order(content, index)
            if not categories:
                return _message(
                    request, _Message(t("rejilla_ordinal_sin_categorias"), error=True), status=422
                )
            current = content.columns[index]
            if current.categories is not None:
                categories = current.categories + tuple(
                    c for c in categories if c not in current.categories
                )
            return _panel(
                request, _OrderPanel(form.column, current.name, categories), session=response
            )
        update = VariableUpdate.model_validate(
            {"escala": form.scale, "categorias": form.categories or None}
        )
        existed = index < content.column_count
        changed, result = edits.change_typing(
            content, index, update, limits=_limits(settings_of(request))
        )
        stored = await _save(request, grid, changed)
        column = changed.columns[index]
        parts = [
            t(
                "rejilla_escala_cambiada",
                columna=column.name,
                escala=t(f"escala_{column.scale.value}").lower(),
            )
        ]
        if existed:
            parts.append(_withdrawn_text(result))
        return _changes(
            request,
            content,
            stored,
            page=form.page,
            edited=None,
            message=_Message(" ".join(part for part in parts if part)),
            session=response,
            close_panel=True,
        )

    return await _edit(request, owner, form, action)


@router.post("/discreta", response_class=HTMLResponse)
async def declare_discrete(
    request: Request, response: Response, form: Annotated[DiscreteForm, Form()], owner: Owner
) -> HTMLResponse:
    """Declara una métrica discreta o continua desde el desplegable de su cabecera (RF-TIP-06).

    El dato solo elige la tabla de frecuencias, por valores o por intervalos (``core.frequency``).
    Se guarda con las reglas de ``PATCH /api/v1/datasets/{id}/variables/{nombre}``, así que la
    columna queda declarada, y como todo cambio de los datos avisa con :data:`DATA_CHANGED`: la zona
    D y las tarjetas se recalculan. Lo que no es una métrica no lo ofrece la cabecera, y si llega se
    rechaza sin cambiar nada.
    """

    async def action(grid: _Grid) -> HTMLResponse:
        content = grid.content
        index = form.column - 1
        if (
            index >= content.column_count
            or content.columns[index].scale is not MeasurementScale.METRIC
        ):
            return _message(
                request, _Message(t("rejilla_discreta_no_metrica"), error=True), status=422
            )
        changed, _ = edits.change_typing(
            content,
            index,
            VariableUpdate.model_validate({"discreta": form.discrete}),
            limits=_limits(settings_of(request)),
        )
        stored = await _save(request, grid, changed)
        column = changed.columns[index]
        key = "rejilla_discreta_declarada" if column.discrete else "rejilla_continua_declarada"
        return _changes(
            request,
            content,
            stored,
            page=form.page,
            edited=None,
            message=_Message(t(key, columna=column.name)),
            session=response,
        )

    return await _edit(request, owner, form, action)


def _moved_text(before: Sequence[str], after: Sequence[str], moved: int) -> str | None:
    """Lo que anuncia la región de estado al mover una categoría: su puesto nuevo (RF-TIP-05).

    Quien arrastra con el ratón lo ve; quien usa los botones con un lector de pantalla oye el botón
    que conserva el foco, y este anuncio le dice adónde ha ido. Si nada se ha movido, nada.
    """
    if tuple(after) == tuple(before):
        return None
    return t("rejilla_orden_movida", categoria=after[moved], puesto=moved + 1, total=len(after))


@router.post("/orden", response_class=HTMLResponse)
async def move_category(request: Request, form: Annotated[OrderForm, Form()]) -> HTMLResponse:
    """Mueve una categoría en el panel del orden, con ↑ y ↓ o al soltarla tras arrastrarla.

    RF-TIP-03 y RF-TIP-05: la mueve el servidor, que responde el panel con el orden nuevo, el foco
    en esa categoría y el anuncio de su puesto. No guarda nada hasta que se declara.
    """
    owner = existing_owner(request)
    name = ""
    if owner is not None:
        try:
            grid = await _open(request, owner)
        except ConnectionFailure as error:
            return _unavailable(request, error)
        if form.column - 1 < grid.content.column_count:
            name = grid.content.columns[form.column - 1].name
    order = edits.move_category(form.categories, form.move, form.offset)
    focus = import_view.moved_focus(form.categories, order, form.move, form.offset)
    announcement = _moved_text(form.categories, order, focus[0])
    return _panel(
        request,
        _OrderPanel(form.column, name, order, focus=focus),
        message=None if announcement is None else _Message(announcement),
    )


def _values_text(values: Sequence[str]) -> str:
    shown = " · ".join(values[:_SHOWN_VALUES])
    return f"{shown} · …" if len(values) > _SHOWN_VALUES else shown


@router.post("/filas/insertar", response_class=HTMLResponse)
async def insert_row(
    request: Request, response: Response, form: Annotated[RowForm, Form()], owner: Owner
) -> HTMLResponse:
    """Inserta una fila vacía encima de la activa (RF-DAT-02)."""

    async def action(grid: _Grid) -> HTMLResponse:
        content = edits.insert_row(grid.content, form.row - 1, limits=_limits(settings_of(request)))
        stored = await _save(request, grid, content)
        message = (
            _Message(t("rejilla_fila_insertada", fila=form.row))
            if content != grid.content
            else _Message()
        )
        return _full(request, stored, page=form.page, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/filas/eliminar", response_class=HTMLResponse)
async def delete_row(
    request: Request, response: Response, form: Annotated[RowForm, Form()], owner: Owner
) -> HTMLResponse:
    """Elimina la fila activa; si tiene datos, antes pide confirmación (RNF-USA-03)."""

    async def action(grid: _Grid) -> HTMLResponse:
        index = form.row - 1
        if grid.content.filled_in_row(index) and not form.confirmed:
            values = _values_text(grid.content.values_in_row(index))
            return _panel(
                request,
                _Panel(
                    text=t("rejilla_confirmar_fila", fila=form.row, valores=values),
                    action="/fragmentos/rejilla/filas/eliminar",
                    confirm=t("rejilla_eliminar"),
                    fields=(("fila", str(form.row)),),
                ),
                session=response,
            )
        content = edits.delete_row(grid.content, index)
        stored = await _save(request, grid, content)
        message = (
            _Message(t("rejilla_fila_eliminada", fila=form.row))
            if content != grid.content
            else _Message()
        )
        return _full(request, stored, page=form.page, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/columnas/insertar", response_class=HTMLResponse)
async def insert_column(
    request: Request, response: Response, form: Annotated[ColumnForm, Form()], owner: Owner
) -> HTMLResponse:
    """Inserta una columna vacía a la izquierda de la activa (RF-DAT-02)."""

    async def action(grid: _Grid) -> HTMLResponse:
        index = form.column - 1
        content = edits.insert_column(grid.content, index, limits=_limits(settings_of(request)))
        stored = await _save(request, grid, content)
        message = _Message()
        if content != grid.content:
            message = _Message(
                t("rejilla_columna_insertada", columna=content.columns[index + 1].name)
            )
        return _full(request, stored, page=form.page, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/columnas/eliminar", response_class=HTMLResponse)
async def delete_column(
    request: Request, response: Response, form: Annotated[ColumnForm, Form()], owner: Owner
) -> HTMLResponse:
    """Elimina la columna activa; si tiene datos, antes pide confirmación (RNF-USA-03)."""

    async def action(grid: _Grid) -> HTMLResponse:
        index = form.column - 1
        content = grid.content
        if content.filled_in_column(index) and not form.confirmed:
            return _panel(
                request,
                _Panel(
                    text=t(
                        "rejilla_confirmar_columna",
                        columna=content.columns[index].name,
                        valores=content.filled_in_column(index),
                    ),
                    action="/fragmentos/rejilla/columnas/eliminar",
                    confirm=t("rejilla_eliminar"),
                    fields=(("columna", str(form.column)),),
                ),
                session=response,
            )
        changed = edits.delete_column(content, index)
        stored = await _save(request, grid, changed)
        message = _Message()
        if changed != content:
            message = _Message(t("rejilla_columna_eliminada", columna=content.columns[index].name))
        return _full(request, stored, page=form.page, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/ejemplo", response_class=HTMLResponse)
async def load_example(
    request: Request, response: Response, form: Annotated[ExampleForm, Form()], owner: Owner
) -> HTMLResponse:
    """Carga un conjunto de ejemplo con una sola acción (RF-DAT-08)."""

    async def action(grid: _Grid) -> HTMLResponse:
        name, _ = edits.example_content(form.example)
        if grid.content.has_data() and not form.confirmed:
            return _panel(
                request,
                _Panel(
                    text=t("rejilla_confirmar_ejemplo", ejemplo=name),
                    action="/fragmentos/rejilla/ejemplo",
                    confirm=t("rejilla_cargar"),
                    fields=(("ejemplo", form.example),),
                ),
                session=response,
            )
        stored = await _replace_with_example(request, grid, form.example)
        message = _Message(t("rejilla_ejemplo_cargado", ejemplo=name))
        return _full(request, stored, page=1, message=message, session=response)

    return await _edit(request, owner, form, action)


@router.post("/vaciar", response_class=HTMLResponse)
async def clear_grid(
    request: Request, response: Response, form: Annotated[ClearForm, Form()], owner: Owner
) -> HTMLResponse:
    """Vacía la rejilla y elimina su conjunto, con sus análisis (RNF-USA-03)."""

    async def action(grid: _Grid) -> HTMLResponse:
        if grid.content.has_data() and not form.confirmed:
            return _panel(
                request,
                _Panel(
                    text=t("rejilla_confirmar_vaciar"),
                    action="/fragmentos/rejilla/vaciar",
                    confirm=t("rejilla_vaciar_si"),
                    fields=(),
                ),
                session=response,
            )
        await _delete(request, grid)
        return _full(
            request, None, page=1, message=_Message(t("rejilla_vaciada")), session=response
        )

    return await _edit(request, owner, form, action)


# ─────────────────────────────── importar un archivo (CU-02) ───────────────────────────────


def _import_response(
    request: Request,
    context: dict[str, Any],
    *,
    session: Response | None = None,
    status: int = 200,
    retarget: bool = False,
) -> HTMLResponse:
    headers = {"HX-Retarget": "#rejilla-panel", "HX-Reswap": "outerHTML"} if retarget else None
    response = templates.TemplateResponse(
        request,
        "fragmentos/importacion.html",
        {
            "fallo": None,
            "vista": None,
            "nueva": False,
            "reiniciar_archivo": False,
            "escalas": _scales(),
            "delimitadores": _DELIMITERS,
            "codificaciones": _ENCODINGS,
            "separadores": _SEPARATORS,
            **context,
        },
        status_code=status,
        headers=headers,
    )
    # Una respuesta devuelta tal cual no recoge la cookie de sesión que fija la dependencia.
    if session is not None and status < 400:
        for cookie in session.headers.getlist("set-cookie"):
            response.headers.append("set-cookie", cookie)
    return response


def _import_failed(request: Request, filename: str, error: ApiError) -> HTMLResponse:
    """El archivo no se ha podido leer: lo que dice la importación, en el panel (CU-02, E1 a E3)."""
    messages = tuple(detail.message for detail in error.details) or (error.message,)
    failure = import_view.ImportFailure(filename=filename, messages=messages)
    return _import_response(
        request,
        {"fallo": failure, "reiniciar_archivo": True},
        status=error.status_code,
        retarget=True,
    )


def _uninterpretable_text(preview: ImportPreview) -> str:
    """Los valores no interpretables de cada columna, para decirlos también al importar (RF-IMP-09)."""
    columns = [
        t("importacion_no_interpretable_columna", columna=column.name, n=column.uninterpretable_n)
        for column in preview.columns
        if column.uninterpretable_n
    ]
    return t("importacion_no_interpretables", lista=", ".join(columns)) if columns else ""


async def _confirm_import(
    request: Request,
    response: Response,
    grid: _Grid,
    result: ImportResult,
    options: ImportOptions,
    filename: str,
) -> HTMLResponse:
    """Crea el conjunto importado y lo carga en la rejilla, en lugar del que hubiera (CU-02, 8).

    Con algo pendiente de decidir, no crea nada: vuelve la vista previa con lo que falta.
    """
    preview = result.preview
    unordered = next(
        (
            declaration.column
            for declaration in options.scales
            if declaration.scale is Scale.ORDINAL and declaration.categories is None
        ),
        None,
    )
    if preview.pending or unordered is not None:
        notice = (
            t("importacion_pendiente")
            if preview.pending
            else t("importacion_orden_pendiente", columna=unordered)
        )
        view = import_view.import_view(
            preview,
            filename=filename,
            replaces_data=grid.content.has_data(),
            notice=notice,
            decimal_choice=options.decimal_separator,
            decimal_answers=options.decimal_separators,
        )
        return _import_response(request, {"vista": view}, status=422, retarget=True)
    typed, rows = await run_in_threadpool(typed_from_import, result)
    moment = now()
    document = new_dataset_document(
        name=preview.name,
        origin=preview.format,
        owner=grid.owner,
        typed=typed,
        row_count=len(rows),
        now=moment,
        settings=settings_of(request),
    )
    _mark_changed(request)
    dataset_id = await grid.repository.create(document, rows)
    # El anterior se elimina después de crear el nuevo: si algo falla antes, no se pierde nada.
    await _delete(request, grid)
    stored = await grid.repository.get(str(dataset_id), grid.owner, now=moment)
    parts = [
        t(
            "importacion_hecha",
            nombre=preview.name,
            filas=preview.row_count,
            variables=len(preview.columns),
        ),
        _uninterpretable_text(preview),
    ]
    message = _Message(" ".join(part for part in parts if part))
    return _full(request, stored, page=1, message=message, session=response, reset_upload=True)


@router.post("/importacion", response_class=HTMLResponse)
async def import_file(
    request: Request,
    response: Response,
    form: Annotated[ImportForm, Form(media_type="multipart/form-data")],
    owner: Owner,
) -> HTMLResponse:
    """Importa un archivo desde la zona B: su vista previa, sus correcciones y su confirmación.

    CU-02 y RF-IMP-01 a RF-IMP-09, con el mismo servicio que ``POST /api/v1/datasets/import``.
    """
    settings = settings_of(request)
    filename = form.file.filename or ""
    options = ImportOptions(
        delimiter=form.delimiter,
        encoding=form.encoding,
        header=form.header,
        decimal_separator=form.decimal_separator,
        sheet=form.sheet or None,
        scales=import_view.declarations(form.columns, form.scales, form.inferred, form.orders),
        decimal_separators=import_view.decimal_answers(
            form.separator_columns, form.separator_answers
        ),
    )
    # Antes de leerlo: leer un archivo ocupa en memoria varias veces su tamaño (RNF-REN-04).
    await reserve_memory(import_memory(form.file.size or 0, confirm=form.confirm))
    try:
        # La lectura es trabajo de CPU y de disco: fuera del bucle de eventos.
        result = await run_in_threadpool(
            import_upload,
            form.file.file,
            filename=form.file.filename,
            size=form.file.size,
            name=None,
            options=options,
            limits=ImportLimits.from_settings(settings),
        )
    except ApiError as error:
        return _import_failed(request, filename, error)

    if form.confirm:

        async def confirm(grid: _Grid) -> HTMLResponse:
            return await _confirm_import(request, response, grid, result, options, filename)

        return await _edit(request, owner, form, confirm)

    try:
        grid = await _open(request, owner)
    except ConnectionFailure as error:
        return _unavailable(request, error)
    view = import_view.import_view(
        result.preview,
        filename=filename,
        replaces_data=grid.content.has_data(),
        decimal_choice=options.decimal_separator,
        decimal_answers=options.decimal_separators,
    )
    # Recién elegido el archivo, el foco va a la vista previa; al corregirla, se queda en el control.
    return _import_response(request, {"vista": view, "nueva": not form.columns}, session=response)


@router.post("/importacion/orden", response_class=HTMLResponse)
async def move_import_category(
    request: Request, form: Annotated[ImportOrderForm, Form()]
) -> HTMLResponse:
    """Mueve una categoría en el orden de una ordinal de la vista previa (RF-TIP-03, RF-TIP-05).

    Con ↑ y ↓ o al soltarla tras arrastrarla, como en la rejilla, y con el mismo anuncio. No lee el
    archivo ni guarda nada: el orden viaja con el formulario hasta que se importa.
    """
    order = edits.move_category(form.categories, form.move, form.offset)
    focus = import_view.moved_focus(form.categories, order, form.move, form.offset)
    view = import_view.order_view(form.position, form.column, order, focus=focus)
    return templates.TemplateResponse(
        request,
        "fragmentos/importacion_orden.html",
        {"orden": view, "anuncio": _moved_text(form.categories, order, focus[0])},
    )


@router.post("/identificador", response_class=HTMLResponse)
async def include_identifier(
    request: Request, response: Response, form: Annotated[IdentifierForm, Form()], owner: Owner
) -> HTMLResponse:
    """Desmarca una variable como identificador: vuelve al análisis (RF-TIP-02, E-19).

    Lo pide la zona D, donde el identificador aparece atenuado con su motivo. El cambio es de
    los datos de la rejilla, con su versión, y como tal lo avisa.
    """

    async def action(grid: _Grid) -> HTMLResponse:
        index = form.column - 1
        changed, _ = edits.change_typing(
            grid.content,
            index,
            VariableUpdate.model_validate({"identificador": False}),
            limits=_limits(settings_of(request)),
        )
        stored = await _save(request, grid, changed)
        message = _Message(t("rejilla_identificador_incluido", columna=changed.columns[index].name))
        return _changes(
            request,
            grid.content,
            stored,
            page=form.page,
            edited=None,
            message=message,
            session=response,
        )

    return await _edit(request, owner, form, action)
