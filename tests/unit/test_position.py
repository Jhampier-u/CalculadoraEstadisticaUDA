"""Medidas de posición: cuantiles, cuartiles, rango intercuartílico y percentiles.

Es el punto donde más difieren las herramientas estadísticas, y por eso la
prueba central de este módulo no comprueba que un cuartil valga lo esperado,
sino que **los dos métodos den valores distintos**: con el conjunto del Anexo B,
Q₃ vale 83.5 con el tipo 7 y 84.5 con el tipo 6. Una implementación que
devolviera lo mismo con ambos convenios estaría mal aunque acertara el valor por
defecto.

La comparación contra NumPy sobre 500 conjuntos generados con semilla fija es
red de seguridad, no implementación: la interpolación se escribe a mano porque
el panel de explicación tiene que mostrar la posición h y los dos valores entre
los que interpola (RF-EXP-04).
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pytest

from core.models import (
    CalcOptions,
    DomainError,
    QuantileInterpolation,
    QuantileType,
    Scale,
    Variable,
)
from core.position import (
    MEASURES,
    compute,
    iqr,
    maximum,
    minimum,
    percentile,
    quantile,
    quantile_value,
    quartile,
)

PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip

ORDENADOS = tuple(sorted(PUNTAJES))

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)


@pytest.fixture
def puntaje() -> Variable:
    return Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)


def valor(resultado: object) -> float:
    assert isinstance(resultado, float)
    return round(resultado, 6)


# ─────────────────── Tabla 36: cuartiles en los dos convenios ───────────────────


def test_minimo(puntaje: Variable) -> None:
    assert minimum(puntaje).value == 32.0


def test_maximo(puntaje: Variable) -> None:
    assert maximum(puntaje).value == 95.0


@pytest.mark.parametrize(
    ("k", "esperado"),
    [(1, 68.000000), (2, 73.500000), (3, 83.500000)],
)
def test_cuartiles_con_el_tipo_7(puntaje: Variable, k: int, esperado: float) -> None:
    assert valor(quartile(puntaje, k, TIPO_7).value) == esperado


@pytest.mark.parametrize(
    ("k", "esperado"),
    [(1, 68.000000), (2, 73.500000), (3, 84.500000)],
)
def test_cuartiles_con_el_tipo_6(puntaje: Variable, k: int, esperado: float) -> None:
    assert valor(quartile(puntaje, k, TIPO_6).value) == esperado


def test_rango_intercuartilico_en_los_dos_convenios(puntaje: Variable) -> None:
    assert valor(iqr(puntaje, TIPO_7).value) == 15.500000
    assert valor(iqr(puntaje, TIPO_6).value) == 16.500000


def test_los_dos_metodos_no_dan_el_mismo_tercer_cuartil(puntaje: Variable) -> None:
    """La prueba que da sentido al convenio.

    Si esta falla, o bien el tipo 6 no está implementado, o bien las opciones no
    llegan hasta el cálculo. En cualquiera de los dos casos la promesa de
    determinismo declarado del apartado 4.2.4 queda sin cumplir.
    """
    assert quartile(puntaje, 3, TIPO_7).value != quartile(puntaje, 3, TIPO_6).value


def test_el_segundo_cuartil_coincide_en_ambos_metodos(puntaje: Variable) -> None:
    """La mediana no depende del convenio: es el único cuantil en que coinciden."""
    assert quartile(puntaje, 2, TIPO_7).value == quartile(puntaje, 2, TIPO_6).value


def test_el_segundo_cuartil_coincide_con_la_mediana(puntaje: Variable) -> None:
    """Dos módulos distintos calculan lo mismo; tienen que estar de acuerdo."""
    from core.descriptive import median

    assert quartile(puntaje, 2, TIPO_7).value == median(puntaje).value


# ─────────────────── la interpolación, paso a paso ───────────────────


def test_la_explicacion_muestra_la_posicion_y_los_valores_interpolados(
    puntaje: Variable,
) -> None:
    """RF-EXP-04: sin esto no se puede reproducir el 83.5 a mano."""
    sustitucion = quartile(puntaje, 3, TIPO_7).explanation.substitution
    for fragmento in ("18.25", "18", "0.25", "83", "85", "83.5"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_la_explicacion_del_tipo_6_muestra_su_propia_posicion(puntaje: Variable) -> None:
    """h = (n + 1)p = 25 × 0.75 = 18.75, distinta de la del tipo 7."""
    sustitucion = quartile(puntaje, 3, TIPO_6).explanation.substitution
    assert "18.75" in sustitucion
    assert "84.5" in sustitucion


def test_la_explicacion_declara_el_metodo_y_la_alternativa(puntaje: Variable) -> None:
    """RF-EXP-05: qué habría salido con el otro tipo de cuantil."""
    resultado = quartile(puntaje, 3, TIPO_7)
    assert "tipo 7" in resultado.explanation.convention
    assert "84.5" in (resultado.explanation.alternative or "")


def test_la_formula_cambia_con_el_metodo(puntaje: Variable) -> None:
    """El tipo 7 usa (n − 1)p + 1 y el tipo 6 usa (n + 1)p."""
    assert "n - 1" in quartile(puntaje, 3, TIPO_7).explanation.formula_latex
    assert "n + 1" in quartile(puntaje, 3, TIPO_6).explanation.formula_latex


def test_la_posicion_y_los_valores_interpolados_viajan_como_datos(puntaje: Variable) -> None:
    """E-22: el panel los muestra aparte (RF-EXP-04) sin leerlos del texto de la sustitución.

    Son los del cálculo: 83.5 con el tipo 7 y 84.5 con el tipo 6, entre x₍18₎ = 83 y x₍19₎ = 85.
    """
    assert quartile(puntaje, 3, TIPO_7).explanation.quantile_step == QuantileInterpolation(
        order=0.75,
        formula_position=18.25,
        position=18.25,
        lower_rank=18,
        lower_value=83.0,
        upper_rank=19,
        upper_value=85.0,
        fraction=0.25,
    )
    assert quartile(puntaje, 3, TIPO_6).explanation.quantile_step == QuantileInterpolation(
        order=0.75,
        formula_position=18.75,
        position=18.75,
        lower_rank=18,
        lower_value=83.0,
        upper_rank=19,
        upper_value=85.0,
        fraction=0.75,
    )


@pytest.mark.parametrize("opciones", [TIPO_7, TIPO_6], ids=["tipo_7", "tipo_6"])
@pytest.mark.parametrize("p", [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
def test_con_esos_datos_se_reproduce_el_cuantil(
    puntaje: Variable, opciones: CalcOptions, p: float
) -> None:
    """La comprobación de sentido del E-22: lo que muestra el panel basta para llegar al valor."""
    resultado = quantile(puntaje, p, opciones)
    paso = resultado.explanation.quantile_step
    assert isinstance(paso, QuantileInterpolation)
    assert (paso.lower_value, paso.upper_value) == (
        ORDENADOS[paso.lower_rank - 1],
        ORDENADOS[paso.upper_rank - 1],
    )
    assert paso.lower_value + paso.fraction * (paso.upper_value - paso.lower_value) == (
        resultado.value
    )
    assert paso.order == p


def test_una_posicion_exacta_no_interpola_con_ningun_otro_valor(puntaje: Variable) -> None:
    """p = 1 con el tipo 7: h = 24, la última observación, sola."""
    paso = quantile(puntaje, 1.0, TIPO_7).explanation.quantile_step
    assert paso == QuantileInterpolation(
        order=1.0,
        formula_position=24.0,
        position=24.0,
        lower_rank=24,
        lower_value=95.0,
        upper_rank=24,
        upper_value=95.0,
        fraction=0.0,
    )


def test_una_posicion_fuera_de_rango_se_recorta_y_lo_dicen_sus_datos() -> None:
    """Tipo 6 con n = 2 y p = 0.25: la fórmula da h = 0.75, que se recorta a la primera."""
    variable = Variable(name="X", scale=Scale.METRIC, values=(10.0, 20.0))
    paso = quantile(variable, 0.25, TIPO_6).explanation.quantile_step
    assert paso == QuantileInterpolation(
        order=0.25,
        formula_position=0.75,
        position=1.0,
        lower_rank=1,
        lower_value=10.0,
        upper_rank=1,
        upper_value=10.0,
        fraction=0.0,
    )


@pytest.mark.parametrize("clave", ["minimo", "maximo", "ric"])
def test_las_demas_medidas_de_posicion_no_llevan_esos_datos(puntaje: Variable, clave: str) -> None:
    """RF-EXP-04 los pide en la mediana, los cuartiles y los percentiles."""
    assert compute(clave, puntaje, TIPO_7).explanation.quantile_step is None


def test_sin_valores_validos_no_hay_posicion_que_mostrar() -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    assert quartile(vacia, 3, TIPO_7).explanation.quantile_step is None


# ─────────────────── red de seguridad: contraste con NumPy ───────────────────


@pytest.mark.parametrize(
    ("tipo", "metodo_numpy"),
    [(QuantileType.TYPE_7, "linear"), (QuantileType.TYPE_6, "weibull")],
)
def test_coincide_con_numpy_en_quinientos_conjuntos(
    tipo: QuantileType, metodo_numpy: Literal["linear", "weibull"]
) -> None:
    """Contraste contra una implementación consolidada, con semilla fija.

    Es red de seguridad, no la implementación: la interpolación se escribe a
    mano para poder explicarla. Si esta prueba falla, la que está mal es la
    nuestra.
    """
    generador = np.random.default_rng(20260912)
    opciones = CalcOptions(quantile_type=tipo)
    probabilidades = (0.0, 0.05, 0.25, 0.5, 0.75, 0.9, 1.0)

    for _ in range(500):
        n = int(generador.integers(1, 200))
        datos = np.round(generador.normal(loc=50, scale=15, size=n), 4)
        # Con repeticiones a propósito: los empates son donde fallan los métodos.
        if n > 5 and generador.random() < 0.5:
            datos[: n // 3] = datos[0]
        variable = Variable(name="X", scale=Scale.METRIC, values=tuple(float(v) for v in datos))
        for p in probabilidades:
            nuestro = quantile(variable, p, opciones)
            referencia = float(np.quantile(datos, p, method=metodo_numpy))
            assert nuestro.value == pytest.approx(referencia, rel=1e-12, abs=1e-12), (
                f"n={n}, p={p}, tipo={int(tipo)}"
            )


# ─────────────────── invariantes ───────────────────


@pytest.mark.parametrize("opciones", [TIPO_7, TIPO_6], ids=["tipo7", "tipo6"])
def test_invariante_de_ordenacion(puntaje: Variable, opciones: CalcOptions) -> None:
    """INV-1: mínimo ≤ Q1 ≤ mediana ≤ Q3 ≤ máximo."""
    valores = [
        minimum(puntaje).value,
        quartile(puntaje, 1, opciones).value,
        quartile(puntaje, 2, opciones).value,
        quartile(puntaje, 3, opciones).value,
        maximum(puntaje).value,
    ]
    assert all(isinstance(v, float) for v in valores)
    assert valores == sorted(valores)  # type: ignore[type-var]


@pytest.mark.parametrize("opciones", [TIPO_7, TIPO_6], ids=["tipo7", "tipo6"])
def test_invariante_del_rango_intercuartilico(puntaje: Variable, opciones: CalcOptions) -> None:
    """INV-2: el RIC es exactamente Q3 − Q1, calculado con el mismo método."""
    q1 = quartile(puntaje, 1, opciones).value
    q3 = quartile(puntaje, 3, opciones).value
    assert isinstance(q1, float)
    assert isinstance(q3, float)
    assert iqr(puntaje, opciones).value == pytest.approx(q3 - q1, rel=1e-15)


def test_el_orden_de_entrada_no_altera_los_cuantiles(puntaje: Variable) -> None:
    """INV-8."""
    revuelto = Variable(name="X", scale=Scale.METRIC, values=tuple(reversed(PUNTAJES)))
    for k in (1, 2, 3):
        assert quartile(revuelto, k, TIPO_7).value == quartile(puntaje, k, TIPO_7).value


def test_los_cuantiles_extremos_son_el_minimo_y_el_maximo(puntaje: Variable) -> None:
    for opciones in (TIPO_7, TIPO_6):
        assert quantile(puntaje, 0.0, opciones).value == 32.0
        assert quantile(puntaje, 1.0, opciones).value == 95.0


# ─────────────────── percentiles ───────────────────


@pytest.mark.parametrize("opciones", [TIPO_7, TIPO_6], ids=["tipo_7", "tipo_6"])
@pytest.mark.parametrize("p", [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
def test_el_valor_del_cuantil_sin_explicacion_es_el_del_cuantil_explicado(
    puntaje: Variable, opciones: CalcOptions, p: float
) -> None:
    """La regla de Freedman-Diaconis pide el número sin explicación (Anexo A.4): el mismo."""
    assert (
        quantile_value(ORDENADOS, p, opciones.quantile_type) == quantile(puntaje, p, opciones).value
    )


def test_el_valor_del_cuantil_sin_valores_o_fuera_de_rango_se_rechaza() -> None:
    with pytest.raises(DomainError, match="al menos un valor"):
        quantile_value((), 0.5, QuantileType.TYPE_7)
    with pytest.raises(DomainError, match="entre 0 y 1"):
        quantile_value(ORDENADOS, 1.5, QuantileType.TYPE_6)


def test_el_percentil_es_el_cuantil_de_orden_p_partido_por_cien(puntaje: Variable) -> None:
    assert percentile(puntaje, 75, TIPO_7).value == quantile(puntaje, 0.75, TIPO_7).value


def test_el_percentil_cincuenta_es_la_mediana(puntaje: Variable) -> None:
    assert percentile(puntaje, 50, TIPO_7).value == quartile(puntaje, 2, TIPO_7).value


@pytest.mark.parametrize("p", [-1, 101, 150])
def test_un_percentil_fuera_de_rango_se_rechaza(puntaje: Variable, p: float) -> None:
    with pytest.raises(DomainError, match="entre 0 y 100"):
        percentile(puntaje, p, TIPO_7)


@pytest.mark.parametrize("p", [-0.1, 1.1])
def test_un_cuantil_fuera_de_rango_se_rechaza(puntaje: Variable, p: float) -> None:
    with pytest.raises(DomainError, match="entre 0 y 1"):
        quantile(puntaje, p, TIPO_7)


@pytest.mark.parametrize("k", [0, 4])
def test_un_cuartil_que_no_es_1_2_o_3_se_rechaza(puntaje: Variable, k: int) -> None:
    with pytest.raises(DomainError, match="1, 2 o 3"):
        quartile(puntaje, k, TIPO_7)


# ─────────────────── casos límite ───────────────────


def test_con_una_sola_observacion_todo_vale_ese_valor() -> None:
    unica = Variable(name="X", scale=Scale.METRIC, values=(5.0,))
    assert minimum(unica).value == 5.0
    assert maximum(unica).value == 5.0
    for opciones in (TIPO_7, TIPO_6):
        for k in (1, 2, 3):
            assert quartile(unica, k, opciones).value == 5.0
        assert iqr(unica, opciones).value == 0.0


def test_con_dos_observaciones_el_tipo_6_no_se_sale_del_rango() -> None:
    """Con n = 2 y p = 0.25, h = 0.75 queda por debajo de la primera posición.

    El método tipo 6 puede dar una posición fuera de [1, n]; hay que recortarla
    al extremo, como hace NumPy con ``method='weibull'``.
    """
    par = Variable(name="X", scale=Scale.METRIC, values=(10.0, 20.0))
    assert quartile(par, 1, TIPO_6).value == 10.0
    assert quartile(par, 3, TIPO_6).value == 20.0
    assert np.quantile([10.0, 20.0], 0.25, method="weibull") == 10.0


@pytest.mark.parametrize("medida", [minimum, maximum], ids=["minimum", "maximum"])
def test_sin_valores_validos_no_es_calculable(medida: object) -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    resultado = medida(vacia)  # type: ignore[operator]
    assert resultado.value is None
    assert resultado.not_computable_reason


def test_los_cuartiles_sin_valores_validos_no_son_calculables() -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None,))
    for opciones in (TIPO_7, TIPO_6):
        assert quartile(vacia, 1, opciones).value is None
        assert iqr(vacia, opciones).not_computable_reason


def test_una_variable_nominal_se_rechaza() -> None:
    facultad = Variable(name="Facultad", scale=Scale.NOMINAL, values=("A", "B"))
    with pytest.raises(DomainError):
        minimum(facultad)


# ─────────────────── registro ───────────────────


def test_el_registro_cubre_las_medidas_de_posicion() -> None:
    assert set(MEASURES) == {"minimo", "maximo", "q1", "q2", "q3", "ric"}


def test_se_puede_calcular_por_clave(puntaje: Variable) -> None:
    assert compute("q3", puntaje, TIPO_7).value == 83.5
    assert compute("q3", puntaje, TIPO_6).value == 84.5


def test_una_clave_desconocida_enumera_las_disponibles(puntaje: Variable) -> None:
    with pytest.raises(DomainError, match="q1"):
        compute("cuartil_primero", puntaje, TIPO_7)


def test_toda_medida_de_posicion_lleva_explicacion_completa(puntaje: Variable) -> None:
    for clave in MEASURES:
        explicacion = compute(clave, puntaje, TIPO_7).explanation
        assert explicacion.definition.strip()
        assert explicacion.formula_latex.strip()
        assert explicacion.convention.strip()
        assert explicacion.substitution.strip()
        assert explicacion.reference.strip()
