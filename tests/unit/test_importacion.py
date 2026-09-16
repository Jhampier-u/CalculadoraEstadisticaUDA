"""Lectura de archivos importados: codificación, delimitador, números y tabla (E-13).

Las piezas del servicio de importación, una a una. Las pruebas de la ruta, con archivos
de ejemplo, están en ``tests/integration/test_importacion_archivos.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest

from app.errors import ApiError
from app.schemas.datasets import DataOrigin, DecimalSeparator, Delimiter, TextEncoding
from app.services.importing import (
    UNREADABLE,
    ImportLimits,
    RawCell,
    decide_decimal_separator,
    decode_text,
    detect_delimiter,
    file_format,
    parse_number,
    read_delimited,
)

LIMITES = ImportLimits(max_bytes=10 * 1024 * 1024, max_rows=100_000, max_columns=50)


def _detalle(error: pytest.ExceptionInfo[ApiError]) -> tuple[int, str, int | None]:
    (detalle,) = error.value.details
    return error.value.status_code, detalle.type, detalle.row


# ─────────────────────────────── formato ───────────────────────────────


@pytest.mark.parametrize(
    ("nombre", "formato"),
    [
        ("anexo_b1.csv", DataOrigin.CSV),
        ("ANEXO.TSV", DataOrigin.TSV),
        ("libro.xlsx", DataOrigin.XLSX),
    ],
)
def test_el_formato_sale_de_la_extension(nombre: str, formato: DataOrigin) -> None:
    assert file_format(nombre) is formato


@pytest.mark.parametrize("nombre", ["datos.txt", "libro.xlsm", "libro.xls", "sin_extension", None])
def test_un_formato_distinto_de_csv_tsv_y_xlsx_se_rechaza(nombre: str | None) -> None:
    """RF-IMP-01. Un .xlsm puede traer macros: no se admite."""
    with pytest.raises(ApiError) as error:
        file_format(nombre)
    assert (error.value.status_code, error.value.code) == (415, "formato_no_admitido")


# ─────────────────────────────── codificación (RF-IMP-03) ───────────────────────────────

TEXTO = "Facultad\nAdministración\nCiencia y Tecnología\nDiseño\n"


def test_la_marca_de_orden_de_bytes_identifica_utf8_con_bom_y_no_pasa_al_texto() -> None:
    texto, codificacion = decode_text(b"\xef\xbb\xbf" + TEXTO.encode("utf-8"), TextEncoding.AUTO)
    assert (texto, codificacion) == (TEXTO, TextEncoding.UTF8_BOM)


def test_un_texto_que_se_decodifica_como_utf8_es_utf8() -> None:
    assert decode_text(TEXTO.encode("utf-8"), TextEncoding.AUTO) == (TEXTO, TextEncoding.UTF8)


def test_un_texto_que_no_es_utf8_se_lee_como_windows_1252() -> None:
    assert decode_text(TEXTO.encode("cp1252"), TextEncoding.AUTO) == (
        TEXTO,
        TextEncoding.WINDOWS_1252,
    )


def test_un_byte_suelto_en_un_utf8_no_lo_convierte_en_windows_1252() -> None:
    """Un archivo UTF-8 con un byte dañado sigue siendo UTF-8; ese byte queda ilegible.

    Leerlo como Windows-1252 cambiaría en silencio todas las tildes («AdministraciÃ³n»).
    """
    datos = TEXTO.encode("utf-8").replace("Diseño".encode(), b"Dise\xf1o")
    texto, codificacion = decode_text(datos, TextEncoding.AUTO)
    assert codificacion is TextEncoding.UTF8
    assert "Administración" in texto
    assert "Dise�o" in texto


def test_la_codificacion_indicada_por_el_usuario_manda_aunque_no_sea_la_detectada() -> None:
    """RF-IMP-03: la detección se puede corregir. Lo que no se lee queda ilegible, no se descarta."""
    texto, codificacion = decode_text(TEXTO.encode("cp1252"), TextEncoding.UTF8)
    assert codificacion is TextEncoding.UTF8
    assert "Administraci�n" in texto


def test_windows_1252_indicada_por_el_usuario_se_respeta_aunque_el_archivo_sea_utf8() -> None:
    """En Windows-1252 cada byte es un carácter: la lectura no falla, aunque las tildes salgan mal."""
    texto, codificacion = decode_text(TEXTO.encode("utf-8"), TextEncoding.WINDOWS_1252)
    assert codificacion is TextEncoding.WINDOWS_1252
    assert "AdministraciÃ³n" in texto


# ─────────────────────────────── delimitador (RF-IMP-02) ───────────────────────────────


@pytest.mark.parametrize(
    ("texto", "origen", "delimitador"),
    [
        ("Puntaje,Facultad\n62,Administración\n71,Filosofía\n", DataOrigin.CSV, Delimiter.COMMA),
        (
            "Puntaje;Facultad\n62;Administración\n74,5;Filosofía\n",
            DataOrigin.CSV,
            Delimiter.SEMICOLON,
        ),
        ("Puntaje\tFacultad\n62\tAdministración\n71\tFilosofía\n", DataOrigin.TSV, Delimiter.TAB),
        (
            'Puntaje,Facultad\n68,"Ciencia; y Tecnología"\n62,Administración\n',
            DataOrigin.CSV,
            Delimiter.COMMA,
        ),
        # Filas desiguales: gana el delimitador con el que más filas tienen la misma anchura.
        ("A;B;C\n1;2;3\n4;5\n6;7;8\n9;10;11\n", DataOrigin.CSV, Delimiter.SEMICOLON),
    ],
)
def test_el_delimitador_se_detecta_por_la_estructura_de_las_filas(
    texto: str, origen: DataOrigin, delimitador: Delimiter
) -> None:
    assert detect_delimiter(texto, origen) is delimitador


@pytest.mark.parametrize(
    ("origen", "delimitador"), [(DataOrigin.CSV, Delimiter.COMMA), (DataOrigin.TSV, Delimiter.TAB)]
)
def test_con_una_sola_columna_el_delimitador_es_el_de_la_extension(
    origen: DataOrigin, delimitador: Delimiter
) -> None:
    assert detect_delimiter("Puntaje\n62\n71\n", origen) is delimitador


# ─────────────────────────────── números ───────────────────────────────


@pytest.mark.parametrize(
    ("texto", "separador", "numero"),
    [
        ("74", DecimalSeparator.POINT, 74),
        ("74", DecimalSeparator.COMMA, 74),
        ("74.5", DecimalSeparator.POINT, 74.5),
        ("74,5", DecimalSeparator.COMMA, 74.5),
        ("-3,25", DecimalSeparator.COMMA, -3.25),
        ("+0.5", DecimalSeparator.POINT, 0.5),
        (",5", DecimalSeparator.COMMA, 0.5),
        ("1,250", DecimalSeparator.POINT, 1250),
        ("1,250", DecimalSeparator.COMMA, 1.25),
        ("1.234.567,5", DecimalSeparator.COMMA, 1234567.5),
        ("1,234,567.5", DecimalSeparator.POINT, 1234567.5),
        ("1,5E3", DecimalSeparator.COMMA, 1500.0),
        ("2.5e-3", DecimalSeparator.POINT, 0.0025),
    ],
)
def test_un_numero_se_lee_con_el_separador_de_su_columna(
    texto: str, separador: DecimalSeparator, numero: float
) -> None:
    leido = parse_number(texto, separador)
    assert leido == numero
    assert type(leido) is type(numero)


@pytest.mark.parametrize(
    ("texto", "separador"),
    [
        ("74,5", DecimalSeparator.POINT),
        ("74.25", DecimalSeparator.COMMA),
        ("1,2,3", DecimalSeparator.COMMA),
        ("12,34", DecimalSeparator.POINT),
        ("12 345", DecimalSeparator.POINT),
        ("1e400", DecimalSeparator.POINT),
        ("NaN", DecimalSeparator.POINT),
        ("45%", DecimalSeparator.POINT),
        ("N/A", DecimalSeparator.POINT),
    ],
)
def test_lo_que_no_es_un_numero_finito_en_esa_convencion_no_se_lee_como_numero(
    texto: str, separador: DecimalSeparator
) -> None:
    assert parse_number(texto, separador) is None


# ─────────────────────────────── separador decimal (RF-IMP-05) ───────────────────────────────


def _decision(**columnas: list[object]) -> tuple[DecimalSeparator | None, tuple[str, ...]]:
    decision = decide_decimal_separator(list(columnas.items()))  # type: ignore[arg-type]
    return decision.separator, decision.undecided


def test_un_decimal_con_coma_en_cualquier_valor_decide_la_columna() -> None:
    """«74,5» solo puede ser un decimal: la coma de miles lleva siempre tres cifras detrás."""
    assert _decision(Nota=["62", "74,5", "1,250"]) == (DecimalSeparator.COMMA, ())


def test_un_decimal_con_punto_decide_la_columna() -> None:
    assert _decision(Nota=["62", "74.25"]) == (DecimalSeparator.POINT, ())


def test_si_todos_los_separadores_pueden_ser_de_miles_la_columna_es_ambigua() -> None:
    """«1,550» vale 1550 con punto decimal y 1.55 con coma decimal: no se decide."""
    assert _decision(Ponderado=["1,550", "1,775", "800"]) == (None, ("Ponderado",))


def test_una_columna_con_las_dos_convenciones_es_ambigua() -> None:
    assert _decision(Nota=["74,5", "74.25"]) == (None, ("Nota",))


def test_la_evidencia_de_otra_columna_resuelve_la_ambiguedad() -> None:
    """Un archivo usa una sola convención: si Nota tiene coma decimal, «1,550» es 1.55."""
    assert _decision(Nota=["74,5"], Ponderado=["1,550", "1,775"]) == (DecimalSeparator.COMMA, ())


def test_dos_columnas_con_convenciones_opuestas_piden_confirmar_las_dos() -> None:
    assert _decision(Estatura=["1,72"], Peso=["68.25"]) == (None, ("Estatura", "Peso"))


def test_sin_ningun_separador_no_hay_nada_que_decidir() -> None:
    assert _decision(Puntaje=["62", "71", None], Facultad=["Administración"]) == (None, ())


def test_una_columna_de_texto_no_aporta_evidencia() -> None:
    """«Calle 5, portal 2» no es un número: sus comas no dicen nada del separador decimal."""
    assert _decision(Direccion=["Calle 5, portal 2", "3,5"], Ponderado=["1,550"]) == (
        None,
        ("Ponderado",),
    )


def test_los_numeros_de_una_hoja_de_calculo_no_aportan_evidencia() -> None:
    """Un número guardado como número no tiene separador; solo cuentan los guardados como texto."""
    assert _decision(Puntaje=[62.5, 71, "1,550"]) == (None, ("Puntaje",))


def test_una_celda_ilegible_no_impide_decidir() -> None:
    assert _decision(Nota=["74,5", UNREADABLE, None]) == (DecimalSeparator.COMMA, ())


# ─────────────────────────────── tabla ───────────────────────────────


def _tabla(
    texto: str, *, encabezado: bool = True, limites: ImportLimits = LIMITES
) -> tuple[list[str], list[list[RawCell]], int]:
    tabla = read_delimited(texto, Delimiter.COMMA, header=encabezado, limits=limites)
    return tabla.names, tabla.columns, tabla.row_count


def test_las_celdas_vacias_son_valores_ausentes_y_los_espacios_se_recortan() -> None:
    """RF-DAT-06: una celda vacía nunca es un cero."""
    nombres, columnas, filas = _tabla(" Puntaje , Facultad\n62, Administración \n,Diseño\n  ,\n")
    assert nombres == ["Puntaje", "Facultad"]
    assert columnas == [["62", None], ["Administración", "Diseño"]]
    assert filas == 2


def test_una_fila_en_blanco_entre_datos_es_un_caso_con_sus_valores_ausentes() -> None:
    """Anexo B.8: exportado a CSV, el caso 5 vacío de Satisfacción es una línea en blanco.

    Si se descartara, la variable tendría 12 casos y ningún omitido, y la Tabla 44 espera
    uno. Las líneas en blanco antes de la primera fila y después de la última no son
    casos: son el principio y el final del archivo.
    """
    _, columnas, filas = _tabla("\n\nPuntaje\n62\n\n71\n\n")
    assert (columnas, filas) == ([["62", None, "71"]], 3)


def test_una_fila_en_blanco_con_separadores_tambien_es_un_caso_ausente() -> None:
    _, columnas, filas = _tabla("Puntaje,Facultad\n62,Administración\n,\n71,Filosofía\n,\n")
    assert (columnas, filas) == ([["62", None, "71"], ["Administración", None, "Filosofía"]], 3)


def test_las_filas_en_blanco_del_final_no_cuentan_para_el_limite() -> None:
    limites = ImportLimits(max_bytes=LIMITES.max_bytes, max_rows=2, max_columns=50)
    _, _, filas = _tabla("Puntaje\n62\n71\n" + "\n" * 10, limites=limites)
    assert filas == 2


def test_sin_encabezado_las_columnas_se_nombran_por_su_posicion() -> None:
    """RF-IMP-04: la primera fila es de datos."""
    nombres, columnas, filas = _tabla("Puntaje,Facultad\n62,Administración\n", encabezado=False)
    assert nombres == ["Columna 1", "Columna 2"]
    assert columnas == [["Puntaje", "62"], ["Facultad", "Administración"]]
    assert filas == 2


def test_un_encabezado_vacio_o_repetido_recibe_un_nombre_unico() -> None:
    """RF-DAT-03: dos columnas no pueden llamarse igual."""
    nombres, _, _ = _tabla("Puntaje,,Puntaje,Puntaje (2)\n1,2,3,4\n")
    assert nombres == ["Puntaje", "Columna 2", "Puntaje (3)", "Puntaje (2)"]


def test_los_separadores_de_mas_al_final_del_encabezado_no_crean_columnas() -> None:
    """Una hoja de cálculo exporta a veces celdas vacías de más: «Puntaje,Facultad,,»."""
    nombres, columnas, _ = _tabla("Puntaje,Facultad,,\n62,Administración,,\n")
    assert (nombres, columnas) == (["Puntaje", "Facultad"], [["62"], ["Administración"]])


def test_un_encabezado_que_no_se_puede_leer_se_rechaza_sin_fila() -> None:
    with pytest.raises(ApiError) as error:
        _tabla('"Puntaje,Facultad\n62,Administración\n')
    assert _detalle(error) == (422, "archivo_danado", None)


def test_una_fila_corta_se_completa_con_ausentes_y_las_celdas_vacias_de_mas_se_ignoran() -> None:
    _, columnas, _ = _tabla("Puntaje,Facultad\n62\n71,Filosofía,,\n")
    assert columnas == [["62", "71"], [None, "Filosofía"]]


def test_una_fila_con_datos_de_mas_se_rechaza_indicando_la_fila() -> None:
    with pytest.raises(ApiError) as error:
        _tabla("Puntaje,Facultad\n62,Administración\n71,Filosofía,Medicina\n")
    assert _detalle(error) == (422, "fila_con_celdas_de_mas", 2)


def test_una_comilla_sin_cerrar_se_rechaza_indicando_la_fila_donde_empieza() -> None:
    """CU-02, E2: el sistema informa de la posición donde falla la lectura."""
    with pytest.raises(ApiError) as error:
        _tabla('Puntaje,Facultad\n62,Administración\n71,"Filosofía\n68,Diseño\n')
    assert _detalle(error) == (422, "archivo_danado", 2)


def test_la_fila_danada_se_cuenta_con_las_filas_en_blanco_anteriores() -> None:
    with pytest.raises(ApiError) as error:
        _tabla('Puntaje,Facultad\n62,Administración\n\n71,"Filosofía\n68,Diseño\n')
    assert _detalle(error) == (422, "archivo_danado", 3)


def test_un_caracter_nulo_indica_un_archivo_binario_y_se_rechaza() -> None:
    with pytest.raises(ApiError) as error:
        _tabla("Puntaje\n62\n7\x001\n")
    assert _detalle(error)[:2] == (422, "archivo_danado")


def test_mas_filas_que_el_limite_se_rechazan_contando_todas() -> None:
    """RF-IMP-08: el mensaje indica el límite y el número de filas del archivo."""
    limites = ImportLimits(max_bytes=LIMITES.max_bytes, max_rows=10, max_columns=50)
    with pytest.raises(ApiError) as error:
        _tabla("Puntaje\n" + "62\n" * 24, limites=limites)
    assert _detalle(error)[:2] == (422, "demasiadas_filas")
    assert "24" in error.value.details[0].message
    assert "10" in error.value.details[0].message


def test_mas_columnas_que_el_limite_se_rechazan() -> None:
    limites = ImportLimits(max_bytes=LIMITES.max_bytes, max_rows=100, max_columns=1)
    with pytest.raises(ApiError) as error:
        _tabla("Puntaje,Facultad\n62,Administración\n", limites=limites)
    assert _detalle(error)[:2] == (422, "demasiadas_columnas")


def test_una_celda_con_bytes_ilegibles_se_marca_como_ilegible() -> None:
    _, columnas, _ = _tabla("Facultad\nDise�o\nMedicina\n")
    assert columnas == [[UNREADABLE, "Medicina"]]
