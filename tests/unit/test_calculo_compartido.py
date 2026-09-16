"""Lo que se deriva de los valores de una variable se calcula una sola vez (Tabla 21).

Medido en el perfil de un análisis completo de 100 000 filas (20 medidas, con la tabla de
frecuencias y el diagrama de caja): cada medida volvía a sacar los valores numéricos de la
variable —22 recorridos—, a ordenarlos —14 ordenaciones—, a calcular la media y la suma de
cuadrados —4 veces— y a escribir los 100 000 términos de la suma de cuadrados para enseñar
luego cuatro. Medio segundo de un objetivo de 1,5 s.

Una :class:`~core.models.Variable` es inmutable: lo que se deriva de sus valores no puede
cambiar, así que se guarda con ella y dura lo que dura la variable. Estas pruebas fijan que se
reutiliza y que guardarlo no cambia nada de lo que la variable es: ni su igualdad, ni su hash,
ni su representación, ni los resultados, que siguen comprobando las pruebas de cada módulo y
la batería de validación.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import pytest

from core import boxplot, descriptive, frequency, models, position
from core.analysis import MeasureSelection, analyze
from core.compatibility import admitted_measures
from core.descriptive import cv, standard_error, std_dev, variance
from core.explain import format_number
from core.models import Scale, Variable
from core.position import sorted_values

PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip


def _metrica(valores: Iterable[float | None] = PUNTAJES) -> Variable:
    return Variable(name="Puntaje", scale=Scale.METRIC, values=tuple(valores))


# ─────────────────────────────── la variable ───────────────────────────────


def test_los_valores_numericos_se_sacan_una_sola_vez() -> None:
    variable = _metrica((3, None, 1.5, 2))
    assert variable.numeric_values() == (3.0, 1.5, 2.0)
    assert variable.numeric_values() is variable.numeric_values()


def test_los_valores_se_ordenan_una_sola_vez() -> None:
    variable = _metrica()
    assert sorted_values(variable) == tuple(sorted(float(v) for v in PUNTAJES))
    assert sorted_values(variable) is sorted_values(variable)


def test_lo_derivado_se_calcula_una_sola_vez_por_clave() -> None:
    variable = _metrica()
    llamadas: list[str] = []

    def suma() -> float:
        llamadas.append("suma")
        return sum(variable.numeric_values())

    assert variable.derived("suma", suma) == variable.derived("suma", suma) == sum(PUNTAJES)
    assert llamadas == ["suma"]


def test_lo_guardado_no_cambia_la_igualdad_el_hash_ni_la_representacion() -> None:
    usada = _metrica()
    nueva = _metrica()
    sorted_values(usada)
    variance(usada)
    assert usada == nueva
    assert hash(usada) == hash(nueva)
    assert repr(usada) == repr(nueva)


def test_una_variable_rehecha_con_otros_valores_no_hereda_lo_guardado() -> None:
    original = _metrica((1, 2, 3))
    assert sorted_values(original) == (1.0, 2.0, 3.0)
    otra = dataclasses.replace(original, values=(8, 7))
    assert otra.numeric_values() == (8.0, 7.0)
    assert sorted_values(otra) == (7.0, 8.0)


def test_pedir_valores_numericos_a_una_nominal_sigue_siendo_un_error() -> None:
    nominal = Variable(name="Facultad", scale=Scale.NOMINAL, values=("Diseño", "Medicina"))
    with pytest.raises(models.DomainError):
        nominal.numeric_values()
    with pytest.raises(models.DomainError):
        nominal.numeric_values()


# ─────────────────────────────── un análisis completo ───────────────────────────────


def _contador(original: Callable[..., Any], llamadas: list[int], tamano: int) -> Callable[..., Any]:
    def contar(valores: Iterable[Any], *args: Any, **kwargs: Any) -> Any:
        lista = list(valores)
        if len(lista) == tamano:
            llamadas.append(len(lista))
        return original(lista, *args, **kwargs)

    return contar


@pytest.fixture
def ordenaciones(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Cuenta las ordenaciones de los 1000 valores de :func:`_mil`, en todo el núcleo."""
    llamadas: list[int] = []
    for modulo in (models, descriptive, position, frequency, boxplot):
        monkeypatch.setattr(modulo, "sorted", _contador(sorted, llamadas, 1000), raising=False)
    yield llamadas


def _mil() -> Variable:
    return _metrica(float((i * 7919) % 1000) / 4 for i in range(1000))


def test_un_analisis_completo_ordena_los_valores_una_sola_vez(ordenaciones: list[int]) -> None:
    variable = _mil()
    medidas = (*sorted(admitted_measures(Scale.METRIC)), "tabla_frecuencias", "diagrama_caja")
    entradas = analyze(variable, MeasureSelection(medidas, percentiles=(5.0, 10.0, 90.0, 95.0)))
    assert len(entradas) == len(medidas) + 3
    assert ordenaciones == [1000]


def test_la_media_y_la_suma_de_cuadrados_se_calculan_una_vez(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llamadas: list[int] = []
    original = descriptive._centered_sum_of_squares

    def contar(valores: Any) -> tuple[float, float]:
        llamadas.append(len(valores))
        return original(valores)

    monkeypatch.setattr(descriptive, "_centered_sum_of_squares", contar)
    variable = _mil()
    for medida in (variance, std_dev, cv, standard_error):
        assert medida(variable).value is not None
    assert llamadas == [1000]


def test_la_suma_de_cuadrados_solo_escribe_los_terminos_que_se_muestran(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RF-EXP-03 abrevia la enumeración a cuatro términos; los demás no se escriben."""
    escritos: list[float] = []
    original = format_number

    def contar(valor: float, *args: Any, **kwargs: Any) -> str:
        escritos.append(valor)
        return original(valor, *args, **kwargs)

    monkeypatch.setattr(descriptive, "format_number", contar)
    variable = _metrica(float(i) for i in range(1000))
    sustitucion = variance(variable).explanation.substitution
    assert "(0 − 499.5)² + (1 − 499.5)² + (2 − 499.5)² + … + (999 − 499.5)²" in sustitucion
    assert len(escritos) < 10
