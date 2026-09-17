"""Análisis: de la petición a la tabla de medidas por variable, y a lo que se guarda (E-16).

El servicio no calcula nada: pide cada medida al núcleo (:func:`core.analysis.request_measure`),
que antes consulta la matriz de compatibilidad, y viste lo que devuelve con los esquemas de la
interfaz (:mod:`app.services.results`). Lo que añade es lo que el núcleo no puede saber:

- **Una medida que falla no impide devolver las demás** (RNF-FIA-03, CU-04 E2). Cada medida se
  pide por separado; si lanza una excepción, se devuelve como fallida con el identificador de la
  petición, y el registro guarda el tipo de la excepción y dónde ocurrió, nunca su mensaje ni
  los datos.
- **El identificador se deriva del contenido** (RF-API-04): la huella de la petición completa,
  con sus convenios, de la versión del conjunto analizado —su última modificación— y de la del
  motor, y del propietario. La misma petición sobre los mismos datos es el mismo análisis.
- **La instantánea** (Tabla 22, RF-SES-06) es la respuesta sin su fecha de registro, en JSON:
  recuperarla devuelve exactamente lo que se respondió.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterator, Mapping, Sequence
from datetime import UTC, datetime

from bson import ObjectId

from app.errors import ApiError
from app.logging_config import exception_summary, get_logger
from app.repositories.documents import AnalysisDocument
from app.resources import text
from app.schemas.analyses import (
    PERCENTILE_KEY,
    Analysis,
    AnalysisItem,
    AnalysisRequest,
    MeasureFailed,
    StoredAnalysis,
    VariableAnalysis,
)
from app.schemas.common import API_SCALE
from app.schemas.errors import ErrorDetail
from app.services.results import analysis_item, core_intervals, core_options
from core.analysis import AnalysisEntry, ManualIntervals, request_measure
from core.catalog import measure_info
from core.compatibility import MEASURE_RULES
from core.models import CalcOptions, Variable
from core.scales import TypedVariable
from core.version import ENGINE_VERSION

__all__ = [
    "analysis_document",
    "analysis_id",
    "build_analysis",
    "check_request",
    "compute_variables",
    "snapshot_bytes",
    "stored_analysis",
]

_logger = get_logger(__name__)

_IDENTITY_FORMAT = "ce-uda-analisis/1"


def check_request(body: AnalysisRequest, names: Collection[str]) -> None:
    """Rechaza las variables que el conjunto no tiene y las medidas que el catálogo no tiene.

    Raises:
        ApiError: 422, con un detalle por cada una, en su posición de la petición.
    """
    details = [
        ErrorDetail(
            location=["body", "variables", index],
            type="variable_inexistente",
            message=text("validacion", "variable_inexistente"),
        )
        for index, name in enumerate(body.variables)
        if name not in names
    ]
    details += [
        ErrorDetail(
            location=["body", "medidas", index],
            type="medida_inexistente",
            message=text("validacion", "medida_inexistente"),
        )
        for index, key in enumerate(body.measures)
        if key not in MEASURE_RULES
    ]
    if details:
        raise ApiError(422, "validacion", text("errores", "validacion"), details)


def _requested(body: AnalysisRequest) -> Iterator[tuple[str, float | None]]:
    """Cada medida pedida, y la de percentil una vez por cada orden, en el orden de la petición."""
    for key in body.measures:
        if key == PERCENTILE_KEY:
            yield from ((key, order) for order in body.percentiles)
        else:
            yield key, None


def _item(
    key: str,
    order: float | None,
    variable: Variable,
    options: CalcOptions,
    intervals: ManualIntervals | None,
    request_id: str,
) -> AnalysisItem:
    try:
        outcome = request_measure(key, variable, options, percentile=order, intervals=intervals)
        return analysis_item(AnalysisEntry(key, order, outcome), options.decimals)
    except Exception as error:
        _logger.error(
            "medida_fallida", request_id=request_id, clave=key, **exception_summary(error)
        )
        return MeasureFailed(
            key=key,
            label=measure_info(key).label,
            order=order,
            reason=text("errores", "medida_fallida", identificador=request_id),
        )


def compute_variables(
    body: AnalysisRequest, variables: Mapping[str, TypedVariable], *, request_id: str
) -> list[VariableAnalysis]:
    """La tabla de medidas de cada variable pedida, en el orden de la petición (RF-CAL-02).

    ``variables`` tiene que traer todas las pedidas: :func:`check_request` ya las ha comprobado.
    """
    options = core_options(body.options)
    intervals = core_intervals(body.intervals)
    analyses: list[VariableAnalysis] = []
    for name in body.variables:
        variable = variables[name].variable
        analyses.append(
            VariableAnalysis(
                name=variable.name,
                scale=API_SCALE[variable.scale],
                valid_n=variable.valid_n,
                missing_n=variable.missing_n,
                results=[
                    _item(key, order, variable, options, intervals, request_id)
                    for key, order in _requested(body)
                ],
            )
        )
    return analyses


def analysis_id(body: AnalysisRequest, *, owner: str, dataset_modified_at: datetime) -> str:
    """El identificador del análisis, derivado de su contenido (RF-API-04).

    La huella SHA-256 de la petición completa, con los convenios por defecto ya aplicados, de la
    última modificación del conjunto, de la versión del motor y del propietario. Sus 24 primeras
    cifras hexadecimales tienen la forma de un identificador de recurso.
    """
    identity = {
        "formato": _IDENTITY_FORMAT,
        "motorVersion": ENGINE_VERSION,
        "propietario": owner,
        "conjuntoModificadoEn": dataset_modified_at.astimezone(UTC).isoformat(
            timespec="milliseconds"
        ),
        "peticion": body.model_dump(mode="json", by_alias=True),
    }
    canonical = json.dumps(
        identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def build_analysis(
    body: AnalysisRequest,
    variables: Sequence[VariableAnalysis],
    *,
    analysis_id: str,
    created_at: datetime,
) -> Analysis:
    """El análisis como se responde: resultados, convenios completos y versión del motor."""
    return Analysis(
        id=analysis_id,
        dataset_id=body.dataset_id,
        engine_version=ENGINE_VERSION,
        created_at=created_at,
        options=body.options,
        convention=core_options(body.options).describe(),
        variables=list(variables),
    )


def analysis_document(
    body: AnalysisRequest,
    *,
    owner: str,
    created_at: datetime,
    expires_at: datetime | None,
    dataset_modified_at: datetime,
) -> AnalysisDocument:
    """Los metadatos que se guardan de un análisis: lo pedido, sus convenios y el motor.

    Llevan también la versión de los datos con que se calculó, su última modificación: guardar
    el análisis con nombre conserva una copia de esos datos, y solo si siguen siendo esos
    (CU-11, paso 2).
    """
    return AnalysisDocument.model_validate(
        {
            "conjuntoId": ObjectId(body.dataset_id),
            "propietario": owner,
            "variables": body.variables,
            "medidas": body.measures,
            "percentiles": body.percentiles,
            "opciones": body.options,
            "intervalos": body.intervals,
            "motorVersion": ENGINE_VERSION,
            "creadoEn": created_at,
            "expiraEn": expires_at,
            "conjuntoModificadoEn": dataset_modified_at,
        }
    )


def snapshot_bytes(analysis: Analysis) -> bytes:
    """La instantánea de un análisis: su respuesta en JSON, sin la fecha de registro."""
    data = analysis.model_dump(
        mode="json", by_alias=True, exclude={"created_at", "current_engine_version"}
    )
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )


def stored_analysis(snapshot: bytes, *, created_at: datetime) -> StoredAnalysis:
    """El análisis guardado tal como se respondió, con la versión vigente del motor (RF-SES-07)."""
    data = json.loads(snapshot)
    return StoredAnalysis.model_validate(
        {**data, "creadoEn": created_at, "motorVersionVigente": ENGINE_VERSION}
    )
