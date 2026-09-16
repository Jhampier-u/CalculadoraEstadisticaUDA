"""Conexión con MongoDB mediante PyMongo asíncrono (Tabla 24 de la ERS).

Es el único módulo que crea el cliente (RNF-BDD-02). Las credenciales llegan por
separado desde el entorno (RNF-BDD-05), nunca dentro del código. El cliente no se
conecta al crearse: la primera operación, o la comprobación de estado, lo hace.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings
from app.repositories.catalog import seed_catalog
from app.repositories.collections import prepare_collections
from app.repositories.documents import to_mongo_precision
from app.repositories.tutorial import SeedEntry, seed_tutorial

__all__ = ["Database", "create_client", "ping"]


def create_client(settings: Settings) -> AsyncMongoClient[dict[str, Any]]:
    return AsyncMongoClient(
        str(settings.mongo_uri),
        username=settings.mongo_user or None,
        password=settings.mongo_password.get_secret_value() or None,
        serverSelectionTimeoutMS=settings.mongo_timeout_ms,
        connectTimeoutMS=settings.mongo_timeout_ms,
        appname="ce-uda",
        tz_aware=True,
    )


async def ping(client: AsyncMongoClient[dict[str, Any]], database: str) -> None:
    """Comprueba que la base de datos responde. Levanta una excepción si no."""
    await client[database].command("ping")


class Database:
    """La base de datos de la aplicación, preparada una sola vez antes de usarse.

    Preparar es crear las colecciones con sus índices, volcar el catálogo del núcleo y
    sembrar el contenido del tutorial (E-24). La aplicación lo intenta al arrancar; si
    MongoDB aún no responde, arranca igualmente, la comprobación de estado lo declara caído,
    y la primera petición que necesite la base vuelve a intentarlo.

    El contenido del tutorial se recibe ya compuesto: quien lo compone es un servicio
    (:func:`app.services.tutorial.tutorial_seed`), y un repositorio no depende de los
    servicios.
    """

    def __init__(
        self,
        client: AsyncMongoClient[dict[str, Any]],
        name: str,
        tutorial: Sequence[SeedEntry] = (),
    ) -> None:
        self.client = client
        self.name = name
        self.tutorial = tuple(tutorial)
        self._prepared = False
        self._lock = asyncio.Lock()

    async def ready(self) -> AsyncDatabase[dict[str, Any]]:
        """La base preparada. Levanta el error de PyMongo si no responde."""
        db = self.client[self.name]
        if not self._prepared:
            async with self._lock:
                if not self._prepared:
                    moment = to_mongo_precision(datetime.now(UTC))
                    await prepare_collections(db)
                    await seed_catalog(db, now=moment)
                    if self.tutorial:
                        await seed_tutorial(db, self.tutorial, now=moment)
                    self._prepared = True
        return db
