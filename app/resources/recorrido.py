"""Pasos del recorrido guiado (RF-TUT-01, Tabla 20).

El recorrido cubre el flujo completo que pide RF-TUT-01 —cargar datos, tipificar variables,
seleccionar medidas, interpretar el resultado y exportar— sobre la interfaz real y con el
conjunto de ejemplo ya cargado: no es un documento aparte, sino una secuencia de pasos que
señalan la zona de la que hablan (Tabla 13).

El recorrido vive en la base de datos y lo edita el administrador (RF-TUT-05): esto es solo la
semilla. Sus textos están en ``recorrido.toml``, junto a este módulo, que solo los lee
(RNF-I18N-01).
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

__all__ = ["TOUR", "TourStep"]


@dataclass(frozen=True, slots=True)
class TourStep:
    """Un paso del recorrido: lo que cuenta y la zona de la pantalla que señala."""

    key: str
    order: int
    zone: str
    """El identificador de la zona que se resalta mientras dura el paso (Tabla 13)."""

    title: str
    text: str


_FILE: Final = Path(__file__).with_name("recorrido.toml")

_FIELDS: Final[Mapping[str, str]] = {
    "clave": "key",
    "orden": "order",
    "zona": "zone",
    "titulo": "title",
    "texto": "text",
}
"""Los campos de un paso en ``recorrido.toml``, con su atributo. Uno que no esté aquí es un error."""

with _FILE.open("rb") as _source:
    TOUR: Final[tuple[TourStep, ...]] = tuple(
        TourStep(**{_FIELDS[name]: value for name, value in step.items()})
        for step in tomllib.load(_source)["paso"]
    )
"""Los pasos, en orden. Cubren las cinco etapas de RF-TUT-01."""
