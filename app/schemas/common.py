"""Piezas comunes de los contratos de la interfaz de programación (Tabla 14, E-12).

**Nombres.** Los campos se publican con los nombres del modelo de dominio de la ERS
(apartado 3.6, Figura 3), en español y en camelCase, como ``motorVersion``. Los
identificadores de Python siguen en inglés, según la correspondencia de CLAUDE.md,
y cada campo declara su alias. Los valores de los enumerados también van en
español; el núcleo usa los suyos, y la traducción entre ambos vive aquí.

**Validación estricta.** Ningún modelo de entrada admite campos no declarados, a
ninguna profundidad, y los números no se aceptan escritos como texto: ``"3"`` no
es ``3``. No se activa el modo estricto de pydantic en bloque porque FastAPI valida
en modo Python, y en ese modo rechazaría un enumerado enviado como texto.

**Errores con posición.** Las comprobaciones que el esquema no expresa por sí solo
se escriben como validadores que lanzan :func:`contract_error`, cuyo tipo y
mensaje salen de ``es.toml`` y cuya ubicación es la del campo afectado.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from copy import copy
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StringConstraints,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.resources import texts
from core.compatibility import Admission, RejectionKind
from core.models import BinningRule, ChartType, EstimatedParameter, Scale, VarianceBasis

__all__ = [
    "API_ADMISSION",
    "API_BINNING_RULE",
    "API_CHART",
    "API_ESTIMATION_TARGET",
    "API_REJECTION_KIND",
    "API_SCALE",
    "API_VARIANCE_BASE",
    "CORE_BINNING_RULE",
    "CORE_CHART",
    "CORE_ESTIMATION_TARGET",
    "CORE_SCALE",
    "CORE_VARIANCE_BASE",
    "OUTLIER_FACTORS",
    "RESOURCE_ID_PATTERN",
    "CalculationOptions",
    "CellValue",
    "ChartAdmission",
    "ChartKind",
    "EstimationTarget",
    "ExplanationBlock",
    "IntervalRule",
    "ManualIntervals",
    "MeasurementScale",
    "NonBlankText",
    "OrdinalQuantileBlock",
    "OutlierRule",
    "QuantileInterpolationBlock",
    "QuantileStepBlock",
    "RequestModel",
    "ResourceId",
    "ResponseModel",
    "VarianceBase",
    "contract_error",
    "fill_omitted",
]


class RequestModel(BaseModel):
    """Base de los modelos de entrada: solo lo declarado, y solo con su nombre publicado."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        validate_by_alias=True,
        validate_by_name=False,
        serialize_by_alias=True,
    )


class ResponseModel(BaseModel):
    """Base de los modelos de salida.

    Todos sus campos aparecen siempre en la respuesta, con ``null`` cuando no
    proceden, y así lo declara el esquema publicado.
    """

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        validate_by_alias=True,
        validate_by_name=True,
        serialize_by_alias=True,
        json_schema_serialization_defaults_required=True,
    )


def contract_error(kind: str, **context: object) -> PydanticCustomError:
    """Error de validación propio del contrato, con el mensaje de ``es.toml``.

    Los marcadores ``fila`` y ``columna`` del contexto pasan a los campos del mismo
    nombre del detalle de error.
    """
    return PydanticCustomError(kind, texts()["validacion"][kind], context)


def fill_omitted(data: object, defaults: Mapping[str, object]) -> object:
    """Hace explícitos los campos omitidos que tienen validación cruzada.

    Un campo omitido no se valida, así que su validador no podría exigirlo. Y si se
    valida su valor por defecto (``validate_default``), pydantic sitúa el error con el
    nombre de Python del campo, ``std_dev``, en lugar del publicado,
    ``desviacionTipica``. Rellenar el campo antes de validar resuelve las dos cosas.
    """
    if not isinstance(data, Mapping):
        return data
    return {
        **{alias: copy(value) for alias, value in defaults.items() if alias not in data},
        **data,
    }


# ─────────────────────────────── tipos básicos ───────────────────────────────

RESOURCE_ID_PATTERN: Final = r"^[0-9a-f]{24}$"
"""Identificador opaco de un recurso: 24 caracteres hexadecimales en minúscula."""

ResourceId = Annotated[str, StringConstraints(pattern=RESOURCE_ID_PATTERN)]


def _non_blank(value: str) -> str:
    if not value.strip():
        raise contract_error("texto_vacio")
    return value


NonBlankText = Annotated[str, AfterValidator(_non_blank)]
"""Texto con al menos un carácter que no sea espacio."""


def _cell(value: object) -> object:
    """Una celda es un número finito, un texto o nada. Ni lógicos, ni listas, ni objetos."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise contract_error("celda_no_admitida")
    if isinstance(value, float) and not math.isfinite(value):
        raise contract_error("celda_no_admitida")
    return value


CellValue = Annotated[int | float | str | None, BeforeValidator(_cell)]
"""Valor de una celda. ``null`` es un valor ausente, nunca un cero (RF-DAT-06).

Un texto en una columna métrica no es un error de la petición: se conserva y se
señala (RF-DAT-07), y admite coma decimal, como ``"74,5"`` (RF-DAT-05).
"""


# ─────────────────────────────── enumerados ───────────────────────────────


class MeasurementScale(StrEnum):
    """Escala de medida de una variable (Tabla 15)."""

    METRIC = "metrica"
    ORDINAL = "ordinal"
    NOMINAL = "nominal"


class VarianceBase(StrEnum):
    """Base de la varianza y de la desviación típica (Tabla 17)."""

    SAMPLE = "muestral"
    POPULATION = "poblacional"


class IntervalRule(StrEnum):
    """Regla de los intervalos de clase (Tabla 17, Anexo A.4)."""

    POWER_OF_TWO = "potencia_2"
    FREEDMAN_DIACONIS = "freedman_diaconis"
    MANUAL = "manual"


class OutlierRule(StrEnum):
    """Criterio de valores atípicos (Tabla 17, Anexo A.5)."""

    TUKEY_1_5 = "1.5_ric"
    TUKEY_3 = "3_ric"
    DISABLED = "desactivado"


class EstimationTarget(StrEnum):
    """Parámetro poblacional que se quiere estimar (Tabla 19)."""

    PROPORTION = "proporcion"
    MEAN = "media"


class ChartKind(StrEnum):
    """Tipos de gráfico (Tabla 18)."""

    HISTOGRAM = "histograma"
    BAR = "barras"
    BOX = "caja"
    LINE = "lineas"
    PIE = "pastel"


class ChartAdmission(StrEnum):
    """Qué admite un gráfico para una escala, en los términos de la Tabla 18."""

    ADMITTED = "admitido"
    GROUPED_ONLY = "solo_agrupada"
    WITH_WARNING = "con_aviso"
    NOT_ADMITTED = "no_admitido"


API_SCALE: Mapping[Scale, MeasurementScale] = MappingProxyType(
    {
        Scale.METRIC: MeasurementScale.METRIC,
        Scale.ORDINAL: MeasurementScale.ORDINAL,
        Scale.NOMINAL: MeasurementScale.NOMINAL,
    }
)
CORE_SCALE: Mapping[MeasurementScale, Scale] = MappingProxyType(
    {api: core for core, api in API_SCALE.items()}
)

API_VARIANCE_BASE: Mapping[VarianceBasis, VarianceBase] = MappingProxyType(
    {VarianceBasis.SAMPLE: VarianceBase.SAMPLE, VarianceBasis.POPULATION: VarianceBase.POPULATION}
)
CORE_VARIANCE_BASE: Mapping[VarianceBase, VarianceBasis] = MappingProxyType(
    {api: core for core, api in API_VARIANCE_BASE.items()}
)

API_BINNING_RULE: Mapping[BinningRule, IntervalRule] = MappingProxyType(
    {
        BinningRule.POW2: IntervalRule.POWER_OF_TWO,
        BinningRule.FREEDMAN_DIACONIS: IntervalRule.FREEDMAN_DIACONIS,
        BinningRule.MANUAL: IntervalRule.MANUAL,
    }
)
CORE_BINNING_RULE: Mapping[IntervalRule, BinningRule] = MappingProxyType(
    {api: core for core, api in API_BINNING_RULE.items()}
)

OUTLIER_FACTORS: Mapping[OutlierRule, float | None] = MappingProxyType(
    {OutlierRule.TUKEY_1_5: 1.5, OutlierRule.TUKEY_3: 3.0, OutlierRule.DISABLED: None}
)
"""Factor del criterio de Tukey de cada opción; ``None`` desactiva la detección."""

API_ESTIMATION_TARGET: Mapping[EstimatedParameter, EstimationTarget] = MappingProxyType(
    {
        EstimatedParameter.PROPORTION: EstimationTarget.PROPORTION,
        EstimatedParameter.MEAN: EstimationTarget.MEAN,
    }
)
CORE_ESTIMATION_TARGET: Mapping[EstimationTarget, EstimatedParameter] = MappingProxyType(
    {api: core for core, api in API_ESTIMATION_TARGET.items()}
)

API_CHART: Mapping[ChartType, ChartKind] = MappingProxyType(
    {
        ChartType.HISTOGRAM: ChartKind.HISTOGRAM,
        ChartType.BAR: ChartKind.BAR,
        ChartType.BOX: ChartKind.BOX,
        ChartType.LINE: ChartKind.LINE,
        ChartType.PIE: ChartKind.PIE,
    }
)
CORE_CHART: Mapping[ChartKind, ChartType] = MappingProxyType(
    {api: core for core, api in API_CHART.items()}
)

API_ADMISSION: Mapping[Admission, ChartAdmission] = MappingProxyType(
    {
        Admission.ADMITTED: ChartAdmission.ADMITTED,
        Admission.GROUPED_ONLY: ChartAdmission.GROUPED_ONLY,
        Admission.WITH_WARNING: ChartAdmission.WITH_WARNING,
        Admission.NOT_ADMITTED: ChartAdmission.NOT_ADMITTED,
    }
)

API_REJECTION_KIND: Mapping[RejectionKind, str] = MappingProxyType(
    {
        RejectionKind.MEASURE_NOT_ADMITTED: "medida_no_admitida",
        RejectionKind.CHART_NOT_ADMITTED: "grafico_no_admitido",
        RejectionKind.GROUPING_REQUIRED: "agrupacion_requerida",
        RejectionKind.LINE_ORDER_REQUIRED: "criterio_orden_requerido",
        RejectionKind.LINE_ORDER_NOT_APPLICABLE: "criterio_orden_no_aplicable",
        RejectionKind.ORDER_VARIABLE_WITHOUT_ORDER: "variable_orden_sin_orden",
        RejectionKind.IDENTIFIER_EXCLUDED: "identificador_excluido",
    }
)
"""Tipo con el que la interfaz publica cada rechazo de la matriz de compatibilidad."""


# ─────────────────────────────── explicación ───────────────────────────────


class QuantileInterpolationBlock(ResponseModel):
    """Dónde cae un cuantil métrico y entre qué valores ordenados se interpola (RF-EXP-04)."""

    kind: Literal["interpolacion"] = Field(default="interpolacion", alias="tipo")
    order: float = Field(alias="orden", description="El orden p del cuantil, entre 0 y 1.")
    formula_position: float = Field(
        alias="posicionFormula", description="La posición h que da la fórmula del convenio."
    )
    position: float = Field(
        alias="posicion",
        description="La posición efectiva: la de la fórmula, recortada a [1, n] si cae fuera.",
    )
    lower_rank: int = Field(
        alias="rangoInferior", description="⌊h⌋, en base 1: el valor inferior es x₍⌊h⌋₎."
    )
    lower_value: float = Field(alias="valorInferior")
    upper_rank: int = Field(
        alias="rangoSuperior", description="⌊h⌋ + 1, o ⌊h⌋ si la posición es exacta."
    )
    upper_value: float = Field(alias="valorSuperior")
    fraction: float = Field(
        alias="fraccion",
        description="h − ⌊h⌋: valor = valorInferior + fraccion × (valorSuperior − valorInferior).",
    )


class OrdinalQuantileBlock(ResponseModel):
    """El cuantil de una ordinal: la frecuencia relativa acumulada que alcanza p (RF-EXP-04)."""

    kind: Literal["ordinal"] = Field(default="ordinal", alias="tipo")
    order: float = Field(alias="orden", description="El orden p del cuantil, entre 0 y 1.")
    position: int = Field(alias="posicion", description="⌈np⌉, o 1 si p = 0.")
    category: str = Field(
        alias="categoria",
        description="La primera categoría, en el orden declarado, cuya H alcanza p.",
    )
    cumulative_relative: float = Field(
        alias="frecuenciaRelativaAcumulada", description="La H de esa categoría."
    )
    boundary_with: str | None = Field(
        alias="limiteCon",
        description=(
            "La siguiente categoría observada si H vale p exactamente, de modo que el "
            "resultado queda en el límite entre las dos; null si no hay límite."
        ),
    )


QuantileStepBlock = Annotated[
    QuantileInterpolationBlock | OrdinalQuantileBlock, Field(discriminator="kind")
]


class ExplanationBlock(ResponseModel):
    """Cómo se ha obtenido un resultado (RF-EXP-02, E-08).

    Acompaña a cada medida calculada, y también a las no calculables, que explican
    por qué no lo son. Es la respuesta al problema que origina el proyecto: el
    usuario puede ver con qué método se obtuvo el número que tiene delante.
    """

    definition: str = Field(alias="definicion", description="La medida en lenguaje llano.")
    formula_latex: str = Field(
        alias="formulaLatex", description="La fórmula del Anexo A, en notación LaTeX."
    )
    convention: str = Field(alias="convenio", description="El convenio aplicado, en texto legible.")
    substitution: str = Field(
        alias="sustitucion",
        description=(
            "La sustitución numérica con los valores del conjunto. Con más de 20 "
            "observaciones se abrevia y lo dice (RF-EXP-03)."
        ),
    )
    reference: str = Field(
        alias="referencia", description="La referencia bibliográfica del Anexo A."
    )
    alternative: str | None = Field(
        alias="alternativa",
        description=(
            "Qué valor se habría obtenido con el convenio alternativo (RF-EXP-05); "
            "null si la medida no depende de ningún convenio."
        ),
    )
    quantile_step: QuantileStepBlock | None = Field(
        default=None,
        alias="ordenacion",
        description=(
            "En la mediana, los cuartiles y los percentiles, la posición calculada y los "
            "valores ordenados entre los que se interpola o, en escala ordinal, la frecuencia "
            "relativa acumulada que alcanza el orden p (RF-EXP-04); null en las demás medidas. "
            "Los análisis guardados antes de que existiera no la llevan."
        ),
    )


# ─────────────────────────────── opciones de cálculo ───────────────────────────────


class CalculationOptions(RequestModel):
    """Convenios de cálculo (Tabla 17). Lo que se omite toma el valor por defecto.

    Los valores por defecto son los de la Tabla 17, que son también los del núcleo;
    una prueba comprueba que coinciden.
    """

    variance_base: VarianceBase = Field(
        default=VarianceBase.SAMPLE,
        alias="baseVarianza",
        description="Base de la varianza y de la desviación típica: n − 1 o n.",
    )
    quantile_type: Literal[6, 7] = Field(
        default=7,
        alias="tipoCuartil",
        description=(
            "Método de cuantil de Hyndman y Fan en variables métricas. En las ordinales "
            "se aplica siempre el tipo 1 (Anexo A.3)."
        ),
    )
    interval_rule: IntervalRule = Field(
        default=IntervalRule.POWER_OF_TWO,
        alias="reglaIntervalos",
        description="Regla de los intervalos de clase: 2^k ≥ n, Freedman-Diaconis o manual.",
    )
    outlier_rule: OutlierRule = Field(
        default=OutlierRule.TUKEY_1_5,
        alias="criterioAtipicos",
        description="Criterio de Tukey con 1.5 × RIC o 3 × RIC, o sin detección de atípicos.",
    )
    decimals: StrictInt = Field(
        default=3,
        ge=0,
        le=10,
        alias="decimales",
        description="Decimales de presentación. El cálculo interno nunca redondea (RF-CAL-11).",
    )


class ManualIntervals(RequestModel):
    """Intervalos fijados a mano (RF-FRE-04). Lo que no se fija lo decide la regla 2^k."""

    class_count: StrictInt | None = Field(
        default=None, ge=1, alias="numeroClases", description="Número de clases."
    )
    width: StrictFloat | None = Field(
        default=None, gt=0, alias="amplitud", description="Amplitud de cada clase."
    )
    lower_bound: StrictFloat | None = Field(
        default=None,
        alias="limiteInferior",
        description="Límite inferior de la primera clase; no puede dejar fuera el mínimo.",
    )

    @model_validator(mode="after")
    def _something_fixed(self) -> ManualIntervals:
        if self.class_count is None and self.width is None and self.lower_bound is None:
            raise contract_error("intervalos_vacios")
        return self
