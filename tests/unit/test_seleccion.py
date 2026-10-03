"""Selector de variables de la zona D: qué se ofrece y por qué no lo demás (E-19, PR-3).

RF-IUS-04, RF-CAL-02, RF-CAL-03, RF-GRA-02 y el caso de uso CU-04. Lo que se comprueba aquí es
el servicio puro (``app.services.selection``), sin base de datos ni pantalla:

- las variables se presentan agrupadas por escala, con sus recuentos (RF-TIP-07), y un
  identificador aparece aparte, con el motivo por el que queda fuera del análisis;
- se ofrecen solo las medidas y los gráficos que admiten todas las variables elegidas: lo que
  una sola no admite no se ofrece como opción activa (PR-3);
- lo que no se ofrece se puede consultar, y la consulta da el motivo que escribe la matriz de
  compatibilidad del núcleo, la fuente única (E-14): nada se decide aquí por segunda vez;
- lo elegido que deja de admitirse, porque la escala ha cambiado, se retira diciendo por qué.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from app.resources import anexo_b, text
from app.schemas.sampling import SampleSizeRequest
from app.services.sampling_form import SamplingEntry
from app.services.selection import (
    Module,
    SelectionError,
    SelectionRequest,
    SelectionView,
    build_selection,
    chart_reasons,
    measure_groups,
    measure_reasons,
    normality_reasons,
    parse_percentiles,
)
from core.catalog import measure_info
from core.compatibility import (
    MEASURE_RULES,
    admitted_measures,
    chart_warning,
    check_chart,
    check_measure,
)
from core.models import ChartType, LineOrder, Scale
from core.normality import NORMALITY_TESTS, recommendation_ranges
from core.scales import TypedVariable, Typing, type_variable

ETIQUETAS = {clave: measure_info(clave).label for clave in MEASURE_RULES}


def _conjunto() -> list[TypedVariable]:
    nombres = [f"Estudiante {i}" for i in range(24)]
    return [
        type_variable("Puntaje", anexo_b.B1_PUNTAJE),
        type_variable("Facultad", anexo_b.B1_FACULTAD),
        type_variable(
            "Satisfacción",
            anexo_b.B8_SATISFACCION + (None,) * 11,
            Typing(scale=Scale.ORDINAL, categories=anexo_b.B8_SATISFACCION_ORDER),
        ),
        type_variable("Nombre", nombres),
    ]


def _variable(conjunto: list[TypedVariable], nombre: str) -> TypedVariable:
    (variable,) = [v for v in conjunto if v.variable.name == nombre]
    return variable


def _seleccion(
    modulo: Module = "descriptivos",
    variables: tuple[str, ...] = (),
    medidas: tuple[str, ...] = (),
    percentiles: str = "",
    graficos: tuple[str, ...] = (),
    *,
    agrupar: bool = False,
    orden: str | None = None,
    variable_orden: str | None = None,
) -> SelectionView:
    return build_selection(
        _conjunto(),
        modulo,
        SelectionRequest(
            variables=variables,
            measures=medidas,
            percentiles=percentiles,
            charts=graficos,
            grouped=agrupar,
            line_order=orden,
            order_variable=variable_orden,
        ),
        ETIQUETAS,
    )


def _ofrecidas(seleccion: SelectionView) -> list[str]:
    return [opcion.key for grupo in seleccion.measures for opcion in grupo.options]


# ─────────────────────────────── variables ───────────────────────────────


def test_las_variables_se_agrupan_por_escala_metrica_ordinal_y_nominal() -> None:
    """Tabla 13, zona D, y CU-04 paso 2."""
    seleccion = _seleccion()
    assert [grupo.scale for grupo in seleccion.groups] == [
        Scale.METRIC,
        Scale.ORDINAL,
        Scale.NOMINAL,
    ]
    assert [[o.name for o in grupo.options] for grupo in seleccion.groups] == [
        ["Puntaje"],
        ["Satisfacción"],
        ["Facultad", "Nombre"],
    ]


def test_cada_variable_trae_sus_recuentos_y_su_posicion_en_la_rejilla() -> None:
    """RF-TIP-07: válidos, ausentes y, en las categóricas, categorías distintas."""
    seleccion = _seleccion()
    opciones = {o.name: o for grupo in seleccion.groups for o in grupo.options}
    assert (opciones["Puntaje"].valid_n, opciones["Puntaje"].missing_n) == (24, 0)
    assert opciones["Puntaje"].categories_n is None
    assert (opciones["Satisfacción"].valid_n, opciones["Satisfacción"].missing_n) == (12, 12)
    assert opciones["Facultad"].categories_n == 5
    assert [opciones[n].position for n in ("Puntaje", "Facultad", "Satisfacción", "Nombre")] == [
        1,
        2,
        3,
        4,
    ]


def test_un_identificador_se_ve_atenuado_con_su_motivo_y_no_se_puede_elegir() -> None:
    """Tabla 13, zona D, y RF-TIP-02: queda fuera del análisis salvo indicación contraria."""
    conjunto = _conjunto()
    seleccion = _seleccion(variables=("Nombre", "Puntaje"))
    (nombre,) = [o for grupo in seleccion.groups for o in grupo.options if o.name == "Nombre"]
    esperado = check_measure("media", _variable(conjunto, "Nombre").variable)
    assert esperado is not None
    assert nombre.excluded == esperado.reason
    assert not nombre.checked
    assert seleccion.selected == ("Puntaje",)


def test_lo_elegido_se_conserva_y_un_nombre_que_ya_no_existe_se_ignora() -> None:
    seleccion = _seleccion(variables=("Facultad", "Edad"))
    assert seleccion.selected == ("Facultad",)
    marcadas = [o.name for grupo in seleccion.groups for o in grupo.options if o.checked]
    assert marcadas == ["Facultad"]


# ─────────────────────────────── medidas ───────────────────────────────


def test_sin_variables_elegidas_no_se_ofrece_ninguna_medida() -> None:
    seleccion = _seleccion()
    assert (seleccion.measures, seleccion.unavailable_measures) == ((), ())


def test_criterio_de_cierre_con_facultad_la_media_no_se_ofrece_y_su_consulta_da_el_motivo() -> None:
    """El criterio de cierre del E-19, sobre el servicio. CU-04, flujo 3a: moda, recuento y tabla."""
    conjunto = _conjunto()
    seleccion = _seleccion(variables=("Facultad",))
    assert _ofrecidas(seleccion) == ["n", "n_omitido", "moda", "tabla_frecuencias"]
    assert "media" in [opcion.key for opcion in seleccion.unavailable_measures]

    (motivo,) = measure_reasons(conjunto, ("Facultad",), "media")
    rechazo = check_measure("media", _variable(conjunto, "Facultad").variable)
    assert rechazo is not None
    assert motivo == rechazo.reason
    assert "exige escala métrica" in motivo and "«Facultad» es nominal" in motivo


def test_con_puntaje_se_ofrecen_las_medidas_descriptivas_que_admite_la_escala_metrica() -> None:
    """Tabla 16. El diagrama de caja se ofrece en el módulo de gráficos, no aquí."""
    seleccion = _seleccion(variables=("Puntaje",))
    assert sorted(_ofrecidas(seleccion)) == sorted(
        clave for clave in admitted_measures(Scale.METRIC) if clave != "diagrama_caja"
    )
    assert seleccion.unavailable_measures == ()


def test_con_varias_variables_solo_se_ofrece_lo_que_admiten_todas() -> None:
    """PR-3 con RF-CAL-02: la media no se ofrece si una de las elegidas no la admite."""
    conjunto = _conjunto()
    seleccion = _seleccion(variables=("Puntaje", "Satisfacción"))
    assert sorted(_ofrecidas(seleccion)) == sorted(
        clave for clave in admitted_measures(Scale.ORDINAL) if clave != "diagrama_caja"
    )
    assert "media" not in _ofrecidas(seleccion)
    (motivo,) = measure_reasons(conjunto, ("Puntaje", "Satisfacción"), "media")
    assert "«Satisfacción» es ordinal" in motivo


def test_la_consulta_da_un_motivo_por_cada_variable_que_no_admite_la_medida() -> None:
    conjunto = [*_conjunto(), type_variable("Sede", ["Cuenca", "Quito"] * 12)]
    motivos = measure_reasons(conjunto, ("Facultad", "Sede", "Puntaje"), "media")
    assert len(motivos) == 2
    assert "«Facultad»" in motivos[0] and "«Sede»" in motivos[1]


def test_las_medidas_ofrecidas_van_agrupadas_y_en_el_orden_de_la_tabla_16() -> None:
    seleccion = _seleccion(variables=("Puntaje",))
    assert [grupo.key for grupo in seleccion.measures] == [
        "recuento",
        "tendencia_central",
        "dispersion",
        "posicion",
        "forma",
        "otras",
        "tablas",
    ]
    (forma,) = [grupo for grupo in seleccion.measures if grupo.key == "forma"]
    assert [opcion.key for opcion in forma.options] == ["asimetria", "curtosis"]
    orden = list(MEASURE_RULES)
    ofrecidas = _ofrecidas(seleccion)
    for grupo in seleccion.measures:
        claves = [opcion.key for opcion in grupo.options]
        assert claves == sorted(claves, key=orden.index)
    assert [o.label for g in seleccion.measures for o in g.options][:2] == [
        measure_info("n").label,
        measure_info("n_omitido").label,
    ]
    assert len(ofrecidas) == len(set(ofrecidas))


def test_cada_medida_descriptiva_del_nucleo_tiene_su_grupo() -> None:
    """Una medida nueva en el núcleo no puede quedar fuera del selector sin que se note.

    El grupo es la familia que le da el catálogo del núcleo (RNF-MAN-06): la única medida de la
    matriz sin familia es el diagrama de caja, que se ofrece en el módulo de gráficos.
    """
    grupos = measure_groups()
    assert set(grupos) == set(MEASURE_RULES) - {"diagrama_caja"}
    assert all(grupo is measure_info(clave).family for clave, grupo in grupos.items())


def test_lo_elegido_se_marca_y_lo_que_deja_de_admitirse_se_retira_diciendo_por_que() -> None:
    """RF-TIP-04: si «Puntaje» pasa a nominal, la media elegida se retira con su motivo."""
    conjunto = _conjunto()
    seleccion = _seleccion(variables=("Facultad",), medidas=("media", "moda"))
    marcadas = [o.key for g in seleccion.measures for o in g.options if o.checked]
    assert marcadas == ["moda"]
    (retirada,) = seleccion.withdrawn
    assert retirada.label == measure_info("media").label
    assert retirada.reasons == measure_reasons(conjunto, ("Facultad",), "media")


def test_una_medida_desconocida_no_se_ofrece_ni_se_retira() -> None:
    seleccion = _seleccion(variables=("Puntaje",), medidas=("coeficiente_gini",))
    assert seleccion.withdrawn == ()
    assert "coeficiente_gini" not in _ofrecidas(seleccion)
    with pytest.raises(SelectionError):
        measure_reasons(_conjunto(), ("Puntaje",), "coeficiente_gini")


# ─────────────────────────────── percentiles ───────────────────────────────


@pytest.mark.parametrize(
    ("escrito", "ordenes"),
    [("90", (90.0,)), ("25; 75", (25.0, 75.0)), (" 12,5 ;90 ", (12.5, 90.0)), ("", ())],
)
def test_los_ordenes_del_percentil_se_separan_con_punto_y_coma_y_admiten_coma_decimal(
    escrito: str, ordenes: tuple[float, ...]
) -> None:
    assert parse_percentiles(escrito) == ordenes


_FUERA_DE_RANGO = text("validacion", "fuera_de_rango_cerrado", minimo=0, maximo=100)


@pytest.mark.parametrize(
    ("escrito", "mensaje"),
    [
        ("abc", text("pantalla", "percentiles_formato")),
        ("25;;75", text("pantalla", "percentiles_formato")),
        ("120", _FUERA_DE_RANGO),
        ("-1", _FUERA_DE_RANGO),
        ("25; 25", text("validacion", "valor_repetido")),
    ],
)
def test_un_orden_de_percentil_imposible_se_rechaza_con_su_mensaje(
    escrito: str, mensaje: str
) -> None:
    with pytest.raises(SelectionError) as error:
        parse_percentiles(escrito)
    assert str(error.value) == mensaje


def test_un_orden_de_percentil_imposible_se_dice_junto_a_la_casilla_y_lo_escrito_se_conserva() -> (
    None
):
    seleccion = _seleccion(variables=("Puntaje",), medidas=("percentil",), percentiles="25; 120")
    assert seleccion.percentile_error == _FUERA_DE_RANGO
    assert seleccion.percentiles == "25; 120"


def test_elegir_el_percentil_sin_ordenes_lo_dice() -> None:
    seleccion = _seleccion(variables=("Puntaje",), medidas=("percentil",))
    assert seleccion.percentile_error == text("validacion", "percentiles_requeridos")
    assert (
        _seleccion(
            variables=("Puntaje",), medidas=("percentil",), percentiles="90"
        ).percentile_error
        is None
    )
    assert _seleccion(variables=("Puntaje",), percentiles="abc").percentile_error is None


# ─────────────────────────────── gráficos ───────────────────────────────


def test_en_graficos_facultad_no_admite_histograma_caja_ni_lineas_y_se_explica() -> None:
    """RF-GRA-02 y Tabla 18."""
    conjunto = _conjunto()
    seleccion = _seleccion("graficos", variables=("Facultad",))
    assert [o.key for o in seleccion.charts] == ["barras", "pastel"]
    assert [o.key for o in seleccion.unavailable_charts] == ["histograma", "caja", "lineas"]
    (motivo,) = chart_reasons(conjunto, ("Facultad",), ChartType.HISTOGRAM)
    rechazo = check_chart(
        ChartType.HISTOGRAM,
        _variable(conjunto, "Facultad").variable,
        grouped=True,
        line_order=LineOrder.ROW_INDEX,
    )
    assert rechazo is not None and motivo == rechazo.reason


def test_una_metrica_ofrece_barras_y_pastel_agrupados_en_intervalos_con_su_nota() -> None:
    seleccion = _seleccion("graficos", variables=("Puntaje",))
    notas = {o.key: o.note for o in seleccion.charts}
    assert list(notas) == ["histograma", "barras", "caja", "lineas", "pastel"]
    assert notas["histograma"] is None and notas["caja"] is None
    assert notas["barras"] and notas["pastel"]
    assert notas["lineas"]


def test_una_ordinal_ofrece_la_caja_con_el_aviso_de_la_tabla_18() -> None:
    seleccion = _seleccion("graficos", variables=("Satisfacción",))
    notas = {o.key: o.note for o in seleccion.charts}
    assert notas["caja"] == chart_warning(ChartType.BOX, Scale.ORDINAL)
    assert "histograma" in [o.key for o in seleccion.unavailable_charts]


def test_en_graficos_con_varias_variables_solo_se_ofrece_lo_que_admiten_todas() -> None:
    seleccion = _seleccion(
        "graficos", variables=("Puntaje", "Facultad"), graficos=("histograma", "barras")
    )
    assert [o.key for o in seleccion.charts] == ["barras", "pastel"]
    assert [o.key for o in seleccion.charts if o.checked] == ["barras"]
    assert [r.label for r in seleccion.withdrawn] == ["Histograma"]


def test_frecuencias_muestra_y_normalidad_no_ofrecen_medidas_ni_graficos() -> None:
    modulos: tuple[Module, ...] = ("frecuencias", "muestra", "normalidad")
    for modulo in modulos:
        seleccion = _seleccion(
            modulo, variables=("Puntaje",), medidas=("media",), graficos=("caja",)
        )
        assert (seleccion.measures, seleccion.charts, seleccion.withdrawn) == ((), (), ())
    assert _seleccion("muestra").groups == ()


# ─────────────────────────────── calcular (E-20) ───────────────────────────────


@pytest.mark.parametrize(
    ("modulo", "variables", "medidas", "calculable"),
    [
        ("descriptivos", (), ("media",), False),
        ("descriptivos", ("Puntaje",), (), False),
        ("descriptivos", ("Puntaje",), ("media",), True),
        ("descriptivos", ("Facultad",), ("media",), False),
        ("descriptivos", ("Facultad",), ("media", "moda"), True),
        ("frecuencias", (), (), False),
        ("frecuencias", ("Facultad",), (), True),
        ("frecuencias", ("Nombre",), (), False),
        ("graficos", ("Puntaje",), (), False),
        ("muestra", ("Puntaje",), ("media",), False),
    ],
    ids=["sin_variables", "sin_medidas", "variable_y_medida", "medida_retirada", "queda_una_medida", "frecuencias_sin_variables", "frecuencias", "identificador", "graficos_sin_graficos", "muestra_sin_sus_datos"],
)  # fmt: skip
def test_se_ofrece_calcular_solo_cuando_hay_algo_que_calcular(
    modulo: Module, variables: tuple[str, ...], medidas: tuple[str, ...], calculable: bool
) -> None:
    """CU-04 pasos 5 y 6. El muestreo no calcula sobre las variables elegidas: sin su margen de
    error no hay nada que calcular (véase la prueba siguiente)."""
    seleccion = _seleccion(modulo, variables=variables, medidas=medidas)
    assert seleccion.calculable is calculable


def test_el_muestreo_se_calcula_sin_variables_ni_datos_cuando_su_formulario_esta_completo() -> None:
    """CU-07 y RF-MUE-09: el módulo «Tamaño de muestra» no elige variables, ni las necesita. Se
    ofrece calcular en cuanto su formulario da la petición de ``POST /api/v1/sample-size``."""
    sin_datos = build_selection([], "muestra", SelectionRequest(), ETIQUETAS)
    assert sin_datos.sampling is not None
    assert (sin_datos.calculable, sin_datos.groups, sin_datos.selected) == (False, (), ())
    completo = build_selection(
        [], "muestra", SelectionRequest(sampling=SamplingEntry(margin_of_error="0.05")), ETIQUETAS
    )
    assert completo.calculable
    assert completo.sampling is not None
    assert completo.sampling.request == SampleSizeRequest.model_validate(
        {
            "calculo": "tamano_muestra",
            "parametro": "proporcion",
            "nivelConfianza": 0.95,
            "margenError": 0.05,
            "proporcion": 0.5,
        }
    )
    # Con datos cargados, lo mismo: sus variables no se ofrecen en este módulo.
    con_datos = build_selection(
        _conjunto(),
        "muestra",
        SelectionRequest(variables=("Puntaje",), sampling=SamplingEntry(margin_of_error="0.05")),
        ETIQUETAS,
    )
    assert (con_datos.calculable, con_datos.groups, con_datos.selected) == (True, (), ())
    # Y en los demás módulos no hay formulario de muestreo.
    assert _seleccion("descriptivos", variables=("Puntaje",)).sampling is None


def test_lo_que_se_calcula_es_lo_elegido_de_lo_que_se_ofrece_en_su_orden() -> None:
    """Una medida retirada no se calcula: la tarjeta es la tabla de lo que se ofrece marcado."""
    seleccion = _seleccion(
        variables=("Facultad", "Nombre", "Edad"), medidas=("tabla_frecuencias", "media", "moda")
    )
    assert seleccion.selected == ("Facultad",)
    assert seleccion.chosen_measures == ("moda", "tabla_frecuencias")
    frecuencias = _seleccion("frecuencias", variables=("Puntaje",), medidas=("media",))
    assert frecuencias.chosen_measures == ("tabla_frecuencias",)


# ─────────────────────────────── gráficos que se piden (E-21) ───────────────────────────────


def test_en_graficos_se_dibuja_lo_elegido_de_lo_que_se_ofrece_en_el_orden_de_la_tabla_18() -> None:
    seleccion = _seleccion(
        "graficos", variables=("Puntaje",), graficos=("caja", "radar", "histograma")
    )
    assert seleccion.chosen_charts == ("histograma", "caja")
    assert (seleccion.calculable, seleccion.pending) == (True, None)
    assert (seleccion.needs_grouping, seleccion.needs_line_order) == (False, False)
    # Lo que se retira por la escala no se dibuja.
    retirada = _seleccion("graficos", variables=("Facultad",), graficos=("histograma",))
    assert (retirada.chosen_charts, retirada.calculable) == ((), False)


def test_barras_o_pastel_de_una_metrica_piden_aceptar_agruparla_en_intervalos() -> None:
    """CU-06 2a: el sistema ofrece agruparla en intervalos y, aceptado, continúa."""
    sin_aceptar = _seleccion("graficos", variables=("Puntaje",), graficos=("barras",))
    assert (sin_aceptar.needs_grouping, sin_aceptar.grouped, sin_aceptar.calculable) == (
        True,
        False,
        False,
    )
    assert sin_aceptar.pending == text("pantalla", "grafico_falta_agrupar")
    aceptado = _seleccion("graficos", variables=("Puntaje",), graficos=("pastel",), agrupar=True)
    assert (aceptado.needs_grouping, aceptado.grouped, aceptado.calculable) == (True, True, True)
    assert aceptado.pending is None
    # Una categórica no se agrupa: no hay nada que aceptar.
    categorica = _seleccion("graficos", variables=("Facultad",), graficos=("pastel",))
    assert (categorica.needs_grouping, categorica.calculable) == (False, True)
    # Ni tampoco si el gráfico no lo pide.
    histograma = _seleccion(
        "graficos", variables=("Puntaje",), graficos=("histograma",), agrupar=True
    )
    assert (histograma.needs_grouping, histograma.grouped) == (False, False)


def test_el_grafico_de_lineas_pide_que_ordena_su_eje() -> None:
    """CU-06 3a: el índice de fila, otra variable o el orden declarado de las categorías."""
    sin_orden = _seleccion("graficos", variables=("Puntaje",), graficos=("lineas",))
    assert (sin_orden.needs_line_order, sin_orden.calculable) == (True, False)
    assert sin_orden.pending == text("pantalla", "grafico_falta_orden")
    # Puntaje es métrica: sin categorías que ordenar.
    assert [o.key for o in sin_orden.line_orders] == ["indice_fila", "variable"]
    por_filas = _seleccion(
        "graficos", variables=("Puntaje",), graficos=("lineas",), orden="indice_fila"
    )
    assert (por_filas.calculable, por_filas.pending) == (True, None)
    assert [o.key for o in por_filas.line_orders if o.checked] == ["indice_fila"]


def test_el_orden_de_las_categorias_solo_se_ofrece_si_todas_las_elegidas_son_ordinales() -> None:
    ordinal = _seleccion(
        "graficos", variables=("Satisfacción",), graficos=("lineas",), orden="orden_categorias"
    )
    assert [o.key for o in ordinal.line_orders] == ["indice_fila", "variable", "orden_categorias"]
    assert ordinal.calculable
    con_una_metrica = _seleccion(
        "graficos",
        variables=("Puntaje", "Satisfacción"),
        graficos=("lineas",),
        orden="orden_categorias",
    )
    assert [o.key for o in con_una_metrica.line_orders] == ["indice_fila", "variable"]
    assert (con_una_metrica.calculable, con_una_metrica.pending) == (
        False,
        text("pantalla", "grafico_falta_orden"),
    )


def test_ordenar_por_otra_variable_pide_cual_entre_las_que_tienen_orden() -> None:
    """Tabla 18: un orden con significado. Una nominal o un identificador no lo tienen."""
    sin_variable = _seleccion(
        "graficos", variables=("Puntaje",), graficos=("lineas",), orden="variable"
    )
    assert [o.key for o in sin_variable.order_variables] == ["Puntaje", "Satisfacción"]
    assert (sin_variable.calculable, sin_variable.pending) == (
        False,
        text("pantalla", "grafico_falta_variable_orden"),
    )
    elegida = _seleccion(
        "graficos",
        variables=("Puntaje",),
        graficos=("lineas",),
        orden="variable",
        variable_orden="Satisfacción",
    )
    assert elegida.calculable
    assert [o.key for o in elegida.order_variables if o.checked] == ["Satisfacción"]
    nominal = _seleccion(
        "graficos",
        variables=("Puntaje",),
        graficos=("lineas",),
        orden="variable",
        variable_orden="Facultad",
    )
    assert not nominal.calculable
    assert nominal.order_variable is None


# ─────────────────────────────── prueba de normalidad (ERS v1.8) ───────────────────────────────


def _normalidad(
    variables: tuple[str, ...] = (),
    pruebas: tuple[str, ...] = (),
    conjunto: list[TypedVariable] | None = None,
) -> SelectionView:
    return build_selection(
        _conjunto() if conjunto is None else conjunto,
        "normalidad",
        SelectionRequest(variables=variables, tests=pruebas),
        ETIQUETAS,
    )


def test_con_una_metrica_se_ofrecen_las_tres_pruebas_y_cuales_recomienda_el_acta() -> None:
    """Recomendar, no impedir: las tres se ofrecen siempre, y cada una dice si es la recomendada."""
    seleccion = _normalidad(("Puntaje",))
    assert [opcion.key for opcion in seleccion.tests] == list(NORMALITY_TESTS)
    assert [opcion.label for opcion in seleccion.tests] == [
        measure_info(clave).label for clave in NORMALITY_TESTS
    ]
    notas = {opcion.key: opcion.note for opcion in seleccion.tests}
    assert notas == {
        "anderson_darling": text("pantalla", "prueba_no_recomendada_una", n=24),
        "kolmogorov_smirnov": text("pantalla", "prueba_no_recomendada_una", n=24),
        "shapiro_wilk": text("pantalla", "prueba_recomendada_una", n=24),
    }
    assert seleccion.tests_note == text(
        "pantalla", "seleccion_pruebas_ayuda", rangos=recommendation_ranges()
    )


def test_con_variables_de_distinto_n_la_nota_dice_para_cuales_se_recomienda() -> None:
    conjunto = [
        type_variable("Puntaje", anexo_b.B1_PUNTAJE),
        type_variable("Otra", anexo_b.B1_PUNTAJE),
        type_variable("Grande", [float(i % 17) for i in range(60)]),
    ]
    mezcla = {o.key: o.note for o in _normalidad(("Puntaje", "Grande"), conjunto=conjunto).tests}
    puntaje = text("pantalla", "variable_con_n", variable="Puntaje", n=24)
    grande = text("pantalla", "variable_con_n", variable="Grande", n=60)
    assert mezcla["shapiro_wilk"] == text(
        "pantalla", "prueba_recomendada_algunas", si=puntaje, no=grande
    )
    assert mezcla["kolmogorov_smirnov"] == text(
        "pantalla", "prueba_recomendada_algunas", si=grande, no=puntaje
    )
    iguales = {o.key: o.note for o in _normalidad(("Puntaje", "Otra"), conjunto=conjunto).tests}
    assert iguales["shapiro_wilk"] == text("pantalla", "prueba_recomendada_todas")
    assert iguales["anderson_darling"] == text("pantalla", "prueba_no_recomendada_ninguna")


def test_con_una_variable_que_no_es_metrica_no_se_ofrece_ninguna_prueba_y_se_consulta_por_que() -> (
    None
):
    """PR-3: la normal es una distribución de valores; las categorías no la tienen."""
    seleccion = _normalidad(("Puntaje", "Facultad"), ("shapiro_wilk",))
    assert seleccion.tests == ()
    assert [opcion.key for opcion in seleccion.unavailable_tests] == list(NORMALITY_TESTS)
    assert [retirada.label for retirada in seleccion.withdrawn] == [
        measure_info("shapiro_wilk").label
    ]
    (motivo,) = normality_reasons(_conjunto(), ["Puntaje", "Facultad"], "shapiro_wilk")
    assert "«Facultad» es nominal" in motivo
    assert seleccion.withdrawn[0].reasons == (motivo,)
    assert not seleccion.calculable


def test_la_consulta_de_una_prueba_que_no_existe_se_rechaza() -> None:
    with pytest.raises(SelectionError):
        normality_reasons(_conjunto(), ["Puntaje"], "jarque_bera")


def test_lo_que_se_prueba_es_lo_elegido_en_el_orden_del_selector() -> None:
    seleccion = _normalidad(("Puntaje",), ("shapiro_wilk", "anderson_darling"))
    assert seleccion.chosen_tests == ("anderson_darling", "shapiro_wilk")
    assert [o.key for o in seleccion.tests if o.checked] == ["anderson_darling", "shapiro_wilk"]
    assert seleccion.calculable
    assert not _normalidad(("Puntaje",)).calculable
    assert not _normalidad((), ("shapiro_wilk",)).calculable


def test_cambiar_al_tamano_de_muestra_conserva_las_pruebas_elegidas() -> None:
    peticion = SelectionRequest(variables=("Puntaje",), tests=("shapiro_wilk",))
    assert ("pruebas", "shapiro_wilk") in peticion.kept("muestra")
