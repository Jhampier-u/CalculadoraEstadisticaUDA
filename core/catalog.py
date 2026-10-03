"""Catálogo declarativo de estadísticos: nombre, definición, referencia y familia.

Una entrada por medida, con el texto que alimenta el panel de explicación y el
glosario. La Fase 2 vuelca este catálogo a la colección ``catalogo_estadisticos``
de MongoDB, donde el administrador puede editarlo sin tocar el código
(RF-EXP-06, Tabla 22).

Lo que vive aquí es lo que no depende del cálculo: la definición en lenguaje
llano y la referencia bibliográfica. La fórmula y la sustitución numérica se
componen en el módulo que calcula, porque dependen del convenio vigente y de
los datos concretos.

**Los textos, en su recurso** (RNF-I18N-01). El nombre, la definición, la referencia
y el término del glosario de cada medida están en la sección ``[catalogo]`` de
``core/es.toml``; aquí están su clave, su orden y su familia, que no son texto.

**Registrar una medida** (RNF-MAN-06). Una medida nueva necesita tres piezas, las
tres en el núcleo: su entrada aquí, con la familia con la que la ofrece el selector
de la pantalla, y sus textos en ``core/es.toml``; su función de cálculo, en el
registro de su módulo; y su fila en la matriz de compatibilidad
(:mod:`core.compatibility`), que dice qué escalas la admiten. La aplicación deriva de
ellas el selector, la interfaz de programación, el catálogo publicado y la entrada del
glosario, sin que haya que tocar nada fuera del núcleo;
``tests/unit/test_medida_nueva.py`` lo demuestra con una medida ficticia.

Cubre todas las medidas del núcleo. ``tests/unit/test_explicabilidad.py`` recorre
el catálogo entero y falla si alguna medida no tiene escenario de explicación o
devuelve una explicación con un campo obligatorio sin contenido.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from core.texts import section as _section
from core.texts import text as _text

__all__ = ["CATALOG", "MeasureFamily", "MeasureInfo", "measure_info"]


class MeasureFamily(StrEnum):
    """La familia de una medida en la obra de referencia, con la que la agrupa el selector.

    El orden de la declaración es el de los grupos en la pantalla.
    """

    COUNT = "recuento"
    CENTRAL_TENDENCY = "tendencia_central"
    DISPERSION = "dispersion"
    POSITION = "posicion"
    SHAPE = "forma"
    """La asimetría y la curtosis: las «medidas complementarias de forma» del Anexo A.7."""

    OTHER = "otras"
    TABLES = "tablas"


@dataclass(frozen=True, slots=True)
class MeasureInfo:
    """Ficha editorial de una medida."""

    key: str
    """Clave técnica, la misma que lleva el resultado."""

    label: str
    """Nombre de la medida tal y como se muestra al usuario."""

    definition: str
    """Qué es la medida, en lenguaje llano y sin jerga."""

    reference: str
    """De dónde sale la fórmula, según el Anexo A de la ERS."""

    family: MeasureFamily | None = None
    """Con qué familia la ofrece el selector de descriptivos; ``None`` si no se ofrece ahí.

    No se ofrecen ahí el diagrama de caja, que está en el módulo de gráficos, ni el cuantil
    genérico, que se pide como percentil, ni el tamaño de muestra y el margen de error, que
    tienen su propio módulo.
    """

    glossary_term: str | None = None
    """El término del glosario que explica la medida, cuando no es su propio nombre.

    «Cuartil», del Anexo D, explica el primer cuartil. Sin él, la medida tiene su propia entrada
    en el glosario, con su nombre y su definición.
    """


_FAMILIES: Final[Mapping[str, MeasureFamily | None]] = {
    "n": MeasureFamily.COUNT,
    "n_omitido": MeasureFamily.COUNT,
    "suma": MeasureFamily.OTHER,
    "media": MeasureFamily.CENTRAL_TENDENCY,
    "mediana": MeasureFamily.CENTRAL_TENDENCY,
    "moda": MeasureFamily.CENTRAL_TENDENCY,
    "varianza": MeasureFamily.DISPERSION,
    "desv_tipica": MeasureFamily.DISPERSION,
    "rango": MeasureFamily.DISPERSION,
    "cv": MeasureFamily.DISPERSION,
    "error_tipico": MeasureFamily.OTHER,
    "asimetria": MeasureFamily.SHAPE,
    "curtosis": MeasureFamily.SHAPE,
    "minimo": MeasureFamily.POSITION,
    "maximo": MeasureFamily.POSITION,
    "cuantil": None,
    "q1": MeasureFamily.POSITION,
    "q2": MeasureFamily.POSITION,
    "q3": MeasureFamily.POSITION,
    "ric": MeasureFamily.DISPERSION,
    "percentil": MeasureFamily.POSITION,
    "tabla_frecuencias": MeasureFamily.TABLES,
    "diagrama_caja": None,
    "diagrama_caja_ordinal": None,
    "tamano_muestra": None,
    "margen_error": None,
    "anderson_darling": None,
    "kolmogorov_smirnov": None,
    "shapiro_wilk": None,
}
"""Las medidas del catálogo, en su orden, con su familia. Sus textos, en ``core/es.toml``."""


def _entry(key: str, family: MeasureFamily | None) -> MeasureInfo:
    texts = _section("catalogo")["medidas"][key]
    return MeasureInfo(
        key=key,
        label=texts["nombre"],
        definition=texts["definicion"],
        reference=texts["referencia"],
        family=family,
        glossary_term=texts.get("termino_glosario"),
    )


_CATALOG: dict[str, MeasureInfo] = {key: _entry(key, family) for key, family in _FAMILIES.items()}
"""El registro del catálogo. Solo se escribe aquí; el resto del programa lee :data:`CATALOG`."""

CATALOG: Mapping[str, MeasureInfo] = MappingProxyType(_CATALOG)
"""Catálogo indexado por clave. Es de solo lectura: nadie lo modifica en caliente."""


def measure_info(key: str) -> MeasureInfo:
    """Devuelve la ficha de una medida.

    Raises:
        KeyError: si la medida no está catalogada. Un resultado sin ficha no
            podría llevar explicación completa, así que es un error de
            programación, no una entrada inválida.
    """
    try:
        return CATALOG[key]
    except KeyError:
        available = sorted(CATALOG)
        raise KeyError(
            _text("catalogo", "no_catalogada", clave=key, catalogadas=available)
        ) from None
