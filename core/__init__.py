"""Núcleo de cálculo de la Calculadora Estadística UDA.

Biblioteca pura: sin acceso a red, sin base de datos, sin estado y sin
dependencias del marco web (PR-6, RES-07). Sus únicas dependencias externas
son NumPy y SciPy.

Este aislamiento no es una preferencia de estilo: es la condición que permite
verificar el motor por completo con pruebas unitarias deterministas, sin
levantar la aplicación ni la base de datos. La prueba
``tests/unit/test_core_isolation.py`` lo comprueba en cada ejecución.
"""

from core.version import ENGINE_VERSION

__all__ = ["ENGINE_VERSION"]
