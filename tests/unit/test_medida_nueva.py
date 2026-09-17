"""Una medida nueva solo necesita su registro en el núcleo (RNF-MAN-06).

«Añadir una nueva medida descriptiva deberá requerir únicamente una entrada en el catálogo y una
función en el núcleo, sin modificar la interfaz de programación ni la capa de presentación.»

**Qué es registrar una medida en el núcleo.** Tres piezas, las tres en ``core/``:

1. Su entrada en el catálogo (:mod:`core.catalog`): nombre, definición, referencia y la familia con
   la que la ofrece el selector de la pantalla.
2. Su función de cálculo, en el registro de su módulo (:data:`core.descriptive.MEASURES`).
3. Su fila en la matriz de compatibilidad (:mod:`core.compatibility`), que dice qué escalas la
   admiten. CLAUDE.md prohíbe duplicar la matriz fuera de ese módulo: esa fila es parte del registro
   de la medida en el núcleo, no una modificación de la aplicación.

**Qué se comprueba.** Se registra una medida ficticia, el rango medio, solo en esas tres piezas
(``tests/medida_nueva.py``), y la aplicación, sin tocar nada de ``app/``, la ofrece en el selector
en su familia, la admite y la calcula por la interfaz de programación, la publica en el catálogo
con la fórmula que escribe el motor, la acepta en la receta de una tarjeta y le da su entrada en el
glosario, con el ejemplo calculado sobre el Anexo B.1. Una medida que el Puntaje no admite tiene
también su ejemplo: se calcula sobre la Satisfacción del Anexo B.8 o sobre la Facultad del B.1.

La misma medida recorre la aplicación en marcha, con MongoDB y por HTTP, en
``tests/integration/test_rutas_medida_nueva.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from app.resources import anexo_b
from app.schemas.analyses import AnalysisRequest, MeasureComputed
from app.services.analyses import check_request, compute_variables
from app.services.canvas import Recipe, parse_recipe
from app.services.catalog import catalog_response, core_editorial
from app.services.selection import SelectionRequest, build_selection, measure_groups
from app.services.tutorial import glossary_seed
from core.analysis import request_measure
from core.catalog import MeasureFamily
from core.models import Result, Scale
from core.scales import TypedVariable, type_variable
from medida_nueva import (
    CLAVE,
    DEFINICION,
    FORMULA,
    NOMBRE,
    RANGO_MEDIO_DE_PUNTAJE,
    REFERENCIA,
    registrar_categorias_distintas,
    registrar_rango_medio,
)

ID = "6650a1b2c3d4e5f6a7b8c9d0"


@pytest.fixture
def medida(monkeypatch: pytest.MonkeyPatch) -> str:
    return registrar_rango_medio(monkeypatch)


def _conjunto() -> dict[str, TypedVariable]:
    return {
        "Puntaje": type_variable("Puntaje", anexo_b.B1_PUNTAJE),
        "Facultad": type_variable("Facultad", anexo_b.B1_FACULTAD),
    }


def test_sin_registrar_no_existe() -> None:
    """La prueba demuestra algo: sin las tres piezas, la aplicación no conoce la medida."""
    assert CLAVE not in measure_groups()
    assert CLAVE not in {entrada.key for entrada in glossary_seed()}


def test_el_nucleo_la_calcula_por_la_puerta_del_analisis(medida: str) -> None:
    resultado = request_measure(medida, _conjunto()["Puntaje"].variable)
    assert isinstance(resultado, Result)
    assert resultado.value == RANGO_MEDIO_DE_PUNTAJE


def test_el_selector_la_ofrece_en_su_familia(medida: str) -> None:
    assert measure_groups()[medida] is MeasureFamily.CENTRAL_TENDENCY
    conjunto = list(_conjunto().values())
    vista = build_selection(
        conjunto,
        "descriptivos",
        SelectionRequest(variables=("Puntaje",), measures=(medida,)),
        {},
    )
    (familia,) = [grupo for grupo in vista.measures if grupo.key == MeasureFamily.CENTRAL_TENDENCY]
    (opcion,) = [opcion for opcion in familia.options if opcion.key == medida]
    assert (opcion.label, opcion.checked) == (NOMBRE, True)
    assert medida in vista.chosen_measures
    # Lo que su escala no admite se consulta con el motivo de la matriz, como con las demás.
    nominal = build_selection(
        conjunto, "descriptivos", SelectionRequest(variables=("Facultad",), measures=(medida,)), {}
    )
    assert medida in [opcion.key for opcion in nominal.unavailable_measures]
    (retirada,) = nominal.withdrawn
    assert retirada.label == NOMBRE and "«Facultad» es nominal" in retirada.reasons[0]


def test_la_interfaz_de_programacion_la_admite_y_la_calcula(medida: str) -> None:
    peticion = AnalysisRequest.model_validate(
        {"conjuntoId": ID, "variables": ["Puntaje", "Facultad"], "medidas": [medida]}
    )
    variables = _conjunto()
    check_request(peticion, list(variables))
    puntaje, facultad = compute_variables(peticion, variables, request_id="0" * 32)
    (calculada,) = puntaje.results
    assert isinstance(calculada, MeasureComputed)
    assert (calculada.key, calculada.label, calculada.value) == (
        medida,
        NOMBRE,
        RANGO_MEDIO_DE_PUNTAJE,
    )
    assert calculada.explanation.formula_latex == FORMULA
    (rechazada,) = facultad.results
    assert rechazada.kind == "no_admitida"


def test_el_catalogo_la_publica_con_la_formula_del_motor(medida: str) -> None:
    assert core_editorial()[medida].name == NOMBRE
    publicadas = {publicada.key: publicada for publicada in catalog_response({}).measures}
    publicada = publicadas[medida]
    assert (publicada.name, publicada.definition, publicada.reference) == (
        NOMBRE,
        DEFINICION,
        REFERENCIA,
    )
    assert [escala.value for escala in publicada.admitted_scales] == ["metrica"]
    assert publicada.formula_latex == FORMULA


def test_una_tarjeta_la_acepta_en_su_receta(medida: str) -> None:
    receta = Recipe(number=1, module="descriptivos", variables=("Puntaje",), measures=(medida,))
    assert parse_recipe(receta.to_json()).measures == (medida,)


def test_el_glosario_le_da_su_entrada_con_el_ejemplo_calculado(medida: str) -> None:
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    entrada = entradas[medida]
    assert (entrada.term, entrada.definition, entrada.reference) == (NOMBRE, DEFINICION, REFERENCIA)
    assert entrada.formula_latex == FORMULA
    assert entrada.example is not None and "63.5" in entrada.example
    # La familia que la agrupa también la cuenta en su ejemplo.
    assert "63.5" in (entradas["tendencia_central"].example or "")


@pytest.mark.parametrize(
    ("escalas", "conjunto"),
    [
        ((Scale.ORDINAL, Scale.NOMINAL), "respuestas de satisfacción del Anexo B.8"),
        ((Scale.NOMINAL,), "facultades de los 24 estudiantes del Anexo B.1"),
    ],
    ids=["ordinal", "nominal"],
)
def test_el_glosario_ilustra_con_otra_variable_la_medida_que_el_puntaje_no_admite(
    monkeypatch: pytest.MonkeyPatch, escalas: tuple[Scale, ...], conjunto: str
) -> None:
    """El ejemplo se calcula sobre la primera variable de los ejemplos cuya escala la admite.

    La familia en la que el catálogo la pone la sigue ilustrando con el Puntaje, sin ella.
    """
    antes = {entrada.key: entrada for entrada in glossary_seed()}
    clave = registrar_categorias_distintas(monkeypatch, escalas)
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    assert set(entradas) - set(antes) == {clave}
    ejemplo = entradas[clave].example
    assert ejemplo is not None and conjunto in ejemplo and ejemplo.endswith("k = 5")
    assert entradas["dispersion"] == antes["dispersion"]
    # El selector la ofrece en su familia para la variable que la admite, y no para el Puntaje.
    assert measure_groups()[clave] is MeasureFamily.DISPERSION
    columnas = list(_conjunto().values())
    for variable, ofrecida in (("Facultad", True), ("Puntaje", False)):
        vista = build_selection(
            columnas, "descriptivos", SelectionRequest(variables=(variable,)), {}
        )
        ofrecidas = [opcion.key for grupo in vista.measures for opcion in grupo.options]
        assert (clave in ofrecidas) is ofrecida, variable
