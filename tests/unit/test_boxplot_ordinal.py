"""Diagrama de caja de una variable ordinal, contrastado con la Tabla 44.

En escala ordinal la caja no tiene vallados ni valores atípicos: ambos exigen
restar categorías, y la Tabla 16 no admite el rango intercuartílico en esa
escala. Los cuartiles salen del método tipo 1 y los bigotes llegan a las
categorías mínima y máxima observadas (Anexo A.5, Tabla 18, RF-GRA-05).

Por eso es un tipo aparte, sin los campos que aquí no tendrían sentido: así
nadie puede dibujar por descuido un vallado sobre categorías.

Escritas antes que la implementación.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from core.boxplot import box_plot, ordinal_box_plot
from core.models import CalcOptions, DomainError, OrdinalBoxPlot, Scale, Variable
from core.position import quartile
from core.version import ENGINE_VERSION

ORDEN: tuple[str, ...] = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")

#: Tabla 42.
SATISFACCION: tuple[str | None, ...] = (
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
)  # fmt: skip


@pytest.fixture
def satisfaccion() -> Variable:
    return Variable(name="Satisfacción", scale=Scale.ORDINAL, values=SATISFACCION, categories=ORDEN)


@pytest.fixture
def caja(satisfaccion: Variable) -> OrdinalBoxPlot:
    return ordinal_box_plot(satisfaccion)


# ─────────────────── Tabla 44 ───────────────────


def test_cuartiles_de_la_caja(caja: OrdinalBoxPlot) -> None:
    assert (caja.q1, caja.median, caja.q3) == ("Baja", "Media", "Alta")


def test_los_bigotes_llegan_a_las_categorias_extremas(caja: OrdinalBoxPlot) -> None:
    assert (caja.lower_whisker, caja.upper_whisker) == ("Muy baja", "Muy alta")


def test_la_caja_ordinal_no_tiene_vallados_ni_atipicos(caja: OrdinalBoxPlot) -> None:
    """Corrección por construcción: el tipo ni siquiera tiene esos campos."""
    for campo in ("lower_fence", "upper_fence", "outliers", "iqr"):
        assert not hasattr(caja, campo), campo


def test_los_cuartiles_son_los_del_modulo_de_posicion(
    caja: OrdinalBoxPlot, satisfaccion: Variable
) -> None:
    """Una sola ruta de cálculo, como en la caja métrica."""
    for k, valor in ((1, caja.q1), (2, caja.median), (3, caja.q3)):
        assert valor == quartile(satisfaccion, k, CalcOptions()).value


def test_conserva_el_orden_declarado_para_dibujar_el_eje(caja: OrdinalBoxPlot) -> None:
    assert caja.categories == ORDEN


def test_recuentos(caja: OrdinalBoxPlot) -> None:
    assert (caja.valid_n, caja.missing_n) == (12, 1)


# ─────────────────── avisos y explicación ───────────────────


def test_lleva_el_aviso_de_la_tabla_18(caja: OrdinalBoxPlot) -> None:
    assert any("vallados" in aviso for aviso in caja.warnings)


def test_advierte_de_los_cuartiles_que_caen_en_un_limite(caja: OrdinalBoxPlot) -> None:
    """Q1 y la mediana están en el límite de su categoría (nota del Anexo B.8)."""
    assert len([aviso for aviso in caja.warnings if "límite" in aviso]) == 2


def test_cada_aviso_de_limite_dice_de_que_cuartil_habla(caja: OrdinalBoxPlot) -> None:
    """En la caja conviven tres cuartiles: «el valor» a secas no diría cuál."""
    avisos = [aviso for aviso in caja.warnings if "límite" in aviso]
    assert avisos[0].startswith("Primer cuartil")
    assert avisos[1].startswith("Mediana")


def test_la_caja_lleva_explicacion_completa_y_version_del_motor(caja: OrdinalBoxPlot) -> None:
    explicacion = caja.explanation
    assert explicacion.definition.strip()
    assert explicacion.formula_latex.strip()
    assert "tipo 1" in explicacion.convention
    assert explicacion.reference.strip()
    assert explicacion.alternative is None
    assert caja.engine_version == ENGINE_VERSION


def test_la_sustitucion_nombra_cada_elemento(caja: OrdinalBoxPlot) -> None:
    sustitucion = caja.explanation.substitution
    for categoria in ORDEN:
        assert f"«{categoria}»" in sustitucion, f"falta «{categoria}» en: {sustitucion}"


# ─────────────────── casos límite ───────────────────


def test_los_bigotes_ignoran_las_categorias_declaradas_sin_observaciones() -> None:
    variable = Variable(
        name="X", scale=Scale.ORDINAL, values=("D", "B"), categories=("A", "B", "C", "D")
    )
    caja = ordinal_box_plot(variable)
    assert (caja.lower_whisker, caja.upper_whisker) == ("B", "D")
    assert caja.categories == ("A", "B", "C", "D")


def test_con_una_sola_observacion_todo_vale_esa_categoria() -> None:
    unica = Variable(name="X", scale=Scale.ORDINAL, values=("Media",), categories=ORDEN)
    caja = ordinal_box_plot(unica)
    assert {caja.lower_whisker, caja.q1, caja.median, caja.q3, caja.upper_whisker} == {"Media"}


def test_sin_valores_validos_no_hay_caja() -> None:
    vacia = Variable(name="X", scale=Scale.ORDINAL, values=(None, None), categories=ORDEN)
    with pytest.raises(DomainError, match="ningún valor válido"):
        ordinal_box_plot(vacia)


def test_una_variable_metrica_se_dirige_a_la_caja_metrica() -> None:
    puntaje = Variable(name="Puntaje", scale=Scale.METRIC, values=(1.0, 2.0, 3.0))
    with pytest.raises(DomainError, match="box_plot"):
        ordinal_box_plot(puntaje)


def test_una_variable_nominal_se_rechaza() -> None:
    facultad = Variable(name="Facultad", scale=Scale.NOMINAL, values=("A", "B"))
    with pytest.raises(DomainError):
        ordinal_box_plot(facultad)


def test_la_caja_metrica_dirige_las_ordinales_a_la_suya(satisfaccion: Variable) -> None:
    with pytest.raises(DomainError, match="ordinal_box_plot"):
        box_plot(satisfaccion, CalcOptions())


# ─────────────────── el tipo no admite cajas imposibles ───────────────────


def test_una_categoria_ajena_al_orden_declarado_se_rechaza(caja: OrdinalBoxPlot) -> None:
    with pytest.raises(DomainError, match="orden declarado"):
        replace(caja, q1="Inexistente")


def test_unos_cuartiles_desordenados_se_rechazan(caja: OrdinalBoxPlot) -> None:
    """INV-1, con el orden declarado."""
    with pytest.raises(DomainError, match="INV-1"):
        replace(caja, q1="Muy alta")


def test_un_bigote_metido_dentro_de_la_caja_se_rechaza(caja: OrdinalBoxPlot) -> None:
    with pytest.raises(DomainError, match="INV-1"):
        replace(caja, lower_whisker="Media")
