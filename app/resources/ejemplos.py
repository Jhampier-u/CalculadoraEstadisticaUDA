"""Datos de los conjuntos de ejemplo de la rejilla que no salen del Anexo B (RF-DAT-08, E-18).

Los del Anexo B están en :mod:`app.resources.anexo_b`. Este módulo guarda el tercero: las 100
medidas de la velocidad de la luz de Michelson (1879), del conjunto ``Michelso.dat`` de los
Statistical Reference Datasets del NIST, que son de dominio público. Tienen media y desviación
típica certificadas, así que sirven para comprobar a mano lo que calcula la aplicación. Se
copian del archivo tal cual, en su orden, que es el de las medidas; una prueba compara la copia
con el archivo de la batería de validación (``tests/validation/datos/nist/Michelso.dat``).
"""

from __future__ import annotations

from typing import Final

__all__ = ["MICHELSON_NAME", "MICHELSON_SPEED", "MICHELSON_UNIT", "MICHELSON_VARIABLE"]

MICHELSON_NAME: Final = "Michelson (1879)"

MICHELSON_VARIABLE: Final = "Velocidad de la luz"

MICHELSON_UNIT: Final = "millones de m/s"

MICHELSON_SPEED: Final[tuple[float, ...]] = (
    299.85, 299.74, 299.90, 300.07, 299.93, 299.85, 299.95, 299.98, 299.98, 299.88,
    300.00, 299.98, 299.93, 299.65, 299.76, 299.81, 300.00, 300.00, 299.96, 299.96,
    299.96, 299.94, 299.96, 299.94, 299.88, 299.80, 299.85, 299.88, 299.90, 299.84,
    299.83, 299.79, 299.81, 299.88, 299.88, 299.83, 299.80, 299.79, 299.76, 299.80,
    299.88, 299.88, 299.88, 299.86, 299.72, 299.72, 299.62, 299.86, 299.97, 299.95,
    299.88, 299.91, 299.85, 299.87, 299.84, 299.84, 299.85, 299.84, 299.84, 299.84,
    299.89, 299.81, 299.81, 299.82, 299.80, 299.77, 299.76, 299.74, 299.75, 299.76,
    299.91, 299.92, 299.89, 299.86, 299.88, 299.72, 299.84, 299.85, 299.85, 299.78,
    299.89, 299.84, 299.78, 299.81, 299.76, 299.81, 299.79, 299.81, 299.82, 299.85,
    299.87, 299.87, 299.81, 299.74, 299.81, 299.94, 299.95, 299.80, 299.81, 299.87,
)  # fmt: skip
"""Velocidad de la luz en el aire, en millones de metros por segundo, en el orden de las medidas."""
