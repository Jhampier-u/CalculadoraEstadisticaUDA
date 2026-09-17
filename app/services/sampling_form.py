"""El formulario del módulo «Tamaño de muestra» de la zona D (CU-07, Tabla 19).

RF-MUE-01, RF-MUE-02, RF-MUE-08, RF-MUE-09 y RF-IUS-07. La pantalla no tiene cálculo propio
(apartado 4.1.2): lo que se escribe aquí se convierte en la misma petición que
``POST /api/v1/sample-size`` y se valida con su esquema
(:class:`app.schemas.sampling.SampleSizeRequest`), con sus rangos y sus mensajes, cada uno en su
campo. El cálculo lo hace después el mismo servicio que atiende esa ruta.

- **Los campos del contrato**, con sus nombres: ``calculo``, ``parametro``, ``nivelConfianza``,
  ``margenError``, ``proporcion``, ``desviacionTipica``, ``tamanoPoblacion`` y
  ``tamanoMuestra``. Los números se escriben como texto, con punto o coma decimal (RNF-I18N-03).
- **El nivel de confianza, en tanto por ciento**: los seis de RF-MUE-02 y otro libre, entre 50 y
  99.9 %. Se pasa a tanto por uno en aritmética decimal, porque en doble precisión 99.9 / 100 da
  0.9990000000000001, que ya no cabe en el rango del núcleo.
- **Se propone p = 0.5** (RF-MUE-08). Si se deja vacío, la proporción no se indica, y el servicio
  usa 0.5 y lo explica.
- **Lo que falta no es un error.** Un dato obligatorio sin escribir se pide, sin marcar su campo;
  lo escrito que no vale se dice junto a su campo, con el rango admisible (CU-07 E1).
- **Lo escrito se conserva.** Lo de un campo que deja de intervenir, al cambiar de parámetro o de
  cálculo, viaja oculto y vuelve a su campo cuando interviene otra vez.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, get_args

from pydantic import ValidationError

from app.errors import validation_message
from app.resources import text
from app.schemas.common import EstimationTarget
from app.schemas.sampling import SampleSizeRequest, SamplingCalculation
from core.explain import format_number
from core.sampling import DEFAULT_PROPORTION, MAX_CONFIDENCE, MIN_CONFIDENCE
from core.scales import parse_decimal

__all__ = [
    "CONFIDENCE_CHOICES",
    "DEFAULT_CONFIDENCE",
    "OTHER_CONFIDENCE",
    "ConfidenceChoice",
    "EntryField",
    "SamplingChoice",
    "SamplingEntry",
    "SamplingForm",
    "SamplingFormError",
    "build_sampling_form",
    "sampling_request",
]

ConfidenceChoice = Literal["80", "85", "90", "95", "98", "99", "otro"]
CONFIDENCE_CHOICES: Final[tuple[ConfidenceChoice, ...]] = get_args(ConfidenceChoice)
"""Los niveles de confianza de RF-MUE-02, en tanto por ciento, y la opción de escribir otro."""

OTHER_CONFIDENCE: Final = "otro"
DEFAULT_CONFIDENCE: Final[ConfidenceChoice] = "95"

_PERCENT: Final = Decimal(100)
_MIN_PERCENT: Final = Decimal(repr(MIN_CONFIDENCE)) * _PERCENT
_MAX_PERCENT: Final = Decimal(repr(MAX_CONFIDENCE)) * _PERCENT
_INTEGER: Final = re.compile(r"[+-]?\d+")

_NAMES: Final = {
    "calculation": "calculo",
    "parameter": "parametro",
    "confidence": "nivelConfianza",
    "other_confidence": "nivelConfianzaOtro",
    "margin_of_error": "margenError",
    "proportion": "proporcion",
    "std_dev": "desviacionTipica",
    "population_size": "tamanoPoblacion",
    "sample_size": "tamanoMuestra",
}
"""El nombre de cada campo en el formulario, que es el del contrato de la interfaz."""


class SamplingFormError(ValueError):
    """Lo escrito no da todavía una petición de muestreo: el mensaje dice qué falta o qué corregir."""


@dataclass(frozen=True, slots=True)
class SamplingEntry:
    """Lo escrito en el formulario, tal como llega: sin interpretar.

    ``None`` es un campo que no ha llegado; ``""``, uno que se ha dejado vacío.
    """

    calculation: SamplingCalculation | None = None
    parameter: EstimationTarget | None = None
    confidence: ConfidenceChoice | None = None
    other_confidence: str | None = None
    margin_of_error: str | None = None
    proportion: str | None = None
    std_dev: str | None = None
    population_size: str | None = None
    sample_size: str | None = None

    def fields(self) -> tuple[tuple[str, str], ...]:
        """Lo que ha llegado, con el nombre de su campo: lo que se vuelve a enviar para conservarlo."""
        return tuple(
            (name, str(value))
            for attribute, name in _NAMES.items()
            if (value := getattr(self, attribute)) is not None
        )


@dataclass(frozen=True, slots=True)
class SamplingChoice:
    """Una opción de un grupo exclusivo: el valor que se envía, su etiqueta y si está elegida."""

    value: str
    label: str
    checked: bool


@dataclass(frozen=True, slots=True)
class EntryField:
    """Un campo de texto del formulario, con lo escrito y su ayuda o su error (RF-IUS-07)."""

    name: str
    """El nombre del campo, el del contrato."""

    label: str
    value: str
    help: str
    error: str | None
    """Por qué no vale lo escrito, con el rango admisible; ``None`` si vale o está vacío."""

    integer: bool
    """Si se escribe un número entero, para el teclado del dispositivo."""


@dataclass(frozen=True, slots=True)
class SamplingForm:
    """Lo que muestra la zona D con el módulo «Tamaño de muestra»."""

    calculations: tuple[SamplingChoice, ...]
    parameters: tuple[SamplingChoice, ...]
    confidences: tuple[SamplingChoice, ...]
    other_confidence: EntryField | None
    """El nivel de confianza libre, cuando se ha elegido escribir otro."""

    fields: tuple[EntryField, ...]
    """Los datos del estudio que intervienen, en el orden de CU-07."""

    kept: tuple[tuple[str, str], ...]
    """Lo escrito en campos que no intervienen, para devolverlo a su campo si vuelven a hacerlo."""

    pending: tuple[str, ...]
    """Lo que falta para calcular: los datos sin escribir o que corregir."""

    request: SampleSizeRequest | None
    """La petición de ``POST /api/v1/sample-size`` que da lo escrito, si ya la da."""

    @property
    def calculable(self) -> bool:
        return self.request is not None


@dataclass(frozen=True, slots=True)
class _Spec:
    """Un campo de texto que interviene: dónde se lee, cómo se nombra y si es obligatorio."""

    attribute: str
    label: str
    help: str
    integer: bool
    missing: str | None
    """El mensaje que lo pide si está vacío; ``None`` si es opcional."""

    proposed: str = ""
    """Lo que el campo propone mientras no llega nada."""

    @property
    def name(self) -> str:
        return _NAMES[self.attribute]


def _t(key: str, **values: object) -> str:
    return text("pantalla", key, **values)


def _percent_range() -> dict[str, str]:
    """Los límites del nivel de confianza libre, en tanto por ciento: 50 y 99.9 (RF-MUE-02)."""
    return {
        "minimo": format_number(float(_MIN_PERCENT)),
        "maximo": format_number(float(_MAX_PERCENT)),
    }


def _specs(
    calculation: SamplingCalculation, parameter: EstimationTarget, other: bool
) -> list[_Spec]:
    """Los campos de texto que intervienen, en el orden de CU-07: confianza, margen o tamaño
    disponible, proporción o desviación típica, y población."""
    specs: list[_Spec] = []
    if other:
        specs.append(
            _Spec(
                "other_confidence",
                _t("muestra_confianza_otro_campo"),
                _t("muestra_confianza_otro_ayuda", **_percent_range()),
                integer=False,
                missing="muestra_falta_confianza",
            )
        )
    if calculation is SamplingCalculation.SAMPLE_SIZE:
        specs.append(
            _Spec(
                "margin_of_error",
                _t("muestra_campo_margen"),
                _t(f"muestra_margen_ayuda_{parameter.value}"),
                integer=False,
                missing="muestra_falta_margen",
            )
        )
    else:
        specs.append(
            _Spec(
                "sample_size",
                _t("muestra_campo_tamano"),
                _t("muestra_tamano_ayuda"),
                integer=True,
                missing="muestra_falta_tamano",
            )
        )
    if parameter is EstimationTarget.PROPORTION:
        proposed = format_number(DEFAULT_PROPORTION)
        specs.append(
            _Spec(
                "proportion",
                _t("muestra_campo_proporcion"),
                _t("muestra_proporcion_ayuda", propuesta=proposed),
                integer=False,
                missing=None,
                proposed=proposed,
            )
        )
    else:
        specs.append(
            _Spec(
                "std_dev",
                _t("muestra_campo_desviacion"),
                _t("muestra_desviacion_ayuda"),
                integer=False,
                missing="muestra_falta_desviacion",
            )
        )
    specs.append(
        _Spec(
            "population_size",
            _t("muestra_campo_poblacion"),
            _t("muestra_poblacion_ayuda"),
            integer=True,
            missing=None,
        )
    )
    return specs


def _number(spec: _Spec, written: str) -> float | int | str:
    """El número escrito en un campo, o por qué no lo es."""
    if spec.integer:
        if not _INTEGER.fullmatch(written):
            return text("validacion", "int_parsing")
        try:
            return int(written)
        except ValueError:  # más cifras de las que Python convierte
            return text("validacion", "int_parsing")
    number = parse_decimal(written)
    if number is None:
        return text("validacion", "float_parsing")
    return float(number)


def _free_confidence(written: str) -> float | str:
    """El nivel de confianza libre, de tanto por ciento a tanto por uno, o por qué no vale.

    En aritmética decimal: en doble precisión, 99.9 / 100 da 0.9990000000000001, que el núcleo
    rechazaría por pasar de 0.999 (RF-MUE-02).
    """
    if parse_decimal(written) is None:
        return text("validacion", "float_parsing")
    percent = Decimal(written.replace(",", "."))
    if not _MIN_PERCENT <= percent <= _MAX_PERCENT:
        return text("validacion", "fuera_de_rango_cerrado", **_percent_range())
    return float(percent / _PERCENT)


_Choices = tuple[SamplingChoice, ...]


def _choices(
    calculation: SamplingCalculation, parameter: EstimationTarget, confidence: ConfidenceChoice
) -> tuple[_Choices, _Choices, _Choices]:
    """Las opciones de los tres grupos exclusivos, con la elegida marcada: qué se calcula, qué
    parámetro se estima y con qué nivel de confianza."""
    calculations = tuple(
        SamplingChoice(option.value, _t(f"muestra_calculo_{option.value}"), option is calculation)
        for option in SamplingCalculation
    )
    parameters = tuple(
        SamplingChoice(option.value, _t(f"muestra_parametro_{option.value}"), option is parameter)
        for option in EstimationTarget
    )
    confidences = tuple(
        SamplingChoice(
            option,
            _t("muestra_confianza_otro")
            if option == OTHER_CONFIDENCE
            else _t("muestra_confianza_nivel", nivel=option),
            option == confidence,
        )
        for option in CONFIDENCE_CHOICES
    )
    return calculations, parameters, confidences


def build_sampling_form(entry: SamplingEntry) -> SamplingForm:
    """El formulario para lo escrito: sus opciones, sus campos con su ayuda o su error, lo que
    falta y, si no falta nada, la petición que da.

    Lo escrito se valida con el esquema de ``POST /api/v1/sample-size``, de modo que un dato
    rechazado lo está por el mismo motivo y con el mismo mensaje que en la interfaz.
    """
    calculation = entry.calculation or SamplingCalculation.SAMPLE_SIZE
    parameter = entry.parameter or EstimationTarget.PROPORTION
    confidence = entry.confidence or DEFAULT_CONFIDENCE
    other = confidence == OTHER_CONFIDENCE
    specs = _specs(calculation, parameter, other)
    shown = {
        spec.name: spec.proposed if (raw := getattr(entry, spec.attribute)) is None else raw
        for spec in specs
    }

    values: dict[str, float | int] = {}
    if not other:
        values[_NAMES["confidence"]] = float(Decimal(confidence) / _PERCENT)
    errors: dict[str, str] = {}
    missing: list[str] = []
    for spec in specs:
        written = shown[spec.name].strip()
        if not written:
            if spec.missing is not None:
                missing.append(_t(spec.missing))
            continue
        if spec.attribute == "other_confidence":
            parsed, name = _free_confidence(written), _NAMES["confidence"]
        else:
            parsed, name = _number(spec, written), spec.name
        if isinstance(parsed, str):
            errors[spec.name] = parsed
        else:
            values[name] = parsed

    request: SampleSizeRequest | None = None
    try:
        request = SampleSizeRequest.model_validate(
            {_NAMES["calculation"]: calculation.value, _NAMES["parameter"]: parameter.value}
            | values
        )
    except ValidationError as error:
        for problem in error.errors(include_url=False):
            if problem["type"] in {"requerido", "missing"}:
                continue  # lo que falta se pide, no es un error
            location = str(problem["loc"][0]) if problem["loc"] else ""
            if location == _NAMES["confidence"]:
                location = _NAMES["other_confidence"]
            errors.setdefault(location, validation_message(problem))
    if missing or errors:
        request = None

    fields = [
        EntryField(
            name=spec.name,
            label=spec.label,
            value=shown[spec.name],
            help=spec.help,
            error=errors.get(spec.name),
            integer=spec.integer,
        )
        for spec in specs
    ]
    other_field = fields.pop(0) if other else None  # el nivel libre va con los niveles
    in_use = {spec.attribute for spec in specs} | {"calculation", "parameter", "confidence"}
    calculations, parameters, confidences = _choices(calculation, parameter, confidence)
    return SamplingForm(
        calculations=calculations,
        parameters=parameters,
        confidences=confidences,
        other_confidence=other_field,
        fields=tuple(fields),
        kept=tuple(
            (name, value)
            for attribute, name in _NAMES.items()
            if attribute not in in_use and (value := getattr(entry, attribute)) is not None
        ),
        pending=(*missing, *((_t("muestra_corrija"),) if errors else ())),
        request=request,
    )


def sampling_request(entry: SamplingEntry) -> SampleSizeRequest:
    """La petición que da lo escrito, validada como en la interfaz de programación.

    Raises:
        SamplingFormError: si falta algún dato, con lo que falta, o si alguno no vale, con su campo
            y el motivo.
    """
    form = build_sampling_form(entry)
    if form.request is not None:
        return form.request
    fields = [
        *((form.other_confidence,) if form.other_confidence is not None else ()),
        *form.fields,
    ]
    for field in fields:
        if field.error is not None:
            raise SamplingFormError(_t("muestra_error", campo=field.label, mensaje=field.error))
    raise SamplingFormError(form.pending[0] if form.pending else _t("muestra_corrija"))
