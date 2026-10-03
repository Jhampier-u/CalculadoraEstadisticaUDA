"""Recorrido guiado y glosario: su contenido y su estado (E-24, RF-TUT-01 a RF-TUT-05).

Dos de las tres piezas de la Tabla 20. La tercera, la ayuda contextual, es el panel «¿Cómo se
calculó?» del E-22, y aquí no se duplica.

- **El glosario se siembra con lo que escribe el motor.** El Anexo D y la interfaz dan el
  término y su definición (:mod:`app.resources.anexo_d`); la fórmula y el ejemplo numérico que
  pide RF-TUT-04 los produce el propio cálculo sobre los conjuntos del Anexo B, igual que el
  catálogo obtiene su fórmula del motor. Un ejemplo copiado a mano es un ejemplo que puede dejar
  de ser cierto sin que nadie se entere. Los gráficos se ilustran con la descripción que escribe
  su servicio (RF-GRA-09), y una familia de medidas, con los valores de las suyas.
- **Una medida nueva se ilustra sola** (RNF-MAN-06). Su entrada sale del catálogo del núcleo, y su
  ejemplo, de la primera variable de los ejemplos cuya escala la admite según la matriz: el
  Puntaje del Anexo B.1, la Satisfacción del B.8 o la Facultad del B.1.
- **Ninguna entrada se queda sin ejemplo** (RF-TUT-04). Los conceptos del cálculo del Anexo D,
  como «Convenio de cálculo» o «Variable nominal», se ilustran con lo que calcula el motor; los de
  coma flotante, como «Suma exactamente redondeada», con la aritmética de doble precisión de la
  propia máquina. Los términos técnicos que no nombran ningún cálculo traen su ejemplo escrito.
- **Se consulta por orden alfabético** (:func:`glossary_order`), el del español, aunque se siembre
  con el Anexo D primero: así una base ya sembrada recibe las entradas nuevas sin reordenar las
  que tenía, y una entrada que el administrador renombra sigue en su sitio.
- **El contenido vive en la base de datos** (RF-TUT-05): esto construye la semilla y presenta lo
  que haya guardado, que es lo que el administrador edita.
- **El estado del recorrido es del navegador**, no del servidor: en qué paso va, si lo descartó
  o si lo completó (RF-TUT-02). No es un dato del usuario ni hace falta guardarlo en la base.
"""

from __future__ import annotations

import math
import operator
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from functools import partial, reduce
from typing import Final

from markupsafe import Markup

from app.repositories.documents import TutorialContentDocument
from app.repositories.tutorial import SeedEntry
from app.resources import text
from app.resources.anexo_b import (
    B1_FACULTAD,
    B1_PUNTAJE,
    B8_SATISFACCION,
    B8_SATISFACCION_ORDER,
)
from app.resources.anexo_d import GlossaryTerm, glossary, glossary_order
from app.resources.recorrido import TOUR, TourStep
from app.schemas.charts import ChartRequest
from app.services.charts import chart_response
from app.services.formulas import formula_mathml
from app.services.selection import measure_groups
from core.analysis import Computed, request_measure
from core.catalog import MeasureFamily, measure_info
from core.compatibility import Rejection, admitted_measures, measure_scales
from core.explain import format_category_order, format_number
from core.models import (
    BinningRule,
    CalcOptions,
    FrequencyTable,
    QuantileType,
    Result,
    ResultValue,
    Scale,
    Variable,
    VarianceBasis,
)
from core.normality import NORMALITY_TESTS, normality_test, qq_plot
from core.sampling import sample_size_for_proportion
from core.scales import Typing, type_variable

__all__ = [
    "RECORRIDO_COOKIE",
    "RECORRIDO_DIAS",
    "GlossaryEntry",
    "GlossaryView",
    "TourState",
    "TourView",
    "glossary_order",
    "glossary_seed",
    "glossary_views",
    "matches",
    "parse_tour",
    "tour_cookie",
    "tour_position",
    "tour_seed",
    "tour_steps",
    "tour_view",
    "tutorial_seed",
]

_PERCENTILE_ORDER: Final = 90.0
"""El orden con el que se ilustran los términos «cuantil» y «percentil»."""

_SAMPLING_MEASURES: Final = frozenset({"tamano_muestra", "margen_error"})
"""Los términos del muestreo no se calculan sobre una variable (RF-MUE-09)."""

_SAMPLE_CONFIDENCE: Final = 0.95
_SAMPLE_MARGIN: Final = 0.05
_SAMPLE_POPULATION: Final = 1000

_REFERENCE_VARIABLE: Final = Variable(
    name="Puntaje", scale=Scale.METRIC, values=tuple(float(value) for value in B1_PUNTAJE)
)
"""El Puntaje del Anexo B.1: la variable sobre la que se calculan los ejemplos del glosario."""

_FACULTY: Final = Variable(name="Facultad", scale=Scale.NOMINAL, values=B1_FACULTAD)
"""La Facultad del Anexo B.1: la variable nominal de los ejemplos."""

_SATISFACTION: Final = Variable(
    name="Satisfacción",
    scale=Scale.ORDINAL,
    values=B8_SATISFACCION,
    categories=B8_SATISFACCION_ORDER,
)
"""La Satisfacción del Anexo B.8: la variable ordinal de los ejemplos, con un caso en blanco."""

_EXAMPLE_VARIABLES: Final = (_REFERENCE_VARIABLE, _SATISFACTION, _FACULTY)
"""Las variables de los ejemplos, una por escala: una medida se ilustra con la primera que admite."""

_EXAMPLE_TEXT: Final = {
    _REFERENCE_VARIABLE.name: "ejemplo_anexo_b1",
    _SATISFACTION.name: "ejemplo_anexo_b8",
    _FACULTY.name: "ejemplo_anexo_b1_facultad",
}
"""Cómo presenta el ejemplo la variable sobre la que se calcula."""


@dataclass(frozen=True, slots=True)
class _Scenario:
    """Una medida del catálogo calculada sobre un conjunto del Anexo B, con un convenio."""

    measure: str
    variable: Variable = _REFERENCE_VARIABLE
    options: CalcOptions = field(default_factory=CalcOptions)


_SCENARIOS: Final[Mapping[str, _Scenario]] = {
    # El Anexo D pide la varianza con el convenio poblacional, que no es una medida aparte del
    # catálogo sino la misma con el otro convenio (Tabla 17). Lo mismo con las demás.
    "varianza_poblacional": _Scenario(
        "varianza", options=CalcOptions(variance_basis=VarianceBasis.POPULATION)
    ),
    "desv_tipica_poblacional": _Scenario(
        "desv_tipica", options=CalcOptions(variance_basis=VarianceBasis.POPULATION)
    ),
    "q3_tipo_6": _Scenario("q3", options=CalcOptions(quantile_type=QuantileType.TYPE_6)),
    "tabla_frecuencias_freedman_diaconis": _Scenario(
        "tabla_frecuencias", options=CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)
    ),
    # En el Anexo B.1 no falta ningún dato: el B.8 tiene un caso en blanco.
    "n_omitido": _Scenario("n_omitido", variable=_SATISFACTION),
}
"""Las ilustraciones que son una medida del catálogo con otro convenio o sobre otra variable."""

_NO_DATASET: Final = "0" * 24
"""El conjunto de las peticiones de gráfico de los ejemplos, que el servicio no consulta."""

_CANCELLATION_VALUES: Final = (1_000_000_004, 1_000_000_007, 1_000_000_013, 1_000_000_016)
"""Valores grandes y muy próximos entre sí, como los de NumAcc3 y NumAcc4 del NIST, pero cuatro."""

_NUMACC1: Final = (10_000_001, 10_000_003, 10_000_002)
"""Los tres valores de NumAcc1, del StRD del NIST, en su orden (tests/validation/datos/nist)."""

_NUMACC1_CERTIFIED: Final = (10_000_002, 1)
"""La media y la desviación típica que el NIST certifica para NumAcc1, exactas."""

_ROUNDING_TERMS: Final = (1e16, 1.0, -1e16)
"""10¹⁶ + 1 − 10¹⁶: de izquierda a derecha, el 1 no cabe en la doble precisión de 10¹⁶ + 1."""

_STEP: Final = re.compile(r"paso:(\d+)")
_DONE: Final = "hecho"

RECORRIDO_COOKIE: Final = "ce_recorrido"
"""Dónde va el recorrido, en el navegador. No es un dato del usuario: solo dice si ya lo vio."""

RECORRIDO_DIAS: Final = 180
"""Lo que dura ese recuerdo. Pasado ese plazo, la aplicación vuelve a ofrecer el recorrido."""


# ─────────────────────────────── el glosario ───────────────────────────────


@dataclass(frozen=True, slots=True)
class GlossaryEntry:
    """Una entrada del glosario tal como se guarda (RF-TUT-04)."""

    key: str
    term: str
    definition: str
    formula_latex: str | None = None
    example: str | None = None
    reference: str | None = None


@dataclass(frozen=True, slots=True)
class GlossaryView:
    """Una entrada tal como se muestra, con la fórmula ya en notación matemática (E-22)."""

    key: str
    term: str
    definition: str
    formula_latex: str | None
    formula_mathml: Markup | None
    example: str | None
    reference: str | None


@dataclass(frozen=True, slots=True)
class _Illustration:
    """Lo que el motor añade a una entrada: fórmula, si la tiene, ejemplo y referencia.

    Sin referencia cuando la del término no es la de una medida del catálogo: la escribe su
    entrada (:mod:`app.resources.anexo_d`).
    """

    formula: str | None
    example: str
    reference: str | None = None


def _computed(scenario: _Scenario) -> Computed:
    """Lo que calcula el motor para un escenario, que siempre procede: son datos de la ERS."""
    order = _PERCENTILE_ORDER if scenario.measure == "percentil" else None
    outcome = request_measure(
        scenario.measure, scenario.variable, scenario.options, percentile=order
    )
    assert not isinstance(outcome, Rejection), scenario
    return outcome


def _scenario(key: str) -> _Scenario:
    """Cómo se ilustra una medida: su escenario, si lo tiene, o la primera variable que la admite.

    Así una medida nueva del catálogo tiene su ejemplo sin tocar este módulo (RNF-MAN-06).
    """
    if key in _SCENARIOS:
        return _SCENARIOS[key]
    scales = measure_scales(key)
    (variable, *_) = [example for example in _EXAMPLE_VARIABLES if example.scale in scales]
    return _Scenario(key, variable=variable)


def _measure_example(key: str) -> _Illustration:
    """Una medida del catálogo, con su explicación calculada sobre el Anexo B."""
    scenario = _scenario(key)
    explanation = _computed(scenario).explanation
    example = text(
        "tutorial",
        _EXAMPLE_TEXT[scenario.variable.name],
        casos=len(scenario.variable.values),
        sustitucion=explanation.substitution,
    )
    return _Illustration(
        explanation.formula_latex, example, measure_info(scenario.measure).reference
    )


def _sampling_example(key: str) -> _Illustration:
    """Lo mismo para los términos del muestreo, que no se calculan sobre una variable."""
    result = sample_size_for_proportion(
        confidence=_SAMPLE_CONFIDENCE,
        margin_of_error=_SAMPLE_MARGIN,
        population_size=_SAMPLE_POPULATION,
    )
    example = text(
        "tutorial",
        "ejemplo_muestreo",
        confianza=_SAMPLE_CONFIDENCE,
        margen=_SAMPLE_MARGIN,
        poblacion=_SAMPLE_POPULATION,
        sustitucion=result.explanation.substitution,
    )
    return _Illustration(result.explanation.formula_latex, example, measure_info(key).reference)


def _normality_example(key: str) -> _Illustration:
    """Lo mismo para las pruebas de normalidad, que tienen su propio resultado (Anexo A.8).

    Se ilustran sobre el Puntaje del Anexo B.1, el mismo conjunto que el resto del glosario: con
    él Shapiro-Wilk rechaza la normalidad y las otras dos no, que es un buen ejemplo de lo que
    significa que una prueba tenga más potencia que otra.
    """
    test = normality_test(_REFERENCE_VARIABLE, key)  # type: ignore[arg-type]
    example = text(
        "tutorial",
        "ejemplo_normalidad",
        sustitucion=test.explanation.substitution,
        conclusion=test.conclusion,
    )
    return _Illustration(test.explanation.formula_latex, example, measure_info(key).reference)


def _qq_example() -> _Illustration:
    """El gráfico Q-Q del Puntaje del Anexo B.1, con la explicación que escribe el núcleo."""
    plot = qq_plot(_REFERENCE_VARIABLE)
    assert plot is not None
    explanation = plot.explanation
    example = text("tutorial", "ejemplo_qq", sustitucion=explanation.substitution)
    return _Illustration(explanation.formula_latex, example, explanation.reference)


def _table(variable: Variable) -> FrequencyTable:
    """La tabla de frecuencias de una variable del Anexo B, con los convenios por defecto."""
    table = _computed(_Scenario("tabla_frecuencias", variable=variable))
    assert isinstance(table, FrequencyTable)
    return table


def _listing(pairs: Iterable[tuple[str, object]]) -> str:
    """«Administración: 8; Filosofía: 14; …», como enumera sus frecuencias un gráfico."""
    return "; ".join(
        text("graficos", "frecuencia", etiqueta=label, frecuencia=value) for label, value in pairs
    )


def _cumulative_example(relative: bool) -> _Illustration:
    """Las frecuencias acumuladas de la Facultad del Anexo B.1, en el orden de su tabla."""
    table = _table(_FACULTY)
    values = (
        (row.label, format_number(row.cumulative_relative) if relative else row.cumulative_absolute)
        for row in table.classes
    )
    example = text("tutorial", "ejemplo_facultad", casos=table.valid_n, valores=_listing(values))
    return _Illustration(
        table.explanation.formula_latex, example, measure_info("tabla_frecuencias").reference
    )


def _classes_example() -> _Illustration:
    """Los intervalos de clase del Puntaje del Anexo B.1, con los pasos que los deciden."""
    table = _table(_REFERENCE_VARIABLE)
    example = text(
        "tutorial",
        "ejemplo_clases",
        casos=table.valid_n,
        sustitucion=table.explanation.substitution,
        clases="; ".join(row.label for row in table.classes),
    )
    return _Illustration(
        table.explanation.formula_latex, example, measure_info("tabla_frecuencias").reference
    )


@dataclass(frozen=True, slots=True)
class _Chart:
    """Un gráfico de la Tabla 18 dibujado sobre una variable del Anexo B."""

    kind: str
    variable: Variable
    example: str
    """Cómo presenta el ejemplo el conjunto del que sale la variable."""

    line_order: str | None = None


_CHARTS: Final[Mapping[str, _Chart]] = {
    "grafico_histograma": _Chart("histograma", _REFERENCE_VARIABLE, "ejemplo_grafico_anexo_b1"),
    "grafico_barras": _Chart("barras", _FACULTY, "ejemplo_grafico_anexo_b1"),
    "grafico_pastel": _Chart("pastel", _FACULTY, "ejemplo_grafico_anexo_b1"),
    "grafico_lineas": _Chart(
        "lineas", _SATISFACTION, "ejemplo_grafico_anexo_b8", line_order="orden_categorias"
    ),
}


def _chart_example(key: str) -> _Illustration:
    """Un gráfico, con la descripción que escribe su servicio para los lectores de pantalla.

    La descripción enumera lo que dibuja, y lo dibujado sale de la tabla de frecuencias del
    núcleo (RF-GRA-04, RF-GRA-09): su fórmula es la de esa tabla.
    """
    chart = _CHARTS[key]
    variable = chart.variable
    request = ChartRequest.model_validate(
        {
            "conjuntoId": _NO_DATASET,
            "variable": variable.name,
            "tipo": chart.kind,
            **({} if chart.line_order is None else {"criterioOrden": chart.line_order}),
        }
    )
    typing = Typing(scale=variable.scale, categories=variable.categories)
    typed = type_variable(variable.name, variable.values, typing)
    drawn = chart_response(request, {variable.name: typed})
    example = text("tutorial", chart.example, descripcion=drawn.alt_text)
    table = _table(variable)
    return _Illustration(
        table.explanation.formula_latex, example, measure_info("tabla_frecuencias").reference
    )


def _shown(value: ResultValue) -> str:
    """El valor de una medida como lo escribe la explicación: sin redondeos de presentación."""
    assert value is not None
    if isinstance(value, tuple):
        return ", ".join(_shown(item) for item in value)
    return value if isinstance(value, str) else format_number(float(value))


def _family_example(family: MeasureFamily) -> _Illustration:
    """Una familia de medidas del selector, con el valor de cada una sobre el Anexo B.1.

    Las medidas de la familia son las que agrupa la pantalla (:func:`measure_groups`), según el
    catálogo del núcleo, salvo las que no admite el Puntaje, que ilustra su propia entrada. No
    tiene fórmula propia: cada medida tiene la suya y su entrada.
    """
    measures = [
        key
        for key, group in measure_groups().items()
        if group is family and _REFERENCE_VARIABLE.scale in measure_scales(key)
    ]
    values = []
    for key in measures:
        result = _computed(_Scenario(key))
        assert isinstance(result, Result), key
        label = measure_info(key).label
        if key == "percentil":
            label = text("pantalla", "medida_con_orden", etiqueta=label, orden=format_number(_PERCENTILE_ORDER))  # fmt: skip
        values.append(text("tutorial", "ejemplo_valor", medida=label, valor=_shown(result.value)))
    example = text("tutorial", "ejemplo_familia", casos=len(B1_PUNTAJE), medidas="; ".join(values))
    return _Illustration(None, example, measure_info(measures[0]).reference)


# ──────────────── los conceptos del Anexo D que no son una medida ────────────────
# No tienen fórmula propia, y su referencia la escribe su entrada: aquí solo se calcula el ejemplo.


def _metric(name: str, values: Iterable[float]) -> Variable:
    return Variable(name=name, scale=Scale.METRIC, values=tuple(float(value) for value in values))


def _enumeration(items: Sequence[object]) -> str:
    """«1, 2 y 3»: los elementos separados por comas, con la conjunción de los textos."""
    *first, last = (str(item) for item in items)
    return text("tutorial", "ejemplo_enumeracion", primeros=", ".join(first), ultimo=last)


def _value(measure: str, variable: Variable, options: CalcOptions) -> str:
    """El valor de una medida sobre una variable, como lo escribe la explicación."""
    result = _computed(_Scenario(measure, variable, options))
    assert isinstance(result, Result), measure
    return _shown(result.value)


def _substitution(measure: str, variable: Variable) -> str:
    """La sustitución numérica que escribe el motor para una medida, con los convenios por defecto."""
    return _computed(_Scenario(measure, variable)).explanation.substitution


def _cancellation_example() -> _Illustration:
    """Cancelación catastrófica: la resta que el motor no hace, frente a su doble pasada corregida.

    La suma de los cuadrados menos el cuadrado de la suma se calcula aquí solo para enseñar cómo
    falla (Anexo A.2), y con sumas exactamente redondeadas, para que lo que falle sea la resta. El
    valor exacto sale de enteros y fracciones, sin coma flotante.
    """
    values = [float(value) for value in _CANCELLATION_VALUES]
    naive = math.fsum(value * value for value in values) - math.fsum(values) ** 2 / len(values)
    exact = sum(value * value for value in _CANCELLATION_VALUES) - Fraction(
        sum(_CANCELLATION_VALUES) ** 2, len(_CANCELLATION_VALUES)
    )
    example = text(
        "tutorial",
        "ejemplo_cancelacion",
        valores=_enumeration(_CANCELLATION_VALUES),
        ingenua=format_number(naive),
        exacta=format_number(float(exact)),
        sustitucion=_substitution("varianza", _metric("x", values)),
    )
    return _Illustration(None, example)


def _convention_example() -> _Illustration:
    """Convenio de cálculo: la varianza y el tercer cuartil del Puntaje con cada convenio."""
    puntaje = _REFERENCE_VARIABLE
    example = text(
        "tutorial",
        "ejemplo_convenio",
        casos=len(puntaje.values),
        muestral=_value("varianza", puntaje, CalcOptions(variance_basis=VarianceBasis.SAMPLE)),
        poblacional=_value(
            "varianza", puntaje, CalcOptions(variance_basis=VarianceBasis.POPULATION)
        ),
        tipo7=_value("q3", puntaje, CalcOptions(quantile_type=QuantileType.TYPE_7)),
        tipo6=_value("q3", puntaje, CalcOptions(quantile_type=QuantileType.TYPE_6)),
    )
    return _Illustration(None, example)


def _determinism_example() -> _Illustration:
    """Determinismo: la varianza del Puntaje con los datos en su orden y en el orden inverso.

    Con todas sus cifras (``repr``), y no con las de la explicación: no basta con que se parezcan.
    """
    puntaje = _REFERENCE_VARIABLE
    backwards = Variable(name=puntaje.name, scale=puntaje.scale, values=puntaje.values[::-1])
    variances = []
    for variable in (puntaje, backwards):
        result = _computed(_Scenario("varianza", variable))
        assert isinstance(result, Result)
        variances.append(repr(result.value))
    in_order, reversed_order = variances
    example = text(
        "tutorial",
        "ejemplo_determinismo",
        casos=len(puntaje.values),
        en_orden=in_order,
        al_reves=reversed_order,
    )
    return _Illustration(None, example)


def _scale_example() -> _Illustration:
    """Escala de medida: cuántos cálculos del motor admite la variable de los ejemplos de cada una."""
    admitted = {
        variable.scale: len(admitted_measures(variable.scale)) for variable in _EXAMPLE_VARIABLES
    }
    example = text(
        "tutorial",
        "ejemplo_escala",
        metrica=admitted[Scale.METRIC],
        ordinal=admitted[Scale.ORDINAL],
        nominal=admitted[Scale.NOMINAL],
    )
    return _Illustration(None, example)


def _strd_example() -> _Illustration:
    """StRD: la media y la desviación típica de NumAcc1, certificadas por el NIST y calculadas."""
    numacc1 = _metric("NumAcc1", _NUMACC1)
    mean, std_dev = _NUMACC1_CERTIFIED
    example = text(
        "tutorial",
        "ejemplo_strd",
        casos=len(_NUMACC1),
        valores=_enumeration(_NUMACC1),
        media_certificada=mean,
        desviacion_certificada=std_dev,
        media=_substitution("media", numacc1),
        desviacion=_value("desv_tipica", numacc1, CalcOptions()),
    )
    return _Illustration(None, example)


def _exact_sum_example() -> _Illustration:
    """Suma exactamente redondeada: 10¹⁶ + 1 − 10¹⁶, de izquierda a derecha y con ``math.fsum``.

    De izquierda a derecha es sumando de dos en dos con el operador: ``sum`` no sirve para
    enseñarlo, porque desde Python 3.12 compensa el error de redondeo.
    """
    example = text(
        "tutorial",
        "ejemplo_suma_exacta",
        secuencial=format_number(reduce(operator.add, _ROUNDING_TERMS)),
        exacta=format_number(math.fsum(_ROUNDING_TERMS)),
    )
    return _Illustration(None, example)


def _metric_variable_example() -> _Illustration:
    """Variable métrica: el rango y la media del Puntaje, que solo tienen sentido con números."""
    puntaje = _REFERENCE_VARIABLE
    example = text(
        "tutorial",
        "ejemplo_variable_metrica",
        rango=_substitution("rango", puntaje),
        media=_value("media", puntaje, CalcOptions()),
    )
    return _Illustration(None, example)


def _nominal_variable_example() -> _Illustration:
    """Variable nominal: las categorías de la Facultad y su moda, lo que se puede contar."""
    example = text(
        "tutorial",
        "ejemplo_variable_nominal",
        categorias=len(_table(_FACULTY).classes),
        moda=_substitution("moda", _FACULTY),
    )
    return _Illustration(None, example)


def _ordinal_variable_example() -> _Illustration:
    """Variable ordinal: el orden de la Satisfacción y su mediana, que no resta categorías."""
    example = text(
        "tutorial",
        "ejemplo_variable_ordinal",
        orden=format_category_order(B8_SATISFACCION_ORDER),
        sustitucion=_substitution("mediana", _SATISFACTION),
    )
    return _Illustration(None, example)


_ILLUSTRATIONS: Final[Mapping[str, Callable[[], _Illustration]]] = {
    "frecuencias_absolutas_acumuladas": partial(_cumulative_example, relative=False),
    "frecuencias_relativas_acumuladas": partial(_cumulative_example, relative=True),
    "intervalos_de_clase": _classes_example,
    **{key: partial(_chart_example, key) for key in _CHARTS},
    **{family.value: partial(_family_example, family) for family in MeasureFamily},
    "cancelacion_catastrofica": _cancellation_example,
    "convenio_de_calculo": _convention_example,
    "determinismo": _determinism_example,
    "escala_de_medida": _scale_example,
    "strd": _strd_example,
    "suma_exactamente_redondeada": _exact_sum_example,
    "variable_metrica": _metric_variable_example,
    "variable_nominal": _nominal_variable_example,
    "variable_ordinal": _ordinal_variable_example,
    "grafico_qq": _qq_example,
}
"""Las ilustraciones que no son la explicación de una sola medida. Las familias son las del núcleo."""


def _illustration(key: str) -> _Illustration:
    if key in _SAMPLING_MEASURES:
        return _sampling_example(key)
    if key in NORMALITY_TESTS:
        return _normality_example(key)
    if key in _ILLUSTRATIONS:
        return _ILLUSTRATIONS[key]()
    return _measure_example(key)


def _seed_entry(term: GlossaryTerm) -> GlossaryEntry:
    if term.measure is None:
        # Un término que no nombra ningún cálculo trae escritos su ejemplo y su referencia.
        return GlossaryEntry(
            key=term.key,
            term=term.term,
            definition=term.definition,
            example=term.example,
            reference=term.reference,
        )
    illustration = _illustration(term.measure)
    return GlossaryEntry(
        key=term.key,
        term=term.term,
        definition=term.definition,
        formula_latex=term.formula or illustration.formula,
        example=illustration.example,
        reference=term.reference or illustration.reference,
    )


def glossary_seed(terms: Iterable[GlossaryTerm] | None = None) -> tuple[GlossaryEntry, ...]:
    """Las entradas del glosario con lo que el motor añade a cada una (RF-TUT-04).

    Sin ``terms``, el glosario completo, con las medidas que tenga el catálogo del núcleo en ese
    momento (:func:`app.resources.anexo_d.glossary`).
    """
    return tuple(_seed_entry(term) for term in (glossary() if terms is None else terms))


def tour_seed(steps: Iterable[TourStep] = TOUR) -> tuple[TourStep, ...]:
    """Los pasos del recorrido, en su orden (RF-TUT-01)."""
    return tuple(sorted(steps, key=lambda step: step.order))


def tutorial_seed(
    glossary: Iterable[GlossaryEntry] | None = None, tour: Iterable[TourStep] | None = None
) -> tuple[SeedEntry, ...]:
    """El contenido con el que se siembra ``contenido_tutorial`` (RF-TUT-05).

    El glosario lleva el orden en que se siembra, primero el Anexo D y después los términos de la
    interfaz: una base ya sembrada recibe las entradas nuevas al final, sin que cambie el orden de
    las que tenía. La página las presenta por orden alfabético (:func:`glossary_views`).
    """
    entries = [
        SeedEntry(
            kind="paso",
            key=step.key,
            fields={
                "titulo": step.title,
                "texto": step.text,
                "orden": step.order,
                "zona": step.zone,
            },
        )
        for step in (tour_seed() if tour is None else tour_seed(tour))
    ]
    seeded = glossary_seed() if glossary is None else tuple(glossary)
    entries += [
        SeedEntry(
            kind="glosario",
            key=entry.key,
            fields={
                "titulo": entry.term,
                "texto": entry.definition,
                "orden": position,
                "formula": entry.formula_latex,
                "ejemplo": entry.example,
                "referencia": entry.reference,
            },
        )
        for position, entry in enumerate(seeded, start=1)
    ]
    return tuple(entries)


def _plain(written: str) -> str:
    """El texto sin tildes ni mayúsculas, para buscar como se escribe de prisa."""
    lowered = unicodedata.normalize("NFD", written.casefold())
    return "".join(character for character in lowered if unicodedata.category(character) != "Mn")


def matches(entry: GlossaryEntry | GlossaryView, query: str) -> bool:
    """Si una entrada responde a lo buscado, en su término o en su definición (RF-TUT-03)."""
    needle = _plain(query).strip()
    if not needle:
        return True
    haystack = _plain(f"{entry.term} {entry.definition} {entry.example or ''}")
    return all(word in haystack for word in needle.split())


def glossary_views(
    documents: Sequence[TutorialContentDocument], query: str = ""
) -> tuple[GlossaryView, ...]:
    """Las entradas guardadas que responden a lo buscado, por orden alfabético (RF-TUT-03).

    El orden sale del término tal como está guardado, que es el que el administrador edita, y no
    del orden en que se sembró: así las entradas del E-28 quedan entre las del Anexo D.
    """
    views = [
        GlossaryView(
            key=document.key,
            term=document.title,
            definition=document.text,
            formula_latex=document.formula,
            formula_mathml=None if document.formula is None else formula_mathml(document.formula),
            example=document.example,
            reference=document.reference,
        )
        for document in documents
    ]
    views.sort(key=lambda view: glossary_order(view.term))
    return tuple(view for view in views if matches(view, query))


# ─────────────────────────────── el recorrido ───────────────────────────────


@dataclass(frozen=True, slots=True)
class TourState:
    """Dónde va el recorrido: en un paso, sin empezar o terminado (RF-TUT-02)."""

    step: int | None
    done: bool

    @property
    def running(self) -> bool:
        return self.step is not None


@dataclass(frozen=True, slots=True)
class TourView:
    """El paso que se muestra, con su lugar en el recorrido."""

    step: TourStep
    position: int
    total: int

    @property
    def first(self) -> bool:
        return self.position == 1

    @property
    def last(self) -> bool:
        return self.position == self.total


def parse_tour(stored: str | None, *, total: int) -> TourState:
    """El estado guardado en el navegador. Lo que no se entiende es un recorrido sin empezar."""
    if stored == _DONE:
        return TourState(step=None, done=True)
    found = _STEP.fullmatch(stored or "")
    if found is None:
        return TourState(step=None, done=False)
    step = int(found.group(1))
    if not 1 <= step <= total:
        return TourState(step=None, done=False)
    return TourState(step=step, done=False)


def tour_cookie(state: TourState) -> str:
    """El estado tal como se guarda en el navegador."""
    if state.done:
        return _DONE
    return "" if state.step is None else f"paso:{state.step}"


def tour_position(state: TourState, total: int, direction: int) -> TourState:
    """El estado tras avanzar o retroceder un paso.

    Pasar del último paso completa el recorrido; retroceder del primero se queda en él.
    """
    if state.step is None:
        return TourState(step=1, done=False)
    step = state.step + direction
    if step > total:
        return TourState(step=None, done=True)
    return TourState(step=max(step, 1), done=False)


def tour_steps(documents: Sequence[TutorialContentDocument]) -> tuple[TourStep, ...]:
    """Los pasos tal como están guardados, en su orden (RF-TUT-05)."""
    return tuple(
        TourStep(
            key=document.key,
            order=document.order or position,
            zone=document.zone or "",
            title=document.title,
            text=document.text,
        )
        for position, document in enumerate(documents, start=1)
    )


def tour_view(state: TourState, steps: Sequence[TourStep]) -> TourView | None:
    """El paso que toca mostrar, si el recorrido está en marcha."""
    if state.step is None or not steps:
        return None
    position = min(state.step, len(steps))
    return TourView(step=steps[position - 1], position=position, total=len(steps))
