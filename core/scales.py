"""Tipificación de variables: leer las celdas de una columna con una escala, y cambiarla.

RF-TIP-01 a RF-TIP-07, con RF-DAT-06 y RF-DAT-07.

Una columna guarda sus celdas tal como se escribieron o importaron. Tipificarla es leerlas
con una escala de medida: la que se infiere al cargar los datos (RF-TIP-01, RF-TIP-02,
:mod:`core.inference`) o la que declara el usuario. La ordinal solo se declara, y con ella
el orden de las categorías (RF-TIP-03, RF-TIP-05).

**Celdas incompatibles** (RF-DAT-07). Una celda que no encaja en la escala no impide nada:
se señala con su motivo y no se usa en ningún cálculo, igual que una vacía. En una
variable métrica, un texto; en una ordinal, una categoría que no figura en el orden
declarado. Así el usuario puede cambiar la escala en todo momento (RF-TIP-04) sin que el
cambio falle por los datos: el cambio de Facultad a métrica deja sus 24 textos señalados y
ningún valor válido, y lo que se pida de ella no es calculable, con su motivo.

**Entrada con coma decimal** (RF-DAT-05). Lo que se escribe o se pega en la rejilla llega
como texto, y un número puede llevar punto o coma decimal: «74,5» es 74.5. Una columna
cuyos textos son todos números se infiere métrica, y en una métrica esos textos se leen como
números. Sin separador de miles: «1.234,5» no es un número. En una columna nominal u
ordinal los textos se conservan tal como se escribieron, así que «01» no pierde su cero.

**Recuentos** (RF-TIP-07). Válidos, vacíos, incompatibles y, en las categóricas,
categorías distintas. Los resultados de las medidas cuentan como omitidos tanto los vacíos
como los incompatibles, porque ninguno se usa.

**Cambio de tipificación** (RF-TIP-04). :func:`retype` vuelve a leer las celdas con la
nueva tipificación, recalcula lo que el análisis había pedido y sigue siendo aplicable, y
retira con su motivo lo que deja de serlo, sean medidas o gráficos. Cuando no se sabe qué se
había pedido, :func:`withdrawn_by_change` dice qué medidas y qué gráficos, de los que
admitía la variable, deja de admitir.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from core.analysis import DEFAULT_OPTIONS, AnalysisEntry, MeasureSelection, analyze
from core.compatibility import (
    Admission,
    Rejection,
    admitted_charts,
    admitted_measures,
    check_chart,
    check_measure,
    scale_name,
)
from core.inference import infer_scale
from core.models import (
    CalcOptions,
    CellValue,
    ChartType,
    DomainError,
    LineOrder,
    Scalar,
    Scale,
    Variable,
    finite_numbers,
)

__all__ = [
    "ChartChoice",
    "Incompatibility",
    "IncompatibilityKind",
    "Retyping",
    "TypedVariable",
    "Typing",
    "Withdrawals",
    "category_text",
    "infer_typing",
    "parse_decimal",
    "retype",
    "type_variable",
    "withdrawn_by_change",
]


# ─────────────────────────────── tipificación ───────────────────────────────


@dataclass(frozen=True, slots=True)
class Typing:
    """Cómo se leen las celdas de una variable: su escala y lo que la acompaña."""

    scale: Scale
    categories: tuple[str, ...] | None = None
    """Orden declarado de las categorías, de menor a mayor. Solo en la escala ordinal."""

    discrete: bool = False
    """Si una variable métrica es discreta (RF-TIP-06)."""

    identifier: bool = False
    """Si la variable queda fuera del análisis por ser un identificador (RF-TIP-02)."""

    def __post_init__(self) -> None:
        if self.categories is not None:
            object.__setattr__(self, "categories", tuple(self.categories))
        if self.scale is Scale.ORDINAL:
            if not self.categories:
                raise DomainError(
                    "Una variable ordinal necesita el orden de sus categorías: el sistema no "
                    "lo infiere de los datos (RF-TIP-03)."
                )
            if len(set(self.categories)) != len(self.categories):
                raise DomainError("El orden declarado repite alguna categoría.")
        elif self.categories is not None:
            raise DomainError(
                "Solo una variable ordinal declara el orden de sus categorías, y esta es "
                f"{scale_name(self.scale)}."
            )
        if self.identifier and self.scale is not Scale.NOMINAL:
            raise DomainError(
                "Solo una variable nominal puede marcarse como identificador, y esta es "
                f"{scale_name(self.scale)}."
            )

    def changed(
        self,
        *,
        scale: Scale | None = None,
        categories: Sequence[str] | None = None,
        discrete: bool | None = None,
        identifier: bool | None = None,
    ) -> Typing:
        """La tipificación con los cambios indicados; lo que se deja en ``None`` no cambia.

        Dos consecuencias no se piden, se derivan: una variable que deja de ser ordinal
        pierde su orden de categorías, y una que deja de ser nominal pierde la marca de
        identificador, que solo existe en la escala nominal.
        """
        new_scale = self.scale if scale is None else scale
        if categories is not None:
            new_categories: tuple[str, ...] | None = tuple(categories)
        elif new_scale is Scale.ORDINAL:
            new_categories = self.categories
        else:
            new_categories = None
        if identifier is None:
            identifier = self.identifier and new_scale is Scale.NOMINAL
        return Typing(
            scale=new_scale,
            categories=new_categories,
            discrete=self.discrete if discrete is None else discrete,
            identifier=identifier,
        )


def infer_typing(cells: Sequence[CellValue]) -> Typing:
    """La tipificación que se infiere de las celdas (RF-TIP-01, RF-TIP-02).

    Un texto que se lee como número cuenta como número (RF-DAT-05).
    """
    if finite_numbers(cells):
        # Solo números: no hay texto que leer ni celda en blanco, y la escala es métrica.
        return Typing(scale=Scale.METRIC)
    values = [_blank_to_none(cell) for cell in cells]
    as_numbers = [_as_number(value) for value in values]
    numeric = all(
        number is not None
        for number, value in zip(as_numbers, values, strict=True)
        if value is not None
    )
    inference = infer_scale(as_numbers if numeric else values)
    return Typing(scale=inference.scale, identifier=inference.identifier)


# ─────────────────────────────── celdas ───────────────────────────────


class IncompatibilityKind(StrEnum):
    """Por qué una celda no encaja en la escala de su variable."""

    NOT_NUMERIC = "not_numeric"
    NOT_REPRESENTABLE = "not_representable"
    UNDECLARED_CATEGORY = "undeclared_category"


@dataclass(frozen=True, slots=True)
class Incompatibility:
    """Una celda que no se usa porque no encaja en la escala (RF-DAT-07)."""

    position: int
    """Posición de la celda en la columna, desde 0."""

    value: Scalar
    kind: IncompatibilityKind
    reason: str


def category_text(value: Scalar) -> str:
    """Cómo se escribe un valor como categoría: 2.0 es «2», 2.5 es «2.5».

    Las categorías declaradas son textos, y en una escala ordinal de números, como una
    escala de acuerdo del 1 al 5, cada celda se compara con ellas por su texto.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 2**53 else repr(value)
    return str(value)


_DECIMAL = re.compile(r"[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+-]?\d+)?")


def parse_decimal(text: str) -> int | float | None:
    """El número que dice un texto con punto o con coma decimal, o ``None`` (RF-DAT-05).

    «74,5» y «74.5» son 74.5, y «62» es el entero 62. No se admiten separadores de miles
    ni valores que no quepan en doble precisión.
    """
    token = text.strip()
    if not _DECIMAL.fullmatch(token):
        return None
    normalized = token.replace(",", ".")
    if re.fullmatch(r"[+-]?\d+", normalized):
        return int(normalized)
    number = float(normalized)
    return number if math.isfinite(number) else None


def _as_number(value: CellValue) -> int | float | None:
    if isinstance(value, str):
        return parse_decimal(value)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value


def _blank_to_none(cell: CellValue) -> CellValue:
    """Una celda en blanco es un valor ausente, también si llega como texto vacío (RF-DAT-06)."""
    if isinstance(cell, str) and not cell.strip():
        return None
    return cell


_FIX_METRIC = "corrija el valor o cambie la escala de la columna"
"""Qué hacer con una celda que no encaja en una métrica (RF-IUS-07): la causa sola no basta."""

_FIX_ORDINAL = "corrija el valor o añada la categoría al orden de la columna"
"""Qué hacer con una categoría que el orden de una ordinal no nombra (RF-IUS-07)."""


def _metric_cell(position: int, value: Scalar) -> tuple[Scalar | None, Incompatibility | None]:
    if isinstance(value, str):
        number = parse_decimal(value)
        if number is not None:
            return number, None
    if isinstance(value, bool) or not isinstance(value, int | float):
        reason = f"«{value}» no es un número, y la variable es métrica: {_FIX_METRIC}."
        return None, Incompatibility(position, value, IncompatibilityKind.NOT_NUMERIC, reason)
    try:
        representable = math.isfinite(float(value))
    except OverflowError:
        representable = False
    if not representable:
        reason = f"El valor no es un número finito que quepa en doble precisión: {_FIX_METRIC}."
        return None, Incompatibility(position, value, IncompatibilityKind.NOT_REPRESENTABLE, reason)
    return value, None


def _ordinal_cell(
    position: int, value: Scalar, categories: tuple[str, ...]
) -> tuple[Scalar | None, Incompatibility | None]:
    text = category_text(value)
    if text in categories:
        return text, None
    reason = f"«{text}» no figura en el orden de categorías declarado: {_FIX_ORDINAL}."
    return None, Incompatibility(position, value, IncompatibilityKind.UNDECLARED_CATEGORY, reason)


# ─────────────────────────────── variable tipificada ───────────────────────────────


@dataclass(frozen=True, slots=True)
class TypedVariable:
    """Las celdas de una columna, su tipificación y la variable que resulta de leerlas."""

    cells: tuple[CellValue, ...]
    """Las celdas tal como se escribieron o importaron."""

    typing: Typing
    inferred: bool
    """Si la tipificación la ha inferido el sistema; ``False`` si la declaró el usuario."""

    variable: Variable
    """La variable con la que se calcula: las celdas vacías e incompatibles, ausentes."""

    incompatible: tuple[Incompatibility, ...]

    @property
    def valid_n(self) -> int:
        """Valores que se usan en los cálculos (RF-TIP-07)."""
        return self.variable.valid_n

    @property
    def empty_n(self) -> int:
        """Celdas vacías (RF-TIP-07)."""
        return self.variable.missing_n - len(self.incompatible)

    @property
    def incompatible_n(self) -> int:
        """Celdas que no encajan en la escala y no se usan (RF-DAT-07)."""
        return len(self.incompatible)

    @property
    def categories_n(self) -> int | None:
        """Categorías distintas de una variable categórica; ``None`` en una métrica (RF-TIP-07)."""
        if self.typing.scale is Scale.METRIC:
            return None
        return len(set(self.variable.valid_values()))


def type_variable(
    name: str,
    cells: Sequence[CellValue],
    typing: Typing | None = None,
    *,
    unit: str | None = None,
    inferred: bool | None = None,
) -> TypedVariable:
    """Lee las celdas de una columna con una tipificación, o con la inferida si no se da.

    ``inferred`` dice si la tipificación la inferió el sistema. Por defecto, solo cuando no
    se da; al leer un conjunto guardado, la tipificación viene dada pero pudo ser inferida.
    """
    cells = tuple(cells)
    inferred = typing is None if inferred is None else inferred
    numeric = finite_numbers(cells)
    if typing is None:
        # Con solo números, infer_typing diría métrica sin mirar más: no se comprueba dos veces.
        typing = Typing(scale=Scale.METRIC) if numeric else infer_typing(cells)

    if typing.scale is Scale.METRIC and numeric:
        # Vía rápida (medida de rendimiento): una columna de números que caben en doble precisión
        # se lee tal cual, sin nada incompatible. Lo demás, celda a celda, que explica cada caso.
        variable = Variable(
            name=name,
            scale=typing.scale,
            values=cells,
            unit=unit,
            categories=typing.categories,
            discrete=typing.discrete,
            identifier=typing.identifier,
        )
        return TypedVariable(cells, typing, inferred, variable, ())

    values: list[CellValue] = []
    incompatible: list[Incompatibility] = []
    for position, cell in enumerate(cells):
        value = _blank_to_none(cell)
        if value is None:
            values.append(None)
            continue
        problem: Incompatibility | None = None
        if typing.scale is Scale.METRIC:
            value, problem = _metric_cell(position, value)
        elif typing.scale is Scale.ORDINAL:
            assert typing.categories is not None
            value, problem = _ordinal_cell(position, value, typing.categories)
        values.append(value)
        if problem is not None:
            incompatible.append(problem)

    variable = Variable(
        name=name,
        scale=typing.scale,
        values=tuple(values),
        unit=unit,
        categories=typing.categories,
        discrete=typing.discrete,
        identifier=typing.identifier,
    )
    return TypedVariable(cells, typing, inferred, variable, tuple(incompatible))


# ─────────────────────────────── cambio de escala (RF-TIP-04) ───────────────────────────────


@dataclass(frozen=True, slots=True)
class ChartChoice:
    """Un gráfico que se había generado de la variable, con lo que decide si procede."""

    chart: ChartType
    grouped: bool = False
    line_order: LineOrder | None = None


@dataclass(frozen=True, slots=True)
class Retyping:
    """Lo que resulta de cambiar la tipificación de una variable (RF-TIP-04)."""

    typed: TypedVariable
    entries: tuple[AnalysisEntry, ...]
    """Lo recalculado: las medidas pedidas que siguen siendo aplicables."""

    withdrawn_measures: tuple[Rejection, ...]
    """Las medidas retiradas, una por medida, con el motivo."""

    withdrawn_charts: tuple[Rejection, ...]
    """Los gráficos retirados, con el motivo."""


def retype(
    typed: TypedVariable,
    typing: Typing,
    *,
    selection: MeasureSelection | None = None,
    charts: Sequence[ChartChoice] = (),
    options: CalcOptions = DEFAULT_OPTIONS,
) -> Retyping:
    """Cambia la tipificación de una variable y dice qué se recalcula y qué se retira.

    Args:
        typed: la variable con su tipificación actual.
        typing: la tipificación nueva, declarada por el usuario.
        selection: lo que el análisis había pedido de la variable.
        charts: los gráficos que se habían generado de ella.
        options: convenios con los que se recalcula.
    """
    new = type_variable(typed.variable.name, typed.cells, typing, unit=typed.variable.unit)
    entries = analyze(new.variable, selection, options) if selection is not None else ()

    kept = tuple(entry for entry in entries if not isinstance(entry.outcome, Rejection))
    # Un percentil pedido con varios órdenes se retira una sola vez.
    withdrawn_measures = tuple(
        {
            entry.key: entry.outcome for entry in entries if isinstance(entry.outcome, Rejection)
        }.values()
    )
    withdrawn_charts = tuple(
        rejection
        for choice in charts
        if (
            rejection := check_chart(
                choice.chart, new.variable, grouped=choice.grouped, line_order=choice.line_order
            )
        )
        is not None
    )
    return Retyping(new, kept, withdrawn_measures, withdrawn_charts)


@dataclass(frozen=True, slots=True)
class Withdrawals:
    """Lo que un cambio de tipificación retira, con el motivo de cada retirada."""

    measures: tuple[Rejection, ...]
    charts: tuple[Rejection, ...]


def withdrawn_by_change(before: TypedVariable, after: TypedVariable) -> Withdrawals:
    """Las medidas y los gráficos que la variable admitía y deja de admitir (RF-TIP-04).

    Es lo que retira un cambio cuando no se sabe qué se había pedido de la variable. Cada
    gráfico se comprueba como estaba generado: las barras y el pastel de una métrica, ya
    agrupados en intervalos; el gráfico de líneas, con un criterio de orden que la nueva
    escala admita. Un identificador no admitía nada, así que desmarcarlo no retira nada.
    """
    if before.variable.identifier:
        return Withdrawals(measures=(), charts=())
    variable = after.variable
    measures = tuple(
        rejection
        for key in admitted_measures(before.variable.scale)
        if (rejection := check_measure(key, variable)) is not None
    )
    charts = tuple(
        rejection
        for chart, admission in admitted_charts(before.variable.scale)
        if (
            rejection := check_chart(
                chart,
                variable,
                grouped=admission is Admission.GROUPED_ONLY,
                line_order=LineOrder.ROW_INDEX,
            )
        )
        is not None
    )
    return Withdrawals(measures=measures, charts=charts)
