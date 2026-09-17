"""Glosario: los términos que explica el tutorial (RF-TUT-03, RF-TUT-04).

Dos partes, con dos orígenes:

- :data:`ANEXO_D`, los 31 términos del Anexo D de la ERS. Los términos y sus definiciones se
  copian de la ERS tal cual, sin reescribirlos, con una salvedad: la del factor de corrección de
  población finita dice «error típico», como el resto de la aplicación, donde la ERS dice «error
  estándar».
- :func:`interface_terms`, los demás términos estadísticos que muestra la interfaz (decisión 10
  del E-28): las medidas del catálogo, los gráficos, las tablas de frecuencias, el diagrama de
  caja, los convenios de la Tabla 17, el muestreo y la explicación. Las entradas de las medidas
  se derivan del catálogo del núcleo (:mod:`core.catalog`), con su nombre y su definición, así
  que una medida nueva tiene su entrada sin tocar este módulo (RNF-MAN-06); las demás se escriben
  aquí.

Lo que no se escribe aquí es de dónde sale el resto de cada entrada: cuando el término nombra
un cálculo, su fórmula y su ejemplo numérico los escribe el propio motor sobre los conjuntos del
Anexo B al sembrar el glosario (:mod:`app.services.tutorial`), en lugar de transcribirse a mano,
que es como un ejemplo deja de coincidir con lo que calcula el programa. La referencia es la de
la medida en el catálogo, salvo cuando el término sale de otra obra del Anexo A.

Todas las entradas llevan ejemplo y referencia (RF-TUT-04), también los trece términos del Anexo D
que no son una medida. Los conceptos del cálculo, como «Determinismo» o «Variable nominal», se
ilustran con un cálculo del motor o de la aritmética de coma flotante; su referencia se escribe
aquí. Los cuatro términos técnicos que no nombran ningún cálculo, «Contenedor», «Índice TTL»,
«OpenAPI» y «Trazabilidad», llevan aquí escritos su ejemplo, que cuenta cómo lo usa esta
aplicación, y la referencia de su norma o su documentación.

El glosario vive en la base de datos y lo edita el administrador (RF-TUT-05): esto es solo la
semilla. Se siembra en este orden, primero el Anexo D, así que una base ya sembrada solo recibe
las entradas nuevas; la página lo presenta por orden alfabético.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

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


ANEXO_D: Final[tuple[GlossaryTerm, ...]] = (
    GlossaryTerm(
        key="amplitud_de_clase",
        term="Amplitud de clase",
        definition="Anchura de cada intervalo en una tabla de frecuencias agrupada.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="cancelacion_catastrofica",
        term="Cancelación catastrófica",
        definition="Pérdida grave de precisión que se produce al restar dos números en coma flotante muy próximos entre sí. Es la razón por la que la varianza no debe calcularse restando el cuadrado de la suma.",
        measure="cancelacion_catastrofica",
        reference="Goldberg (1991), What Every Computer Scientist Should Know About Floating-Point Arithmetic; NIST, Statistical Reference Datasets, NumAcc3 y NumAcc4.",
    ),
    GlossaryTerm(
        key="coeficiente_de_variacion",
        term="Coeficiente de variación",
        definition="Cociente entre la desviación típica y la media, expresado en porcentaje. Permite comparar la dispersión de variables con unidades distintas.",
        measure="cv",
    ),
    GlossaryTerm(
        key="contenedor",
        term="Contenedor",
        definition="Unidad de empaquetado que agrupa una aplicación con todas sus dependencias, de modo que se ejecute igual en cualquier máquina que disponga del motor correspondiente.",
        measure=None,
        reference="Docker, documentación oficial: «What is a container?».",
        example="Esta aplicación se despliega con «docker compose up -d --build», que arranca 3 contenedores: el proxy nginx, la aplicación y MongoDB 8.0. Cada uno lleva dentro todo lo que necesita, así que el mismo despliegue funciona igual en cualquier servidor que tenga Docker.",
    ),
    GlossaryTerm(
        key="convenio_de_calculo",
        term="Convenio de cálculo",
        definition="Decisión metodológica que, siendo válidas varias alternativas, determina el valor concreto que devuelve una medida. En este documento se refiere a la base de la varianza, el método de cuantil, la regla de intervalos y el criterio de valores atípicos.",
        measure="convenio_de_calculo",
        reference="Lind, Marchal y Wathen, cap. 3 y 4; Hyndman y Fan (1996).",
    ),
    GlossaryTerm(
        key="cuantil",
        term="Cuantil",
        definition="Valor que deja por debajo de sí una proporción determinada de las observaciones ordenadas.",
        measure="percentil",
    ),
    GlossaryTerm(
        key="cuartil",
        term="Cuartil",
        definition="Cuantil de orden 0.25, 0.50 o 0.75.",
        measure="q1",
    ),
    GlossaryTerm(
        key="determinismo",
        term="Determinismo",
        definition="Propiedad de un sistema que devuelve siempre el mismo resultado ante las mismas entradas. Es el criterio central de este proyecto.",
        measure="determinismo",
        reference="IEEE 754-2019, apartado 11: Reproducible floating-point results.",
    ),
    GlossaryTerm(
        key="doble_pasada_corregida",
        term="Doble pasada corregida",
        definition="Método de cálculo de la varianza que suma los cuadrados de las desviaciones respecto de la media con sumas exactamente redondeadas y resta después el efecto del error de redondeo de la propia media. Su resultado no depende del orden de los datos (Anexo A.2).",
        measure="varianza",
    ),
    GlossaryTerm(
        key="escala_de_medida",
        term="Escala de medida",
        definition="Clasificación de una variable según el tipo de operación que admite: métrica, ordinal o nominal.",
        measure="escala_de_medida",
        reference="Stevens (1946); Lind, Marchal y Wathen, cap. 1.",
    ),
    GlossaryTerm(
        key="factor_de_correccion_de_poblacion_finita",
        term="Factor de corrección de población finita",
        definition="Ajuste que reduce el error típico, y con él el tamaño de muestra necesario, cuando la muestra representa una fracción apreciable de la población.",
        measure="tamano_muestra",
    ),
    GlossaryTerm(
        key="frecuencia_absoluta",
        term="Frecuencia absoluta",
        definition="Número de observaciones que pertenecen a una clase o categoría.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="frecuencia_acumulada",
        term="Frecuencia acumulada",
        definition="Suma de las frecuencias de una clase y de todas las anteriores.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="frecuencia_relativa",
        term="Frecuencia relativa",
        definition="Cociente entre la frecuencia absoluta y el número total de observaciones válidas.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="indice_ttl",
        term="Índice TTL",
        definition="Índice de base de datos que elimina automáticamente los documentos una vez transcurrido un plazo. Es el mecanismo que hace efectiva la caducidad de las sesiones anónimas.",
        measure=None,
        reference="MongoDB, manual de MongoDB 8.0: «TTL Indexes».",
        example="Un conjunto de datos de una sesión anónima modificado por última vez a las 10:00 guarda en su campo expiraEn las 10:00 del día siguiente, 24 horas después. El índice TTL de la colección conjuntos_datos, con expireAfterSeconds a 0, hace que MongoDB lo borre en la primera de sus pasadas de limpieza tras esa hora, que se repiten cada 60 segundos.",
    ),
    GlossaryTerm(
        key="marca_de_clase",
        term="Marca de clase",
        definition="Punto medio de un intervalo de clase.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="margen_de_error",
        term="Margen de error",
        definition="Semiamplitud del intervalo de confianza; precisión con la que se estima un parámetro poblacional.",
        measure="margen_error",
    ),
    GlossaryTerm(
        key="metodo_de_cuantil",
        term="Método de cuantil",
        definition="Regla concreta para calcular un cuantil a partir de los valores ordenados. Hyndman y Fan catalogaron nueve; este sistema implementa los tipos 6 y 7, que interpolan, para las variables métricas, y el tipo 1, que no interpola, para las ordinales.",
        measure="q3",
    ),
    GlossaryTerm(
        key="nivel_de_confianza",
        term="Nivel de confianza",
        definition="Probabilidad de que el intervalo construido a partir de la muestra contenga el verdadero valor del parámetro poblacional.",
        measure="tamano_muestra",
    ),
    GlossaryTerm(
        key="openapi",
        term="OpenAPI",
        definition="Formato estándar de descripción de interfaces REST, legible por personas y por máquinas.",
        measure=None,
        reference="OpenAPI Initiative, OpenAPI Specification 3.1.0 (2021).",
        example="Esta aplicación describe su interfaz de programación con OpenAPI 3.1 en /api/v1/openapi.json y la presenta navegable en /api/v1/docs. La descripción dice, por ejemplo, que POST /api/v1/analyses recibe el conjunto, las variables y las medidas, y que responde 201 con los resultados o 422 si la petición no es válida.",
    ),
    GlossaryTerm(
        key="rango_intercuartilico",
        term="Rango intercuartílico",
        definition="Diferencia entre el tercer y el primer cuartil. Mide la dispersión de la mitad central de los datos y es robusto frente a valores atípicos.",
        measure="ric",
    ),
    GlossaryTerm(
        key="regla_2k",
        term="Regla 2ᵏ",
        definition="Regla para determinar el número de clases de una tabla de frecuencias: el menor entero k tal que 2ᵏ sea mayor o igual que el número de observaciones.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="strd",
        term="StRD",
        definition="Statistical Reference Datasets. Colección de conjuntos de datos publicada por el NIST con valores certificados, empleada para acreditar la exactitud numérica de un programa estadístico.",
        measure="strd",
        reference="NIST, Statistical Reference Datasets: Univariate Summary Statistics, NumAcc1.",
    ),
    GlossaryTerm(
        key="suma_exactamente_redondeada",
        term="Suma exactamente redondeada",
        definition="Suma en coma flotante cuyo resultado es el número representable más próximo a la suma exacta de los sumandos, sea cual sea su orden. En Python la proporciona math.fsum.",
        measure="suma_exactamente_redondeada",
        reference="Shewchuk (1997); documentación de Python: math.fsum.",
    ),
    GlossaryTerm(
        key="trazabilidad",
        term="Trazabilidad",
        definition="Capacidad de seguir el rastro de una necesidad a través de los requisitos, el diseño, la implementación y las pruebas.",
        measure=None,
        reference="ISO/IEC/IEEE 29148:2018.",
        example="El requisito RF-CAL-06 de la especificación, calcular la varianza por doble pasada corregida, se implementa en el núcleo de cálculo y se verifica con los 8 conjuntos del NIST de la Tabla 29: si una de esas comprobaciones falla, se sabe qué requisito deja de cumplirse y qué código hay que revisar.",
    ),
    GlossaryTerm(
        key="valor_atipico",
        term="Valor atípico",
        definition="Observación que se aleja del resto de forma llamativa. En este sistema se identifica con el criterio de Tukey: fuera del intervalo definido por los cuartiles más o menos 1.5 veces el rango intercuartílico.",
        measure="diagrama_caja",
    ),
    GlossaryTerm(
        key="variable_metrica",
        term="Variable métrica",
        definition="Variable numérica sobre la que las operaciones aritméticas tienen significado.",
        measure="variable_metrica",
        reference="Lind, Marchal y Wathen, cap. 1.",
    ),
    GlossaryTerm(
        key="variable_nominal",
        term="Variable nominal",
        definition="Variable categórica sin orden natural entre sus categorías.",
        measure="variable_nominal",
        reference="Lind, Marchal y Wathen, cap. 1.",
    ),
    GlossaryTerm(
        key="variable_ordinal",
        term="Variable ordinal",
        definition="Variable categórica cuyas categorías admiten un orden, pero sin distancia numérica interpretable entre ellas.",
        measure="variable_ordinal",
        reference="Lind, Marchal y Wathen, cap. 1; Hyndman y Fan (1996).",
    ),
    GlossaryTerm(
        key="varianza_muestral",
        term="Varianza muestral",
        definition="Suma de los cuadrados de las desviaciones respecto de la media, dividida entre n − 1. Es el estimador insesgado de la varianza poblacional.",
        measure="varianza",
    ),
    GlossaryTerm(
        key="varianza_poblacional",
        term="Varianza poblacional",
        definition="Suma de los cuadrados de las desviaciones respecto de la media, dividida entre N. Se emplea cuando los datos constituyen la población completa.",
        measure="varianza_poblacional",
    ),
)
"""Los 31 términos de la Tabla 46, en el orden del Anexo D."""

_WRITTEN_TERMS: Final[tuple[GlossaryTerm, ...]] = (
    GlossaryTerm(
        key="base_muestral",
        term="Base muestral",
        definition="Convenio que divide la suma de los cuadrados de las desviaciones entre n − 1 al calcular la varianza y la desviación típica. Es el valor por defecto y el que corresponde cuando los datos son una muestra de una población mayor.",
        measure="desv_tipica",
    ),
    GlossaryTerm(
        key="base_poblacional",
        term="Base poblacional",
        definition="Convenio que divide la suma de los cuadrados de las desviaciones entre N al calcular la varianza y la desviación típica. Corresponde cuando los datos son la población completa.",
        measure="desv_tipica_poblacional",
    ),
    GlossaryTerm(
        key="bigote",
        term="Bigote",
        definition="Línea del diagrama de caja que va desde la caja hasta el dato observado más extremo que queda dentro del vallado. No llega al vallado: llega a un dato que existe.",
        measure="diagrama_caja",
        reference="Tukey (1977); Lind, Marchal y Wathen, cap. 4.",
    ),
    GlossaryTerm(
        key="correccion_por_poblacion_finita",
        term="Corrección por población finita",
        definition="Ajuste del tamaño de muestra cuando se conoce el tamaño N de la población: el tamaño calculado para una población infinita, n₀, pasa a ser n₀ N / (N + n₀ − 1). Reduce la muestra necesaria cuando sería una parte apreciable de la población.",
        measure="tamano_muestra",
        reference="Cochran (1977); Lind, Marchal y Wathen, cap. 9.",
    ),
    GlossaryTerm(
        key="cuantil_de_tipo_6",
        term="Cuantil de tipo 6",
        definition="Método de cuantil de Hyndman y Fan que sitúa el orden p en la posición h = (n + 1) p e interpola entre los dos valores ordenados que la rodean. Es la alternativa del convenio y coincide con CUARTIL.EXC de Excel.",
        measure="q3_tipo_6",
        reference="Hyndman y Fan (1996); Lind, Marchal y Wathen, cap. 4.",
    ),
    GlossaryTerm(
        key="cuantil_de_tipo_7",
        term="Cuantil de tipo 7",
        definition="Método de cuantil de Hyndman y Fan que sitúa el orden p en la posición h = (n − 1) p + 1 e interpola entre los dos valores ordenados que la rodean. Es el valor por defecto y coincide con CUARTIL.INC de Excel, con NumPy y con R.",
        measure="q3",
        reference="Hyndman y Fan (1996); Lind, Marchal y Wathen, cap. 4.",
    ),
    GlossaryTerm(
        key="dispersion",
        term="Dispersión",
        definition="Familia de medidas que dicen cuánto se separan los datos entre sí o respecto de su centro: la varianza, la desviación típica, el rango, el rango intercuartílico y el coeficiente de variación.",
        measure="dispersion",
        reference="Lind, Marchal y Wathen, cap. 3.",
    ),
    GlossaryTerm(
        key="forma",
        term="Forma",
        definition="Familia de medidas que describen la forma de la distribución: el coeficiente de asimetría, que dice si los datos se alargan hacia uno de los lados de la media, y el coeficiente de curtosis, que dice cuánto pesan los valores extremos frente a una distribución normal.",
        measure="forma",
        reference="Lind, Marchal y Wathen, cap. 4; Joanes y Gill (1998).",
    ),
    GlossaryTerm(
        key="frecuencia_absoluta_acumulada",
        term="Frecuencia absoluta acumulada",
        definition="Número de observaciones de una clase y de todas las anteriores, Fᵢ. La de la última clase es el total de observaciones válidas.",
        measure="frecuencias_absolutas_acumuladas",
    ),
    GlossaryTerm(
        key="frecuencia_relativa_acumulada",
        term="Frecuencia relativa acumulada",
        definition="Proporción de observaciones de una clase y de todas las anteriores, Hᵢ = Fᵢ / n. La de la última clase vale 1. En escala ordinal decide los cuantiles: el de orden p es la primera categoría cuya Hᵢ alcanza p.",
        measure="frecuencias_relativas_acumuladas",
    ),
    GlossaryTerm(
        key="grafico_de_barras",
        term="Gráfico de barras",
        definition="Gráfico con una barra por categoría, de altura igual a su frecuencia. Se usa con variables nominales y ordinales, y con una métrica agrupada antes en intervalos de clase.",
        measure="grafico_barras",
        reference="Lind, Marchal y Wathen, cap. 2.",
    ),
    GlossaryTerm(
        key="grafico_de_lineas",
        term="Gráfico de líneas",
        definition="Gráfico que une con segmentos los puntos sucesivos de una serie. Solo tiene sentido si la sucesión significa algo: el orden de las filas, otra variable que las ordene o el orden declarado de las categorías de una variable ordinal.",
        measure="grafico_lineas",
        reference="Lind, Marchal y Wathen, cap. 2.",
    ),
    GlossaryTerm(
        key="grafico_de_pastel",
        term="Gráfico de pastel",
        definition="Círculo dividido en sectores, uno por categoría, cada uno proporcional a su frecuencia relativa. Con muchas categorías se lee mal, y las menos frecuentes pueden reunirse en «Otros».",
        measure="grafico_pastel",
        reference="Lind, Marchal y Wathen, cap. 2.",
    ),
    GlossaryTerm(
        key="histograma",
        term="Histograma",
        definition="Gráfico de una variable métrica agrupada en intervalos de clase: barras contiguas, sin huecos entre ellas, cada una tan ancha como su intervalo y tan alta como su frecuencia.",
        measure="grafico_histograma",
        reference="Lind, Marchal y Wathen, cap. 2.",
    ),
    GlossaryTerm(
        key="interpolacion",
        term="Interpolación",
        definition="Paso del cálculo de un cuantil cuando su posición h no es un número entero: el resultado queda entre los dos valores ordenados que rodean a h, a una distancia del menor proporcional a la parte decimal de h. En escala ordinal no se interpola.",
        measure="q3",
        reference="Hyndman y Fan (1996); Lind, Marchal y Wathen, cap. 4.",
    ),
    GlossaryTerm(
        key="intervalo_de_clase",
        term="Intervalo de clase",
        definition="Cada uno de los tramos en que se reparte el recorrido de una variable métrica para tabularla. Incluye su límite inferior y excluye el superior, salvo el último, que incluye los dos, de modo que cada observación cae en uno y solo en uno.",
        measure="intervalos_de_clase",
    ),
    GlossaryTerm(
        key="limite_de_clase",
        term="Límite de clase",
        definition="Cada uno de los dos extremos de un intervalo de clase. El inferior de la primera clase es el múltiplo de la amplitud inmediatamente inferior o igual al mínimo observado.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="numero_de_clases",
        term="Número de clases",
        definition="Cuántos intervalos tiene una tabla de frecuencias. Lo da la regla del convenio vigente, la regla 2ᵏ o la de Freedman-Diaconis, o se fija a mano; si con él alguna observación quedara fuera, se añaden clases hasta cubrirla.",
        measure="tabla_frecuencias",
    ),
    GlossaryTerm(
        key="posicion",
        term="Posición",
        definition="Familia de medidas que dicen dónde queda un valor dentro de los datos ordenados: el mínimo, el máximo, los cuartiles y los percentiles.",
        measure="posicion",
        reference="Lind, Marchal y Wathen, cap. 4.",
    ),
    GlossaryTerm(
        key="proporcion",
        term="Proporción",
        definition="Parte de la población que tiene la característica que se estudia, en tanto por uno: 0.5 es la mitad. Para calcular el tamaño de muestra con que estimarla, p es la proporción que se espera encontrar; sin una estimación previa se usa p = 0.5, que hace máximo el producto p (1 − p) y con él el tamaño de muestra, por lo que es el valor más conservador.",
        measure="tamano_muestra",
        reference="Cochran (1977); Lind, Marchal y Wathen, cap. 9.",
    ),
    GlossaryTerm(
        key="puntuacion_z",
        term="Puntuación z",
        definition="Valor de la normal tipificada que deja en su centro la probabilidad del nivel de confianza, de modo que fuera quedan α/2 a cada lado. Se calcula con la función de distribución normal tipificada inversa, no se lee de una tabla.",
        measure="tamano_muestra",
        reference="Lind, Marchal y Wathen, cap. 9.",
        formula="z = \\Phi^{-1}\\left(1 - \\frac{\\alpha}{2}\\right)",
    ),
    GlossaryTerm(
        key="regla_de_freedman_diaconis",
        term="Regla de Freedman-Diaconis",
        definition="Regla alternativa para el número de clases: la amplitud es a = 2 · RIC · n^(−1/3), y el número de clases, el recorrido de los datos entre a, redondeado hacia arriba. Es más robusta que la regla 2ᵏ ante valores atípicos.",
        measure="tabla_frecuencias_freedman_diaconis",
        reference="Freedman y Diaconis (1981).",
    ),
    GlossaryTerm(
        key="tamano_de_la_poblacion",
        term="Tamaño de la población",
        definition="Número total N de elementos de la población que se estudia. Si se conoce, el tamaño de muestra se ajusta con la corrección por población finita, que lo reduce; si no se indica, la población se trata como infinita.",
        measure="tamano_muestra",
        reference="Cochran (1977); Lind, Marchal y Wathen, cap. 9.",
    ),
    GlossaryTerm(
        key="tendencia_central",
        term="Tendencia central",
        definition="Familia de medidas que resumen en un solo valor dónde se concentran los datos: la media aritmética, la mediana y la moda.",
        measure="tendencia_central",
        reference="Lind, Marchal y Wathen, cap. 3.",
    ),
    GlossaryTerm(
        key="vallado",
        term="Vallado",
        definition="Umbral del diagrama de caja: el primer cuartil menos k veces el rango intercuartílico, y el tercer cuartil más k veces. Con el criterio de Tukey k vale 1.5, o 3 con la alternativa, y lo que queda fuera es un valor atípico. No tiene por qué coincidir con ningún dato.",
        measure="diagrama_caja",
        reference="Tukey (1977); Lind, Marchal y Wathen, cap. 4.",
    ),
)
"""Los términos de la interfaz que no son una medida del catálogo, por orden alfabético.

Las familias de medidas, los gráficos, los elementos de la caja y de la tabla de frecuencias, los
convenios y el muestreo. Las medidas no se escriben aquí: :func:`measure_terms`.
"""

_COMBINING_TILDE: Final = unicodedata.lookup("COMBINING TILDE")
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

    Los que se escriben aquí y los de las medidas del catálogo del núcleo que el Anexo D no explica.
    """
    measures = measure_terms((*ANEXO_D, *_WRITTEN_TERMS))
    return tuple(sorted((*_WRITTEN_TERMS, *measures), key=lambda term: glossary_order(term.term)))


def glossary() -> tuple[GlossaryTerm, ...]:
    """El glosario completo, en el orden en que se siembra: primero el Anexo D."""
    return ANEXO_D + interface_terms()
