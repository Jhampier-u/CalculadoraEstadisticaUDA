"""Rejilla de datos: las operaciones de edición, sin base de datos ni red (E-18, RF-DAT-01 a RF-DAT-08).

La rejilla no valida nada por su cuenta: envía al servidor lo que se escribe o se pega, y el
servidor aplica cada operación sobre el contenido del conjunto de la sesión. Estas pruebas
fijan esas operaciones sobre el contenido (``app.services.grid``) y lo que la pantalla
muestra de él (``app.services.grid_view``):

- el contenido es el rango usado de la rejilla, como en una hoja de cálculo: las filas en
  blanco del final no son casos, y una columna existe desde que se escribe, se pega, se
  nombra o se tipifica en ella;
- lo que se escribe se guarda tal como llegó, sin los espacios de los extremos, y una celda
  en blanco es un valor ausente, nunca un cero (RF-DAT-05, RF-DAT-06);
- la escala de una columna inferida sigue a sus datos; la declarada no cambia, y las celdas
  que no encajan quedan señaladas (RF-TIP-01, RF-DAT-07);
- el pegado interpreta el tabulador y el salto de línea como una hoja de cálculo (RF-DAT-04);
- dos columnas no se llaman igual (RF-DAT-03), y los ejemplos se cargan enteros (RF-DAT-08).

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import pytest

from app.errors import ApiError
from app.repositories.documents import ColumnDocument
from app.resources import anexo_b, text
from app.schemas.common import MeasurementScale
from app.schemas.datasets import VariableUpdate
from app.services.grid import (
    EXAMPLES,
    MIN_COLUMNS,
    MIN_ROWS,
    PAGE_ROWS,
    GridContent,
    GridLimits,
    categories_in_order,
    change_typing,
    delete_column,
    delete_row,
    example_content,
    insert_column,
    insert_row,
    move_category,
    parse_block,
    paste,
    rename_column,
    set_cell,
)
from app.services.grid_view import cell_text, grid_view
from core.models import Scale

LIMITES = GridLimits(max_rows=1_000, max_columns=20)
RAIZ = Path(__file__).resolve().parents[2]


def _columna(nombre: str, escala: str = "metrica", **cambios: object) -> ColumnDocument:
    return ColumnDocument.model_validate(
        {"nombre": nombre, "escala": escala, "inferida": True, **cambios}
    )


def _tsv(filas: Iterable[Sequence[object]]) -> str:
    return "".join("\t".join("" if c is None else str(c) for c in fila) + "\r\n" for fila in filas)


def _b1() -> GridContent:
    return paste(
        GridContent(),
        0,
        0,
        _tsv([["Puntaje", "Facultad"], *zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)]),
        names=True,
        limits=LIMITES,
    ).content


def _declarada(contenido: GridContent, columna: int) -> GridContent:
    """El mismo contenido con la escala de una columna declarada por el usuario, no inferida."""
    columnas = list(contenido.columns)
    columnas[columna] = columnas[columna].model_copy(update={"inferred": False})
    return GridContent(columns=tuple(columnas), rows=contenido.rows)


def _cambio(**campos: object) -> VariableUpdate:
    return VariableUpdate.model_validate(campos)


def _escalas(contenido: GridContent) -> list[tuple[str, MeasurementScale, bool]]:
    return [(c.name, c.scale, c.inferred) for c in contenido.columns]


def _detalle(error: pytest.ExceptionInfo[ApiError]) -> str:
    (detalle,) = error.value.details
    return detalle.type


# ─────────────────────────────── pegado de bloques ───────────────────────────────


def test_el_tabulador_separa_columnas_y_el_salto_de_linea_filas() -> None:
    """RF-DAT-04. El salto de línea final que añade una hoja de cálculo no es otra fila."""
    assert parse_block("62\tAdministración\n71\tFilosofía\n") == [
        ["62", "Administración"],
        ["71", "Filosofía"],
    ]


@pytest.mark.parametrize("salto", ["\r\n", "\n", "\r"], ids=["windows", "unix", "mac_clasico"])
def test_se_admiten_los_tres_saltos_de_linea(salto: str) -> None:
    assert parse_block(f"a\tb{salto}c\td{salto}") == [["a", "b"], ["c", "d"]]


def test_un_bloque_irregular_se_completa_con_celdas_vacias() -> None:
    assert parse_block("1\t2\t3\n4\n") == [["1", "2", "3"], ["4", None, None]]


def test_las_celdas_en_blanco_son_ausentes_y_los_valores_pierden_los_espacios_de_los_extremos() -> (
    None
):
    """RF-DAT-06, con el mismo criterio que la importación de archivos."""
    assert parse_block(" 74,5 \t  \t\tAlta ") == [["74,5", None, None, "Alta"]]


def test_una_linea_en_blanco_entre_datos_es_una_fila_con_todo_ausente() -> None:
    assert parse_block("1\n\n3") == [["1"], [None], ["3"]]


def test_una_celda_entre_comillas_puede_llevar_saltos_de_linea_como_la_copia_una_hoja_de_calculo() -> (
    None
):
    assert parse_block('"línea 1\nlínea 2"\t5\n"dice ""hola"""\t6\n') == [
        ["línea 1\nlínea 2", "5"],
        ['dice "hola"', "6"],
    ]


def test_pegar_24_filas_con_su_encabezado_en_la_rejilla_vacia_crea_el_anexo_b1() -> None:
    """El criterio de cierre del E-18, sobre el contenido: nombres, 24 casos y escalas inferidas."""
    pegado = paste(
        GridContent(),
        0,
        0,
        _tsv([["Puntaje", "Facultad"], *zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)]),
        names=True,
        limits=LIMITES,
    )
    assert (pegado.rows, pegado.columns, pegado.overwritten) == (25, 2, 0)
    contenido = pegado.content
    assert contenido.row_count == 24
    assert _escalas(contenido) == [
        ("Puntaje", MeasurementScale.METRIC, True),
        ("Facultad", MeasurementScale.NOMINAL, True),
    ]
    assert contenido.rows[0] == ("62", "Administración")
    puntaje, facultad = contenido.typed()
    assert puntaje.variable.values == anexo_b.B1_PUNTAJE
    assert (puntaje.valid_n, puntaje.empty_n, facultad.categories_n) == (24, 0, 5)


def test_pegar_en_las_celdas_de_datos_no_toca_los_nombres() -> None:
    pegado = paste(_b1(), 24, 0, "50\tMedicina\n", names=False, limits=LIMITES)
    assert [c.name for c in pegado.content.columns] == ["Puntaje", "Facultad"]
    assert pegado.content.rows[24] == ("50", "Medicina")
    assert pegado.overwritten == 0


def test_el_pegado_cuenta_las_celdas_con_datos_que_sustituye() -> None:
    """La base de la confirmación: sustituir datos es una acción destructiva (RNF-USA-03)."""
    pegado = paste(_b1(), 0, 0, "62\tMedicina\n\t\n", names=False, limits=LIMITES)
    assert pegado.overwritten == 3  # «Administración», 71 y «Filosofía»; 62 no cambia
    assert pegado.content.rows[:2] == (("62", "Medicina"), (None, None))


def test_el_pegado_que_se_sale_de_la_rejilla_la_amplia() -> None:
    """RF-DAT-01: la rejilla es ampliable, también pegando."""
    pegado = paste(_b1(), 23, 1, "a\tb\tc\nd\te\tf\n", names=False, limits=LIMITES)
    assert (pegado.content.row_count, pegado.content.column_count) == (25, 4)
    assert [c.name for c in pegado.content.columns] == [
        "Puntaje",
        "Facultad",
        "Columna 3",
        "Columna 4",
    ]


def test_pegar_nombres_repetidos_no_cambia_nada() -> None:
    with pytest.raises(ApiError) as error:
        paste(_b1(), 0, 0, "Facultad\tFacultad\n1\t2\n", names=True, limits=LIMITES)
    assert _detalle(error) == "nombre_repetido"


def test_un_nombre_en_blanco_en_el_encabezado_pegado_conserva_el_de_la_columna() -> None:
    pegado = paste(_b1(), 0, 0, "\tFacultad UDA\n", names=True, limits=LIMITES)
    assert [c.name for c in pegado.content.columns] == ["Puntaje", "Facultad UDA"]


def test_un_pegado_mas_alla_de_los_limites_se_rechaza_con_el_limite() -> None:
    """RNF-REN-04: el mensaje dice el límite y lo recibido."""
    limites = GridLimits(max_rows=10, max_columns=3)
    with pytest.raises(ApiError) as filas:
        paste(GridContent(), 5, 0, "1\n2\n3\n4\n5\n6\n", names=False, limits=limites)
    assert _detalle(filas) == "demasiadas_filas"
    assert "10" in filas.value.details[0].message and "11" in filas.value.details[0].message
    with pytest.raises(ApiError) as columnas:
        paste(GridContent(), 0, 2, "1\t2\n", names=False, limits=limites)
    assert _detalle(columnas) == "demasiadas_columnas"


def test_un_pegado_vacio_no_cambia_nada() -> None:
    contenido = _b1()
    assert paste(contenido, 3, 1, "\r\n", names=False, limits=LIMITES).content == contenido


# ─────────────────────────────── edición celda a celda ───────────────────────────────


def test_escribir_en_la_rejilla_vacia_crea_la_columna_y_las_filas_hasta_la_celda() -> None:
    """Las filas en blanco por encima son casos sin valores: la rejilla no desplaza lo escrito."""
    contenido = set_cell(GridContent(), 2, 0, "62", limits=LIMITES)
    assert [c.name for c in contenido.columns] == [
        text("importacion", "columna_sin_nombre", numero=1)
    ]
    assert contenido.rows == ((None,), (None,), ("62",))


def test_escribir_mas_a_la_derecha_crea_las_columnas_intermedias_con_nombres_propios() -> None:
    contenido = set_cell(_b1(), 0, 3, "x", limits=LIMITES)
    assert [c.name for c in contenido.columns] == ["Puntaje", "Facultad", "Columna 3", "Columna 4"]
    assert contenido.rows[0] == ("62", "Administración", None, "x")


def test_los_nombres_generados_no_repiten_uno_existente() -> None:
    contenido = rename_column(_b1(), 1, "Columna 3", limits=LIMITES)
    contenido = set_cell(contenido, 0, 2, "x", limits=LIMITES)
    assert [c.name for c in contenido.columns] == ["Puntaje", "Columna 3", "Columna 3 (2)"]


def test_una_celda_vacia_es_un_valor_ausente_nunca_un_cero() -> None:
    """RF-DAT-06."""
    contenido = set_cell(_b1(), 4, 0, "   ", limits=LIMITES)
    puntaje = contenido.typed()[0]
    assert contenido.rows[4][0] is None
    assert puntaje.variable.values[4] is None
    assert (puntaje.valid_n, puntaje.empty_n) == (23, 1)


def test_la_coma_decimal_se_guarda_como_se_escribio_y_se_lee_con_punto() -> None:
    """RF-DAT-05: la normalización es interna; cambiar de escala nunca pierde lo escrito."""
    contenido = set_cell(_b1(), 0, 0, "74,5", limits=LIMITES)
    assert contenido.rows[0][0] == "74,5"
    assert contenido.typed()[0].variable.values[0] == 74.5


def test_las_filas_en_blanco_del_final_no_son_casos() -> None:
    contenido = set_cell(_b1(), 23, 0, "", limits=LIMITES)
    contenido = set_cell(contenido, 23, 1, "", limits=LIMITES)
    assert contenido.row_count == 23


def test_la_escala_inferida_sigue_a_los_datos() -> None:
    """RF-TIP-01: se asigna al cargar, y en la rejilla los datos se cargan celda a celda."""
    contenido = set_cell(_b1(), 0, 0, "n/d", limits=LIMITES)
    assert _escalas(contenido)[0] == ("Puntaje", MeasurementScale.NOMINAL, True)
    contenido = set_cell(contenido, 0, 0, "62", limits=LIMITES)
    assert _escalas(contenido)[0] == ("Puntaje", MeasurementScale.METRIC, True)


def test_la_escala_declarada_no_cambia_y_la_celda_incompatible_se_senala() -> None:
    """RF-DAT-07: se señala sin impedir la edición."""
    contenido = set_cell(_declarada(_b1(), 0), 8, 0, "n/d", limits=LIMITES)
    assert _escalas(contenido)[0] == ("Puntaje", MeasurementScale.METRIC, False)
    (problema,) = contenido.typed()[0].incompatible
    assert (problema.position, problema.value) == (8, "n/d")
    assert set_cell(contenido, 8, 0, "32", limits=LIMITES).typed()[0].incompatible == ()


def test_escribir_mas_alla_de_los_limites_se_rechaza() -> None:
    limites = GridLimits(max_rows=10, max_columns=3)
    with pytest.raises(ApiError) as filas:
        set_cell(GridContent(), 10, 0, "1", limits=limites)
    assert _detalle(filas) == "demasiadas_filas"
    with pytest.raises(ApiError) as columnas:
        set_cell(GridContent(), 0, 3, "1", limits=limites)
    assert _detalle(columnas) == "demasiadas_columnas"


def test_borrar_el_contenido_de_una_celda_fuera_del_rango_usado_no_crea_nada() -> None:
    assert set_cell(GridContent(), 5, 5, "", limits=LIMITES) == GridContent()


# ─────────────────────────────── nombres y escalas ───────────────────────────────


def test_renombrar_una_columna() -> None:
    contenido = rename_column(_b1(), 0, "  Nota final ", limits=LIMITES)
    assert _escalas(contenido)[0] == ("Nota final", MeasurementScale.METRIC, True)


@pytest.mark.parametrize(
    ("nombre", "tipo"), [("Facultad", "nombre_repetido"), ("   ", "texto_vacio")]
)
def test_dos_columnas_no_pueden_compartir_nombre_ni_quedarse_sin_el(nombre: str, tipo: str) -> None:
    """RF-DAT-03."""
    with pytest.raises(ApiError) as error:
        rename_column(_b1(), 0, nombre, limits=LIMITES)
    assert error.value.status_code == 422
    assert _detalle(error) == tipo


def test_nombrar_una_columna_vacia_de_la_derecha_la_crea() -> None:
    contenido = rename_column(_b1(), 3, "Edad", limits=LIMITES)
    assert [c.name for c in contenido.columns] == ["Puntaje", "Facultad", "Columna 3", "Edad"]
    assert contenido.row_count == 24


def test_corregir_la_escala_la_declara_y_dice_lo_que_retira() -> None:
    """RF-TIP-04, con las mismas reglas que ``PATCH /api/v1/datasets/{id}/variables/{nombre}``."""
    contenido, resultado = change_typing(_b1(), 0, _cambio(escala="nominal"), limits=LIMITES)
    assert _escalas(contenido)[0] == ("Puntaje", MeasurementScale.NOMINAL, False)
    assert "media" in {medida.key for medida in resultado.withdrawn_measures}
    assert contenido.rows == _b1().rows


def test_declarar_una_ordinal_guarda_el_orden_y_senala_lo_que_no_figura_en_el() -> None:
    """RF-TIP-03 y RF-DAT-07: el orden lo fija el usuario; una categoría fuera de él se señala."""
    orden = ["Administración", "Ciencia y Tecnología", "Diseño", "Filosofía", "Medicina"]
    contenido, _ = change_typing(
        _b1(), 1, _cambio(escala="ordinal", categorias=orden), limits=LIMITES
    )
    assert contenido.columns[1].categories == tuple(orden)
    assert (contenido.columns[1].scale, contenido.columns[1].inferred) == (
        MeasurementScale.ORDINAL,
        False,
    )
    assert contenido.typed()[1].incompatible == ()
    parcial, _ = change_typing(
        _b1(), 1, _cambio(escala="ordinal", categorias=orden[:4]), limits=LIMITES
    )
    assert {problema.value for problema in parcial.typed()[1].incompatible} == {"Medicina"}


def test_las_categorias_se_proponen_en_el_orden_en_que_aparecen_nunca_alfabetico() -> None:
    assert categories_in_order(_b1(), 1) == (
        "Administración",
        "Filosofía",
        "Ciencia y Tecnología",
        "Medicina",
        "Diseño",
    )
    assert categories_in_order(_b1(), 5) == ()


def test_mover_una_categoria_arriba_o_abajo() -> None:
    orden = ("Baja", "Alta", "Media")
    assert move_category(orden, 2, -1) == ("Baja", "Media", "Alta")
    assert move_category(orden, 0, 1) == ("Alta", "Baja", "Media")
    assert move_category(orden, 0, -1) == orden
    assert move_category(orden, 2, 1) == orden


def test_soltar_una_categoria_arrastrada_la_lleva_a_su_puesto_y_corre_las_de_en_medio() -> None:
    """RF-TIP-05: arrastrada varios puestos, la categoría deja el suyo y ocupa el nuevo, y las que
    quedan entre los dos se corren uno. Un puesto fuera de la lista no cambia nada."""
    orden = ("Alta", "Media", "Muy alta", "Baja", "Muy baja")
    assert move_category(orden, 4, -4) == ("Muy baja", "Alta", "Media", "Muy alta", "Baja")
    assert move_category(orden, 0, 2) == ("Media", "Muy alta", "Alta", "Baja", "Muy baja")
    assert move_category(orden, 1, 4) == orden
    assert move_category(orden, 3, -4) == orden
    assert move_category(orden, 2, 0) == orden


# ─────────────────────────────── filas y columnas ───────────────────────────────


def test_insertar_una_fila_desplaza_las_de_debajo() -> None:
    contenido = insert_row(_b1(), 1, limits=LIMITES)
    assert contenido.row_count == 25
    assert contenido.rows[:3] == (("62", "Administración"), (None, None), ("71", "Filosofía"))


def test_eliminar_una_fila_quita_el_caso() -> None:
    contenido = delete_row(_b1(), 0)
    assert contenido.row_count == 23
    assert contenido.rows[0] == ("71", "Filosofía")


def test_insertar_una_columna_la_crea_vacia_con_nombre_propio() -> None:
    contenido = insert_column(_b1(), 1, limits=LIMITES)
    assert [c.name for c in contenido.columns] == ["Puntaje", "Columna 2", "Facultad"]
    assert contenido.rows[0] == ("62", None, "Administración")


def test_eliminar_una_columna_quita_la_variable() -> None:
    contenido = delete_column(_b1(), 0)
    assert [c.name for c in contenido.columns] == ["Facultad"]
    assert contenido.rows[0] == ("Administración",)


def test_eliminar_la_ultima_columna_deja_la_rejilla_vacia() -> None:
    assert delete_column(delete_column(_b1(), 0), 0) == GridContent()


def test_insertar_o_eliminar_fuera_del_rango_usado_no_cambia_nada() -> None:
    contenido = _b1()
    assert insert_row(contenido, 24, limits=LIMITES) == contenido
    assert delete_row(contenido, 29) == contenido
    assert delete_column(contenido, 6) == contenido


def test_insertar_columnas_respeta_el_limite() -> None:
    with pytest.raises(ApiError) as error:
        insert_column(_b1(), 0, limits=GridLimits(max_rows=100, max_columns=2))
    assert _detalle(error) == "demasiadas_columnas"


def test_el_contenido_dice_cuantos_datos_hay_en_una_fila_y_en_una_columna() -> None:
    contenido = set_cell(_b1(), 3, 1, "", limits=LIMITES)
    assert (contenido.filled_in_row(3), contenido.filled_in_column(1), contenido.has_data()) == (
        1,
        23,
        True,
    )
    assert not GridContent().has_data()


# ─────────────────────────────── ejemplos ───────────────────────────────


def test_hay_al_menos_tres_ejemplos_y_uno_es_el_anexo_b1() -> None:
    """RF-DAT-08."""
    assert len(EXAMPLES) >= 3
    nombre, contenido = example_content("anexo_b1")
    assert nombre == anexo_b.B1_NAME
    puntaje, facultad = contenido.typed()
    assert (puntaje.variable.name, puntaje.variable.values) == ("Puntaje", anexo_b.B1_PUNTAJE)
    assert (facultad.variable.name, facultad.variable.values) == ("Facultad", anexo_b.B1_FACULTAD)
    assert (puntaje.variable.scale, facultad.variable.scale) == (Scale.METRIC, Scale.NOMINAL)


def test_el_ejemplo_ordinal_declara_su_orden() -> None:
    nombre, contenido = example_content("anexo_b8")
    (satisfaccion,) = contenido.typed()
    assert nombre == anexo_b.B8_NAME
    assert satisfaccion.variable.scale is Scale.ORDINAL
    assert satisfaccion.variable.categories == anexo_b.B8_SATISFACCION_ORDER
    assert satisfaccion.variable.values == anexo_b.B8_SATISFACCION
    assert not satisfaccion.inferred


def test_el_ejemplo_de_michelson_son_los_100_valores_del_nist() -> None:
    lineas = (RAIZ / "tests" / "validation" / "datos" / "nist" / "Michelso.dat").read_text(
        encoding="ascii"
    )
    certificados = tuple(float(linea) for linea in lineas.splitlines()[60:160])
    _, contenido = example_content("michelson")
    (velocidad,) = contenido.typed()
    assert velocidad.variable.values == certificados
    assert velocidad.variable.scale is Scale.METRIC


def test_un_ejemplo_que_no_existe_no_se_carga() -> None:
    with pytest.raises(KeyError):
        example_content("regresion")


# ─────────────────────────────── lo que muestra la pantalla ───────────────────────────────


def test_la_rejilla_vacia_muestra_30_filas_y_8_columnas() -> None:
    """RF-DAT-01."""
    vista = grid_view(GridContent())
    assert (MIN_ROWS, MIN_COLUMNS) == (30, 8)
    assert (len(vista.rows), len(vista.columns)) == (30, 8)
    assert all(columna.name is None for columna in vista.columns)
    assert [columna.placeholder for columna in vista.columns[:2]] == ["Columna 1", "Columna 2"]
    assert (vista.page, vista.page_count, vista.first_row, vista.last_row) == (1, 1, 1, 30)


def test_la_rejilla_siempre_deja_espacio_para_seguir_escribiendo() -> None:
    contenido = paste(
        GridContent(), 0, 0, _tsv([[i] * 9 for i in range(30)]), names=False, limits=LIMITES
    ).content
    vista = grid_view(contenido)
    assert (len(vista.rows), len(vista.columns)) == (31, 10)


def test_cada_celda_muestra_lo_que_interpreta_el_servidor() -> None:
    """RF-DAT-05 y RF-DAT-07: número con punto, texto señalado con su motivo, vacío sin nada."""
    contenido = set_cell(_declarada(_b1(), 0), 0, 0, "74,5", limits=LIMITES)
    contenido = set_cell(contenido, 1, 0, "n/d", limits=LIMITES)
    contenido = set_cell(contenido, 2, 0, "", limits=LIMITES)
    vista = grid_view(contenido)
    celdas = [vista.rows[i].cells[0] for i in range(4)]
    assert [c.text for c in celdas] == ["74.5", "n/d", "", "85"]
    assert celdas[1].issue is not None and "n/d" in celdas[1].issue
    assert [c.issue for c in (celdas[0], celdas[2], celdas[3])] == [None, None, None]
    puntaje, facultad, vacia = vista.columns[:3]
    assert (puntaje.name, puntaje.scale, puntaje.declared) == (
        "Puntaje",
        MeasurementScale.METRIC,
        True,
    )
    assert (facultad.scale, facultad.declared, vacia.name, vacia.scale) == (
        MeasurementScale.NOMINAL,
        False,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("valor", "texto"),
    [
        (None, ""),
        (62, "62"),
        (62.0, "62"),
        (74.5, "74.5"),
        (0.1, "0.1"),
        (1e-7, "1e-07"),
        ("01", "01"),
    ],
)
def test_el_texto_de_una_celda_conserva_todas_las_cifras(valor: object, texto: str) -> None:
    """Sin redondeo: la rejilla muestra el valor, no una presentación con decimales."""
    assert cell_text(valor) == texto  # type: ignore[arg-type]


def test_las_filas_se_muestran_por_paginas() -> None:
    contenido = paste(
        GridContent(), 0, 0, _tsv([[i] for i in range(150)]), names=False, limits=LIMITES
    ).content
    primera = grid_view(contenido)
    assert (PAGE_ROWS, primera.page_count, primera.first_row, primera.last_row) == (100, 2, 1, 100)
    segunda = grid_view(contenido, page=2)
    assert (segunda.first_row, segunda.last_row, len(segunda.rows)) == (101, 151, 51)
    assert segunda.rows[0].number == 101 and segunda.rows[0].cells[0].text == "100"
    assert grid_view(contenido, page=9).page == 2


def test_la_vista_marca_los_identificadores() -> None:
    """RF-TIP-02: más de 15 textos distintos quedan fuera del análisis, y se ve en la columna."""
    contenido = paste(
        GridContent(),
        0,
        0,
        _tsv([[f"Estudiante {i}"] for i in range(16)]),
        names=False,
        limits=LIMITES,
    ).content
    assert grid_view(contenido).columns[0].identifier


# ─────────────────────── métrica discreta o continua (RF-TIP-06) ───────────────────────


def test_declarar_discreta_una_metrica_la_declara_sin_retirar_nada() -> None:
    """RF-TIP-06, con las reglas de ``PATCH …/variables/{nombre}``, que la rejilla reutiliza: el dato
    solo elige la tabla de frecuencias, así que ninguna medida ni gráfico deja de admitirse."""
    contenido, resultado = change_typing(_b1(), 0, _cambio(discreta=True), limits=LIMITES)
    puntaje = contenido.columns[0]
    assert (puntaje.scale, puntaje.discrete, puntaje.inferred) == (
        MeasurementScale.METRIC,
        True,
        False,
    )
    assert (resultado.withdrawn_measures, resultado.withdrawn_charts) == ([], [])
    assert contenido.typed()[0].variable.discrete
    assert contenido.rows == _b1().rows


def test_la_cabecera_de_una_metrica_dice_si_es_discreta_y_las_demas_no_lo_ofrecen() -> None:
    """RF-TIP-06: el carácter discreto o continuo solo se declara en una métrica. En una nominal o
    una ordinal, y en las columnas vacías de la derecha, la cabecera no lo ofrece (``None``)."""
    assert grid_view(_b1()).columns[0].discrete is False
    contenido, _ = change_typing(_b1(), 0, _cambio(discreta=True), limits=LIMITES)
    puntaje, facultad, vacia = grid_view(contenido).columns[:3]
    assert (puntaje.discrete, facultad.discrete, vacia.discrete) == (True, None, None)
    nominal, _ = change_typing(contenido, 0, _cambio(escala="nominal"), limits=LIMITES)
    assert grid_view(nominal).columns[0].discrete is None
