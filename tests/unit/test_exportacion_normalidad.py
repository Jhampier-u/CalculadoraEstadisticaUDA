"""La prueba de normalidad en las exportaciones (ERS v1.8; RF-OUT-01, RF-OUT-02, RF-OUT-04, RF-OUT-05).

Como el resto, la exportación imprime lo que muestra la tarjeta y no vuelve a calcular nada. Lo que
se comprueba aquí: que el PDF lleva, en el apartado de su tipo de cálculo, la tabla de cada variable
con las mismas cifras que la pantalla y su gráfico Q-Q, y las explicaciones solo si se piden; que el
libro lleva una hoja con las pruebas; y que el documento identifica la prueba, que no registra un
análisis (RF-OUT-04).

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import re
import struct
import zlib
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from openpyxl import load_workbook

from app.resources import text
from app.schemas.common import CalculationOptions
from app.services.canvas import CardView, Recipe, build_normality_card
from app.services.conventions import Conventions
from app.services.export_pdf import build_pdf
from app.services.export_xlsx import build_xlsx
from app.services.exports import CardExport, ExportDocument
from core.scales import TypedVariable, type_variable
from pdf_texto import imagenes, texto

B1_PUNTAJE = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip
CONJUNTO = "6650a1b2c3d4e5f6a7b8c9d0"
GENERADO = datetime(2026, 9, 30, 19, 30, tzinfo=UTC)
MODIFICADO = datetime(2026, 9, 30, 18, 0, tzinfo=UTC)
TRES = ("anderson_darling", "kolmogorov_smirnov", "shapiro_wilk")

TIPIFICADAS: Mapping[str, TypedVariable] = {
    "Puntaje": type_variable("Puntaje", tuple(float(v) for v in B1_PUNTAJE)),
    "Constante": type_variable("Constante", (4.0,) * 12),
}


def _tarjeta(
    pruebas: tuple[str, ...] = TRES, variables: tuple[str, ...] = ("Puntaje",)
) -> CardView:
    receta = Recipe(number=1, module="normalidad", variables=variables, measures=(), tests=pruebas)
    return build_normality_card(
        receta,
        TIPIFICADAS,
        dataset_id=CONJUNTO,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(options=CalculationOptions()),
    )


def _documento(tarjetas: tuple[CardExport, ...], *, explicaciones: bool = False) -> ExportDocument:
    return ExportDocument(
        generated_at=GENERADO,
        cards=tarjetas,
        convention=tarjetas[0].view.convention,
        decimals=3,
        explanations=explicaciones,
    )


def _llano(escrito: str) -> str:
    return re.sub(r"\s+", " ", escrito)


def _png() -> bytes:
    """Un PNG de 2 × 2 píxeles, suficiente para que el PDF lo incruste."""

    def bloque(clase: bytes, datos: bytes) -> bytes:
        return (
            struct.pack(">I", len(datos))
            + clase
            + datos
            + struct.pack(">I", zlib.crc32(clase + datos))
        )

    cabecera = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    fila = bytes([0, 200, 0, 0, 200, 0, 0])
    return (
        b"\x89PNG\r\n\x1a\n"
        + bloque(b"IHDR", cabecera)
        + bloque(b"IDAT", zlib.compress(fila + fila))
        + bloque(b"IEND", b"")
    )


# ─────────────────────────────── el PDF ───────────────────────────────


def test_el_pdf_lleva_la_tabla_de_cada_variable_con_las_cifras_de_la_tarjeta() -> None:
    tarjeta = _tarjeta()
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),)))))
    assert text("pantalla", "modulo_normalidad") in escrito
    assert tarjeta.title in escrito
    assert tarjeta.convention in escrito
    for encabezado in ("normalidad_prueba", "normalidad_estadistico", "normalidad_valor_p", "normalidad_conclusion"):  # fmt: skip
        assert text("pantalla", encabezado) in escrito
    (bloque,) = tarjeta.normality
    assert (
        text("pantalla", "normalidad_resumen", media=bloque.mean, desviacion=bloque.std_dev)
        in escrito
    )
    for fila in bloque.rows:
        assert fila.statistic is not None and fila.p_value is not None and fila.verdict is not None
        for valor in (fila.label, fila.statistic, fila.p_value, fila.verdict, *fila.warnings):
            assert valor in escrito, valor


def test_el_indice_del_informe_cuenta_la_prueba_de_normalidad() -> None:
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=_tarjeta()),)))))
    entrada = text("exportacion", "indice_entrada_uno", tipo=text("pantalla", "modulo_normalidad"))
    assert entrada in escrito


def test_el_pdf_lleva_el_grafico_q_q_de_cada_variable_como_imagen_detras_de_su_tabla() -> None:
    tarjeta = _tarjeta()
    (figura,) = tarjeta.figures
    imagen = {(figura.variable, figura.chart): _png()}
    pdf = build_pdf(_documento((CardExport(view=tarjeta, images=imagen),)))
    escrito = _llano(texto(pdf))
    assert escrito.index(tarjeta.normality[0].rows[-1].label) < escrito.index(figura.title)
    assert len(imagenes(pdf)) == 1


def test_las_explicaciones_de_las_pruebas_y_del_grafico_q_q_solo_van_si_se_piden() -> None:
    tarjeta = _tarjeta(("shapiro_wilk",))
    prueba = tarjeta.normality[0].rows[0].explanation
    grafico = tarjeta.figures[0].explanation
    assert grafico is not None
    sin = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),)))))
    con = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),), explicaciones=True))))
    for explicacion in (prueba, grafico):
        assert explicacion.substitution not in sin
        assert explicacion.substitution in con
    assert prueba.result is not None and prueba.result in con


def test_una_prueba_no_calculable_dice_por_que_en_el_pdf() -> None:
    tarjeta = _tarjeta(variables=("Constante",))
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),)))))
    for fila in tarjeta.normality[0].rows:
        assert fila.reason is not None and fila.reason in escrito


# ─────────────────────────────── el libro ───────────────────────────────


def _hoja(tarjeta: CardView) -> list[tuple[Any, ...]]:
    libro = load_workbook(io.BytesIO(build_xlsx(_documento((CardExport(view=tarjeta),)))))
    return list(libro[text("exportacion", "hoja_normalidad")].iter_rows(values_only=True))


def test_el_libro_lleva_una_hoja_con_las_pruebas_de_cada_variable() -> None:
    tarjeta = _tarjeta()
    cabecera, *filas = _hoja(tarjeta)
    assert cabecera == tuple(
        text("exportacion", clave)
        for clave in (
            "columna_variable",
            "columna_prueba",
            "columna_estadistico",
            "columna_valor_p",
            "columna_conclusion",
            "columna_recomendada",
            "columna_validos",
            "columna_omitidos",
            "columna_media",
            "columna_desviacion",
            "columna_advertencias",
            "columna_convenio",
        )
    )
    (bloque,) = tarjeta.normality
    for escrita, fila in zip(filas, bloque.rows, strict=True):
        assert escrita == (
            "Puntaje",
            fila.label,
            fila.statistic,
            fila.p_value,
            fila.verdict,
            text("exportacion", "si" if fila.recommended else "no"),
            24,
            0,
            bloque.mean,
            bloque.std_dev,
            " ".join(fila.warnings) or None,
            tarjeta.convention,
        )


def test_una_prueba_no_calculable_dice_por_que_en_el_libro() -> None:
    tarjeta = _tarjeta(("shapiro_wilk",), ("Constante",))
    _, fila = _hoja(tarjeta)
    (prueba,) = tarjeta.normality[0].rows
    assert prueba.reason is not None
    assert (fila[2], fila[3]) == (None, None)
    assert prueba.reason in fila[4]


# ─────────────────────────────── de dónde sale ───────────────────────────────


def test_el_documento_identifica_la_prueba_de_normalidad() -> None:
    tarjeta = _tarjeta()
    documento = _documento((CardExport(view=tarjeta),))
    assert tarjeta.identifier is not None
    assert tarjeta.identifier in documento.analysis_ids
