"""Fábrica de la aplicación FastAPI (RES-02, RF-API-01).

Arranque en desarrollo, con las variables de ``.env``::

    uvicorn app.main:create_app --factory --env-file .env --host 127.0.0.1 --port 8000 --no-server-header

La interfaz de programación cuelga de ``/api/v1``: la especificación OpenAPI 3.1 en
``/api/v1/openapi.json`` y la documentación navegable en ``/api/v1/docs``. La pantalla de
trabajo se sirve en ``/``, con sus fragmentos en ``/fragmentos`` y sus estilos y scripts en
``/static`` (E-17). Nunca se activa el modo de depuración de Starlette, que devuelve la traza
en las respuestas de error.
"""

from __future__ import annotations

import sys
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from fastapi import FastAPI
from pymongo.errors import PyMongoError

from app.api import (
    API_PREFIX,
    analyses,
    catalog,
    charts,
    datasets,
    exports,
    health,
    normality,
    sampling,
)
from app.api.examples import restore_example_nulls
from app.capacity import (
    BUSY_WAIT_SECONDS,
    GIL_SWITCH_SECONDS,
    MIB,
    MemoryBudget,
    budget_for,
    container_memory_limit,
)
from app.config import Settings
from app.errors import register_exception_handlers
from app.logging_config import configure_logging, exception_summary, get_logger
from app.middleware import (
    MemoryAdmissionMiddleware,
    PrivateCacheMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
    RevokedSessionMiddleware,
    UploadSizeLimitMiddleware,
)
from app.pages import STATIC_DIR
from app.pages import router as pages_router
from app.pages.admin import KeyAttempts
from app.pages.grid import IMPORT_PATH
from app.pages.not_found import not_found_page
from app.proxy import router as proxy_router
from app.repositories.database import Database, create_client, ping
from app.security import CrossOriginMiddleware, ExtensionStaticFiles, ResponseHeadersMiddleware
from app.services.chart_images import ChartRenderer
from app.services.health import DependencyCheck, check_engine
from app.services.tutorial import tutorial_seed
from core.version import ENGINE_VERSION

__all__ = ["HEALTH_TIMEOUT_SLACK_SECONDS", "create_app"]

_DESCRIPTION = """Interfaz de programación de la Calculadora Estadística UDA (Tabla 14 de la ERS).

- **Nombres.** Los campos llevan los nombres del modelo de dominio de la ERS, en
  español: `conjuntoId`, `nValido`, `motorVersion`.
- **Determinismo.** Los mismos datos con las mismas opciones dan siempre la misma
  respuesta, y toda respuesta de cálculo declara la versión del motor que la produjo
  (RF-API-02, RF-API-04).
- **Explicación.** Cada medida calculada llega con su definición, fórmula, convenio,
  sustitución numérica y referencia (RF-EXP-02).
- **Errores.** Todo error responde con `{codigo, mensaje, detalles}`; cada detalle
  localiza el problema por campo y, en los datos, por fila y columna (RF-API-03).
- **Ejemplos.** Todos salen del Anexo B de la ERS, y los resultados los ha calculado
  el propio motor.
"""

_TAGS = [
    {
        "name": "Conjuntos de datos",
        "description": "Carga, importación y tipificación de variables.",
    },
    {
        "name": "Análisis",
        "description": "Medidas, tablas de frecuencias y diagramas de caja, con su explicación.",
    },
    {
        "name": "Gráficos",
        "description": "Especificación de figuras e imágenes, según la escala de cada variable.",
    },
    {
        "name": "Normalidad",
        "description": "Pruebas de Anderson-Darling, Kolmogórov-Smirnov y Shapiro-Wilk, por variable.",
    },
    {
        "name": "Muestreo",
        "description": "Tamaño de muestra y margen de error, sin necesidad de datos.",
    },
    {"name": "Exportación", "description": "Documentos PDF y XLSX e imágenes PNG y SVG."},
    {
        "name": "Catálogo",
        "description": "Medidas y gráficos disponibles, con lo que admite cada escala.",
    },
    {"name": "Estado", "description": "Comprobación de estado del servicio y de sus dependencias."},
]

_logger = get_logger(__name__)


async def _prepare(database: Database) -> None:
    """Tarea de arranque: colecciones, índices y volcado del catálogo (E-15).

    Si MongoDB todavía no responde, la aplicación arranca igualmente: lo dice el registro,
    la comprobación de estado la declara caída y la primera ruta que use la base vuelve a
    intentarlo.
    """
    try:
        await database.ready()
    except PyMongoError as error:
        _logger.error("base_de_datos_no_preparada", **exception_summary(error))
    else:
        _logger.info("base_de_datos_preparada")


HEALTH_TIMEOUT_SLACK_SECONDS = 1.0
"""Margen del plazo de seguridad de ``/health`` sobre el de MongoDB.

El plazo de seguridad acota una sonda que no respete el suyo, pero debe vencer
después del de PyMongo: el error del controlador dice en el registro por qué no
conecta, y un plazo propio que llegara antes lo taparía con un ``TimeoutError``
sin mensaje. PyMongo comprueba su plazo de selección de servidor cada medio
segundo, así que su error puede llegar hasta 0,5 s tarde.
"""


def create_app(
    settings: Settings | None = None,
    *,
    checks: Sequence[DependencyCheck] | None = None,
    clock: Callable[[], float] = time.monotonic,
    prepare_database: bool = True,
    memory_budget: MemoryBudget | None = None,
) -> FastAPI:
    """Construye la aplicación.

    Args:
        settings: configuración; si falta, se lee del entorno y la aplicación no
            arranca si alguna variable falta o no es válida.
        checks: comprobaciones de las dependencias externas para ``/health``. Por
            defecto, MongoDB. La del motor de cálculo siempre está.
        clock: reloj monótono del límite de peticiones, sustituible en las pruebas.
        prepare_database: si se preparan las colecciones y el catálogo al arrancar. Las
            pruebas que no usan la base de datos lo desactivan para no esperar a una
            MongoDB que no existe; las rutas que la usan la preparan igualmente la
            primera vez.
        memory_budget: la memoria para el trabajo pesado (RNF-REN-04). Por defecto, el
            límite de memoria del contenedor menos lo que ocupan Chromium y la aplicación.
    """
    settings = settings or Settings()
    configure_logging(settings.log_level)
    sys.setswitchinterval(GIL_SWITCH_SECONDS)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = create_client(settings)
        external = (
            checks
            if checks is not None
            else [DependencyCheck("mongodb", partial(ping, client, settings.mongo_database))]
        )
        app.state.health_checks = [DependencyCheck("motor_calculo", check_engine), *external]
        app.state.health_timeout = settings.mongo_timeout_ms / 1000 + HEALTH_TIMEOUT_SLACK_SECONDS
        app.state.database = Database(client, settings.mongo_database, tutorial_seed())
        _logger.info("presupuesto_de_memoria", mb=app.state.memory_budget.total // MIB)
        try:
            if prepare_database:
                await _prepare(app.state.database)
            yield
        finally:
            await app.state.chart_renderer.close()
            await client.close()

    app = FastAPI(
        title="Calculadora Estadística UDA",
        summary="Estadística descriptiva, gráficos y tamaño de muestra, con el método de cada resultado.",
        description=_DESCRIPTION,
        openapi_tags=_TAGS,
        # La del proyecto, que es la del motor (tests/unit/test_version.py): leída del código y no
        # de los metadatos instalados, que una instalación editable no actualiza al subir la versión.
        version=ENGINE_VERSION,
        openapi_url=f"{API_PREFIX}/openapi.json",
        # La documentación navegable la sirve app.pages.api_docs con Swagger UI del propio
        # repositorio: la de serie lo pide a jsDelivr y a fastapi.tiangolo.com (E-27).
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        # operationId legible para quien genere un cliente: el nombre de la función.
        generate_unique_id_function=lambda route: route.name,
        lifespan=lifespan,
    )
    app.state.settings = settings
    # Los intentos fallidos de la clave de administración de cada cuenta (E-28, ASVS 4.0.3 V2.2.1).
    app.state.admin_key_attempts = KeyAttempts()
    # Dibuja las imágenes de los gráficos (E-21). Abre su navegador con la primera imagen.
    app.state.chart_renderer = ChartRenderer()
    app.state.memory_budget = memory_budget or MemoryBudget(
        budget_for(container_memory_limit()), wait_seconds=BUSY_WAIT_SECONDS
    )
    # Quien abre en el navegador una dirección que no existe recibe una página (RNF-USA-07).
    register_exception_handlers(app, not_found_page=not_found_page)
    # El último middleware añadido es el más externo: el identificador de
    # correlación envuelve también las respuestas de los dos límites, y una
    # subida no se empieza a recibir si la dirección ya ha agotado sus peticiones.
    # El más interno: una sesión revocada se quita de la petición antes de llegar a ninguna
    # ruta, y la consulta a la base solo se hace cuando la petición ha pasado los límites (E-27).
    app.add_middleware(RevokedSessionMiddleware)
    # Por dentro de los límites: una petición rechazada no llega a reservar memoria (RNF-REN-04).
    app.add_middleware(
        MemoryAdmissionMiddleware,
        budget=app.state.memory_budget,
        skip_paths=(f"{API_PREFIX}/datasets/import", IMPORT_PATH),
    )
    # La misma subida entra por la interfaz de programación y por la zona B (Tabla 24).
    app.add_middleware(
        UploadSizeLimitMiddleware, path=f"{API_PREFIX}/datasets/import", max_mb=settings.max_file_mb
    )
    app.add_middleware(UploadSizeLimitMiddleware, path=IMPORT_PATH, max_mb=settings.max_file_mb)
    # Una petición que cambia algo desde otra página no se atiende, y no se llega a leer su envío
    # (E-28, ASVS 4.0.3 V4.2.2). Por dentro del límite de peticiones, que también la cuenta.
    app.add_middleware(CrossOriginMiddleware, trusted_origins=[str(settings.base_url)])
    app.add_middleware(RateLimitMiddleware, limit=settings.requests_per_minute, clock=clock)
    # Por fuera de los dos límites, para que sus negativas tampoco se guarden (E-27) y lleven
    # también las cabeceras de toda respuesta (E-28, ASVS 4.0.3 V14.4).
    app.add_middleware(PrivateCacheMiddleware)
    app.add_middleware(ResponseHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
    for module in (datasets, analyses, charts, normality, sampling, exports, catalog, health):
        app.include_router(module.router)
    app.include_router(pages_router)
    # La negativa que escribe la aplicación cuando el proxy rechaza una subida (Tabla 24).
    app.include_router(proxy_router)
    # Solo lo que la pantalla usa (E-28, ASVS 4.0.3 V12.5.1).
    app.mount("/static", ExtensionStaticFiles(directory=STATIC_DIR), name="static")

    generate_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        # Mecanismo documentado de FastAPI para extender la especificación.
        if app.openapi_schema is None:
            restore_example_nulls(generate_openapi())
        assert app.openapi_schema is not None
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app
