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

import re
from datetime import UTC, datetime

import pytest
from test_referencias_nucleo import cita_una_obra

from app.repositories.documents import TutorialContentDocument
from app.resources.anexo_d import (
    ANEXO_D,
    GlossaryTerm,
    glossary,
    interface_terms,
    measure_terms,
)
from app.resources.recorrido import TOUR
from app.services.tutorial import (
    TourState,
    glossary_order,
    glossary_seed,
    glossary_views,
    matches,
    parse_tour,
    tour_cookie,
    tour_position,
)
from core.catalog import CATALOG

GLOSSARY = glossary()
INTERFACE_TERMS = interface_terms()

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


SIN_FORMULA = {
    "tendencia_central": "una familia de medidas no tiene fórmula: cada medida tiene la suya",
    "dispersion": "una familia de medidas no tiene fórmula: cada medida tiene la suya",
    "posicion": "una familia de medidas no tiene fórmula: cada medida tiene la suya",
    "forma": "una familia de medidas no tiene fórmula: cada medida tiene la suya",
}
"""Los términos que nombran un cálculo sin tener una fórmula propia («cuando proceda»)."""


def test_el_glosario_tiene_los_terminos_del_anexo_d() -> None:
    """RF-TUT-03. La guía dice treinta; la Tabla 46 de la ERS trae treinta y uno.

    Desde el E-28 el glosario tiene además los términos de la interfaz (decisión 10): lo que
    aquí se comprueba es su parte del Anexo D, que antes era el glosario entero.
    """
    assert len(ANEXO_D) == 31
    terminos = [entrada.term for entrada in ANEXO_D]
    assert terminos == sorted(terminos, key=lambda t: t.lower().replace("í", "i"))
    assert terminos[0] == "Amplitud de clase"
    assert terminos[-1] == "Varianza poblacional"
    assert len({entrada.key for entrada in ANEXO_D}) == len(ANEXO_D)


def test_el_glosario_suma_al_anexo_d_los_terminos_de_la_interfaz() -> None:
    """Decisión 10 del E-28: el Anexo D y todos los términos que muestra la pantalla."""
    assert GLOSSARY == ANEXO_D + INTERFACE_TERMS
    assert len(INTERFACE_TERMS) >= 35
    assert len({entrada.key for entrada in GLOSSARY}) == len(GLOSSARY)
    assert len({glossary_order(entrada.term) for entrada in GLOSSARY}) == len(GLOSSARY)
    nuevos = [entrada.term for entrada in INTERFACE_TERMS]
    assert nuevos == sorted(nuevos, key=glossary_order)


MEDIDAS_CON_ENTRADA_PROPIA = {
    "casos_validos": "n",
    "casos_omitidos": "n_omitido",
    "suma": "suma",
    "media_aritmetica": "media",
    "mediana": "mediana",
    "moda": "moda",
    "varianza": "varianza",
    "desviacion_tipica": "desv_tipica",
    "rango": "rango",
    "error_tipico_de_la_media": "error_tipico",
    "coeficiente_de_asimetria": "asimetria",
    "coeficiente_de_curtosis": "curtosis",
    "minimo": "minimo",
    "maximo": "maximo",
    "percentil": "percentil",
    "tabla_de_frecuencias": "tabla_frecuencias",
    "diagrama_de_caja": "diagrama_caja",
    "tamano_de_muestra": "tamano_muestra",
}
"""Las medidas del catálogo cuyo nombre no es ya un término del Anexo D, con la clave de su entrada."""


def test_las_entradas_de_las_medidas_salen_del_catalogo_del_nucleo() -> None:
    """RNF-MAN-06: el nombre y la definición de una medida se escriben una vez, en el núcleo.

    Las demás medidas ya tienen quien las explique: el coeficiente de variación y el rango
    intercuartílico están en el Anexo D, los tres cuartiles los explica «Cuartil», el diagrama de
    caja ordinal, «Diagrama de caja», y el margen de error alcanzable, «Margen de error».
    """
    por_clave = {termino.key: termino for termino in GLOSSARY}
    for clave, medida in MEDIDAS_CON_ENTRADA_PROPIA.items():
        info = CATALOG[medida]
        termino = por_clave[clave]
        assert (termino.term, termino.definition, termino.measure) == (
            info.label,
            info.definition,
            medida,
        )
    nombres = [termino.term for termino in GLOSSARY]
    assert {"Cuartil", "Diagrama de caja", "Margen de error", "Coeficiente de variación"} <= set(
        nombres
    )
    assert not {"Primer cuartil", "Diagrama de caja ordinal", "Margen de error alcanzable"} & set(
        nombres
    )
    # Cada medida del catálogo tiene un término que la explica, y ninguna, dos.
    assert measure_terms(GLOSSARY) == ()
    assert {termino.key for termino in measure_terms(ANEXO_D)} == set(MEDIDAS_CON_ENTRADA_PROPIA)


def test_las_definiciones_son_las_de_la_ers() -> None:
    """Se copian, no se reescriben: tres tomadas de la Tabla 46."""
    definiciones = {entrada.term: entrada.definition for entrada in GLOSSARY}
    assert definiciones["Marca de clase"] == "Punto medio de un intervalo de clase."
    assert definiciones["Cuartil"] == "Cuantil de orden 0.25, 0.50 o 0.75."
    assert definiciones["Frecuencia absoluta"] == (
        "Número de observaciones que pertenecen a una clase o categoría."
    )


def test_cada_entrada_lleva_definicion_y_las_que_nombran_un_calculo_formula_y_ejemplo() -> None:
    """RF-TUT-04, con «cuando proceda»: un término como «Contenedor» no tiene fórmula.

    Tampoco una familia de medidas, como «Tendencia central», que llega con el E-28: tiene
    ejemplo y referencia, pero cada una de sus medidas tiene su propia fórmula.
    """
    entradas = {entrada.key: entrada for entrada in glossary_seed()}
    assert len(entradas) == len(GLOSSARY)
    for entrada in entradas.values():
        assert entrada.definition
    con_calculo = [e for e in GLOSSARY if e.measure is not None]
    assert len(con_calculo) >= 15
    for termino in con_calculo:
        entrada = entradas[termino.key]
        assert bool(entrada.formula_latex) is (termino.key not in SIN_FORMULA), termino.key
        assert entrada.example, termino.key
        assert entrada.reference, termino.key


@pytest.mark.parametrize("termino", INTERFACE_TERMS, ids=[t.key for t in INTERFACE_TERMS])
def test_cada_entrada_nueva_lleva_ejemplo_numerico_y_referencia_bibliografica(
    termino: GlossaryTerm,
) -> None:
    """RF-TUT-04 en las entradas del E-28: definición, fórmula cuando procede, ejemplo numérico
    y una referencia a una obra del apartado 2.2 de la ERS, como la del núcleo."""
    (entrada,) = glossary_seed([termino])
    assert entrada.definition
    assert termino.measure is not None
    assert entrada.example and re.search(r"\d", entrada.example), termino.key
    assert entrada.reference and cita_una_obra(f"Referencia: {entrada.reference}"), termino.key
    assert bool(entrada.formula_latex) is (termino.key not in SIN_FORMULA), termino.key


@pytest.mark.parametrize(
    ("clave", "esperados"),
    [
        ("media_aritmetica", ("74.125",)),
        ("mediana", ("73.5",)),
        ("moda", ("68",)),
        ("desviacion_tipica", ("13.244564",)),
        ("base_muestral", ("13.244564",)),
        ("base_poblacional", ("12.9657",)),
        ("cuantil_de_tipo_7", ("83.5",)),
        ("cuantil_de_tipo_6", ("84.5",)),
        ("interpolacion", ("18.25",)),
        ("casos_omitidos", ("13", "12", "= 1")),
        ("frecuencia_absoluta_acumulada", ("Administración: 8", "Filosofía: 14", "Diseño: 24")),
        ("frecuencia_relativa_acumulada", ("Administración: 0.333333", "Diseño: 1")),
        ("histograma", ("[60, 75): 11", "[90, 105]: 3")),
        ("grafico_de_barras", ("Administración: 8", "Diseño: 2")),
        ("grafico_de_pastel", ("Administración: 8",)),
        ("grafico_de_lineas", ("Muy baja: 1", "Alta: 4")),
        ("intervalo_de_clase", ("[30, 45)", "[90, 105]")),
        ("vallado", ("44.75",)),
        ("bigote", ("59",)),
        ("tendencia_central", ("74.125", "73.5", "68")),
        ("dispersion", ("175.418478", "13.244564", "15.5")),
        ("posicion", ("32", "83.5", "95")),
        ("coeficiente_de_asimetria", ("-1.098989", "m₂ = 4034.625 / 24 = 168.109375")),
        ("coeficiente_de_curtosis", ("2.388923",)),
        ("forma", ("-1.098989", "2.388923")),
        ("puntuacion_z", ("1.959964",)),
        ("correccion_por_poblacion_finita", ("278",)),
    ],
)
def test_el_ejemplo_de_las_entradas_nuevas_lo_calcula_el_motor(
    clave: str, esperados: tuple[str, ...]
) -> None:
    """RF-TUT-04: con los valores de las Tablas 36 a 42 de la ERS, transcritos por su cuenta."""
    (termino,) = [t for t in INTERFACE_TERMS if t.key == clave]
    (entrada,) = glossary_seed([termino])
    for esperado in esperados:
        assert esperado in str(entrada.example), (clave, esperado, entrada.example)


def test_la_pagina_presenta_el_glosario_por_orden_alfabetico() -> None:
    """Se siembra con el Anexo D primero, para no reordenar una base ya sembrada; se consulta
    por orden alfabético del español, sin distinguir tildes ni mayúsculas y con la ñ tras la n."""
    ahora = datetime(2026, 9, 16, tzinfo=UTC)
    documentos = [
        TutorialContentDocument.model_validate(
            {
                "tipo": "glosario",
                "clave": entrada.key,
                "titulo": entrada.term,
                "texto": entrada.definition,
                "orden": posicion,
                "actualizadoEn": ahora,
            }
        )
        for posicion, entrada in enumerate(glossary_seed(), start=1)
    ]
    vistas = [vista.term for vista in glossary_views(documentos)]
    assert vistas == sorted(vistas, key=glossary_order)
    assert vistas.index("Histograma") < vistas.index("Índice TTL") < vistas.index("Interpolación")
    assert sorted(["Tanto", "Tamaño", "tamano", "Tamiz"], key=glossary_order) == [
        "tamano",
        "Tamaño",
        "Tamiz",
        "Tanto",
    ]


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
