"""Actualizaciones parciales de bloques, validadas antes de escribirse (RNF-BDD-03).

Los repositorios de conjuntos y de análisis cambian de sus bloques a qué conjunto pertenecen o cuándo
caducan, sin tocar su contenido. Antes de escribir, cada bloque se valida tal como lo dejaría la
escritura (:meth:`app.repositories.documents.BlockDocument.check_update`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pymongo.asynchronous.collection import AsyncCollection

from app.repositories.documents import BlockDocument

__all__ = ["check_block_updates"]


async def check_block_updates(
    collection: AsyncCollection[dict[str, Any]],
    query: Mapping[str, Any],
    model: type[BlockDocument],
    changes: Mapping[str, Any],
) -> None:
    """Valida los bloques de ``query`` tal como los dejaría escribir ``changes``.

    Se leen sin su contenido, que la escritura no toca.

    Raises:
        pydantic.ValidationError: si algún bloque resultante no es válido. Es un ``ValueError``, y
            se levanta antes de escribir nada.
    """
    async for header in collection.find(query, projection={model.PAYLOAD: False}):
        model.check_update(header, changes)
