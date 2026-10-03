"""Ejemplos de la documentación OpenAPI, tomados del Anexo B de la ERS (E-12).

Los datos son los de las Tablas 35 y 42. Los resultados no se escriben a mano: los
calcula el motor sobre esos datos y se traducen con las mismas funciones que usará la
interfaz, así que la documentación enseña exactamente lo que el sistema devuelve. Las
pruebas (``tests/integration/test_contratos.py``) comparan cada valor con las Tablas
36 a 44, transcritas por su cuenta.

Lo que admite cada escala, los motivos de rechazo de la Tabla 41 y lo que retira un
cambio de escala tampoco se escriben: los dan la matriz de compatibilidad y la
tipificación del núcleo (``core/compatibility.py`` y ``core/scales.py``, E-14).

Los análisis, los gráficos y el muestreo salen de los mismos servicios que atienden las
peticiones (E-16). Solo se escriben a mano los identificadores y las fechas, que no son datos.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any

from app.errors import ApiError, NotFound, not_found
from app.resources import text
from app.resources.anexo_b import (
    B1_FACULTAD,
    B1_NAME,
    B1_PUNTAJE,
    B8_NAME,
    B8_SATISFACCION,
    B8_SATISFACCION_ORDER,
)
from app.schemas.analyses import AnalysisRequest, StoredAnalysis
from app.schemas.charts import ChartRequest
from app.schemas.datasets import (
    DataOrigin,
    Dataset,
    DecimalSeparator,
    ImportPreview,
)
from app.schemas.errors import ErrorBody, ErrorDetail
from app.schemas.normality import NormalityRequest
from app.schemas.sampling import SampleSizeRequest
from app.services.analyses import build_analysis, compute_variables
from app.services.catalog import catalog_response, core_editorial
from app.services.charts import chart_response
from app.services.importing import (
    MIB,
    ImportLimits,
    ImportOptions,
    check_confirmable,
    file_format,
    import_file,
    megabytes,
)
from app.services.normality import normality_response
from app.services.results import (
    margin_of_error_result,
    rejection_detail,
    sample_size_result,
    variable_change_result,
    variable_summary,
)
from app.services.sampling import sampling_result
from core import sampling
from core.compatibility import Rejection, check_chart
from core.models import ChartType, Scale, Variable
from core.scales import TypedVariable, Typing, type_variable, withdrawn_by_change
from core.version import ENGINE_VERSION

__all__ = [
    "ANALYSIS_REQUESTS",
    "ANALYSIS_RESPONSES",
    "B1_DATASET_ID",
    "B8_DATASET_ID",
    "CATALOG_RESPONSES",
    "CHART_REQUESTS",
    "CHART_RESPONSES",
    "DATASET_CREATE_REQUESTS",
    "DATASET_RESPONSES",
    "EXPORT_REQUESTS",
    "IMPORT_CREATED_RESPONSES",
    "IMPORT_PREVIEW_RESPONSES",
    "NORMALITY_REQUESTS",
    "NORMALITY_RESPONSES",
    "PUNTAJE_ANALYSIS_ID",
    "SAMPLE_SIZE_REQUESTS",
    "SAMPLE_SIZE_RESPONSES",
    "STORED_ANALYSIS_RESPONSES",
    "VARIABLE_UPDATE_REQUESTS",
    "VARIABLE_UPDATE_RESPONSES",
    "error_examples",
    "restore_example_nulls",
    "validation_examples",
]

Example = dict[str, Any]

B1_DATASET_ID = "6650a1b2c3d4e5f6a7b8c9d0"
B8_DATASET_ID = "6650a1b2c3d4e5f6a7b8c9e0"
PUNTAJE_ANALYSIS_ID = "6650a1b2c3d4e5f6a7b8ca01"
_FACULTAD_ANALYSIS_ID = "6650a1b2c3d4e5f6a7b8ca02"
_SATISFACCION_ANALYSIS_ID = "6650a1b2c3d4e5f6a7b8ca03"
_CREATED_AT = datetime(2026, 9, 13, 15, 0, tzinfo=UTC)
_EXPIRES_AT = _CREATED_AT + timedelta(hours=24)
_REQUEST_ID = "4e74c9d3103d4d9ba54c833501f62aba"


# Las escalas de Puntaje y Facultad se infieren; la ordinal de Satisfacción se declara.
_PUNTAJE_TYPED = type_variable("Puntaje", tuple(float(value) for value in B1_PUNTAJE))
_FACULTAD_TYPED = type_variable("Facultad", B1_FACULTAD)
_SATISFACCION_TYPED = type_variable(
    "Satisfacción",
    B8_SATISFACCION,
    Typing(scale=Scale.ORDINAL, categories=B8_SATISFACCION_ORDER),
)
_PUNTAJE: Variable = _PUNTAJE_TYPED.variable
_FACULTAD: Variable = _FACULTAD_TYPED.variable
_TYPED: dict[str, TypedVariable] = {
    typed.variable.name: typed for typed in (_PUNTAJE_TYPED, _FACULTAD_TYPED, _SATISFACCION_TYPED)
}

_PUNTAJE_MEASURES = [
    "n", "n_omitido", "suma", "media", "mediana", "moda", "varianza", "desv_tipica",
    "minimo", "maximo", "rango", "q1", "q2", "q3", "ric", "cv", "error_tipico",
    "asimetria", "curtosis", "tabla_frecuencias", "diagrama_caja",
]  # fmt: skip
_FACULTAD_MEASURES = ["n", "moda", "media", "tabla_frecuencias"]
_SATISFACCION_MEASURES = [
    "n", "n_omitido", "moda", "minimo", "maximo", "q1", "mediana", "q3", "percentil",
    "media", "rango", "ric", "tabla_frecuencias", "diagrama_caja",
]  # fmt: skip

_B1_ROWS: list[list[Any]] = [[p, f] for p, f in zip(B1_PUNTAJE, B1_FACULTAD, strict=True)]
_B8_ROWS: list[list[Any]] = [[s] for s in B8_SATISFACCION]


_REGISTERED: list[Example] = []
"""Todos los ejemplos creados, para devolverles sus null al publicarlos."""


def _example(summary: str, value: Any, description: str | None = None) -> Example:
    example: Example = {"summary": summary, "value": value}
    if description:
        example["description"] = description
    _REGISTERED.append(example)
    return example


def _without_nulls(value: Any) -> Any:
    """Lo que queda de un valor tras pasar por ``jsonable_encoder(..., exclude_none=True)``."""
    if isinstance(value, dict):
        return {key: _without_nulls(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_without_nulls(item) for item in value]
    return value


def restore_example_nulls(document: Any) -> Any:
    """Devuelve a cada ejemplo publicado los campos que valen null.

    FastAPI genera la especificación con ``exclude_none=True``, para no publicar las
    propiedades de OpenAPI que no se usan, y de paso borra los null de dentro de los
    ejemplos. El contrato los declara obligatorios, así que un ejemplo sin ellos
    enseñaría una respuesta que la aplicación nunca da. Cada ejemplo publicado se
    sustituye por el original del que procede: el que coincide con él en el resumen
    y, quitados sus null, en el valor.
    """
    if isinstance(document, list):
        for item in document:
            restore_example_nulls(item)
    elif isinstance(document, dict):
        for key, item in document.items():
            if key == "examples" and isinstance(item, dict):
                for published in item.values():
                    if isinstance(published, dict) and "value" in published:
                        _restore(published)
            else:
                restore_example_nulls(item)
    return document


def _restore(published: Example) -> None:
    for original in _REGISTERED:
        if (
            original["summary"] == published.get("summary")
            and _without_nulls(original["value"]) == published["value"]
        ):
            published["value"] = deepcopy(original["value"])
            return


def _dump(model: Any) -> Any:
    return model.model_dump(mode="json", by_alias=True)


# ─────────────────────────────── conjuntos de datos ───────────────────────────────

DATASET_CREATE_REQUESTS: dict[str, Example] = {
    "anexo_b1": _example(
        "Anexo B.1: Puntaje y Facultad",
        {
            "nombre": B1_NAME,
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
            "filas": _B1_ROWS,
        },
        "Las 24 observaciones de la Tabla 35. Sin escalas: el sistema las infiere.",
    ),
    "anexo_b8": _example(
        "Anexo B.8: Satisfacción, ordinal",
        {
            "nombre": B8_NAME,
            "columnas": [
                {
                    "nombre": "Satisfacción",
                    "escala": "ordinal",
                    "categorias": list(B8_SATISFACCION_ORDER),
                }
            ],
            "filas": _B8_ROWS,
        },
        "Las 13 observaciones de la Tabla 42, con el caso 5 vacío. La escala ordinal y su orden se declaran: nunca se infieren.",
    ),
}


_B1_DATASET = Dataset(
    id=B1_DATASET_ID,
    name=B1_NAME,
    origin=DataOrigin.MANUAL,
    row_count=len(_B1_ROWS),
    column_count=2,
    created_at=_CREATED_AT,
    modified_at=_CREATED_AT,
    expires_at=_EXPIRES_AT,
    variables=[variable_summary(_PUNTAJE_TYPED), variable_summary(_FACULTAD_TYPED)],
    rows=_B1_ROWS,
    issues=[],
)

DATASET_RESPONSES: dict[str, Example] = {
    "anexo_b1": _example(
        "Anexo B.1", _dump(_B1_DATASET), "Puntaje se infiere métrica y Facultad nominal."
    ),
}

_IMPORT_LIMITS = ImportLimits(max_bytes=10 * MIB, max_rows=100_000, max_columns=50)
"""Los límites por defecto de RF-IMP-08."""


def _delimited(rows: list[list[Any]]) -> bytes:
    """Un CSV en UTF-8 con punto y coma, como lo guarda una hoja de cálculo en español."""
    output = io.StringIO(newline="")
    csv.writer(output, delimiter=";", lineterminator="\r\n").writerows(rows)
    return output.getvalue().encode("utf-8")


def _preview(filename: str, data: bytes, options: ImportOptions | None = None) -> ImportPreview:
    """La vista previa que devuelve la importación, con las opciones automáticas si no se dan."""
    return import_file(
        data,
        filename=filename,
        name=None,
        options=options or ImportOptions(),
        limits=_IMPORT_LIMITS,
    ).preview


def _import_rejection(filename: str, data: bytes) -> Any:
    """El 422 que devuelve la importación de un archivo que no se puede leer."""
    try:
        _preview(filename, data)
    except ApiError as error:
        return _error(error.code, error.message, list(error.details))
    raise AssertionError("el archivo se ha importado sin error")


_B1_HEADER = ["Puntaje", "Facultad"]
_B1_PREVIEW = _preview("anexo_b1.csv", _delimited([_B1_HEADER, *_B1_ROWS]))
_B8_PREVIEW = _preview("anexo_b8.csv", _delimited([["Satisfacción"], *_B8_ROWS]))
_WEIGHTED = _delimited(
    [
        ["Caso", "Puntaje ponderado"],
        *[[case, f"{score * 25:,}"] for case, score in enumerate(B1_PUNTAJE, start=1)],
    ]
)
_WEIGHTED_PREVIEW = _preview("ponderado.csv", _WEIGHTED)
_WEIGHTED_ANSWERED = _preview(
    "ponderado.csv",
    _WEIGHTED,
    ImportOptions(decimal_separators={"Puntaje ponderado": DecimalSeparator.POINT}),
)
_DAMAGED_B1 = (
    _delimited([_B1_HEADER, *_B1_ROWS[:4]])
    + f'{B1_PUNTAJE[4]};"{B1_FACULTAD[4]}\r\n'.encode()
    + _delimited(_B1_ROWS[5:])
)
"""El Anexo B.1 con la comilla del caso 5 sin cerrar."""

IMPORT_PREVIEW_RESPONSES: dict[str, Example] = {
    "vista_previa_anexo_b1": _example(
        "Vista previa del Anexo B.1 en CSV",
        _dump(_B1_PREVIEW),
        "Sin decimales en ninguna columna, no hay separador que confirmar.",
    ),
    "vista_previa_anexo_b8": _example(
        "Vista previa del Anexo B.8, con una celda vacía",
        _dump(_B8_PREVIEW),
        "El caso 5 está vacío: es un valor ausente, no un cero. Satisfacción se infiere "
        "nominal, porque el sistema nunca infiere la escala ordinal (RF-TIP-03). Con una "
        "sola columna no hay delimitador que detectar, y se toma el de la extensión.",
    ),
    "separador_decimal_pendiente": _example(
        "Separador decimal ambiguo",
        _dump(_WEIGHTED_PREVIEW),
        "El Puntaje del Anexo B.1 multiplicado por 25, con separador de miles. «1,550» "
        "puede ser 1550 o 1.55, y ningún valor de la columna lo resuelve: en lugar de "
        "decidir, la vista previa pide elegir (RF-IMP-05).",
    ),
    "separador_respondido_por_columna": _example(
        "Separador decimal respondido para su columna",
        _dump(_WEIGHTED_ANSWERED),
        'El mismo archivo con separadoresDecimales = {"Puntaje ponderado": "punto"}: la coma '
        "es de miles, «1,550» es 1550 y ya no queda nada por confirmar. Cada columna ambigua "
        "se pregunta y se responde por separado; la evidencia de otra columna no la decide.",
    ),
}


def _confirmation_rejection(preview: ImportPreview) -> Any:
    """El 422 que devuelve confirmar una importación con algo pendiente."""
    try:
        check_confirmable(preview)
    except ApiError as error:
        return _error(error.code, error.message, list(error.details))
    raise AssertionError("la vista previa no tiene decisiones pendientes")


IMPORT_CREATED_RESPONSES: dict[str, Example] = {
    "anexo_b1": _example(
        "Anexo B.1 importado y confirmado",
        {**_dump(_B1_DATASET), "origen": DataOrigin.CSV.value},
    ),
}

VARIABLE_UPDATE_REQUESTS: dict[str, Example] = {
    "declarar_ordinal": _example(
        "Declarar ordinal Satisfacción (Anexo B.8)",
        {"escala": "ordinal", "categorias": list(B8_SATISFACCION_ORDER)},
        "Importada de un archivo, Satisfacción se infiere nominal: el sistema nunca infiere la escala ordinal (RF-TIP-03).",
    ),
    "de_metrica_a_nominal": _example(
        "Pasar Puntaje a nominal (Anexo B.1)",
        {"escala": "nominal"},
        "La respuesta informa de lo que la escala nominal deja de admitir, para retirarlo del lienzo.",
    ),
}

_SATISFACCION_INFERRED = type_variable("Satisfacción", B8_SATISFACCION)
_SATISFACCION_DECLARED = type_variable(
    "Satisfacción",
    B8_SATISFACCION,
    _SATISFACCION_INFERRED.typing.changed(scale=Scale.ORDINAL, categories=B8_SATISFACCION_ORDER),
)
_PUNTAJE_AS_NOMINAL = type_variable(
    "Puntaje",
    _PUNTAJE_TYPED.cells,
    _PUNTAJE_TYPED.typing.changed(scale=Scale.NOMINAL),
)

VARIABLE_UPDATE_RESPONSES: dict[str, Example] = {
    "declarar_ordinal": _example(
        "Satisfacción, ya ordinal",
        _dump(
            variable_change_result(
                _SATISFACCION_DECLARED,
                withdrawn_by_change(_SATISFACCION_INFERRED, _SATISFACCION_DECLARED),
            )
        ),
        "De nominal a ordinal no se retira nada: la escala ordinal admite todo lo que admitía la nominal.",
    ),
    "de_metrica_a_nominal": _example(
        "Puntaje, ya nominal",
        _dump(
            variable_change_result(
                _PUNTAJE_AS_NOMINAL, withdrawn_by_change(_PUNTAJE_TYPED, _PUNTAJE_AS_NOMINAL)
            )
        ),
        "Cada medida y cada gráfico que la escala métrica admitía y la nominal no, con su motivo: los que exigen sumar, restar u ordenar los valores (RF-TIP-04).",
    ),
}


# ─────────────────────────────── análisis ───────────────────────────────


def _analysis(analysis_id: str, request: dict[str, Any]) -> Any:
    """El análisis que devuelve la petición, calculado por el mismo servicio que la atiende."""
    body = AnalysisRequest.model_validate(request)
    variables = compute_variables(body, _TYPED, request_id=_REQUEST_ID)
    return _dump(build_analysis(body, variables, analysis_id=analysis_id, created_at=_CREATED_AT))


ANALYSIS_REQUESTS: dict[str, Example] = {
    "puntaje": _example(
        "Anexo B.2 a B.4: todas las medidas de Puntaje",
        {"conjuntoId": B1_DATASET_ID, "variables": ["Puntaje"], "medidas": _PUNTAJE_MEASURES},
        "Con los convenios por defecto de la Tabla 17, que no hace falta enviar.",
    ),
    "facultad": _example(
        "Anexo B.5: Facultad, con una medida que no admite",
        {"conjuntoId": B1_DATASET_ID, "variables": ["Facultad"], "medidas": _FACULTAD_MEASURES},
        "La media de una variable nominal se rechaza con su motivo, y el resto se calcula (Tabla 41).",
    ),
    "satisfaccion": _example(
        "Anexo B.8: Satisfacción, ordinal",
        {
            "conjuntoId": B8_DATASET_ID,
            "variables": ["Satisfacción"],
            "medidas": _SATISFACCION_MEASURES,
            "percentiles": [90],
        },
        "Cuantiles sin interpolar, caja sin vallados, y media, rango y RIC rechazados (Tabla 41).",
    ),
}

_PUNTAJE_ANALYSIS = _analysis(PUNTAJE_ANALYSIS_ID, ANALYSIS_REQUESTS["puntaje"]["value"])
_FACULTAD_ANALYSIS = _analysis(_FACULTAD_ANALYSIS_ID, ANALYSIS_REQUESTS["facultad"]["value"])
_SATISFACCION_ANALYSIS = _analysis(
    _SATISFACCION_ANALYSIS_ID, ANALYSIS_REQUESTS["satisfaccion"]["value"]
)

ANALYSIS_RESPONSES: dict[str, Example] = {
    "puntaje": _example("Tablas 36, 37 y 38", _PUNTAJE_ANALYSIS),
    "facultad": _example("Tabla 39 y el rechazo de la media", _FACULTAD_ANALYSIS),
    "satisfaccion": _example("Tablas 43 y 44", _SATISFACCION_ANALYSIS),
}

STORED_ANALYSIS_RESPONSES: dict[str, Example] = {
    "anexo_b1": _example(
        "El análisis de Puntaje, recuperado",
        _dump(
            StoredAnalysis.model_validate(
                {**_PUNTAJE_ANALYSIS, "motorVersionVigente": ENGINE_VERSION}
            )
        ),
        "motorVersion coincide con motorVersionVigente: recalcular daría lo mismo.",
    ),
}


# ─────────────────────────────── gráficos ───────────────────────────────


CHART_REQUESTS: dict[str, Example] = {
    "histograma_puntaje": _example(
        "Histograma de Puntaje (Anexo B.4)",
        {"conjuntoId": B1_DATASET_ID, "variable": "Puntaje", "tipo": "histograma"},
    ),
}

CHART_RESPONSES: dict[str, Example] = {
    "histograma_puntaje": _example(
        "Los cinco intervalos de la Tabla 38",
        _dump(
            chart_response(
                ChartRequest.model_validate(CHART_REQUESTS["histograma_puntaje"]["value"]), _TYPED
            )
        ),
        "El histograma usa la misma tabla de frecuencias que se pediría por separado (RF-GRA-04): "
        "un gráfico de barras contiguas sobre sus clases, sin nada que calcule el navegador.",
    ),
}


# ─────────────────────────────── normalidad ───────────────────────────────


NORMALITY_REQUESTS: dict[str, Example] = {
    "puntaje_tres_pruebas": _example(
        "Las tres pruebas sobre Puntaje (Anexo B.9)",
        {
            "conjuntoId": B1_DATASET_ID,
            "variables": ["Puntaje"],
            "pruebas": ["anderson_darling", "kolmogorov_smirnov", "shapiro_wilk"],
        },
    ),
}

NORMALITY_RESPONSES: dict[str, Example] = {
    "puntaje_tres_pruebas": _example(
        "Con 24 datos, Shapiro-Wilk rechaza la normalidad",
        _dump(
            normality_response(
                NormalityRequest.model_validate(
                    NORMALITY_REQUESTS["puntaje_tres_pruebas"]["value"]
                ),
                _TYPED,
            )
        ),
        "Con 24 datos el acta recomienda Shapiro-Wilk, y su valor p es menor que 0.05: se rechaza "
        "la normalidad. Anderson-Darling y Kolmogórov-Smirnov no la rechazan, y advierten de que "
        "no son las recomendadas para ese n.",
    ),
}


# ─────────────────────────────── muestreo ───────────────────────────────

_SAMPLE_SIZE_CASES: dict[str, tuple[str, dict[str, Any]]] = {
    "M-1": ("Proporción, población infinita", {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}),
    "M-2": ("Proporción, población de 8500", {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5, "tamanoPoblacion": 8500}),
    "M-3": ("Media, población infinita", {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15}),
    "M-4": ("Media, población de 8500", {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15, "tamanoPoblacion": 8500}),
    "M-5": ("Margen de error con 384 casos", {"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95, "tamanoMuestra": 384, "proporcion": 0.5}),
}  # fmt: skip

SAMPLE_SIZE_REQUESTS: dict[str, Example] = {
    case: _example(f"{case}: {summary} (Tabla 40)", request)
    for case, (summary, request) in _SAMPLE_SIZE_CASES.items()
}

SAMPLE_SIZE_RESPONSES: dict[str, Example] = {
    "M-1": _example("M-1: 385", _dump(sample_size_result(sampling.sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=0.5), proportion_assumed=False))),
    "M-2": _example("M-2: 368", _dump(sample_size_result(sampling.sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=0.5, population_size=8500), proportion_assumed=False))),
    "M-3": _example("M-3: 217", _dump(sample_size_result(sampling.sample_size_for_mean(confidence=0.95, margin_of_error=2.0, std_dev=15.0), proportion_assumed=False))),
    "M-4": _example("M-4: 211", _dump(sample_size_result(sampling.sample_size_for_mean(confidence=0.95, margin_of_error=2.0, std_dev=15.0, population_size=8500), proportion_assumed=False))),
    "M-5": _example("M-5: 5.0009 %", _dump(margin_of_error_result(sampling.margin_of_error_for_proportion(confidence=0.95, sample_size=384, proportion=0.5), proportion_assumed=False))),
}  # fmt: skip


# ─────────────────────────────── exportación ───────────────────────────────

EXPORT_REQUESTS: dict[str, Example] = {
    "pdf_anexo_b1": _example(
        "PDF con el análisis de Puntaje, su histograma y el caso M-1",
        {
            "elementos": [
                {"tipo": "analisis", "analisisId": PUNTAJE_ANALYSIS_ID},
                {"tipo": "grafico", "grafico": CHART_REQUESTS["histograma_puntaje"]["value"]},
                {"tipo": "muestra", "muestra": _SAMPLE_SIZE_CASES["M-1"][1]},
            ],
            "incluirExplicaciones": True,
        },
    ),
}


# ─────────────────────────────── catálogo ───────────────────────────────


CATALOG_RESPONSES: dict[str, Example] = {
    "catalogo": _example(
        "Catálogo de medidas y gráficos",
        _dump(catalog_response(core_editorial())),
        "Con el contenido editorial tal como lo vuelca el núcleo; el administrador puede editarlo.",
    ),
}


# ─────────────────────────────── errores ───────────────────────────────


def _error(code: str, message: str, details: list[ErrorDetail] | None = None) -> Any:
    return _dump(ErrorBody(code=code, message=message, details=details or []))


def _validation(*details: ErrorDetail) -> Any:
    return _error("validacion", text("errores", "validacion"), list(details))


def _detail(
    location: list[str | int],
    kind: str,
    message: str,
    *,
    row: int | None = None,
    column: str | None = None,
) -> ErrorDetail:
    return ErrorDetail(location=location, row=row, column=column, type=kind, message=message)


def _service_rejection(action: Callable[[], object]) -> Any:
    """El error que devuelve un servicio al rechazar una petición."""
    try:
        action()
    except ApiError as error:
        return _error(error.code, error.message, list(error.details))
    raise AssertionError("la petición no se ha rechazado")


def _chart_rejection(chart: ChartType, variable: Variable) -> Rejection:
    """El rechazo de la matriz de compatibilidad para un gráfico que no procede."""
    rejection = check_chart(chart, variable)
    assert rejection is not None, (chart, variable.name)
    return rejection


def error_examples(status: int, name: str) -> dict[str, Example]:
    """Ejemplos del cuerpo de error de un estado, por nombre de caso."""
    return {name: _ERRORS[status][name]}


def _not_found(kind: NotFound, location: list[str | int], column: str | None = None) -> Any:
    """El 404 que devuelve la ruta, con lo que no existe localizado donde se cita (RF-API-03)."""
    error = not_found(kind, location, column=column)
    return _error(error.code, error.message, list(error.details))


_ERRORS: dict[int, dict[str, Example]] = {
    404: {
        "conjunto_en_la_ruta": _example(
            "El conjunto no existe o no es de la sesión",
            _not_found("conjunto_inexistente", ["path", "id"]),
            "Un conjunto de otra sesión tampoco existe para quien lo pide (RF-SES-10).",
        ),
        "variable_en_la_ruta": _example(
            "La variable no está en el conjunto",
            _not_found("variable_inexistente", ["path", "nombre"], column="Edad"),
        ),
        "conjunto_en_el_cuerpo": _example(
            "El conjunto que se cita no existe o no es de la sesión",
            _not_found("conjunto_inexistente", ["body", "conjuntoId"]),
        ),
        "analisis_en_la_ruta": _example(
            "El análisis no existe o no es de la sesión",
            _not_found("analisis_inexistente", ["path", "id"]),
        ),
        "analisis_de_un_elemento": _example(
            "Un análisis de la exportación no existe",
            _not_found("analisis_inexistente", ["body", "elementos", 0, "analisisId"]),
            "El detalle señala el elemento por su posición en «elementos».",
        ),
        "conjunto_de_un_elemento": _example(
            "El conjunto de un gráfico de la exportación no existe",
            _not_found("conjunto_inexistente", ["body", "elementos", 1, "grafico", "conjuntoId"]),
        ),
    },
    413: {
        "envio_grande": _example(
            "Envío de 13 MB",
            _error(
                "archivo_demasiado_grande",
                text("errores", "envio_demasiado_grande", recibido=megabytes(13 * MIB), limite=10),
            ),
            "La petición declara su tamaño y se rechaza sin leerla. El tamaño es el del "
            "envío completo, con el formulario.",
        ),
        "archivo_grande": _example(
            "Archivo apenas por encima de 10 MB",
            _error(
                "archivo_demasiado_grande",
                text(
                    "errores",
                    "archivo_demasiado_grande",
                    recibido=megabytes(10 * MIB + 20 * 1024),
                    limite=10,
                ),
            ),
            "Si el envío completo no pasa del máximo por mucho, el archivo se recibe y se "
            "rechaza con su tamaño exacto.",
        ),
    },
    415: {
        "formato": _example(
            "Un archivo que no es CSV, TSV ni XLSX",
            _service_rejection(lambda: file_format("respuestas.txt")),
        ),
    },
    429: {
        "limite": _example(
            "Más de 120 peticiones en un minuto",
            _error(
                "limite_de_peticiones",
                text("errores", "limite_de_peticiones", limite=120, espera=37),
            ),
        ),
    },
    500: {
        "interno": _example(
            "Error interno, sin detalles del servidor",
            _error("error_interno", text("errores", "error_interno", identificador=_REQUEST_ID)),
        ),
    },
    503: {
        "base_de_datos": _example(
            "MongoDB no responde",
            _error("base_de_datos_no_disponible", text("errores", "base_de_datos_no_disponible")),
            "Sin la dirección de la base de datos ni el mensaje del controlador.",
        ),
        "imagenes": _example(
            "No hay navegador que dibuje las imágenes",
            _error("imagenes_no_disponibles", text("errores", "imagenes_no_disponibles")),
            "Las imágenes las dibuja Plotly en un Chrome sin interfaz (E-21). Sin él no se "
            "generan, y el gráfico se sigue pudiendo pedir sin «representaciones».",
        ),
    },
    422: {
        "fila_incompleta": _example(
            "Anexo B.1 con el caso 9 sin Facultad",
            _validation(
                _detail(
                    ["body", "filas"],
                    "fila_incompleta",
                    text("validacion", "fila_incompleta", fila=9, celdas=1, columnas=2),
                    row=9,
                )
            ),
        ),
        "demasiadas_filas": _example(
            "Más filas que el límite",
            _validation(
                _detail(
                    ["body", "filas"],
                    "demasiadas_filas",
                    text(
                        "validacion",
                        "demasiadas_filas",
                        recibido="120\u00a0000",
                        limite="100\u00a0000",
                    ),
                )
            ),
            "Límite de CE_MAX_FILAS, 100 000 filas por defecto (RNF-REN-02).",
        ),
        "nombre_repetido": _example(
            "Renombrar Facultad como Puntaje",
            _validation(
                _detail(
                    ["body", "nombre"], "nombre_repetido", text("validacion", "nombre_repetido")
                )
            ),
        ),
        "categorias_requeridas": _example(
            "Satisfacción declarada ordinal sin su orden",
            _validation(
                _detail(
                    ["body", "categorias"],
                    "categorias_requeridas",
                    text("validacion", "categorias_requeridas"),
                )
            ),
        ),
        "delimitador": _example(
            "Delimitador que no existe",
            _validation(
                _detail(
                    ["body", "delimitador"],
                    "enum",
                    text(
                        "validacion",
                        "enum",
                        expected="'auto', 'coma', 'punto_y_coma' o 'tabulador'",
                    ),
                )
            ),
        ),
        "separador_decimal_ambiguo": _example(
            "Confirmar sin elegir el separador decimal",
            _confirmation_rejection(_WEIGHTED_PREVIEW),
            "La decisión pendiente se señala en el campo que la resuelve.",
        ),
        "archivo_danado": _example(
            "Anexo B.1 con una comilla sin cerrar en el caso 5",
            _import_rejection("anexo_b1.csv", _DAMAGED_B1),
            "No se crea nada, y el detalle indica la fila donde falla la lectura (CU-02, E2).",
        ),
        "identificador": _example(
            "Identificador mal formado",
            _validation(
                _detail(
                    ["path", "id"],
                    "string_pattern_mismatch",
                    text("validacion", "string_pattern_mismatch"),
                )
            ),
        ),
        "variable_inexistente": _example(
            "Una variable que el conjunto no tiene",
            _validation(
                _detail(
                    ["body", "variables", 1],
                    "variable_inexistente",
                    text("validacion", "variable_inexistente"),
                )
            ),
            "Cada variable y cada medida que no existen se señalan en su posición de la lista.",
        ),
        "variable_de_grafico_inexistente": _example(
            "Gráfico de una variable que el conjunto no tiene",
            _service_rejection(
                lambda: chart_response(
                    ChartRequest.model_validate(
                        {"conjuntoId": B1_DATASET_ID, "variable": "Edad", "tipo": "histograma"}
                    ),
                    _TYPED,
                )
            ),
        ),
        "no_representable": _example(
            "Margen de error de 10⁻²⁰⁰ para una proporción",
            _service_rejection(
                lambda: sampling_result(
                    SampleSizeRequest.model_validate(
                        {**_SAMPLE_SIZE_CASES["M-1"][1], "margenError": 1e-200}
                    )
                )
            ),
            "El tamaño que resultaría no cabe en doble precisión (Tabla 31): se rechaza con el "
            "motivo, nunca con un número que no lo es.",
        ),
        "percentil_sin_orden": _example(
            "Percentil sin su orden",
            _validation(
                _detail(
                    ["body", "percentiles"],
                    "percentiles_requeridos",
                    text("validacion", "percentiles_requeridos"),
                )
            ),
        ),
        "normalidad_de_facultad": _example(
            "Prueba de normalidad de Facultad",
            _service_rejection(
                lambda: normality_response(
                    NormalityRequest.model_validate(
                        {
                            "conjuntoId": B1_DATASET_ID,
                            "variables": ["Facultad"],
                            "pruebas": ["shapiro_wilk"],
                        }
                    ),
                    _TYPED,
                )
            ),
            "Solo se prueba la normalidad de variables métricas: cada variable rechazada se señala "
            "en su posición de la lista, con el motivo.",
        ),
        "histograma_de_facultad": _example(
            "Histograma de Facultad (Tabla 41)",
            _validation(rejection_detail(_chart_rejection(ChartType.HISTOGRAM, _FACULTAD))),
        ),
        "pastel_sin_agrupar": _example(
            "Pastel de Puntaje sin agrupar (Tabla 41)",
            _validation(rejection_detail(_chart_rejection(ChartType.PIE, _PUNTAJE))),
            "Se ofrece agrupar antes en intervalos, repitiendo la petición con agruparEnIntervalos = true.",
        ),
        "lineas_sin_orden": _example(
            "Líneas sin criterio de orden (Tabla 41)",
            _validation(
                _detail(
                    ["body", "criterioOrden"],
                    "criterio_orden_requerido",
                    text("validacion", "criterio_orden_requerido"),
                )
            ),
        ),
        "margen_cero": _example(
            "Margen de error igual a 0 (Tabla 41)",
            _validation(
                _detail(
                    ["body", "margenError"],
                    "fuera_de_rango",
                    text("validacion", "fuera_de_rango", minimo=0, maximo=1),
                )
            ),
        ),
        "imagen_con_varios_elementos": _example(
            "PNG con más de un elemento",
            _validation(
                _detail(
                    ["body", "elementos"],
                    "un_grafico_por_imagen",
                    text("validacion", "un_grafico_por_imagen", formato="PNG"),
                )
            ),
        ),
    },
}


def validation_examples(*names: str) -> dict[str, Example]:
    """Ejemplos de errores de validación, por nombre de caso."""
    return {name: _ERRORS[422][name] for name in names}
