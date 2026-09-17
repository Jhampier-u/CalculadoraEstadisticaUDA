"""Conjuntos de datos: ``/api/v1/datasets`` (Tabla 14).

Contrato definido en el E-12; importación desde el E-13, y persistencia y sesión anónima
desde el E-15. Cada operación trabaja dentro de la sesión que hace la petición: un conjunto
de otra sesión no existe para ella, y se responde 404 (RF-SES-10).

Las rutas son capas finas: la tipificación está en el núcleo (``core/scales.py``), la
traducción a la respuesta en ``app/services/datasets.py`` y el acceso a MongoDB en
``app/repositories``. La base de datos se usa dentro de cada ruta, después de validar la
petición: una petición mal formada recibe su 422 aunque MongoDB no responda.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Body, Form, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api import API_PREFIX
from app.api.dependencies import Owner, database_of, not_found, now, settings_of
from app.api.examples import (
    B1_DATASET_ID,
    B8_DATASET_ID,
    DATASET_CREATE_REQUESTS,
    DATASET_RESPONSES,
    IMPORT_CREATED_RESPONSES,
    IMPORT_PREVIEW_RESPONSES,
    VARIABLE_UPDATE_REQUESTS,
    VARIABLE_UPDATE_RESPONSES,
    error_examples,
)
from app.api.responses import (
    COMMON_RESPONSES,
    DATABASE_UNAVAILABLE,
    DATASET_NOT_FOUND,
    VARIABLE_NOT_FOUND,
    error_doc,
    success_doc,
    validation_doc,
)
from app.capacity import import_memory, reserve_memory
from app.repositories.datasets import DatasetRepository
from app.schemas.common import CORE_SCALE, RESOURCE_ID_PATTERN
from app.schemas.datasets import (
    DataOrigin,
    Dataset,
    DatasetCreate,
    DecimalSeparator,
    ImportForm,
    ImportPreview,
    ImportScale,
    VariableUpdate,
    VariableUpdateResult,
)
from app.services.datasets import (
    apply_variable_update,
    check_limits,
    dataset_response,
    expiry,
    new_dataset_document,
    stored_rows,
    typed_from_import,
    typed_from_request,
    typed_from_stored,
)
from app.services.importing import (
    ImportLimits,
    ImportOptions,
    ScaleDeclaration,
    check_confirmable,
    import_upload,
)

__all__ = ["router"]

router = APIRouter(
    prefix=f"{API_PREFIX}/datasets", tags=["Conjuntos de datos"], responses=COMMON_RESPONSES
)


_SCALES_FIELD: Final = ("body", "escalas")
_IMPORT_SCALES: Final = TypeAdapter(list[ImportScale])

_SEPARATORS_FIELD: Final = ("body", "separadoresDecimales")
_DECIMAL_SEPARATORS: Final = TypeAdapter(dict[str, Literal["punto", "coma"]])
"""El separador que se responde para cada columna: «punto» o «coma», nunca «auto»."""

_DATASET_IN_PATH: Final = ("path", "id")
"""Dónde se cita el conjunto en las rutas de un conjunto: lo que se señala si no existe (RF-API-03)."""


def _located(field: tuple[str, str], problems: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Los problemas de un campo en JSON con su ubicación completa: el campo y su sitio dentro."""
    return [
        {"msg": "", "input": None, **problem, "loc": (*field, *problem["loc"])}
        for problem in problems
    ]


def _scales_error(problems: Sequence[dict[str, Any]]) -> RequestValidationError:
    return RequestValidationError(_located(_SCALES_FIELD, problems))


def _declared_scales(raw: str | None) -> tuple[ScaleDeclaration, ...]:
    """Las escalas que declara el formulario de importación (CU-02, 7a).

    Cada problema se señala en su sitio dentro del campo, como los del cuerpo de cualquier otra
    ruta: «escalas» no es un JSON, a una ordinal le falta su orden, una columna se repite.

    Raises:
        RequestValidationError: 422 con cada problema en su ubicación.
    """
    if raw is None or not raw.strip():
        return ()
    try:
        declared = _IMPORT_SCALES.validate_json(raw)
    except ValidationError as error:
        raise _scales_error(
            [
                {**problem, "type": "escalas_no_json", "loc": ()}
                if problem["type"] == "json_invalid"
                else dict(problem)
                for problem in error.errors()
            ]
        ) from None
    names = [scale.name for scale in declared]
    repeated = [
        {"type": "valor_repetido", "loc": (index, "nombre"), "ctx": {"columna": name}}
        for index, name in enumerate(names)
        if name in names[:index]
    ]
    if repeated:
        raise _scales_error(repeated)
    return tuple(
        ScaleDeclaration(
            scale.name,
            CORE_SCALE[scale.scale],
            None if scale.categories is None else tuple(scale.categories),
        )
        for scale in declared
    )


def _declared_separators(raw: str | None) -> dict[str, DecimalSeparator]:
    """El separador decimal que el formulario responde para cada columna (RF-IMP-05).

    Responde, columna a columna, a lo que la vista previa pregunta (decisión 1 tras la revisión
    E-28). Cada problema se señala en su sitio dentro del campo, como los de «escalas»: no es un
    JSON, no es un objeto, o lo respondido para una columna no es «punto» ni «coma».

    Raises:
        RequestValidationError: 422 con cada problema en su ubicación.
    """
    if raw is None or not raw.strip():
        return {}
    try:
        declared = _DECIMAL_SEPARATORS.validate_json(raw)
    except ValidationError as error:
        problems: list[dict[str, Any]] = []
        for problem in error.errors():
            if problem["type"] == "json_invalid":
                problems.append({**problem, "type": "separadores_no_json", "loc": ()})
            elif problem["loc"]:
                # Lo respondido para una columna: el detalle la nombra.
                context = {**problem.get("ctx", {}), "columna": str(problem["loc"][0])}
                problems.append({**problem, "ctx": context})
            else:
                problems.append(dict(problem))
        raise RequestValidationError(_located(_SEPARATORS_FIELD, problems)) from None
    return {column: DecimalSeparator(separator) for column, separator in declared.items()}


def _unknown_columns(
    scales: Sequence[ScaleDeclaration],
    unknown_scales: Sequence[str],
    unknown_separators: Sequence[str],
) -> list[dict[str, Any]]:
    """Las escalas y los separadores declarados para columnas que el archivo no tiene."""
    scale_problems = [
        {"type": "columna_inexistente", "loc": (index, "nombre"), "ctx": {"columna": scale.column}}
        for index, scale in enumerate(scales)
        if scale.column in unknown_scales
    ]
    separator_problems = [
        {"type": "columna_inexistente", "loc": (column,), "ctx": {"columna": column}}
        for column in unknown_separators
    ]
    return [
        *_located(_SCALES_FIELD, scale_problems),
        *_located(_SEPARATORS_FIELD, separator_problems),
    ]


async def _repository(request: Request) -> DatasetRepository:
    return DatasetRepository(await database_of(request))


def _location(dataset_id: object) -> str:
    return f"{API_PREFIX}/datasets/{dataset_id}"


B1DatasetId = Annotated[
    str,
    Path(
        alias="id",
        pattern=RESOURCE_ID_PATTERN,
        description="Identificador del conjunto de datos.",
        openapi_examples={"anexo_b1": {"summary": "Anexo B.1", "value": B1_DATASET_ID}},
    ),
]
VariableDatasetId = Annotated[
    str,
    Path(
        alias="id",
        pattern=RESOURCE_ID_PATTERN,
        description="Identificador del conjunto de datos.",
        openapi_examples={
            "anexo_b8": {"summary": "Anexo B.8", "value": B8_DATASET_ID},
            "anexo_b1": {"summary": "Anexo B.1", "value": B1_DATASET_ID},
        },
    ),
]
VariableName = Annotated[
    str,
    Path(
        alias="nombre",
        description="Nombre de la variable, codificado para URL. Admite «/».",
        openapi_examples={
            "satisfaccion": {"summary": "Satisfacción", "value": "Satisfacción"},
            "puntaje": {"summary": "Puntaje", "value": "Puntaje"},
        },
    ),
]


@router.post(
    "",
    status_code=201,
    response_model=Dataset,
    summary="Crear un conjunto de datos",
    description=(
        "Crea un conjunto a partir de datos tabulares: columnas y filas, como los que "
        "escribe o pega el usuario en la rejilla (RF-DAT-01 a RF-DAT-06). Las escalas que "
        "no se declaran se infieren (RF-TIP-01, RF-TIP-02). Una celda de texto en una "
        "columna métrica no invalida la petición: se conserva y se señala en "
        "«incidencias» (RF-DAT-07). La respuesta trae las filas como las ha interpretado "
        "el servidor, que es lo que muestra la rejilla. En una sesión anónima, el conjunto "
        "caduca a las 24 horas de su última modificación (RF-SES-02)."
    ),
    responses={
        **success_doc(201, "Conjunto creado.", DATASET_RESPONSES, location=True),
        **validation_doc("fila_incompleta", "demasiadas_filas"),
        **DATABASE_UNAVAILABLE,
    },
)
async def create_dataset(
    request: Request,
    response: Response,
    body: Annotated[DatasetCreate, Body(openapi_examples=DATASET_CREATE_REQUESTS)],
    owner: Owner,
) -> Dataset:
    settings = settings_of(request)
    check_limits(len(body.rows), len(body.columns), settings)
    typed = typed_from_request(body)
    rows = stored_rows(body.rows)
    document = new_dataset_document(
        name=body.name,
        origin=DataOrigin.MANUAL,
        owner=owner,
        typed=typed,
        row_count=len(rows),
        now=now(),
        settings=settings,
    )
    dataset_id = await (await _repository(request)).create(document, rows)
    response.headers["Location"] = _location(dataset_id)
    return dataset_response(dataset_id, document, typed)


@router.post(
    "/import",
    response_model=ImportPreview,
    summary="Importar un archivo CSV, TSV o XLSX",
    description=(
        "Lee un archivo en dos pasos (CU-02). Sin «confirmar», detecta la codificación, el "
        "delimitador y el separador decimal, infiere las escalas y devuelve una vista "
        "previa de 20 filas con los valores no interpretables por columna, sin crear "
        "nada (RF-IMP-02 a RF-IMP-09). Si algo sigue siendo ambiguo, como el separador "
        "decimal de una columna, lo pide en «confirmacionesPendientes» en lugar de "
        "decidir (RF-IMP-05). Una celda vacía es un valor ausente, nunca un cero, y una "
        "fila en blanco entre filas con datos es un caso con todos sus valores ausentes "
        "(RF-DAT-06). Con «confirmar» y las opciones corregidas, crea el "
        "conjunto y responde 201. El archivo se procesa y se borra en la misma petición, "
        "sin ejecutar fórmulas ni macros (RNF-SEG-03, RF-IMP-10). Límites: los de "
        "CE_MAX_MB_ARCHIVO y CE_MAX_FILAS, 10 MB y 100 000 filas por defecto (RF-IMP-08)."
    ),
    responses={
        **success_doc(200, "Vista previa; no se ha creado nada.", IMPORT_PREVIEW_RESPONSES),
        201: {
            "model": Dataset,
            "description": "Conjunto creado tras confirmar la importación.",
            "content": {"application/json": {"examples": IMPORT_CREATED_RESPONSES}},
        },
        **error_doc(
            413, {**error_examples(413, "envio_grande"), **error_examples(413, "archivo_grande")}
        ),
        **error_doc(415, error_examples(415, "formato")),
        **error_doc(
            422,
            {
                **error_examples(422, "separador_decimal_ambiguo"),
                **error_examples(422, "archivo_danado"),
                **error_examples(422, "delimitador"),
            },
        ),
        **DATABASE_UNAVAILABLE,
    },
)
async def import_dataset(
    request: Request,
    response: Response,
    # Con el archivo dentro de un modelo, FastAPI no deduce que el formulario es multipart.
    form: Annotated[ImportForm, Form(media_type="multipart/form-data")],
    owner: Owner,
) -> ImportPreview | JSONResponse:
    settings = settings_of(request)
    scales = _declared_scales(form.scales)
    separators = _declared_separators(form.decimal_separators)
    # Antes de leerlo: leer un archivo ocupa en memoria varias veces su tamaño (RNF-REN-04).
    await reserve_memory(import_memory(form.file.size or 0, confirm=form.confirm))
    # La lectura es trabajo de CPU y de disco: fuera del bucle de eventos.
    result = await run_in_threadpool(
        import_upload,
        form.file.file,
        filename=form.file.filename,
        size=form.file.size,
        name=form.name,
        options=ImportOptions(
            delimiter=form.delimiter,
            encoding=form.encoding,
            header=form.header,
            decimal_separator=form.decimal_separator,
            sheet=form.sheet,
            scales=scales,
            decimal_separators=separators,
        ),
        limits=ImportLimits.from_settings(settings),
    )
    if unknown := _unknown_columns(scales, result.unknown_scales, result.unknown_separators):
        raise RequestValidationError(unknown)
    if not form.confirm:
        return result.preview
    check_confirmable(result.preview)
    # Tipificar lo importado también es trabajo de CPU (RNF-REN-06).
    typed, rows = await run_in_threadpool(typed_from_import, result)
    document = new_dataset_document(
        name=result.preview.name,
        origin=result.preview.format,
        owner=owner,
        typed=typed,
        row_count=len(rows),
        now=now(),
        settings=settings,
    )
    dataset_id = await (await _repository(request)).create(document, rows)
    created = JSONResponse(
        status_code=201,
        content=dataset_response(dataset_id, document, typed).model_dump(
            mode="json", by_alias=True
        ),
        headers={"Location": _location(dataset_id)},
    )
    # Una respuesta devuelta tal cual no recoge la cookie de sesión que fija la dependencia.
    for cookie in response.headers.getlist("set-cookie"):
        created.headers.append("set-cookie", cookie)
    return created


@router.get(
    "/{id}",
    response_model=Dataset,
    summary="Consultar un conjunto de datos",
    description=(
        "Devuelve el conjunto con sus filas y el resumen de cada variable: escala, "
        "recuentos de válidos, ausentes y categorías (RF-TIP-07), y las medidas y "
        "gráficos que su escala admite (Tablas 16 y 18, RF-IUS-04). Solo lo ve su "
        "propietario (RF-SES-10)."
    ),
    responses={
        **success_doc(200, "El conjunto de datos.", DATASET_RESPONSES),
        **DATASET_NOT_FOUND,
        **validation_doc("identificador"),
        **DATABASE_UNAVAILABLE,
    },
)
async def get_dataset(request: Request, dataset_id: B1DatasetId, owner: Owner) -> Dataset:
    stored = await (await _repository(request)).get(dataset_id, owner, now=now())
    if stored is None:
        raise not_found("conjunto_inexistente", _DATASET_IN_PATH)
    return dataset_response(stored.id, stored.document, typed_from_stored(stored))


@router.patch(
    "/{id}/variables/{nombre:path}",
    response_model=VariableUpdateResult,
    summary="Modificar la escala o los metadatos de una variable",
    description=(
        "Cambia la escala, el orden de categorías, la unidad, el carácter discreto, la "
        "marca de identificador o el nombre de una variable (RF-TIP-04 a RF-TIP-06, "
        "RF-DAT-03). La escala ordinal exige declarar el orden de sus categorías, porque "
        "el sistema nunca lo deduce (RF-TIP-03). La respuesta informa de las medidas y "
        "los gráficos que la nueva escala deja de admitir, para retirarlos (RF-TIP-04)."
    ),
    responses={
        **success_doc(200, "La variable modificada.", VARIABLE_UPDATE_RESPONSES),
        **VARIABLE_NOT_FOUND,
        **validation_doc("categorias_requeridas", "nombre_repetido"),
        **DATABASE_UNAVAILABLE,
    },
)
async def update_variable(
    request: Request,
    dataset_id: VariableDatasetId,
    name: VariableName,
    body: Annotated[VariableUpdate, Body(openapi_examples=VARIABLE_UPDATE_REQUESTS)],
    owner: Owner,
) -> VariableUpdateResult:
    repository = await _repository(request)
    stored = await repository.get(dataset_id, owner, now=now())
    if stored is None:
        raise not_found("conjunto_inexistente", _DATASET_IN_PATH)
    change = apply_variable_update(stored, name, body)
    modified_at = now()
    updated = await repository.update_columns(
        stored.id,
        owner,
        change.columns,
        modified_at=modified_at,
        expires_at=expiry(owner, modified_at, settings_of(request)),
    )
    if not updated:
        raise not_found("conjunto_inexistente", _DATASET_IN_PATH)
    return change.result


@router.delete(
    "/{id}",
    status_code=204,
    response_class=Response,
    summary="Eliminar un conjunto de datos",
    description=(
        "Elimina el conjunto y todos sus análisis, de forma inmediata e irreversible "
        "(PR-5, RF-SES-08)."
    ),
    responses={
        204: {"description": "Conjunto eliminado."},
        **DATASET_NOT_FOUND,
        **validation_doc("identificador"),
        **DATABASE_UNAVAILABLE,
    },
)
async def delete_dataset(request: Request, dataset_id: B1DatasetId, owner: Owner) -> None:
    if not await (await _repository(request)).delete(dataset_id, owner):
        raise not_found("conjunto_inexistente", _DATASET_IN_PATH)
