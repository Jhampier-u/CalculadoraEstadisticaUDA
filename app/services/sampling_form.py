"""El formulario del módulo «Tamaño de muestra» de la zona D (CU-07, Tabla 19).

RF-MUE-01, RF-MUE-02, RF-MUE-08, RF-MUE-09, RF-MUE-10 y RF-IUS-07. La pantalla no tiene cálculo
propio (apartado 4.1.2): lo que se escribe aquí se convierte en la misma petición que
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
- **La desviación típica de una variable cargada, con un clic** (RF-MUE-10, CU-07 4b). Con la
  media y datos cargados, se ofrece tomarla de cada variable métrica de la que se puede calcular y
  no vale 0. La calcula el núcleo, con la base y los decimales del convenio vigente, y bajo el campo
  queda de dónde sale, para poder citarla: «s de «Puntaje», muestral (n − 1), 24 válidos». La
  procedencia viaja con lo escrito y se quita si deja de ser cierta: si se escribe otra s, o si los
  datos de la variable cambian, lo que además se anuncia.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.errors import validation_message
from app.resources import text
from app.schemas.common import CORE_VARIANCE_BASE, EstimationTarget, VarianceBase
from app.schemas.sampling import SampleSizeRequest, SamplingCalculation
from app.services.presentation import present_number
from core.compatibility import check_measure
from core.descriptive import std_dev
from core.explain import format_number
from core.models import CalcOptions
from core.sampling import DEFAULT_PROPORTION, MAX_CONFIDENCE, MIN_CONFIDENCE
from core.scales import TypedVariable, parse_decimal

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
    "SamplingNotice",
    "SourceView",
    "StdDevOffer",
    "StdDevSource",
    "StdDevTake",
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
    "std_dev_source": "desviacionTipicaOrigen",
    "population_size": "tamanoPoblacion",
    "sample_size": "tamanoMuestra",
}
"""El nombre de cada campo en el formulario, que es el del contrato de la interfaz. La procedencia
de la desviación típica no es del contrato: solo viaja en la pantalla (RF-MUE-10)."""

_STD_DEV: Final = "desv_tipica"
"""La desviación típica en la matriz de compatibilidad y en el catálogo (Tabla 16)."""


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
    std_dev_source: str | None = None
    """De dónde se tomó la desviación típica escrita, en JSON (:class:`StdDevSource`)."""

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
class StdDevTake:
    """«Tomar s» de una variable cargada (RF-MUE-10): de cuál, y con el convenio vigente de la zona E.

    Solo intervienen la base de la desviación típica y los decimales de presentación (Tabla 17).
    """

    variable: str
    variance_base: VarianceBase
    decimals: int


class StdDevSource(BaseModel):
    """De dónde sale la desviación típica escrita, cuando se ha tomado de una variable (RF-MUE-10).

    Es lo que hace citable la cifra: la variable, la base, los valores válidos con que se calculó y
    los decimales con que se escribió. Viaja en la pantalla, en JSON, junto a lo escrito.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        validate_by_alias=True,
        validate_by_name=True,
        serialize_by_alias=True,
    )

    variable: str = Field(min_length=1)
    variance_base: VarianceBase = Field(alias="base")
    valid_n: int = Field(alias="validos", ge=2)
    decimals: int = Field(alias="decimales", ge=0, le=10)
    """Los de presentación (Tabla 17): de 0 a 10."""

    value: str = Field(alias="valor", min_length=1)
    """La desviación típica tal como se escribió en el campo."""

    def take(self) -> StdDevTake:
        """La misma petición que la tomó: volver a hacerla dice si todavía es cierta."""
        return StdDevTake(self.variable, self.variance_base, self.decimals)


@dataclass(frozen=True, slots=True)
class StdDevOffer:
    """Una variable de la que se ofrece tomar la desviación típica con un clic (RF-MUE-10)."""

    position: int
    """Su columna en la rejilla, desde 1."""

    name: str
    label: str


@dataclass(frozen=True, slots=True)
class SourceView:
    """La procedencia de lo escrito en un campo: a la vista, y para volver a enviarla oculta."""

    name: str
    """El nombre del campo oculto que la lleva."""

    text: str
    state: str


NoticeKind = Literal["announcement", "warning", "error"]


@dataclass(frozen=True, slots=True)
class SamplingNotice:
    """Lo que la zona D anuncia en su región de estado tras pintar el formulario."""

    text: str
    kind: NoticeKind
    """``announcement``, solo para el lector de pantalla, porque lo que dice ya se ve junto al campo;
    ``warning``, a la vista; ``error``, a la vista y señalado como error."""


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

    source: SourceView | None = None
    """De dónde sale lo escrito, si se ha tomado de una variable (RF-MUE-10)."""

    offers: tuple[StdDevOffer, ...] = ()
    """Las variables de las que se puede tomar lo que pide el campo con un clic (RF-MUE-10)."""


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

    notice: SamplingNotice | None = None
    """Lo que se anuncia: la desviación típica tomada, por qué no se ha podido tomar o que su
    procedencia se ha retirado (RF-MUE-10)."""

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


# ─────────────────────────── la desviación típica de una variable (RF-MUE-10) ───────────────────────────


def _offered(column: TypedVariable) -> bool:
    """Si se ofrece tomar s de una variable: si admite la desviación típica (Tabla 16), lo que deja
    fuera las categóricas y los identificadores, y tiene dos valores distintos, sin los que s no se
    calcula o vale 0, que el cálculo del tamaño de muestra no admite."""
    variable = column.variable
    if check_measure(_STD_DEV, variable) is not None:
        return False
    values = variable.numeric_values()
    return any(value != values[0] for value in values[1:])


def _offers(variables: Sequence[TypedVariable] | None) -> tuple[StdDevOffer, ...]:
    if variables is None:
        return ()
    return tuple(
        StdDevOffer(
            index + 1, column.variable.name, _t("muestra_tomar", variable=column.variable.name)
        )
        for index, column in enumerate(variables)
        if _offered(column)
    )


def _written(value: float, decimals: int) -> str:
    """s tal como se escribe en el campo: con los decimales de presentación, como la presenta la
    pantalla (Tabla 17). Si con ellos se leería 0, o enseñaría cifras que el doble no guarda, en
    notación exponencial, que el campo también lee."""
    presented = present_number(value, decimals)
    return presented if parse_decimal(presented) is not None else f"{value:.{decimals}e}"


def _taken(variables: Sequence[TypedVariable], take: StdDevTake) -> StdDevSource | str:
    """La desviación típica de una variable, con su procedencia, o por qué no se puede tomar.

    La calcula el núcleo, con la base del convenio vigente (Anexo A.2), y se escribe con sus
    decimales de presentación.
    """
    column = next((c for c in variables if c.variable.name == take.variable), None)
    if column is None or not _offered(column):
        return _t("muestra_tomar_no_disponible", variable=take.variable)
    options = CalcOptions(
        variance_basis=CORE_VARIANCE_BASE[take.variance_base], decimals=take.decimals
    )
    result = std_dev(column.variable, options)
    if result.value is None:  # no cabe en doble precisión (Tabla 31)
        reason = result.not_computable_reason or ""
        motive = reason[:1].upper() + reason[1:]
        return _t("muestra_tomar_no_calculable", variable=take.variable, motivo=motive)
    if not isinstance(result.value, float) or not result.value > 0:
        return _t("muestra_tomar_no_disponible", variable=take.variable)
    return StdDevSource(
        variable=take.variable,
        variance_base=take.variance_base,
        valid_n=result.used_n,
        decimals=take.decimals,
        value=_written(result.value, take.decimals),
    )


def _recorded(entry: SamplingEntry) -> StdDevSource | None:
    """La procedencia que viaja con lo escrito, si se lee y todavía es la de la s escrita."""
    if entry.std_dev_source is None or entry.std_dev is None:
        return None
    try:
        source = StdDevSource.model_validate_json(entry.std_dev_source)
    except ValidationError:
        return None
    return source if source.value == entry.std_dev else None


def _source_view(source: StdDevSource) -> SourceView:
    base = _t(f"muestra_base_{source.variance_base.value}")
    return SourceView(
        name=_NAMES["std_dev_source"],
        text=_t("muestra_origen", variable=source.variable, base=base, validos=source.valid_n),
        state=source.model_dump_json(),
    )


def _std_dev_source(
    entry: SamplingEntry,
    variables: Sequence[TypedVariable] | None,
    take: StdDevTake | None,
) -> tuple[SamplingEntry, StdDevSource | None, SamplingNotice | None]:
    """Lo escrito, con la s tomada si se ha pedido, su procedencia y lo que hay que anunciar.

    Una procedencia que ya no es cierta se retira: si los datos se han podido leer y volver a tomar
    s con la misma petición no da lo mismo, porque la variable ha cambiado o ya no está.
    """
    source = _recorded(entry)
    notice: SamplingNotice | None = None
    if source is not None and variables is not None and _taken(variables, source.take()) != source:
        notice = SamplingNotice(_t("muestra_origen_retirado", variable=source.variable), "warning")
        source = None
    if take is not None:
        taken = _t("muestra_tomar_sin_datos") if variables is None else _taken(variables, take)
        if isinstance(taken, str):
            notice = SamplingNotice(taken, "error")
        else:
            # Lo tomado y su procedencia se ven junto al campo: el anuncio es para el lector.
            source, entry = taken, replace(entry, std_dev=taken.value)
            origin = _source_view(taken).text
            said = _t("muestra_tomada", valor=taken.value, origen=origin)
            notice = SamplingNotice(said, "announcement")
    state = None if source is None else source.model_dump_json()
    return replace(entry, std_dev_source=state), source, notice


def build_sampling_form(
    entry: SamplingEntry,
    variables: Sequence[TypedVariable] | None = None,
    take: StdDevTake | None = None,
) -> SamplingForm:
    """El formulario para lo escrito: sus opciones, sus campos con su ayuda o su error, lo que
    falta y, si no falta nada, la petición que da.

    Lo escrito se valida con el esquema de ``POST /api/v1/sample-size``, de modo que un dato
    rechazado lo está por el mismo motivo y con el mismo mensaje que en la interfaz.

    Args:
        entry: lo escrito.
        variables: las variables cargadas en la sesión, de las que se puede tomar la desviación
            típica (RF-MUE-10); ``None`` si no se han podido leer. Sin ellas, el formulario funciona
            igual (RF-MUE-09).
        take: la desviación típica que se pide tomar de una variable, con el convenio vigente.
    """
    calculation = entry.calculation or SamplingCalculation.SAMPLE_SIZE
    parameter = entry.parameter or EstimationTarget.PROPORTION
    confidence = entry.confidence or DEFAULT_CONFIDENCE
    other = confidence == OTHER_CONFIDENCE
    source: SourceView | None = None
    offers: tuple[StdDevOffer, ...] = ()
    notice: SamplingNotice | None = None
    if parameter is EstimationTarget.MEAN:
        entry, recorded, notice = _std_dev_source(entry, variables, take)
        source = None if recorded is None else _source_view(recorded)
        offers = _offers(variables)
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
            source=source if spec.attribute == "std_dev" else None,
            offers=offers if spec.attribute == "std_dev" else (),
        )
        for spec in specs
    ]
    other_field = fields.pop(0) if other else None  # el nivel libre va con los niveles
    in_use = {spec.attribute for spec in specs} | {"calculation", "parameter", "confidence"}
    if "std_dev" in in_use:
        in_use.add("std_dev_source")  # la procedencia va con su campo, si todavía es cierta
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
        notice=notice,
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
