"""La tarjeta de la prueba de normalidad en el lienzo, con su gráfico Q-Q (Anexo A.8, ERS v1.8).

Petición del solicitante en la reunión de avance del 30 de septiembre de 2026: un tipo de cálculo
más, por variable, en el que lo importante es el valor p, con el gráfico Q-Q como ayuda.

La tarjeta no calcula nada: presenta lo que da el servicio de ``POST /api/v1/normality`` para lo
que pide su receta, y su figura Q-Q es una especificación de Plotly construida en el servidor con
los puntos y la recta que ya dio el núcleo (RF-GRA-06). Lo que se comprueba aquí:

- la receta va y vuelve sin perder nada, y una receta que no es de normalidad no lleva pruebas;
- cada valor es el texto que presenta la interfaz, con los decimales del convenio;
- cada prueba tiene su explicación, y el gráfico Q-Q, la suya (regla invariable 2);
- lo que no se puede calcular, o una variable que ha dejado de ser métrica, dice por qué;
- la huella dice si un recálculo ha cambiado algo.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from app.resources import anexo_b, text
from app.schemas.common import CalculationOptions
from app.schemas.normality import NormalityRequest
from app.services.canvas import (
    QQ_CHART,
    CanvasError,
    CardView,
    Recipe,
    build_normality_card,
    parse_recipe,
)
from app.services.charts import PALETTE, qq_chart
from app.services.conventions import Conventions
from app.services.exports import CardExport, card_explanations
from app.services.normality import normality_id, normality_response
from core.catalog import measure_info
from core.models import Scale
from core.scales import TypedVariable, Typing, type_variable
from core.version import ENGINE_VERSION

CONJUNTO_ID = "0123456789abcdef01234567"
MODIFICADO = datetime(2026, 9, 30, 10, 0, tzinfo=UTC)
TRES = ("anderson_darling", "kolmogorov_smirnov", "shapiro_wilk")


def _conjunto() -> dict[str, TypedVariable]:
    variables = [
        type_variable("Puntaje", anexo_b.B1_PUNTAJE),
        type_variable("Facultad", anexo_b.B1_FACULTAD),
        type_variable("Constante", [4] * 12),
        type_variable("Con huecos", [62, None, 71, 68, 85, None, 74, 79, 91, 68]),
    ]
    return {variable.variable.name: variable for variable in variables}


def _receta(
    variables: tuple[str, ...] = ("Puntaje",),
    pruebas: tuple[str, ...] = TRES,
    *,
    huella: str = "",
) -> Recipe:
    return Recipe(
        number=3,
        module="normalidad",
        variables=variables,
        measures=(),
        tests=pruebas,
        fingerprint=huella,
    )


def _tarjeta(
    receta: Recipe,
    *,
    conjunto: dict[str, TypedVariable] | None = None,
    decimales: int = 3,
    **opciones: Any,
) -> CardView:
    conventions = Conventions(options=CalculationOptions.model_validate({"decimales": decimales}))
    return build_normality_card(
        receta,
        _conjunto() if conjunto is None else conjunto,
        dataset_id=CONJUNTO_ID,
        dataset_modified_at=MODIFICADO,
        conventions=conventions,
        **opciones,
    )


def _servicio(variables: list[str], pruebas: tuple[str, ...] = TRES, decimales: int = 3) -> Any:
    peticion = NormalityRequest.model_validate(
        {
            "conjuntoId": CONJUNTO_ID,
            "variables": variables,
            "pruebas": list(pruebas),
            "decimales": decimales,
        }
    )
    return normality_response(peticion, _conjunto())


# ─────────────────────────────── la receta ───────────────────────────────


def test_la_receta_de_normalidad_va_y_vuelve_con_sus_pruebas() -> None:
    receta = _receta(
        ("Puntaje", "Con huecos"), ("shapiro_wilk", "anderson_darling"), huella="c" * 64
    )
    assert parse_recipe(receta.to_json()) == receta
    assert json.loads(receta.to_json())["pruebas"] == ["shapiro_wilk", "anderson_darling"]


def test_las_recetas_de_los_demas_modulos_se_escriben_como_antes() -> None:
    """Las recetas que ya están en una pantalla abierta siguen leyéndose igual."""
    receta = Recipe(number=1, module="descriptivos", variables=("Puntaje",), measures=("media",))
    assert "pruebas" not in json.loads(receta.to_json())


@pytest.mark.parametrize(
    "cambio",
    [{"pruebas": []}, {"pruebas": ["jarque_bera"]}, {"medidas": ["media"]}, {"graficos": ["caja"]}, {"variables": []}],
    ids=["sin_pruebas", "prueba_inexistente", "con_medidas", "con_graficos", "sin_variables"],
)  # fmt: skip
def test_una_receta_de_normalidad_que_no_es_valida_se_rechaza(cambio: dict[str, Any]) -> None:
    valida = json.loads(_receta().to_json())
    with pytest.raises(CanvasError):
        parse_recipe(json.dumps({**valida, **cambio}))


def test_solo_una_receta_de_normalidad_lleva_pruebas() -> None:
    otra = json.loads(
        Recipe(
            number=1, module="descriptivos", variables=("Puntaje",), measures=("media",)
        ).to_json()
    )
    with pytest.raises(CanvasError):
        parse_recipe(json.dumps({**otra, "pruebas": ["shapiro_wilk"]}))


# ─────────────────────────────── la tarjeta ───────────────────────────────


def test_el_titulo_nombra_el_tipo_de_calculo_y_las_variables() -> None:
    tarjeta = _tarjeta(_receta(("Puntaje", "Con huecos")))
    assert tarjeta.title == text(
        "pantalla",
        "tarjeta_titulo",
        modulo=text("pantalla", "modulo_normalidad"),
        variables="Puntaje, Con huecos",
    )
    assert tarjeta.engine_version == ENGINE_VERSION


def test_el_criterio_de_la_tarjeta_es_el_de_las_pruebas() -> None:
    """La base de la varianza del criterio no interviene: la desviación típica es siempre la
    muestral, y el nivel de significación, el del acta."""
    tarjeta = _tarjeta(_receta(), decimales=4)
    assert tarjeta.convention == text("pantalla", "normalidad_criterio", decimales=4)


def test_cada_prueba_presenta_lo_que_da_el_servicio_de_normalidad_en_el_orden_pedido() -> None:
    pedidas = ("shapiro_wilk", "kolmogorov_smirnov", "anderson_darling")
    tarjeta = _tarjeta(_receta(pruebas=pedidas))
    (bloque,) = tarjeta.normality
    (esperado,) = _servicio(["Puntaje"], pedidas).variables
    assert (bloque.name, bloque.valid_n, bloque.missing_n) == ("Puntaje", 24, 0)
    assert [fila.key for fila in bloque.rows] == list(pedidas)
    for fila, resultado in zip(bloque.rows, esperado.results, strict=True):
        assert fila.statistic == f"{resultado.symbol} = {resultado.presented_statistic}"
        assert fila.p_value == resultado.presented_p_value
        assert fila.rejects is resultado.rejects_normality
        assert fila.recommended is resultado.recommended
        assert fila.warnings == tuple(resultado.warnings)
        assert fila.reason is None
    sw = bloque.rows[0]
    assert (sw.statistic, sw.p_value, sw.verdict) == (
        "W = 0.916",
        "0.049",
        text("pantalla", "normalidad_rechaza"),
    )
    assert bloque.rows[2].verdict == text("pantalla", "normalidad_no_rechaza")


def test_la_cabecera_de_cada_variable_dice_n_la_media_y_la_desviacion_tipica() -> None:
    (bloque,) = _tarjeta(_receta()).normality
    assert (bloque.mean, bloque.std_dev) == ("74.125", "13.245")
    assert bloque.recommended == (measure_info("shapiro_wilk").label,)


def test_los_decimales_del_convenio_cambian_lo_presentado_y_la_huella() -> None:
    receta = _receta()
    con_tres = _tarjeta(receta)
    con_seis = _tarjeta(con_tres.recipe, decimales=6)
    assert con_seis.normality[0].rows[2].p_value == "0.048860"
    assert con_seis.changed
    assert not _tarjeta(con_tres.recipe).changed


def test_cada_prueba_tiene_su_explicacion_con_la_conclusion_como_resultado() -> None:
    (bloque,) = _tarjeta(_receta()).normality
    (esperado,) = _servicio(["Puntaje"]).variables
    for fila, resultado in zip(bloque.rows, esperado.results, strict=True):
        explicacion = fila.explanation
        assert explicacion.substitution == resultado.explanation.substitution
        assert explicacion.formula_latex == resultado.explanation.formula_latex
        assert explicacion.formula_mathml is not None
        assert explicacion.result == resultado.conclusion
        assert explicacion.name == resultado.name


def test_el_grafico_q_q_es_una_figura_de_la_tarjeta_con_sus_puntos_y_su_explicacion() -> None:
    tarjeta = _tarjeta(_receta())
    (bloque,) = tarjeta.normality
    assert bloque.figure_index == 0
    (figura,) = tarjeta.figures
    (esperado,) = _servicio(["Puntaje"]).variables
    grafico = qq_chart(_conjunto()["Puntaje"].variable, esperado.qq, decimals=3)
    assert (figura.variable, figura.chart, figura.adjustable) == ("Puntaje", QQ_CHART, False)
    assert figura.specification is not None
    assert json.loads(figura.specification) == grafico.specification
    assert (figura.title, figura.case_count, figura.alt_text) == (
        grafico.title,
        24,
        grafico.alt_text,
    )
    assert figura.series is not None and figura.series.total == 24
    assert figura.explanation is not None
    assert figura.explanation.substitution == esperado.qq.explanation.substitution


def test_la_figura_q_q_dibuja_los_puntos_y_la_recta_que_dio_el_nucleo_sin_calcular_nada() -> None:
    (esperado,) = _servicio(["Puntaje"]).variables
    grafico = qq_chart(_conjunto()["Puntaje"].variable, esperado.qq, decimals=3)
    puntos, recta = grafico.specification["data"]
    assert (puntos["x"], puntos["y"]) == (esperado.qq.theoretical, esperado.qq.observed)
    assert (recta["x"], recta["y"]) == (esperado.qq.line_x, esperado.qq.line_y)
    assert puntos["marker"]["color"] == PALETTE[0]
    assert grafico.specification["layout"]["title"]["text"] == text(
        "graficos", "titulo_qq", variable="Puntaje"
    )
    assert grafico.specification["layout"]["template"]
    assert "74.125" in grafico.alt_text and "13.245" in grafico.alt_text


def test_una_prueba_no_calculable_dice_por_que_y_sin_variacion_no_hay_grafico() -> None:
    tarjeta = _tarjeta(_receta(("Constante",)))
    (bloque,) = tarjeta.normality
    for fila in bloque.rows:
        assert fila.reason
        assert (fila.statistic, fila.p_value, fila.rejects) == (None, None, None)
        assert fila.explanation.result == fila.reason
    assert (bloque.figure_index, tarjeta.figures) == (None, ())


def test_una_variable_que_ha_dejado_de_ser_metrica_dice_por_que_y_las_demas_se_calculan() -> None:
    conjunto = _conjunto()
    conjunto["Con huecos"] = type_variable(
        "Con huecos",
        ["62", None, "71", "68", "85", None, "74", "79", "91", "68"],
        Typing(scale=Scale.NOMINAL),
    )
    tarjeta = _tarjeta(_receta(("Con huecos", "Puntaje")), conjunto=conjunto)
    huecos, puntaje = tarjeta.normality
    assert huecos.rejection is not None and "«Con huecos» es nominal" in huecos.rejection
    assert (huecos.rows, huecos.figure_index) == ((), None)
    assert [fila.key for fila in puntaje.rows] == list(TRES)
    assert puntaje.figure_index == 0


def test_una_variable_que_ya_no_esta_en_los_datos_se_dice_en_su_tarjeta() -> None:
    tarjeta = _tarjeta(_receta(("Puntaje", "Edad")))
    assert tarjeta.absent == ("Edad",)
    assert [bloque.name for bloque in tarjeta.normality] == ["Puntaje"]


def test_la_tarjeta_lleva_el_identificador_de_lo_que_presenta() -> None:
    """RF-OUT-04: la prueba no registra un análisis, y como un gráfico, se identifica por la
    huella de su petición y de la versión de los datos."""
    tarjeta = _tarjeta(_receta(("Puntaje", "Con huecos")))
    peticion = NormalityRequest.model_validate(
        {"conjuntoId": CONJUNTO_ID, "variables": ["Puntaje", "Con huecos"], "pruebas": list(TRES)}
    )
    assert tarjeta.identifier == normality_id(peticion, dataset_modified_at=MODIFICADO)
    assert tarjeta.recipe.analysis_id is None


def test_la_exportacion_incluye_la_explicacion_de_cada_prueba_y_del_grafico_q_q() -> None:
    tarjeta = _tarjeta(_receta(pruebas=("shapiro_wilk",)))
    explicadas = list(card_explanations(CardExport(view=tarjeta)))
    assert [(e.variable, e.label) for e in explicadas] == [
        ("Puntaje", tarjeta.normality[0].rows[0].label),
        ("Puntaje", tarjeta.figures[0].data_label),
    ]
