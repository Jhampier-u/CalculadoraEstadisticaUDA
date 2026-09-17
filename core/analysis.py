"""Petición de las medidas de un análisis: la compatibilidad antes que el cálculo.

Es la puerta por la que se piden al núcleo las medidas de una variable. Cada petición
pasa primero por la matriz de compatibilidad (:mod:`core.compatibility`): lo que la
escala de la variable no admite, y cualquier cosa pedida sobre una variable marcada como
identificador, vuelve como un rechazo explicado y no llega a calcularse (RF-CAL-03,
RF-TIP-02). Lo demás lo calcula la función de su módulo, y el resultado es exactamente
el que daría llamarla directamente.

Además de las medidas de la Tabla 16, un análisis pide la tabla de frecuencias y el
diagrama de caja. Sobre una variable sin ningún valor válido no hay tabla ni caja que
construir, ni con unos intervalos fijados a mano que dejan observaciones fuera, ni con unos
elementos que no caben en doble precisión: se devuelve un resultado explícito de «no
calculable» con el motivo, como en cualquier otra medida (RF-CAL-12). Así un análisis de
varias variables calcula las demás medidas aunque una no se pueda construir (RNF-FIA-03).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from core import boxplot, descriptive, frequency, position
from core.compatibility import Rejection, check_measure
from core.models import (
    BoxPlot,
    CalcOptions,
    DomainError,
    FrequencyTable,
    OrdinalBoxPlot,
    Result,
    Scale,
    Variable,
)

__all__ = [
    "AnalysisEntry",
    "Computed",
    "ManualIntervals",
    "MeasureSelection",
    "Outcome",
    "analyze",
    "request_measure",
]

DEFAULT_OPTIONS = CalcOptions()

Computed = Result | FrequencyTable | BoxPlot | OrdinalBoxPlot
"""Lo que devuelve una medida que procede: un resultado, una tabla o una caja."""

Outcome = Computed | Rejection
"""Lo que devuelve una petición: lo calculado, o el rechazo explicado."""


@dataclass(frozen=True, slots=True)
class ManualIntervals:
    """Intervalos de la tabla de frecuencias fijados a mano (RF-FRE-04).

    Lo que no se fija lo decide la regla de intervalos vigente.
    """

    class_count: int | None = None
    width: float | None = None
    lower_bound: float | None = None


@dataclass(frozen=True, slots=True)
class MeasureSelection:
    """Qué pide un análisis de cada variable (RF-CAL-02)."""

    measures: tuple[str, ...]
    """Claves de la matriz de compatibilidad, en el orden en que se piden."""

    percentiles: tuple[float, ...] = ()
    """Órdenes, entre 0 y 100, de la medida ``percentil``."""

    intervals: ManualIntervals | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "measures", tuple(self.measures))
        object.__setattr__(self, "percentiles", tuple(self.percentiles))


@dataclass(frozen=True, slots=True)
class AnalysisEntry:
    """Una medida pedida y lo que ha devuelto."""

    key: str
    order: float | None
    """Orden del percentil, en la medida ``percentil``; ``None`` en las demás."""

    outcome: Outcome


def _measure_function(key: str) -> Callable[[Variable, CalcOptions], Result] | None:
    """La función que calcula una medida de parámetro fijo, en el registro de su módulo.

    Se busca en cada petición, no en una copia hecha al importar: los registros del núcleo son la
    única lista de medidas, y una medida nueva se registra solo ahí (RNF-MAN-06).
    """
    return descriptive.MEASURES.get(key) or position.MEASURES.get(key)


def _reason(error: DomainError) -> str:
    """El rechazo del cálculo como motivo de «no calculable»: con minúscula, como los demás.

    Los motivos se leen detrás de «No se ha podido sustituir:» (:func:`core.explain.not_computable`).
    """
    message = str(error)
    return message[:1].lower() + message[1:]


def request_measure(
    key: str,
    variable: Variable,
    options: CalcOptions = DEFAULT_OPTIONS,
    *,
    percentile: float | None = None,
    intervals: ManualIntervals | None = None,
) -> Outcome:
    """Pide una medida de una variable: el rechazo explicado si no procede, o lo calculado.

    Args:
        key: clave de la matriz de compatibilidad.
        variable: la variable sobre la que se pide.
        options: convenios de cálculo (Tabla 17).
        percentile: orden, entre 0 y 100, si la medida es ``percentil``.
        intervals: intervalos fijados a mano para la tabla de frecuencias.

    Raises:
        DomainError: si la clave no es de ninguna medida del motor, o si se pide el
            percentil sin su orden. Son errores de programación: la interfaz de
            programación valida las dos cosas antes de llegar aquí.
    """
    rejection = check_measure(key, variable)
    if rejection is not None:
        return rejection
    function = _measure_function(key)
    if function is not None:
        return function(variable, options)
    if key == "percentil":
        if percentile is None:
            raise DomainError("La medida percentil se pide con su orden, entre 0 y 100.")
        return position.percentile(variable, percentile, options)
    if key == "tabla_frecuencias":
        if variable.valid_n == 0:
            return frequency.not_computable_table(variable, options)
        fixed = intervals or ManualIntervals()
        try:
            return frequency.frequency_table(
                variable,
                options,
                class_count=fixed.class_count,
                width=fixed.width,
                lower_bound=fixed.lower_bound,
            )
        except DomainError as error:
            return frequency.not_computable_table(variable, options, reason=_reason(error))
    if key == "diagrama_caja":
        if variable.valid_n == 0:
            return boxplot.not_computable_box(variable, options)
        if variable.scale is Scale.ORDINAL:
            return boxplot.ordinal_box_plot(variable)
        try:
            return boxplot.box_plot(variable, options)
        except DomainError as error:
            return boxplot.not_computable_box(variable, options, reason=_reason(error))
    # Solo se llega si la matriz gana una clave que el núcleo no sabe calcular;
    # tests/unit/test_analisis.py pide todas las de la matriz y lo detectaría.
    raise DomainError(f"{key!r} está en la matriz y no se calcula.")  # pragma: no cover


def analyze(
    variable: Variable, selection: MeasureSelection, options: CalcOptions = DEFAULT_OPTIONS
) -> tuple[AnalysisEntry, ...]:
    """Pide todas las medidas de una selección, una entrada por medida y por percentil.

    Las entradas siguen el orden de la selección; la medida ``percentil`` da una por
    cada orden pedido.

    Raises:
        DomainError: si se pide ``percentil`` sin ningún orden, o una clave desconocida.
    """
    entries: list[AnalysisEntry] = []
    for key in selection.measures:
        if key != "percentil":
            outcome = request_measure(key, variable, options, intervals=selection.intervals)
            entries.append(AnalysisEntry(key, None, outcome))
            continue
        if not selection.percentiles:
            raise DomainError("La medida percentil se pide con al menos un orden, entre 0 y 100.")
        entries.extend(
            AnalysisEntry(key, order, request_measure(key, variable, options, percentile=order))
            for order in selection.percentiles
        )
    return tuple(entries)
