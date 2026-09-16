"""Recorrido guiado y glosario: su contenido y su estado (E-24, RF-TUT-01 a RF-TUT-05).

Dos de las tres piezas de la Tabla 20. La tercera, la ayuda contextual, es el panel «¿Cómo se
calculó?» del E-22, y aquí no se duplica.

- **El glosario se siembra con lo que escribe el motor.** El Anexo D da el término y su
  definición; la fórmula y el ejemplo numérico que pide RF-TUT-04 los produce el propio cálculo
  sobre el Anexo B.1, igual que el catálogo obtiene su fórmula del motor. Un ejemplo copiado a
  mano es un ejemplo que puede dejar de ser cierto sin que nadie se entere.
- **El contenido vive en la base de datos** (RF-TUT-05): esto construye la semilla y presenta lo
  que haya guardado, que es lo que el administrador edita.
- **El estado del recorrido es del navegador**, no del servidor: en qué paso va, si lo descartó
  o si lo completó (RF-TUT-02). No es un dato del usuario ni hace falta guardarlo en la base.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from markupsafe import Markup

from app.repositories.documents import TutorialContentDocument
from app.repositories.tutorial import SeedEntry
from app.resources import text
from app.resources.anexo_b import B1_PUNTAJE
from app.resources.anexo_d import GLOSSARY, GlossaryTerm
from app.resources.recorrido import TOUR, TourStep
from app.services.formulas import formula_mathml
from core.analysis import request_measure
from core.catalog import measure_info
from core.compatibility import Rejection
from core.models import CalcOptions, Scale, Variable, VarianceBasis
from core.sampling import sample_size_for_proportion

__all__ = [
    "RECORRIDO_COOKIE",
    "RECORRIDO_DIAS",
    "GlossaryEntry",
    "GlossaryView",
    "TourState",
    "TourView",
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
"""El orden con el que se ilustra el término «cuantil»."""

_POPULATION_VARIANCE: Final = "varianza_poblacional"
"""Clave con la que el Anexo D pide la varianza con el convenio poblacional, que no es una
medida aparte del catálogo sino la misma con el otro convenio (Tabla 17)."""

_SAMPLING_MEASURES: Final = frozenset({"tamano_muestra", "margen_error"})
"""Los términos del muestreo no se calculan sobre una variable (RF-MUE-09)."""

_SAMPLE_CONFIDENCE: Final = 0.95
_SAMPLE_MARGIN: Final = 0.05
_SAMPLE_POPULATION: Final = 1000

_REFERENCE_VARIABLE: Final = Variable(
    name="Puntaje", scale=Scale.METRIC, values=tuple(float(value) for value in B1_PUNTAJE)
)
"""El Puntaje del Anexo B.1: la variable sobre la que se calculan los ejemplos del glosario."""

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


def _measure_example(key: str) -> tuple[str, str, str]:
    """La fórmula, el ejemplo y la referencia de una medida, calculados sobre el Anexo B.1."""
    options = CalcOptions()
    measure = key
    if key == _POPULATION_VARIANCE:
        measure, options = "varianza", CalcOptions(variance_basis=VarianceBasis.POPULATION)
    order = _PERCENTILE_ORDER if measure == "percentil" else None
    outcome = request_measure(measure, _REFERENCE_VARIABLE, options, percentile=order)
    assert not isinstance(outcome, Rejection), key
    explanation = outcome.explanation
    example = text(
        "tutorial",
        "ejemplo_anexo_b1",
        casos=len(B1_PUNTAJE),
        sustitucion=explanation.substitution,
    )
    return explanation.formula_latex, example, measure_info(measure).reference


def _sampling_example(key: str) -> tuple[str, str, str]:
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
    return result.explanation.formula_latex, example, measure_info(key).reference


def _seed_entry(term: GlossaryTerm) -> GlossaryEntry:
    if term.measure is None:
        return GlossaryEntry(key=term.key, term=term.term, definition=term.definition)
    if term.measure in _SAMPLING_MEASURES:
        formula, example, reference = _sampling_example(term.measure)
    else:
        formula, example, reference = _measure_example(term.measure)
    return GlossaryEntry(
        key=term.key,
        term=term.term,
        definition=term.definition,
        formula_latex=formula,
        example=example,
        reference=reference,
    )


def glossary_seed(terms: Iterable[GlossaryTerm] = GLOSSARY) -> tuple[GlossaryEntry, ...]:
    """Las entradas del Anexo D con lo que el motor añade a cada una (RF-TUT-04)."""
    return tuple(_seed_entry(term) for term in terms)


def tour_seed(steps: Iterable[TourStep] = TOUR) -> tuple[TourStep, ...]:
    """Los pasos del recorrido, en su orden (RF-TUT-01)."""
    return tuple(sorted(steps, key=lambda step: step.order))


def tutorial_seed(
    glossary: Iterable[GlossaryEntry] | None = None, tour: Iterable[TourStep] | None = None
) -> tuple[SeedEntry, ...]:
    """El contenido con el que se siembra ``contenido_tutorial`` (RF-TUT-05).

    El glosario lleva su orden, el del Anexo D: en la base de datos el orden alfabético del
    español no coincide con el de los caracteres, así que se guarda en lugar de deducirse.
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
    """Las entradas guardadas que responden a lo buscado, en el orden del glosario."""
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
