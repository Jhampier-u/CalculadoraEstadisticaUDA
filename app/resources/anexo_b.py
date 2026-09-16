"""Conjuntos de datos de validación del Anexo B de la ERS.

Son los datos de los ejemplos de la documentación de la interfaz (E-12) y serán uno
de los conjuntos de ejemplo cargables de la rejilla (RF-DAT-08, E-18). Se copian de
la ERS tal cual, en el orden de los casos; los valores esperados no están aquí, sino
en las pruebas, que los transcriben por su cuenta.
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "B1_FACULTAD",
    "B1_NAME",
    "B1_PUNTAJE",
    "B8_NAME",
    "B8_SATISFACCION",
    "B8_SATISFACCION_ORDER",
]

B1_NAME: Final = "Anexo B.1"

B1_PUNTAJE: Final[tuple[int, ...]] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip
"""Tabla 35, variable Puntaje (métrica), casos 1 a 24."""

B1_FACULTAD: Final[tuple[str, ...]] = (
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
)  # fmt: skip
"""Tabla 35, variable Facultad (nominal), casos 1 a 24."""

B8_NAME: Final = "Anexo B.8"

B8_SATISFACCION: Final[tuple[str | None, ...]] = (
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
)  # fmt: skip
"""Tabla 42, variable Satisfacción (ordinal), casos 1 a 13. El caso 5 está vacío."""

B8_SATISFACCION_ORDER: Final[tuple[str, ...]] = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
"""Orden declarado de las categorías de Satisfacción (Tabla 42)."""
