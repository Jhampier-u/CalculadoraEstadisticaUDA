"""Versión del motor de cálculo.

Sigue versionado semántico. Cualquier cambio que altere un resultado numérico
incrementa la versión mayor (RNF-MAN-05). Este valor viaja con cada resultado
y con cada exportación, y es lo que permite detectar si un análisis guardado
se recalcularía hoy con un valor distinto (RF-SES-07).
"""

from typing import Final

ENGINE_VERSION: Final[str] = "1.1.0"

__all__ = ["ENGINE_VERSION"]
