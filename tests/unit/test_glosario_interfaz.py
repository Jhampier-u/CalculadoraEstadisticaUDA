"""El glosario explica los términos estadísticos que muestra la interfaz (RF-TUT-03, E-28).

RF-TUT-03: «un glosario consultable con todos los términos estadísticos que aparecen en la
interfaz». La revisión E-28 encontró que el glosario tenía los 31 términos del Anexo D y le
faltaban los que la pantalla enseña a todas horas: media aritmética, mediana, histograma… La
decisión 10 pide una prueba que cruce las etiquetas de la interfaz con las entradas del glosario.

**Qué fuentes se cruzan.** No todo texto de la pantalla es un término estadístico («Saltar a los
datos» no lo es), así que las fuentes se declaran aquí, cada una con su motivo:

1. Las etiquetas del catálogo del núcleo (:data:`core.catalog.CATALOG`), todas: son los nombres
   con que la pantalla ofrece las medidas, titula las filas de sus tablas y abre su explicación.
2. Los textos de la pantalla (``[pantalla]`` y ``[graficos]`` de ``es.toml``) que nombran un
   término: los gráficos de la Tabla 18, las familias de medidas del selector, las columnas de la
   tabla de frecuencias, los elementos del diagrama de caja, los intervalos fijados a mano, los
   convenios, el módulo de muestreo, la explicación y la escala de medida de la rejilla.
3. Los convenios de la Tabla 17, con cada alternativa del panel de convenios. Una etiqueta como
   «Muestral (n − 1)» o «Manual» no es el nombre de un término, sino una opción de su grupo, así
   que se declara qué entrada la explica; la correspondencia se comprueba con las palabras del
   grupo y de la opción, y cada alternativa que admita el esquema tiene que estar declarada.
   Los decimales de presentación no se cruzan: son de presentación, no un término estadístico.
4. Las escalas de medida, igual que las alternativas de un convenio.

**Cómo se comparan.** Sin tildes ni mayúsculas, con los superíndices como letras (2ᵏ es 2k), sin
lo que va entre paréntesis ni entre llaves, sin signos y sin artículos ni preposiciones. Una
etiqueta de la interfaz puede ir en plural («Valores atípicos») o llevar un calificativo que el
glosario no repite («Primer cuartil», «Bigote inferior», «Margen de error alcanzable»), y una que
une dos conceptos con «y» o con «e» cuenta como dos. Con eso, la etiqueta tiene que ser el nombre
de una entrada: no basta con que lo contenga.

Escritas antes que las entradas nuevas.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from typing import Final, get_args

import pytest

from app.resources import text
from app.resources.anexo_d import glossary
from app.schemas.common import CalculationOptions, IntervalRule, OutlierRule, VarianceBase
from core.catalog import CATALOG
from core.models import Scale

PANTALLA: Final[dict[str, tuple[str, ...]]] = {
    "los gráficos de la Tabla 18": (
        "grafico_histograma",
        "grafico_barras",
        "grafico_caja",
        "grafico_lineas",
        "grafico_pastel",
    ),
    "las familias de medidas del selector": (
        "medidas_tendencia_central",
        "medidas_dispersion",
        "medidas_posicion",
        "medidas_forma",
    ),
    "las columnas de la tabla de frecuencias": (
        "frecuencias_fi_nombre",
        "frecuencias_hi_nombre",
        "frecuencias_fa_nombre",
        "frecuencias_ha_nombre",
        "frecuencias_marca",
    ),
    "los elementos del diagrama de caja": ("caja_bigote_inferior", "caja_bigote_superior"),
    "los intervalos fijados a mano": (
        "intervalos_numero_clases",
        "intervalos_amplitud",
        "intervalos_limite_inferior",
    ),
    "los convenios": ("convenios", "criterio_atipicos"),
    "el módulo de muestreo": (
        "modulo_muestra",
        "muestra_confianza_leyenda",
        "muestra_campo_margen",
        "muestra_campo_proporcion",
        "muestra_campo_desviacion",
        "muestra_campo_tamano",
        "muestra_correccion",
        "muestra_margen_alcanzable",
    ),
    "la explicación": ("explicacion_ordenacion", "explicacion_posicion"),
    "la escala de cada columna de la rejilla": ("rejilla_escala_de",),
}
"""Las claves de ``[pantalla]`` que nombran un término estadístico, agrupadas por dónde salen."""

GRAFICOS: Final = ("vallado_inferior", "vallado_superior", "atipicos")
"""Las de ``[graficos]``: la leyenda y los elementos que dibuja el diagrama de caja."""

EXPORTACION: Final = (
    "muestra_z",
    "muestra_fcp",
    "muestra_proporcion_usada",
    "muestra_desviacion",
    "muestra_poblacion",
)
"""Las de ``[exportacion]`` que la tarjeta de muestreo también enseña en la pantalla (E-28): el
módulo de muestreo llegó a la pantalla después de escribirse esta prueba, y no se cruzaba."""

CONVENIOS: Final[dict[tuple[str, str], str]] = {
    ("baseVarianza", "muestral"): "base_muestral",
    ("baseVarianza", "poblacional"): "base_poblacional",
    ("tipoCuartil", "7"): "cuantil_de_tipo_7",
    ("tipoCuartil", "6"): "cuantil_de_tipo_6",
    ("reglaIntervalos", "potencia_2"): "regla_2k",
    ("reglaIntervalos", "freedman_diaconis"): "regla_de_freedman_diaconis",
    ("reglaIntervalos", "manual"): "intervalo_de_clase",
    ("criterioAtipicos", "1.5_ric"): "valor_atipico",
    ("criterioAtipicos", "3_ric"): "valor_atipico",
    ("criterioAtipicos", "desactivado"): "valor_atipico",
}
"""Cada alternativa de la Tabla 17, por su grupo y su valor en el esquema, y la entrada que la explica."""

ETIQUETAS_DE_CONVENIOS: Final = {
    "baseVarianza": ("base_varianza", "varianza_{}"),
    "tipoCuartil": ("tipo_cuartil", "cuartil_{}"),
    "reglaIntervalos": ("regla_intervalos", "intervalos_{}"),
    "criterioAtipicos": ("criterio_atipicos", None),
}
"""Dónde escribe ``es.toml`` el nombre de cada grupo y de sus alternativas en el panel."""

ATIPICOS: Final = {
    "1.5_ric": "atipicos_tukey_1_5",
    "3_ric": "atipicos_tukey_3",
    "desactivado": "atipicos_desactivado",
}

ESCALAS: Final = {
    Scale.METRIC: ("escala_metrica", "variable_metrica"),
    Scale.ORDINAL: ("escala_ordinal", "variable_ordinal"),
    Scale.NOMINAL: ("escala_nominal", "variable_nominal"),
}
"""Cada escala de medida, la etiqueta con que la nombra la rejilla y la entrada que la explica."""

_VACIAS: Final = frozenset(
    {"a", "cada", "con", "de", "del", "el", "en", "la", "las", "los", "para", "por", "su", "sus"}
)
"""Artículos, preposiciones y determinantes: no distinguen un término de otro."""

_CALIFICATIVOS: Final = frozenset(
    {
        "alcanzable",
        "calculada",
        "disponible",
        "empleada",
        "esperada",
        "estimada",
        "inferior",
        "ordinal",
        "primer",
        "primera",
        "segundo",
        "superior",
        "tercer",
    }
)
"""Lo que la interfaz añade al nombre de un término para decir cuál de ellos es."""


def _palabras(texto: str) -> tuple[str, ...]:
    """El texto como se compara: sin tildes, mayúsculas, paréntesis, llaves, signos ni vacías."""
    llano = "".join(
        c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c)
    )
    sin_notas = re.sub(r"\([^)]*\)|\{[^}]*\}", " ", llano)
    return tuple(p for p in re.split(r"[^0-9a-z]+", sin_notas) if p and p not in _VACIAS)


def _singulares(palabra: str) -> set[str]:
    formas = {palabra}
    if palabra.endswith("es"):
        formas.add(palabra[:-2])
    if palabra.endswith("s"):
        formas.add(palabra[:-1])
    return formas


def _candidatos(etiqueta: str) -> set[tuple[str, ...]]:
    """Las formas en que una etiqueta de la interfaz puede nombrar una entrada del glosario."""
    conceptos = re.split(r"\s+(?:y|e)\s+", etiqueta)
    candidatos: set[tuple[str, ...]] = set()
    for concepto in conceptos:
        palabras = [p for p in _palabras(concepto) if p not in _CALIFICATIVOS]
        candidatos.update(itertools.product(*(sorted(_singulares(p)) for p in palabras)))
    return candidatos


def _terminos() -> dict[tuple[str, ...], str]:
    """Las entradas del glosario por la forma en que se comparan sus nombres."""
    return {_palabras(termino.term): termino.key for termino in glossary()}


def _fuentes() -> list[tuple[str, str]]:
    """Cada etiqueta que nombra un término, con de dónde sale."""
    fuentes = [(f"catálogo: {clave}", info.label) for clave, info in CATALOG.items()]
    fuentes += [
        (f"pantalla: {clave} ({grupo})", text("pantalla", clave, columna="{columna}"))
        for grupo, claves in PANTALLA.items()
        for clave in claves
    ]
    fuentes += [(f"gráficos: {clave}", text("graficos", clave)) for clave in GRAFICOS]
    fuentes += [(f"exportación: {clave}", text("exportacion", clave)) for clave in EXPORTACION]
    return fuentes


# ─────────────────────────────── el criterio ───────────────────────────────


@pytest.mark.parametrize(
    ("etiqueta", "entrada", "explica"),
    [
        ("Valores atípicos", "Valor atípico", True),
        ("Primer cuartil", "Cuartil", True),
        ("Margen de error alcanzable", "Margen de error", True),
        ("Amplitud de cada clase", "Amplitud de clase", True),
        ("Regla 2ᵏ ≥ n", "Regla 2ᵏ", False),
        ("Tamaño de la muestra", "Tamaño de muestra", True),
        ("Rango intercuartílico", "Rango", False),
        ("Escala de medida de {columna}", "Escala de medida", True),
    ],
)
def test_la_comparacion_normaliza_sin_conformarse_con_contener(
    etiqueta: str, entrada: str, explica: bool
) -> None:
    """Plural, calificativos y artículos no cuentan; una palabra de más que cambia el término sí.

    «Regla 2ᵏ ≥ n» deja una «n» que no es de la entrada: por eso los convenios se declaran.
    """
    assert (_palabras(entrada) in _candidatos(etiqueta)) is explica


def test_las_fuentes_existen_y_nombran_algo() -> None:
    """Una clave de ``es.toml`` que se renombra no puede dejar la prueba sin nada que cruzar."""
    fuentes = _fuentes()
    assert len(fuentes) >= len(CATALOG) + 25
    assert all(_palabras(etiqueta) for _, etiqueta in fuentes)


# ─────────────────────────────── el requisito ───────────────────────────────


@pytest.mark.parametrize(("origen", "etiqueta"), _fuentes(), ids=[o for o, _ in _fuentes()])
def test_cada_termino_que_nombra_la_interfaz_tiene_su_entrada(origen: str, etiqueta: str) -> None:
    """RF-TUT-03 y decisión 10: todos los términos estadísticos que aparecen en la interfaz."""
    terminos = _terminos()
    explicados = [terminos[c] for c in _candidatos(etiqueta) if c in terminos]
    assert explicados, f"«{etiqueta}» ({origen}) no tiene entrada en el glosario"


def test_cada_alternativa_de_la_tabla_17_esta_declarada() -> None:
    """Una alternativa nueva en el esquema no puede quedarse sin entrada sin que nadie lo decida."""
    tipos_de_cuantil = get_args(CalculationOptions.model_fields["quantile_type"].annotation)
    en_el_esquema = {
        *(("baseVarianza", base.value) for base in VarianceBase),
        *(("tipoCuartil", str(tipo)) for tipo in tipos_de_cuantil),
        *(("reglaIntervalos", regla.value) for regla in IntervalRule),
        *(("criterioAtipicos", criterio.value) for criterio in OutlierRule),
    }
    assert set(CONVENIOS) == en_el_esquema
    alias = {campo.alias for campo in CalculationOptions.model_fields.values()}
    assert {grupo for grupo, _ in CONVENIOS} <= alias
    assert set(ETIQUETAS_DE_CONVENIOS) == {grupo for grupo, _ in CONVENIOS}


@pytest.mark.parametrize(("opcion", "clave"), sorted(CONVENIOS.items()))
def test_cada_alternativa_de_la_tabla_17_tiene_su_entrada(
    opcion: tuple[str, str], clave: str
) -> None:
    """RF-TUT-03: el panel de convenios nombra la alternativa con palabras de su entrada."""
    grupo, valor = opcion
    clave_del_grupo, plantilla = ETIQUETAS_DE_CONVENIOS[grupo]
    etiqueta_de_la_opcion = ATIPICOS[valor] if plantilla is None else plantilla.format(valor)
    palabras = {
        forma
        for etiqueta in (text("pantalla", clave_del_grupo), text("pantalla", etiqueta_de_la_opcion))
        for palabra in _palabras(etiqueta)
        for forma in _singulares(palabra)
    }
    (termino,) = [t for t in glossary() if t.key == clave]
    assert palabras & set(_palabras(termino.term)), (opcion, termino.term)


@pytest.mark.parametrize(("escala", "claves"), sorted(ESCALAS.items()))
def test_cada_escala_de_medida_tiene_su_entrada(escala: Scale, claves: tuple[str, str]) -> None:
    assert set(ESCALAS) == set(Scale)
    etiqueta, clave = claves
    (termino,) = [t for t in glossary() if t.key == clave]
    assert set(_palabras(text("pantalla", etiqueta))) <= set(_palabras(termino.term)), escala
