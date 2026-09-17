"""Catálogo declarativo de estadísticos: nombre, definición y referencia.

Una entrada por medida, con el texto que alimenta el panel de explicación y el
glosario. La Fase 2 vuelca este catálogo a la colección ``catalogo_estadisticos``
de MongoDB, donde el administrador puede editarlo sin tocar el código
(RF-EXP-06, Tabla 22).

Lo que vive aquí es lo que no depende del cálculo: la definición en lenguaje
llano y la referencia bibliográfica. La fórmula y la sustitución numérica se
componen en el módulo que calcula, porque dependen del convenio vigente y de
los datos concretos.

Cubre todas las medidas del núcleo. ``tests/unit/test_explicabilidad.py`` recorre
el catálogo entero y falla si alguna medida no tiene escenario de explicación o
devuelve una explicación con un campo obligatorio sin contenido.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

__all__ = ["CATALOG", "MeasureInfo", "measure_info"]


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


_ENTRADAS: tuple[MeasureInfo, ...] = (
    MeasureInfo(
        key="n",
        label="Casos válidos",
        definition="Número de observaciones con dato, es decir, sin contar las celdas vacías.",
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="n_omitido",
        label="Casos omitidos",
        definition="Número de celdas vacías, que quedan fuera de todos los cálculos.",
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="suma",
        label="Suma",
        definition="Total que se obtiene al sumar todos los valores.",
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="media",
        label="Media aritmética",
        definition=(
            "Valor que resultaría si el total se repartiera por igual entre todas las "
            "observaciones. Es sensible a los valores extremos."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="mediana",
        label="Mediana",
        definition=(
            "Valor central una vez ordenados los datos: la mitad de las observaciones "
            "queda por debajo y la otra mitad por encima. No le afectan los valores extremos."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="moda",
        label="Moda",
        definition=(
            "Valor que más veces se repite. Puede haber varios, y puede no haber ninguno "
            "si ningún valor se repite."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="varianza",
        label="Varianza",
        definition=(
            "Promedio de los cuadrados de las distancias de cada dato a la media. Mide "
            "la dispersión, pero en unidades al cuadrado, lo que dificulta interpretarla "
            "directamente."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="desv_tipica",
        label="Desviación típica",
        definition=(
            "Raíz cuadrada de la varianza. Mide cuánto se apartan los datos de la media, "
            "en las mismas unidades que los datos."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="rango",
        label="Rango",
        definition=(
            "Distancia entre el valor mayor y el menor. Es la medida de dispersión más "
            "sencilla y también la más sensible a un único valor atípico."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="cv",
        label="Coeficiente de variación",
        definition=(
            "Desviación típica expresada como porcentaje de la media. Permite comparar la "
            "dispersión de variables con unidades distintas. Solo tiene sentido en escalas "
            "de razón, es decir, con un cero absoluto."
        ),
        reference="Lind, cap. 3.",
    ),
    MeasureInfo(
        key="error_tipico",
        label="Error típico de la media",
        definition=(
            "Cuánto cabe esperar que varíe la media de una muestra a otra del mismo tamaño. "
            "Cuanto mayor es la muestra, menor es este error."
        ),
        reference="Lind, cap. 8.",
    ),
    MeasureInfo(
        key="asimetria",
        label="Coeficiente de asimetría",
        definition=(
            "Dice si los datos se reparten por igual a los dos lados de la media o se alargan "
            "hacia uno de ellos. Vale cero en una distribución simétrica, es negativo si la cola "
            "larga queda hacia los valores bajos y positivo si queda hacia los altos."
        ),
        reference=(
            "Lind, cap. 4; Joanes y Gill (1998); NIST/SEMATECH, e-Handbook of Statistical "
            "Methods, 1.3.5.11."
        ),
    ),
    MeasureInfo(
        key="curtosis",
        label="Coeficiente de curtosis",
        definition=(
            "Dice cuánto pesan los valores alejados de la media en comparación con una "
            "distribución normal. Se da como exceso sobre la normal: vale cero en ella, es "
            "positivo cuando hay más valores extremos y negativo cuando hay menos."
        ),
        reference=(
            "Joanes y Gill (1998); NIST/SEMATECH, e-Handbook of Statistical Methods, 1.3.5.11."
        ),
    ),
    MeasureInfo(
        key="minimo",
        label="Mínimo",
        definition="Valor más pequeño de los observados.",
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="maximo",
        label="Máximo",
        definition="Valor más grande de los observados.",
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="cuantil",
        label="Cuantil",
        definition=(
            "Valor que deja por debajo de sí una proporción determinada de las "
            "observaciones, una vez ordenadas."
        ),
        reference="Hyndman y Fan (1996); Lind, cap. 4.",
    ),
    MeasureInfo(
        key="q1",
        label="Primer cuartil",
        definition=(
            "Valor que deja por debajo la cuarta parte de las observaciones. Marca "
            "dónde empieza la mitad central de los datos."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="q2",
        label="Segundo cuartil",
        definition=(
            "Valor central: deja la mitad de las observaciones por debajo. Coincide "
            "con la mediana y no depende del método de cuantil elegido."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="q3",
        label="Tercer cuartil",
        definition=(
            "Valor que deja por debajo tres cuartas partes de las observaciones. Marca "
            "dónde termina la mitad central de los datos."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="ric",
        label="Rango intercuartílico",
        definition=(
            "Distancia entre el tercer y el primer cuartil, es decir, el recorrido de "
            "la mitad central de los datos. A diferencia del rango, no le afectan los "
            "valores extremos."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="percentil",
        label="Percentil",
        definition=(
            "Valor que deja por debajo de sí un porcentaje dado de las observaciones. "
            "El percentil 50 es la mediana."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="tabla_frecuencias",
        label="Tabla de frecuencias",
        definition=(
            "Recuento de cuántas observaciones toma cada valor o caen en cada intervalo, "
            "acompañado de la proporción que representan y de los totales acumulados."
        ),
        reference="Lind, cap. 2.",
    ),
    MeasureInfo(
        key="diagrama_caja",
        label="Diagrama de caja",
        definition=(
            "Representación del recorrido de los datos mediante los tres cuartiles: la caja "
            "abarca el 50 % central, los bigotes llegan al dato más extremo que no se "
            "considera atípico y los atípicos se dibujan uno a uno."
        ),
        reference="Lind, cap. 4.",
    ),
    MeasureInfo(
        key="diagrama_caja_ordinal",
        label="Diagrama de caja ordinal",
        definition=(
            "Representación del recorrido de una variable ordinal mediante sus tres "
            "cuartiles, obtenidos sin interpolar: la caja va del primer al tercer cuartil "
            "y los bigotes, de la categoría más baja a la más alta observadas. No tiene "
            "vallados ni valores atípicos, porque exigirían medir distancias entre categorías."
        ),
        reference="Lind, cap. 4; Hyndman y Fan (1996), tipo 1.",
    ),
    MeasureInfo(
        key="tamano_muestra",
        label="Tamaño de muestra",
        definition=(
            "Número de observaciones que hay que recoger para estimar una proporción o una "
            "media de la población con el nivel de confianza y el margen de error elegidos."
        ),
        reference="Lind, cap. 9, fórmulas 9-4 y 9-5; Cochran (1977).",
    ),
    MeasureInfo(
        key="margen_error",
        label="Margen de error alcanzable",
        definition=(
            "Precisión que permite una muestra del tamaño indicado: la semiamplitud del "
            "intervalo de confianza con el que se estimaría la proporción o la media."
        ),
        reference="Lind, cap. 9; Cochran (1977).",
    ),
)

CATALOG: Mapping[str, MeasureInfo] = MappingProxyType(
    {entrada.key: entrada for entrada in _ENTRADAS}
)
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
            f"La medida {key!r} no está en el catálogo. Catalogadas: {available}."
        ) from None
