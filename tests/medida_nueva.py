"""Medidas ficticias registradas solo en el núcleo (RNF-MAN-06): el rango medio y otra categórica.

Las usan ``tests/unit/test_medida_nueva.py`` y ``tests/integration/test_rutas_medida_nueva.py``.

Registrar una medida en el núcleo son tres piezas, las tres en ``core/``: su entrada en el catálogo,
con la familia con la que la ofrece el selector; su función de cálculo, en el registro de su
módulo; y su fila en la matriz de compatibilidad, que dice qué escalas la admiten y que CLAUDE.md
prohíbe duplicar fuera de ``core/compatibility.py``. :func:`registrar_rango_medio` escribe esas
tres piezas en los registros del núcleo, que el resto del programa solo puede leer, igual que las
escribiría añadir la medida al código; ``monkeypatch`` las retira al terminar la prueba. Nada de
``app/`` se toca. Una medida real escribiría además sus textos (nombre, definición, referencia y
los de su fila de la matriz) en ``core/es.toml``, también del núcleo; aquí la entrada y la fila se
registran ya construidas.
"""

from __future__ import annotations

import pytest

from core import catalog, compatibility, descriptive
from core.catalog import MeasureFamily, MeasureInfo
from core.compatibility import MeasureRule
from core.explain import build_result, format_number, not_computable, size_warnings
from core.models import CalcOptions, Result, Scale, Variable

__all__ = [
    "CLAVE",
    "CLAVE_CATEGORICA",
    "DEFINICION",
    "FORMULA",
    "NOMBRE",
    "RANGO_MEDIO_DE_PUNTAJE",
    "REFERENCIA",
    "registrar_categorias_distintas",
    "registrar_rango_medio",
]

CLAVE = "rango_medio"
NOMBRE = "Rango medio"
DEFINICION = "Punto medio entre el valor más pequeño y el más grande de los observados."
REFERENCIA = "Lind, Marchal y Wathen, cap. 3."
FORMULA = r"RM = \frac{x_{\min} + x_{\max}}{2}"

RANGO_MEDIO_DE_PUNTAJE = 63.5
"""(32 + 95) / 2, con el mínimo y el máximo de la Tabla 36."""


def rango_medio(variable: Variable, options: CalcOptions) -> Result:
    """Rango medio: el punto medio entre el mínimo y el máximo. Solo para las pruebas."""
    del options
    valores = variable.numeric_values()
    convenio = "Sobre valores válidos, excluyendo los ausentes."
    if not valores:
        return not_computable(
            CLAVE,
            used_n=variable.valid_n,
            missing_n=variable.missing_n,
            reason="no hay ningún valor válido.",
            formula=FORMULA,
            convention=convenio,
        )
    menor, mayor = min(valores), max(valores)
    resultado = menor / 2 + mayor / 2
    return build_result(
        CLAVE,
        value=resultado,
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=FORMULA,
        convention=convenio,
        substitution=(
            f"RM = ({format_number(menor)} + {format_number(mayor)}) / 2 = "
            f"{format_number(resultado)}"
        ),
        warnings=size_warnings(len(valores)),
    )


def registrar_rango_medio(monkeypatch: pytest.MonkeyPatch) -> str:
    """Las tres piezas del registro de una medida en el núcleo, y nada más. Devuelve su clave."""
    monkeypatch.setitem(
        catalog._CATALOG,
        CLAVE,
        MeasureInfo(
            key=CLAVE,
            label=NOMBRE,
            definition=DEFINICION,
            reference=REFERENCIA,
            family=MeasureFamily.CENTRAL_TENDENCY,
        ),
    )
    monkeypatch.setitem(descriptive._REGISTRY, CLAVE, rango_medio)
    monkeypatch.setitem(
        compatibility._MEASURE_RULES,
        CLAVE,
        MeasureRule(CLAVE, (Scale.METRIC,), "el rango medio", "promedia valores numéricos."),
    )
    return CLAVE


CLAVE_CATEGORICA = "categorias_distintas"


def categorias_distintas(variable: Variable, options: CalcOptions) -> Result:
    """Cuántas categorías distintas se observan. Solo para las pruebas."""
    del options
    distintas = len(set(variable.valid_values()))
    return build_result(
        CLAVE_CATEGORICA,
        value=float(distintas),
        used_n=variable.valid_n,
        missing_n=variable.missing_n,
        formula=r"k = \left|\{x_1, \dots, x_n\}\right|",
        convention="Sobre valores válidos, excluyendo los ausentes.",
        substitution=f"k = {distintas}",
    )


def registrar_categorias_distintas(
    monkeypatch: pytest.MonkeyPatch, escalas: tuple[Scale, ...]
) -> str:
    """Una medida que el Puntaje no admite, en la familia de la dispersión. Devuelve su clave."""
    monkeypatch.setitem(
        catalog._CATALOG,
        CLAVE_CATEGORICA,
        MeasureInfo(
            key=CLAVE_CATEGORICA,
            label="Categorías distintas",
            definition="Número de categorías diferentes entre los valores observados.",
            reference=REFERENCIA,
            family=MeasureFamily.DISPERSION,
        ),
    )
    monkeypatch.setitem(descriptive._REGISTRY, CLAVE_CATEGORICA, categorias_distintas)
    monkeypatch.setitem(
        compatibility._MEASURE_RULES,
        CLAVE_CATEGORICA,
        MeasureRule(
            CLAVE_CATEGORICA,
            escalas,
            "el número de categorías distintas",
            "cuenta categorías, y las demás escalas no las tienen.",
        ),
    )
    return CLAVE_CATEGORICA
