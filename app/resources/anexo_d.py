"""Glosario del Anexo D de la ERS: los términos que explica el tutorial (RF-TUT-03, RF-TUT-04).

Los términos y sus definiciones se copian de la ERS tal cual, sin reescribirlos. Lo que no está
en la ERS es de dónde sale el resto de la entrada: cuando el término nombra un cálculo, su
fórmula y su ejemplo numérico los escribe el propio motor sobre el Anexo B.1 al sembrar el
glosario (:mod:`app.services.tutorial`), en lugar de transcribirse a mano, que es como un
ejemplo deja de coincidir con lo que calcula el programa.

El glosario vive en la base de datos y lo edita el administrador (RF-TUT-05): esto es solo la
semilla.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

__all__ = ["GLOSSARY", "GlossaryTerm"]


@dataclass(frozen=True, slots=True)
class GlossaryTerm:
    """Un término del Anexo D, con el cálculo que lo ilustra si lo tiene."""

    key: str
    term: str
    definition: str
    measure: str | None = None
    """La clave del catálogo cuya fórmula y cuyo ejemplo ilustran el término; ``None`` si no
    nombra ningún cálculo, como «Contenedor» o «OpenAPI»."""


GLOSSARY: Final[tuple[GlossaryTerm, ...]] = (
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
        measure=None,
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
    ),
    GlossaryTerm(
        key="convenio_de_calculo",
        term="Convenio de cálculo",
        definition="Decisión metodológica que, siendo válidas varias alternativas, determina el valor concreto que devuelve una medida. En este documento se refiere a la base de la varianza, el método de cuantil, la regla de intervalos y el criterio de valores atípicos.",
        measure=None,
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
        measure=None,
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
        measure=None,
    ),
    GlossaryTerm(
        key="factor_de_correccion_de_poblacion_finita",
        term="Factor de corrección de población finita",
        definition="Ajuste que reduce el error estándar, y con él el tamaño de muestra necesario, cuando la muestra representa una fracción apreciable de la población.",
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
        measure=None,
    ),
    GlossaryTerm(
        key="suma_exactamente_redondeada",
        term="Suma exactamente redondeada",
        definition="Suma en coma flotante cuyo resultado es el número representable más próximo a la suma exacta de los sumandos, sea cual sea su orden. En Python la proporciona math.fsum.",
        measure=None,
    ),
    GlossaryTerm(
        key="trazabilidad",
        term="Trazabilidad",
        definition="Capacidad de seguir el rastro de una necesidad a través de los requisitos, el diseño, la implementación y las pruebas.",
        measure=None,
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
        measure=None,
    ),
    GlossaryTerm(
        key="variable_nominal",
        term="Variable nominal",
        definition="Variable categórica sin orden natural entre sus categorías.",
        measure=None,
    ),
    GlossaryTerm(
        key="variable_ordinal",
        term="Variable ordinal",
        definition="Variable categórica cuyas categorías admiten un orden, pero sin distancia numérica interpretable entre ellas.",
        measure=None,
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
