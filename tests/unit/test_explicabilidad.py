"""Registro de explicabilidad: ninguna medida del catálogo se explica a medias (E-08, PR-2).

La prueba central recorre **todas** las medidas del catálogo, cada una en varios
escenarios —convenio por defecto, convenio alternativo, escala ordinal o nominal,
datos insuficientes—, y falla si alguna explicación trae un campo obligatorio sin
contenido. «Sin contenido» incluye un marcador como «—»: formalmente no está
vacío, pero no explica nada.

Si se añade una medida al catálogo sin darle escenarios aquí, la primera prueba
lo detecta.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Protocol

import pytest

from core.boxplot import box_plot, ordinal_box_plot
from core.catalog import CATALOG
from core.descriptive import (
    count,
    cv,
    kurtosis,
    mean,
    median,
    missing_count,
    mode,
    skewness,
    standard_error,
    std_dev,
    total,
    value_range,
    variance,
)
from core.explain import format_number
from core.frequency import frequency_table
from core.models import (
    BinningRule,
    CalcOptions,
    Explanation,
    QuantileType,
    Result,
    Scale,
    Variable,
    VarianceBasis,
)
from core.normality import NORMALITY_TESTS, normality_test
from core.position import iqr, maximum, minimum, percentile, quantile, quartile
from core.sampling import (
    margin_of_error_for_mean,
    margin_of_error_for_proportion,
    sample_size_for_mean,
    sample_size_for_proportion,
)


class Explicado(Protocol):
    @property
    def explanation(self) -> Explanation: ...


PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip

FACULTADES: tuple[str, ...] = (
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
)  # fmt: skip

ORDEN: tuple[str, ...] = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
SATISFACCION: tuple[str | None, ...] = (
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
)  # fmt: skip

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)
POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)
FREEDMAN = CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)
FACTOR_3 = CalcOptions(outlier_factor=3)
SIN_ATIPICOS = CalcOptions(outlier_factor=None)


def metrica(valores: tuple[float | None, ...]) -> Variable:
    return Variable(name="X", scale=Scale.METRIC, values=valores)


PUNTAJE = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
FACULTAD = Variable(name="Facultad", scale=Scale.NOMINAL, values=FACULTADES)
NIVEL = Variable(name="Satisfacción", scale=Scale.ORDINAL, values=SATISFACCION, categories=ORDEN)
VACIA = metrica((None, None))
VACIA_ORDINAL = Variable(name="X", scale=Scale.ORDINAL, values=(None,), categories=ORDEN)
UNICA = metrica((5.0,))
MEDIA_CERO = metrica((-1.0, 1.0))
SIN_MODA = metrica((1.0, 2.0, 3.0))

Fabrica = Callable[[], Explicado]


def _cuartil(k: int) -> tuple[Fabrica, ...]:
    return (
        lambda: quartile(PUNTAJE, k, TIPO_7),
        lambda: quartile(PUNTAJE, k, TIPO_6),
        lambda: quartile(NIVEL, k, TIPO_7),
        lambda: quartile(VACIA, k, TIPO_7),
    )


ESCENARIOS: dict[str, tuple[Fabrica, ...]] = {
    "n": (
        lambda: count(PUNTAJE),
        lambda: count(FACULTAD),
        lambda: count(NIVEL),
        lambda: count(VACIA),
    ),
    "n_omitido": (lambda: missing_count(PUNTAJE), lambda: missing_count(NIVEL)),
    "suma": (lambda: total(PUNTAJE), lambda: total(VACIA)),
    "media": (lambda: mean(PUNTAJE), lambda: mean(VACIA)),
    "mediana": (
        lambda: median(PUNTAJE),
        lambda: median(NIVEL),
        lambda: median(VACIA),
        lambda: median(VACIA_ORDINAL),
    ),
    "moda": (
        lambda: mode(PUNTAJE),
        lambda: mode(FACULTAD),
        lambda: mode(NIVEL),
        lambda: mode(SIN_MODA),
        lambda: mode(VACIA),
    ),
    "varianza": (
        lambda: variance(PUNTAJE),
        lambda: variance(PUNTAJE, POBLACIONAL),
        lambda: variance(UNICA),
        lambda: variance(VACIA),
    ),
    "desv_tipica": (
        lambda: std_dev(PUNTAJE),
        lambda: std_dev(PUNTAJE, POBLACIONAL),
        lambda: std_dev(UNICA),
        lambda: std_dev(VACIA),
    ),
    "rango": (lambda: value_range(PUNTAJE), lambda: value_range(VACIA)),
    "cv": (
        lambda: cv(PUNTAJE),
        lambda: cv(PUNTAJE, POBLACIONAL),
        lambda: cv(MEDIA_CERO),
        lambda: cv(UNICA),
        lambda: cv(VACIA),
    ),
    "error_tipico": (
        lambda: standard_error(PUNTAJE),
        lambda: standard_error(UNICA),
        lambda: standard_error(VACIA),
    ),
    "asimetria": (
        lambda: skewness(PUNTAJE),
        lambda: skewness(PUNTAJE, POBLACIONAL),
        lambda: skewness(MEDIA_CERO),
        lambda: skewness(UNICA),
        lambda: skewness(VACIA),
    ),
    "curtosis": (
        lambda: kurtosis(PUNTAJE),
        lambda: kurtosis(MEDIA_CERO),
        lambda: kurtosis(SIN_MODA),
        lambda: kurtosis(UNICA),
        lambda: kurtosis(VACIA),
    ),
    "minimo": (
        lambda: minimum(PUNTAJE),
        lambda: minimum(NIVEL),
        lambda: minimum(VACIA),
        lambda: minimum(VACIA_ORDINAL),
    ),
    "maximo": (
        lambda: maximum(PUNTAJE),
        lambda: maximum(NIVEL),
        lambda: maximum(VACIA),
        lambda: maximum(VACIA_ORDINAL),
    ),
    "cuantil": (
        lambda: quantile(PUNTAJE, 0.9, TIPO_7),
        lambda: quantile(PUNTAJE, 0.9, TIPO_6),
        lambda: quantile(NIVEL, 0.9, TIPO_7),
        lambda: quantile(VACIA, 0.5, TIPO_7),
    ),
    "q1": _cuartil(1),
    "q2": _cuartil(2),
    "q3": _cuartil(3),
    "ric": (lambda: iqr(PUNTAJE, TIPO_7), lambda: iqr(PUNTAJE, TIPO_6), lambda: iqr(VACIA, TIPO_7)),
    "percentil": (
        lambda: percentile(PUNTAJE, 90, TIPO_7),
        lambda: percentile(NIVEL, 90, TIPO_7),
        lambda: percentile(VACIA, 50, TIPO_7),
    ),
    "tabla_frecuencias": (
        lambda: frequency_table(PUNTAJE, TIPO_7),
        lambda: frequency_table(PUNTAJE, FREEDMAN),
        lambda: frequency_table(PUNTAJE, TIPO_7, class_count=4),
        lambda: frequency_table(FACULTAD, TIPO_7),
        lambda: frequency_table(NIVEL, TIPO_7),
    ),
    "diagrama_caja": (
        lambda: box_plot(PUNTAJE, TIPO_7),
        lambda: box_plot(PUNTAJE, FACTOR_3),
        lambda: box_plot(PUNTAJE, SIN_ATIPICOS),
    ),
    "diagrama_caja_ordinal": (lambda: ordinal_box_plot(NIVEL),),
    "tamano_muestra": (
        lambda: sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=0.5),
        lambda: sample_size_for_proportion(
            confidence=0.95, margin_of_error=0.05, population_size=300
        ),
        lambda: sample_size_for_mean(confidence=0.95, margin_of_error=2, std_dev=15),
        lambda: sample_size_for_mean(
            confidence=0.95, margin_of_error=2, std_dev=15, population_size=8500
        ),
    ),
    "margen_error": (
        lambda: margin_of_error_for_proportion(confidence=0.95, sample_size=384, proportion=0.5),
        lambda: margin_of_error_for_mean(
            confidence=0.95, sample_size=211, std_dev=15, population_size=8500
        ),
    ),
    # Las pruebas de normalidad (Anexo A.8): calculada, sin datos, con uno solo y sin variación.
    **{
        prueba: (
            partial(normality_test, PUNTAJE, prueba),
            partial(normality_test, VACIA, prueba),
            partial(normality_test, UNICA, prueba),
            partial(normality_test, metrica((4.0,) * 12), prueba),
        )
        for prueba in NORMALITY_TESTS
    },
}

CAMPOS_OBLIGATORIOS = ("definition", "formula_latex", "convention", "substitution", "reference")


def _casos() -> list[object]:
    return [
        pytest.param(clave, fabrica, id=f"{clave}-{i}")
        for clave, fabricas in ESCENARIOS.items()
        for i, fabrica in enumerate(fabricas)
    ]


# ─────────────────── el registro completo ───────────────────


def test_el_catalogo_y_los_escenarios_cubren_las_mismas_medidas() -> None:
    """Una medida catalogada sin escenario de explicación no pasa desapercibida."""
    assert set(ESCENARIOS) == set(CATALOG)


@pytest.mark.parametrize(("clave", "fabrica"), _casos())
def test_ninguna_explicacion_tiene_un_campo_obligatorio_vacio(clave: str, fabrica: Fabrica) -> None:
    explicacion = fabrica().explanation
    for campo in CAMPOS_OBLIGATORIOS:
        texto = getattr(explicacion, campo)
        assert any(caracter.isalnum() for caracter in texto), (
            f"{clave}: el campo {campo} no explica nada: {texto!r}"
        )


@pytest.mark.parametrize(("clave", "fabrica"), _casos())
def test_la_definicion_y_la_referencia_salen_del_catalogo(clave: str, fabrica: Fabrica) -> None:
    """Los textos editoriales no van incrustados en el código (RF-EXP-06)."""
    resultado = fabrica()
    ficha = CATALOG[clave]
    assert resultado.explanation.definition == ficha.definition
    assert resultado.explanation.reference == ficha.reference
    if isinstance(resultado, Result):
        assert resultado.key == clave
        assert resultado.label == ficha.label


CON_ALTERNATIVA: dict[str, Fabrica] = {
    "varianza": lambda: variance(PUNTAJE),
    "desv_tipica": lambda: std_dev(PUNTAJE),
    "cv": lambda: cv(PUNTAJE),
    "cuantil": lambda: quantile(PUNTAJE, 0.9, TIPO_7),
    "q1": lambda: quartile(PUNTAJE, 1, TIPO_7),
    "q2": lambda: quartile(PUNTAJE, 2, TIPO_7),
    "q3": lambda: quartile(PUNTAJE, 3, TIPO_7),
    "ric": lambda: iqr(PUNTAJE, TIPO_7),
    "percentil": lambda: percentile(PUNTAJE, 90, TIPO_7),
    "tabla_frecuencias": lambda: frequency_table(PUNTAJE, TIPO_7),
    "diagrama_caja": lambda: box_plot(PUNTAJE, TIPO_7),
}
"""Medidas a las que afecta un convenio con alternativa en la Tabla 17."""


@pytest.mark.parametrize("clave", sorted(CON_ALTERNATIVA))
def test_con_convenio_alternativo_se_dice_que_habria_cambiado(clave: str) -> None:
    """RF-EXP-05."""
    assert CON_ALTERNATIVA[clave]().explanation.alternative


# ─────────────────── sustitución con los valores reales (RF-EXP-02, RF-EXP-03) ───────────────────


def test_la_media_enumera_los_valores_y_avisa_de_que_abrevia() -> None:
    sustitucion = mean(PUNTAJE).explanation.substitution
    for fragmento in ("62 + 71 + 68 + … + 67", "enumeración abreviada", "1779 / 24"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_con_veinte_valores_o_menos_la_media_los_enumera_todos() -> None:
    sustitucion = mean(metrica((1.0, 2.0, 3.0, 4.0))).explanation.substitution
    assert "1 + 2 + 3 + 4" in sustitucion
    assert "abreviada" not in sustitucion


def test_la_varianza_muestra_la_media_y_las_desviaciones() -> None:
    sustitucion = variance(PUNTAJE).explanation.substitution
    for fragmento in ("x̄ = 74.125", "(62 − 74.125)²", "enumeración abreviada", "4034.625", "/ 23"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_la_varianza_poblacional_divide_entre_n() -> None:
    assert "/ 24" in variance(PUNTAJE, POBLACIONAL).explanation.substitution


def test_la_desviacion_tipica_se_explica_sin_remitir_a_otra_medida() -> None:
    sustitucion = std_dev(PUNTAJE).explanation.substitution
    for fragmento in ("(62 − 74.125)²", "4034.625", "√", "13.244564"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_la_moda_concuerda_en_numero() -> None:
    assert "El valor 68 aparece 3 veces" in mode(PUNTAJE).explanation.substitution


def test_muchas_modas_empatadas_se_abrevian() -> None:
    """Veinticinco valores repetidos dos veces: veinticinco modas."""
    empatadas = metrica(tuple(float(i) for i in range(25)) * 2)
    assert "enumeración abreviada" in mode(empatadas).explanation.substitution


# ─────────────────── convenio alternativo (RF-EXP-05) ───────────────────


def test_el_coeficiente_de_variacion_da_su_valor_con_la_otra_base() -> None:
    alternativa = cv(PUNTAJE).explanation.alternative or ""
    con_la_otra = cv(PUNTAJE, POBLACIONAL).value
    assert isinstance(con_la_otra, float)
    assert "poblacional" in alternativa
    assert format_number(con_la_otra) in alternativa


def test_la_tabla_de_frecuencias_nombra_la_regla_en_el_convenio() -> None:
    assert "2^k" in frequency_table(PUNTAJE, TIPO_7).explanation.convention
    assert "Freedman-Diaconis" in frequency_table(PUNTAJE, FREEDMAN).explanation.convention
    assert "a mano" in frequency_table(PUNTAJE, TIPO_7, class_count=4).explanation.convention


def test_la_tabla_de_frecuencias_da_la_division_de_la_otra_regla() -> None:
    alternativa = frequency_table(PUNTAJE, TIPO_7).explanation.alternative or ""
    otra = frequency_table(PUNTAJE, FREEDMAN)
    assert otra.class_width is not None
    assert "Freedman-Diaconis" in alternativa
    assert f"{len(otra.classes)} clases" in alternativa
    assert format_number(otra.class_width) in alternativa


def test_la_formula_de_la_tabla_sigue_la_regla_activa() -> None:
    assert "2^k" in frequency_table(PUNTAJE, TIPO_7).explanation.formula_latex
    assert "RIC" in frequency_table(PUNTAJE, FREEDMAN).explanation.formula_latex


def test_con_la_regla_manual_en_el_convenio_y_sin_ajustes_tambien_hay_alternativa() -> None:
    """Configuración rara pero admitida: se reparte con 2^k y la alternativa es la otra regla."""
    tabla = frequency_table(PUNTAJE, CalcOptions(binning_rule=BinningRule.MANUAL))
    assert "Freedman-Diaconis" in (tabla.explanation.alternative or "")
