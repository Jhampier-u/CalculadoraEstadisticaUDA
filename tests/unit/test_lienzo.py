"""Lienzo de resultados de la zona F: de un análisis a su tarjeta (E-20), y sus gráficos (E-21).

Tabla 13 (zona F), RF-CAL-02, RF-CAL-05, RF-CAL-09, RNF-FIA-03 y los casos de uso CU-04 y CU-06.
Lo que se comprueba aquí es el servicio puro (``app.services.canvas``), sin base de datos ni
pantalla:

- la tarjeta muestra de cada medida el valor que presenta la interfaz de programación, el mismo
  texto que llevarán las exportaciones (RF-OUT-05): la tarjeta no redondea nada por su cuenta;
- cada variable lleva sus valores válidos y omitidos (RF-CAL-09), y cada resultado que no es un
  número dice por qué, uno a uno: una medida que falla no tumba la tarjeta (RNF-FIA-03);
- la receta de la tarjeta, lo que se pidió, viaja con ella para recalcularla cuando cambian el
  convenio o los datos (CU-04 6a, RF-TIP-04), y su huella dice si el recálculo cambia algo;
- cada figura de una tarjeta de gráficos es la especificación que da el servicio de gráficos para
  lo mismo (RF-GRA-06), con lo que CU-06 pide decidir antes de dibujarla y lo ajustado en ella.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from structlog.testing import capture_logs

from app.errors import ApiError
from app.resources import anexo_b, text
from app.schemas.analyses import (
    Analysis,
    AnalysisRequest,
    FrequencyTableResult,
    MeasureComputed,
    MeasureNotAdmitted,
    MeasureNotComputable,
    OrdinalBoxPlotResult,
)
from app.schemas.charts import Chart, ChartRequest
from app.schemas.common import CalculationOptions
from app.services import analyses
from app.services.analyses import build_analysis, compute_variables
from app.services.canvas import (
    CanvasError,
    CardModule,
    CardView,
    Editorial,
    ExplanationView,
    FigureSettings,
    Recipe,
    build_card,
    build_chart_card,
    card_title,
    chart_refusal,
    explanation_view,
    next_card_number,
    parse_recipe,
    recalculation_summary,
)
from app.services.charts import chart_id, chart_response
from app.services.conventions import Conventions
from app.services.formulas import formula_mathml
from core.analysis import request_measure
from core.catalog import measure_info
from core.compatibility import MEASURE_RULES
from core.explain import NO_VALID_DATA
from core.models import CalcOptions, Scale
from core.scales import TypedVariable, Typing, type_variable
from core.version import ENGINE_VERSION

ETIQUETAS = {clave: measure_info(clave).label for clave in MEASURE_RULES}
CONJUNTO_ID = "0123456789abcdef01234567"
MODIFICADO = datetime(2026, 9, 14, 9, 30, tzinfo=UTC)
"""La última modificación del conjunto: la versión de los datos que dibujan los gráficos."""
ANALISIS_ID = "89abcdef0123456789abcdef"
CONVENIO = CalcOptions().describe()

PRIORIDAD_A = ("media", "mediana", "moda", "varianza", "desv_tipica", "minimo", "maximo", "rango", "q1", "q2", "q3")  # fmt: skip
"""Las medidas marcadas con prioridad A en la Tabla 16."""

# Tabla 36, transcrita de la ERS v1.3: muestral (n − 1) y cuartiles de tipo 7.
TABLA_36: dict[str, float | list[float]] = {
    "media": 74.125000, "mediana": 73.500000, "moda": [68], "varianza": 175.418478,
    "desv_tipica": 13.244564, "minimo": 32, "maximo": 95, "rango": 63, "q1": 68.000000,
    "q2": 73.500000, "q3": 83.500000,
}  # fmt: skip

# Tabla 38: intervalo, marca, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_38 = [
    ("[30, 45)", 37.5, 1, "0.0417", 1, "0.0417"),
    ("[45, 60)", 52.5, 1, "0.0417", 2, "0.0833"),
    ("[60, 75)", 67.5, 11, "0.4583", 13, "0.5417"),
    ("[75, 90)", 82.5, 8, "0.3333", 21, "0.8750"),
    ("[90, 105]", 97.5, 3, "0.1250", 24, "1.0000"),
]

# Tabla 39: categoría, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_39 = [
    ("Administración", 8, "0.3333", 8, "0.3333"),
    ("Filosofía", 6, "0.2500", 14, "0.5833"),
    ("Ciencia y Tecnología", 5, "0.2083", 19, "0.7917"),
    ("Medicina", 3, "0.1250", 22, "0.9167"),
    ("Diseño", 2, "0.0833", 24, "1.0000"),
]


def _conjunto() -> dict[str, TypedVariable]:
    variables = [
        type_variable("Puntaje", anexo_b.B1_PUNTAJE),
        type_variable("Facultad", anexo_b.B1_FACULTAD),
        type_variable(
            "Satisfacción",
            anexo_b.B8_SATISFACCION,
            Typing(scale=Scale.ORDINAL, categories=anexo_b.B8_SATISFACCION_ORDER),
        ),
        type_variable("Edad", [19, 21, 22, 20, 23]),
        type_variable("Únicos", [1.5, 2.5, 3.5, 4.5]),
        type_variable("Vacía", [None, None, None], Typing(scale=Scale.METRIC)),
        type_variable("Bimodal", [1, 1, 2, 2, 3]),
        # Diez categorías, de 10 casos a 1: el pastel pasa de 8 sectores (Tabla 18).
        type_variable(
            "Carrera",
            [c for c, f in zip("ABCDEFGHIJ", range(10, 0, -1), strict=True) for _ in range(f)],
        ),
        # Tantas filas como Puntaje, en orden inverso: ordena el eje de un gráfico de líneas.
        type_variable("Semana", list(range(len(anexo_b.B1_PUNTAJE), 0, -1))),
        # Métrica declarada discreta: su tabla de frecuencias va por valores (RF-FRE-02).
        type_variable("Hijos", [0, 1, 2, 1, 0, 3], Typing(scale=Scale.METRIC, discrete=True)),
        # Veinticinco valores distintos: más clases de las que se enumeran (RF-EXP-03).
        type_variable("Días", list(range(25)), Typing(scale=Scale.METRIC, discrete=True)),
    ]
    return {variable.variable.name: variable for variable in variables}


def _analisis(
    variables: Sequence[str],
    medidas: Sequence[str],
    *,
    percentiles: Sequence[float] = (),
    opciones: dict[str, Any] | None = None,
    peticion_id: str = "peticion-de-prueba",
) -> Analysis:
    peticion = AnalysisRequest.model_validate(
        {
            "conjuntoId": CONJUNTO_ID,
            "variables": list(variables),
            "medidas": list(medidas),
            "percentiles": list(percentiles),
            "opciones": opciones or {},
        }
    )
    calculadas = compute_variables(peticion, _conjunto(), request_id=peticion_id)
    return build_analysis(
        peticion,
        calculadas,
        analysis_id=ANALISIS_ID,
        created_at=datetime(2026, 9, 14, tzinfo=UTC),
    )


def _receta(
    variables: Sequence[str] = ("Puntaje",),
    medidas: Sequence[str] = ("media",),
    *,
    numero: int = 1,
    modulo: CardModule = "descriptivos",
    percentiles: Sequence[float] = (),
    huella: str = "",
) -> Recipe:
    return Recipe(
        number=numero,
        module=modulo,
        variables=tuple(variables),
        measures=tuple(medidas),
        percentiles=tuple(percentiles),
        fingerprint=huella,
    )


def _tarjeta(receta: Recipe, analisis: Analysis | None, **opciones: Any) -> CardView:
    return build_card(receta, analisis, labels=ETIQUETAS, convention=CONVENIO, **opciones)


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _a_tres_decimales(valor: float) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


# ─────────────────────────────── la receta ───────────────────────────────


def test_la_receta_va_y_vuelve_en_json_sin_perder_nada() -> None:
    """Lo pedido viaja con la tarjeta, en su página, para poder recalcularla."""
    receta = Recipe(
        number=7,
        module="descriptivos",
        variables=("Puntaje", "Satisfacción"),
        measures=("mediana", "percentil"),
        percentiles=(25.0, 62.5),
        fingerprint="a" * 64,
        analysis_id=ANALISIS_ID,
    )
    assert parse_recipe(receta.to_json()) == receta
    assert "Satisfacción" in receta.to_json()


@pytest.mark.parametrize(
    "escrita",
    [
        "no es json",
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"]}',
        '{"tarjeta": 1, "modulo": "graficos", "variables": ["Puntaje"], "medidas": ["media"], "percentiles": [], "huella": "", "analisis": null}',
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": ["diagrama_caja"], "percentiles": [], "huella": "", "analisis": null}',
        '{"tarjeta": 0, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": ["media"], "percentiles": [], "huella": "", "analisis": null}',
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": [], "medidas": ["media"], "percentiles": [], "huella": "", "analisis": null}',
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": ["media"], "percentiles": [], "huella": "", "analisis": "../otro"}',
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": ["percentil"], "percentiles": "25", "huella": "", "analisis": null}',
        '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": ["percentil"], "percentiles": [120], "huella": "", "analisis": null}',
    ],
    ids=["no_json", "incompleta", "graficos_con_medidas", "medida_fuera_del_selector", "numero_cero", "sin_variables", "analisis_con_otra_forma", "ordenes_sin_lista", "orden_fuera_de_rango"],
)  # fmt: skip
def test_una_receta_que_no_es_valida_se_rechaza(escrita: str) -> None:
    with pytest.raises(CanvasError):
        parse_recipe(escrita)


def test_la_tarjeta_nueva_lleva_el_numero_siguiente_al_mayor_del_lienzo() -> None:
    assert next_card_number([]) == 1
    assert next_card_number([_receta(numero=3), _receta(numero=1)]) == 4


def test_el_titulo_nombra_el_modulo_y_las_variables() -> None:
    assert card_title("descriptivos", ("Puntaje", "Facultad")) == _t(
        "tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje, Facultad"
    )
    assert card_title("frecuencias", ("Facultad",)) == _t(
        "tarjeta_titulo", modulo=_t("modulo_frecuencias"), variables="Facultad"
    )


# ─────────────────────────────── las medidas ───────────────────────────────


def test_cada_medida_se_muestra_con_el_valor_que_presenta_la_interfaz() -> None:
    """RF-OUT-05: el texto de la tarjeta es ``valorPresentado``, el de las exportaciones."""
    analisis = _analisis(["Puntaje"], PRIORIDAD_A)
    tarjeta = _tarjeta(_receta(medidas=PRIORIDAD_A), analisis)

    (bloque,) = tarjeta.blocks
    (resultados,) = [variable.results for variable in analisis.variables]
    assert [fila.key for fila in bloque.measures] == list(PRIORIDAD_A)
    for posicion, (fila, resultado) in enumerate(zip(bloque.measures, resultados, strict=True)):
        assert isinstance(resultado, MeasureComputed)
        presentado = resultado.presented
        esperado = "; ".join(presentado) if isinstance(presentado, list) else presentado
        assert (fila.state, fila.value, fila.reason) == ("calculada", esperado, None)
        assert (fila.label, fila.result_index, fila.explained) == (
            ETIQUETAS[fila.key],
            posicion,
            True,
        )


def test_los_valores_mostrados_coinciden_con_la_tabla_36() -> None:
    tarjeta = _tarjeta(_receta(medidas=PRIORIDAD_A), _analisis(["Puntaje"], PRIORIDAD_A))
    mostrados = {fila.key: fila.value for fila in tarjeta.blocks[0].measures}
    for clave, esperado in TABLA_36.items():
        mostrado = mostrados[clave]
        assert mostrado is not None
        if isinstance(esperado, list):
            assert [Decimal(parte) for parte in mostrado.split("; ")] == [
                _a_tres_decimales(valor) for valor in esperado
            ], clave
        else:
            assert Decimal(mostrado) == _a_tres_decimales(esperado), clave


def test_cada_variable_lleva_sus_valores_validos_y_omitidos() -> None:
    """RF-CAL-09: todo resultado indica los valores válidos empleados y los omitidos."""
    analisis = _analisis(["Puntaje", "Satisfacción"], ["mediana"])
    tarjeta = _tarjeta(_receta(["Puntaje", "Satisfacción"], ["mediana"]), analisis)
    assert [(b.name, b.scale, b.valid_n, b.missing_n) for b in tarjeta.blocks] == [
        ("Puntaje", "metrica", 24, 0),
        ("Satisfacción", "ordinal", 12, 1),
    ]
    assert [b.position for b in tarjeta.blocks] == [0, 1]


def test_el_percentil_se_nombra_con_su_orden() -> None:
    analisis = _analisis(["Puntaje"], ["percentil"], percentiles=[25, 62.5])
    tarjeta = _tarjeta(_receta(medidas=["percentil"], percentiles=[25, 62.5]), analisis)
    etiqueta = ETIQUETAS["percentil"]
    assert [(fila.label, fila.order, fila.value) for fila in tarjeta.blocks[0].measures] == [
        (_t("medida_con_orden", etiqueta=etiqueta, orden="25"), 25.0, "68.000"),
        (_t("medida_con_orden", etiqueta=etiqueta, orden="62.5"), 62.5, "77.750"),
    ]


def test_sin_moda_se_dice_y_varias_modas_se_separan() -> None:
    """RF-CAL-07: varias modas, o ninguna, con su advertencia."""
    analisis = _analisis(["Únicos", "Bimodal"], ["moda"])
    unicos, bimodal = _tarjeta(_receta(["Únicos", "Bimodal"], ["moda"]), analisis).blocks
    (sin_moda,) = unicos.measures
    assert (sin_moda.state, sin_moda.value) == ("calculada", _t("sin_moda"))
    assert any("Sin moda" in aviso for aviso in sin_moda.warnings)
    assert bimodal.measures[0].value == "1; 2"


def test_lo_no_calculable_y_lo_no_admitido_llevan_su_motivo() -> None:
    """RF-CAL-12 y RF-CAL-03: nunca un cero ni un hueco, sino el motivo."""
    vacia = _analisis(["Vacía"], ["media"])
    (no_calculable,) = _tarjeta(_receta(["Vacía"]), vacia).blocks[0].measures
    (resultado,) = vacia.variables[0].results
    assert isinstance(resultado, MeasureNotComputable)
    assert (no_calculable.state, no_calculable.value) == ("no_calculable", None)
    assert (no_calculable.reason, no_calculable.explained) == (resultado.reason, True)

    facultad = _analisis(["Facultad"], ["mediana"])
    (no_admitida,) = _tarjeta(_receta(["Facultad"], ["mediana"]), facultad).blocks[0].measures
    (rechazo,) = facultad.variables[0].results
    assert isinstance(rechazo, MeasureNotAdmitted)
    assert (no_admitida.state, no_admitida.value) == ("no_admitida", None)
    assert (no_admitida.reason, no_admitida.explained) == (rechazo.reason, False)


def test_una_medida_que_falla_se_senala_sola_y_las_demas_se_muestran(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-FIA-03 y CU-04 E2: el fallo de una medida no tumba la tarjeta."""

    def falla_la_media(clave: str, *args: Any, **kwargs: Any) -> Any:
        if clave == "media":
            raise ZeroDivisionError("simulado")
        return request_measure(clave, *args, **kwargs)

    monkeypatch.setattr(analyses, "request_measure", falla_la_media)
    with capture_logs():
        analisis = _analisis(["Puntaje"], ["mediana", "media", "q3"], peticion_id="peticion-7")
    receta = _receta(medidas=["mediana", "media", "q3"])
    mediana, media, q3 = _tarjeta(receta, analisis).blocks[0].measures

    assert (media.state, media.value, media.explained) == ("fallida", None, False)
    assert media.reason is not None and "peticion-7" in media.reason
    assert (mediana.state, mediana.value) == ("calculada", "73.500")
    assert (q3.state, q3.value) == ("calculada", "83.500")


# ─────────────────────────────── las tablas de frecuencias ───────────────────────────────


def test_la_tabla_de_frecuencias_de_puntaje_es_la_de_la_tabla_38() -> None:
    """Anexo B.4: por intervalos, con la marca de clase en los decimales del convenio."""
    analisis = _analisis(["Puntaje"], ["tabla_frecuencias"])
    (bloque,) = _tarjeta(_receta(medidas=["tabla_frecuencias"]), analisis).blocks
    assert bloque.measures == ()
    (tabla,) = bloque.tables
    assert (tabla.by_interval, tabla.result_index, tabla.explained) == (True, 0, True)
    assert [
        (f.label, f.midpoint, f.absolute, f.relative, f.cumulative_absolute, f.cumulative_relative)
        for f in tabla.rows
    ] == [
        (etiqueta, f"{marca:.3f}", fi, hi, fa, ha) for etiqueta, marca, fi, hi, fa, ha in TABLA_38
    ]
    assert (tabla.total_absolute, tabla.total_relative) == (24, "1.0000")


def test_la_tabla_de_facultad_es_la_de_la_tabla_39_con_su_nota_de_redondeo() -> None:
    """Anexo B.5 y RF-FRE-07: por valores, y la constancia del ajuste por redondeo."""
    analisis = _analisis(["Facultad"], ["tabla_frecuencias"])
    (tabla,) = _tarjeta(_receta(["Facultad"], ["tabla_frecuencias"]), analisis).blocks[0].tables
    assert not tabla.by_interval
    assert [
        (f.label, f.midpoint, f.absolute, f.relative, f.cumulative_absolute, f.cumulative_relative)
        for f in tabla.rows
    ] == [(etiqueta, None, fi, hi, fa, ha) for etiqueta, fi, hi, fa, ha in TABLA_39]
    (resultado,) = analisis.variables[0].results
    assert isinstance(resultado, FrequencyTableResult)
    assert tabla.rounding_note is not None
    assert tabla.rounding_note == resultado.rounding_note
    # El núcleo también la da como advertencia: la tarjeta la dice una sola vez.
    assert resultado.rounding_note in resultado.warnings
    assert tabla.rounding_note not in tabla.warnings


@pytest.mark.parametrize(
    ("variable", "titulo"),
    [
        ("Puntaje", "frecuencias_intervalo"),
        ("Hijos", "frecuencias_valor"),
        ("Facultad", "frecuencias_categoria"),
        ("Satisfacción", "frecuencias_categoria"),
    ],
    ids=["intervalos", "metrica_discreta_por_valores", "nominal", "ordinal"],
)
def test_la_primera_columna_dice_si_son_intervalos_valores_o_categorias(
    variable: str, titulo: str
) -> None:
    """RF-FRE-01: «valor o intervalo». Se titulaba «Categoría» también en una métrica discreta."""
    analisis = _analisis([variable], ["tabla_frecuencias"])
    (tabla,) = _tarjeta(_receta([variable], ["tabla_frecuencias"]), analisis).blocks[0].tables
    assert tabla.heading == _t(titulo)


def test_la_primera_columna_de_los_datos_de_un_grafico_tambien() -> None:
    """Las tablas que dibujan los gráficos se titulan igual que las de la tarjeta de frecuencias."""
    receta = _receta_grafica(["Hijos", "Puntaje", "Facultad"], ["barras"], agrupar=True)
    hijos, puntaje, facultad = _tarjeta_grafica(receta).figures
    assert hijos.table is not None and puntaje.table is not None and facultad.table is not None
    # Agrupadas en intervalos, las métricas; por valores, la nominal (CU-06 2a).
    assert (hijos.table.heading, puntaje.table.heading, facultad.table.heading) == (
        _t("frecuencias_intervalo"),
        _t("frecuencias_intervalo"),
        _t("frecuencias_categoria"),
    )
    (histograma,) = _tarjeta_grafica(_receta_grafica(["Hijos"], ["histograma"])).figures
    assert histograma.table is not None and histograma.table.heading == _t("frecuencias_valor")


def test_una_tabla_por_intervalos_dice_junto_a_ella_como_se_cierran() -> None:
    """RF-FRE-05 y decisión 14: «el criterio deberá indicarse junto a la tabla»."""
    analisis = _analisis(["Puntaje", "Facultad"], ["tabla_frecuencias"])
    tarjeta = _tarjeta(_receta(["Puntaje", "Facultad"], ["tabla_frecuencias"]), analisis)
    (puntaje,) = tarjeta.blocks[0].tables
    (facultad,) = tarjeta.blocks[1].tables
    assert puntaje.closure_note == _t("frecuencias_cierre")
    assert facultad.closure_note is None
    (figura,) = _tarjeta_grafica(_receta_grafica()).figures
    assert figura.table is not None and figura.table.closure_note == _t("frecuencias_cierre")


def test_la_tabla_lleva_los_omitidos_de_su_variable() -> None:
    """Tabla 16: n y n omitido «se muestran siempre junto a cualquier otro resultado»."""
    analisis = _analisis(["Satisfacción"], ["tabla_frecuencias"])
    (tabla,) = _tarjeta(_receta(["Satisfacción"], ["tabla_frecuencias"]), analisis).blocks[0].tables
    assert (tabla.total_absolute, tabla.missing) == (12, 1)


# ─────────────────────────────── recalcular ───────────────────────────────


def test_la_tarjeta_guarda_en_su_receta_el_analisis_y_la_huella_de_sus_resultados() -> None:
    tarjeta = _tarjeta(_receta(), _analisis(["Puntaje"], ["media"]))
    assert tarjeta.recipe.analysis_id == ANALISIS_ID
    assert len(tarjeta.recipe.fingerprint) == 64
    assert not tarjeta.changed
    assert (tarjeta.convention, tarjeta.engine_version) == (CONVENIO, ENGINE_VERSION)
    assert tarjeta.title == card_title("descriptivos", ("Puntaje",))


def test_la_huella_no_cambia_si_el_convenio_nuevo_no_cambia_ningun_resultado() -> None:
    """La media no depende de la base de la varianza: su tarjeta no está afectada."""
    muestral = _tarjeta(_receta(), _analisis(["Puntaje"], ["media"]))
    poblacional = _tarjeta(
        _receta(huella=muestral.recipe.fingerprint),
        _analisis(["Puntaje"], ["media"], opciones={"baseVarianza": "poblacional"}),
    )
    assert poblacional.recipe.fingerprint == muestral.recipe.fingerprint
    assert not poblacional.changed


@pytest.mark.parametrize(
    ("medida", "opciones"),
    [("varianza", {"baseVarianza": "poblacional"}), ("q3", {"tipoCuartil": 6}), ("media", {"decimales": 2})],
    ids=["base_de_la_varianza", "tipo_de_cuartil", "decimales"],
)  # fmt: skip
def test_la_huella_cambia_si_el_convenio_nuevo_cambia_un_resultado(
    medida: str, opciones: dict[str, Any]
) -> None:
    """CU-04 6a: la tarjeta afectada se recalcula y lo señala."""
    antes = _tarjeta(_receta(medidas=[medida]), _analisis(["Puntaje"], [medida]))
    despues = _tarjeta(
        _receta(medidas=[medida], huella=antes.recipe.fingerprint),
        _analisis(["Puntaje"], [medida], opciones=opciones),
    )
    assert despues.recipe.fingerprint != antes.recipe.fingerprint
    assert despues.changed


def test_la_huella_no_depende_del_identificador_de_la_peticion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una medida fallida lleva el identificador de su petición, que cambia en cada una."""

    def falla_siempre(clave: str, *args: Any, **kwargs: Any) -> Any:
        raise ZeroDivisionError("simulado")

    monkeypatch.setattr(analyses, "request_measure", falla_siempre)
    with capture_logs():
        primera = _tarjeta(_receta(), _analisis(["Puntaje"], ["media"], peticion_id="uno"))
        segunda = _tarjeta(
            _receta(huella=primera.recipe.fingerprint),
            _analisis(["Puntaje"], ["media"], peticion_id="dos"),
        )
    assert not segunda.changed


def test_una_variable_que_ya_no_esta_en_los_datos_se_dice_en_su_tarjeta() -> None:
    """RF-TIP-04: lo que deja de poder calcularse se retira informando de ello."""
    antes = _tarjeta(_receta(["Puntaje", "Edad"]), _analisis(["Puntaje", "Edad"], ["media"]))
    despues = _tarjeta(
        _receta(["Puntaje", "Edad"], huella=antes.recipe.fingerprint),
        _analisis(["Puntaje"], ["media"]),
        absent=("Edad",),
    )
    assert despues.absent == ("Edad",)
    assert [bloque.name for bloque in despues.blocks] == ["Puntaje"]
    assert despues.changed
    assert despues.recipe.variables == ("Puntaje", "Edad")


def test_sin_datos_la_tarjeta_lo_dice_y_no_muestra_resultados() -> None:
    antes = _tarjeta(_receta(), _analisis(["Puntaje"], ["media"]))
    sin_datos = _tarjeta(_receta(huella=antes.recipe.fingerprint), None, without_data=True)
    assert (sin_datos.blocks, sin_datos.without_data, sin_datos.changed) == ((), True, True)
    assert (sin_datos.recipe.analysis_id, sin_datos.engine_version) == (None, None)
    assert sin_datos.convention == CONVENIO


def test_la_tarjeta_recalculada_que_cambia_lo_senala_con_su_motivo() -> None:
    antes = _tarjeta(_receta(medidas=["varianza"]), _analisis(["Puntaje"], ["varianza"]))
    despues = _tarjeta(
        _receta(medidas=["varianza"], huella=antes.recipe.fingerprint),
        _analisis(["Puntaje"], ["varianza"], opciones={"baseVarianza": "poblacional"}),
        reason="convenios",
    )
    assert despues.notice == _t("tarjeta_recalculada_convenios")
    igual = _tarjeta(
        _receta(medidas=["varianza"], huella=antes.recipe.fingerprint),
        _analisis(["Puntaje"], ["varianza"]),
        reason="datos",
    )
    assert (igual.changed, igual.notice) == (False, None)


def test_una_tarjeta_que_falla_entera_lo_dice_y_no_se_da_por_recalculada() -> None:
    antes = _tarjeta(_receta(), _analisis(["Puntaje"], ["media"]))
    fallida = _tarjeta(
        _receta(huella=antes.recipe.fingerprint), None, failure="simulado", reason="convenios"
    )
    assert (fallida.failure, fallida.blocks, fallida.changed) == ("simulado", (), True)
    assert fallida.notice is None


def test_el_diagrama_de_caja_no_se_pinta_como_una_medida() -> None:
    """Llega al lienzo como gráfico, con el E-21; una receta del selector no lo pide nunca."""
    analisis = _analisis(["Puntaje"], ["media", "diagrama_caja"])
    (bloque,) = _tarjeta(_receta(medidas=["media"]), analisis).blocks
    assert ([fila.key for fila in bloque.measures], bloque.tables) == (["media"], ())


# ─────────────────────────────── la explicación ───────────────────────────────


def test_la_explicacion_es_la_del_resultado_tal_como_se_calculo() -> None:
    analisis = _analisis(["Puntaje", "Vacía"], ["q3", "tabla_frecuencias"])
    q3, tabla = analisis.variables[0].results
    assert isinstance(q3, MeasureComputed) and isinstance(tabla, FrequencyTableResult)
    vista = explanation_view(analisis, 0, 0)
    assert vista is not None
    assert (vista.definition, vista.formula_latex, vista.substitution, vista.result) == (
        q3.explanation.definition,
        q3.explanation.formula_latex,
        q3.explanation.substitution,
        "83.500",
    )
    assert (vista.convention, vista.alternative, vista.reference) == (
        q3.explanation.convention,
        q3.explanation.alternative,
        q3.explanation.reference,
    )
    de_la_tabla = explanation_view(analisis, 0, 1)
    # RF-EXP-02: también la tabla tiene su resultado; antes el panel no lo traía (revisión E-28).
    assert de_la_tabla is not None and de_la_tabla.result == _t(
        "explicacion_resultado_intervalos",
        clases=_t("explicacion_clases", n=5),
        amplitud="15",
        desde="30",
        casos=_t("explicacion_casos", n=24),
        frecuencias="[30, 45): 1; [45, 60): 1; [60, 75): 11; [75, 90): 8; [90, 105]: 3",
    )
    # Lo no calculable explica por qué no lo es.
    vacia, _ = analisis.variables[1].results
    assert isinstance(vacia, MeasureNotComputable)
    no_calculable = explanation_view(analisis, 1, 0)
    assert no_calculable is not None and no_calculable.result == vacia.reason


@pytest.mark.parametrize(
    ("variable", "resultado"), [(2, 0), (0, 5), (-1, 0)], ids=["variable", "resultado", "negativa"]
)
def test_una_explicacion_que_no_existe_no_se_inventa(variable: int, resultado: int) -> None:
    analisis = _analisis(["Puntaje", "Facultad"], ["media"])
    assert explanation_view(analisis, variable, resultado) is None
    # La media de Facultad no se admite: no hay cálculo que explicar, sino su motivo.
    assert explanation_view(analisis, 1, 0) is None


# ─────────────────────── el panel «¿Cómo se calculó?» (E-22) ───────────────────────


def _filas(vista: ExplanationView) -> dict[str, str]:
    assert vista.ordering is not None
    return dict(vista.ordering.rows)


def test_el_panel_lleva_el_nombre_y_los_textos_del_catalogo_editable() -> None:
    """RF-EXP-06: nombre, definición y referencia se editan en la base de datos; lo que depende
    del cálculo, la sustitución y el convenio, es el del análisis registrado."""
    analisis = _analisis(["Puntaje"], ["q3", "media"])
    editado = Editorial(
        name="Tercer cuartil (Q3)",
        definition="Definición que ha editado el administrador.",
        reference="Referencia que ha editado el administrador.",
    )
    vista = explanation_view(analisis, 0, 0, editorial={"q3": editado})
    q3 = analisis.variables[0].results[0]
    assert isinstance(q3, MeasureComputed)
    assert vista is not None
    assert (vista.name, vista.definition, vista.reference) == (
        editado.name,
        editado.definition,
        editado.reference,
    )
    assert (vista.substitution, vista.convention) == (
        q3.explanation.substitution,
        q3.explanation.convention,
    )
    # Sin nada editado en el catálogo, los textos con los que se calculó.
    media = explanation_view(analisis, 0, 1, editorial={"q3": editado})
    assert media is not None
    assert (media.name, media.definition) == (
        measure_info("media").label,
        measure_info("media").definition,
    )


def test_el_panel_nombra_el_percentil_con_su_orden() -> None:
    analisis = _analisis(["Puntaje"], ["percentil"], percentiles=[90])
    vista = explanation_view(analisis, 0, 0)
    assert vista is not None
    assert vista.name == _t(
        "medida_con_orden", etiqueta=measure_info("percentil").label, orden="90"
    )


def test_la_formula_se_presenta_en_notacion_matematica() -> None:
    """RF-EXP-02: el MathML del servidor, y el LaTeX al lado para quien quiera copiarlo."""
    vista = explanation_view(_analisis(["Puntaje"], ["q3"]), 0, 0)
    assert vista is not None
    assert vista.formula_mathml is not None
    assert vista.formula_mathml == formula_mathml(vista.formula_latex)


def test_el_tercer_cuartil_muestra_la_posicion_y_los_valores_entre_los_que_interpola() -> None:
    """La comprobación de sentido del E-22: con esto se reproduce el 83.5 a mano."""
    vista = explanation_view(_analisis(["Puntaje"], ["q3"]), 0, 0)
    assert vista is not None and vista.ordering is not None
    assert vista.ordering.title == _t("explicacion_ordenacion")
    assert _filas(vista) == {
        _t("explicacion_posicion"): _t("explicacion_posicion_valor", posicion="18.25"),
        _t("explicacion_valores_interpolados"): _t(
            "explicacion_valores_entre",
            inferior=18,
            valor_inferior="83",
            superior=19,
            valor_superior="85",
        ),
        _t("explicacion_fraccion"): "0.25",
    }
    assert "x₍18₎ = 83" in _filas(vista)[_t("explicacion_valores_interpolados")]
    # Y dice qué habría salido con el tipo 6.
    assert vista.alternative is not None and "84.5" in vista.alternative


def test_una_posicion_exacta_se_dice_sin_interpolacion() -> None:
    """La mediana de cinco edades es la tercera: no hay un segundo valor."""
    vista = explanation_view(_analisis(["Edad"], ["mediana"]), 0, 0)
    assert vista is not None
    assert _filas(vista) == {
        _t("explicacion_posicion"): _t("explicacion_posicion_valor", posicion="3"),
        _t("explicacion_valor_en_posicion"): _t("explicacion_valor_exacto", rango=3, valor="21"),
    }


def test_una_posicion_recortada_dice_por_que() -> None:
    """Tipo 6 con cuatro valores y p = 0.1: h = 0.5, antes de la primera observación."""
    analisis = _analisis(["Únicos"], ["percentil"], percentiles=[10], opciones={"tipoCuartil": 6})
    vista = explanation_view(analisis, 0, 0)
    assert vista is not None
    assert _filas(vista)[_t("explicacion_posicion")] == _t(
        "explicacion_posicion_recortada", formula="0.5", posicion="1"
    )


def test_un_cuartil_ordinal_muestra_la_frecuencia_acumulada_y_su_limite() -> None:
    """RF-EXP-04 en escala ordinal, con el Anexo B.8: «Baja» alcanza 0.25 justo en el límite."""
    vista = explanation_view(_analisis(["Satisfacción"], ["q1"]), 0, 0)
    assert vista is not None and vista.ordering is not None
    assert vista.ordering.title == _t("explicacion_ordenacion_ordinal")
    assert _filas(vista) == {
        _t("explicacion_posicion_ordinal"): "3",
        _t("explicacion_categoria_alcanza"): _t(
            "explicacion_alcanza_valor", categoria="Baja", frecuencia="0.25", orden="0.25"
        ),
        _t("explicacion_limite"): _t(
            "explicacion_limite_valor", categoria="Baja", siguiente="Media"
        ),
    }
    sin_limite = explanation_view(_analisis(["Satisfacción"], ["q3"]), 0, 0)
    assert sin_limite is not None
    assert _t("explicacion_limite") not in _filas(sin_limite)


def test_el_resultado_de_una_tabla_por_valores_son_sus_frecuencias() -> None:
    """RF-EXP-02, en la Tabla 39: la tabla que resulta del cálculo, clase a clase."""
    analisis = _analisis(["Facultad"], ["tabla_frecuencias"])
    vista = explanation_view(analisis, 0, 0)
    assert vista is not None
    assert vista.result == _t(
        "explicacion_resultado_valores",
        clases=_t("explicacion_clases", n=5),
        casos=_t("explicacion_casos", n=24),
        frecuencias=(
            "Administración: 8; Filosofía: 6; Ciencia y Tecnología: 5; Medicina: 3; Diseño: 2"
        ),
    )


def test_con_muchas_clases_el_resultado_se_abrevia_y_lo_dice() -> None:
    """RF-EXP-03: veinticinco valores, los veinte primeros y cuántos más."""
    vista = explanation_view(_analisis(["Días"], ["tabla_frecuencias"]), 0, 0)
    assert vista is not None and vista.result is not None
    assert "19: 1" in vista.result and "20: 1" not in vista.result
    assert text("graficos", "enumeracion_abreviada", lista="", resto=5).strip() in vista.result


def test_el_panel_de_los_datos_de_un_grafico_tiene_su_resultado() -> None:
    """RF-EXP-02: el histograma, sus clases; la caja, sus cuartiles, vallados, bigotes y atípicos."""
    histograma, caja = _tarjeta_grafica(_receta_grafica(graficos=["histograma", "caja"])).figures
    assert histograma.explanation is not None
    assert histograma.explanation.result == _t(
        "explicacion_resultado_intervalos",
        clases=_t("explicacion_clases", n=5),
        amplitud="15",
        desde="30",
        casos=_t("explicacion_casos", n=24),
        frecuencias="[30, 45): 1; [45, 60): 1; [60, 75): 11; [75, 90): 8; [90, 105]: 3",
    )
    assert caja.explanation is not None
    assert caja.explanation.result == _t(
        "explicacion_resultado_caja",
        elementos="; ".join(
            _t("explicacion_elemento", nombre=nombre, valor=valor) for nombre, valor in caja.box
        ),
    )
    assert "Tercer cuartil: 83.500" in caja.explanation.result


def test_las_medidas_que_no_ordenan_no_muestran_posicion() -> None:
    analisis = _analisis(["Puntaje"], ["media", "tabla_frecuencias"])
    for resultado in (0, 1):
        vista = explanation_view(analisis, 0, resultado)
        assert vista is not None and vista.ordering is None


def test_el_resumen_del_recalculo_cuenta_las_tarjetas_que_cambian() -> None:
    assert recalculation_summary("convenios", changed=1, total=3) == _t(
        "lienzo_recalculadas_convenios", cambian=1, total=3
    )
    assert recalculation_summary("datos", changed=0, total=2) == _t(
        "lienzo_recalculadas_datos", cambian=0, total=2
    )


# ─────────────────────────────── tarjetas de gráficos (E-21) ───────────────────────────────


def _receta_grafica(
    variables: Sequence[str] = ("Puntaje",),
    graficos: Sequence[str] = ("histograma",),
    *,
    agrupar: bool = False,
    orden: str | None = None,
    variable_orden: str | None = None,
    figuras: Sequence[FigureSettings] = (),
    huella: str = "",
) -> Recipe:
    return Recipe(
        number=1,
        module="graficos",
        variables=tuple(variables),
        measures=(),
        charts=tuple(graficos),
        grouped=agrupar,
        line_order=orden,
        order_variable=variable_orden,
        figures=tuple(figuras),
        fingerprint=huella,
    )


def _tarjeta_grafica(
    receta: Recipe, *, opciones: dict[str, Any] | None = None, **extra: Any
) -> CardView:
    return build_chart_card(
        receta,
        _conjunto(),
        dataset_id=CONJUNTO_ID,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(CalculationOptions.model_validate(opciones or {})),
        labels=ETIQUETAS,
        convention=CONVENIO,
        **extra,
    )


def _del_servicio(**campos: Any) -> Chart:
    """El gráfico que da ``POST /api/v1/charts`` para lo mismo: la única especificación."""
    return chart_response(
        ChartRequest.model_validate({"conjuntoId": CONJUNTO_ID, **campos}), _conjunto()
    )


def test_la_receta_de_graficos_va_y_vuelve_con_lo_que_pide_cu_06() -> None:
    receta = Recipe(
        number=2,
        module="graficos",
        variables=("Puntaje", "Satisfacción"),
        measures=(),
        charts=("lineas", "pastel"),
        grouped=True,
        line_order="variable",
        order_variable="Edad",
        figures=(
            FigureSettings("Puntaje", "lineas", title="Evolución", y_label="Puntos"),
            FigureSettings("Satisfacción", "pastel", group_others=True),
        ),
        fingerprint="b" * 64,
    )
    assert parse_recipe(receta.to_json()) == receta


@pytest.mark.parametrize(
    "cambio",
    [
        {"graficos": []},
        {"graficos": ["radar"]},
        {"medidas": ["media"]},
        {"criterioOrden": "al_azar"},
        {"figuras": [{"variable": "Puntaje", "tipo": "caja", "titulo": None, "etiquetaEjeX": None, "etiquetaEjeY": None, "agruparOtros": False}]},
    ],
    ids=["sin_graficos", "grafico_inexistente", "con_medidas", "orden_inexistente", "figura_de_un_grafico_no_pedido"],
)  # fmt: skip
def test_una_receta_de_graficos_que_no_es_valida_se_rechaza(cambio: dict[str, Any]) -> None:
    valida = json.loads(_receta_grafica().to_json())
    with pytest.raises(CanvasError):
        parse_recipe(json.dumps({**valida, **cambio}))


def test_cada_figura_es_la_especificacion_del_servicio_de_graficos() -> None:
    """RF-GRA-06: la tarjeta no construye figuras, las pide al servicio de ``/api/v1/charts``."""
    receta = _receta_grafica(["Puntaje", "Satisfacción"], ["caja", "lineas"], orden="indice_fila")
    tarjeta = _tarjeta_grafica(receta)
    assert [(f.variable, f.chart) for f in tarjeta.figures] == [
        ("Puntaje", "caja"), ("Puntaje", "lineas"), ("Satisfacción", "caja"), ("Satisfacción", "lineas"),
    ]  # fmt: skip
    for figura in tarjeta.figures:
        campos = {"variable": figura.variable, "tipo": figura.chart}
        if figura.chart == "lineas":
            campos["criterioOrden"] = "indice_fila"
        esperado = _del_servicio(**campos)
        assert figura.specification is not None
        assert json.loads(figura.specification) == esperado.specification
        assert (figura.title, figura.case_count, figura.alt_text) == (
            esperado.title,
            esperado.case_count,
            esperado.alt_text,
        )
        assert figura.warnings == tuple(esperado.warnings)
    # La caja ordinal lleva el aviso de la Tabla 18.
    assert tarjeta.figures[2].warnings and "Escala ordinal" in tarjeta.figures[2].warnings[0]


def test_cada_figura_lleva_el_identificador_de_su_grafico() -> None:
    """RF-OUT-04 y decisión 11: la huella de lo que se pide al servicio de gráficos, con la versión
    de los datos. La exportación lo escribe como el identificador del análisis."""
    receta = _receta_grafica(["Puntaje", "Facultad"], ["histograma"])
    puntaje, facultad = _tarjeta_grafica(receta).figures
    peticion = ChartRequest.model_validate(
        {"conjuntoId": CONJUNTO_ID, "variable": "Puntaje", "tipo": "histograma"}
    )
    assert puntaje.identifier == chart_id(peticion, dataset_modified_at=MODIFICADO)
    # El histograma de Facultad no se ha generado: no hay nada que identificar.
    assert (facultad.error is not None, facultad.identifier) == (True, None)
    assert _tarjeta_grafica(receta).figures[0].identifier == puntaje.identifier
    otro_convenio = _tarjeta_grafica(receta, opciones={"reglaIntervalos": "freedman_diaconis"})
    assert otro_convenio.figures[0].identifier != puntaje.identifier


def test_el_histograma_de_la_tarjeta_usa_los_intervalos_de_la_tabla_38() -> None:
    """La prueba obligatoria del E-21, en la tarjeta: sus datos son la tabla de frecuencias."""
    (figura,) = _tarjeta_grafica(_receta_grafica()).figures
    assert figura.specification is not None
    (traza,) = json.loads(figura.specification)["data"]
    assert traza["x"] == [37.5, 52.5, 67.5, 82.5, 97.5]
    assert traza["width"] == [15.0] * 5
    assert figura.table is not None
    assert [(f.label, f.absolute) for f in figura.table.rows] == [
        (etiqueta, fi) for etiqueta, _, fi, _, _, _ in TABLA_38
    ]
    assert figura.explanation is not None
    assert figura.explanation.definition == measure_info("tabla_frecuencias").definition


def test_barras_y_pastel_de_una_metrica_se_piden_agrupadas_si_se_acepto() -> None:
    receta = _receta_grafica(["Puntaje", "Facultad"], ["barras"], agrupar=True)
    puntaje, facultad = _tarjeta_grafica(receta).figures
    assert puntaje.specification is not None and facultad.specification is not None
    agrupada = _del_servicio(variable="Puntaje", tipo="barras", agruparEnIntervalos=True)
    assert json.loads(puntaje.specification) == agrupada.specification
    categorica = _del_servicio(variable="Facultad", tipo="barras")
    assert json.loads(facultad.specification) == categorica.specification


def test_las_lineas_por_otra_variable_se_ordenan_por_ella() -> None:
    receta = _receta_grafica(["Puntaje"], ["lineas"], orden="variable", variable_orden="Semana")
    (figura,) = _tarjeta_grafica(receta).figures
    esperado = _del_servicio(
        variable="Puntaje", tipo="lineas", criterioOrden="variable", variableOrden="Semana"
    )
    assert figura.specification is not None
    assert json.loads(figura.specification) == esperado.specification
    (traza,) = json.loads(figura.specification)["data"]
    assert traza["y"] == list(reversed(anexo_b.B1_PUNTAJE))
    # Sus datos son los puntos tal cual: tabla sin explicación, porque no se calcula nada.
    assert (figura.table, figura.box, figura.explanation) == (None, (), None)
    assert figura.series is not None
    assert (figura.series.x_heading, figura.series.y_heading) == ("Semana", "Puntaje")
    assert figura.series.rows == tuple(
        (str(semana), str(puntaje)) for semana, puntaje in zip(traza["x"], traza["y"], strict=True)
    )
    assert (figura.series.total, figura.series.note) == (24, None)
    assert figura.data_label == figura.series.label == _t("grafico_serie_titulo")


def test_la_tabla_de_las_lineas_por_filas_dice_los_casos_sin_valor() -> None:
    """RNF-ACC-05: la tabla tiene una fila por caso, como el eje, y el hueco de la línea es una
    celda que lo dice, no una vacía que no se distingue de un error."""
    receta = _receta_grafica(["Satisfacción"], ["lineas"], orden="indice_fila")
    (figura,) = _tarjeta_grafica(receta).figures
    assert figura.series is not None
    assert figura.series.x_heading == text("graficos", "eje_caso")
    assert figura.series.rows[3:6] == (
        ("4", "Baja"),
        ("5", _t("grafico_serie_sin_valor")),
        ("6", "Alta"),
    )
    assert figura.series.total == len(anexo_b.B8_SATISFACCION)


def test_con_mas_de_1000_puntos_la_tabla_de_las_lineas_muestra_los_1000_primeros_y_lo_dice() -> (
    None
):
    """RNF-ACC-05 con miles de puntos. Criterio: el de los marcadores del gráfico de líneas
    (``MARKERS_UP_TO``). Hasta 1000 puntos la figura marca cada uno y la tabla los lista todos; con
    más, la figura ya no los distingue, y una tabla con todos no se podría leer en la pantalla ni en
    el PDF, que la repite (10 000 filas, 257 páginas). Se listan los 1000 primeros en el orden del
    eje, y la nota dice cuántos hay y dónde están todos."""
    variables = {
        **_conjunto(),
        "Serie": type_variable("Serie", [float(i % 97) for i in range(1500)]),
    }
    receta = _receta_grafica(["Serie"], ["lineas"], orden="indice_fila")
    (figura,) = build_chart_card(
        receta,
        variables,
        dataset_id=CONJUNTO_ID,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(CalculationOptions()),
        labels=ETIQUETAS,
        convention=CONVENIO,
    ).figures
    assert figura.series is not None
    assert len(figura.series.rows) == 1000
    assert figura.series.rows[-1] == ("1000", str(999 % 97))
    assert figura.series.total == 1500
    assert figura.series.note == _t("grafico_serie_abreviada", mostrados=1000, total=1500)


def test_un_grafico_sin_valores_que_representar_no_genera_la_tarjeta() -> None:
    """CU-06 E1: «el sistema lo indica y no genera la tarjeta» (decisión 7 del E-28).

    Esta prueba fijaba lo contrario: la tarjeta se añadía con el motivo en lugar del gráfico, y con
    los demás gráficos. La decisión 7 sigue la letra del caso de uso: la tarjeta no se genera, y se
    dice por qué como cualquier otra petición del lienzo que no se puede atender. Tampoco con los
    gráficos que sí se podían dibujar: una tarjeta pide todos sus gráficos para todas sus variables,
    y no puede quedarse con una parte. Al recalcular una tarjeta que ya está en el lienzo, en cambio,
    la figura que deja de poder generarse dice por qué en su lugar (RF-TIP-04): esa tarjeta existe.
    """
    receta = _receta_grafica(["Vacía", "Puntaje"], ["histograma"])
    tarjeta = _tarjeta_grafica(receta)
    vacia, puntaje = tarjeta.figures
    assert (vacia.specification, vacia.table) == (None, None)
    assert vacia.error is not None and vacia.error.lower().startswith(NO_VALID_DATA[:10].lower())
    assert puntaje.error is None and puntaje.specification is not None
    assert chart_refusal(tarjeta) == _t(
        "lienzo_tarjeta_no_anadida",
        motivos=_t("lienzo_grafico_no_generado", titulo=vacia.title, motivo=vacia.error),
    )
    todos = _tarjeta_grafica(_receta_grafica(["Vacía"], ["histograma", "caja"]))
    motivos = " ".join(
        _t("lienzo_grafico_no_generado", titulo=figura.title, motivo=figura.error)
        for figura in todos.figures
    )
    assert chart_refusal(todos) == _t("lienzo_tarjeta_no_anadida", motivos=motivos)
    assert chart_refusal(_tarjeta_grafica(_receta_grafica(graficos=["histograma", "caja"]))) is None


def test_la_caja_de_la_tarjeta_presenta_los_valores_de_la_tabla_37() -> None:
    (figura,) = _tarjeta_grafica(_receta_grafica(graficos=["caja"])).figures
    filas = dict(figura.box)
    assert filas[ETIQUETAS["q1"]] == "68.000"
    assert filas[ETIQUETAS["q3"]] == "83.500"
    assert filas[text("graficos", "vallado_inferior")] == "44.750"
    assert filas[text("graficos", "vallado_superior")] == "106.750"
    assert filas[text("graficos", "atipicos")] == "32.000"


def test_el_pastel_de_mas_de_ocho_sectores_advierte_y_ofrece_reunir_otros() -> None:
    """CU-06 3b y Tabla 18."""
    (sin_reunir,) = _tarjeta_grafica(_receta_grafica(["Carrera"], ["pastel"])).figures
    assert (sin_reunir.offers_others, sin_reunir.groups_others) == (True, False)
    assert any("más de 8" in aviso for aviso in sin_reunir.warnings)
    ajustes = FigureSettings("Carrera", "pastel", group_others=True)
    receta = _receta_grafica(["Carrera"], ["pastel"], figuras=[ajustes])
    (reunido,) = _tarjeta_grafica(receta).figures
    assert (reunido.offers_others, reunido.groups_others) == (False, True)
    assert reunido.specification is not None
    (traza,) = json.loads(reunido.specification)["data"]
    assert len(traza["labels"]) == 8
    # En un pastel de pocas categorías no hay nada que reunir.
    (facultad,) = _tarjeta_grafica(_receta_grafica(["Facultad"], ["pastel"])).figures
    assert (facultad.offers_others, facultad.groups_others) == (False, False)


def test_el_titulo_y_los_ejes_ajustados_van_a_la_especificacion() -> None:
    """RF-GRA-07 y CU-06 paso 6: lo ajustado lo escribe el servicio en la figura."""
    ajustes = FigureSettings("Puntaje", "histograma", title="Puntajes del curso", x_label="Puntos")
    (figura,) = _tarjeta_grafica(_receta_grafica(figuras=[ajustes])).figures
    esperado = _del_servicio(
        variable="Puntaje", tipo="histograma", titulo="Puntajes del curso", etiquetaEjeX="Puntos"
    )
    assert figura.specification is not None
    assert json.loads(figura.specification) == esperado.specification
    assert (figura.title, figura.x_label, figura.y_label) == (
        "Puntajes del curso",
        "Puntos",
        esperado.y_label,
    )
    assert figura.settings == ajustes


@pytest.mark.parametrize(
    ("grafico", "opciones", "cambia"),
    [
        ("histograma", {"reglaIntervalos": "freedman_diaconis"}, True),
        ("histograma", {"tipoCuartil": 6}, False),
        ("histograma", {"decimales": 1}, False),
        ("caja", {"decimales": 1}, True),
        ("caja", {"criterioAtipicos": "desactivado"}, True),
    ],
    ids=["intervalos_en_histograma", "cuartil_en_histograma", "decimales_en_histograma", "decimales_en_caja", "atipicos_en_caja"],
)  # fmt: skip
def test_la_tarjeta_de_graficos_se_marca_solo_si_el_convenio_cambia_sus_figuras(
    grafico: str, opciones: dict[str, Any], cambia: bool
) -> None:
    antes = _tarjeta_grafica(_receta_grafica(graficos=[grafico]))
    despues = _tarjeta_grafica(
        _receta_grafica(graficos=[grafico], huella=antes.recipe.fingerprint),
        opciones=opciones,
        reason="convenios",
    )
    assert despues.changed is cambia
    assert (despues.notice is not None) is cambia


def test_la_caja_ordinal_de_la_tarjeta_no_tiene_vallados_ni_atipicos() -> None:
    """Tabla 18 y Anexo A.5: cuartiles de tipo 1 y bigotes en las categorías extremas."""
    (figura,) = _tarjeta_grafica(_receta_grafica(["Satisfacción"], ["caja"])).figures
    assert [etiqueta for etiqueta, _ in figura.box] == [
        ETIQUETAS["q1"],
        ETIQUETAS["mediana"],
        ETIQUETAS["q3"],
        _t("caja_bigote_inferior"),
        _t("caja_bigote_superior"),
    ]
    esperado = _del_servicio(variable="Satisfacción", tipo="caja").data
    assert isinstance(esperado, OrdinalBoxPlotResult)
    assert list(dict(figura.box).values()) == [
        esperado.q1,
        esperado.median,
        esperado.q3,
        esperado.lower_whisker,
        esperado.upper_whisker,
    ]
    assert figura.explanation is not None
    assert figura.explanation.definition == esperado.explanation.definition
    # RF-EXP-02: el resultado es lo que dibuja la caja (antes no lo traía, revisión E-28).
    assert figura.explanation.result == _t(
        "explicacion_resultado_caja",
        elementos="; ".join(
            _t("explicacion_elemento", nombre=nombre, valor=valor) for nombre, valor in figura.box
        ),
    )


def test_sin_deteccion_de_atipicos_la_caja_no_presenta_vallados() -> None:
    """RF-GRA-05: sin vallados, los bigotes llegan al mínimo y al máximo observados."""
    receta = _receta_grafica(graficos=["caja"])
    (figura,) = _tarjeta_grafica(receta, opciones={"criterioAtipicos": "desactivado"}).figures
    filas = dict(figura.box)
    assert text("graficos", "vallado_inferior") not in filas
    assert text("graficos", "atipicos") not in filas
    assert (filas[_t("caja_bigote_inferior")], filas[_t("caja_bigote_superior")]) == (
        "32.000",
        "95.000",
    )
    (sin_atipicos,) = _tarjeta_grafica(
        _receta_grafica(["Edad"], ["caja"])
    ).figures  # 19 a 23: ninguno fuera de los vallados
    assert dict(sin_atipicos.box)[text("graficos", "atipicos")] == _t("caja_sin_atipicos")


def test_un_grafico_que_la_tabla_18_no_admite_lo_explica_en_su_figura() -> None:
    """RF-GRA-02: si la escala cambia después de pedirlo, la figura da el motivo del núcleo."""
    receta = _receta_grafica(["Facultad", "Puntaje"], ["histograma"])
    facultad, puntaje = _tarjeta_grafica(receta).figures
    with pytest.raises(ApiError) as rechazo:
        _del_servicio(variable="Facultad", tipo="histograma")
    assert facultad.error == rechazo.value.details[0].message
    assert facultad.title == text("graficos", "titulo_histograma", variable="Facultad")
    assert (facultad.specification, facultad.alt_text, facultad.case_count) == (None, None, None)
    assert puntaje.error is None
    # La tarjeta declara el motor con el que se dibujó lo que sí se ha dibujado.
    assert _tarjeta_grafica(receta).engine_version == ENGINE_VERSION
    (sola,) = _tarjeta_grafica(_receta_grafica(["Facultad"], ["histograma"])).figures
    assert _tarjeta_grafica(_receta_grafica(["Facultad"], ["histograma"])).engine_version is None
    assert sola.error is not None


def test_las_lineas_sin_su_variable_de_orden_lo_dicen_en_su_figura() -> None:
    receta = _receta_grafica(["Puntaje"], ["lineas"], orden="variable")
    (figura,) = _tarjeta_grafica(receta).figures
    assert figura.error == text("validacion", "variable_orden_requerida")


def test_una_variable_que_ya_no_esta_se_retira_de_la_tarjeta_de_graficos() -> None:
    receta = _receta_grafica(["Puntaje", "Borrada"], ["histograma", "caja"])
    tarjeta = _tarjeta_grafica(receta)
    assert tarjeta.absent == ("Borrada",)
    assert [(f.variable, f.chart) for f in tarjeta.figures] == [
        ("Puntaje", "histograma"),
        ("Puntaje", "caja"),
    ]
    assert tarjeta.recipe.variables == ("Puntaje", "Borrada")


def test_los_ajustes_de_una_figura_sustituyen_a_los_anteriores() -> None:
    receta = _receta_grafica(graficos=["histograma", "caja"])
    assert receta.settings_for("Puntaje", "caja") == FigureSettings("Puntaje", "caja")
    caja = FigureSettings("Puntaje", "caja", title="Caja")
    histograma = FigureSettings("Puntaje", "histograma", x_label="Puntos")
    titulada = receta.with_settings(caja).with_settings(histograma)
    retitulada = titulada.with_settings(FigureSettings("Puntaje", "caja", title="Otra"))
    # Cada figura conserva su lugar en la receta.
    assert retitulada.figures == (FigureSettings("Puntaje", "caja", title="Otra"), histograma)
    assert retitulada.settings_for("Puntaje", "caja").title == "Otra"
    # Volver a lo de siempre no deja nada guardado en la receta.
    assert retitulada.with_settings(FigureSettings("Puntaje", "caja")).figures == (histograma,)


def test_un_rotulo_igual_al_automatico_no_se_guarda_en_la_receta() -> None:
    """El formulario llega prellenado: lo que no se cambia sigue siendo automático, y seguirá al
    nombre y a la unidad de la variable si cambian."""
    ajustes = FigureSettings(
        "Puntaje",
        "histograma",
        title="Histograma de Puntaje",
        x_label="Puntos",
        y_label="Frecuencia absoluta",
    )
    otra = FigureSettings("Borrada", "histograma", title="Se conserva")
    receta = _receta_grafica(["Puntaje", "Borrada"], figuras=[ajustes, otra])
    tarjeta = _tarjeta_grafica(receta)
    (figura,) = tarjeta.figures
    assert figura.settings == FigureSettings("Puntaje", "histograma", x_label="Puntos")
    assert tarjeta.recipe.figures == (figura.settings, otra)
    assert (figura.title, figura.x_label, figura.y_label) == (
        "Histograma de Puntaje",
        "Puntos",
        "Frecuencia absoluta",
    )
    # Con todo automático, la figura no deja nada en la receta.
    automatica = FigureSettings("Puntaje", "histograma", title="Histograma de Puntaje")
    sola = _tarjeta_grafica(_receta_grafica(figuras=[automatica]))
    assert sola.recipe.figures == ()


def test_una_tarjeta_de_graficos_sin_datos_conserva_lo_que_pidio() -> None:
    """Sin datos o con un fallo, la receta sigue viajando entera para recalcularla después."""
    ajustes = FigureSettings("Puntaje", "lineas", title="Evolución")
    receta = _receta_grafica(graficos=["lineas"], orden="indice_fila", figuras=[ajustes])
    tarjeta = build_card(receta, None, labels=ETIQUETAS, convention=CONVENIO, without_data=True)
    assert tarjeta.recipe.charts == ("lineas",)
    assert (tarjeta.recipe.line_order, tarjeta.recipe.figures) == ("indice_fila", (ajustes,))
    assert tarjeta.figures == ()
