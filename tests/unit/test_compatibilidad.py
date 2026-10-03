"""Matriz de compatibilidad de las Tablas 16 y 18 (E-14, RF-CAL-03, RF-GRA-02).

``core.compatibility`` es la única fuente que decide qué medidas y qué gráficos admite
cada escala. Las dos primeras secciones comprueban esa matriz contra la ERS, y para eso
transcriben las Tablas 16 y 18 tal como están escritas en el documento: son el oráculo
de la prueba, como los valores esperados del Anexo B, y nada más las consulta. El resto
de estas pruebas, y todas las demás del proyecto, preguntan a ``core.compatibility``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from core.compatibility import (
    MEASURE_RULES,
    NORMALITY_RULES,
    PIE_CATEGORY_LIMIT,
    Admission,
    Rejection,
    RejectionKind,
    Remedy,
    admitted_charts,
    admitted_measures,
    chart_admission,
    chart_warning,
    check_chart,
    check_measure,
    check_normality,
    check_order_variable,
    measure_scales,
    pie_warning,
    require_measure_scale,
)
from core.models import ChartType, DomainError, LineOrder, Scale, Variable

PUNTAJE = Variable(
    name="Puntaje",
    scale=Scale.METRIC,
    values=(62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip
FACULTAD = Variable(
    name="Facultad",
    scale=Scale.NOMINAL,
    values=("Administración", "Filosofía", "Ciencia y Tecnología", "Diseño", "Medicina"),
)
ORDEN = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
SATISFACCION = Variable(
    name="Satisfacción",
    scale=Scale.ORDINAL,
    values=("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja"),
    categories=ORDEN,
)
ESTUDIANTE = Variable(
    name="Estudiante",
    scale=Scale.NOMINAL,
    values=tuple(f"Estudiante {i:02d}" for i in range(1, 25)),
    identifier=True,
)
POR_ESCALA = {Scale.METRIC: PUNTAJE, Scale.ORDINAL: SATISFACCION, Scale.NOMINAL: FACULTAD}


# ─────────────────────────────── Tabla 16 ───────────────────────────────

# Columnas «Clave» y «Escalas admitidas», en el orden del documento. Desde el motor 1.1.0 están
# todas, también la asimetría y la curtosis, de prioridad C.
TABLA_16 = """
n            | Métrica, ordinal, nominal
n_omitido    | Métrica, ordinal, nominal
suma         | Métrica
media        | Métrica
mediana      | Métrica, ordinal
moda         | Métrica, ordinal, nominal
varianza     | Métrica
desv_tipica  | Métrica
minimo       | Métrica, ordinal
maximo       | Métrica, ordinal
rango        | Métrica
q1           | Métrica, ordinal
q2           | Métrica, ordinal
q3           | Métrica, ordinal
ric          | Métrica
percentil    | Métrica, ordinal
cv           | Métrica
error_tipico | Métrica
asimetria    | Métrica
curtosis     | Métrica
"""

_ESCALAS = {"métrica": Scale.METRIC, "ordinal": Scale.ORDINAL, "nominal": Scale.NOMINAL}


def _tabla_16() -> list[tuple[str, set[Scale]]]:
    filas = []
    for linea in TABLA_16.strip().splitlines():
        clave, escalas = (parte.strip() for parte in linea.split("|"))
        filas.append((clave, {_ESCALAS[e.strip().lower()] for e in escalas.split(",")}))
    return filas


@pytest.mark.parametrize(("clave", "escalas"), _tabla_16(), ids=[c for c, _ in _tabla_16()])
def test_las_escalas_de_cada_medida_son_las_de_la_tabla_16(clave: str, escalas: set[Scale]) -> None:
    assert set(measure_scales(clave)) == escalas


def test_la_tabla_de_frecuencias_admite_cualquier_escala() -> None:
    """RF-FRE-01: «de cualquier variable». Se pide en un análisis como una medida más."""
    assert set(measure_scales("tabla_frecuencias")) == set(Scale)


def test_el_diagrama_de_caja_de_un_analisis_admite_las_escalas_que_admite_su_grafico() -> None:
    """Se pide en un análisis como una medida, pero lo decide la fila de la caja de la Tabla 18."""
    del_grafico = {
        s for s in Scale if chart_admission(ChartType.BOX, s) is not Admission.NOT_ADMITTED
    }
    assert set(measure_scales("diagrama_caja")) == del_grafico == {Scale.METRIC, Scale.ORDINAL}


@pytest.mark.parametrize("escala", list(Scale))
def test_cada_escala_admite_las_medidas_de_la_tabla_16_en_su_orden(escala: Scale) -> None:
    de_la_tabla = [clave for clave, escalas in _tabla_16() if escala in escalas]
    elementos = [e for e in ("tabla_frecuencias", "diagrama_caja") if escala in measure_scales(e)]
    assert admitted_measures(escala) == (*de_la_tabla, *elementos)


def test_una_nominal_solo_admite_recuentos_moda_y_tabla_de_frecuencias() -> None:
    assert admitted_measures(Scale.NOMINAL) == ("n", "n_omitido", "moda", "tabla_frecuencias")


@pytest.mark.parametrize("clave", ["promedio", "coeficiente_gini", "cuantil"])
def test_una_medida_que_el_motor_no_implementa_no_esta_en_la_matriz(clave: str) -> None:
    """«cuantil» está en el catálogo, pero no se pide en un análisis: se pide el percentil."""
    with pytest.raises(DomainError, match=clave):
        measure_scales(clave)


@pytest.mark.parametrize("clave", ["asimetria", "curtosis"])
def test_la_asimetria_y_la_curtosis_de_una_ordinal_se_rechazan_porque_miden_distancias(
    clave: str,
) -> None:
    """Tabla 16: solo escala métrica. Anexo A.7: los momentos son potencias de desviaciones."""
    for variable in (SATISFACCION, FACULTAD):
        rechazo = check_measure(clave, variable)
        assert rechazo is not None
        assert rechazo.admitted_scales == (Scale.METRIC,)
        assert "distancia" in rechazo.reason


# ─────────────────────────────── Tabla 18 ───────────────────────────────

# Columnas «Gráfico», «Métrica», «Ordinal» y «Nominal», tal como las escribe la ERS.
TABLA_18 = """
histogram | Histograma        | Sí            | No        | No
bar       | Gráfico de barras | Solo agrupada | Sí        | Sí
box       | Diagrama de caja  | Sí            | Con aviso | No
line      | Gráfico de líneas | Sí            | Sí        | No
pie       | Gráfico de pastel | Solo agrupada | Sí        | Sí
"""

_CELDAS = {
    "Sí": Admission.ADMITTED,
    "Solo agrupada": Admission.GROUPED_ONLY,
    "Con aviso": Admission.WITH_WARNING,
    "No": Admission.NOT_ADMITTED,
}


def _tabla_18() -> list[tuple[ChartType, Scale, Admission]]:
    celdas = []
    for linea in TABLA_18.strip().splitlines():
        tipo, _, *por_escala = (parte.strip() for parte in linea.split("|"))
        for escala, celda in zip(
            (Scale.METRIC, Scale.ORDINAL, Scale.NOMINAL), por_escala, strict=True
        ):
            celdas.append((ChartType(tipo), escala, _CELDAS[celda]))
    return celdas


@pytest.mark.parametrize(
    ("grafico", "escala", "admision"),
    _tabla_18(),
    ids=[f"{g.value}-{e.value}" for g, e, _ in _tabla_18()],
)
def test_la_admision_de_cada_grafico_es_la_de_la_tabla_18(
    grafico: ChartType, escala: Scale, admision: Admission
) -> None:
    assert chart_admission(grafico, escala) is admision


def test_cada_escala_admite_los_graficos_de_la_tabla_18_con_su_condicion() -> None:
    si, agrupada, aviso = Admission.ADMITTED, Admission.GROUPED_ONLY, Admission.WITH_WARNING
    assert admitted_charts(Scale.METRIC) == (
        (ChartType.HISTOGRAM, si),
        (ChartType.BAR, agrupada),
        (ChartType.BOX, si),
        (ChartType.LINE, si),
        (ChartType.PIE, agrupada),
    )
    assert admitted_charts(Scale.ORDINAL) == (
        (ChartType.BAR, si),
        (ChartType.BOX, aviso),
        (ChartType.LINE, si),
        (ChartType.PIE, si),
    )
    assert admitted_charts(Scale.NOMINAL) == ((ChartType.BAR, si), (ChartType.PIE, si))


def test_solo_la_caja_de_una_ordinal_lleva_el_aviso_de_la_tabla_18() -> None:
    aviso = chart_warning(ChartType.BOX, Scale.ORDINAL)
    assert aviso is not None and "no tiene vallados ni valores atípicos" in aviso
    otros = [
        chart_warning(g, e)
        for g in ChartType
        for e in Scale
        if (g, e) != (ChartType.BOX, Scale.ORDINAL)
    ]
    assert set(otros) == {None}


# ─────────────────────────────── rechazos de medidas ───────────────────────────────


def test_la_media_de_facultad_se_rechaza_explicando_por_que() -> None:
    """Tabla 41: «La media exige escala métrica; Facultad es nominal (RF-CAL-03)»."""
    rechazo = check_measure("media", FACULTAD)
    assert rechazo is not None
    assert (rechazo.kind, rechazo.subject, rechazo.label) == (
        RejectionKind.MEASURE_NOT_ADMITTED,
        "media",
        "Media aritmética",
    )
    assert rechazo.admitted_scales == (Scale.METRIC,)
    assert rechazo.reason.startswith(
        "La media aritmética exige escala métrica, y «Facultad» es nominal: "
    )
    assert rechazo.remedy is None


@pytest.mark.parametrize("clave", ["media", "rango", "ric"])
def test_media_rango_y_ric_de_satisfaccion_se_rechazan_porque_operan_con_categorias(
    clave: str,
) -> None:
    """Tabla 41, Anexo B.8: exigen operar aritméticamente con categorías."""
    rechazo = check_measure(clave, SATISFACCION)
    assert rechazo is not None
    assert "«Satisfacción» es ordinal" in rechazo.reason
    assert rechazo.admitted_scales == (Scale.METRIC,)


def test_el_rango_intercuartilico_de_una_ordinal_explica_que_exigiria_restar_categorias() -> None:
    rechazo = check_measure("ric", SATISFACCION)
    assert rechazo is not None and "restar categorías" in rechazo.reason


def test_una_medida_de_orden_sobre_una_nominal_ofrece_declararla_ordinal() -> None:
    rechazo = check_measure("mediana", FACULTAD)
    assert rechazo is not None
    assert rechazo.admitted_scales == (Scale.METRIC, Scale.ORDINAL)
    assert rechazo.reason.startswith(
        "La mediana exige escala métrica u ordinal, y «Facultad» es nominal: "
    )
    assert rechazo.remedy is Remedy.DECLARE_ORDINAL
    assert rechazo.reason.endswith("declárela ordinal.")


@pytest.mark.parametrize("escala", list(Scale))
def test_lo_que_una_escala_admite_nunca_se_rechaza(escala: Scale) -> None:
    variable = POR_ESCALA[escala]
    assert [check_measure(clave, variable) for clave in admitted_measures(escala)] == [None] * len(
        admitted_measures(escala)
    )


def test_una_variable_marcada_como_identificador_queda_fuera_del_analisis() -> None:
    """RF-TIP-02: se excluye del análisis salvo indicación contraria."""
    for rechazo in (check_measure("n", ESTUDIANTE), check_chart(ChartType.BAR, ESTUDIANTE)):
        assert rechazo is not None
        assert rechazo.kind is RejectionKind.IDENTIFIER_EXCLUDED
        assert rechazo.remedy is Remedy.UNMARK_IDENTIFIER
        assert "«Estudiante» está marcada como identificador" in rechazo.reason


def test_un_identificador_solo_puede_ser_nominal() -> None:
    with pytest.raises(DomainError, match="identificador"):
        Variable(name="Código", scale=Scale.METRIC, values=(1, 2), identifier=True)


def test_la_comprobacion_de_escala_de_las_funciones_de_calculo_da_el_mismo_motivo() -> None:
    """Las funciones del núcleo no llevan su propia copia de la tabla: preguntan aquí."""
    rechazo = check_measure("media", FACULTAD)
    assert rechazo is not None
    with pytest.raises(DomainError) as error:
        require_measure_scale("media", FACULTAD)
    assert str(error.value) == rechazo.reason
    require_measure_scale("moda", FACULTAD)
    require_measure_scale("moda", ESTUDIANTE)  # la exclusión del identificador es cosa del análisis


# ─────────────────────────────── rechazos de gráficos ───────────────────────────────


@pytest.mark.parametrize(
    ("grafico", "escalas"),
    [(ChartType.HISTOGRAM, (Scale.METRIC,)), (ChartType.BOX, (Scale.METRIC, Scale.ORDINAL))],
)
def test_el_histograma_y_la_caja_de_facultad_se_rechazan(
    grafico: ChartType, escalas: tuple[Scale, ...]
) -> None:
    """Tabla 41."""
    rechazo = check_chart(grafico, FACULTAD)
    assert rechazo is not None
    assert (rechazo.kind, rechazo.subject, rechazo.admitted_scales) == (
        RejectionKind.CHART_NOT_ADMITTED,
        grafico.value,
        escalas,
    )
    assert "«Facultad» es nominal" in rechazo.reason


@pytest.mark.parametrize("grafico", [ChartType.PIE, ChartType.BAR])
def test_barras_y_pastel_de_puntaje_sin_agrupar_se_rechazan_ofreciendo_agrupar(
    grafico: ChartType,
) -> None:
    """Tabla 41: «Rechazo, con oferta de agrupar previamente en intervalos»."""
    rechazo = check_chart(grafico, PUNTAJE)
    assert rechazo is not None
    assert (rechazo.kind, rechazo.remedy) == (
        RejectionKind.GROUPING_REQUIRED,
        Remedy.GROUP_INTO_INTERVALS,
    )
    assert "intervalos" in rechazo.reason
    assert check_chart(grafico, PUNTAJE, grouped=True) is None


def test_agrupar_en_intervalos_no_cambia_nada_en_una_variable_categorica() -> None:
    assert check_chart(ChartType.PIE, FACULTAD, grouped=True) is None


def test_la_caja_de_una_ordinal_se_admite_con_su_aviso() -> None:
    assert check_chart(ChartType.BOX, SATISFACCION) is None


def test_el_grafico_de_lineas_sin_criterio_de_orden_pide_el_criterio() -> None:
    """Tabla 41 y CU-06, 3a: se solicita el criterio antes de generar el gráfico."""
    rechazo = check_chart(ChartType.LINE, PUNTAJE)
    assert rechazo is not None
    assert (rechazo.kind, rechazo.remedy) == (
        RejectionKind.LINE_ORDER_REQUIRED,
        Remedy.CHOOSE_LINE_ORDER,
    )
    assert check_chart(ChartType.LINE, PUNTAJE, line_order=LineOrder.ROW_INDEX) is None


def test_la_escala_se_comprueba_antes_que_el_criterio_de_orden() -> None:
    rechazo = check_chart(ChartType.LINE, FACULTAD)
    assert rechazo is not None and rechazo.kind is RejectionKind.CHART_NOT_ADMITTED


def test_el_orden_declarado_de_categorias_solo_ordena_el_eje_de_una_ordinal() -> None:
    rechazo = check_chart(ChartType.LINE, PUNTAJE, line_order=LineOrder.CATEGORY_ORDER)
    assert rechazo is not None and rechazo.kind is RejectionKind.LINE_ORDER_NOT_APPLICABLE
    assert "«Puntaje» es métrica" in rechazo.reason
    assert check_chart(ChartType.LINE, SATISFACCION, line_order=LineOrder.CATEGORY_ORDER) is None


def test_una_variable_nominal_no_puede_ordenar_el_eje_de_un_grafico_de_lineas() -> None:
    """Tabla 18: «Exige un orden con significado». Las categorías nominales no lo tienen."""
    rechazo = check_order_variable(FACULTAD)
    assert rechazo is not None
    assert (rechazo.kind, rechazo.subject, rechazo.remedy, rechazo.admitted_scales) == (
        RejectionKind.ORDER_VARIABLE_WITHOUT_ORDER,
        ChartType.LINE.value,
        Remedy.CHOOSE_LINE_ORDER,
        (Scale.METRIC, Scale.ORDINAL),
    )
    assert rechazo.reason.startswith("«Facultad» es nominal: sus categorías no tienen orden")
    assert check_order_variable(PUNTAJE) is None
    assert check_order_variable(SATISFACCION) is None


def test_el_pastel_de_mas_de_ocho_categorias_advierte_y_ofrece_agrupar() -> None:
    """Tabla 18: «Advertencia si hay más de 8 categorías, con opción de agrupar el resto»."""
    assert PIE_CATEGORY_LIMIT == 8
    assert pie_warning(8) is None
    aviso = pie_warning(9)
    assert aviso is not None
    assert "9 sectores" in aviso and "«Otros»" in aviso and aviso.endswith(".")


def _todos_los_rechazos() -> list[Rejection]:
    rechazos = [
        *(
            check_measure(clave, v)
            for clave in ("media", "mediana", "ric", "diagrama_caja")
            for v in (FACULTAD, SATISFACCION)
        ),
        *(
            check_chart(g, v)
            for g in ChartType
            for v in (PUNTAJE, SATISFACCION, FACULTAD, ESTUDIANTE)
        ),
        check_chart(ChartType.LINE, PUNTAJE, line_order=LineOrder.CATEGORY_ORDER),
        check_order_variable(FACULTAD),
    ]
    return [r for r in rechazos if r is not None]


def test_ningun_motivo_deja_ver_el_codigo() -> None:
    """Los motivos son para el usuario: sin comillas de Python ni nombres de enumerados."""
    rechazos = _todos_los_rechazos()
    assert len(rechazos) >= 12
    for rechazo in rechazos:
        assert "'" not in rechazo.reason and "Scale." not in rechazo.reason, rechazo.reason
        assert rechazo.reason.endswith("."), rechazo.reason
        assert rechazo.label and rechazo.variable_name in rechazo.reason


# ─────────────────────────────── Tabla 16: pruebas de normalidad (ERS v1.8) ───────────────────────────────

# Las tres filas que la ERS v1.8 añade a la Tabla 16, transcritas: solo la escala métrica.
TABLA_16_NORMALIDAD = {
    "anderson_darling": (Scale.METRIC,),
    "kolmogorov_smirnov": (Scale.METRIC,),
    "shapiro_wilk": (Scale.METRIC,),
}


def test_las_pruebas_de_normalidad_solo_admiten_la_escala_metrica() -> None:
    """Comparan los datos con una distribución normal, que es la de una variable métrica."""
    assert {clave: regla.scales for clave, regla in NORMALITY_RULES.items()} == TABLA_16_NORMALIDAD
    for clave in NORMALITY_RULES:
        assert check_normality(clave, PUNTAJE) is None
        for variable in (SATISFACCION, FACULTAD, ESTUDIANTE):
            rechazo = check_normality(clave, variable)
            assert rechazo is not None
            assert rechazo.kind is RejectionKind.MEASURE_NOT_ADMITTED
            assert rechazo.admitted_scales == (Scale.METRIC,)
            assert "distribución normal" in rechazo.reason


def test_ninguna_prueba_de_normalidad_se_pide_como_una_medida_descriptiva() -> None:
    """Tienen su propio tipo de cálculo y su propio resultado: un análisis no las puede pedir."""
    assert not set(NORMALITY_RULES) & set(MEASURE_RULES)
    with pytest.raises(DomainError):
        check_measure("shapiro_wilk", PUNTAJE)
    with pytest.raises(DomainError):
        check_normality("jarque_bera", PUNTAJE)
