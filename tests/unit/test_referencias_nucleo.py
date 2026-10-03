"""La referencia bibliográfica de cada función de cálculo del núcleo (RNF-MAN-04, E-28).

«Toda función pública del núcleo de cálculo deberá llevar anotaciones de tipo y una
descripción que incluya la referencia bibliográfica de la fórmula implementada.» La revisión
de conformidad encontró veinte funciones que solo remitían al «Anexo A.x» o no citaban nada.

**Qué es una función de cálculo.** Las funciones públicas —las que su módulo exporta en
``__all__``— de los módulos que implementan el formulario del Anexo A:
:mod:`core.descriptive` (A.1 y A.2), :mod:`core.position` (A.3), :mod:`core.frequency` (A.4),
:mod:`core.boxplot` (A.5) y :mod:`core.sampling` (A.6). Los demás módulos del núcleo no
implementan ninguna fórmula: el modelo de datos, el catálogo, la matriz de compatibilidad, la
inferencia y la tipificación de escalas, la composición de explicaciones, la petición de
medidas, la lectura de sus textos y la versión. Todo módulo del núcleo tiene que estar en uno
de los dos grupos: uno nuevo hace fallar la prueba hasta que alguien decide dónde va.

Dentro de esos módulos se excluyen, nombradas una a una y con su motivo, las funciones públicas
que no implementan ninguna fórmula: los despachadores ``compute``, que llaman por su clave a la
función de la medida, que es la que la cita; ``sorted_values``, que ordena los valores; y
``not_computable_table`` y ``not_computable_box``, que componen el «no calculable» de lo que no
se puede construir.

**Qué es una referencia bibliográfica.** Una cita, tras «Referencia:», de alguna obra de
contenido estadístico del apartado 2.2 de la ERS: Lind, Marchal y Wathen, con su capítulo o su
fórmula; Hyndman y Fan (1996); Tukey (1977); Freedman y Diaconis (1981); Cochran (1977); o los
Statistical Reference Datasets del NIST. Remitir al Anexo A no basta: el anexo dice qué fórmula
se aplica, no de dónde sale. El texto se compara sin tildes, sin mayúsculas y con los espacios
normalizados, así que partir la cita en dos líneas no la rompe.

Escritas antes que las referencias.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import unicodedata
from collections.abc import Callable
from types import ModuleType
from typing import Any, Final

import pytest

import core

MODULOS_DE_CALCULO: Final = (
    "descriptive",
    "position",
    "frequency",
    "boxplot",
    "sampling",
    "normality",
)
"""Los módulos que implementan el formulario del Anexo A: de A.1 a A.6, y A.8 desde la ERS v1.8."""

MODULOS_SIN_FORMULAS: Final = (
    "analysis",
    "catalog",
    "compatibility",
    "explain",
    "inference",
    "models",
    "scales",
    "texts",
    "version",
)
"""Los módulos del núcleo que no implementan ninguna fórmula del Anexo A."""

SIN_FORMULA: Final = {
    "descriptive.compute": "despacha por su clave a la función de la medida, que la cita",
    "position.compute": "despacha por su clave a la función de la medida, que la cita",
    "position.sorted_values": "ordena los valores válidos; no calcula ninguna medida",
    "frequency.not_computable_table": "compone el «no calculable» de la tabla que no se construye",
    "boxplot.not_computable_box": "compone el «no calculable» de la caja que no se dibuja",
    "normality.recommendation_ranges": "da en una frase cuándo recomienda cada prueba el acta; no calcula",
    "normality.recommended_tests": "aplica las recomendaciones del acta del 30-sep-2026; no calcula",
}
"""Funciones públicas de los módulos de cálculo que no implementan ninguna fórmula."""

SENALADAS_EN_LA_REVISION: Final = frozenset(
    {
        "descriptive.total",
        "descriptive.mean",
        "descriptive.median",
        "descriptive.mode",
        "descriptive.variance",
        "descriptive.std_dev",
        "descriptive.value_range",
        "descriptive.cv",
        "descriptive.standard_error",
        "descriptive.count",
        "descriptive.missing_count",
        "position.ordinal_median",
        "position.minimum",
        "position.maximum",
        "position.quantile",
        "position.quartile",
        "position.percentile",
        "position.iqr",
        "position.ordinal_frequencies",
        "frequency.frequency_table",
    }
)
"""Las veinte funciones que la revisión E-28 encontró sin referencia bibliográfica."""

_OBRAS: Final = (
    # Lind, Marchal y Wathen: su capítulo o su fórmula, con los coautores o sin ellos.
    r"lind(, marchal y wathen)?, (cap\. \d+|formulas? \d+-\d+)",
    r"hyndman y fan \(1996\)",
    r"tukey \(1977\)",
    r"freedman y diaconis \(1981\)",
    r"cochran \(1977\)",
    r"nist|statistical reference datasets",
    # Las de la prueba de normalidad, que entraron en el apartado 2.2 con la ERS v1.8.
    r"shapiro y wilk \(1965\)",
    r"royston \(1995\)",
    r"d'agostino y stephens \(1986\)",
    r"lilliefors \(1967\)",
    r"dallal y wilkinson \(1986\)",
    r"stephens \(1974\)",
    r"blom \(1958\)",
)
"""Las obras de contenido estadístico del apartado 2.2 de la ERS, tal como se citan."""

_REFERENCIA: Final = re.compile(r"referencia: (?P<cita>.+?)(?:$|\n\n)", re.DOTALL)


def _normalizado(texto: str) -> str:
    """Sin tildes, sin mayúsculas y con un solo espacio entre palabras; los párrafos se conservan."""
    sin_tildes = "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(caracter)
    )
    parrafos = re.split(r"\n\s*\n", sin_tildes)
    return "\n\n".join(re.sub(r"\s+", " ", parrafo).strip() for parrafo in parrafos)


def cita_una_obra(descripcion: str | None) -> bool:
    """Si la descripción cita, tras «Referencia:», alguna obra del apartado 2.2 de la ERS."""
    if not descripcion:
        return False
    return any(
        re.search(obra, encontrada.group("cita"))
        for encontrada in _REFERENCIA.finditer(_normalizado(descripcion))
        for obra in _OBRAS
    )


def _modulo(nombre: str) -> ModuleType:
    return importlib.import_module(f"core.{nombre}")


def funciones_de_calculo() -> dict[str, Callable[..., Any]]:
    """Las funciones de cálculo públicas del núcleo, por ``módulo.función``."""
    funciones: dict[str, Callable[..., Any]] = {}
    for nombre in MODULOS_DE_CALCULO:
        modulo = _modulo(nombre)
        for publico in modulo.__all__:
            objeto = getattr(modulo, publico)
            if inspect.isfunction(objeto) and objeto.__module__ == modulo.__name__:
                clave = f"{nombre}.{publico}"
                if clave not in SIN_FORMULA:
                    funciones[clave] = objeto
    return funciones


# ─────────────────────────────── el criterio ───────────────────────────────


def test_todo_modulo_del_nucleo_esta_clasificado() -> None:
    """Un módulo nuevo no puede quedar fuera de la comprobación sin que nadie lo decida."""
    modulos = {info.name for info in pkgutil.iter_modules(core.__path__)}
    assert modulos == set(MODULOS_DE_CALCULO) | set(MODULOS_SIN_FORMULAS)
    assert not set(MODULOS_DE_CALCULO) & set(MODULOS_SIN_FORMULAS)


def test_las_excepciones_existen_y_son_publicas() -> None:
    """Una excepción que ya no existe no excusa a nadie: se quita de la lista."""
    for clave in SIN_FORMULA:
        modulo, funcion = clave.split(".")
        assert funcion in _modulo(modulo).__all__, clave


def test_el_criterio_recoge_las_funciones_senaladas_en_la_revision() -> None:
    """Si el recorrido no las encontrara, la prueba pasaría sin comprobar nada."""
    encontradas = funciones_de_calculo()
    assert set(encontradas) >= SENALADAS_EN_LA_REVISION
    assert {"sampling.z_score", "boxplot.box_plot", "frequency.group_others"} <= set(encontradas)


@pytest.mark.parametrize(
    ("descripcion", "cita"),
    [
        ("Media aritmética. Anexo A.1.", False),
        ("Media aritmética, según Lind.", False),
        ("Media aritmética. Anexo A.1.\n\nReferencia: Anexo A.1.", False),
        ("Media aritmética. Anexo A.1.\n\nReferencia: Lind, Marchal y Wathen, cap. 3.", True),
        ("Varianza.\n\n    Referencia: Lind, Marchal\n    y Wathen, cap. 3.\n", True),
        ("Tamaño de muestra.\n\nReferencia: Lind, fórmula 9-5; Cochran (1977).", True),
        ("Cuantil.\n\nREFERENCIA: HYNDMAN Y FAN (1996).", True),
        ("Clases.\n\nReferencia: Freedman y Diaconis (1981).", True),
        ("Caja.\n\nReferencia: criterio de Tukey.\n\nLind, cap. 4.", False),
        (None, False),
    ],
)
def test_el_criterio_de_referencia_es_una_cita_de_una_obra(
    descripcion: str | None, cita: bool
) -> None:
    """Remitir al anexo o nombrar un autor de pasada no es citar; partir la cita sí vale."""
    assert cita_una_obra(descripcion) is cita


# ─────────────────────────────── el requisito ───────────────────────────────


@pytest.mark.parametrize(("clave", "funcion"), sorted(funciones_de_calculo().items()))
def test_cada_funcion_de_calculo_cita_la_referencia_de_su_formula(
    clave: str, funcion: Callable[..., Any]
) -> None:
    """RNF-MAN-04: la descripción incluye la referencia bibliográfica de la fórmula."""
    assert cita_una_obra(inspect.getdoc(funcion)), f"{clave} no cita ninguna obra del apartado 2.2"


@pytest.mark.parametrize(("clave", "funcion"), sorted(funciones_de_calculo().items()))
def test_cada_funcion_de_calculo_anota_sus_tipos(clave: str, funcion: Callable[..., Any]) -> None:
    """RNF-MAN-04: anotaciones de tipo en todos sus parámetros y en lo que devuelve."""
    firma = inspect.signature(funcion)
    sin_anotar = [n for n, p in firma.parameters.items() if p.annotation is inspect.Parameter.empty]
    assert sin_anotar == [], clave
    assert firma.return_annotation is not inspect.Signature.empty, clave
