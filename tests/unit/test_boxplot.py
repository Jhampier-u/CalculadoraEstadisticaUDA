"""Elementos del diagrama de caja, contrastados con la Tabla 37.

Criterio de cierre de E-06: reproducir la Tabla 37 exactamente **y que los
bigotes no coincidan con los vallados**. Esa segunda parte es lo que distingue
una implementación correcta de la equivocación más frecuente en este cálculo:
dibujar el bigote hasta el vallado en lugar de hasta el dato observado más
extremo que queda dentro de él. Con los datos del Anexo B la diferencia es
visible —el vallado inferior vale 44.75 y el bigote 59—, así que hay una prueba
dedicada solo a eso.

Escritas antes que la implementación.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from core.boxplot import box_plot
from core.models import BoxPlot, CalcOptions, DomainError, QuantileType, Scale, Variable
from core.version import ENGINE_VERSION

PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)
FACTOR_3 = CalcOptions(outlier_factor=3)
SIN_ATIPICOS = CalcOptions(outlier_factor=None)


@pytest.fixture
def puntaje() -> Variable:
    return Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)


@pytest.fixture
def caja(puntaje: Variable) -> BoxPlot:
    return box_plot(puntaje, TIPO_7)


# ─────────────────── Tabla 37, elemento a elemento ───────────────────


def test_vallado_inferior(caja: BoxPlot) -> None:
    """Q1 − 1.5 × RIC = 68 − 1.5 × 15.5."""
    assert caja.lower_fence == 44.750000


def test_vallado_superior(caja: BoxPlot) -> None:
    """Q3 + 1.5 × RIC = 83.5 + 1.5 × 15.5."""
    assert caja.upper_fence == 106.750000


def test_bigote_inferior(caja: BoxPlot) -> None:
    """Valor observado más bajo por encima del vallado inferior."""
    assert caja.lower_whisker == 59.0


def test_bigote_superior(caja: BoxPlot) -> None:
    """Valor observado más alto por debajo del vallado superior."""
    assert caja.upper_whisker == 95.0


def test_valores_atipicos(caja: BoxPlot) -> None:
    """Único valor fuera de los vallados."""
    assert caja.outliers == (32.0,)


def test_los_bigotes_no_coinciden_con_los_vallados(caja: BoxPlot) -> None:
    """La prueba que da sentido al módulo.

    Si el bigote inferior valiera 44.75 en lugar de 59, la implementación estaría
    dibujando el vallado y no el dato. Es el error más frecuente aquí, y con
    estos datos se ve a simple vista.
    """
    assert caja.lower_fence is not None
    assert caja.upper_fence is not None
    assert caja.lower_whisker != caja.lower_fence
    assert caja.lower_whisker > caja.lower_fence
    assert caja.upper_whisker < caja.upper_fence


def test_los_bigotes_son_valores_realmente_observados(caja: BoxPlot, puntaje: Variable) -> None:
    observados = set(puntaje.numeric_values())
    assert caja.lower_whisker in observados
    assert caja.upper_whisker in observados


# ─────────────────── cuartiles: los mismos que el módulo de posición ───────────────────


def test_los_cuartiles_coinciden_con_el_modulo_de_posicion(puntaje: Variable) -> None:
    """RF-GRA-04 en espíritu: dos rutas de cálculo acabarían discrepando."""
    from core.position import quartile

    caja = box_plot(puntaje, TIPO_7)
    assert caja.q1 == quartile(puntaje, 1, TIPO_7).value
    assert caja.median == quartile(puntaje, 2, TIPO_7).value
    assert caja.q3 == quartile(puntaje, 3, TIPO_7).value


def test_el_metodo_de_cuantil_activo_cambia_los_vallados(puntaje: Variable) -> None:
    """Con el tipo 6, Q3 vale 84.5 y el RIC 16.5, así que los vallados se mueven."""
    caja = box_plot(puntaje, TIPO_6)
    assert caja.q3 == 84.5
    assert caja.iqr == 16.5
    assert caja.lower_fence == pytest.approx(68 - 1.5 * 16.5)
    assert caja.upper_fence == pytest.approx(84.5 + 1.5 * 16.5)
    # El 32 sigue siendo atípico, pero por un margen distinto.
    assert caja.outliers == (32.0,)


def test_el_rango_intercuartilico_es_exactamente_q3_menos_q1(caja: BoxPlot) -> None:
    """INV-2."""
    assert caja.iqr == pytest.approx(caja.q3 - caja.q1, rel=1e-15)


# ─────────────────── el factor de atípicos ───────────────────


def test_con_factor_tres_el_treinta_y_dos_deja_de_ser_atipico(puntaje: Variable) -> None:
    """Tabla 17: 3 × RIC es la alternativa admitida."""
    caja = box_plot(puntaje, FACTOR_3)
    assert caja.lower_fence == pytest.approx(68 - 3 * 15.5)
    assert caja.outliers == ()
    assert caja.lower_whisker == 32.0


def test_la_deteccion_de_atipicos_se_puede_desactivar(puntaje: Variable) -> None:
    """Tabla 17 admite «desactivado» como alternativa del criterio."""
    caja = box_plot(puntaje, SIN_ATIPICOS)
    assert caja.outliers == ()
    assert caja.lower_whisker == 32.0
    assert caja.upper_whisker == 95.0
    assert caja.lower_fence is None
    assert caja.upper_fence is None


def test_desactivar_los_atipicos_queda_dicho_en_el_convenio(puntaje: Variable) -> None:
    assert "desactiv" in box_plot(puntaje, SIN_ATIPICOS).explanation.convention.lower()


def test_el_factor_aparece_en_el_convenio(caja: BoxPlot) -> None:
    assert "1.5" in caja.explanation.convention


def test_la_alternativa_dice_que_con_tres_ric_no_quedaria_ningun_atipico(caja: BoxPlot) -> None:
    """RF-EXP-05: el otro criterio de la Tabla 17, ya calculado, no solo nombrado."""
    assert caja.explanation.alternative == (
        "Con el criterio de 3 × RIC los vallados valdrían 21.5 y 130, "
        "y no habría ningún valor atípico."
    )


def test_el_aviso_de_un_unico_atipico_va_en_singular(caja: BoxPlot) -> None:
    """Lo lee una persona: «Se señalan» para un solo valor chirría."""
    assert "Se señala, pero no se excluye" in caja.warnings[0]


# ─────────────────── los atípicos no se excluyen de nada ───────────────────


def test_los_atipicos_siguen_contando_en_los_cuartiles(puntaje: Variable) -> None:
    """Se señalan, no se descartan. Excluirlos cambiaría todas las demás medidas."""
    caja = box_plot(puntaje, TIPO_7)
    assert caja.valid_n == 24
    sin_el_atipico = Variable(
        name="Puntaje", scale=Scale.METRIC, values=tuple(v for v in PUNTAJES if v != 32)
    )
    otra = box_plot(sin_el_atipico, TIPO_7)
    # Q1 resiste la exclusión —sigue valiendo 68—, pero la mediana y Q3 no: si el
    # 32 se descartara, la caja sería otra.
    assert (otra.median, otra.q3) != (caja.median, caja.q3)


def test_los_atipicos_se_devuelven_ordenados() -> None:
    variable = Variable(
        name="X",
        scale=Scale.METRIC,
        values=(100.0, 1.0, 50.0, 51.0, 52.0, 53.0, 54.0, 55.0, -100.0),
    )
    caja = box_plot(variable, TIPO_7)
    assert list(caja.outliers) == sorted(caja.outliers)
    assert -100.0 in caja.outliers
    assert 100.0 in caja.outliers


def test_los_atipicos_caen_todos_fuera_de_los_vallados(puntaje: Variable) -> None:
    caja = box_plot(puntaje, TIPO_7)
    assert caja.lower_fence is not None
    assert caja.upper_fence is not None
    for value in caja.outliers:
        assert value < caja.lower_fence or value > caja.upper_fence


# ─────────────────── invariantes y casos límite ───────────────────


def test_invariante_de_ordenacion(caja: BoxPlot) -> None:
    """INV-1, extendido a los bigotes y los vallados."""
    assert caja.lower_fence is not None
    assert caja.upper_fence is not None
    assert caja.lower_fence <= caja.lower_whisker <= caja.q1
    assert caja.q1 <= caja.median <= caja.q3
    assert caja.q3 <= caja.upper_whisker <= caja.upper_fence


def test_el_orden_de_entrada_no_altera_nada(puntaje: Variable) -> None:
    """INV-8."""
    revuelto = Variable(name="X", scale=Scale.METRIC, values=tuple(reversed(PUNTAJES)))
    original, alterado = box_plot(puntaje, TIPO_7), box_plot(revuelto, TIPO_7)
    assert (original.q1, original.median, original.q3) == (
        alterado.q1,
        alterado.median,
        alterado.q3,
    )
    assert original.outliers == alterado.outliers
    assert (original.lower_whisker, original.upper_whisker) == (
        alterado.lower_whisker,
        alterado.upper_whisker,
    )


def test_con_todos_los_valores_iguales_la_caja_se_degenera() -> None:
    """RIC cero: los vallados coinciden con los cuartiles y no hay atípicos."""
    constante = Variable(name="X", scale=Scale.METRIC, values=(7.0,) * 5)
    caja = box_plot(constante, TIPO_7)
    assert caja.iqr == 0.0
    assert caja.lower_fence == caja.upper_fence == 7.0
    assert caja.lower_whisker == caja.upper_whisker == 7.0
    assert caja.outliers == ()


def test_con_una_sola_observacion_todo_vale_ese_valor() -> None:
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    caja = box_plot(unica, TIPO_7)
    assert caja.q1 == caja.median == caja.q3 == 5.0
    assert caja.lower_whisker == caja.upper_whisker == 5.0
    assert caja.outliers == ()


def test_si_ningun_dato_cae_dentro_los_bigotes_se_reducen_a_la_caja() -> None:
    """Caso límite hallado al implementar, no previsto en la Tabla 37.

    Con un factor por debajo de 0.5 y solo dos observaciones, los dos datos
    quedan fuera de sus propios vallados. No hay bigote que dibujar, así que se
    reducen a la caja y se advierte.
    """
    dos = Variable(name="X", scale=Scale.METRIC, values=(0.0, 10.0))
    caja = box_plot(dos, CalcOptions(outlier_factor=0.4))
    assert caja.outliers == (0.0, 10.0)
    assert (caja.lower_whisker, caja.upper_whisker) == (caja.q1, caja.q3)
    assert any("ninguna observación" in aviso for aviso in caja.warnings)


def test_los_valores_ausentes_no_cuentan() -> None:
    variable = Variable(name="X", scale=Scale.METRIC, values=(1.0, None, 2.0, None, 3.0))
    caja = box_plot(variable, TIPO_7)
    assert caja.valid_n == 3
    assert caja.missing_n == 2


def test_sin_valores_validos_no_hay_caja() -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    with pytest.raises(DomainError, match="ningún valor válido"):
        box_plot(vacia, TIPO_7)


def test_una_variable_nominal_se_rechaza() -> None:
    facultad = Variable(name="Facultad", scale=Scale.NOMINAL, values=("A", "B"))
    with pytest.raises(DomainError):
        box_plot(facultad, TIPO_7)


# La caja de una variable ordinal tiene su propio tipo y sus propias pruebas:
# tests/unit/test_boxplot_ordinal.py.


# ─────────────────── trazabilidad ───────────────────


def test_la_caja_lleva_explicacion_completa_y_version_del_motor(caja: BoxPlot) -> None:
    explicacion = caja.explanation
    assert explicacion.definition.strip()
    assert explicacion.formula_latex.strip()
    assert explicacion.convention.strip()
    assert explicacion.substitution.strip()
    assert explicacion.reference.strip()
    assert caja.engine_version == ENGINE_VERSION


def test_la_sustitucion_permite_rehacer_los_vallados_a_mano(caja: BoxPlot) -> None:
    """RF-EXP-02: con lo que muestra debe bastar para reproducirlo."""
    sustitucion = caja.explanation.substitution
    for fragmento in ("68", "83.5", "15.5", "1.5", "44.75", "106.75"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_se_advierte_de_la_presencia_de_atipicos(caja: BoxPlot) -> None:
    """RF-CAL-10 los enumera entre los avisos que hay que dar."""
    assert any("atípico" in aviso for aviso in caja.warnings)


def test_sin_atipicos_no_se_advierte_de_nada(puntaje: Variable) -> None:
    assert not any("atípico" in aviso for aviso in box_plot(puntaje, FACTOR_3).warnings)


# ─────────────────── el tipo no admite cajas imposibles ───────────────────


def test_unos_cuartiles_desordenados_se_rechazan(caja: BoxPlot) -> None:
    """INV-1, comprobado en el propio tipo y no solo en quien lo construye."""
    with pytest.raises(DomainError, match="INV-1"):
        replace(caja, median=caja.q3 + 1)


def test_un_ric_que_no_es_q3_menos_q1_se_rechaza(caja: BoxPlot) -> None:
    """INV-2."""
    with pytest.raises(DomainError, match="INV-2"):
        replace(caja, iqr=caja.iqr + 1)


def test_un_bigote_metido_dentro_de_la_caja_se_rechaza(caja: BoxPlot) -> None:
    with pytest.raises(DomainError, match="caen dentro de la caja"):
        replace(caja, lower_whisker=caja.median)


def test_unos_atipicos_desordenados_se_rechazan(caja: BoxPlot) -> None:
    with pytest.raises(DomainError, match="no vienen ordenados"):
        replace(caja, outliers=(9.0, 1.0))
