"""Glosario: los términos que explica el tutorial (RF-TUT-03, RF-TUT-04).

Dos partes, con dos orígenes:

- :data:`ANEXO_D`, los 36 términos del Anexo D de la ERS v1.8. Los términos y sus definiciones se
  copian de la ERS tal cual, sin reescribirlos, con una salvedad: la del factor de corrección de
  población finita dice «error típico», como el resto de la aplicación, donde la ERS dice «error
  estándar».
- :func:`interface_terms`, los demás términos estadísticos que muestra la interfaz (decisión 10
  del E-28): las medidas del catálogo, los gráficos, las tablas de frecuencias, el diagrama de
  caja, los convenios de la Tabla 17, el muestreo y la explicación. Las entradas de las medidas
  se derivan del catálogo del núcleo (:mod:`core.catalog`), con su nombre y su definición, así
  que una medida nueva tiene su entrada sin tocar este módulo (RNF-MAN-06); las demás están
  escritas en el recurso.

**Los textos, en su recurso** (RNF-I18N-01). Los términos escritos, los del Anexo D y los de la
interfaz, están en ``glosario.toml``, junto a este módulo, que solo los lee.

Lo que no se escribe en el recurso es de dónde sale el resto de cada entrada: cuando el término
nombra un cálculo, su fórmula y su ejemplo numérico los escribe el propio motor sobre los conjuntos
del Anexo B al sembrar el glosario (:mod:`app.services.tutorial`), en lugar de transcribirse a mano,
que es como un ejemplo deja de coincidir con lo que calcula el programa. La referencia es la de
la medida en el catálogo, salvo cuando el término sale de otra obra del Anexo A.

Todas las entradas llevan ejemplo y referencia (RF-TUT-04), también los términos del Anexo D que no
son una medida. Los conceptos del cálculo, como «Determinismo» o «Variable nominal», se
ilustran con un cálculo del motor o de la aritmética de coma flotante; su referencia está en el
recurso. Los cuatro términos técnicos que no nombran ningún cálculo, «Contenedor», «Índice TTL»,
«OpenAPI» y «Trazabilidad», llevan en el recurso su ejemplo, que cuenta cómo lo usa esta
aplicación, y la referencia de su norma o su documentación.

El glosario vive en la base de datos y lo edita el administrador (RF-TUT-05): esto es solo la
semilla. Se siembra en este orden, primero el Anexo D, así que una base ya sembrada solo recibe
las entradas nuevas; la página lo presenta por orden alfabético.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from core.catalog import CATALOG

__all__ = [
    "ANEXO_D",
    "GlossaryTerm",
    "glossary",
    "glossary_order",
    "interface_terms",
    "measure_terms",
]


@dataclass(frozen=True, slots=True)
class GlossaryTerm:
    """Un término del glosario, con el cálculo que lo ilustra si lo tiene."""

    key: str
    term: str
    definition: str
    measure: str | None = None
    """El cálculo cuya fórmula y cuyo ejemplo ilustran el término; ``None`` si no nombra ninguno,
    como «Contenedor» o «OpenAPI». Es la clave de una medida del catálogo o la de una de las
    ilustraciones que compone :mod:`app.services.tutorial`."""

    reference: str | None = None
    """La referencia bibliográfica, cuando no es la de la medida que lo ilustra (Anexo A)."""

    formula: str | None = None
    """La fórmula en LaTeX, cuando el motor no la escribe en la explicación que lo ilustra."""

    example: str | None = None
    """El ejemplo, escrito, de un término que no nombra ningún cálculo (``measure`` es ``None``)."""


_FILE: Final = Path(__file__).with_name("glosario.toml")

_FIELDS: Final[Mapping[str, str]] = {
    "clave": "key",
    "termino": "term",
    "definicion": "definition",
    "calculo": "measure",
    "referencia": "reference",
    "formula": "formula",
    "ejemplo": "example",
}
"""Los campos de un término en ``glosario.toml``, con su atributo. Uno que no esté aquí es un error."""


def _terms(entries: Iterable[Mapping[str, Any]]) -> tuple[GlossaryTerm, ...]:
    return tuple(
        GlossaryTerm(**{_FIELDS[name]: value for name, value in entry.items()}) for entry in entries
    )


with _FILE.open("rb") as _source:
    _RESOURCE: Final = tomllib.load(_source)

ANEXO_D: Final[tuple[GlossaryTerm, ...]] = _terms(_RESOURCE["anexo_d"])
"""Los 36 términos de la Tabla 47 de la ERS v1.8, en el orden del Anexo D."""

_WRITTEN_TERMS: Final[tuple[GlossaryTerm, ...]] = _terms(_RESOURCE["interfaz"])
"""Los términos de la interfaz que no son una medida del catálogo, por orden alfabético.

Las familias de medidas, los gráficos, los elementos de la caja y de la tabla de frecuencias, los
convenios y el muestreo. Las medidas no están en el recurso: :func:`measure_terms`.
"""

_COMBINING_TILDE: Final = chr(0x0303)
"""La tilde de la ñ, que la descomposición NFKD separa de su n."""


def glossary_order(term: str) -> tuple[str, str]:
    """Clave del orden alfabético del español para un término del glosario (RF-TUT-03).

    Sin distinguir tildes ni mayúsculas, con la ñ detrás de la n y los superíndices como letras
    («Regla 2ᵏ» va como «regla 2k»). El término mismo desempata, para que el orden no dependa
    del de llegada.
    """
    letters: list[str] = []
    for character in unicodedata.normalize("NFKD", term.casefold()):
        if character == _COMBINING_TILDE and letters and letters[-1] == "n":
            letters.append("~")  # «~» va detrás de cualquier letra
        elif not unicodedata.combining(character):
            letters.append(character)
    return "".join(letters), term


def _plain(term: str) -> str:
    """El nombre sin tildes ni mayúsculas, para saber si dos nombres son el mismo término."""
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", term.casefold())
        if not unicodedata.combining(character)
    )


def _key(term: str) -> str:
    """La clave de una entrada a partir de su nombre: «Media aritmética» es ``media_aritmetica``."""
    return re.sub(r"[^0-9a-z]+", "_", _plain(term)).strip("_")


def measure_terms(named: Iterable[GlossaryTerm]) -> tuple[GlossaryTerm, ...]:
    """Una entrada por cada medida del catálogo del núcleo que el glosario todavía no explica.

    Se derivan de los metadatos del núcleo en cada llamada (RNF-MAN-06): el nombre y la definición
    son los del catálogo, la clave sale del nombre y el ejemplo lo calcula el propio motor con la
    medida (:mod:`app.services.tutorial`). Una medida no tiene entrada propia si el catálogo dice
    que la explica otro término (``glossary_term``), como «Cuartil» al primer cuartil, o si su
    nombre ya es el de una entrada, como el coeficiente de variación, que está en el Anexo D.
    """
    known = {_plain(term.term) for term in named}
    derived: list[GlossaryTerm] = []
    for key, info in CATALOG.items():
        name = info.glossary_term or info.label
        if _plain(name) in known:
            continue
        known.add(_plain(name))
        derived.append(
            GlossaryTerm(key=_key(name), term=name, definition=info.definition, measure=key)
        )
    return tuple(derived)


def interface_terms() -> tuple[GlossaryTerm, ...]:
    """Los términos estadísticos que muestra la interfaz y no están en el Anexo D, por orden alfabético.

    Los escritos en el recurso y los de las medidas del catálogo del núcleo que el Anexo D no explica.
    """
    measures = measure_terms((*ANEXO_D, *_WRITTEN_TERMS))
    return tuple(sorted((*_WRITTEN_TERMS, *measures), key=lambda term: glossary_order(term.term)))


def glossary() -> tuple[GlossaryTerm, ...]:
    """El glosario completo, en el orden en que se siembra: primero el Anexo D."""
    return ANEXO_D + interface_terms()
