"""Tabla de frecuencias e intervalos de clase, contrastada con las Tablas 38 y 39.

El criterio de cierre de E-05 exige reproducir ambas tablas exactamente,
**incluido el ajuste por redondeo**: con los datos de Facultad, las frecuencias
relativas redondeadas a cuatro decimales suman 0.9999, y RF-FRE-07 obliga a
presentar el total como 1.0000 dejando constancia de la diferencia.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from core.frequency import OTHERS_LABEL, RELATIVE_DECIMALS, frequency_table, group_others
from core.models import (
    BinningRule,
    CalcOptions,
    DomainError,
    FrequencyMode,
    FrequencyTable,
    QuantileType,
    Scale,
    Variable,
)
from core.version import ENGINE_VERSION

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

POR_DEFECTO = CalcOptions()


@pytest.fixture
def puntaje() -> Variable:
    return Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)


@pytest.fixture
def facultad() -> Variable:
    return Variable(name="Facultad", scale=Scale.NOMINAL, values=FACULTADES)


def filas(tabla: FrequencyTable) -> list[tuple[str, int, float, int, float]]:
    """Filas en el formato de las Tablas 38 y 39, con hᵢ y Hᵢ ya redondeadas."""
    return [
        (
            c.label,
            c.absolute,
            round(c.relative, RELATIVE_DECIMALS),
            c.cumulative_absolute,
            round(c.cumulative_relative, RELATIVE_DECIMALS),
        )
        for c in tabla.classes
    ]


# ─────────────────── Tabla 38: Puntaje, por intervalos ───────────────────


def test_la_regla_por_defecto_da_cinco_clases_de_amplitud_quince(puntaje: Variable) -> None:
    """2⁵ = 32 ≥ 24 ⇒ k = 5. Amplitud (95 − 32)/5 = 12.6, al alza 15. L₁ = ⌊32/15⌋ × 15 = 30."""
    tabla = frequency_table(puntaje, POR_DEFECTO)
    assert tabla.mode is FrequencyMode.BY_INTERVAL
    assert tabla.binning_rule is BinningRule.POW2
    assert tabla.n_classes == 5
    assert tabla.class_width == 15
    assert tabla.lower_bound == 30


def test_tabla_38_completa(puntaje: Variable) -> None:
    """Las cinco filas del Anexo B.4, valor a valor."""
    assert filas(frequency_table(puntaje, POR_DEFECTO)) == [
        ("[30, 45)", 1, 0.0417, 1, 0.0417),
        ("[45, 60)", 1, 0.0417, 2, 0.0833),
        ("[60, 75)", 11, 0.4583, 13, 0.5417),
        ("[75, 90)", 8, 0.3333, 21, 0.8750),
        ("[90, 105]", 3, 0.1250, 24, 1.0000),
    ]


def test_las_marcas_de_clase_son_los_puntos_medios(puntaje: Variable) -> None:
    marcas = [c.midpoint for c in frequency_table(puntaje, POR_DEFECTO).classes]
    assert marcas == [37.5, 52.5, 67.5, 82.5, 97.5]


def test_solo_el_ultimo_intervalo_es_cerrado_por_la_derecha(puntaje: Variable) -> None:
    """RF-FRE-05. Es lo que garantiza que el 95 no se quede fuera."""
    etiquetas = [c.label for c in frequency_table(puntaje, POR_DEFECTO).classes]
    assert all(e.endswith(")") for e in etiquetas[:-1])
    assert etiquetas[-1].endswith("]")


def test_el_valor_del_limite_cae_en_la_clase_de_la_izquierda() -> None:
    """Cerrado por la izquierda: el 45 pertenece a [45, 60), no a [30, 45)."""
    variable = Variable(name="X", scale=Scale.METRIC, values=(30.0, 45.0, 59.9, 60.0))
    tabla = frequency_table(variable, POR_DEFECTO, class_count=2, width=15, lower_bound=30)
    assert [c.absolute for c in tabla.classes] == [1, 3]


def test_ningun_valor_se_pierde_ni_se_duplica(puntaje: Variable) -> None:
    """INV-4. La comprobación vive en el propio tipo, así que basta con construirla."""
    tabla = frequency_table(puntaje, POR_DEFECTO)
    assert sum(c.absolute for c in tabla.classes) == 24
    assert tabla.classes[-1].cumulative_absolute == 24


def test_la_ultima_frecuencia_relativa_acumulada_vale_uno(puntaje: Variable) -> None:
    """INV-5."""
    assert frequency_table(puntaje, POR_DEFECTO).classes[-1].cumulative_relative == 1.0


# ─────────────────── Tabla 39: Facultad, por valores ───────────────────


def test_tabla_39_completa(facultad: Variable) -> None:
    """Las cinco filas del Anexo B.5, en orden de frecuencia descendente."""
    tabla = frequency_table(facultad, POR_DEFECTO)
    assert tabla.mode is FrequencyMode.BY_VALUE
    assert filas(tabla) == [
        ("Administración", 8, 0.3333, 8, 0.3333),
        ("Filosofía", 6, 0.2500, 14, 0.5833),
        ("Ciencia y Tecnología", 5, 0.2083, 19, 0.7917),
        ("Medicina", 3, 0.1250, 22, 0.9167),
        ("Diseño", 2, 0.0833, 24, 1.0000),
    ]


def test_una_tabla_por_valores_no_tiene_intervalos_ni_marcas(facultad: Variable) -> None:
    tabla = frequency_table(facultad, POR_DEFECTO)
    assert tabla.class_width is None
    assert tabla.binning_rule is None
    assert all(c.midpoint is None for c in tabla.classes)


# ─────────────────── RF-FRE-07: el ajuste por redondeo ───────────────────


def test_las_relativas_de_facultad_suman_cero_coma_nueve_mil_novecientos_noventa_y_nueve(
    facultad: Variable,
) -> None:
    """El caso de prueba que cita el Anexo B.5, literal."""
    tabla = frequency_table(facultad, POR_DEFECTO)
    assert tabla.rounded_relative_sum(RELATIVE_DECIMALS) == 0.9999


def test_se_deja_constancia_del_ajuste_por_redondeo(facultad: Variable) -> None:
    """RF-FRE-07: devolver 0.9999 sin explicación es un incumplimiento."""
    tabla = frequency_table(facultad, POR_DEFECTO)
    nota = tabla.rounding_note(RELATIVE_DECIMALS)
    assert nota is not None
    assert "0.9999" in nota
    assert "1.0000" in nota
    assert any("0.9999" in aviso for aviso in tabla.warnings)


def test_sin_ajuste_no_se_advierte_de_nada(puntaje: Variable) -> None:
    """Con Puntaje las relativas suman 1.0000 exactas: no hay nada que explicar."""
    tabla = frequency_table(puntaje, POR_DEFECTO)
    assert tabla.rounded_relative_sum(RELATIVE_DECIMALS) == 1.0
    assert tabla.rounding_note(RELATIVE_DECIMALS) is None
    assert not any("redondeo" in aviso for aviso in tabla.warnings)


# ─────────────────── variables ordinales ───────────────────


def test_una_ordinal_respeta_el_orden_declarado_y_no_el_alfabetico() -> None:
    """RF-FRE-06. El orden alfabético daría «alto, bajo, medio», que es falso."""
    nivel = Variable(
        name="Nivel",
        scale=Scale.ORDINAL,
        values=("medio", "alto", "bajo", "medio", "medio", "alto"),
        categories=("bajo", "medio", "alto"),
    )
    tabla = frequency_table(nivel, POR_DEFECTO)
    assert [c.label for c in tabla.classes] == ["bajo", "medio", "alto"]
    assert [c.absolute for c in tabla.classes] == [1, 3, 2]


def test_una_ordinal_muestra_las_categorias_declaradas_sin_observaciones() -> None:
    """Una categoría que el usuario declaró pero que no aparece vale cero, no se omite."""
    nivel = Variable(
        name="Nivel",
        scale=Scale.ORDINAL,
        values=("bajo", "alto"),
        categories=("bajo", "medio", "alto"),
    )
    tabla = frequency_table(nivel, POR_DEFECTO)
    assert [(c.label, c.absolute) for c in tabla.classes] == [
        ("bajo", 1),
        ("medio", 0),
        ("alto", 1),
    ]


# ─────────────────── métricas discretas ───────────────────


def test_una_metrica_discreta_se_tabula_por_valores() -> None:
    """RF-FRE-02 y RF-TIP-06: la declaración de discreta elige el modo."""
    hijos = Variable(
        name="Hijos", scale=Scale.METRIC, values=(0.0, 1.0, 2.0, 1.0, 0.0, 3.0), discrete=True
    )
    tabla = frequency_table(hijos, POR_DEFECTO)
    assert tabla.mode is FrequencyMode.BY_VALUE
    assert [c.label for c in tabla.classes] == ["0", "1", "2", "3"]
    assert [c.absolute for c in tabla.classes] == [2, 2, 1, 1]


def test_una_metrica_discreta_se_ordena_por_valor_no_por_frecuencia() -> None:
    """En una escala numérica el orden natural es el numérico."""
    variable = Variable(
        name="X", scale=Scale.METRIC, values=(5.0, 5.0, 5.0, 1.0, 3.0), discrete=True
    )
    assert [c.label for c in frequency_table(variable, POR_DEFECTO).classes] == ["1", "3", "5"]


# ─────────────────── reglas de intervalo alternativas ───────────────────


def test_la_regla_de_freedman_diaconis_es_seleccionable(puntaje: Variable) -> None:
    """Más robusta ante atípicos: con el 32 presente, propone más clases."""
    opciones = CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)
    tabla = frequency_table(puntaje, opciones)
    assert tabla.binning_rule is BinningRule.FREEDMAN_DIACONIS
    assert tabla.n_classes >= 5
    assert sum(c.absolute for c in tabla.classes) == 24


def test_se_puede_fijar_el_numero_de_clases_a_mano(puntaje: Variable) -> None:
    """RF-FRE-04."""
    tabla = frequency_table(puntaje, POR_DEFECTO, class_count=3)
    assert tabla.binning_rule is BinningRule.MANUAL
    assert tabla.n_classes == 3
    assert sum(c.absolute for c in tabla.classes) == 24


def test_se_puede_fijar_la_amplitud_a_mano(puntaje: Variable) -> None:
    tabla = frequency_table(puntaje, POR_DEFECTO, width=10, lower_bound=30)
    assert tabla.class_width == 10
    assert tabla.lower_bound == 30
    assert tabla.classes[0].label == "[30, 40)"
    assert sum(c.absolute for c in tabla.classes) == 24


@pytest.mark.parametrize(("bruta", "esperada"), [(12.6, 15), (63, 65), (2.3, 2.5), (0.026, 0.03)])
def test_la_amplitud_se_redondea_al_alza_a_un_valor_comodo(bruta: float, esperada: float) -> None:
    """El paso es la mitad de la potencia de diez correspondiente.

    Es la regla que reproduce el 15 del Anexo B.4 a partir de 12.6, y la que fija
    el Anexo A.4 desde la ERS v1.1. La redacción de la v1.0 admitía también 20.
    """
    from core.frequency import _nice_width

    assert _nice_width(bruta) == pytest.approx(esperada)


@pytest.mark.parametrize("k", [0, -3])
def test_un_numero_de_clases_no_positivo_se_rechaza(puntaje: Variable, k: int) -> None:
    with pytest.raises(DomainError, match="número de clases"):
        frequency_table(puntaje, POR_DEFECTO, class_count=k)


@pytest.mark.parametrize("w", [0, -1.5])
def test_una_amplitud_no_positiva_se_rechaza(puntaje: Variable, w: float) -> None:
    with pytest.raises(DomainError, match="amplitud"):
        frequency_table(puntaje, POR_DEFECTO, width=w)


# ─────────────────── casos límite ───────────────────


def test_sin_valores_validos_no_hay_tabla() -> None:
    vacia = Variable(name="X", scale=Scale.METRIC, values=(None, None))
    with pytest.raises(DomainError, match="ningún valor válido"):
        frequency_table(vacia, POR_DEFECTO)


def test_con_todos_los_valores_iguales_se_genera_un_unico_intervalo() -> None:
    """Tabla 31: el rango vale cero y no hay nada que repartir."""
    constante = Variable(name="X", scale=Scale.METRIC, values=(7.0,) * 5)
    tabla = frequency_table(constante, POR_DEFECTO)
    assert tabla.n_classes == 1
    assert tabla.classes[0].absolute == 5
    assert tabla.classes[0].relative == 1.0


def test_una_variable_con_una_sola_categoria() -> None:
    """Tabla 31: una fila con frecuencia relativa 1."""
    unica = Variable(name="X", scale=Scale.NOMINAL, values=("A", "A", "A"))
    tabla = frequency_table(unica, POR_DEFECTO)
    assert tabla.n_classes == 1
    assert tabla.classes[0].relative == 1.0


def test_el_orden_de_entrada_no_altera_la_tabla(facultad: Variable) -> None:
    """INV-8, también para los empates entre categorías."""
    revuelta = Variable(name="Facultad", scale=Scale.NOMINAL, values=tuple(reversed(FACULTADES)))
    assert filas(frequency_table(revuelta, POR_DEFECTO)) == filas(
        frequency_table(facultad, POR_DEFECTO)
    )


def test_las_categorias_empatadas_se_ordenan_alfabeticamente() -> None:
    """Con la misma frecuencia hace falta un desempate determinista."""
    variable = Variable(name="X", scale=Scale.NOMINAL, values=("b", "a", "c", "a", "b", "c"))
    assert [c.label for c in frequency_table(variable, POR_DEFECTO).classes] == ["a", "b", "c"]


def test_los_valores_ausentes_quedan_fuera_de_la_tabla() -> None:
    variable = Variable(name="X", scale=Scale.NOMINAL, values=("A", None, "B", None, "A"))
    tabla = frequency_table(variable, POR_DEFECTO)
    assert tabla.valid_n == 3
    assert tabla.missing_n == 2
    assert sum(c.absolute for c in tabla.classes) == 3


# ─────────────────── trazabilidad ───────────────────


def test_la_tabla_lleva_explicacion_completa_y_version_del_motor(puntaje: Variable) -> None:
    """PR-2: tampoco una tabla se presenta sin decir cómo se formó."""
    tabla = frequency_table(puntaje, POR_DEFECTO)
    explicacion = tabla.explanation
    assert explicacion.definition.strip()
    assert explicacion.formula_latex.strip()
    assert explicacion.convention.strip()
    assert explicacion.reference.strip()
    assert tabla.engine_version == ENGINE_VERSION


def test_la_explicacion_muestra_como_se_eligieron_los_intervalos(puntaje: Variable) -> None:
    """Sin esto nadie puede saber de dónde salen el 5, el 15 y el 30."""
    sustitucion = frequency_table(puntaje, POR_DEFECTO).explanation.substitution
    for fragmento in ("2^5", "24", "12.6", "15", "30"):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"


def test_la_sustitucion_de_una_tabla_por_valores_lleva_sus_recuentos(facultad: Variable) -> None:
    """RF-EXP-02: «la sustitución numérica con los valores concretos del conjunto de datos».

    Decir cuántos valores distintos hay no permite reproducir la tabla: hacen falta fᵢ, hᵢ, Fᵢ y
    Hᵢ de cada uno, con la división que da cada relativa (Anexo A.4).
    """
    sustitucion = frequency_table(facultad, POR_DEFECTO).explanation.substitution
    assert sustitucion.startswith("5 clases sobre n = 24 observaciones válidas de «Facultad»: ")
    for fragmento in (
        "Administración (f = 8, h = 8/24 = 0.333333, F = 8, H = 8/24 = 0.333333)",
        "Filosofía (f = 6, h = 6/24 = 0.25, F = 14, H = 14/24 = 0.583333)",
        "Diseño (f = 2, h = 2/24 = 0.083333, F = 24, H = 24/24 = 1)",
    ):
        assert fragmento in sustitucion, f"falta {fragmento!r} en: {sustitucion}"
    assert "abreviada" not in sustitucion


def test_la_sustitucion_de_una_ordinal_lleva_tambien_sus_categorias_sin_casos() -> None:
    """RF-FRE-06: una categoría declarada que no aparece es una fila con cero, y se sustituye."""
    nivel = Variable(
        name="Nivel",
        scale=Scale.ORDINAL,
        values=("bajo", "alto", "alto"),
        categories=("bajo", "medio", "alto"),
    )
    sustitucion = frequency_table(nivel, POR_DEFECTO).explanation.substitution
    assert "medio (f = 0, h = 0/3 = 0, F = 1, H = 1/3 = 0.333333)" in sustitucion


def test_con_mas_de_veinte_clases_la_sustitucion_se_abrevia_y_lo_dice() -> None:
    """RF-EXP-03: con 25 valores distintos, los tres primeros, el último y la nota."""
    variable = Variable(name="X", scale=Scale.NOMINAL, values=tuple(f"C{i:02d}" for i in range(25)))
    sustitucion = frequency_table(variable, POR_DEFECTO).explanation.substitution
    assert "C00 (f = 1, h = 1/25 = 0.04, F = 1, H = 1/25 = 0.04)" in sustitucion
    assert "C24 (f = 1, h = 1/25 = 0.04, F = 25, H = 25/25 = 1)" in sustitucion
    assert "C10" not in sustitucion
    assert "enumeración abreviada: 25 valores en total" in sustitucion


def test_si_las_clases_de_la_regla_no_cubren_el_maximo_se_dice_cuantas_son_y_por_que() -> None:
    """Anexo A.4 y decisión 6 del E-28: se añaden clases hasta cubrir el máximo, y se explica.

    Con 9, 12 y 19 (n = 3): 2² = 4 ≥ 3 ⇒ k = 2; i₀ = (19 − 9) / 2 = 5, u = 10⁰ / 2 = 0.5 e
    i = ⌈5 / 0.5⌉ × 0.5 = 5; L₁ = ⌊9 / 5⌋ × 5 = 5. Dos clases de amplitud 5 desde 5 llegan hasta
    15 y el 19 quedaría fuera: hacen falta ⌈(19 − 5) / 5⌉ = ⌈2.8⌉ = 3. La sustitución decía «k = 2».
    """
    tabla = frequency_table(Variable(name="X", scale=Scale.METRIC, values=(9.0, 12.0, 19.0)))
    assert [c.label for c in tabla.classes] == ["[5, 10)", "[10, 15)", "[15, 20]"]
    sustitucion = tabla.explanation.substitution
    assert "Regla 2^k ≥ n: 2^2 = 4 ≥ 3 ⇒ k = 2." in sustitucion
    assert sustitucion.endswith(
        "Las 2 clases de amplitud 5 desde L₁ = 5 llegan hasta 15 y dejan fuera el máximo, 19: "
        "se amplían a k = ⌈(19 − 5) / 5⌉ = 3 clases, para que ninguna observación quede fuera "
        "(Anexo A.4)."
    )


def test_una_sola_clase_fijada_a_mano_que_no_cubre_el_maximo_tambien_se_explica(
    puntaje: Variable,
) -> None:
    """Con una clase de amplitud 10 desde 30, hacen falta ⌈(95 − 30) / 10⌉ = ⌈6.5⌉ = 7."""
    tabla = frequency_table(puntaje, POR_DEFECTO, class_count=1, width=10, lower_bound=30)
    assert tabla.n_classes == 7
    assert tabla.explanation.substitution.endswith(
        "La única clase, de amplitud 10 desde L₁ = 30, llega hasta 40 y deja fuera el máximo, 95: "
        "se amplía a k = ⌈(95 − 30) / 10⌉ = 7 clases, para que ninguna observación quede fuera "
        "(Anexo A.4)."
    )


def test_sin_ampliar_las_clases_la_sustitucion_no_habla_de_ampliarlas(puntaje: Variable) -> None:
    """Tabla 38: 5 clases de amplitud 15 desde 30 llegan a 105 y cubren el 95."""
    assert "amplían" not in frequency_table(puntaje, POR_DEFECTO).explanation.substitution


def test_la_explicacion_declara_el_criterio_de_cierre_de_los_intervalos(
    puntaje: Variable,
) -> None:
    convenio = frequency_table(puntaje, POR_DEFECTO).explanation.convention
    assert "izquierda" in convenio


def test_una_amplitud_bruta_no_positiva_se_rechaza_en_el_redondeo() -> None:
    """Guarda interna: nunca debería llegar, pero si llega no se calla."""
    from core.frequency import _nice_width

    with pytest.raises(DomainError, match="amplitud bruta"):
        _nice_width(0)


def test_freedman_diaconis_cae_a_la_regla_por_defecto_sin_dispersion_central() -> None:
    """Con la mitad central concentrada en un punto, el RIC vale cero.

    Dividir por él daría un infinito; la regla se retira y cede a 2^k en lugar
    de producir un número absurdo de clases.
    """
    opciones = CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)
    concentrada = Variable(name="X", scale=Scale.METRIC, values=(1.0, *([5.0] * 20), 9.0))
    tabla = frequency_table(concentrada, opciones)
    assert tabla.n_classes >= 1
    assert sum(c.absolute for c in tabla.classes) == 22


# ─────────────────── pertenencia a la clase (Anexo A.4, RF-FRE-05) ───────────────────


def _recuento_por_limites(tabla: FrequencyTable, valores: tuple[float, ...]) -> list[int]:
    """Cuántos valores caen en cada clase según sus propios límites: [Lᵢ, Uᵢ), y la última cerrada."""
    recuento = [0] * tabla.n_classes
    for valor in valores:
        for i, clase in enumerate(tabla.classes):
            assert clase.lower is not None and clase.upper is not None
            ultima = i == tabla.n_classes - 1
            if clase.lower <= valor < clase.upper or (ultima and valor == clase.upper):
                recuento[i] += 1
                break
    return recuento


@pytest.mark.parametrize(
    "valores",
    [(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9), (8.8, 8.6)],
    ids=["décimas", "dos valores"],
)
def test_cada_valor_se_cuenta_en_la_clase_que_indican_sus_limites(
    valores: tuple[float, ...],
) -> None:
    """Con décimas, (0.6 − 0) / 0.2 vale 2.9999999999999996 en coma flotante.

    Repartir por esa división contaba el 0.6 en [0.4, 0.6), cuya etiqueta lo
    excluye. El Anexo A.4 garantiza que cada observación pertenece a la clase
    cuyos límites la contienen.
    """
    tabla = frequency_table(Variable(name="X", scale=Scale.METRIC, values=valores))
    assert [c.absolute for c in tabla.classes] == _recuento_por_limites(tabla, valores)


def test_el_limite_inferior_es_multiplo_de_la_amplitud_tal_como_se_escriben_los_datos() -> None:
    """⌊0.3 / 0.1⌋ × 0.1 es 0.3 para quien escribe 0.3, aunque en binario 0.3/0.1 = 2.9999999999999996."""
    v = Variable(name="X", scale=Scale.METRIC, values=(0.3, 0.45, 0.62))
    tabla = frequency_table(v, width=0.1)
    assert tabla.lower_bound == 0.3
    assert tabla.classes[0].label == "[0.3, 0.4)"


def test_un_limite_inferior_manual_por_encima_del_minimo_se_rechaza() -> None:
    """Antes, los valores por debajo acababan contados en la última clase."""
    v = Variable(name="X", scale=Scale.METRIC, values=(1.0, 2.0, 3.0, 9.0))
    with pytest.raises(DomainError, match="deja fuera"):
        frequency_table(v, lower_bound=2.5, width=2.0)


def test_mas_clases_de_las_admitidas_se_rechaza_con_el_limite_y_el_valor() -> None:
    """RNF-REN-04: rechazar con el límite y el valor recibido antes que agotar la memoria."""
    v = Variable(name="X", scale=Scale.METRIC, values=(0.0, 1.0))
    with pytest.raises(DomainError, match=r"como máximo 100 000 clases.*100 001"):
        frequency_table(v, class_count=100_001)
    with pytest.raises(DomainError, match="como máximo 100 000 clases"):
        frequency_table(v, width=1e-9)


# ─────────── Freedman-Diaconis con el método de cuantil vigente (Anexo A.3, decisión 6 del E-28) ───────────

CON_ATIPICO: tuple[float, ...] = (0.0, 1.0, 2.0, 3.0, 100.0)
"""Cinco valores con un atípico: el tipo 6 y el tipo 7 dan cuartiles muy distintos."""

FREEDMAN_TIPO_6 = CalcOptions(
    binning_rule=BinningRule.FREEDMAN_DIACONIS, quantile_type=QuantileType.TYPE_6
)
FREEDMAN_TIPO_7 = CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)


def test_freedman_diaconis_toma_el_ric_con_el_metodo_de_cuantil_del_convenio() -> None:
    """Anexo A.3: el RIC se calcula «con el mismo método de cuantil que Q1 y Q3», el vigente.

    La cuenta, a mano, con los datos ya ordenados x₍₁₎ … x₍₅₎ = 0, 1, 2, 3, 100 (n = 5) y el
    método tipo 6, h = (n + 1) · p:

    - Q1: h = 6 × 0.25 = 1.5 ⇒ Q1 = x₍₁₎ + 0.5 × (x₍₂₎ − x₍₁₎) = 0 + 0.5 × (1 − 0) = 0.5.
    - Q3: h = 6 × 0.75 = 4.5 ⇒ Q3 = x₍₄₎ + 0.5 × (x₍₅₎ − x₍₄₎) = 3 + 0.5 × (100 − 3) = 51.5.
    - RIC = Q3 − Q1 = 51.5 − 0.5 = 51.
    - Anexo A.4: a = 2 · RIC · n^(−1/3) = 102 / ∛5 = 102 / 1.709976 = 59.649962.
    - k = ⌈(xmáx − xmín) / a⌉ = ⌈100 / 59.649962⌉ = ⌈1.676447⌉ = 2.
    - i₀ = (100 − 0) / 2 = 50; u = 10^⌊log₁₀ 50⌋ / 2 = 10 / 2 = 5; i = ⌈50 / 5⌉ × 5 = 50.
    - L₁ = ⌊0 / 50⌋ × 50 = 0. Clases [0, 50) y [50, 100]: 0, 1, 2 y 3 en la primera; 100 en la
      segunda, cerrada por la derecha.
    """
    tabla = frequency_table(
        Variable(name="X", scale=Scale.METRIC, values=CON_ATIPICO), FREEDMAN_TIPO_6
    )
    assert tabla.binning_rule is BinningRule.FREEDMAN_DIACONIS
    assert (tabla.n_classes, tabla.class_width, tabla.lower_bound) == (2, 50, 0)
    assert [(c.label, c.absolute) for c in tabla.classes] == [("[0, 50)", 4), ("[50, 100]", 1)]
    # La regla se ha aplicado: no ha tenido que ceder a 2^k.
    assert tabla.warnings == ()


def test_con_el_tipo_7_los_mismos_datos_dan_otra_division() -> None:
    """La misma cuenta con el tipo 7, h = (n − 1) · p + 1, para ver que es el método el que cambia.

    - Q1: h = 4 × 0.25 + 1 = 2 ⇒ Q1 = x₍₂₎ = 1; Q3: h = 4 × 0.75 + 1 = 4 ⇒ Q3 = x₍₄₎ = 3.
    - RIC = 3 − 1 = 2; a = 2 × 2 / ∛5 = 4 / 1.709976 = 2.339214; k = ⌈100 / 2.339214⌉ = 43.
    - 43 clases para 5 observaciones: la regla no dice nada útil y cede a 2^k, advirtiéndolo.
      2³ = 8 ≥ 5 ⇒ k = 3; i₀ = 100 / 3 = 33.333333; u = 5; i = ⌈6.666667⌉ × 5 = 35; L₁ = 0.
    """
    tabla = frequency_table(
        Variable(name="X", scale=Scale.METRIC, values=CON_ATIPICO), FREEDMAN_TIPO_7
    )
    assert (tabla.n_classes, tabla.class_width, tabla.lower_bound) == (3, 35, 0)
    assert [(c.label, c.absolute) for c in tabla.classes] == [
        ("[0, 35)", 4),
        ("[35, 70)", 0),
        ("[70, 105]", 1),
    ]
    (aviso,) = tabla.warnings
    assert "tipo 7" in aviso and "43 clases para 5 observaciones" in aviso


def test_la_explicacion_de_freedman_diaconis_dice_el_metodo_y_sustituye_el_ric() -> None:
    """RF-EXP-02: con los números de la sustitución se reproduce la cuenta de la prueba anterior."""
    tabla = frequency_table(
        Variable(name="X", scale=Scale.METRIC, values=CON_ATIPICO), FREEDMAN_TIPO_6
    )
    explicacion = tabla.explanation
    assert "tipo 6" in explicacion.convention
    for fragmento in (
        "cuartiles de tipo 6",
        "RIC = Q3 − Q1 = 51.5 − 0.5 = 51",
        "a = 2 × 51 × 5^(−1/3) = 59.649962",
        "k = ⌈(100 − 0) / 59.649962⌉ = 2",
    ):
        assert fragmento in explicacion.substitution, (
            f"falta {fragmento!r} en: {explicacion.substitution}"
        )


def test_la_alternativa_de_freedman_diaconis_usa_el_metodo_de_cuantil_vigente() -> None:
    """RF-EXP-05: con la regla 2^k y el tipo 6, lo que habría dado Freedman-Diaconis con el tipo 6."""
    v = Variable(name="X", scale=Scale.METRIC, values=CON_ATIPICO)
    tabla = frequency_table(v, CalcOptions(quantile_type=QuantileType.TYPE_6))
    assert tabla.explanation.alternative == (
        "Con la regla de Freedman-Diaconis daría 2 clases de amplitud 50."
    )


def test_freedman_diaconis_no_se_aplica_si_da_mas_clases_que_observaciones() -> None:
    """Con un atípico extremo, a = 2·RIC·n^(−1/3) es diminuta y k se dispara.

    Con 0, 1, 2, 3 y 100 000 daría 42 750 clases para 5 observaciones. Como con
    RIC nulo, la regla no dice nada útil y cede a 2^k, advirtiéndolo.
    """
    opciones = CalcOptions(binning_rule=BinningRule.FREEDMAN_DIACONIS)
    v = Variable(name="X", scale=Scale.METRIC, values=(0.0, 1.0, 2.0, 3.0, 100_000.0))
    tabla = frequency_table(v, opciones)
    assert tabla.n_classes == frequency_table(v).n_classes
    assert any("Freedman-Diaconis" in aviso for aviso in tabla.warnings)


# ─────────────────────────── «Otros» del gráfico de pastel (Tabla 18) ───────────────────────────


def _nominal(frecuencias: dict[str, int]) -> Variable:
    valores = tuple(categoria for categoria, f in frecuencias.items() for _ in range(f))
    return Variable(name="Grupo", scale=Scale.NOMINAL, values=valores)


def test_agrupar_en_otros_conserva_las_mas_frecuentes_y_reune_el_resto() -> None:
    """Tabla 18 y CU-06 3b: un pastel de más de 8 categorías agrupa las menos frecuentes."""
    variable = _nominal(dict(zip("ABCDEFGHIJ", range(10, 0, -1), strict=True)))
    tabla = frequency_table(variable)
    agrupada = group_others(tabla, keep=8)

    assert [c.label for c in agrupada.classes] == [*"ABCDEFGH", OTHERS_LABEL]
    assert OTHERS_LABEL == "Otros"
    assert [c.absolute for c in agrupada.classes] == [10, 9, 8, 7, 6, 5, 4, 3, 3]
    assert [c.cumulative_absolute for c in agrupada.classes] == [10, 19, 27, 34, 40, 45, 49, 52, 55]
    assert agrupada.classes[:8] == tabla.classes[:8]
    otros = agrupada.classes[-1]
    assert (otros.relative, otros.cumulative_relative) == (3 / 55, 1.0)
    assert (otros.lower, otros.upper, otros.midpoint) == (None, None, None)
    assert (agrupada.valid_n, agrupada.missing_n, agrupada.mode) == (55, 0, FrequencyMode.BY_VALUE)
    assert agrupada.explanation.definition == tabla.explanation.definition
    assert agrupada.explanation.substitution.endswith("«Otros» reúne 2 clases: I (2) + J (1) = 3.")
    assert "«Otros»" in agrupada.explanation.convention


def test_en_una_ordinal_se_conserva_el_orden_declarado_y_el_empate_lo_decide_ese_orden() -> None:
    """Las que se quedan siguen en el orden declarado (RF-FRE-06); «Otros» va al final."""
    orden = tuple(f"C{i:02d}" for i in range(1, 11))
    frecuencias = (2, 5, 2, 6, 3, 7, 4, 8, 9, 2)
    valores = tuple(c for c, f in zip(orden, frecuencias, strict=True) for _ in range(f))
    variable = Variable(name="Nivel", scale=Scale.ORDINAL, values=valores, categories=orden)

    agrupada = group_others(frequency_table(variable), keep=8)
    assert [(c.label, c.absolute) for c in agrupada.classes] == [
        ("C01", 2), ("C02", 5), ("C04", 6), ("C05", 3), ("C06", 7), ("C07", 4), ("C08", 8),
        ("C09", 9), ("Otros", 4),
    ]  # fmt: skip
    assert [c.cumulative_absolute for c in agrupada.classes][-1] == 48


def test_con_las_categorias_que_caben_no_se_agrupa_nada(facultad: Variable) -> None:
    tabla = frequency_table(facultad)
    assert group_others(tabla, keep=8) is tabla


def test_la_nota_de_redondeo_se_recalcula_con_las_clases_agrupadas(facultad: Variable) -> None:
    """RF-FRE-07: Administración, Filosofía y «Otros» ya suman 1.0000 redondeadas."""
    tabla = frequency_table(facultad)
    nota = tabla.rounding_note(RELATIVE_DECIMALS)
    assert nota is not None and nota in tabla.warnings

    agrupada = group_others(tabla, keep=2)
    assert [(c.label, c.absolute) for c in agrupada.classes] == [
        ("Administración", 8),
        ("Filosofía", 6),
        ("Otros", 10),
    ]
    assert agrupada.rounding_note(RELATIVE_DECIMALS) is None
    assert nota not in agrupada.warnings
    assert agrupada.explanation.substitution.endswith(
        "«Otros» reúne 3 clases: Ciencia y Tecnología (5) + Medicina (3) + Diseño (2) = 10."
    )

    tres = group_others(tabla, keep=3)
    assert tres.rounding_note(RELATIVE_DECIMALS) in tres.warnings


def test_una_categoria_que_ya_se_llama_otros_no_se_confunde_con_el_grupo() -> None:
    variable = _nominal({"Otros": 5, **dict.fromkeys("ABCDEFGHI", 1)})
    agrupada = group_others(frequency_table(variable), keep=8)
    etiquetas = [c.label for c in agrupada.classes]
    assert etiquetas == ["Otros", *"ABCDEFG", "Otros (2 clases)"]


def test_las_clases_de_intervalo_tambien_se_agrupan(puntaje: Variable) -> None:
    """Un pastel de una variable métrica agrupada en intervalos (CU-06 2a)."""
    tabla = frequency_table(puntaje)
    agrupada = group_others(tabla, keep=3)
    assert [(c.label, c.absolute) for c in agrupada.classes] == [
        ("[60, 75)", 11),
        ("[75, 90)", 8),
        ("[90, 105]", 3),
        ("Otros", 2),
    ]
    assert agrupada.classes[0].lower == 60.0 and agrupada.classes[-1].lower is None
    assert (agrupada.mode, agrupada.class_width) == (FrequencyMode.BY_INTERVAL, 15.0)


def test_agrupar_exige_conservar_al_menos_una_clase(facultad: Variable) -> None:
    with pytest.raises(DomainError, match="al menos una clase"):
        group_others(frequency_table(facultad), keep=0)
