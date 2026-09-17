"""El módulo «Tamaño de muestra» de la pantalla: su formulario, su tarjeta y su exportación (CU-07).

RF-MUE-01 a RF-MUE-10, RF-EXP-01, RF-EXP-02 y RF-OUT-05. Lo que se comprueba aquí son los
servicios puros, sin base de datos ni pantalla:

- **el formulario de la zona D** (``app.services.sampling_form``) lee lo escrito, con punto o coma
  decimal, y lo convierte en la misma petición que ``POST /api/v1/sample-size``, validada con el
  mismo esquema y con sus mismos mensajes, cada uno en su campo. Ofrece los seis niveles de
  confianza de RF-MUE-02 y un valor libre entre 50 y 99.9 %, y propone p = 0.5 (RF-MUE-08). Con
  datos cargados, toma con un clic la desviación típica de una variable métrica (RF-MUE-10), con
  su procedencia, que la Tabla 36 del Anexo B permite comprobar;
- **la tarjeta del lienzo** (``app.services.canvas``) presenta el resultado del servicio de la
  interfaz de programación: el tamaño redondeado al entero superior y sin redondear (RF-MUE-05),
  la z con seis decimales, como la Tabla 40 (RF-MUE-04), si se ha corregido por población finita
  (RF-MUE-06), la advertencia del censo (RF-MUE-07) y la nota de p = 0.5, con la explicación del
  cálculo (CU-07 paso 8);
- **la exportación** escribe las mismas filas que la tarjeta (RF-OUT-05), y en la interfaz de
  programación los decimales de un muestreo no dependen del elemento anterior.

Los valores de la Tabla 40 se transcriben de la ERS, sin importarlos de la aplicación.

Escritas antes que la implementación.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.errors import validation_message
from app.resources import text
from app.schemas.common import CalculationOptions, EstimationTarget, VarianceBase
from app.schemas.sampling import SampleSizeRequest, SamplingCalculation
from app.services.canvas import (
    CanvasError,
    Editorial,
    Recipe,
    build_sampling_card,
    parse_recipe,
    recipe_title,
)
from app.services.conventions import Conventions
from app.services.exports import sampling_export, sampling_view
from app.services.sampling import sampling_result
from app.services.sampling_form import (
    SamplingEntry,
    SamplingForm,
    SamplingFormError,
    SamplingNotice,
    StdDevTake,
    build_sampling_form,
    sampling_request,
)
from core.catalog import measure_info
from core.descriptive import std_dev
from core.models import Scale
from core.scales import TypedVariable, Typing, type_variable

# Tabla 40, con z = Φ⁻¹(0.975) = 1.959964.
Z_95 = "1.959964"
M1 = {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}  # fmt: skip
M3 = {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2.0, "desviacionTipica": 15.0}  # fmt: skip
TABLA_40: dict[str, tuple[dict[str, Any], str, str]] = {
    "M-1": (M1, "384.145882", "385"),
    "M-2": ({**M1, "tamanoPoblacion": 8500}, "367.576987", "368"),
    "M-3": (M3, "216.082059", "217"),
    "M-4": ({**M3, "tamanoPoblacion": 8500}, "210.749306", "211"),
}
M5 = {"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95, "tamanoMuestra": 384, "proporcion": 0.5}  # fmt: skip
M5_MARGEN = "0.050009"

# Lo que se escribe en el formulario para cada caso de la Tabla 40.
ESCRITO: dict[str, SamplingEntry] = {
    "M-1": SamplingEntry(margin_of_error="0.05", proportion="0.5"),
    "M-2": SamplingEntry(margin_of_error="0.05", proportion="0.5", population_size="8500"),
    "M-3": SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="2", std_dev="15"),
    "M-4": SamplingEntry(
        parameter=EstimationTarget.MEAN, margin_of_error="2", std_dev="15", population_size="8500"
    ),
    "M-5": SamplingEntry(
        calculation=SamplingCalculation.MARGIN_OF_ERROR, sample_size="384", proportion="0.5"
    ),
}


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _e(clave: str, **valores: object) -> str:
    return text("exportacion", clave, **valores)


def _campo(formulario: SamplingForm, nombre: str) -> Any:
    candidatos = [*formulario.fields]
    if formulario.other_confidence is not None:
        candidatos.append(formulario.other_confidence)
    (campo,) = [c for c in candidatos if c.name == nombre]
    return campo


def _errores(formulario: SamplingForm) -> dict[str, str]:
    campos = [*formulario.fields]
    if formulario.other_confidence is not None:
        campos.append(formulario.other_confidence)
    return {c.name: c.error for c in campos if c.error is not None}


def _mensaje_de_la_api(peticion: dict[str, Any], campo: str) -> str:
    """El mensaje con que la interfaz de programación rechaza un campo de la petición."""
    with pytest.raises(ValidationError) as rechazo:
        SampleSizeRequest.model_validate(peticion)
    (error,) = [e for e in rechazo.value.errors(include_url=False) if e["loc"] == (campo,)]
    return validation_message(error)


def _receta(peticion: dict[str, Any], numero: int = 1, huella: str = "") -> Recipe:
    return Recipe(
        number=numero,
        module="muestra",
        variables=(),
        measures=(),
        fingerprint=huella,
        sampling=SampleSizeRequest.model_validate(peticion),
    )


def _convenio(**opciones: Any) -> Conventions:
    return Conventions(CalculationOptions.model_validate(opciones))


def _filas(filas: Any) -> dict[str, str]:
    return {fila.key: fila.value for fila in filas}


# ─────────────────────────────── el formulario (zona D) ───────────────────────────────


def test_sin_nada_escrito_propone_una_proporcion_al_95_con_p_0_5_y_pide_el_margen() -> None:
    """CU-07 pasos 2 a 5: parámetro, confianza, margen, p o s y N. RF-MUE-08: se propone 0.5."""
    formulario = build_sampling_form(SamplingEntry())
    assert [(c.value, c.checked) for c in formulario.calculations] == [
        ("tamano_muestra", True),
        ("margen_error", False),
    ]
    assert [(c.value, c.checked) for c in formulario.parameters] == [
        ("proporcion", True),
        ("media", False),
    ]
    assert [c.value for c in formulario.confidences] == ["80", "85", "90", "95", "98", "99", "otro"]
    assert [c.value for c in formulario.confidences if c.checked] == ["95"]
    assert [c.label for c in formulario.confidences][:6] == [
        _t("muestra_confianza_nivel", nivel=nivel) for nivel in ("80", "85", "90", "95", "98", "99")
    ]
    assert formulario.other_confidence is None
    assert [c.name for c in formulario.fields] == ["margenError", "proporcion", "tamanoPoblacion"]
    assert (_campo(formulario, "proporcion").value, _campo(formulario, "margenError").value) == (
        "0.5",
        "",
    )
    assert _errores(formulario) == {}
    assert formulario.pending == (_t("muestra_falta_margen"),)
    assert (formulario.calculable, formulario.request) == (False, None)


@pytest.mark.parametrize("caso", list(ESCRITO))
def test_los_cinco_casos_dan_la_misma_peticion_que_la_interfaz_de_programacion(caso: str) -> None:
    """La pantalla no tiene cálculo propio (4.1.2): pide al servicio de la API lo mismo que ella."""
    esperada = SampleSizeRequest.model_validate(M5 if caso == "M-5" else TABLA_40[caso][0])
    formulario = build_sampling_form(ESCRITO[caso])
    assert (formulario.pending, _errores(formulario)) == ((), {})
    assert formulario.calculable
    assert formulario.request == esperada
    assert sampling_request(ESCRITO[caso]) == esperada


@pytest.mark.parametrize(
    ("nivel", "confianza"),
    [("80", 0.80), ("85", 0.85), ("90", 0.90), ("95", 0.95), ("98", 0.98), ("99", 0.99)],
)
def test_los_seis_niveles_de_confianza_de_rf_mue_02(nivel: str, confianza: float) -> None:
    entrada = SamplingEntry(confidence=nivel, margin_of_error="0.05")  # type: ignore[arg-type]
    assert sampling_request(entrada).confidence == confianza


@pytest.mark.parametrize(
    ("escrito", "confianza"),
    [("50", 0.5), ("92,5", 0.925), ("92.5", 0.925), ("99.9", 0.999), (" 97 ", 0.97)],
)
def test_un_nivel_de_confianza_libre_entre_50_y_99_9(escrito: str, confianza: float) -> None:
    """RF-MUE-02. 99.9 se admite: dividido entre 100 en doble precisión saldría 0.9990000000000001,
    que ya no cabe en el rango del núcleo."""
    entrada = SamplingEntry(confidence="otro", other_confidence=escrito, margin_of_error="0.05")
    formulario = build_sampling_form(entrada)
    assert _campo(formulario, "nivelConfianzaOtro").value == escrito
    assert formulario.request is not None
    assert formulario.request.confidence == confianza


@pytest.mark.parametrize("escrito", ["100", "49.9", "99.95", "0.95"])
def test_un_nivel_libre_fuera_de_rango_se_rechaza_junto_a_su_campo_con_el_rango(
    escrito: str,
) -> None:
    entrada = SamplingEntry(confidence="otro", other_confidence=escrito, margin_of_error="0.05")
    formulario = build_sampling_form(entrada)
    assert _errores(formulario) == {
        "nivelConfianzaOtro": text("validacion", "fuera_de_rango_cerrado", minimo=50, maximo=99.9)
    }
    assert formulario.request is None
    assert formulario.pending == (_t("muestra_corrija"),)


def test_otro_nivel_sin_escribir_pide_el_nivel_sin_darlo_por_error() -> None:
    formulario = build_sampling_form(SamplingEntry(confidence="otro", margin_of_error="0.05"))
    assert _errores(formulario) == {}
    assert formulario.pending == (_t("muestra_falta_confianza"),)
    assert _campo(formulario, "nivelConfianzaOtro").help == _t(
        "muestra_confianza_otro_ayuda", minimo=50, maximo=99.9
    )


@pytest.mark.parametrize(
    ("entrada", "campo", "peticion"),
    [
        (SamplingEntry(margin_of_error="0"), "margenError", {**M1, "margenError": 0.0}),
        (SamplingEntry(margin_of_error="-0,05"), "margenError", {**M1, "margenError": -0.05}),
        (SamplingEntry(margin_of_error="1"), "margenError", {**M1, "margenError": 1.0}),
        (
            SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="-2", std_dev="15"),
            "margenError",
            {**M3, "margenError": -2.0},
        ),
        (SamplingEntry(margin_of_error="0.05", proportion="1.5"), "proporcion", {**M1, "proporcion": 1.5}),
        (
            SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="2", std_dev="0"),
            "desviacionTipica",
            {**M3, "desviacionTipica": 0.0},
        ),
        (SamplingEntry(margin_of_error="0.05", population_size="1"), "tamanoPoblacion", {**M1, "tamanoPoblacion": 1}),
        (
            SamplingEntry(calculation=SamplingCalculation.MARGIN_OF_ERROR, sample_size="0"),
            "tamanoMuestra",
            {**M5, "tamanoMuestra": 0},
        ),
        (
            SamplingEntry(
                calculation=SamplingCalculation.MARGIN_OF_ERROR,
                sample_size="9000",
                population_size="8500",
            ),
            "tamanoMuestra",
            {**M5, "tamanoMuestra": 9000, "tamanoPoblacion": 8500},
        ),
    ],
    ids=["margen_cero", "margen_negativo", "margen_uno", "margen_de_media_negativo", "proporcion_fuera", "desviacion_cero", "poblacion_de_uno", "muestra_de_cero", "muestra_mayor_que_la_poblacion"],
)  # fmt: skip
def test_cada_error_se_dice_en_su_campo_con_el_mensaje_de_la_interfaz_de_programacion(
    entrada: SamplingEntry, campo: str, peticion: dict[str, Any]
) -> None:
    """RF-IUS-07 y CU-07 E1: un margen de cero o negativo se rechaza indicando el rango admisible.
    Los rangos y los mensajes son los de ``POST /api/v1/sample-size``."""
    formulario = build_sampling_form(entrada)
    assert _errores(formulario) == {campo: _mensaje_de_la_api(peticion, campo)}
    assert (formulario.calculable, formulario.pending) == (False, (_t("muestra_corrija"),))
    with pytest.raises(SamplingFormError) as rechazo:
        sampling_request(entrada)
    etiqueta = _campo(formulario, campo).label
    assert str(rechazo.value) == _t(
        "muestra_error", campo=etiqueta, mensaje=_mensaje_de_la_api(peticion, campo)
    )


def test_el_margen_cero_dice_el_rango_admisible() -> None:
    """CU-07 E1, con las palabras que ve el usuario."""
    proporcion = build_sampling_form(SamplingEntry(margin_of_error="0"))
    assert _errores(proporcion)["margenError"] == "Debe estar entre 0 y 1, sin incluirlos."
    media = build_sampling_form(
        SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="0", std_dev="15")
    )
    assert _errores(media)["margenError"] == "Debe ser mayor que 0."


@pytest.mark.parametrize(
    ("entrada", "campo", "tipo"),
    [
        (SamplingEntry(margin_of_error="cinco"), "margenError", "float_parsing"),
        (SamplingEntry(margin_of_error="0.05", proportion="0,5,1"), "proporcion", "float_parsing"),
        (SamplingEntry(margin_of_error="0.05", population_size="8,5"), "tamanoPoblacion", "int_parsing"),
        (SamplingEntry(margin_of_error="0.05", population_size="8 500"), "tamanoPoblacion", "int_parsing"),
        (
            SamplingEntry(calculation=SamplingCalculation.MARGIN_OF_ERROR, sample_size="38.4"),
            "tamanoMuestra",
            "int_parsing",
        ),
        (SamplingEntry(margin_of_error="1e999"), "margenError", "float_parsing"),
    ],
    ids=["margen_texto", "proporcion_mal_escrita", "poblacion_con_decimales", "poblacion_con_espacio", "muestra_con_decimales", "margen_infinito"],
)  # fmt: skip
def test_lo_que_no_es_un_numero_se_dice_en_su_campo(
    entrada: SamplingEntry, campo: str, tipo: str
) -> None:
    formulario = build_sampling_form(entrada)
    assert _errores(formulario) == {campo: text("validacion", tipo)}
    assert formulario.request is None


def test_se_aceptan_la_coma_y_el_punto_decimal() -> None:
    """RNF-I18N-03."""
    coma = sampling_request(SamplingEntry(margin_of_error="0,05", proportion="0,3"))
    punto = sampling_request(SamplingEntry(margin_of_error="0.05", proportion="0.3"))
    assert coma == punto
    assert (coma.margin_of_error, coma.proportion) == (0.05, 0.3)


def test_sin_proporcion_se_pide_con_0_5_supuesto() -> None:
    """RF-MUE-08: vacío, no se indica; el servicio usa 0.5 y lo dice."""
    peticion = sampling_request(SamplingEntry(margin_of_error="0.05", proportion=""))
    assert peticion.proportion is None
    assert sampling_result(peticion).proportion_assumed is True


def test_la_media_pide_la_desviacion_tipica() -> None:
    formulario = build_sampling_form(
        SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="2")
    )
    assert [c.name for c in formulario.fields] == [
        "margenError",
        "desviacionTipica",
        "tamanoPoblacion",
    ]
    assert formulario.pending == (_t("muestra_falta_desviacion"),)
    assert _campo(formulario, "margenError").help == _t("muestra_margen_ayuda_media")


def test_el_calculo_inverso_pide_el_tamano_de_la_muestra_y_no_el_margen() -> None:
    """CU-07 2a."""
    formulario = build_sampling_form(SamplingEntry(calculation=SamplingCalculation.MARGIN_OF_ERROR))
    assert [c.name for c in formulario.fields] == ["tamanoMuestra", "proporcion", "tamanoPoblacion"]
    assert formulario.pending == (_t("muestra_falta_tamano"),)


def test_varios_errores_se_dicen_a_la_vez_cada_uno_en_su_campo() -> None:
    formulario = build_sampling_form(SamplingEntry(margin_of_error="0", population_size="1"))
    assert set(_errores(formulario)) == {"margenError", "tamanoPoblacion"}


def test_lo_escrito_en_un_campo_que_deja_de_intervenir_se_conserva() -> None:
    """Pasar de proporción a media, o del tamaño al margen, no borra lo escrito en el otro caso."""
    formulario = build_sampling_form(
        SamplingEntry(
            parameter=EstimationTarget.MEAN,
            calculation=SamplingCalculation.MARGIN_OF_ERROR,
            margin_of_error="0.05",
            proportion="0.3",
            std_dev="15",
            sample_size="100",
            confidence="95",
            other_confidence="92.5",
        )
    )
    assert dict(formulario.kept) == {
        "margenError": "0.05",
        "proporcion": "0.3",
        "nivelConfianzaOtro": "92.5",
    }
    assert formulario.request is not None
    assert (formulario.request.proportion, formulario.request.margin_of_error) == (None, None)
    vacio = build_sampling_form(SamplingEntry(parameter=EstimationTarget.MEAN, proportion=""))
    assert dict(vacio.kept) == {"proporcion": ""}


def test_lo_escrito_se_puede_volver_a_enviar_tal_cual() -> None:
    """Lo que la zona D conserva al cambiar de módulo: cada campo con su nombre del contrato."""
    entrada = SamplingEntry(
        calculation=SamplingCalculation.SAMPLE_SIZE,
        parameter=EstimationTarget.PROPORTION,
        confidence="otro",
        other_confidence="92,5",
        margin_of_error="0,05",
        population_size="",
    )
    assert dict(entrada.fields()) == {
        "calculo": "tamano_muestra",
        "parametro": "proporcion",
        "nivelConfianza": "otro",
        "nivelConfianzaOtro": "92,5",
        "margenError": "0,05",
        "tamanoPoblacion": "",
    }


# ─────────────────────────────── tomar s de una variable cargada (RF-MUE-10) ───────────────────────────────

# Tabla 35, casos 1 a 24: el Puntaje del Anexo B.1.
PUNTAJE_B1 = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip

# Tabla 36: la desviación típica de Puntaje, con seis decimales, en cada base (Tabla 17).
TABLA_36_DESVIACION = {"muestral": 13.244564, "poblacional": 12.965700}

MEDIA = SamplingEntry(parameter=EstimationTarget.MEAN, margin_of_error="2")


def _con_decimales(valor: float, decimales: int) -> str:
    """Un valor del Anexo B con los decimales de presentación, redondeado como la pantalla."""
    return str(Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP))


def _cargadas() -> list[TypedVariable]:
    """Un conjunto con el Puntaje del Anexo B.1 y variables de las que no se puede tomar s."""
    n = len(PUNTAJE_B1)
    identificador = Typing(scale=Scale.NOMINAL, identifier=True)
    return [
        type_variable("Código", [f"E-{i}" for i in range(n)], identificador),
        type_variable("Puntaje", PUNTAJE_B1),
        type_variable("Facultad", ["Administración", "Filosofía"] * (n // 2)),
        type_variable("Grupo", [3] * n),
        type_variable("Repetidor", [7] + [None] * (n - 1), Typing(scale=Scale.METRIC)),
        type_variable("Edad", [18 + i % 7 for i in range(n)]),
    ]


def _tomar(variable: str = "Puntaje", base: str = "muestral", decimales: int = 3) -> StdDevTake:
    return StdDevTake(variable=variable, variance_base=VarianceBase(base), decimals=decimales)


def _origen(base: str = "muestral", variable: str = "Puntaje", validos: int = 24) -> str:
    return _t("muestra_origen", variable=variable, base=_t(f"muestra_base_{base}"), validos=validos)


def test_con_la_media_y_datos_cargados_se_ofrece_tomar_s_de_cada_metrica() -> None:
    """RF-MUE-10 y CU-07 4b: un botón por variable métrica de la que s se puede calcular y no vale 0.
    No se ofrece de un identificador, de una nominal, de una constante ni de una con un solo valor."""
    formulario = build_sampling_form(MEDIA, _cargadas())
    campo = _campo(formulario, "desviacionTipica")
    assert [(oferta.position, oferta.name, oferta.label) for oferta in campo.offers] == [
        (2, "Puntaje", _t("muestra_tomar", variable="Puntaje")),
        (6, "Edad", _t("muestra_tomar", variable="Edad")),
    ]
    assert [c.name for c in formulario.fields if c.offers] == ["desviacionTipica"]
    assert (campo.value, campo.source, formulario.notice) == ("", None, None)


def test_sin_datos_o_sin_la_media_no_se_ofrece_tomar_s() -> None:
    """Sin datos, o si no se han podido leer, no hay nada que ofrecer; con una proporción, tampoco."""
    sin_datos: tuple[list[TypedVariable] | None, ...] = (None, [])
    for variables in sin_datos:
        assert _campo(build_sampling_form(MEDIA, variables), "desviacionTipica").offers == ()
    assert _campo(build_sampling_form(MEDIA), "desviacionTipica").offers == ()
    proporcion = build_sampling_form(SamplingEntry(margin_of_error="0.05"), _cargadas())
    assert [c.offers for c in proporcion.fields] == [(), (), ()]


@pytest.mark.parametrize("base", ["muestral", "poblacional"])
def test_tomar_s_de_puntaje_escribe_la_de_la_tabla_36_con_el_convenio_vigente(base: str) -> None:
    """La calcula el núcleo con la base del convenio y se escribe con sus decimales. Con seis, son
    las cifras de la Tabla 36; y queda escrito de dónde sale, para citarla."""
    formulario = build_sampling_form(MEDIA, _cargadas(), _tomar(base=base, decimales=6))
    campo = _campo(formulario, "desviacionTipica")
    esperado = _con_decimales(TABLA_36_DESVIACION[base], 6)
    assert campo.value == esperado
    assert campo.source is not None and campo.source.text == _origen(base)
    assert formulario.request is not None
    assert formulario.request.std_dev == float(esperado)
    assert formulario.notice == SamplingNotice(
        _t("muestra_tomada", valor=esperado, origen=_origen(base)), "announcement"
    )


@pytest.mark.parametrize("decimales", [0, 1, 3])
def test_s_se_escribe_con_los_decimales_de_presentacion(decimales: int) -> None:
    """Tabla 17: los decimales del convenio vigente, como presenta la pantalla cualquier resultado."""
    formulario = build_sampling_form(MEDIA, _cargadas(), _tomar(decimales=decimales))
    esperado = _con_decimales(TABLA_36_DESVIACION["muestral"], decimales)
    assert _campo(formulario, "desviacionTipica").value == esperado


def test_una_s_que_con_esos_decimales_se_leeria_0_se_escribe_para_que_el_campo_la_lea() -> None:
    """Con tres decimales, 0.0000001 se leería 0.000: se escribe en notación exponencial."""
    diminuta = type_variable("Diminuta", (1e-7, 2e-7, 3e-7))
    s = std_dev(diminuta.variable).value
    assert isinstance(s, float)
    formulario = build_sampling_form(MEDIA, [diminuta], _tomar("Diminuta"))
    assert _errores(formulario) == {}
    assert formulario.request is not None
    assert formulario.request.std_dev == pytest.approx(s, rel=1e-3)


def test_la_procedencia_viaja_con_lo_escrito_y_se_retira_si_se_escribe_otra_s() -> None:
    """Lo tomado se vuelve a enviar con cada cambio del formulario, con su procedencia; si quien
    escribe cambia la s, deja de ser la de la variable y su procedencia se quita, sin aviso."""
    tomado = _campo(build_sampling_form(MEDIA, _cargadas(), _tomar()), "desviacionTipica")
    assert tomado.source is not None
    enviado = dataclasses.replace(MEDIA, std_dev=tomado.value, std_dev_source=tomado.source.state)
    assert dict(enviado.fields())["desviacionTipicaOrigen"] == tomado.source.state
    for variables in (None, _cargadas()):
        otra_vez = build_sampling_form(enviado, variables)
        assert _campo(otra_vez, "desviacionTipica").source == tomado.source
        assert otra_vez.notice is None
    editado = build_sampling_form(dataclasses.replace(enviado, std_dev="14"), _cargadas())
    assert (_campo(editado, "desviacionTipica").source, editado.notice) == (None, None)
    assert "desviacionTipicaOrigen" not in dict(editado.kept)


def test_lo_tomado_se_conserva_al_cambiar_de_parametro() -> None:
    """Con una proporción, s y su procedencia no intervienen: viajan ocultas y vuelven a su campo."""
    tomado = _campo(build_sampling_form(MEDIA, _cargadas(), _tomar()), "desviacionTipica")
    assert tomado.source is not None
    enviado = dataclasses.replace(MEDIA, std_dev=tomado.value, std_dev_source=tomado.source.state)
    proporcion = build_sampling_form(
        dataclasses.replace(enviado, parameter=EstimationTarget.PROPORTION), _cargadas()
    )
    conservado = dict(proporcion.kept)
    assert conservado == {
        "desviacionTipica": tomado.value,
        "desviacionTipicaOrigen": tomado.source.state,
    }
    vuelta = build_sampling_form(
        SamplingEntry(
            parameter=EstimationTarget.MEAN,
            margin_of_error="2",
            std_dev=conservado["desviacionTipica"],
            std_dev_source=conservado["desviacionTipicaOrigen"],
        ),
        _cargadas(),
    )
    assert _campo(vuelta, "desviacionTipica").source == tomado.source


def test_si_cambian_los_datos_la_procedencia_se_retira_y_se_dice() -> None:
    """Una procedencia que ya no es cierta no se enseña: si los datos de la variable cambian, o la
    variable ya no está, se retira y se anuncia. Lo escrito se queda. Sin poder leer los datos, no
    se sabe si ha cambiado: se conserva."""
    tomado = _campo(build_sampling_form(MEDIA, _cargadas(), _tomar()), "desviacionTipica")
    assert tomado.source is not None
    enviado = dataclasses.replace(MEDIA, std_dev=tomado.value, std_dev_source=tomado.source.state)
    cambiado = [*PUNTAJE_B1]
    cambiado[8] = 52  # el caso 9, que era el atípico 32
    for variables in (
        [type_variable("Puntaje", cambiado)],
        [type_variable("Puntaje", [str(v) for v in PUNTAJE_B1], Typing(scale=Scale.NOMINAL))],
        [],
    ):
        formulario = build_sampling_form(enviado, variables)
        campo = _campo(formulario, "desviacionTipica")
        assert (campo.value, campo.source) == (tomado.value, None)
        assert formulario.notice == SamplingNotice(
            _t("muestra_origen_retirado", variable="Puntaje"), "warning"
        )
        assert "desviacionTipicaOrigen" not in dict(formulario.kept)
    assert _campo(build_sampling_form(enviado, None), "desviacionTipica").source == tomado.source


@pytest.mark.parametrize("variable", ["Facultad", "Grupo", "Repetidor", "Código", "Nota"])
def test_tomar_s_de_una_variable_que_no_se_ofrece_lo_dice_sin_tocar_lo_escrito(
    variable: str,
) -> None:
    """Lo que la zona D no ofrece, si llega igualmente, no escribe nada y dice por qué."""
    formulario = build_sampling_form(
        dataclasses.replace(MEDIA, std_dev="15"), _cargadas(), _tomar(variable)
    )
    assert (_campo(formulario, "desviacionTipica").value, _campo(formulario, "desviacionTipica").source) == ("15", None)  # fmt: skip
    assert formulario.notice == SamplingNotice(
        _t("muestra_tomar_no_disponible", variable=variable), "error"
    )


def test_sin_poder_leer_los_datos_tomar_s_lo_dice() -> None:
    formulario = build_sampling_form(MEDIA, None, _tomar())
    assert _campo(formulario, "desviacionTipica").value == ""
    assert formulario.notice == SamplingNotice(_t("muestra_tomar_sin_datos"), "error")


def test_con_una_proporcion_tomar_s_no_hace_nada() -> None:
    formulario = build_sampling_form(SamplingEntry(margin_of_error="0.05"), _cargadas(), _tomar())
    assert (formulario.notice, dict(formulario.kept)) == (None, {})
    assert formulario.request is not None and formulario.request.std_dev is None


# ─────────────────────────────── la tarjeta (zona F) ───────────────────────────────


@pytest.mark.parametrize("caso", list(TABLA_40))
def test_la_tarjeta_de_cada_caso_presenta_los_valores_de_la_tabla_40(caso: str) -> None:
    """CU-07 paso 7 con seis decimales: el tamaño exigido y sin redondear (RF-MUE-05), la z
    (RF-MUE-04) y si se ha corregido por población finita (RF-MUE-06)."""
    peticion, sin_redondear, exigido = TABLA_40[caso]
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio(decimales=6))
    assert tarjeta.sampling is not None
    assert tarjeta.title == _e("muestra_titulo", caso=caso)
    resultados = _filas(tarjeta.sampling.results)
    corregido = caso in {"M-2", "M-4"}
    assert (resultados["n"], resultados["n_sin_redondear"], resultados["z"]) == (
        exigido,
        sin_redondear,
        Z_95,
    )
    # Con la corrección, el tamaño sin ella y el factor que la aplica (Anexo A.6).
    assert list(resultados) == (
        ["n", "n_sin_redondear", "z", "n0", "fcp"] if corregido else ["n", "n_sin_redondear", "z"]
    )
    if corregido:
        assert resultados["n0"] == TABLA_40["M-1" if caso == "M-2" else "M-3"][1]
    assert [fila.label for fila in tarjeta.sampling.results][:3] == [
        _e("muestra_n"),
        _e("muestra_n_sin_redondear"),
        _e("muestra_z"),
    ]
    # RF-MUE-06: la señal visible de si se ha corregido, y la misma cosa como fila del documento.
    assert tarjeta.sampling.corrected is corregido
    assert tarjeta.sampling.signal == (
        _t("muestra_senal_aplicada", poblacion=8500)
        if corregido
        else _t("muestra_senal_no_aplicada")
    )
    assert (tarjeta.sampling.correction.label, tarjeta.sampling.correction.value) == (
        _t("muestra_correccion"),
        _t("muestra_correccion_aplicada", poblacion=8500)
        if corregido
        else _t("muestra_correccion_no_aplicada"),
    )


def test_los_datos_del_calculo_se_leen_como_se_escribieron() -> None:
    peticion = TABLA_40["M-4"][0]
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio())
    assert tarjeta.sampling is not None
    assert [(fila.key, fila.label, fila.value) for fila in tarjeta.sampling.data] == [
        ("parametro", _e("muestra_parametro"), _e("muestra_media")),
        ("confianza", _e("muestra_confianza"), _t("muestra_confianza_nivel", nivel="95")),
        ("margen", _e("muestra_margen"), "2"),
        ("desviacion", _e("muestra_desviacion"), "15"),
        ("poblacion", _e("muestra_poblacion"), "8500"),
    ]


@pytest.mark.parametrize("decimales", [0, 1, 3, 6, 10])
def test_la_z_lleva_siempre_seis_decimales_y_lo_demas_los_del_convenio(decimales: int) -> None:
    """RF-MUE-04: z = 1.959964, no el 1.96 de una tabla impresa, con cualquier convenio. El tamaño
    sin redondear lleva los decimales del convenio: redondeado a seis, el de la Tabla 40."""
    tarjeta = build_sampling_card(_receta(M1), conventions=_convenio(decimales=decimales))
    assert tarjeta.sampling is not None
    resultados = _filas(tarjeta.sampling.results)
    assert (resultados["z"], resultados["n"]) == (Z_95, "385")
    escrito = resultados["n_sin_redondear"]
    assert len(escrito.partition(".")[2]) == decimales
    sin_redondear = Decimal(escrito)
    esperado = Decimal(TABLA_40["M-1"][1])
    if decimales <= 6:
        assert sin_redondear == esperado.quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)
    else:
        assert sin_redondear.quantize(Decimal("0.000001"), ROUND_HALF_UP) == esperado


def test_el_calculo_inverso_presenta_el_margen_alcanzable_de_la_tabla_40() -> None:
    """M-5: E = 0.050009 con n = 384, coherente con M-1 (CU-07 2a)."""
    tarjeta = build_sampling_card(_receta(M5), conventions=_convenio(decimales=6))
    assert tarjeta.sampling is not None
    assert tarjeta.title == _e("muestra_titulo_margen", caso="M-5")
    assert _filas(tarjeta.sampling.results) == {"margen_alcanzable": M5_MARGEN, "z": Z_95}
    assert tarjeta.sampling.signal == _t("muestra_senal_no_aplicada")
    assert _filas(tarjeta.sampling.data)["tamano"] == "384"
    assert tarjeta.sampling.explanation.result == M5_MARGEN
    assert "(5.0009 %)" in tarjeta.sampling.explanation.substitution


def test_la_nota_de_p_0_5_sale_solo_si_no_se_indica_la_proporcion() -> None:
    """RF-MUE-08."""
    supuesta = {key: value for key, value in M1.items() if key != "proporcion"}
    con_nota = build_sampling_card(_receta(supuesta), conventions=_convenio())
    sin_nota = build_sampling_card(_receta(M1), conventions=_convenio())
    assert con_nota.sampling is not None and sin_nota.sampling is not None
    assert con_nota.sampling.note == _t("muestra_nota_proporcion", proporcion="0.5")
    assert sin_nota.sampling.note is None
    assert _filas(con_nota.sampling.data)["proporcion"] == "0.5"


def test_se_advierte_de_un_censo_cuando_la_muestra_supera_la_mitad_de_la_poblacion() -> None:
    """RF-MUE-07 y CU-07 E2: se calcula igual, con la advertencia del servicio.

    Con N = 300, el Anexo A.6 da n = 384.145882 × 300 / (300 + 384.145882 − 1) = 168.70, con el n₀
    de la Tabla 40: 169 casos, más de la mitad de 300.
    """
    peticion = {**M1, "tamanoPoblacion": 300}
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio())
    assert tarjeta.sampling is not None
    esperadas = tuple(sampling_result(SampleSizeRequest.model_validate(peticion)).warnings)
    assert esperadas and "censo" in esperadas[0]
    assert tarjeta.sampling.warnings == esperadas
    assert _filas(tarjeta.sampling.results)["n"] == "169"
    # Con N = 8500 la muestra no llega a la mitad: sin advertencia.
    sin_censo = build_sampling_card(_receta(TABLA_40["M-2"][0]), conventions=_convenio())
    assert sin_censo.sampling is not None
    assert sin_censo.sampling.warnings == ()


def test_la_explicacion_es_la_del_servicio_con_el_nombre_del_catalogo() -> None:
    """RF-EXP-02 y CU-07 paso 8: fórmula, convenio, sustitución numérica completa, resultado y
    referencia; nombre, definición y referencia del catálogo editable (RF-EXP-06)."""
    peticion = TABLA_40["M-2"][0]
    servicio = sampling_result(SampleSizeRequest.model_validate(peticion)).explanation
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio())
    assert tarjeta.sampling is not None
    explicacion = tarjeta.sampling.explanation
    assert explicacion.name == measure_info("tamano_muestra").label
    assert (explicacion.definition, explicacion.reference) == (
        servicio.definition,
        servicio.reference,
    )
    assert (explicacion.formula_latex, explicacion.convention, explicacion.substitution) == (
        servicio.formula_latex,
        servicio.convention,
        servicio.substitution,
    )
    assert explicacion.formula_mathml is not None
    assert explicacion.result == "368"
    assert explicacion.alternative == servicio.alternative
    for numero in ("1.959964", "384.145882", "367.576987", "368"):
        assert numero in explicacion.substitution

    editado = {"tamano_muestra": Editorial("Tamaño muestral", "Definición editada.", "Otra obra.")}
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio(), editorial=editado)
    assert tarjeta.sampling is not None
    assert (
        tarjeta.sampling.explanation.name,
        tarjeta.sampling.explanation.definition,
        tarjeta.sampling.explanation.reference,
    ) == ("Tamaño muestral", "Definición editada.", "Otra obra.")


def test_la_tarjeta_lleva_su_convenio_su_motor_y_su_receta_sin_analisis() -> None:
    tarjeta = build_sampling_card(_receta(M1, numero=4), conventions=_convenio(decimales=2))
    assert tarjeta.convention == _convenio(decimales=2).describe()
    assert tarjeta.engine_version == sampling_result(SampleSizeRequest.model_validate(M1)).engine_version  # fmt: skip
    assert (tarjeta.recipe.number, tarjeta.recipe.analysis_id) == (4, None)
    assert len(tarjeta.recipe.fingerprint) == 64
    assert (tarjeta.blocks, tarjeta.figures, tarjeta.changed) == ((), (), False)


def test_cambiar_los_decimales_vuelve_a_presentar_la_tarjeta_y_otro_convenio_no() -> None:
    """CU-04 6a en el muestreo: solo los decimales cambian lo que presenta."""
    primera = build_sampling_card(_receta(M1), conventions=_convenio())
    receta = primera.recipe
    decimales = build_sampling_card(receta, conventions=_convenio(decimales=1), reason="convenios")
    assert decimales.changed and decimales.notice == _t("tarjeta_recalculada_convenios")
    assert _filas(decimales.sampling.results)["n_sin_redondear"] == "384.1"  # type: ignore[union-attr]
    base = build_sampling_card(receta, conventions=_convenio(baseVarianza="poblacional"), reason="convenios")  # fmt: skip
    datos = build_sampling_card(receta, conventions=_convenio(), reason="datos")
    assert (base.changed, datos.changed) == (False, False)


# ─────────────────────────────── la receta ───────────────────────────────


def test_la_receta_de_muestreo_va_y_vuelve_con_su_peticion() -> None:
    receta = _receta(TABLA_40["M-2"][0], numero=3, huella="b" * 64)
    escrita = receta.to_json()
    assert json.loads(escrita)["muestra"] == {**M1, "tamanoPoblacion": 8500}
    assert parse_recipe(escrita) == receta
    assert recipe_title(receta) == _e("muestra_titulo", caso="M-2")


def test_una_receta_de_otro_modulo_no_cambia_al_escribirse() -> None:
    """Las recetas de descriptivos, frecuencias y gráficos no llevan el campo del muestreo."""
    receta = Recipe(number=1, module="descriptivos", variables=("Puntaje",), measures=("media",))
    assert "muestra" not in json.loads(receta.to_json())
    assert parse_recipe(receta.to_json()) == receta


@pytest.mark.parametrize(
    "cambio",
    [
        {"muestra": None},
        {"variables": ["Puntaje"]},
        {"medidas": ["media"]},
        {"muestra": {**M1, "margenError": 0}},
        {"muestra": {**M1, "desviacionTipica": 15}},
        {"modulo": "descriptivos", "medidas": ["media"], "variables": ["Puntaje"]},
    ],
    ids=["sin_peticion", "con_variables", "con_medidas", "margen_imposible", "dato_que_no_interviene", "muestra_en_otro_modulo"],
)  # fmt: skip
def test_una_receta_de_muestreo_que_no_es_valida_se_rechaza(cambio: dict[str, Any]) -> None:
    valida = json.loads(_receta(M1).to_json())
    with pytest.raises(CanvasError):
        parse_recipe(json.dumps({**valida, **cambio}))


# ─────────────────────────────── la exportación ───────────────────────────────


def test_se_exportan_las_mismas_filas_que_muestra_la_tarjeta() -> None:
    """RF-OUT-05: resultados y datos, con los mismos textos, y las advertencias con la nota. Si se
    ha corregido por población finita, que en la tarjeta es un aviso, en el documento es una fila
    detrás de los resultados."""
    supuesta = {key: value for key, value in M1.items() if key != "proporcion"}
    peticion = {**supuesta, "tamanoPoblacion": 300}
    tarjeta = build_sampling_card(_receta(peticion), conventions=_convenio(decimales=2))
    assert tarjeta.sampling is not None
    vista = sampling_export(tarjeta.sampling)
    assert vista.title == tarjeta.title
    assert vista.rows == tuple(
        (fila.label, fila.value)
        for fila in (
            *tarjeta.sampling.results,
            tarjeta.sampling.correction,
            *tarjeta.sampling.data,
        )
    )
    assert (
        _t("muestra_correccion"),
        _t("muestra_correccion_aplicada", poblacion=300),
    ) in vista.rows
    assert vista.warnings == (*tarjeta.sampling.warnings, _t("muestra_nota_proporcion", proporcion="0.5"))  # fmt: skip
    assert vista.explanation == tarjeta.sampling.explanation


def test_en_la_interfaz_de_programacion_un_muestreo_se_presenta_con_sus_decimales() -> None:
    """Un elemento «muestra» no trae convenio: se presenta con los decimales por defecto de la
    Tabla 17, y la z con seis, como en la pantalla. Antes tomaba los del elemento anterior."""
    resultado = sampling_result(SampleSizeRequest.model_validate(TABLA_40["M-2"][0]))
    filas = dict(sampling_view(resultado).rows)
    assert filas[_e("muestra_z")] == Z_95
    assert filas[_e("muestra_n_sin_redondear")] == "367.577"
    tarjeta = build_sampling_card(_receta(TABLA_40["M-2"][0]), conventions=_convenio())
    assert tarjeta.sampling is not None
    assert sampling_view(resultado).rows == sampling_export(tarjeta.sampling).rows
