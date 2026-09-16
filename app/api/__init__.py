"""Rutas HTTP bajo el prefijo /api/v1. Tabla 14 de la ERS. Prompts E-12 y E-16.

Cada ``APIRouter`` declara el prefijo completo (``prefix=f"{API_PREFIX}/…"``) en
lugar de recibirlo en ``include_router``. Desde FastAPI 0.141, la ruta que queda
en el scope de la petición es la del router original: con el prefijo en el
``include``, la línea de acceso anotaría ``/health`` en vez de ``/api/v1/health``.
"""

from typing import Final

API_PREFIX: Final = "/api/v1"
