"""El convenio vigente del panel de convenios (Tabla 17, RF-CAL-04, RF-FRE-04).

La regla de intervalos manual necesita lo que la fija: el número de clases, la amplitud o el
límite inferior de la primera clase, como en ``intervalos`` de ``POST /api/v1/analyses``. El
panel los recibe como texto, con punto o coma decimal, y aquí se leen y se validan con el
mismo esquema que la interfaz de programación (:class:`app.schemas.common.ManualIntervals`),
con sus mensajes.

Desde el E-20, el convenio vigente (:class:`Conventions`) también viaja en la pantalla, en
campos ocultos de la zona E, para que el lienzo calcule y recalcule con él: solo cambia cuando
el panel da un convenio válido, así que es siempre el que dice el resumen permanente.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError

from app.errors import validation_message
from app.resources import text
from app.schemas.common import CalculationOptions, ManualIntervals
from app.services.results import core_options
from core.scales import category_text, parse_decimal

__all__ = ["ConventionError", "Conventions", "intervals_summary", "manual_intervals"]

_INTEGER: Final = re.compile(r"[+-]?\d+")
_LABELS: Final = {
    "numeroClases": "intervalos_numero_clases",
    "amplitud": "intervalos_amplitud",
    "limiteInferior": "intervalos_limite_inferior",
}


class ConventionError(ValueError):
    """Un convenio del panel que no se puede aplicar, con el mensaje para el usuario."""


def _field_error(field: str, message: str) -> ConventionError:
    label = text("pantalla", _LABELS[field])
    return ConventionError(text("pantalla", "intervalos_error", campo=label, mensaje=message))


def manual_intervals(class_count: str, width: str, lower_bound: str) -> ManualIntervals:
    """Los intervalos manuales escritos en el panel, validados.

    Raises:
        ConventionError: si no se fija nada, o lo fijado no es válido, con el campo y el motivo.
    """
    values: dict[str, float | int] = {}
    if class_count.strip():
        if not _INTEGER.fullmatch(class_count.strip()):
            raise _field_error("numeroClases", text("validacion", "int_parsing"))
        values["numeroClases"] = int(class_count.strip())
    for field, entered in (("amplitud", width), ("limiteInferior", lower_bound)):
        if entered.strip():
            number = parse_decimal(entered)
            if number is None:
                raise _field_error(field, text("validacion", "float_parsing"))
            values[field] = float(number)
    if not values:
        raise ConventionError(text("validacion", "intervalos_requeridos"))
    try:
        return ManualIntervals.model_validate(values)
    except ValidationError as error:
        (first, *_) = error.errors(include_url=False)
        field = str(first["loc"][0]) if first["loc"] else "numeroClases"
        raise _field_error(field, validation_message(first)) from None


def intervals_summary(intervals: ManualIntervals) -> str:
    """Lo fijado a mano, para el resumen del convenio vigente (RF-IUS-03)."""
    parts: list[str] = []
    if intervals.class_count is not None:
        parts.append(text("pantalla", "intervalos_clases", clases=intervals.class_count))
    if intervals.width is not None:
        parts.append(
            text("pantalla", "intervalos_de_amplitud", amplitud=category_text(intervals.width))
        )
    if intervals.lower_bound is not None:
        parts.append(
            text("pantalla", "intervalos_desde", limite=category_text(intervals.lower_bound))
        )
    return ", ".join(parts)


@dataclass(frozen=True, slots=True)
class Conventions:
    """El convenio vigente: los convenios de la Tabla 17 y, con la regla manual, sus intervalos."""

    options: CalculationOptions
    intervals: ManualIntervals | None = None

    def describe(self) -> str:
        """El resumen permanente de la zona E (RF-IUS-03), que repite cada tarjeta (RF-CAL-05)."""
        summary = core_options(self.options).describe()
        if self.intervals is None:
            return summary
        return f"{summary} · {intervals_summary(self.intervals)}"

    def fields(self) -> dict[str, str]:
        """Los campos del convenio vigente en la pantalla, con los nombres del panel.

        Lo fijado a mano va ya leído, con punto decimal, y lo que no se fijó, vacío.
        """
        fields = {name: str(value) for name, value in self.options.model_dump(mode="json").items()}
        intervals = self.intervals
        return {
            **fields,
            "numeroClases": "" if intervals is None or intervals.class_count is None
            else str(intervals.class_count),
            "amplitud": "" if intervals is None or intervals.width is None
            else category_text(intervals.width),
            "limiteInferior": "" if intervals is None or intervals.lower_bound is None
            else category_text(intervals.lower_bound),
        }  # fmt: skip
