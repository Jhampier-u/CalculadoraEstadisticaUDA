"""Textos de la aplicación, externalizados en archivos de recursos (RNF-I18N-01).

Hoy solo hay español (RES-09): ``es.toml``. Se leen una vez y se sirven desde
memoria.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from types import MappingProxyType

__all__ = ["text", "texts"]

_FILE = Path(__file__).with_name("es.toml")


@cache
def texts() -> Mapping[str, Mapping[str, str]]:
    """Todas las secciones de textos, de solo lectura."""
    with _FILE.open("rb") as source:
        data = tomllib.load(source)
    return MappingProxyType({section: MappingProxyType(values) for section, values in data.items()})


def text(section: str, key: str, **values: object) -> str:
    """Un texto con sus marcadores sustituidos.

    Raises:
        KeyError: si la sección o la clave no existen. Un texto que falta es un
            error de programación, no algo que deba resolverse en silencio.
    """
    template = texts()[section][key]
    return template.format(**values) if values else template
