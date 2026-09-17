"""Textos del núcleo, externalizados en ``core/es.toml`` (RNF-I18N-01).

Todo lo que el núcleo escribe en español para quien lo usa se lee de ``es.toml``: las
advertencias, los motivos de lo que no se calcula, los convenios, las partes con palabras de las
sustituciones numéricas, los mensajes de error y la parte editorial del catálogo (nombre,
definición y referencia de cada medida). ``es.toml`` es un recurso del propio paquete y se lee con
:mod:`importlib.resources`, así que viaja con el núcleo y no depende de la aplicación, que tiene
sus propios textos en ``app/resources/es.toml``.

Lo que no es de ningún idioma se queda en el código, junto al cálculo que lo escribe: las
fórmulas en LaTeX y la notación de las sustituciones, como «x̄ = 1779 / 24 = 74.125».

Se lee una vez, la primera vez que se pide un texto, y se sirve de solo lectura. No es estado:
es un recurso que no cambia mientras el programa se ejecuta.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from types import MappingProxyType
from typing import Any

__all__ = ["section", "text"]

_RESOURCE = "es.toml"


def _read_only(value: Any) -> Any:
    """Las tablas del recurso, de solo lectura, y sus listas, como tuplas."""
    if isinstance(value, dict):
        return MappingProxyType({key: _read_only(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_read_only(item) for item in value)
    return value


@cache
def _resource() -> Mapping[str, Any]:
    source = files("core").joinpath(_RESOURCE).read_text(encoding="utf-8")
    resource: Mapping[str, Any] = _read_only(tomllib.loads(source))
    return resource


def section(name: str) -> Mapping[str, Any]:
    """Una sección de ``es.toml``, de solo lectura, en el orden en que está escrita.

    Raises:
        KeyError: si la sección no existe.
    """
    found: Mapping[str, Any] = _resource()[name]
    return found


def text(section_name: str, key: str, /, **values: object) -> str:
    """Un texto de ``es.toml`` con sus marcadores sustituidos.

    Los marcadores siguen la sintaxis de :meth:`str.format`, conversiones incluidas: ``{clave!r}``
    escribe la clave entre comillas, como la escribiría el código.

    Raises:
        KeyError: si la sección o la clave no existen. Un texto que falta es un error de
            programación, no algo que deba resolverse en silencio.
    """
    template = section(section_name)[key]
    assert isinstance(template, str), (section_name, key)
    return template.format(**values) if values else template
