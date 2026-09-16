"""Tutorial: recorrido guiado y glosario (E-24, RF-TUT-01 a RF-TUT-06, Tabla 20).

Son dos de las tres piezas de la Tabla 20; la tercera, la ayuda contextual, es el panel
«¿Cómo se calculó?» del E-22 y no se duplica aquí.

- **El glosario** son los términos del Anexo D, copiados de la ERS. Lo que la ERS no da —la
  fórmula y el ejemplo numérico que pide RF-TUT-04— **lo escribe el motor** sobre el Anexo B.1
  al sembrar: un ejemplo transcrito a mano es un ejemplo que puede dejar de ser cierto. Aquí se
  comprueba contra los valores de la Tabla 36, transcritos de la ERS.
- **El recorrido** cubre las cinco etapas de RF-TUT-01 y señala zonas que existen (Tabla 13).
  Su estado —dónde va, si se descartó o si se completó— es lo que hace que sea interrumpible y
  reanudable y que no vuelva solo (RF-TUT-02).

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from app.resources.anexo_d import GLOSSARY
from app.resources.recorrido import TOUR
from app.services.tutorial import (
    TourState,
    glossary_seed,
    matches,
    parse_tour,
    tour_cookie,
    tour_position,
)

# Tabla 13: los identificadores de las siete zonas de la pantalla.
ZONAS = {
    "zona-cabecera",
    "zona-datos",
    "zona-modulos",
    "zona-variables",
    "zona-convenios",
    "zona-resultados",
    "zona-exportacion",
}

# Tabla 36, con el convenio por defecto y con el poblacional.
VARIANZA_MUESTRAL = "175.418"
VARIANZA_POBLACIONAL = "168.109"
RIC = "15.5"
"""La sustitución la escribe el motor con su propia notación (``core.explain.format_number``),
no con los decimales de presentación del convenio: el RIC de la Tabla 36, 15.500, se escribe
aquí 15.5."""

ETAPAS = ("datos", "tipificar", "seleccionar", "interpretar", "exportar")
"""Las cinco etapas que RF-TUT-01 exige cubrir."""


# ─────────────────────────────── el glosario ───────────────────────────────


def test_el_glosario_tiene_los_terminos_del_anexo_d() -> None:
    """RF-TUT-03. La guía dice treinta; la Tabla 46 de la ERS trae treinta y uno."""
    assert len(GLOSSARY) == 31
    terminos = [entrada.term for entrada in GLOSSARY]
    assert terminos == sorted(terminos, key=lambda t: t.lower().replace("í", "i"))
    assert terminos[0] == "Amplitud de clase"
    assert terminos[-1] == "Varianza poblacional"
    assert len({entrada.key for entrada in GLOSSARY}) == len(GLOSSARY)


def test_las_definiciones_son_las_de_la_ers() -> None:
    """Se copian, no se reescriben: tres tomadas de la Tabla 46."""
    definiciones = {entrada.term: entrada.definition for entrada in GLOSSARY}
    assert definiciones["Marca de clase"] == "Punto medio de un intervalo de clase."
    assert definiciones["Cuartil"] == "Cuantil de orden 0.25, 0.50 o 0.75."
    assert definiciones["Frecuencia absoluta"] == (
        "Número de observaciones que pertenecen a una clase o categoría."
    )


def test_cada_entrada_lleva_definicion_y_las_que_nombran_un_calculo_formula_y_ejemplo() -> None:
    """RF-TUT-04, con «cuando proceda»: un término como «Contenedor» no tiene fórmula."""
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    assert len(entradas) == len(GLOSSARY)
    for entrada in entradas.values():
        assert entrada.definition
    con_calculo = [e for e in GLOSSARY if e.measure is not None]
    assert len(con_calculo) >= 15
    for termino in con_calculo:
        entrada = entradas[termino.key]
        assert entrada.formula_latex, termino.key
        assert entrada.example, termino.key
        assert entrada.reference, termino.key


def test_un_termino_que_no_nombra_ningun_calculo_no_inventa_formula_ni_ejemplo() -> None:
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    for clave in ("contenedor", "openapi", "trazabilidad", "indice_ttl"):
        assert entradas[clave].formula_latex is None
        assert entradas[clave].example is None


@pytest.mark.parametrize(
    ("clave", "esperado"),
    [
        ("varianza_muestral", VARIANZA_MUESTRAL),
        ("varianza_poblacional", VARIANZA_POBLACIONAL),
        ("rango_intercuartilico", RIC),
    ],
)
def test_el_ejemplo_numerico_lo_calcula_el_motor_sobre_el_anexo_b1(
    clave: str, esperado: str
) -> None:
    """RF-TUT-04: el ejemplo no se transcribe, se calcula; y da los valores de la Tabla 36."""
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    assert esperado in entradas[clave].example.replace(",", "")  # type: ignore[union-attr]


def test_las_dos_varianzas_se_distinguen_por_su_convenio() -> None:
    """La muestral divide entre n − 1 y la poblacional entre N: dos ejemplos distintos."""
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    muestral = entradas["varianza_muestral"].example
    poblacional = entradas["varianza_poblacional"].example
    assert muestral != poblacional
    assert VARIANZA_POBLACIONAL not in str(muestral)


def test_el_glosario_busca_sin_tildes_y_sin_mayusculas() -> None:
    """RF-TUT-03: «consultable y buscable»."""
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    atipico = entradas["valor_atipico"]
    assert matches(atipico, "atipico")
    assert matches(atipico, "ATÍPICO")
    assert matches(atipico, "tukey")  # está en la definición
    assert not matches(atipico, "contenedor")
    assert matches(atipico, "   ")  # sin búsqueda, todo entra


# ─────────────────────────────── el recorrido ───────────────────────────────


def test_el_recorrido_cubre_las_cinco_etapas_de_la_especificacion() -> None:
    """RF-TUT-01: cargar datos, tipificar, seleccionar, interpretar y exportar."""
    claves = [paso.key for paso in TOUR]
    assert set(ETAPAS) <= set(claves)
    assert [paso.order for paso in TOUR] == list(range(1, len(TOUR) + 1))
    for paso in TOUR:
        assert paso.zone in ZONAS, paso.key
        assert paso.title and paso.text


def test_el_recorrido_empieza_por_los_datos_y_acaba_en_la_exportacion() -> None:
    assert TOUR[0].key == "datos"
    assert TOUR[-1].key == "exportar"


@pytest.mark.parametrize(
    ("guardado", "esperado"),
    [
        (None, TourState(step=None, done=False)),
        ("paso:1", TourState(step=1, done=False)),
        ("paso:6", TourState(step=6, done=False)),
        ("hecho", TourState(step=None, done=True)),
        ("paso:0", TourState(step=None, done=False)),
        ("paso:99", TourState(step=None, done=False)),
        ("cualquier cosa", TourState(step=None, done=False)),
        ("", TourState(step=None, done=False)),
    ],
)
def test_el_estado_del_recorrido_se_lee_de_lo_guardado(
    guardado: str | None, esperado: TourState
) -> None:
    """RF-TUT-02: dónde iba, si lo descartó o si lo completó. Lo que no se entiende, no empezó."""
    assert parse_tour(guardado, total=len(TOUR)) == esperado


def test_lo_guardado_se_vuelve_a_leer_igual() -> None:
    for estado in (TourState(step=3, done=False), TourState(step=None, done=True)):
        assert parse_tour(tour_cookie(estado), total=len(TOUR)) == estado


def test_avanzar_hasta_el_final_lo_da_por_completado() -> None:
    """RF-TUT-02: completado, no vuelve a aparecer solo."""
    estado = TourState(step=len(TOUR), done=False)
    assert tour_position(estado, len(TOUR), 1) == TourState(step=None, done=True)


def test_retroceder_del_primer_paso_se_queda_en_el_primero() -> None:
    assert tour_position(TourState(step=1, done=False), len(TOUR), -1) == TourState(
        step=1, done=False
    )


def test_avanzar_y_retroceder_recorre_los_pasos() -> None:
    estado = TourState(step=None, done=False)
    for esperado in range(1, len(TOUR) + 1):
        estado = tour_position(estado, len(TOUR), 1)
        assert estado.step == esperado
    assert tour_position(estado, len(TOUR), 1).done
