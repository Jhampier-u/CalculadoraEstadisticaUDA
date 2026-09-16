"""Los tipos del dominio no admiten estados imposibles.

Cubre la Figura 3 y la Tabla 17 de la ERS. Dos grupos de comprobaciones tienen
más peso que el resto:

* Los valores por defecto de :class:`CalcOptions` son los de la Tabla 17. Si
  alguno cambia, todos los valores esperados del Anexo B dejan de ser válidos.
* Un :class:`Result` no se puede construir sin explicación. Es PR-2 hecho código.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from core.models import (
    BinningRule,
    CalcOptions,
    Dataset,
    DomainError,
    Explanation,
    FrequencyClass,
    FrequencyMode,
    FrequencyTable,
    OrdinalQuantileStep,
    QuantileInterpolation,
    QuantileType,
    Result,
    Scale,
    Source,
    Variable,
    VarianceBasis,
)
from core.version import ENGINE_VERSION

AHORA = datetime(2026, 9, 12, 10, 30, tzinfo=UTC)

#: Los 24 puntajes del Anexo B.1 de la ERS.
PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip


def campos_de_explicacion() -> dict[str, Any]:
    """Explicación completa de andar por casa, para las pruebas que no la examinan."""
    return {
        "definition": "Suma de los valores dividida entre su número.",
        "formula_latex": r"\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i",
        "convention": "Sobre valores válidos, excluyendo los ausentes.",
        "substitution": "(62 + 71 + … + 67) / 24 = 1779 / 24 = 74.125",
        "reference": "Lind, cap. 3.",
    }


def explicacion(**cambios: str) -> Explanation:
    campos = campos_de_explicacion()
    campos.update(cambios)
    return Explanation(**campos)


# ─────────────────────────── opciones de cálculo ───────────────────────────


def test_los_valores_por_defecto_son_los_de_la_tabla_17() -> None:
    """Si esta prueba cambia, hay que recalcular todo el Anexo B."""
    opciones = CalcOptions()
    assert opciones.variance_basis is VarianceBasis.SAMPLE
    assert opciones.quantile_type is QuantileType.TYPE_7
    assert opciones.binning_rule is BinningRule.POW2
    assert opciones.outlier_factor == 1.5
    assert opciones.decimals == 3


def test_el_tipo_de_cuantil_por_defecto_vale_siete() -> None:
    """Se comprueba el valor entero, que es lo que viaja en la API y en la ERS."""
    assert int(CalcOptions().quantile_type) == 7
    assert int(QuantileType.TYPE_6) == 6


def test_las_opciones_son_inmutables() -> None:
    opciones = CalcOptions()
    with pytest.raises(FrozenInstanceError):
        opciones.decimals = 5  # type: ignore[misc]


@pytest.mark.parametrize("factor", [0, -1, -0.5])
def test_el_factor_de_atipicos_debe_ser_positivo(factor: float) -> None:
    with pytest.raises(DomainError, match="outlier_factor"):
        CalcOptions(outlier_factor=factor)


@pytest.mark.parametrize("decimales", [-1, 11, 100])
def test_los_decimales_estan_acotados_entre_cero_y_diez(decimales: int) -> None:
    with pytest.raises(DomainError, match="decimals"):
        CalcOptions(decimals=decimales)


def test_los_decimales_no_admiten_un_booleano() -> None:
    """``True`` es un ``int`` para Python, pero no es un número de decimales."""
    with pytest.raises(DomainError, match="entero"):
        CalcOptions(decimals=True)


def test_el_resumen_del_convenio_es_legible_y_completo() -> None:
    """RF-IUS-03: el usuario tiene que ver el convenio vigente en todo momento."""
    resumen = CalcOptions().describe()
    assert resumen == "muestral (n − 1) · cuartil tipo 7 · regla 2^k · 1.5·RIC · 3 decimales"

    alternativo = CalcOptions(
        variance_basis=VarianceBasis.POPULATION,
        quantile_type=QuantileType.TYPE_6,
        binning_rule=BinningRule.FREEDMAN_DIACONIS,
        outlier_factor=3,
        decimals=0,
    ).describe()
    assert alternativo == (
        "poblacional (n) · cuartil tipo 6 · Freedman-Diaconis · 3·RIC · 0 decimales"
    )


# ─────────────────────────── variable ───────────────────────────


def test_los_recuentos_se_derivan_de_los_valores_y_no_se_pueden_falsear() -> None:
    variable = Variable(name="Puntaje", scale=Scale.METRIC, values=(1.0, None, 3.0, None))
    assert variable.valid_n == 2
    assert variable.missing_n == 2
    assert variable.n_rows == 4


def test_una_celda_vacia_es_ausente_y_no_cero() -> None:
    """RF-DAT-06. Contarla como cero desplazaría la media sin que nadie lo notara."""
    variable = Variable(name="Puntaje", scale=Scale.METRIC, values=(10.0, None, 20.0))
    assert variable.numeric_values() == (10.0, 20.0)
    assert 0.0 not in variable.numeric_values()


def test_una_variable_metrica_rechaza_valores_no_numericos() -> None:
    with pytest.raises(DomainError, match="no numérico"):
        Variable(name="Puntaje", scale=Scale.METRIC, values=(1.0, "alto", 3.0))


def test_pedir_valores_numericos_de_una_variable_nominal_es_un_error() -> None:
    """RF-CAL-03: la media de una facultad no existe, y el núcleo no la finge."""
    facultad = Variable(name="Facultad", scale=Scale.NOMINAL, values=("Diseño", "Medicina"))
    with pytest.raises(DomainError, match="escala nominal"):
        facultad.numeric_values()


def test_los_valores_validos_conservan_el_orden_original() -> None:
    variable = Variable(
        name="Nivel",
        scale=Scale.ORDINAL,
        values=("alto", None, "bajo", "medio"),
        categories=("bajo", "medio", "alto"),
    )
    assert variable.valid_values() == ("alto", "bajo", "medio")


def test_la_lista_de_valores_se_normaliza_a_tupla() -> None:
    """Aunque llegue una lista, lo que se guarda es inmutable."""
    variable = Variable(name="Puntaje", scale=Scale.METRIC, values=[1.0, 2.0])  # type: ignore[arg-type]
    assert variable.values == (1.0, 2.0)
    assert isinstance(variable.values, tuple)


# ─────────────────── el orden de categorías de una ordinal (RF-TIP-05) ───────────────────


def test_solo_una_variable_ordinal_puede_declarar_orden_de_categorias() -> None:
    with pytest.raises(DomainError, match="solo se aplica a las ordinales"):
        Variable(name="Puntaje", scale=Scale.METRIC, values=(1.0,), categories=("a", "b"))


def test_una_variable_ordinal_no_se_construye_sin_orden_de_categorias() -> None:
    """No se infiere: el orden alfabético de «alto», «bajo», «medio» es falso."""
    with pytest.raises(DomainError, match="RF-TIP-05"):
        Variable(name="Nivel", scale=Scale.ORDINAL, values=("bajo", "alto"))


def test_el_orden_de_categorias_no_admite_repeticiones() -> None:
    with pytest.raises(DomainError, match="repetidas"):
        Variable(
            name="Nivel",
            scale=Scale.ORDINAL,
            values=("bajo",),
            categories=("bajo", "medio", "bajo"),
        )


def test_el_orden_de_categorias_tiene_que_cubrir_lo_observado() -> None:
    """Una categoría sin sitio en el orden dejaría la variable a medio ordenar."""
    with pytest.raises(DomainError, match=r"\['alto'\]"):
        Variable(
            name="Nivel",
            scale=Scale.ORDINAL,
            values=("bajo", "alto"),
            categories=("bajo", "medio"),
        )


def test_pedir_el_orden_a_una_variable_no_ordinal_es_un_error() -> None:
    metrica = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
    with pytest.raises(DomainError, match="no es ordinal"):
        metrica.category_order()


def test_una_variable_sin_nombre_no_es_valida() -> None:
    with pytest.raises(DomainError, match="nombre de la variable"):
        Variable(name="   ", scale=Scale.METRIC, values=(1.0,))


# ─────────────────────────── conjunto de datos ───────────────────────────


def conjunto(**cambios: object) -> Dataset:
    """Conjunto mínimo válido, con los datos del Anexo B."""
    campos: dict[str, object] = {
        "id": "cjd-001",
        "name": "Evaluación docente",
        "source": Source.MANUAL,
        "variables": (
            Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES),
            Variable(name="Facultad", scale=Scale.NOMINAL, values=("A",) * 24),
        ),
        "created_at": AHORA,
    }
    campos.update(cambios)
    return Dataset(**campos)  # type: ignore[arg-type]


def test_el_conjunto_expone_su_tamano() -> None:
    datos = conjunto()
    assert datos.n_rows == 24
    assert datos.n_variables == 2


def test_dos_columnas_no_pueden_llamarse_igual() -> None:
    """RF-DAT-03. Con nombres repetidos, referirse a una variable es ambiguo."""
    repetida = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
    with pytest.raises(DomainError, match="repetidos"):
        conjunto(variables=(repetida, repetida))


def test_el_conjunto_tiene_que_ser_rectangular() -> None:
    """Si las columnas tienen distinta longitud, la fila 21 de una no se corresponde
    con nada de la otra y ninguna medida conjunta significa nada."""
    with pytest.raises(DomainError, match="rectangular"):
        conjunto(
            variables=(
                Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES),
                Variable(name="Facultad", scale=Scale.NOMINAL, values=("A", "B")),
            )
        )


def test_las_marcas_de_tiempo_llevan_zona_horaria() -> None:
    """RNF-I18N-04. Sin zona horaria, la caducidad de la sesión es ambigua."""
    with pytest.raises(DomainError, match="created_at"):
        conjunto(created_at=datetime(2026, 9, 12, 10, 30))


def test_la_caducidad_es_posterior_a_la_creacion() -> None:
    with pytest.raises(DomainError, match="posterior"):
        conjunto(expires_at=AHORA - timedelta(hours=1))


def test_una_caducidad_valida_se_acepta() -> None:
    datos = conjunto(expires_at=AHORA + timedelta(hours=24))
    assert datos.expires_at == AHORA + timedelta(hours=24)


def test_se_puede_recuperar_una_variable_por_su_nombre() -> None:
    assert conjunto().variable("Puntaje").scale is Scale.METRIC


def test_pedir_una_variable_inexistente_enumera_las_disponibles() -> None:
    """El mensaje de error tiene que bastar para corregir la llamada (RF-IUS-07)."""
    with pytest.raises(DomainError, match="Facultad"):
        conjunto().variable("Puntage")


def test_las_variables_se_pueden_agrupar_por_escala() -> None:
    """RF-IUS-04: el selector se presenta agrupado por escala de medida."""
    datos = conjunto()
    assert [v.name for v in datos.variables_with_scale(Scale.METRIC)] == ["Puntaje"]
    assert [v.name for v in datos.variables_with_scale(Scale.ORDINAL)] == []


def test_un_conjunto_sin_columnas_tiene_cero_filas() -> None:
    assert conjunto(variables=()).n_rows == 0


# ─────────────────────────── explicación ───────────────────────────


@pytest.mark.parametrize(
    "campo",
    ["definition", "formula_latex", "convention", "substitution", "reference"],
)
def test_la_explicacion_no_admite_campos_obligatorios_vacios(campo: str) -> None:
    """RF-EXP-02. Una explicación a medias se detecta al construirla, no en la interfaz."""
    with pytest.raises(DomainError, match=campo):
        explicacion(**{campo: "  "})


def test_el_convenio_alternativo_es_opcional() -> None:
    """La media no depende de ningún convenio: no tiene alternativa que mostrar."""
    assert explicacion().alternative is None
    assert explicacion(alternative="Con el tipo 6 valdría 84.5").alternative is not None


# ─────────────────────────── resultado ───────────────────────────


def resultado(**cambios: object) -> Result:
    campos: dict[str, object] = {
        "key": "mean",
        "label": "Media aritmética",
        "value": 74.125,
        "explanation": explicacion(),
        "used_n": 24,
        "missing_n": 0,
    }
    campos.update(cambios)
    return Result(**campos)  # type: ignore[arg-type]


def test_no_se_puede_construir_un_resultado_sin_explicacion() -> None:
    """PR-2 hecho código: la explicación no se añade después de calcular."""
    with pytest.raises(TypeError, match="explanation"):
        Result(  # type: ignore[call-arg]
            key="mean",
            label="Media aritmética",
            value=74.125,
            used_n=24,
            missing_n=0,
        )


def test_el_resultado_lleva_la_version_del_motor_de_la_constante_del_paquete() -> None:
    """RF-API-02 y RF-OUT-04: la versión viaja con cada resultado."""
    assert resultado().engine_version == ENGINE_VERSION


def test_un_resultado_no_calculable_debe_indicar_el_motivo() -> None:
    """RF-CAL-12. Devolver None sin explicar por qué es justo lo que se prohíbe."""
    with pytest.raises(DomainError, match="no indica el motivo"):
        resultado(value=None)


def test_un_resultado_no_calculable_con_motivo_es_valido() -> None:
    sin_valor = resultado(
        key="variance",
        value=None,
        not_computable_reason="La varianza muestral requiere n ≥ 2; se recibió n = 1.",
    )
    assert sin_valor.is_computable is False
    assert "n ≥ 2" in (sin_valor.not_computable_reason or "")


def test_un_resultado_no_puede_tener_valor_y_motivo_a_la_vez() -> None:
    with pytest.raises(DomainError, match="contradictorio"):
        resultado(value=74.125, not_computable_reason="algo pasó")


def test_un_resultado_puede_devolver_varios_valores() -> None:
    """La moda de una distribución multimodal (RF-CAL-07)."""
    multimodal = resultado(key="mode", label="Moda", value=(68.0, 72.0))
    assert multimodal.value == (68.0, 72.0)


def test_un_resultado_puede_ser_de_texto() -> None:
    """La moda de una variable nominal es una categoría, no un número."""
    assert resultado(key="mode", value="Administración").value == "Administración"


def test_los_recuentos_no_pueden_ser_negativos() -> None:
    with pytest.raises(DomainError, match="negativos"):
        resultado(used_n=-1)


def test_las_advertencias_se_normalizan_a_tupla() -> None:
    """RF-CAL-10: advertir sin impedir el cálculo."""
    con_aviso = resultado(used_n=3, warnings=["n < 5: la estimación es poco estable."])
    assert isinstance(con_aviso.warnings, tuple)
    assert con_aviso.warnings[0].startswith("n < 5")


def test_un_resultado_es_inmutable() -> None:
    with pytest.raises(FrozenInstanceError):
        resultado().value = 0.0  # type: ignore[misc]


def test_una_tabla_que_pierde_observaciones_no_se_puede_construir() -> None:
    """INV-4 vive en el propio tipo: una tabla que no suma los casos válidos no existe."""
    clase = FrequencyClass(
        label="A", absolute=2, relative=1.0, cumulative_absolute=2, cumulative_relative=1.0
    )
    with pytest.raises(DomainError, match="INV-4"):
        FrequencyTable(
            variable_name="X",
            mode=FrequencyMode.BY_VALUE,
            classes=(clase,),
            valid_n=3,
            missing_n=0,
            explanation=Explanation(**campos_de_explicacion()),
        )


# ─────────────────── la posición de un cuantil (E-22, RF-EXP-04) ───────────────────


def interpolacion(**cambios: object) -> QuantileInterpolation:
    """El tercer cuartil del Anexo B con el tipo 7: h = 18.25, entre x₍18₎ = 83 y x₍19₎ = 85."""
    campos: dict[str, object] = {
        "order": 0.75,
        "formula_position": 18.25,
        "position": 18.25,
        "lower_rank": 18,
        "lower_value": 83.0,
        "upper_rank": 19,
        "upper_value": 85.0,
        "fraction": 0.25,
    }
    return QuantileInterpolation(**{**campos, **cambios})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "cambios",
    [
        {"order": 1.5},
        {"order": -0.1},
        {"lower_rank": 0, "upper_rank": 1},
        {"lower_rank": 20},
        {"fraction": 1.0},
        {"fraction": -0.25},
        {"fraction": 0.0},
        {"upper_rank": 18},
    ],
    ids=["orden_mayor_que_1", "orden_negativo", "rango_cero", "rangos_al_reves", "fraccion_uno", "fraccion_negativa", "exacta_con_dos_rangos", "fraccionaria_con_un_rango"],
)  # fmt: skip
def test_una_interpolacion_imposible_no_se_puede_construir(cambios: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        interpolacion(**cambios)


def test_una_posicion_recortada_se_reconoce() -> None:
    assert not interpolacion().clipped
    recortada = interpolacion(
        formula_position=0.75, position=1.0, lower_rank=1, upper_rank=1, fraction=0.0
    )
    assert recortada.clipped


@pytest.mark.parametrize(
    "cambios",
    [{"order": 2.0}, {"position": 0}, {"category": " "}],
    ids=["orden_mayor_que_1", "posicion_cero", "categoria_vacia"],
)
def test_un_paso_ordinal_imposible_no_se_puede_construir(cambios: dict[str, object]) -> None:
    campos: dict[str, object] = {
        "order": 0.25,
        "position": 3,
        "category": "Baja",
        "cumulative_relative": 0.25,
        "boundary_with": "Media",
    }
    with pytest.raises(DomainError):
        OrdinalQuantileStep(**{**campos, **cambios})  # type: ignore[arg-type]


def test_la_explicacion_sin_posicion_es_la_de_siempre() -> None:
    assert Explanation(**campos_de_explicacion()).quantile_step is None
