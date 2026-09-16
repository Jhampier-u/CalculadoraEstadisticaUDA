"""Catálogo de estadísticos: ``/api/v1/catalog`` (Tabla 14).

Contrato definido en el E-12. El contenido editorial sale de ``catalogo_estadisticos``, donde
lo edita el administrador; las escalas admitidas, de la matriz de compatibilidad; y las
fórmulas, del propio motor (``app/services/catalog.py``).
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api import API_PREFIX
from app.api.examples import CATALOG_RESPONSES
from app.api.responses import COMMON_RESPONSES, DATABASE_UNAVAILABLE, success_doc
from app.repositories.catalog import load_catalog
from app.repositories.database import Database
from app.schemas.catalog import Catalog
from app.services.catalog import catalog_response, stored_editorial

__all__ = ["router"]

router = APIRouter(prefix=API_PREFIX, tags=["Catálogo"], responses=COMMON_RESPONSES)


@router.get(
    "/catalog",
    response_model=Catalog,
    summary="Consultar el catálogo de estadísticos",
    description=(
        "Devuelve cada medida con su clave, nombre, definición, fórmula, escalas admitidas "
        "y referencia (Tabla 16), y cada tipo de gráfico con lo que admite en cada escala "
        "y sus condiciones (Tabla 18). Es la fuente del panel de explicación, del "
        "glosario y del selector de medidas, y lo que el administrador edita sin tocar "
        "el código (RF-EXP-06)."
    ),
    responses={
        **success_doc(200, "El catálogo.", CATALOG_RESPONSES),
        **DATABASE_UNAVAILABLE,
    },
)
async def get_catalog(request: Request) -> Catalog:
    database: Database = request.app.state.database
    documents = await load_catalog(await database.ready())
    return catalog_response(stored_editorial(documents))
