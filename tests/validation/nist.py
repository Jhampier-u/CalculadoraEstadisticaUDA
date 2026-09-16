"""Lector de los conjuntos univariantes del NIST StRD.

Cada archivo declara en su cabecera en qué líneas están los datos, cuántas
observaciones tiene y cuáles son los valores certificados. El lector usa esa
información y comprueba que concuerda, de modo que un archivo truncado o
alterado falle al leerse y no en mitad de una prueba numérica.

Los valores certificados se conservan como texto: el criterio se evalúa en
aritmética racional exacta, y convertirlos a coma flotante introduciría el mismo
tipo de error que se quiere medir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "datos" / "nist"

NOMBRES: tuple[str, ...] = (
    "Lottery",
    "Lew",
    "Mavro",
    "Michelso",
    "NumAcc1",
    "NumAcc2",
    "NumAcc3",
    "NumAcc4",
)
"""Los ocho conjuntos de la Tabla 29 de la ERS, en el orden en que la tabla los cita."""

_LINEAS_DE_DATOS = re.compile(r"Data\s*:\s*lines\s+(\d+)\s+to\s+(\d+)\s+\(=\s*(\d+)\)")
_MEDIA = re.compile(r"Sample Mean\s+ybar:\s*(\S+)")
_DESVIACION = re.compile(r"Sample Standard Deviation \(denom\. = n-1\)\s+s:\s*(\S+)")
_OBSERVACIONES = re.compile(r"Number of Observations:\s*(\d+)")
_DIFICULTAD = re.compile(r"(Lower|Average|Higher) Level of Difficulty")


@dataclass(frozen=True)
class ConjuntoNist:
    """Un conjunto del NIST con sus valores certificados."""

    nombre: str
    datos: tuple[float, ...]
    media_certificada: str
    desviacion_certificada: str
    dificultad: str | None
    """Nivel de dificultad declarado en la cabecera. Michelso.dat no lo declara."""


def _busca(patron: re.Pattern[str], cabecera: str, que: str, ruta: Path) -> re.Match[str]:
    coincidencia = patron.search(cabecera)
    if coincidencia is None:
        raise ValueError(f"{ruta.name}: no se encuentra {que} en la cabecera.")
    return coincidencia


def leer(nombre: str) -> ConjuntoNist:
    """Lee un conjunto por su nombre y valida su estructura."""
    ruta = CARPETA / f"{nombre}.dat"
    lineas = ruta.read_text(encoding="ascii").splitlines()
    cabecera = "\n".join(lineas[:60])

    desde, hasta, declaradas = (
        int(g) for g in _busca(_LINEAS_DE_DATOS, cabecera, "el intervalo de datos", ruta).groups()
    )
    observaciones = int(_busca(_OBSERVACIONES, cabecera, "el número de observaciones", ruta)[1])
    datos = tuple(float(linea) for linea in lineas[desde - 1 : hasta])

    if not len(datos) == declaradas == observaciones == hasta - desde + 1:
        raise ValueError(
            f"{ruta.name}: se leyeron {len(datos)} valores, pero la cabecera declara "
            f"{declaradas} en las líneas {desde} a {hasta} y {observaciones} observaciones."
        )

    dificultad = _DIFICULTAD.search(cabecera)
    return ConjuntoNist(
        nombre=nombre,
        datos=datos,
        media_certificada=_busca(_MEDIA, cabecera, "la media certificada", ruta)[1],
        desviacion_certificada=_busca(_DESVIACION, cabecera, "la desviación certificada", ruta)[1],
        dificultad=(
            None
            if dificultad is None
            else {"Lower": "baja", "Average": "media", "Higher": "alta"}[dificultad[1]]
        ),
    )
