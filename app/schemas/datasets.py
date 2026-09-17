"""Conjuntos de datos: creación, importación, consulta y tipificación de variables.

Rutas ``/api/v1/datasets`` de la Tabla 14. Requisitos RF-DAT, RF-IMP y RF-TIP.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from fastapi import UploadFile
from pydantic import (
    BeforeValidator,
    Field,
    StrictBool,
    ValidationInfo,
    field_validator,
    model_validator,
)
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.schemas.common import (
    CellValue,
    ChartAdmission,
    ChartKind,
    MeasurementScale,
    NonBlankText,
    RequestModel,
    ResourceId,
    ResponseModel,
    contract_error,
    fill_omitted,
)

__all__ = [
    "AdmittedChart",
    "CellIssue",
    "ColumnDefinition",
    "DataOrigin",
    "Dataset",
    "DatasetCreate",
    "DecimalSeparator",
    "Delimiter",
    "ImportForm",
    "ImportFormat",
    "ImportPreview",
    "ImportScale",
    "PendingDecision",
    "PreviewColumn",
    "TextEncoding",
    "UploadedFile",
    "VariableSummary",
    "VariableUpdate",
    "VariableUpdateResult",
    "WithdrawnChart",
    "WithdrawnMeasure",
    "uploaded_file",
]


class DataOrigin(StrEnum):
    """Procedencia de un conjunto de datos (Figura 3; TSV por RF-IMP-01)."""

    MANUAL = "manual"
    CSV = "csv"
    TSV = "tsv"
    XLSX = "xlsx"


ImportFormat = Literal[DataOrigin.CSV, DataOrigin.TSV, DataOrigin.XLSX]
"""Los formatos de archivo que se importan (RF-IMP-01)."""


class Delimiter(StrEnum):
    """Delimitador de un archivo de texto (RF-IMP-02)."""

    AUTO = "auto"
    COMMA = "coma"
    SEMICOLON = "punto_y_coma"
    TAB = "tabulador"


class TextEncoding(StrEnum):
    """Codificación de un archivo de texto (RF-IMP-03)."""

    AUTO = "auto"
    UTF8 = "utf-8"
    UTF8_BOM = "utf-8-bom"
    WINDOWS_1252 = "windows-1252"


class DecimalSeparator(StrEnum):
    """Separador decimal de un archivo (RF-IMP-05)."""

    AUTO = "auto"
    POINT = "punto"
    COMMA = "coma"


# ─────────────────────────────── creación ───────────────────────────────


class ColumnDefinition(RequestModel):
    """Una columna del conjunto: su nombre y, si se conocen, su escala y sus metadatos."""

    name: NonBlankText = Field(
        alias="nombre", description="Nombre de la columna, único en el conjunto (RF-DAT-03)."
    )
    scale: MeasurementScale | None = Field(
        default=None,
        alias="escala",
        description=(
            "Escala declarada. Si se omite, el sistema la infiere (RF-TIP-01, RF-TIP-02); "
            "la ordinal nunca se infiere y solo puede declararse (RF-TIP-03)."
        ),
    )
    categories: list[NonBlankText] | None = Field(
        default=None,
        alias="categorias",
        description=(
            "Orden de las categorías, de menor a mayor. Obligatorio en las variables "
            "ordinales y prohibido en las demás (RF-TIP-05)."
        ),
    )
    unit: str | None = Field(
        default=None, alias="unidad", description="Unidad de medida, solo informativa."
    )
    discrete: StrictBool = Field(
        default=False,
        alias="discreta",
        description=(
            "Si una variable métrica es discreta: su tabla de frecuencias se construye por "
            "valores y no por intervalos (RF-TIP-06)."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_categories(cls, data: object) -> object:
        return fill_omitted(data, {"categorias": None})

    @field_validator("categories")
    @classmethod
    def _categories_follow_scale(
        cls, categories: list[str] | None, info: ValidationInfo
    ) -> list[str] | None:
        return _categories_for_scale(categories, info)


def _categories_for_scale(categories: list[str] | None, info: ValidationInfo) -> list[str] | None:
    """El orden de categorías solo en las ordinales, que lo necesitan, y sin repetir (RF-TIP-03)."""
    if "name" not in info.data or "scale" not in info.data:
        return categories
    name, scale = info.data["name"], info.data["scale"]
    if scale is MeasurementScale.ORDINAL and not categories:
        raise contract_error("categorias_requeridas", columna=name)
    if scale is not MeasurementScale.ORDINAL and categories is not None:
        raise contract_error("categorias_sin_escala_ordinal", columna=name)
    if categories is not None and len(set(categories)) != len(categories):
        raise contract_error("categoria_repetida", columna=name)
    return categories


class DatasetCreate(RequestModel):
    """Datos en formato tabular: las columnas y, debajo, las filas (``POST /api/v1/datasets``).

    Cada fila tiene una celda por columna, en el mismo orden. Una celda vacía es un
    valor ausente, nunca un cero (RF-DAT-06). Los límites de filas y columnas son los
    de la configuración (``CE_MAX_FILAS``, ``CE_MAX_COLUMNAS``; RNF-REN-02).
    """

    name: NonBlankText = Field(alias="nombre", description="Nombre del conjunto de datos.")
    columns: list[ColumnDefinition] = Field(
        alias="columnas", min_length=1, description="Columnas, en el orden de las celdas."
    )
    rows: list[list[CellValue]] = Field(
        alias="filas", description="Filas de datos, sin encabezado."
    )

    @field_validator("columns")
    @classmethod
    def _unique_names(cls, columns: list[ColumnDefinition]) -> list[ColumnDefinition]:
        seen: set[str] = set()
        for column in columns:
            if column.name in seen:
                raise contract_error("nombre_repetido", columna=column.name)
            seen.add(column.name)
        return columns

    @field_validator("rows")
    @classmethod
    def _one_cell_per_column(
        cls, rows: list[list[CellValue]], info: ValidationInfo
    ) -> list[list[CellValue]]:
        if "columns" not in info.data:
            return rows
        expected = len(info.data["columns"])
        for index, row in enumerate(rows):
            if len(row) != expected:
                kind = "fila_incompleta" if len(row) < expected else "fila_con_celdas_de_mas"
                raise contract_error(kind, fila=index + 1, celdas=len(row), columnas=expected)
        return rows


# ─────────────────────────────── conjunto de datos ───────────────────────────────


class AdmittedChart(ResponseModel):
    """Un gráfico que la escala de la variable admite (Tabla 18)."""

    kind: ChartKind = Field(alias="tipo")
    admission: Literal[
        ChartAdmission.ADMITTED, ChartAdmission.GROUPED_ONLY, ChartAdmission.WITH_WARNING
    ] = Field(
        alias="admision",
        description=(
            "admitido; solo_agrupada, si exige agrupar antes en intervalos; o con_aviso, "
            "si se genera con una advertencia."
        ),
    )


class VariableSummary(ResponseModel):
    """Resumen de una variable: escala, recuentos y lo que admite (RF-TIP-07, RF-IUS-04)."""

    name: str = Field(alias="nombre")
    scale: MeasurementScale = Field(alias="escala")
    scale_inferred: bool = Field(
        alias="escalaInferida",
        description="true si la escala la ha inferido el sistema; false si la ha declarado el usuario.",
    )
    identifier: bool = Field(
        alias="identificador",
        description=(
            "Texto con más de 15 valores distintos: se trata como identificador y queda "
            "fuera del análisis salvo que se indique lo contrario (RF-TIP-02)."
        ),
    )
    categories: list[str] | None = Field(
        alias="categorias", description="Orden declarado de las categorías, en las ordinales."
    )
    unit: str | None = Field(alias="unidad")
    discrete: bool = Field(alias="discreta")
    valid_n: int = Field(alias="nValido", description="Valores válidos.")
    missing_n: int = Field(alias="nOmitido", description="Celdas vacías.")
    uninterpretable_n: int = Field(
        alias="nNoInterpretable",
        description="Valores incompatibles con la escala, que se señalan y no se usan (RF-DAT-07, RF-IMP-09).",
    )
    categories_n: int | None = Field(
        alias="nCategorias",
        description="Categorías distintas, en las variables categóricas; null en las métricas.",
    )
    admitted_measures: list[str] = Field(
        alias="medidasAdmitidas",
        description="Claves del catálogo que la escala admite (Tabla 16).",
    )
    admitted_charts: list[AdmittedChart] = Field(
        alias="graficosAdmitidos", description="Gráficos que la escala admite (Tabla 18)."
    )


class CellIssue(ResponseModel):
    """Una celda cuyo contenido no es compatible con la escala de su columna (RF-DAT-07)."""

    row: int = Field(alias="fila", description="Fila, contada desde 1 sin el encabezado.")
    column: str = Field(alias="columna")
    kind: str = Field(alias="tipo", description="Tipo de problema, por ejemplo no_numerico.")
    message: str = Field(alias="mensaje")


class Dataset(ResponseModel):
    """Un conjunto de datos con sus filas y el resumen de sus variables."""

    id: ResourceId = Field(description="Identificador del conjunto.")
    name: str = Field(alias="nombre")
    origin: DataOrigin = Field(alias="origen")
    row_count: int = Field(alias="nFilas")
    column_count: int = Field(alias="nColumnas")
    created_at: datetime = Field(alias="creadoEn", description="ISO 8601 con zona horaria.")
    modified_at: datetime = Field(alias="modificadoEn")
    expires_at: datetime | None = Field(
        alias="expiraEn",
        description=(
            "Caducidad: 24 horas desde la última modificación en una sesión anónima "
            "(RF-SES-02); null si lo ha guardado un usuario registrado."
        ),
    )
    variables: list[VariableSummary]
    rows: list[list[CellValue]] = Field(
        alias="filas",
        description=(
            "Filas tal como las ha interpretado el servidor: números con punto decimal y "
            "null en las celdas vacías. Es lo que muestra la rejilla."
        ),
    )
    issues: list[CellIssue] = Field(alias="incidencias")


# ─────────────────────────────── importación ───────────────────────────────


def uploaded_file(value: object) -> object:
    """Un archivo adjunto al formulario, no un texto con su nombre (RF-IMP-01, RF-IUS-07).

    FastAPI rechaza el texto con «value_error», un tipo que no dice nada al usuario: se rechaza
    antes, con la causa y qué hacer.
    """
    if not isinstance(value, StarletteUploadFile):
        raise contract_error("archivo_no_adjunto")
    return value


UploadedFile = Annotated[UploadFile, BeforeValidator(uploaded_file)]
"""El archivo de un formulario de importación: el de la interfaz y el de la pantalla."""


class ImportForm(RequestModel):
    """Formulario de importación de un archivo CSV, TSV o XLSX (RF-IMP-01 a RF-IMP-10).

    Sin ``confirmar`` devuelve una vista previa y no crea nada. Con ``confirmar``
    crea el conjunto, siempre que no quede ninguna decisión pendiente. El archivo se
    procesa y se borra en la misma petición (RNF-SEG-03): para corregir la lectura
    se vuelve a enviar con las opciones corregidas.
    """

    file: UploadedFile = Field(alias="archivo", description="Archivo .csv, .tsv o .xlsx.")
    name: str | None = Field(
        default=None,
        alias="nombre",
        description="Nombre del conjunto; por defecto, el del archivo.",
    )
    delimiter: Delimiter = Field(default=Delimiter.AUTO, alias="delimitador")
    encoding: TextEncoding = Field(default=TextEncoding.AUTO, alias="codificacion")
    header: bool = Field(
        default=True,
        alias="encabezado",
        description="Si la primera fila contiene los nombres de las columnas (RF-IMP-04).",
    )
    decimal_separator: DecimalSeparator = Field(
        default=DecimalSeparator.AUTO,
        alias="separadorDecimal",
        description=(
            "El separador decimal de todo el archivo. Con «auto», cada columna se decide con todos "
            "sus valores y solo con los suyos, y la que sigue siendo ambigua se pregunta en "
            "«confirmacionesPendientes» (RF-IMP-05)."
        ),
    )
    decimal_separators: str | None = Field(
        default=None,
        alias="separadoresDecimales",
        description=(
            "El separador decimal de cada columna, que responde a lo que la vista previa pregunta "
            "por ella (RF-IMP-05), en JSON: un objeto con la columna, tal como la nombra la vista "
            "previa, y «punto» o «coma». En las columnas que nombra manda sobre «separadorDecimal». "
            'Por ejemplo: {"Puntaje ponderado": "coma"}.'
        ),
    )
    sheet: str | None = Field(
        default=None, alias="hoja", description="Hoja que se importa de un XLSX (RF-IMP-06)."
    )
    scales: str | None = Field(
        default=None,
        alias="escalas",
        description=(
            "Escalas que el usuario corrige en la vista previa (CU-02, 7a), en JSON: una lista "
            "de objetos con «nombre», la columna tal como la nombra la vista previa; «escala»; "
            "y, en las ordinales, «categorias», de menor a mayor. Sustituyen a las inferidas en "
            "la vista previa y en el conjunto que se crea, con las reglas de un cambio de escala "
            "(RF-TIP-04). Por ejemplo: "
            '[{"nombre": "Satisfacción", "escala": "ordinal", '
            '"categorias": ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]}].'
        ),
    )
    confirm: bool = Field(
        default=False,
        alias="confirmar",
        description="false: vista previa; true: crear el conjunto.",
    )


class ImportScale(RequestModel):
    """La escala que se declara para una columna de un archivo antes de importarlo (CU-02, 7a)."""

    name: NonBlankText = Field(
        alias="nombre", description="La columna, con el nombre que le da la vista previa."
    )
    scale: MeasurementScale = Field(
        alias="escala",
        description="Sustituye a la inferida. La ordinal solo puede declararse (RF-TIP-03).",
    )
    categories: list[NonBlankText] | None = Field(
        default=None,
        alias="categorias",
        description="Orden de las categorías, de menor a mayor. Obligatorio en las ordinales y prohibido en las demás.",
    )

    @model_validator(mode="before")
    @classmethod
    def _explicit_categories(cls, data: object) -> object:
        return fill_omitted(data, {"categorias": None})

    @field_validator("categories")
    @classmethod
    def _categories_follow_scale(
        cls, categories: list[str] | None, info: ValidationInfo
    ) -> list[str] | None:
        return _categories_for_scale(categories, info)


class PreviewColumn(ResponseModel):
    """Una columna de la vista previa, con la escala con la que se importará (RF-IMP-07, CU-02)."""

    name: str = Field(alias="nombre")
    inferred_scale: MeasurementScale = Field(
        alias="escalaInferida",
        description="La escala que infiere el sistema (RF-TIP-02); nunca la ordinal (RF-TIP-03).",
    )
    scale: MeasurementScale = Field(
        alias="escala",
        description=(
            "La escala con la que se importará: la declarada en «escalas» o, si no se "
            "declara, la inferida (CU-02, 7a)."
        ),
    )
    categories: list[str] | None = Field(
        alias="categorias",
        description="Orden de las categorías, de menor a mayor, si se importa como ordinal; null en las demás.",
    )
    identifier: bool = Field(alias="identificador")
    missing_n: int = Field(alias="nOmitido")
    uninterpretable_n: int = Field(
        alias="nNoInterpretable",
        description=(
            "Valores que no se han podido leer o que no encajan en la escala con la que se "
            "importará: se señalan y no se usan (RF-IMP-09, RF-DAT-07)."
        ),
    )
    decimal_separator: DecimalSeparator | None = Field(
        alias="separadorDecimal",
        description=(
            "El separador decimal con que se leen los valores de la columna: el que dicen sus "
            "propios valores, el que se ha respondido para ella o el elegido para todo el "
            "archivo; null si la columna no tiene decimales o si está pendiente de confirmar "
            "(RF-IMP-05)."
        ),
    )


class PendingDecision(ResponseModel):
    """Algo que el sistema no decide por su cuenta y pide confirmar (RF-IMP-05, CU-02)."""

    kind: Literal["separador_decimal_ambiguo", "hoja_sin_elegir"] = Field(alias="tipo")
    column: str | None = Field(alias="columna")
    options: list[str] = Field(alias="opciones", description="Valores entre los que elegir.")
    message: str = Field(alias="mensaje")


class ImportPreview(ResponseModel):
    """Vista previa de una importación: lo detectado, 20 filas y lo que queda por decidir."""

    name: str = Field(alias="nombre")
    format: ImportFormat = Field(alias="formato")
    encoding: TextEncoding | None = Field(
        alias="codificacion", description="Codificación detectada; null en XLSX."
    )
    delimiter: Delimiter | None = Field(
        alias="delimitador", description="Delimitador detectado; null en XLSX."
    )
    decimal_separator: DecimalSeparator | None = Field(
        alias="separadorDecimal",
        description=(
            "El separador decimal de todo el archivo: el de todas sus columnas con decimales, "
            "cuando coinciden; null si no hay decimales, si alguna columna está pendiente de "
            "confirmar o si no coinciden. El de cada columna está en «columnas»."
        ),
    )
    header: bool = Field(alias="encabezado")
    sheets: list[str] = Field(alias="hojas", description="Hojas del XLSX; vacía en los demás.")
    sheet: str | None = Field(alias="hoja")
    row_count: int = Field(alias="nFilas")
    columns: list[PreviewColumn] = Field(alias="columnas")
    rows: list[list[CellValue]] = Field(alias="filas", description="Las 20 primeras filas.")
    pending: list[PendingDecision] = Field(alias="confirmacionesPendientes")


# ─────────────────────────────── tipificación ───────────────────────────────


class VariableUpdate(RequestModel):
    """Cambios en una variable (RF-TIP-04). Lo que no se envía no cambia.

    ``unidad: null`` borra la unidad. Los demás campos no admiten ``null``.
    """

    name: NonBlankText | None = Field(
        default=None, alias="nombre", description="Nuevo nombre, único en el conjunto."
    )
    scale: MeasurementScale | None = Field(default=None, alias="escala")
    categories: list[NonBlankText] | None = Field(
        default=None,
        alias="categorias",
        description="Orden de las categorías; obligatorio al declarar una variable ordinal.",
    )
    unit: str | None = Field(default=None, alias="unidad")
    discrete: StrictBool | None = Field(default=None, alias="discreta")
    identifier: StrictBool | None = Field(
        default=None,
        alias="identificador",
        description="false incluye en el análisis una variable marcada como identificador.",
    )

    @model_validator(mode="before")
    @classmethod
    def _something_changes(cls, data: object) -> object:
        if isinstance(data, dict) and not data:
            raise contract_error("sin_cambios")
        return fill_omitted(data, {"categorias": None})

    @field_validator("name", "scale", "discrete", "identifier", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise contract_error("valor_nulo")
        return value

    @field_validator("categories")
    @classmethod
    def _categories_follow_scale(
        cls, categories: list[str] | None, info: ValidationInfo
    ) -> list[str] | None:
        scale = info.data.get("scale")
        if scale is MeasurementScale.ORDINAL and not categories:
            raise contract_error("categorias_requeridas")
        if scale is not None and scale is not MeasurementScale.ORDINAL and categories is not None:
            raise contract_error("categorias_sin_escala_ordinal")
        if categories is not None and len(set(categories)) != len(categories):
            raise contract_error("categoria_repetida")
        return categories


class WithdrawnMeasure(ResponseModel):
    """Una medida que la nueva escala deja de admitir (RF-TIP-04)."""

    key: str = Field(alias="clave")
    reason: str = Field(alias="motivo")


class WithdrawnChart(ResponseModel):
    """Un gráfico que la nueva escala deja de admitir (RF-TIP-04)."""

    kind: ChartKind = Field(alias="tipo")
    reason: str = Field(alias="motivo")


class VariableUpdateResult(ResponseModel):
    """La variable modificada y lo que ha dejado de ser aplicable al cambiar su escala."""

    variable: VariableSummary
    withdrawn_measures: list[WithdrawnMeasure] = Field(alias="medidasRetiradas")
    withdrawn_charts: list[WithdrawnChart] = Field(alias="graficosRetirados")
