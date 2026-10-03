"""Prueba de normalidad: de la petición a los resultados por variable (Anexo A.8, ERS v1.8).

El servicio no calcula nada: pide cada prueba y el gráfico Q-Q al núcleo y los viste con los
nombres del contrato. Lo que se comprueba aquí es esa traducción: que los números viajan completos
al lado de los presentados, que las pruebas salen en el orden pedido, que una variable que no es
métrica o que no existe se rechaza con su motivo y en su posición, y que la misma petición da la
misma respuesta.

Estas pruebas no necesitan la base de datos.

Escritas antes que la implementación.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.errors import ApiError
from app.schemas.normality import NormalityRequest
from app.services.normality import check_normality_request, normality_response
from core.models import Scale
from core.normality import NORMALITY_TESTS, normality_test, qq_plot
from core.scales import Typing, type_variable
from core.version import ENGINE_VERSION

ID = "6650a1b2c3d4e5f6a7b8c9d0"

PUNTAJE = type_variable(
    "Puntaje",
    (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip
CON_HUECOS = type_variable("Con huecos", (62, None, 71, 68, 85, None, 74, 79, 91, 68))
CONSTANTE = type_variable("Constante", (4,) * 12)
FACULTAD = type_variable(
    "Facultad",
    ("Administración", "Filosofía", "Ciencia y Tecnología", "Administración", "Medicina", "Diseño"),
)
SATISFACCION = type_variable(
    "Satisfacción",
    ("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja"),
    Typing(scale=Scale.ORDINAL, categories=("Muy baja", "Baja", "Media", "Alta", "Muy alta")),
)
VARIABLES = {t.variable.name: t for t in (PUNTAJE, CON_HUECOS, CONSTANTE, FACULTAD, SATISFACCION)}


def _peticion(**campos: Any) -> NormalityRequest:
    return NormalityRequest.model_validate(
        {"conjuntoId": ID, "variables": ["Puntaje"], "pruebas": ["shapiro_wilk"], **campos}
    )


def _rechazo(peticion: NormalityRequest) -> list[dict[str, Any]]:
    with pytest.raises(ApiError) as error:
        check_normality_request(peticion, VARIABLES)
    assert (error.value.status_code, error.value.code) == (422, "validacion")
    return [detalle.model_dump(by_alias=True) for detalle in error.value.details]


# ─────────────────────────────── la petición ───────────────────────────────


@pytest.mark.parametrize("campo", ["variables", "pruebas"])
def test_la_peticion_exige_al_menos_una_variable_y_una_prueba(campo: str) -> None:
    with pytest.raises(ValidationError):
        _peticion(**{campo: []})


def test_la_peticion_no_admite_pruebas_que_no_existen() -> None:
    with pytest.raises(ValidationError):
        _peticion(pruebas=["jarque_bera"])


@pytest.mark.parametrize(
    "campos",
    [{"variables": ["Puntaje", "Puntaje"]}, {"pruebas": ["shapiro_wilk", "shapiro_wilk"]}],
)
def test_la_peticion_no_admite_repeticiones(campos: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="valor_repetido"):
        _peticion(**campos)


def test_los_decimales_de_presentacion_van_de_0_a_10_y_por_defecto_son_3() -> None:
    assert _peticion().decimals == 3
    for decimales in (-1, 11):
        with pytest.raises(ValidationError):
            _peticion(decimales=decimales)


# ─────────────────────────────── los rechazos ───────────────────────────────


def test_una_variable_que_no_existe_se_rechaza_en_su_posicion() -> None:
    (detalle,) = _rechazo(_peticion(variables=["Puntaje", "Edad"]))
    assert (detalle["ubicacion"], detalle["tipo"]) == (
        ["body", "variables", 1],
        "variable_inexistente",
    )


def test_una_variable_que_no_es_metrica_se_rechaza_con_el_motivo_de_la_matriz() -> None:
    """Corrección por construcción: la normal es una distribución de valores, no de categorías."""
    detalles = _rechazo(_peticion(variables=["Facultad", "Puntaje", "Satisfacción"]))
    assert [(d["ubicacion"], d["columna"], d["tipo"]) for d in detalles] == [
        (["body", "variables", 0], "Facultad", "medida_no_admitida"),
        (["body", "variables", 2], "Satisfacción", "medida_no_admitida"),
    ]
    assert "«Facultad» es nominal" in detalles[0]["mensaje"]
    assert "distribución normal" in detalles[0]["mensaje"]
    assert "«Satisfacción» es ordinal" in detalles[1]["mensaje"]


def test_una_peticion_correcta_no_se_rechaza() -> None:
    check_normality_request(_peticion(variables=["Puntaje", "Con huecos"]), VARIABLES)


# ─────────────────────────────── los resultados ───────────────────────────────


def test_cada_prueba_trae_lo_que_da_el_nucleo_completo_y_en_el_orden_pedido() -> None:
    pedidas = ["kolmogorov_smirnov", "shapiro_wilk", "anderson_darling"]
    respuesta = normality_response(_peticion(pruebas=pedidas), VARIABLES)
    assert (respuesta.dataset_id, respuesta.engine_version) == (ID, ENGINE_VERSION)
    (variable,) = respuesta.variables
    assert variable.variable == "Puntaje"
    assert [resultado.test for resultado in variable.results] == pedidas
    for resultado in variable.results:
        nucleo = normality_test(PUNTAJE.variable, resultado.test)
        assert resultado.name == nucleo.label
        assert resultado.symbol == nucleo.statistic_symbol
        assert resultado.statistic == nucleo.statistic
        assert resultado.adjusted_statistic == nucleo.adjusted_statistic
        assert resultado.p_value == nucleo.p_value
        assert resultado.alpha == nucleo.alpha == 0.05
        assert resultado.rejects_normality is nucleo.rejects_normality
        assert resultado.conclusion == nucleo.conclusion
        assert resultado.recommended is nucleo.recommended
        assert (resultado.valid_n, resultado.missing_n) == (24, 0)
        assert (resultado.mean, resultado.std_dev) == (nucleo.mean, nucleo.std_dev)
        assert resultado.warnings == list(nucleo.warnings)
        assert resultado.not_computable_reason is None
        assert resultado.explanation.substitution == nucleo.explanation.substitution
        assert resultado.explanation.formula_latex == nucleo.explanation.formula_latex
        assert resultado.explanation.convention == nucleo.explanation.convention
        assert resultado.explanation.reference == nucleo.explanation.reference
        assert resultado.engine_version == ENGINE_VERSION


def test_los_valores_presentados_usan_los_decimales_pedidos() -> None:
    """Anexo B.9: W = 0.91648…, p = 0.04886… del Puntaje del Anexo B.1."""
    (resultado,) = normality_response(_peticion(), VARIABLES).variables[0].results
    assert (resultado.presented_statistic, resultado.presented_p_value) == ("0.916", "0.049")
    (resultado,) = normality_response(_peticion(decimales=6), VARIABLES).variables[0].results
    assert (resultado.presented_statistic, resultado.presented_p_value) == ("0.916482", "0.048860")


def test_un_valor_p_que_con_los_decimales_se_leeria_cero_va_en_notacion_cientifica() -> None:
    (resultado,) = normality_response(_peticion(decimales=1), VARIABLES).variables[0].results
    assert resultado.presented_p_value == "4.9 × 10⁻²"


def test_las_recomendadas_de_cada_variable_son_las_del_acta_para_su_n() -> None:
    respuesta = normality_response(
        _peticion(variables=["Puntaje", "Con huecos"], pruebas=list(NORMALITY_TESTS)), VARIABLES
    )
    puntaje, con_huecos = respuesta.variables
    assert puntaje.recommended_tests == ["shapiro_wilk"]
    assert con_huecos.recommended_tests == ["shapiro_wilk"]
    assert [r.recommended for r in puntaje.results] == [False, False, True]
    assert all(r.warnings for r in puntaje.results if not r.recommended)


def test_los_valores_omitidos_no_entran_y_se_cuentan() -> None:
    respuesta = normality_response(_peticion(variables=["Con huecos"]), VARIABLES)
    (resultado,) = respuesta.variables[0].results
    assert (resultado.valid_n, resultado.missing_n) == (8, 2)


def test_una_prueba_no_calculable_dice_por_que_y_no_trae_numeros() -> None:
    respuesta = normality_response(
        _peticion(variables=["Constante"], pruebas=list(NORMALITY_TESTS)), VARIABLES
    )
    (variable,) = respuesta.variables
    for resultado in variable.results:
        assert resultado.not_computable_reason
        assert resultado.statistic is resultado.p_value is resultado.rejects_normality is None
        assert resultado.presented_statistic is resultado.presented_p_value is None
        assert resultado.conclusion == ""
        assert resultado.explanation.substitution
    assert variable.qq is None


def test_el_grafico_q_q_es_el_del_nucleo() -> None:
    (variable,) = normality_response(_peticion(), VARIABLES).variables
    nucleo = qq_plot(PUNTAJE.variable)
    assert nucleo is not None and variable.qq is not None
    assert variable.qq.theoretical == list(nucleo.theoretical)
    assert variable.qq.observed == list(nucleo.observed)
    assert (variable.qq.intercept, variable.qq.slope) == (nucleo.intercept, nucleo.slope)
    assert (variable.qq.line_x, variable.qq.line_y) == (list(nucleo.line_x), list(nucleo.line_y))
    assert variable.qq.explanation.substitution == nucleo.explanation.substitution
    assert variable.qq.explanation.formula_latex == nucleo.explanation.formula_latex
    assert variable.qq.explanation.reference == nucleo.explanation.reference


def test_la_misma_peticion_da_la_misma_respuesta() -> None:
    peticion = _peticion(variables=["Puntaje", "Con huecos"], pruebas=list(NORMALITY_TESTS))
    primera = normality_response(peticion, VARIABLES).model_dump_json()
    assert all(
        normality_response(peticion, VARIABLES).model_dump_json() == primera for _ in range(20)
    )
