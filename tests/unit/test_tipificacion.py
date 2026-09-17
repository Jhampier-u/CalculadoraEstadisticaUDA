"""Tipificación de variables: aplicar una escala a los datos y cambiarla (RF-TIP-01 a RF-TIP-07).

Los datos de una columna son celdas tal como se escribieron o importaron. Tipificarla es
leerlas con una escala: la inferida (RF-TIP-01, RF-TIP-02) o la que declara el usuario
(RF-TIP-03 a RF-TIP-06). Una celda que no encaja en la escala no impide nada: se señala
y no se usa (RF-DAT-07). Cambiar la escala recalcula lo que sigue siendo aplicable y
retira, con su motivo, lo que deja de serlo (RF-TIP-04).

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from core.analysis import AnalysisEntry, MeasureSelection, Outcome
from core.compatibility import Rejection, RejectionKind
from core.descriptive import mean
from core.models import (
    CellValue,
    ChartType,
    DomainError,
    FrequencyMode,
    FrequencyTable,
    LineOrder,
    Result,
    Scale,
    Variable,
)
from core.scales import (
    ChartChoice,
    IncompatibilityKind,
    TypedVariable,
    Typing,
    Withdrawals,
    category_text,
    infer_typing,
    parse_decimal,
    retype,
    type_variable,
    withdrawn_by_change,
)

PUNTAJE = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip
FACULTAD = (
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
)  # fmt: skip
SATISFACCION = ("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta")  # fmt: skip
ORDEN = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
ORDINAL = Typing(scale=Scale.ORDINAL, categories=ORDEN)


def _resultado(entradas: tuple[AnalysisEntry, ...], clave: str) -> Outcome:
    for entrada in entradas:
        if entrada.key == clave:
            return entrada.outcome
    raise AssertionError(f"sin entrada {clave}")


# ─────────────────────────────── inferencia (RF-TIP-01 a RF-TIP-03) ───────────────────────────────


def test_sin_escala_declarada_se_infiere() -> None:
    puntaje = type_variable("Puntaje", PUNTAJE)
    facultad = type_variable("Facultad", FACULTAD)
    assert (puntaje.inferred, puntaje.typing) == (True, Typing(scale=Scale.METRIC))
    assert (facultad.inferred, facultad.typing) == (True, Typing(scale=Scale.NOMINAL))


def test_mas_de_15_textos_distintos_se_marcan_como_identificador() -> None:
    estudiantes = tuple(f"Estudiante {i:02d}" for i in range(1, 25))
    assert infer_typing(estudiantes) == Typing(scale=Scale.NOMINAL, identifier=True)
    assert type_variable("Estudiante", estudiantes).variable.identifier is True


def test_la_escala_ordinal_nunca_se_infiere_la_declara_el_usuario_con_su_orden() -> None:
    """RF-TIP-03: el orden de «Muy baja < … < Muy alta» no se deduce de los datos."""
    assert type_variable("Satisfacción", SATISFACCION).typing.scale is Scale.NOMINAL
    declarada = type_variable("Satisfacción", SATISFACCION, ORDINAL)
    assert declarada.inferred is False
    assert declarada.variable.category_order() == ORDEN


@pytest.mark.parametrize(
    "tipificacion",
    [
        {"scale": Scale.ORDINAL},
        {"scale": Scale.ORDINAL, "categories": ()},
        {"scale": Scale.ORDINAL, "categories": ("Alta", "Alta")},
        {"scale": Scale.NOMINAL, "categories": ORDEN},
        {"scale": Scale.METRIC, "identifier": True},
        {"scale": Scale.ORDINAL, "categories": ORDEN, "identifier": True},
    ],
    ids=[
        "ordinal_sin_orden",
        "orden_vacio",
        "orden_repetido",
        "orden_sin_ordinal",
        "identificador_metrico",
        "identificador_ordinal",
    ],
)
def test_una_tipificacion_incoherente_no_se_puede_construir(
    tipificacion: dict[str, object],
) -> None:
    with pytest.raises(DomainError):
        Typing(**tipificacion)  # type: ignore[arg-type]


# ─────────────────────────────── celdas incompatibles (RF-DAT-07) ───────────────────────────────


def test_un_texto_en_una_variable_metrica_se_senala_y_no_se_usa() -> None:
    celdas: list[int | str] = list(PUNTAJE)
    celdas[8] = "N/A"
    puntaje = type_variable("Puntaje", tuple(celdas), Typing(scale=Scale.METRIC))
    (incompatible,) = puntaje.incompatible
    assert (incompatible.position, incompatible.value, incompatible.kind) == (
        8,
        "N/A",
        IncompatibilityKind.NOT_NUMERIC,
    )
    assert "«N/A»" in incompatible.reason
    assert puntaje.variable.values[8] is None
    assert (puntaje.valid_n, puntaje.empty_n, puntaje.incompatible_n) == (23, 0, 1)
    sin_el_caso_9 = Variable(
        name="Puntaje", scale=Scale.METRIC, values=tuple(v for i, v in enumerate(PUNTAJE) if i != 8)
    )
    assert mean(puntaje.variable).value == mean(sin_el_caso_9).value


def test_un_numero_que_no_cabe_en_doble_precision_se_senala() -> None:
    puntaje = type_variable("Puntaje", (62, 10**400, float("inf")), Typing(scale=Scale.METRIC))
    assert [i.kind for i in puntaje.incompatible] == [IncompatibilityKind.NOT_REPRESENTABLE] * 2
    assert puntaje.valid_n == 1


def test_una_categoria_que_no_figura_en_el_orden_declarado_se_senala() -> None:
    """Con «N/A» escrito en el caso 5, el Anexo B.8 sigue dando 12 casos válidos."""
    celdas = list(SATISFACCION)
    celdas[4] = "N/A"
    satisfaccion = type_variable("Satisfacción", tuple(celdas), ORDINAL)
    (incompatible,) = satisfaccion.incompatible
    assert (incompatible.position, incompatible.kind) == (
        4,
        IncompatibilityKind.UNDECLARED_CATEGORY,
    )
    assert satisfaccion.variable.valid_n == 12


@pytest.mark.parametrize(
    ("celdas", "tipificacion", "motivo"),
    [
        (
            (62, "N/A"),
            Typing(scale=Scale.METRIC),
            "«N/A» no es un número, y la variable es métrica: corrija el valor o cambie la escala "
            "de la columna.",
        ),
        (
            (62, 10**400),
            Typing(scale=Scale.METRIC),
            "El valor no es un número finito que quepa en doble precisión: corrija el valor o "
            "cambie la escala de la columna.",
        ),
        (
            ("Alta", "Regular"),
            ORDINAL,
            "«Regular» no figura en el orden de categorías declarado: corrija el valor o añada la "
            "categoría al orden de la columna.",
        ),
    ],
    ids=["texto_en_metrica", "numero_que_no_cabe", "categoria_sin_declarar"],
)
def test_el_motivo_de_una_celda_incompatible_dice_que_hacer_con_ella(
    celdas: tuple[CellValue, ...], tipificacion: Typing, motivo: str
) -> None:
    """RF-IUS-07: la causa y la acción correctora. La fila y la columna las pone quien lo muestra:
    la rejilla, la importación y ``incidencias`` en la interfaz de programación."""
    (incompatible,) = type_variable("V", celdas, tipificacion).incompatible
    assert incompatible.reason == motivo


def test_los_numeros_de_una_ordinal_se_comparan_con_su_orden_como_texto() -> None:
    likert = type_variable(
        "Acuerdo", (1, 2, 3, 2.0, None), Typing(scale=Scale.ORDINAL, categories=("1", "2", "3"))
    )
    assert likert.incompatible == ()
    assert likert.variable.values == ("1", "2", "3", "2", None)


@pytest.mark.parametrize(
    ("valor", "texto"), [(3, "3"), (2.0, "2"), (2.5, "2.5"), (-0.125, "-0.125"), ("Alta", "Alta")]
)
def test_el_texto_de_una_categoria(valor: int | float | str, texto: str) -> None:
    assert category_text(valor) == texto


def test_una_nominal_conserva_sus_numeros() -> None:
    codigos = type_variable("Código", (1, 2, 2, None), Typing(scale=Scale.NOMINAL))
    assert codigos.variable.values == (1, 2, 2, None)


def test_una_celda_en_blanco_es_un_valor_ausente() -> None:
    """RF-DAT-06, también cuando llega como texto vacío."""
    facultad = type_variable("Facultad", ("", "  ", "Diseño"), Typing(scale=Scale.NOMINAL))
    assert facultad.variable.values == (None, None, "Diseño")
    assert (facultad.valid_n, facultad.empty_n) == (1, 2)


# ─────────────────────────────── recuentos (RF-TIP-07) ───────────────────────────────


def test_cada_variable_muestra_validos_ausentes_y_categorias_distintas() -> None:
    satisfaccion = type_variable("Satisfacción", SATISFACCION, ORDINAL)
    assert (
        satisfaccion.valid_n,
        satisfaccion.empty_n,
        satisfaccion.incompatible_n,
        satisfaccion.categories_n,
    ) == (12, 1, 0, 5)
    assert type_variable("Facultad", FACULTAD).categories_n == 5
    assert type_variable("Puntaje", PUNTAJE).categories_n is None


# ─────────────────────────────── cambios de tipificación ───────────────────────────────


def test_un_cambio_sin_escala_conserva_la_escala_y_el_orden() -> None:
    assert ORDINAL.changed(discrete=True) == Typing(
        scale=Scale.ORDINAL, categories=ORDEN, discrete=True
    )


def test_al_dejar_de_ser_ordinal_se_olvida_el_orden() -> None:
    assert ORDINAL.changed(scale=Scale.NOMINAL) == Typing(scale=Scale.NOMINAL)


def test_al_dejar_de_ser_nominal_se_quita_la_marca_de_identificador() -> None:
    identificador = Typing(scale=Scale.NOMINAL, identifier=True)
    assert identificador.changed(scale=Scale.ORDINAL, categories=("A", "B")).identifier is False
    assert identificador.changed(scale=Scale.METRIC).identifier is False
    assert identificador.changed(identifier=False) == Typing(scale=Scale.NOMINAL)


# ─────────────────────────────── consecuencias (RF-TIP-04) ───────────────────────────────


def test_declarar_ordinal_satisfaccion_recalcula_la_tabla_en_el_orden_declarado() -> None:
    """Anexo B.8: de nominal a ordinal no se retira nada y la tabla pasa al orden de la Tabla 43."""
    nominal = type_variable("Satisfacción", SATISFACCION)
    seleccion = MeasureSelection(measures=("n", "moda", "tabla_frecuencias"))
    antes = retype(nominal, nominal.typing, selection=seleccion)
    tabla_nominal = _resultado(antes.entries, "tabla_frecuencias")
    assert isinstance(tabla_nominal, FrequencyTable)
    assert [c.label for c in tabla_nominal.classes] == [
        "Alta",
        "Media",
        "Baja",
        "Muy alta",
        "Muy baja",
    ]

    despues = retype(
        nominal,
        nominal.typing.changed(scale=Scale.ORDINAL, categories=ORDEN),
        selection=seleccion,
        charts=(ChartChoice(ChartType.BAR), ChartChoice(ChartType.PIE)),
    )
    assert (despues.withdrawn_measures, despues.withdrawn_charts) == ((), ())
    assert despues.typed.inferred is False
    tabla = _resultado(despues.entries, "tabla_frecuencias")
    assert isinstance(tabla, FrequencyTable)
    assert [(c.label, c.absolute) for c in tabla.classes] == [
        ("Muy baja", 1),
        ("Baja", 2),
        ("Media", 3),
        ("Alta", 4),
        ("Muy alta", 2),
    ]
    moda = _resultado(despues.entries, "moda")
    assert isinstance(moda, Result) and moda.value == ("Alta",)


def test_pasar_puntaje_a_nominal_retira_lo_que_la_nominal_no_admite_con_su_motivo() -> None:
    puntaje = type_variable("Puntaje", PUNTAJE)
    seleccion = MeasureSelection(
        measures=(
            "n",
            "media",
            "mediana",
            "moda",
            "desv_tipica",
            "ric",
            "tabla_frecuencias",
            "diagrama_caja",
        )
    )
    graficos = (
        ChartChoice(ChartType.HISTOGRAM),
        ChartChoice(ChartType.BOX),
        ChartChoice(ChartType.LINE, line_order=LineOrder.ROW_INDEX),
        ChartChoice(ChartType.BAR, grouped=True),
        ChartChoice(ChartType.PIE, grouped=True),
    )
    cambio = retype(
        puntaje, puntaje.typing.changed(scale=Scale.NOMINAL), selection=seleccion, charts=graficos
    )

    assert [r.subject for r in cambio.withdrawn_measures] == [
        "media",
        "mediana",
        "desv_tipica",
        "ric",
        "diagrama_caja",
    ]
    assert [r.subject for r in cambio.withdrawn_charts] == ["histogram", "box", "line"]
    for retirado in (*cambio.withdrawn_measures, *cambio.withdrawn_charts):
        assert isinstance(retirado, Rejection)
        assert "«Puntaje» es nominal" in retirado.reason

    assert [e.key for e in cambio.entries] == ["n", "moda", "tabla_frecuencias"]
    moda = _resultado(cambio.entries, "moda")
    assert isinstance(moda, Result) and moda.value == (68,)  # Tabla 36: la moda de Puntaje
    tabla = _resultado(cambio.entries, "tabla_frecuencias")
    assert isinstance(tabla, FrequencyTable) and tabla.mode is FrequencyMode.BY_VALUE


def test_pasar_facultad_a_metrica_senala_sus_textos_y_no_calcula_sin_valores_validos() -> None:
    facultad = type_variable("Facultad", FACULTAD)
    cambio = retype(
        facultad,
        facultad.typing.changed(scale=Scale.METRIC),
        selection=MeasureSelection(measures=("media", "moda", "tabla_frecuencias")),
        charts=(ChartChoice(ChartType.BAR), ChartChoice(ChartType.PIE)),
    )
    assert (cambio.typed.valid_n, cambio.typed.incompatible_n) == (0, 24)
    assert cambio.withdrawn_measures == ()
    for entrada in cambio.entries:
        assert isinstance(entrada.outcome, Result) and not entrada.outcome.is_computable, (
            entrada.key
        )
    assert [(r.subject, r.kind) for r in cambio.withdrawn_charts] == [
        ("bar", RejectionKind.GROUPING_REQUIRED),
        ("pie", RejectionKind.GROUPING_REQUIRED),
    ]


def test_desmarcar_un_identificador_lo_devuelve_al_analisis() -> None:
    estudiantes = type_variable("Estudiante", tuple(f"Estudiante {i:02d}" for i in range(1, 25)))
    seleccion = MeasureSelection(measures=("n", "moda"))
    marcado = retype(estudiantes, estudiantes.typing, selection=seleccion)
    assert [r.kind for r in marcado.withdrawn_measures] == [RejectionKind.IDENTIFIER_EXCLUDED] * 2
    incluido = retype(
        estudiantes, estudiantes.typing.changed(identifier=False), selection=seleccion
    )
    assert incluido.withdrawn_measures == ()
    assert [e.key for e in incluido.entries] == ["n", "moda"]


def test_reordenar_las_categorias_recalcula_los_cuartiles() -> None:
    """RF-TIP-05: con el orden invertido, la mediana del Anexo B.8 pasa de «Media» a «Alta»."""
    satisfaccion = type_variable("Satisfacción", SATISFACCION, ORDINAL)
    seleccion = MeasureSelection(measures=("mediana",))
    (antes,) = retype(satisfaccion, satisfaccion.typing, selection=seleccion).entries
    invertido = satisfaccion.typing.changed(categories=tuple(reversed(ORDEN)))
    (despues,) = retype(satisfaccion, invertido, selection=seleccion).entries
    assert isinstance(antes.outcome, Result) and antes.outcome.value == "Media"
    assert isinstance(despues.outcome, Result) and despues.outcome.value == "Alta"


def test_retipificar_conserva_nombre_celdas_y_unidad() -> None:
    puntaje = type_variable("Puntaje", PUNTAJE, unit="puntos")
    cambio = retype(puntaje, puntaje.typing.changed(scale=Scale.NOMINAL))
    assert isinstance(cambio.typed, TypedVariable)
    assert (cambio.typed.variable.name, cambio.typed.cells, cambio.typed.variable.unit) == (
        "Puntaje",
        PUNTAJE,
        "puntos",
    )
    assert cambio.entries == ()


# ─────────────────────────────── entrada con coma decimal (RF-DAT-05) ───────────────────────────────


@pytest.mark.parametrize(
    ("texto", "numero"),
    [
        ("74,5", 74.5),
        ("74.5", 74.5),
        ("62", 62),
        ("-3,25", -3.25),
        ("+0,5", 0.5),
        (",5", 0.5),
        ("1,5E3", 1500.0),
        (" 71 ", 71),
    ],
)
def test_un_numero_escrito_con_coma_o_punto_decimal_se_lee(texto: str, numero: float) -> None:
    leido = parse_decimal(texto)
    assert leido == numero
    assert type(leido) is type(numero)


@pytest.mark.parametrize(
    "texto", ["1.234,5", "1,2,3", "N/A", "", "74,", "12 345", "1e400", "nan", "0x1F"]
)
def test_lo_que_no_es_un_numero_decimal_simple_no_se_lee(texto: str) -> None:
    """Sin separador de miles: en la rejilla, «1.234,5» no es un número."""
    assert parse_decimal(texto) is None


def test_una_columna_de_textos_numericos_se_infiere_metrica_y_se_lee_como_numeros() -> None:
    """RF-TIP-02 con lo que escribe la rejilla: «74,5» es un número."""
    puntaje = type_variable("Puntaje", ("74,5", "71", None, "68.25"))
    assert puntaje.typing.scale is Scale.METRIC
    assert puntaje.variable.values == (74.5, 71, None, 68.25)
    assert infer_typing(("74,5", "N/A")).scale is Scale.NOMINAL


def test_en_una_metrica_declarada_el_texto_numerico_se_lee_y_el_otro_se_senala() -> None:
    puntaje = type_variable("Puntaje", ("74,5", "1.234,5"), Typing(scale=Scale.METRIC))
    assert puntaje.variable.values == (74.5, None)
    assert [i.position for i in puntaje.incompatible] == [1]


def test_una_nominal_conserva_los_textos_tal_como_se_escribieron() -> None:
    """Los códigos «01» y «02» no pierden su cero al declararlos nominales."""
    codigos = type_variable("Código", ("01", "02"), Typing(scale=Scale.NOMINAL))
    assert codigos.variable.values == ("01", "02")


# ─────────────────────────────── lo que retira un cambio de escala ───────────────────────────────


def test_pasar_de_metrica_a_nominal_retira_lo_que_la_nominal_no_admite() -> None:
    """Sin conocer el análisis: las medidas y los gráficos que la nueva escala deja de admitir."""
    antes = type_variable("Puntaje", PUNTAJE)
    despues = type_variable("Puntaje", PUNTAJE, Typing(scale=Scale.NOMINAL))
    retirado = withdrawn_by_change(antes, despues)
    assert [r.subject for r in retirado.measures] == [
        "suma", "media", "mediana", "varianza", "desv_tipica", "minimo", "maximo", "rango",
        "q1", "q2", "q3", "ric", "percentil", "cv", "error_tipico", "asimetria", "curtosis",
        "diagrama_caja",
    ]  # fmt: skip
    assert [r.subject for r in retirado.charts] == ["histogram", "box", "line"]
    assert all("«Puntaje» es nominal" in r.reason for r in (*retirado.measures, *retirado.charts))


def test_declarar_ordinal_una_nominal_no_retira_nada() -> None:
    antes = type_variable("Satisfacción", SATISFACCION)
    despues = type_variable("Satisfacción", SATISFACCION, ORDINAL)
    assert withdrawn_by_change(antes, despues) == Withdrawals(measures=(), charts=())


def test_pasar_de_nominal_a_metrica_retira_las_barras_y_el_pastel_sin_agrupar() -> None:
    antes = type_variable("Facultad", FACULTAD)
    despues = type_variable("Facultad", FACULTAD, Typing(scale=Scale.METRIC))
    retirado = withdrawn_by_change(antes, despues)
    assert retirado.measures == ()
    assert [(r.subject, r.kind) for r in retirado.charts] == [
        ("bar", RejectionKind.GROUPING_REQUIRED),
        ("pie", RejectionKind.GROUPING_REQUIRED),
    ]


def test_marcar_una_variable_como_identificador_la_retira_de_todo() -> None:
    antes = type_variable("Facultad", FACULTAD)
    despues = type_variable("Facultad", FACULTAD, Typing(scale=Scale.NOMINAL, identifier=True))
    retirado = withdrawn_by_change(antes, despues)
    assert {r.kind for r in (*retirado.measures, *retirado.charts)} == {
        RejectionKind.IDENTIFIER_EXCLUDED
    }
    assert len(retirado.measures) == 4 and len(retirado.charts) == 2


def test_desmarcar_un_identificador_no_retira_nada() -> None:
    """Un identificador no tenía nada admitido, así que no hay nada que retirar."""
    estudiantes = tuple(f"Estudiante {i:02d}" for i in range(1, 25))
    antes = type_variable("Estudiante", estudiantes)
    despues = type_variable("Estudiante", estudiantes, Typing(scale=Scale.NOMINAL))
    assert withdrawn_by_change(antes, despues) == Withdrawals(measures=(), charts=())


def test_una_tipificacion_guardada_como_inferida_se_lee_como_inferida() -> None:
    """Al leer un conjunto guardado, la tipificación viene dada, pero la inferió el sistema."""
    guardada = type_variable("Puntaje", PUNTAJE, Typing(scale=Scale.METRIC), inferred=True)
    assert guardada.inferred is True
    assert type_variable("Puntaje", PUNTAJE, Typing(scale=Scale.METRIC)).inferred is False
