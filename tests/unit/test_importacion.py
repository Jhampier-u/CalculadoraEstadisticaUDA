"""Lectura de archivos importados: codificación, delimitador, números y tabla (E-13).

Las piezas del servicio de importación, una a una. Las pruebas de la ruta, con archivos
de ejemplo, están en ``tests/integration/test_importacion_archivos.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.errors import ApiError
from app.resources import anexo_b
from app.schemas.common import MeasurementScale
from app.schemas.datasets import (
    DataOrigin,
    DecimalSeparator,
    Delimiter,
    PreviewColumn,
    TextEncoding,
)
from app.services.datasets import typed_from_import
from app.services.importing import (
    UNREADABLE,
    ImportLimits,
    ImportOptions,
    ImportResult,
    RawCell,
    ScaleDeclaration,
    decide_decimal_separator,
    decode_text,
    detect_delimiter,
    file_format,
    import_file,
    parse_number,
    read_delimited,
)
from core.models import Scale
from core.scales import TypedVariable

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


def test_la_evidencia_de_otra_columna_no_resuelve_la_ambiguedad() -> None:
    """Decisión 1 tras la revisión E-28 (RF-IMP-05, CU-02 4a): cada columna se decide solo con sus
    propios valores, y si sigue siendo ambigua se pregunta por ella. Que Nota lleve coma decimal
    no dice nada de «1,550». Antes la decidía sin preguntar, suponiendo que un archivo usa una
    sola convención: la decisión 1 lo descarta."""
    decision = decide_decimal_separator([("Nota", ["74,5"]), ("Ponderado", ["1,550", "1,775"])])
    assert (dict(decision.separators), decision.undecided) == (
        {"Nota": DecimalSeparator.COMMA},
        ("Ponderado",),
    )
    assert decision.separator is None


def test_dos_columnas_con_convenciones_opuestas_se_leen_cada_una_con_la_suya() -> None:
    """Decisión 1: ninguna de las dos es ambigua, así que no hay nada que preguntar. Antes se
    preguntaba por las dos, porque la otra columna contradecía la convención: ya no cuenta. El
    archivo no tiene un separador común, y la vista previa da el de cada columna."""
    decision = decide_decimal_separator([("Estatura", ["1,72"]), ("Peso", ["68.25"])])
    assert (dict(decision.separators), decision.undecided, decision.separator) == (
        {"Estatura": DecimalSeparator.COMMA, "Peso": DecimalSeparator.POINT},
        (),
        None,
    )


def test_la_respuesta_para_una_columna_la_decide_a_ella_y_a_ninguna_otra() -> None:
    """La confirmación es por columna (decisión 1): responder Ponderado no responde Bonificado."""
    columnas = [("Ponderado", ["1,550"]), ("Bonificado", ["2,125"])]
    decision = decide_decimal_separator(columnas, answers={"Ponderado": DecimalSeparator.COMMA})
    assert (dict(decision.separators), decision.undecided) == (
        {"Ponderado": DecimalSeparator.COMMA},
        ("Bonificado",),
    )


def test_el_separador_de_todo_el_archivo_decide_las_columnas_que_no_tienen_respuesta() -> None:
    """Sigue siendo posible fijarlo para todo el archivo; la respuesta de una columna manda en ella."""
    columnas = [("Nota", ["74,5"]), ("Ponderado", ["1,550"]), ("Bonificado", ["2,125"])]
    decision = decide_decimal_separator(
        columnas, chosen=DecimalSeparator.POINT, answers={"Bonificado": DecimalSeparator.COMMA}
    )
    assert dict(decision.separators) == {
        "Nota": DecimalSeparator.POINT,
        "Ponderado": DecimalSeparator.POINT,
        "Bonificado": DecimalSeparator.COMMA,
    }
    assert decision.undecided == ()


def test_una_columna_sin_decimales_no_tiene_separador_aunque_se_elija_uno() -> None:
    decision = decide_decimal_separator(
        [("Puntaje", ["62", "71"]), ("Facultad", ["Diseño"])],
        chosen=DecimalSeparator.COMMA,
        answers={"Puntaje": DecimalSeparator.POINT},
    )
    assert (dict(decision.separators), decision.undecided, decision.separator) == ({}, (), None)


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


# ─────────────────── escalas declaradas antes de importar (CU-02, 7a) ───────────────────


def _csv(*lineas: str) -> bytes:
    return ("\r\n".join(lineas) + "\r\n").encode()


B1_CSV = _csv(
    "Puntaje,Facultad",
    *(f"{p},{f}" for p, f in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)),
)
B8_CSV = _csv("Satisfacción", *(valor or "" for valor in anexo_b.B8_SATISFACCION))
"""El caso 5 del Anexo B.8 está vacío: una fila en blanco entre filas con datos."""


def _importar(datos: bytes, *declaradas: ScaleDeclaration, **opciones: Any) -> ImportResult:
    return import_file(
        datos,
        filename="datos.csv",
        name=None,
        options=ImportOptions(scales=declaradas, **opciones),
        limits=LIMITES,
    )


def _columna(resultado: ImportResult, nombre: str) -> PreviewColumn:
    (columna,) = [c for c in resultado.preview.columns if c.name == nombre]
    return columna


def _tipificada(resultado: ImportResult, nombre: str) -> TypedVariable:
    tipificadas, _ = typed_from_import(resultado)
    (variable,) = [v for v in tipificadas if v.variable.name == nombre]
    return variable


def test_sin_escalas_declaradas_cada_columna_se_importa_con_la_inferida() -> None:
    resultado = _importar(B1_CSV)
    puntaje, facultad = _columna(resultado, "Puntaje"), _columna(resultado, "Facultad")
    assert (puntaje.inferred_scale, puntaje.scale, puntaje.categories) == (
        MeasurementScale.METRIC,
        MeasurementScale.METRIC,
        None,
    )
    assert (facultad.inferred_scale, facultad.scale) == (
        MeasurementScale.NOMINAL,
        MeasurementScale.NOMINAL,
    )
    assert resultado.unknown_scales == ()
    assert _tipificada(resultado, "Puntaje").inferred


def test_una_ordinal_declarada_se_importa_con_su_orden() -> None:
    """RF-TIP-03 y CU-02, 7a: el usuario declara la ordinal y fija el orden antes de confirmar."""
    orden = anexo_b.B8_SATISFACCION_ORDER
    resultado = _importar(B8_CSV, ScaleDeclaration("Satisfacción", Scale.ORDINAL, orden))
    columna = _columna(resultado, "Satisfacción")
    assert columna.inferred_scale is MeasurementScale.NOMINAL
    assert (columna.scale, columna.categories) == (MeasurementScale.ORDINAL, list(orden))
    assert (columna.identifier, columna.missing_n, columna.uninterpretable_n) == (False, 1, 0)
    variable = _tipificada(resultado, "Satisfacción")
    assert (variable.typing.scale, variable.typing.categories) == (Scale.ORDINAL, orden)
    assert not variable.inferred
    assert variable.valid_n == 12


def test_una_ordinal_sin_orden_propone_el_de_aparicion_nunca_el_alfabetico() -> None:
    resultado = _importar(B8_CSV, ScaleDeclaration("Satisfacción", Scale.ORDINAL))
    assert _columna(resultado, "Satisfacción").categories == [
        "Alta",
        "Media",
        "Muy alta",
        "Baja",
        "Muy baja",
    ]


def test_una_categoria_que_falta_en_el_orden_declarado_no_es_interpretable() -> None:
    """RF-IMP-09: se cuenta, y el archivo no se descarta por ello."""
    orden = ("Muy baja", "Baja", "Media", "Alta")
    resultado = _importar(B8_CSV, ScaleDeclaration("Satisfacción", Scale.ORDINAL, orden))
    assert _columna(resultado, "Satisfacción").uninterpretable_n == 2
    assert _tipificada(resultado, "Satisfacción").incompatible_n == 2


def test_declarar_metrica_una_columna_de_texto_cuenta_sus_textos_como_no_interpretables() -> None:
    resultado = _importar(B1_CSV, ScaleDeclaration("Facultad", Scale.METRIC))
    facultad = _columna(resultado, "Facultad")
    assert (facultad.inferred_scale, facultad.scale) == (
        MeasurementScale.NOMINAL,
        MeasurementScale.METRIC,
    )
    assert facultad.uninterpretable_n == 24
    assert resultado.preview.rows[0] == [62, "Administración"]
    variable = _tipificada(resultado, "Facultad")
    assert (variable.typing.scale, variable.valid_n, variable.incompatible_n) == (
        Scale.METRIC,
        0,
        24,
    )


def test_declarar_la_escala_que_ya_se_infiere_la_deja_declarada() -> None:
    """Como en ``POST /api/v1/datasets``: una escala que se envía es una escala declarada."""
    resultado = _importar(B1_CSV, ScaleDeclaration("Puntaje", Scale.METRIC))
    assert _columna(resultado, "Puntaje").scale is MeasurementScale.METRIC
    assert not _tipificada(resultado, "Puntaje").inferred


def test_una_escala_para_una_columna_que_no_existe_se_informa_sin_aplicarse() -> None:
    resultado = _importar(
        B1_CSV, ScaleDeclaration("Nota", Scale.METRIC), ScaleDeclaration("Facultad", Scale.METRIC)
    )
    assert resultado.unknown_scales == ("Nota",)
    assert _columna(resultado, "Facultad").scale is MeasurementScale.METRIC
    assert [c.name for c in resultado.preview.columns] == ["Puntaje", "Facultad"]


def test_lo_que_se_crea_es_lo_que_muestra_la_vista_previa() -> None:
    """Encontrado en la revisión E-28: con el punto elegido como separador, «74,5» no es un número
    y la vista previa muestra la columna nominal, pero al confirmar se volvía a inferir con la
    lectura de la rejilla, que admite los dos separadores, y se creaba métrica (RF-IMP-07)."""
    resultado = _importar(
        _csv("Nota", "74,5", "74.25"),
        delimiter=Delimiter.SEMICOLON,
        decimal_separator=DecimalSeparator.POINT,
    )
    assert _columna(resultado, "Nota").scale is MeasurementScale.NOMINAL
    variable = _tipificada(resultado, "Nota")
    assert (variable.typing.scale, variable.inferred) == (Scale.NOMINAL, True)
    assert variable.variable.valid_values() == ("74,5", "74.25")


DOS_AMBIGUAS = _csv(
    "Caso;Nota;Ponderado;Bonificado",
    "1;74,5;1,550;2,125",
    "2;68;1,775;3,250",
    "3;81,25;1,700;2,000",
)
"""Nota lleva coma decimal; Ponderado y Bonificado pueden llevar coma decimal o de miles."""


def test_la_vista_previa_da_el_separador_de_cada_columna_y_pregunta_por_cada_ambigua() -> None:
    """RF-IMP-05 y decisión 1: una confirmación pendiente por columna ambigua, y el separador de
    cada columna, null si no tiene decimales o si está pendiente."""
    resultado = _importar(DOS_AMBIGUAS, delimiter=Delimiter.SEMICOLON)
    vista = resultado.preview
    assert [(c.name, c.decimal_separator) for c in vista.columns] == [
        ("Caso", None),
        ("Nota", DecimalSeparator.COMMA),
        ("Ponderado", None),
        ("Bonificado", None),
    ]
    assert [(p.kind, p.column) for p in vista.pending] == [
        ("separador_decimal_ambiguo", "Ponderado"),
        ("separador_decimal_ambiguo", "Bonificado"),
    ]
    assert vista.decimal_separator is None
    assert vista.rows[0] == [1, 74.5, "1,550", "2,125"]


def test_cada_columna_se_lee_con_el_separador_que_se_responde_para_ella() -> None:
    resultado = _importar(
        DOS_AMBIGUAS,
        delimiter=Delimiter.SEMICOLON,
        decimal_separators={
            "Ponderado": DecimalSeparator.COMMA,
            "Bonificado": DecimalSeparator.POINT,
        },
    )
    vista = resultado.preview
    assert vista.pending == []
    assert [c.decimal_separator for c in vista.columns] == [
        None,
        DecimalSeparator.COMMA,
        DecimalSeparator.COMMA,
        DecimalSeparator.POINT,
    ]
    # Las columnas con decimales no coinciden: el archivo no tiene un separador común.
    assert vista.decimal_separator is None
    assert vista.rows[0] == [1, 74.5, 1.55, 2125]
    assert _tipificada(resultado, "Ponderado").variable.valid_values() == (1.55, 1.775, 1.7)
    assert _tipificada(resultado, "Bonificado").variable.valid_values() == (2125, 3250, 2000)


def test_el_separador_del_archivo_es_el_de_sus_columnas_con_decimales_si_coinciden() -> None:
    resultado = _importar(
        DOS_AMBIGUAS,
        delimiter=Delimiter.SEMICOLON,
        decimal_separators={
            "Ponderado": DecimalSeparator.COMMA,
            "Bonificado": DecimalSeparator.COMMA,
        },
    )
    assert resultado.preview.decimal_separator is DecimalSeparator.COMMA


def test_la_respuesta_para_una_columna_que_no_existe_se_informa_sin_aplicarse() -> None:
    resultado = _importar(
        DOS_AMBIGUAS,
        delimiter=Delimiter.SEMICOLON,
        decimal_separators={"Nota final": DecimalSeparator.COMMA},
    )
    assert resultado.unknown_separators == ("Nota final",)
    assert [p.column for p in resultado.preview.pending] == ["Ponderado", "Bonificado"]


def test_una_escala_declarada_en_una_columna_pendiente_espera_al_separador() -> None:
    """Mientras no se elige el separador decimal, sus valores no se pueden leer (RF-IMP-05)."""
    datos = _csv(
        "Caso,Puntaje ponderado",
        *(f'{i},"{p * 25:,}"' for i, p in enumerate(anexo_b.B1_PUNTAJE, 1)),
    )
    resultado = _importar(datos, ScaleDeclaration("Puntaje ponderado", Scale.NOMINAL))
    columna = _columna(resultado, "Puntaje ponderado")
    assert [p.column for p in resultado.preview.pending] == ["Puntaje ponderado"]
    assert (columna.scale, columna.uninterpretable_n) == (MeasurementScale.NOMINAL, 0)


def test_el_orden_que_completa_la_pantalla_anade_al_final_las_categorias_que_no_nombra() -> None:
    """Al cambiar la lectura del archivo pueden aparecer categorías que el orden no nombraba:
    la pantalla las añade al final para que el usuario las coloque, en lugar de perderlas."""
    orden = ("Baja", "Media", "Alta")
    completado = _importar(
        B8_CSV, ScaleDeclaration("Satisfacción", Scale.ORDINAL, orden, complete=True)
    )
    columna = _columna(completado, "Satisfacción")
    assert columna.categories == ["Baja", "Media", "Alta", "Muy alta", "Muy baja"]
    assert columna.uninterpretable_n == 0
    estricto = _importar(B8_CSV, ScaleDeclaration("Satisfacción", Scale.ORDINAL, orden))
    assert _columna(estricto, "Satisfacción").uninterpretable_n == 3
