"""Esquemas de la interfaz: correspondencia con el núcleo y presentación de valores (E-12).

Los ejemplos del Anexo B ya comprueban la traducción de resultados corrientes
(``tests/integration/test_contratos.py``). Aquí queda lo que esos datos no ejercitan:
los convenios alternativos, los empates al redondear, las magnitudes extremas y los
resultados sin valor.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum

import pytest

from app.schemas.common import (
    API_BINNING_RULE,
    API_ESTIMATION_TARGET,
    API_SCALE,
    API_VARIANCE_BASE,
    CORE_BINNING_RULE,
    CORE_ESTIMATION_TARGET,
    CORE_SCALE,
    CORE_VARIANCE_BASE,
    CalculationOptions,
    ExplanationBlock,
)
from app.services.presentation import present_number, present_value
from app.services.results import core_options, measure_item
from core import descriptive, position
from core.models import (
    BinningRule,
    CalcOptions,
    EstimatedParameter,
    QuantileType,
    Scale,
    Variable,
    VarianceBasis,
)


def test_las_opciones_por_defecto_de_la_api_son_las_de_la_tabla_17() -> None:
    assert core_options(CalculationOptions.model_validate({})) == CalcOptions()


@pytest.mark.parametrize(
    ("opciones", "esperadas"),
    [
        ({"baseVarianza": "poblacional"}, CalcOptions(variance_basis=VarianceBasis.POPULATION)),
        ({"tipoCuartil": 6}, CalcOptions(quantile_type=QuantileType.TYPE_6)),
        (
            {"reglaIntervalos": "freedman_diaconis"},
            CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS),
        ),
        ({"reglaIntervalos": "manual"}, CalcOptions(binning_rule=BinningRule.MANUAL)),
        ({"criterioAtipicos": "3_ric"}, CalcOptions(outlier_factor=3.0)),
        ({"criterioAtipicos": "desactivado"}, CalcOptions(outlier_factor=None)),
        ({"decimales": 6}, CalcOptions(decimals=6)),
    ],
)
def test_cada_convenio_de_la_api_se_traduce_al_del_nucleo(
    opciones: dict[str, object], esperadas: CalcOptions
) -> None:
    assert core_options(CalculationOptions.model_validate(opciones)) == esperadas


@pytest.mark.parametrize(
    ("hacia_la_api", "hacia_el_nucleo", "enumerado"),
    [
        (API_SCALE, CORE_SCALE, Scale),
        (API_VARIANCE_BASE, CORE_VARIANCE_BASE, VarianceBasis),
        (API_BINNING_RULE, CORE_BINNING_RULE, BinningRule),
        (API_ESTIMATION_TARGET, CORE_ESTIMATION_TARGET, EstimatedParameter),
    ],
)
def test_cada_valor_del_nucleo_tiene_un_nombre_en_la_api_y_vuelve_al_mismo(
    hacia_la_api: Mapping[Enum, Enum], hacia_el_nucleo: Mapping[Enum, Enum], enumerado: type[Enum]
) -> None:
    assert set(hacia_la_api) == set(enumerado)
    assert len(set(hacia_la_api.values())) == len(enumerado)
    for valor in enumerado:
        assert hacia_el_nucleo[hacia_la_api[valor]] is valor


@pytest.mark.parametrize(
    ("valor", "decimales", "presentado"),
    [
        (74.125, 3, "74.125"),
        (1779.0, 3, "1779.000"),
        (24, 3, "24"),
        (0.0, 3, "0.000"),
        (-0.0, 2, "0.00"),
        (0.041666666666666664, 4, "0.0417"),
        # Los empates, hacia fuera del cero, como una hoja de cálculo.
        (72.5, 0, "73"),
        (-72.5, 0, "-73"),
        (0.125, 2, "0.13"),
        # 2.675 no es un empate en binario: vale algo menos.
        (2.675, 2, "2.67"),
        # Fija mentiría: se leería 0 sin serlo, o enseñaría cifras que el doble no guarda.
        (1.5e-160, 3, "1.5 × 10⁻¹⁶⁰"),
        (0.0004, 3, "4 × 10⁻⁴"),
        (1.25e20, 3, "1.25 × 10²⁰"),
    ],
)
def test_un_numero_se_presenta_con_los_decimales_del_convenio(
    valor: float, decimales: int, presentado: str
) -> None:
    assert present_number(valor, decimales) == presentado


def test_una_categoria_y_una_lista_se_presentan_elemento_a_elemento() -> None:
    assert present_value("Alta", 3) == "Alta"
    assert present_value((68.0, 70.0), 3) == ["68.000", "70.000"]
    assert present_value((), 3) == []


def test_una_medida_no_calculable_conserva_su_motivo_y_su_explicacion() -> None:
    """Tabla 41: la varianza muestral de una sola observación no es calculable."""
    varianza = descriptive.variance(Variable("Puntaje", Scale.METRIC, (62.0,)))
    item = measure_item(varianza, 3)
    cuerpo = item.model_dump(by_alias=True)
    assert cuerpo["tipo"] == "no_calculable"
    assert cuerpo["motivo"] == varianza.not_computable_reason
    assert cuerpo["explicacion"]["sustitucion"] == varianza.explanation.substitution
    assert "valor" not in cuerpo


def test_sin_moda_el_valor_es_una_lista_vacia_con_su_advertencia() -> None:
    """RF-CAL-07: sin moda no se devuelve el primer valor."""
    moda = descriptive.mode(Variable("Puntaje", Scale.METRIC, (62.0, 71.0, 68.0)))
    cuerpo = measure_item(moda, 3).model_dump(by_alias=True)
    assert (cuerpo["tipo"], cuerpo["valor"], cuerpo["valorPresentado"]) == ("medida", [], [])
    assert any("Sin moda" in advertencia for advertencia in cuerpo["advertencias"])


# ─────────────── la ordenación de las medidas de posición (E-22, RF-EXP-04) ───────────────

PUNTAJES = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip


def test_la_explicacion_de_un_cuantil_publica_su_posicion_y_sus_valores() -> None:
    """Quien use la interfaz lee lo mismo que muestra el panel: h = 18.25, entre x₍18₎ y x₍19₎."""
    q3 = position.quartile(Variable("Puntaje", Scale.METRIC, PUNTAJES), 3)
    cuerpo = measure_item(q3, 3).model_dump(by_alias=True)
    assert cuerpo["explicacion"]["ordenacion"] == {
        "tipo": "interpolacion",
        "orden": 0.75,
        "posicionFormula": 18.25,
        "posicion": 18.25,
        "rangoInferior": 18,
        "valorInferior": 83.0,
        "rangoSuperior": 19,
        "valorSuperior": 85.0,
        "fraccion": 0.25,
    }


def test_la_explicacion_de_un_cuantil_ordinal_publica_la_frecuencia_que_alcanza_p() -> None:
    """Anexo B.8: el primer cuartil, «Baja», está en el límite con «Media»."""
    satisfaccion = Variable(
        "Satisfacción",
        Scale.ORDINAL,
        ("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta"),
        categories=("Muy baja", "Baja", "Media", "Alta", "Muy alta"),
    )  # fmt: skip
    cuerpo = measure_item(position.quartile(satisfaccion, 1), 3).model_dump(by_alias=True)
    assert cuerpo["explicacion"]["ordenacion"] == {
        "tipo": "ordinal",
        "orden": 0.25,
        "posicion": 3,
        "categoria": "Baja",
        "frecuenciaRelativaAcumulada": 0.25,
        "limiteCon": "Media",
    }


def test_las_medidas_que_no_ordenan_publican_la_ordenacion_nula() -> None:
    media = descriptive.mean(Variable("Puntaje", Scale.METRIC, PUNTAJES))
    assert measure_item(media, 3).model_dump(by_alias=True)["explicacion"]["ordenacion"] is None


def test_una_explicacion_guardada_sin_ordenacion_se_sigue_leyendo() -> None:
    """Las instantáneas de análisis anteriores al E-22 no la llevan (RF-SES-06)."""
    guardada = {
        "definicion": "Valor central.",
        "formulaLatex": "Me",
        "convenio": "Ordenados.",
        "sustitucion": "Me = 73.5",
        "referencia": "Lind, cap. 3.",
        "alternativa": None,
    }
    assert ExplanationBlock.model_validate(guardada).quantile_step is None
