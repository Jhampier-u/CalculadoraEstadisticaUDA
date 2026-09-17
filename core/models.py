"""Tipos del modelo de dominio del núcleo de cálculo.

Corresponde a la Figura 3 y al apartado 3.6 de la ERS. Los valores por defecto
de las opciones de cálculo son exactamente los de la Tabla 17.

Se usan dataclasses inmutables de la biblioteca estándar, no Pydantic. La
validación de la entrada del usuario es responsabilidad de la capa de API
(RNF-SEG-02); lo que el núcleo comprueba aquí es otra cosa: que un objeto de
dominio no pueda existir en un estado imposible. De ahí que todas las
comprobaciones estén en ``__post_init__`` y que los tipos sean ``frozen``.

Dos invariantes merecen atención porque previenen clases enteras de error:

* Un :class:`Dataset` es rectangular. Si la columna A tuviera 24 valores y la B
  20, la fila 21 de A no se correspondería con nada, y ninguna medida conjunta
  tendría sentido.
* Un :class:`Result` no se puede construir sin su :class:`Explanation`. La
  explicación no se añade después de calcular: forma parte de la estructura del
  resultado desde que nace (PR-2).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import cast

from core.texts import text as _text
from core.version import ENGINE_VERSION

__all__ = [
    "BinningRule",
    "BoxPlot",
    "CalcOptions",
    "CellValue",
    "ChartType",
    "Dataset",
    "DomainError",
    "EstimatedParameter",
    "Explanation",
    "FrequencyClass",
    "FrequencyMode",
    "FrequencyTable",
    "LineOrder",
    "MarginOfErrorCalculation",
    "OrdinalBoxPlot",
    "OrdinalQuantileStep",
    "QuantileInterpolation",
    "QuantileStep",
    "QuantileType",
    "Result",
    "ResultValue",
    "SampleSizeCalculation",
    "Scalar",
    "Scale",
    "Source",
    "VarianceBasis",
    "finite_numbers",
]


class DomainError(ValueError):
    """Un objeto de dominio se ha intentado construir en un estado imposible.

    Hereda de ``ValueError`` para que la capa de API pueda traducirla a un 422
    sin conocer los tipos del núcleo.
    """


# ─────────────────────────────── enumeraciones ───────────────────────────────


class Scale(StrEnum):
    """Escala de medida de una variable. Tabla 15 de la ERS.

    Determina qué medidas y qué gráficos son legítimos. Es la propiedad de la
    que depende toda la validación posterior (RF-TIP-01 a RF-TIP-07).
    """

    METRIC = "metric"
    """Valores numéricos sobre los que la aritmética tiene significado."""

    ORDINAL = "ordinal"
    """Categorías con orden natural, sin distancia numérica interpretable."""

    NOMINAL = "nominal"
    """Categorías sin orden."""


class Source(StrEnum):
    """Procedencia de un conjunto de datos.

    La Figura 3 enumera manual, csv y xlsx; se añade tsv porque RF-IMP-01, que
    es el requisito normativo, incluye el texto delimitado por tabuladores.
    """

    MANUAL = "manual"
    CSV = "csv"
    TSV = "tsv"
    XLSX = "xlsx"


class VarianceBasis(StrEnum):
    """Base de la varianza y de la desviación típica. Tabla 17 de la ERS."""

    SAMPLE = "sample"
    """Divide entre n − 1. Valor por defecto; coincide con VAR.S de Excel."""

    POPULATION = "population"
    """Divide entre N. Coincide con VAR.P de Excel."""


class QuantileType(IntEnum):
    """Método de cálculo de cuantiles, según la clasificación de Hyndman y Fan.

    Es la principal fuente de discrepancia entre herramientas estadísticas: con
    el conjunto del Anexo B, el tercer cuartil vale 83.5 con el tipo 7 y 84.5
    con el tipo 6. Ninguno es incorrecto; lo incorrecto es no decir cuál se usó.
    """

    TYPE_6 = 6
    """Coincide con CUARTIL.EXC de Excel."""

    TYPE_7 = 7
    """Valor por defecto. Coincide con CUARTIL.INC de Excel, NumPy y R."""


class BinningRule(StrEnum):
    """Regla de determinación de los intervalos de clase. Anexo A.4 de la ERS."""

    POW2 = "pow2"
    """Regla 2^k ≥ n, la que emplea la obra de referencia de la asignatura."""

    FREEDMAN_DIACONIS = "freedman_diaconis"
    """Alternativa más robusta ante valores atípicos."""

    MANUAL = "manual"
    """El usuario fija el número de clases y la amplitud."""


class EstimatedParameter(StrEnum):
    """Parámetro poblacional que se quiere estimar al calcular una muestra. Tabla 19."""

    PROPORTION = "proportion"
    """Una proporción: casos M-1 y M-2, y su cálculo inverso."""

    MEAN = "mean"
    """Una media: casos M-3 y M-4, y su cálculo inverso."""


class ChartType(StrEnum):
    """Tipos de gráfico. Tabla 18 de la ERS, que dice cuál admite cada escala."""

    HISTOGRAM = "histogram"
    BAR = "bar"
    BOX = "box"
    LINE = "line"
    PIE = "pie"


class LineOrder(StrEnum):
    """Qué ordena el eje de un gráfico de líneas. Tabla 18 y CU-06, flujo alternativo 3a.

    Un gráfico de líneas une puntos sucesivos, y eso solo tiene sentido si la sucesión
    significa algo. El sistema no lo supone: pide que se diga.
    """

    ROW_INDEX = "row_index"
    """El orden de las filas del conjunto de datos."""

    VARIABLE = "variable"
    """Otra variable, por ejemplo una temporal."""

    CATEGORY_ORDER = "category_order"
    """El orden declarado de las categorías de una variable ordinal."""


# ─────────────────────────────── alias de tipo ───────────────────────────────

Scalar = float | str
"""Un valor de celda ya validado: numérico si la escala es métrica, texto si no."""

CellValue = Scalar | None
"""Un valor de celda. ``None`` significa ausente, nunca cero (RF-DAT-06)."""

ResultValue = Scalar | tuple[Scalar, ...] | None
"""Valor de un resultado.

Es una tupla cuando la medida devuelve varios valores, como la moda de una
distribución multimodal, y ``None`` cuando la medida no es calculable, en cuyo
caso :attr:`Result.not_computable_reason` explica por qué (RF-CAL-12).
"""


def _is_number(value: object) -> bool:
    """Comprueba si un valor es numérico. ``bool`` no cuenta, aunque herede de ``int``."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_finite(value: float) -> bool:
    """Descarta NaN e infinito.

    Un NaN dentro de una variable métrica contamina en silencio: la media, la
    varianza y todo lo demás salen NaN, y el sistema los presentaría como si
    fueran resultados. Se rechaza en la construcción, que es donde PR-3 dice
    que hay que rechazarlo.
    """
    return math.isfinite(value)


_NUMBER_TYPES = frozenset({int, float})


def finite_numbers(values: Sequence[object]) -> bool:
    """Si todos los valores presentes son enteros o decimales finitos que caben en doble
    precisión, sin mirarlos uno a uno en Python.

    Es la vía rápida de las comprobaciones que recorren una columna celda a celda: con
    100 000 filas y 50 columnas son cinco millones de pasos (medida de rendimiento). Solo
    reconoce los tipos exactos ``int`` y ``float``; cualquier otro caso, aunque sea válido,
    lo resuelve el camino de siempre, que es el que explica lo que falla.
    """
    kinds = set(map(type, values))
    kinds.discard(type(None))
    if not kinds <= _NUMBER_TYPES:
        return False
    present = values if None not in values else [value for value in values if value is not None]
    try:
        # Ya se sabe que todos son int o float.
        return all(map(math.isfinite, cast("Sequence[float]", present)))
    except OverflowError:
        # Un entero que no cabe en doble precisión.
        return False


def _require_text(value: str, field_name: str) -> None:
    if not value or not value.strip():
        raise DomainError(_text("modelos", "campo_vacio", campo=field_name))


def _require_timezone(moment: datetime, field_name: str) -> None:
    """Toda marca de tiempo se almacena en ISO 8601 con zona horaria (RNF-I18N-04)."""
    if moment.tzinfo is None or moment.tzinfo.utcoffset(moment) is None:
        raise DomainError(_text("modelos", "sin_zona_horaria", campo=field_name, momento=moment))


# ─────────────────────────────── variable ───────────────────────────────


@dataclass(frozen=True, slots=True)
class Variable:
    """Una columna del conjunto de datos, con su escala de medida declarada.

    Los recuentos de valores válidos y ausentes no se reciben: se derivan de
    ``values``. Si se aceptaran como parámetro, nada impediría construir una
    variable que dijera tener 24 válidos sobre 20 celdas.
    """

    name: str
    """Nombre de la columna. Único dentro del conjunto de datos (RF-DAT-03)."""

    scale: Scale
    """Escala de medida, declarada o inferida (RF-TIP-01)."""

    values: tuple[CellValue, ...]
    """Valores de la columna, en el orden de las filas. ``None`` es ausente."""

    unit: str | None = None
    """Unidad de medida, cuando la variable la tiene. Solo informativa."""

    categories: tuple[str, ...] | None = None
    """Orden declarado de las categorías, obligatorio en escala ordinal (RF-TIP-05).

    El sistema nunca lo infiere: «bajo, medio, alto» no es deducible de los datos
    y el orden alfabético daría «alto, bajo, medio», que es sencillamente falso.
    Lo declara el usuario al marcar la variable como ordinal (RF-TIP-03).
    """

    discrete: bool = False
    """Si una variable métrica es discreta (RF-TIP-06).

    Solo sirve para elegir entre tabla de frecuencias por valores distintos o
    por intervalos de clase. No interviene en ningún otro cálculo.
    """

    identifier: bool = False
    """Si la variable es un identificador y queda fuera del análisis (RF-TIP-02).

    Se infiere en una variable de texto con más de 15 valores distintos, como un
    nombre o un código de matrícula, y el usuario puede quitarla o ponerla. Solo
    marca variables nominales: las demás escalas las declara el usuario para
    analizarlas.
    """

    valid_n: int = field(init=False)
    """Número de valores no ausentes. Derivado de ``values``."""

    missing_n: int = field(init=False)
    """Número de valores ausentes. Derivado de ``values``."""

    _derived: dict[str, object] = field(default_factory=dict, init=False, repr=False, compare=False)
    """Lo ya calculado a partir de ``values``: véase :meth:`derived`."""

    def __post_init__(self) -> None:
        _require_text(self.name, _text("modelos", "campo_nombre_de_variable"))
        object.__setattr__(self, "values", tuple(self.values))
        if self.categories is not None:
            object.__setattr__(self, "categories", tuple(self.categories))

        self._check_ordinal_categories()
        if self.identifier and self.scale is not Scale.NOMINAL:
            raise DomainError(
                _text(
                    "modelos",
                    "identificador_no_nominal",
                    nombre=self.name,
                    escala=self.scale.value,
                )
            )

        if self.scale is Scale.METRIC and not finite_numbers(self.values):
            for index, value in enumerate(self.values):
                if value is None:
                    continue
                if not _is_number(value):
                    raise DomainError(
                        _text(
                            "modelos",
                            "valor_no_numerico",
                            nombre=self.name,
                            valor=value,
                            posicion=index,
                        )
                    )
                try:
                    number = float(value)
                except OverflowError:
                    raise DomainError(
                        _text(
                            "modelos",
                            "entero_sin_doble_precision",
                            nombre=self.name,
                            posicion=index,
                            cifras=len(str(abs(int(value)))),
                        )
                    ) from None
                if not _is_finite(number):
                    raise DomainError(
                        _text(
                            "modelos",
                            "valor_no_finito",
                            nombre=self.name,
                            valor=value,
                            posicion=index,
                        )
                    )

        valid = len(self.values) - self.values.count(None)
        object.__setattr__(self, "valid_n", valid)
        object.__setattr__(self, "missing_n", len(self.values) - valid)

    def _check_ordinal_categories(self) -> None:
        """Una variable ordinal sin orden declarado no es una variable ordinal.

        Sin el orden, cualquier tabla de frecuencias o medida de posición saldría
        ordenada alfabéticamente, que es justo lo que RF-FRE-06 prohíbe. Es
        preferible impedir la construcción que producir una tabla plausible y
        equivocada (PR-3).
        """
        if self.scale is not Scale.ORDINAL:
            if self.categories is not None:
                raise DomainError(
                    _text("modelos", "orden_sin_ordinal", nombre=self.name, escala=self.scale.value)
                )
            return

        if not self.categories:
            raise DomainError(_text("modelos", "ordinal_sin_orden", nombre=self.name))
        if len(set(self.categories)) != len(self.categories):
            raise DomainError(_text("modelos", "orden_repetido", nombre=self.name))
        declared = set(self.categories)
        observed = {value for value in self.values if value is not None}
        missing = sorted(str(value) for value in observed - declared)
        if missing:
            raise DomainError(
                _text("modelos", "categorias_no_declaradas", nombre=self.name, categorias=missing)
            )

    @property
    def n_rows(self) -> int:
        """Número de filas, válidas y ausentes incluidas."""
        return len(self.values)

    def category_order(self) -> tuple[str, ...]:
        """Categorías en el orden declarado por el usuario.

        Raises:
            DomainError: si la variable no es ordinal.
        """
        if self.scale is not Scale.ORDINAL or self.categories is None:
            raise DomainError(_text("modelos", "sin_orden_declarado", nombre=self.name))
        return self.categories

    def derived[T](self, key: str, compute: Callable[[], T]) -> T:
        """Lo que se deriva de ``values``, calculado la primera vez que se pide.

        La variable es inmutable, así que lo derivado de sus valores no cambia y puede
        guardarse con ella. Un análisis de 20 medidas sobre 100 000 filas sacaba los valores
        numéricos 22 veces y los ordenaba 14 (Tabla 21). Lo guardado no forma parte de la
        igualdad, del hash ni de la representación, y dura lo que dura la variable.

        Args:
            key: qué se deriva; la misma clave debe calcularse siempre de la misma forma.
            compute: cómo calcularlo, si aún no se ha hecho.
        """
        try:
            return cast("T", self._derived[key])
        except KeyError:
            value = self._derived[key] = compute()
            return value

    def valid_values(self) -> tuple[Scalar, ...]:
        """Valores no ausentes, en el orden original."""
        return self.derived(
            "valid_values", lambda: tuple(value for value in self.values if value is not None)
        )

    def numeric_values(self) -> tuple[float, ...]:
        """Valores numéricos no ausentes.

        Raises:
            DomainError: si la variable no es de escala métrica. Pedir los
                valores numéricos de una variable nominal es un error de
                programación, no una entrada inválida del usuario.
        """
        if self.scale is not Scale.METRIC:
            raise DomainError(
                _text("modelos", "sin_valores_numericos", nombre=self.name, escala=self.scale.value)
            )
        return self.derived(
            "numeric_values",
            lambda: tuple(float(value) for value in self.values if value is not None),
        )


# ─────────────────────────────── conjunto de datos ───────────────────────────────


@dataclass(frozen=True, slots=True)
class Dataset:
    """Un conjunto de datos rectangular con sus variables tipificadas."""

    id: str
    """Identificador. Cadena, no ObjectId: el núcleo no conoce la base de datos."""

    name: str
    """Nombre que el usuario da al conjunto."""

    source: Source
    """Procedencia: entrada manual o importación."""

    variables: tuple[Variable, ...]
    """Columnas, en el orden en que se presentan. Todas con el mismo número de filas."""

    created_at: datetime
    """Momento de creación, con zona horaria."""

    expires_at: datetime | None = None
    """Caducidad de la sesión anónima (RF-SES-02). ``None`` si el conjunto está guardado."""

    def __post_init__(self) -> None:
        _require_text(self.id, _text("modelos", "campo_identificador_del_conjunto"))
        _require_text(self.name, _text("modelos", "campo_nombre_del_conjunto"))
        object.__setattr__(self, "variables", tuple(self.variables))
        _require_timezone(self.created_at, "created_at")

        names = [variable.name for variable in self.variables]
        duplicated = sorted({name for name in names if names.count(name) > 1})
        if duplicated:
            raise DomainError(_text("modelos", "variables_repetidas", nombres=duplicated))

        row_counts = {variable.n_rows for variable in self.variables}
        if len(row_counts) > 1:
            detail = {variable.name: variable.n_rows for variable in self.variables}
            raise DomainError(_text("modelos", "conjunto_no_rectangular", filas=detail))

        if self.expires_at is not None:
            _require_timezone(self.expires_at, "expires_at")
            if self.expires_at <= self.created_at:
                raise DomainError(_text("modelos", "caducidad_anterior"))

    @property
    def n_rows(self) -> int:
        """Número de filas del conjunto. Cero si aún no tiene columnas."""
        return self.variables[0].n_rows if self.variables else 0

    @property
    def n_variables(self) -> int:
        """Número de columnas."""
        return len(self.variables)

    def variable(self, name: str) -> Variable:
        """Devuelve una variable por su nombre.

        Raises:
            DomainError: si no existe. El mensaje enumera las disponibles, que
                es lo que hace falta para corregir el error.
        """
        for variable in self.variables:
            if variable.name == name:
                return variable
        available = sorted(v.name for v in self.variables)
        raise DomainError(
            _text("modelos", "variable_inexistente", nombre=name, disponibles=available)
        )

    def variables_with_scale(self, scale: Scale) -> tuple[Variable, ...]:
        """Variables de una escala concreta, para agrupar el selector (RF-IUS-04)."""
        return tuple(variable for variable in self.variables if variable.scale is scale)


# ─────────────────────────────── opciones de cálculo ───────────────────────────────


@dataclass(frozen=True, slots=True)
class CalcOptions:
    """Convenios de cálculo aplicables a un análisis. Tabla 17 de la ERS.

    Los valores por defecto son los que coinciden con las herramientas más
    extendidas, de modo que quien compare con una hoja de cálculo obtenga los
    mismos números sin tener que cambiar nada. No son arbitrarios y no deben
    cambiarse sin recalcular el Anexo B.
    """

    variance_basis: VarianceBasis = VarianceBasis.SAMPLE
    """Base de la varianza y la desviación típica. Por defecto, muestral (n − 1)."""

    quantile_type: QuantileType = QuantileType.TYPE_7
    """Método de cuantil. Por defecto, Hyndman-Fan tipo 7."""

    binning_rule: BinningRule = BinningRule.POW2
    """Regla de intervalos del histograma. Por defecto, 2^k ≥ n."""

    outlier_factor: float | None = 1.5
    """Factor del criterio de Tukey para los vallados. Por defecto, 1.5 × RIC.

    ``None`` desactiva la detección de valores atípicos, que es una de las
    alternativas que admite la Tabla 17.
    """

    decimals: int = 3
    """Decimales en la presentación. El cálculo interno nunca redondea."""

    def __post_init__(self) -> None:
        if self.outlier_factor is not None and (
            not _is_number(self.outlier_factor) or self.outlier_factor <= 0
        ):
            raise DomainError(
                _text("modelos", "factor_de_atipicos_invalido", factor=self.outlier_factor)
            )
        if not isinstance(self.decimals, int) or isinstance(self.decimals, bool):
            raise DomainError(_text("modelos", "decimales_no_enteros", decimales=self.decimals))
        if not 0 <= self.decimals <= 10:
            raise DomainError(_text("modelos", "decimales_fuera_de_rango", decimales=self.decimals))

    def describe(self) -> str:
        """Resumen legible del convenio vigente, para mostrarlo de forma permanente.

        Materializa RF-IUS-03, que exige que el usuario vea en todo momento con
        qué convenio se está calculando. Ejemplo:
        ``muestral (n − 1) · cuartil tipo 7 · regla 2^k · 1.5·RIC · 3 decimales``.
        """
        basis = _text(
            "modelos",
            "convenio_base_muestral"
            if self.variance_basis is VarianceBasis.SAMPLE
            else "convenio_base_poblacional",
        )
        binning = {
            BinningRule.POW2: "convenio_regla_2k",
            BinningRule.FREEDMAN_DIACONIS: "convenio_regla_freedman_diaconis",
            BinningRule.MANUAL: "convenio_intervalos_manuales",
        }
        factor = (
            _text("modelos", "convenio_sin_atipicos")
            if self.outlier_factor is None
            else _text("modelos", "convenio_factor_atipicos", factor=self.outlier_factor)
        )
        return _text(
            "modelos",
            "convenio",
            base=basis,
            cuartil=self.quantile_type.value,
            regla=_text("modelos", binning[self.binning_rule]),
            atipicos=factor,
            decimales=self.decimals,
        )


# ─────────────────────────────── explicación y resultado ───────────────────────────────


@dataclass(frozen=True, slots=True)
class QuantileInterpolation:
    """Dónde cae un cuantil métrico y entre qué dos valores ordenados se interpola (RF-EXP-04).

    Son los datos del propio cálculo, no una reconstrucción: con ellos se reproduce el valor,
    ``lower_value + fraction × (upper_value − lower_value)``. Los rangos son de base 1, como en
    la sustitución: el rango 18 es x₍18₎, la decimoctava observación ordenada. Cuando la posición
    es exacta no interviene un segundo valor, y los dos extremos coinciden.
    """

    order: float
    """El orden p del cuantil, entre 0 y 1."""

    formula_position: float
    """La posición h que da la fórmula del convenio (Anexo A.3)."""

    position: float
    """La posición efectiva: la de la fórmula, recortada a [1, n] si cae fuera."""

    lower_rank: int
    """⌊h⌋: el rango del valor inferior."""

    lower_value: float
    upper_rank: int
    """⌊h⌋ + 1, o ⌊h⌋ si la posición es exacta."""

    upper_value: float
    fraction: float
    """h − ⌊h⌋: el peso del valor superior."""

    def __post_init__(self) -> None:
        if not 0 <= self.order <= 1:
            raise DomainError(_text("modelos", "orden_de_cuantil", orden=self.order))
        if not 1 <= self.lower_rank <= self.upper_rank or not 0 <= self.fraction < 1:
            raise DomainError(_text("modelos", "interpolacion_invalida"))
        if (self.fraction == 0) != (self.lower_rank == self.upper_rank):
            raise DomainError(_text("modelos", "posicion_exacta_interpolada"))

    @property
    def clipped(self) -> bool:
        """Si la posición de la fórmula cayó fuera de [1, n] y se recortó."""
        return self.formula_position != self.position


@dataclass(frozen=True, slots=True)
class OrdinalQuantileStep:
    """El cuantil de una ordinal: la frecuencia relativa acumulada que alcanza el orden p (RF-EXP-04).

    Anexo A.3, tipo 1 de Hyndman y Fan, sin interpolar.
    """

    order: float
    """El orden p del cuantil, entre 0 y 1."""

    position: int
    """⌈np⌉, o 1 si p = 0: el número de orden de la observación elegida."""

    category: str
    """La primera categoría, en el orden declarado, cuya frecuencia relativa acumulada alcanza p."""

    cumulative_relative: float
    """La frecuencia relativa acumulada H de esa categoría."""

    boundary_with: str | None
    """La siguiente categoría observada, si H vale p exactamente y el resultado queda en el límite
    entre las dos; ``None`` si no hay límite."""

    def __post_init__(self) -> None:
        if not 0 <= self.order <= 1:
            raise DomainError(_text("modelos", "orden_de_cuantil", orden=self.order))
        if self.position < 1:
            raise DomainError(_text("modelos", "numero_de_orden"))
        _require_text(self.category, "OrdinalQuantileStep.category")


QuantileStep = QuantileInterpolation | OrdinalQuantileStep
"""Lo que el panel de explicación muestra de una medida basada en la ordenación (RF-EXP-04)."""


@dataclass(frozen=True, slots=True)
class Explanation:
    """Por qué el sistema ha devuelto ese valor y con qué método.

    Es la respuesta directa al problema que origina el proyecto: si la crítica a
    la IA generativa es que no se puede saber cómo llegó al resultado, la
    herramienta que la sustituye tiene la obligación de mostrarlo.

    Todos los campos obligatorios se exigen no vacíos. Una explicación a medias
    no cumple RF-EXP-02, y dejarla pasar en la construcción significaría
    descubrirlo en la interfaz, cuando ya es tarde.
    """

    definition: str
    """La medida en lenguaje llano, sin jerga."""

    formula_latex: str
    """La fórmula del Anexo A, en LaTeX."""

    convention: str
    """El convenio aplicado, en texto legible."""

    substitution: str
    """La sustitución numérica con los valores concretos del conjunto."""

    reference: str
    """La referencia bibliográfica del Anexo A."""

    alternative: str | None = None
    """Qué valor se habría obtenido con el convenio alternativo (RF-EXP-05).

    Opcional porque no toda medida tiene convenio alternativo: la media no
    depende de ninguno.
    """

    quantile_step: QuantileStep | None = None
    """En la mediana, los cuartiles y los percentiles, la posición calculada y los valores entre
    los que se interpola o, en escala ordinal, la frecuencia acumulada que alcanza p (RF-EXP-04).

    La sustitución ya los escribe; aquí van como datos para que el panel los muestre aparte sin
    tener que leerlos del texto.
    """

    def __post_init__(self) -> None:
        for field_name in (
            "definition",
            "formula_latex",
            "convention",
            "substitution",
            "reference",
        ):
            _require_text(getattr(self, field_name), f"Explanation.{field_name}")


@dataclass(frozen=True, slots=True)
class Result:
    """El valor de una medida, junto con todo lo necesario para auditarlo.

    ``explanation`` no tiene valor por defecto: es imposible construir un
    resultado sin ella. Es la traducción a código del principio PR-2.
    """

    key: str
    """Clave técnica de la medida, por ejemplo ``mean`` o ``q3``."""

    label: str
    """Nombre de la medida tal y como se muestra al usuario."""

    value: ResultValue
    """Valor calculado. ``None`` si la medida no es calculable."""

    explanation: Explanation
    """Fórmula, convenio y sustitución numérica. Obligatoria."""

    used_n: int
    """Número de valores válidos empleados (RF-CAL-09)."""

    missing_n: int
    """Número de valores omitidos por estar ausentes (RF-CAL-09)."""

    warnings: tuple[str, ...] = ()
    """Advertencias que no impiden el cálculo, como n < 5 (RF-CAL-10)."""

    not_computable_reason: str | None = None
    """Por qué la medida no es calculable, cuando ``value`` es ``None`` (RF-CAL-12)."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo el resultado. Constante única del paquete."""

    def __post_init__(self) -> None:
        _require_text(self.key, "Result.key")
        _require_text(self.label, "Result.label")
        object.__setattr__(self, "warnings", tuple(self.warnings))

        if self.used_n < 0 or self.missing_n < 0:
            raise DomainError(
                _text(
                    "modelos",
                    "recuentos_negativos",
                    validos=self.used_n,
                    omitidos=self.missing_n,
                )
            )

        # «No calculable» y «sin motivo» no pueden darse a la vez en ninguna
        # dirección: un None sin explicación es exactamente el error que
        # RF-CAL-12 prohíbe, y un motivo con valor confunde a quien lo lea.
        if self.value is None and not self.not_computable_reason:
            raise DomainError(_text("modelos", "no_calculable_sin_motivo", clave=self.key))
        if self.value is not None and self.not_computable_reason:
            raise DomainError(_text("modelos", "valor_con_motivo", clave=self.key))

    @property
    def is_computable(self) -> bool:
        """``True`` si la medida pudo calcularse."""
        return self.value is not None


# ─────────────────────────────── tabla de frecuencias ───────────────────────────────


class FrequencyMode(StrEnum):
    """Cómo se han formado las clases de una tabla de frecuencias."""

    BY_VALUE = "by_value"
    """Una clase por valor distinto: nominales, ordinales y métricas discretas."""

    BY_INTERVAL = "by_interval"
    """Clases agrupadas en intervalos: métricas continuas."""


@dataclass(frozen=True, slots=True)
class FrequencyClass:
    """Una fila de la tabla de frecuencias."""

    label: str
    """Etiqueta legible: la categoría, o el intervalo con su notación de cierre."""

    absolute: int
    """Frecuencia absoluta fᵢ: cuántas observaciones caen en la clase."""

    relative: float
    """Frecuencia relativa hᵢ = fᵢ / n, con toda su precisión."""

    cumulative_absolute: int
    """Frecuencia absoluta acumulada Fᵢ."""

    cumulative_relative: float
    """Frecuencia relativa acumulada Hᵢ, con toda su precisión."""

    lower: float | None = None
    """Límite inferior del intervalo. ``None`` en el modo por valores."""

    upper: float | None = None
    """Límite superior del intervalo. ``None`` en el modo por valores."""

    midpoint: float | None = None
    """Marca de clase (Lᵢ + Uᵢ)/2. ``None`` en el modo por valores."""


@dataclass(frozen=True, slots=True)
class FrequencyTable:
    """Distribución de frecuencias de una variable. Anexo A.4 de la ERS.

    No es un :class:`Result`: la Figura 3 la modela aparte, porque su valor no
    es un número sino una tabla. Lleva explicación propia por el mismo motivo
    que los resultados (PR-2): sin ella, nadie podría saber de dónde salieron
    los intervalos.
    """

    variable_name: str
    """Variable sobre la que se ha construido."""

    mode: FrequencyMode
    """Por valores distintos o por intervalos de clase."""

    classes: tuple[FrequencyClass, ...]
    """Filas de la tabla, en el orden en que deben presentarse."""

    valid_n: int
    """Observaciones válidas sobre las que se ha construido."""

    missing_n: int
    """Observaciones omitidas por estar ausentes."""

    explanation: Explanation
    """Cómo se han formado las clases y con qué convenio."""

    binning_rule: BinningRule | None = None
    """Regla aplicada. ``None`` en el modo por valores, donde no hay intervalos."""

    class_width: float | None = None
    """Amplitud de clase efectiva. ``None`` en el modo por valores."""

    lower_bound: float | None = None
    """Límite inferior de la primera clase. ``None`` en el modo por valores."""

    warnings: tuple[str, ...] = ()
    """Advertencias que no impiden construir la tabla."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo la tabla (RF-OUT-04)."""

    def __post_init__(self) -> None:
        _require_text(self.variable_name, "FrequencyTable.variable_name")
        object.__setattr__(self, "classes", tuple(self.classes))
        object.__setattr__(self, "warnings", tuple(self.warnings))

        total = sum(item.absolute for item in self.classes)
        if total != self.valid_n:
            raise DomainError(
                _text(
                    "modelos",
                    "tabla_descuadrada",
                    variable=self.variable_name,
                    casos=total,
                    validos=self.valid_n,
                )
            )

    @property
    def n_classes(self) -> int:
        """Número de filas de la tabla."""
        return len(self.classes)

    def rounded_relative_sum(self, decimals: int) -> float:
        """Suma de las frecuencias relativas después de redondearlas.

        Puede no valer exactamente 1: con los datos del Anexo B.5 da 0.9999.
        """
        return round(sum(round(item.relative, decimals) for item in self.classes), decimals)

    def rounding_note(self, decimals: int) -> str | None:
        """Constancia del ajuste por redondeo que exige RF-FRE-07.

        Devuelve ``None`` cuando las frecuencias relativas redondeadas ya suman
        exactamente 1 y no hace falta advertir de nada.
        """
        total = self.rounded_relative_sum(decimals)
        if total == 1.0:
            return None
        return _text("modelos", "nota_de_redondeo", decimales=decimals, suma=total, uno=1.0)


# ─────────────────────────────── diagrama de caja ───────────────────────────────


@dataclass(frozen=True, slots=True)
class BoxPlot:
    """Elementos del diagrama de caja. Anexo A.5 de la ERS.

    Como la tabla de frecuencias, no es un :class:`Result`: su valor no es un
    número sino un conjunto de posiciones. Lleva explicación propia por el mismo
    motivo (PR-2).

    La distinción entre vallado y bigote es la que más se equivoca al
    implementar: el **vallado** es el umbral calculado, ``Q1 − k·RIC``; el
    **bigote** llega hasta el dato observado más extremo que queda dentro de él.
    Con los datos del Anexo B el vallado inferior vale 44.75 y el bigote 59.
    """

    variable_name: str
    """Variable sobre la que se ha calculado."""

    q1: float
    """Primer cuartil, con el método de cuantil activo."""

    median: float
    """Segundo cuartil. No depende del método."""

    q3: float
    """Tercer cuartil, con el método de cuantil activo."""

    iqr: float
    """Rango intercuartílico Q3 − Q1."""

    lower_whisker: float
    """Dato observado más bajo que queda dentro del vallado inferior."""

    upper_whisker: float
    """Dato observado más alto que queda dentro del vallado superior."""

    valid_n: int
    """Observaciones válidas empleadas."""

    missing_n: int
    """Observaciones omitidas por estar ausentes."""

    explanation: Explanation
    """Cómo se han obtenido los vallados y con qué convenio."""

    lower_fence: float | None = None
    """Umbral ``Q1 − k·RIC``. ``None`` si la detección está desactivada."""

    upper_fence: float | None = None
    """Umbral ``Q3 + k·RIC``. ``None`` si la detección está desactivada."""

    outliers: tuple[float, ...] = ()
    """Valores fuera de los vallados, ordenados. No se excluyen de ningún cálculo."""

    outlier_factor: float | None = 1.5
    """Factor aplicado, o ``None`` si la detección estaba desactivada."""

    warnings: tuple[str, ...] = ()
    """Advertencias que no impiden el cálculo."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo el resultado (RF-OUT-04)."""

    def __post_init__(self) -> None:
        _require_text(self.variable_name, "BoxPlot.variable_name")
        object.__setattr__(self, "outliers", tuple(self.outliers))
        object.__setattr__(self, "warnings", tuple(self.warnings))

        if not self.q1 <= self.median <= self.q3:
            raise DomainError(
                _text(
                    "modelos",
                    "cuartiles_desordenados",
                    variable=self.variable_name,
                    q1=self.q1,
                    mediana=self.median,
                    q3=self.q3,
                )
            )
        if not math.isclose(self.iqr, self.q3 - self.q1, rel_tol=1e-12, abs_tol=1e-12):
            raise DomainError(
                _text(
                    "modelos",
                    "ric_incoherente",
                    variable=self.variable_name,
                    ric=self.iqr,
                    diferencia=self.q3 - self.q1,
                )
            )
        if not self.lower_whisker <= self.q1 or not self.q3 <= self.upper_whisker:
            raise DomainError(
                _text(
                    "modelos",
                    "bigotes_dentro_de_la_caja",
                    variable=self.variable_name,
                    inferior=self.lower_whisker,
                    superior=self.upper_whisker,
                    q1=self.q1,
                    q3=self.q3,
                )
            )
        if list(self.outliers) != sorted(self.outliers):
            raise DomainError(
                _text("modelos", "atipicos_desordenados", variable=self.variable_name)
            )


@dataclass(frozen=True, slots=True)
class OrdinalBoxPlot:
    """Elementos del diagrama de caja de una variable ordinal. Anexo A.5.

    Es un tipo aparte de :class:`BoxPlot` a propósito: no tiene rango
    intercuartílico, vallados ni valores atípicos, porque los tres exigen restar
    categorías y la Tabla 16 no lo admite. Lo que no tiene sentido no se puede ni
    construir (PR-3).
    """

    variable_name: str
    """Variable sobre la que se ha calculado."""

    categories: tuple[str, ...]
    """Orden declarado de las categorías, vacías incluidas, para dibujar el eje."""

    q1: str
    """Primer cuartil, por el método tipo 1."""

    median: str
    """Mediana, por el método tipo 1."""

    q3: str
    """Tercer cuartil, por el método tipo 1."""

    lower_whisker: str
    """Categoría mínima observada."""

    upper_whisker: str
    """Categoría máxima observada."""

    valid_n: int
    """Observaciones válidas empleadas."""

    missing_n: int
    """Observaciones omitidas por estar ausentes."""

    explanation: Explanation
    """Cómo se han obtenido los cuartiles y los bigotes."""

    warnings: tuple[str, ...] = ()
    """Advertencias, empezando por la de la Tabla 18 para la escala ordinal."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo el resultado (RF-OUT-04)."""

    def __post_init__(self) -> None:
        _require_text(self.variable_name, "OrdinalBoxPlot.variable_name")
        object.__setattr__(self, "categories", tuple(self.categories))
        object.__setattr__(self, "warnings", tuple(self.warnings))

        elements = (self.lower_whisker, self.q1, self.median, self.q3, self.upper_whisker)
        foreign = [element for element in elements if element not in self.categories]
        if foreign:
            raise DomainError(
                _text(
                    "modelos",
                    "caja_con_categorias_ajenas",
                    variable=self.variable_name,
                    categorias=foreign,
                )
            )
        ranks = [self.categories.index(element) for element in elements]
        if ranks != sorted(ranks):
            raise DomainError(
                _text(
                    "modelos",
                    "caja_desordenada",
                    variable=self.variable_name,
                    elementos=list(elements),
                )
            )


# ─────────────────────────────── tamaño de muestra ───────────────────────────────


def _check_estimate(
    owner: str, parameter: EstimatedParameter, proportion: float | None, std_dev: float | None
) -> None:
    """Una estimación de proporción lleva p; una de media, s. Nunca las dos."""
    if parameter is EstimatedParameter.PROPORTION:
        if proportion is None or std_dev is not None:
            raise DomainError(_text("modelos", "estimacion_de_proporcion", origen=owner))
    elif std_dev is None or proportion is not None:
        raise DomainError(_text("modelos", "estimacion_de_media", origen=owner))


@dataclass(frozen=True, slots=True)
class SampleSizeCalculation:
    """Tamaño de muestra necesario. Casos M-1 a M-4 de la Tabla 19; Anexo A.6.

    Es el cálculo directo de CálculoDeMuestra (Figura 3); el inverso es
    :class:`MarginOfErrorCalculation`. Guarda a la vez el tamaño sin redondear y
    el entero superior, porque RF-MUE-05 exige mostrar los dos.
    """

    parameter: EstimatedParameter
    """Si se estima una proporción o una media."""

    confidence: float
    """Nivel de confianza, entre 0.50 y 0.999 (RF-MUE-02)."""

    z: float
    """Puntuación z empleada, que se muestra junto al resultado (RF-MUE-04)."""

    margin_of_error: float
    """Margen de error pedido, E."""

    n0: float
    """Tamaño para población infinita, sin redondear."""

    unrounded_n: float
    """Tamaño sin redondear: ``n0``, o el corregido si se indicó la población."""

    n: int
    """Tamaño exigido: el entero superior de ``unrounded_n`` (RF-MUE-05)."""

    explanation: Explanation
    """Fórmula, convenio y sustitución numérica completa (CU-07)."""

    proportion: float | None = None
    """Proporción estimada p, en las estimaciones de proporción."""

    std_dev: float | None = None
    """Desviación típica estimada s, en las estimaciones de media."""

    population_size: int | None = None
    """Tamaño N de la población. Sin él se trata como infinita y no se corrige."""

    fpc: float | None = None
    """Factor √[(N − n)/(N − 1)] con el tamaño exigido. Solo con población."""

    warnings: tuple[str, ...] = ()
    """Advertencias que no impiden el cálculo, como la de RF-MUE-07."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo el resultado (RF-OUT-04)."""

    @property
    def fpc_applied(self) -> bool:
        """Si se aplicó la corrección por población finita (RF-MUE-06).

        Se deriva de ``population_size`` en lugar de guardarse aparte, para que
        no pueda contradecirlo.
        """
        return self.population_size is not None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", tuple(self.warnings))
        _check_estimate("SampleSizeCalculation", self.parameter, self.proportion, self.std_dev)

        if self.n != math.ceil(self.unrounded_n):
            raise DomainError(
                _text(
                    "modelos",
                    "tamano_sin_redondear",
                    sin_redondear=self.unrounded_n,
                    recibido=self.n,
                )
            )
        if self.population_size is None:
            if self.fpc is not None or self.unrounded_n != self.n0:
                raise DomainError(_text("modelos", "correccion_sin_poblacion"))
        else:
            if self.fpc is None:
                raise DomainError(_text("modelos", "poblacion_sin_factor"))
            if self.unrounded_n > self.n0:
                raise DomainError(
                    _text(
                        "modelos",
                        "correccion_que_aumenta",
                        corregido=self.unrounded_n,
                        sin_corregir=self.n0,
                    )
                )


@dataclass(frozen=True, slots=True)
class MarginOfErrorCalculation:
    """Margen de error alcanzable con un tamaño de muestra dado. Caso M-5; Anexo A.6.

    Es el cálculo inverso de CálculoDeMuestra (Figura 3, ``margenDeError(n)``).
    """

    parameter: EstimatedParameter
    """Si se estima una proporción o una media."""

    confidence: float
    """Nivel de confianza, entre 0.50 y 0.999 (RF-MUE-02)."""

    z: float
    """Puntuación z empleada (RF-MUE-04)."""

    sample_size: int
    """Tamaño de muestra disponible."""

    margin_of_error: float
    """Margen de error alcanzable, E. Vale cero en un censo."""

    explanation: Explanation
    """Fórmula, convenio y sustitución numérica completa (CU-07)."""

    proportion: float | None = None
    """Proporción estimada p, en las estimaciones de proporción."""

    std_dev: float | None = None
    """Desviación típica estimada s, en las estimaciones de media."""

    population_size: int | None = None
    """Tamaño N de la población. Sin él se trata como infinita."""

    fpc: float | None = None
    """Factor √[(N − n)/(N − 1)] aplicado al margen. Solo con población."""

    warnings: tuple[str, ...] = ()
    """Advertencias que no impiden el cálculo."""

    engine_version: str = ENGINE_VERSION
    """Versión del motor que produjo el resultado (RF-OUT-04)."""

    @property
    def fpc_applied(self) -> bool:
        """Si se aplicó la corrección por población finita."""
        return self.population_size is not None

    def __post_init__(self) -> None:
        object.__setattr__(self, "warnings", tuple(self.warnings))
        _check_estimate("MarginOfErrorCalculation", self.parameter, self.proportion, self.std_dev)
        if self.margin_of_error < 0:
            raise DomainError(_text("modelos", "margen_negativo", margen=self.margin_of_error))
