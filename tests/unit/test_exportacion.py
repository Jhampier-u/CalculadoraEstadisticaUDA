"""Exportación a PDF, XLSX, PNG y SVG (E-23, RF-OUT-01 a RF-OUT-07, RF-EXP-07, RF-IMP-11).

Una exportación no vuelve a calcular nada: imprime lo que la pantalla muestra. De ahí que lo
que se comprueba aquí sea, sobre todo, que lo escrito en el documento es exactamente lo que
lleva la tarjeta del lienzo (RF-OUT-05), y que el documento dice de dónde sale (RF-OUT-04).

- **El PDF** abre con una portada con la fecha y la hora, resume los datos de origen y los
  convenios aplicados, y sigue con las tablas de resultados y los gráficos (RF-OUT-01). Las
  explicaciones solo van si se piden (RF-EXP-07). Lo genera reportlab, en el propio proceso:
  no hay ofimática en el servidor, y ninguna prueba deja que se lance un proceso externo.
- **El XLSX** lleva una hoja para los datos, otra para los estadísticos, una por cada tabla de
  frecuencias y otra para los metadatos (RF-OUT-02). Ningún texto que empiece por ``=``, ``+``,
  ``-`` o ``@`` se escribe como fórmula (RF-IMP-11), y el texto llega intacto: neutralizarlo no
  puede cambiar lo que se exporta.
- **Las imágenes** salen de la misma especificación de figura que la pantalla (E-21) y declaran
  dentro su procedencia (RF-OUT-04).

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import re
import struct
import subprocess
import zlib
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from openpyxl import load_workbook
from PIL import Image as PILImage
from reportlab.pdfbase.ttfonts import TTFont

from app.api import exports as exports_api
from app.capacity import PDF_PICTURE_BYTES
from app.resources import text
from app.schemas.analyses import Analysis, AnalysisRequest, MeasureComputed
from app.schemas.common import CalculationOptions
from app.schemas.exports import ExportFormat
from app.schemas.sampling import SampleSizeRequest
from app.services.analyses import build_analysis, compute_variables
from app.services.canvas import (
    CardView,
    FigureSettings,
    Recipe,
    build_card,
    build_chart_card,
    card_from_analysis,
)
from app.services.chart_images import (
    IMAGE_WIDTH,
    ChartRenderer,
    RenderPriority,
    png_with_text,
    svg_with_metadata,
)
from app.services.conventions import Conventions
from app.services.export_pdf import PDF_FONTS, PDF_PICTURE_WIDTH, build_pdf, prepare_picture
from app.services.export_xlsx import build_xlsx
from app.services.exports import (
    CardExport,
    ExportDocument,
    SamplingView,
    SourceView,
    export_identifier,
    sampling_view,
)
from app.services.sampling import sampling_result
from core.catalog import measure_info
from core.models import CalcOptions, QuantileType, Scale, VarianceBasis
from core.scales import TypedVariable, Typing, type_variable
from core.version import ENGINE_VERSION
from imagen_texto import metadatos_svg, textos_png
from pdf_texto import (
    caracteres_sin_glifo,
    fuentes,
    imagenes,
    imagenes_incrustadas,
    texto,
    textos,
)

B1_PUNTAJE = (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67)  # fmt: skip
B1_FACULTAD = (
    "Administración", "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Medicina", "Administración", "Filosofía",
    "Ciencia y Tecnología", "Administración", "Diseño", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Medicina", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Filosofía", "Ciencia y Tecnología",
)  # fmt: skip

CONJUNTO = "6650a1b2c3d4e5f6a7b8c9d0"
GENERADO = datetime(2026, 9, 15, 19, 30, tzinfo=UTC)
MODIFICADO = datetime(2026, 9, 15, 18, 0, tzinfo=UTC)
"""La última modificación del conjunto: la versión de los datos de la que salen los gráficos."""
MEDIDAS = ("media", "mediana", "moda", "varianza", "desv_tipica", "minimo", "maximo", "rango", "q1", "q2", "q3", "tabla_frecuencias")  # fmt: skip

TIPIFICADAS: Mapping[str, TypedVariable] = {
    "Puntaje": type_variable("Puntaje", tuple(float(v) for v in B1_PUNTAJE)),
    "Facultad": type_variable("Facultad", B1_FACULTAD),
}


# ─────────────────────────────── el material ───────────────────────────────


def _analisis(
    variables: tuple[str, ...],
    medidas: tuple[str, ...],
    *,
    opciones: Mapping[str, Any] | None = None,
    identificador: str = "6650a1b2c3d4e5f6a7b8ca01",
) -> Analysis:
    peticion = AnalysisRequest.model_validate(
        {
            "conjuntoId": CONJUNTO,
            "variables": list(variables),
            "medidas": list(medidas),
            "opciones": dict(opciones or {}),
        }
    )
    calculadas = compute_variables(peticion, TIPIFICADAS, request_id="prueba")
    return build_analysis(peticion, calculadas, analysis_id=identificador, created_at=GENERADO)


def _png(tono: int = 255) -> bytes:
    """Un PNG de 2 × 2 píxeles, suficiente para que el PDF lo incruste.

    ``tono`` cambia su contenido: el generador de PDF incrusta una sola vez dos imágenes
    iguales, así que dos figuras distintas necesitan dos imágenes distintas.
    """

    def bloque(clase: bytes, datos: bytes) -> bytes:
        return (
            struct.pack(">I", len(datos))
            + clase
            + datos
            + struct.pack(">I", zlib.crc32(clase + datos))
        )

    cabecera = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    fila = bytes([0, tono, 0, 0, tono, 0, 0])
    pixeles = zlib.compress(fila + fila)
    return (
        b"\x89PNG\r\n\x1a\n"
        + bloque(b"IHDR", cabecera)
        + bloque(b"IDAT", pixeles)
        + bloque(b"IEND", b"")
    )


def _origen(filas: tuple[tuple[Any, ...], ...] = ()) -> SourceView:
    return SourceView(
        name="Anexo B.1",
        origin=text("exportacion", "origen_manual"),
        row_count=len(filas) or len(B1_PUNTAJE),
        variables=(
            ("Puntaje", text("pantalla", "escala_metrica")),
            ("Facultad", text("pantalla", "escala_nominal")),
        ),
        columns=("Puntaje", "Facultad"),
        rows=filas or tuple((p, f) for p, f in zip(B1_PUNTAJE, B1_FACULTAD, strict=True)),
    )


def _tarjeta(
    analisis: Analysis, imagenes_figuras: Mapping[tuple[str, str], bytes] = {}
) -> CardExport:
    return CardExport(
        view=card_from_analysis(analisis, number=1, labels={}),
        analysis=analisis,
        images=imagenes_figuras,
    )


def _documento(
    tarjetas: tuple[CardExport, ...] = (),
    *,
    explicaciones: bool = False,
    origenes: tuple[SourceView, ...] | None = None,
) -> ExportDocument:
    return ExportDocument(
        generated_at=GENERADO,
        cards=tarjetas,
        sources=_origen_por_defecto() if origenes is None else origenes,
        convention=CalcOptions().describe(),
        decimals=CalcOptions().decimals,
        explanations=explicaciones,
    )


def _origen_por_defecto() -> tuple[SourceView, ...]:
    return (_origen(),)


@pytest.fixture(scope="module")
def puntaje() -> Analysis:
    return _analisis(("Puntaje",), MEDIDAS)


@pytest.fixture(scope="module")
def documento(puntaje: Analysis) -> ExportDocument:
    return _documento((_tarjeta(puntaje),))


@pytest.fixture(scope="module")
def pdf(documento: ExportDocument) -> bytes:
    return build_pdf(documento)


@pytest.fixture(scope="module")
def libro(documento: ExportDocument) -> Any:
    return load_workbook(io.BytesIO(build_xlsx(documento)))


def _llano(escrito: str) -> str:
    """El texto de un PDF con los espacios normalizados: reportlab parte los párrafos en
    renglones, y un valor puede quedar al final de uno."""
    return re.sub(r"\s+", " ", escrito)


def _mostrado(tarjeta: CardView) -> list[str]:
    """Todo lo que la tarjeta muestra como valor, en el orden en que lo muestra."""
    valores: list[str] = []
    for bloque in tarjeta.blocks:
        valores += [fila.value for fila in bloque.measures if fila.value is not None]
        for tabla in bloque.tables:
            for fila in tabla.rows:
                valores += [
                    fila.label,
                    *([fila.midpoint] if fila.midpoint is not None else []),
                    str(fila.absolute),
                    fila.relative,
                    str(fila.cumulative_absolute),
                    fila.cumulative_relative,
                ]
    return valores


# ─────────────────────────────── lo común a toda exportación ───────────────────────────────


def test_toda_exportacion_lleva_fecha_version_e_identificador(documento: ExportDocument) -> None:
    """RF-OUT-04."""
    filas = dict(documento.metadata)
    assert filas[text("exportacion", "metadato_generado")] == documento.generated_on
    assert filas[text("exportacion", "metadato_motor")] == ENGINE_VERSION
    assert filas[text("exportacion", "metadato_analisis")] == "6650a1b2c3d4e5f6a7b8ca01"
    assert filas[text("exportacion", "metadato_identificador")] == documento.identifier


def test_el_identificador_se_deriva_del_contenido(puntaje: Analysis) -> None:
    """Como el del análisis (RF-API-04): la misma exportación se nombra siempre igual."""
    uno = _documento((_tarjeta(puntaje),))
    otro = _documento((_tarjeta(puntaje),))
    con_explicaciones = _documento((_tarjeta(puntaje),), explicaciones=True)
    assert uno.identifier == otro.identifier
    assert uno.identifier != con_explicaciones.identifier
    assert re.fullmatch(r"[0-9a-f]{16}", uno.identifier)


def test_el_identificador_no_depende_de_la_hora_de_generacion(puntaje: Analysis) -> None:
    tarde = ExportDocument(
        generated_at=datetime(2027, 1, 1, tzinfo=UTC),
        cards=(_tarjeta(puntaje),),
        sources=_origen_por_defecto(),
        convention=CalcOptions().describe(),
        decimals=3,
        explanations=False,
    )
    assert tarde.identifier == _documento((_tarjeta(puntaje),)).identifier
    assert export_identifier(tarde) == tarde.identifier


# ─────────────────────────────── el PDF ───────────────────────────────


def test_el_pdf_abre_con_una_portada_con_la_fecha_y_la_hora(
    pdf: bytes, documento: ExportDocument
) -> None:
    """RF-OUT-01, RF-OUT-04."""
    assert pdf.startswith(b"%PDF-")
    portada = texto(pdf)
    assert text("exportacion", "titulo") in portada
    assert documento.generated_on in portada
    assert ENGINE_VERSION in portada


def test_la_portada_resume_los_datos_de_origen(pdf: bytes) -> None:
    """RF-OUT-01: de dónde salen las cifras, sin volcar el conjunto entero."""
    portada = texto(pdf)
    assert "Anexo B.1" in portada
    assert text("exportacion", "origen_manual") in portada
    for variable, escala in _origen().variables:
        assert variable in portada
        assert escala in portada
    assert str(len(B1_PUNTAJE)) in portada


def test_la_portada_dice_los_convenios_aplicados(pdf: bytes) -> None:
    """RF-OUT-01, RF-CAL-05: el mismo resumen que muestra la zona E."""
    assert CalcOptions().describe() in texto(pdf)


def test_el_pdf_lleva_las_tablas_de_resultados_con_las_cifras_de_la_pantalla(
    pdf: bytes, documento: ExportDocument
) -> None:
    """RF-OUT-01, RF-OUT-05: valor a valor, lo que muestra la tarjeta."""
    escrito = texto(pdf)
    (tarjeta,) = documento.cards
    for bloque in tarjeta.view.blocks:
        for fila in bloque.measures:
            assert fila.label in escrito, fila.label
            assert fila.value is not None and fila.value in escrito, fila.label
    assert [valor for valor in _mostrado(tarjeta.view) if valor not in escrito] == []


def test_el_pdf_titula_la_primera_columna_y_dice_como_se_cierran_los_intervalos(
    pdf: bytes,
) -> None:
    """RF-FRE-01, RF-FRE-05 y decisión 14: en el PDF, como en la tarjeta, junto a la tabla."""
    nota = text("pantalla", "frecuencias_cierre")
    assert text("pantalla", "frecuencias_intervalo") in textos(pdf)
    total = f"{text('pantalla', 'frecuencias_total')} 24 1.0000"
    assert f"{total} {nota}" in _llano(texto(pdf))
    facultad = _tarjeta(_analisis(("Facultad",), ("tabla_frecuencias",)))
    otro = build_pdf(_documento((facultad,)))
    assert text("pantalla", "frecuencias_categoria") in textos(otro)
    assert nota not in _llano(texto(otro))


def test_las_explicaciones_solo_van_en_el_pdf_si_se_piden(puntaje: Analysis) -> None:
    """RF-EXP-07."""
    primero = puntaje.variables[0].results[0]
    assert isinstance(primero, MeasureComputed)
    sustitucion = _llano(primero.explanation.substitution)
    sin = _llano(texto(build_pdf(_documento((_tarjeta(puntaje),)))))
    con = _llano(texto(build_pdf(_documento((_tarjeta(puntaje),), explicaciones=True))))
    assert sustitucion not in sin
    assert sustitucion in con
    assert text("exportacion", "explicacion_titulo") in con


def test_el_pdf_lleva_cada_grafico_como_imagen(puntaje: Analysis) -> None:
    """RF-OUT-01: los gráficos van dentro del documento, no solo sus datos."""
    vista = _tarjeta_de_graficos(("histograma", "caja"))
    con_imagenes = CardExport(
        view=vista,
        images={("Puntaje", "histograma"): _png(), ("Puntaje", "caja"): _png(tono=64)},
    )
    assert len(vista.figures) == 2
    assert len(imagenes(build_pdf(_documento((con_imagenes,))))) == 2
    assert imagenes(build_pdf(_documento((CardExport(view=vista),)))) == []
    assert imagenes(build_pdf(_documento((_tarjeta(puntaje),)))) == []


def _png_rgba(pixeles: list[tuple[int, int, int, int]], ancho: int) -> bytes:
    imagen = PILImage.new("RGBA", (ancho, len(pixeles) // ancho))
    imagen.putdata(pixeles)
    salida = io.BytesIO()
    imagen.save(salida, format="PNG")
    return salida.getvalue()


def _imagen_en_el_pdf(png: bytes) -> Any:
    vista = _tarjeta_de_graficos(("histograma",))
    tarjeta = CardExport(view=vista, images={("Puntaje", "histograma"): png})
    (imagen,) = imagenes_incrustadas(build_pdf(_documento((tarjeta,))))
    return imagen


def test_el_pdf_incrusta_los_pixeles_del_grafico_sin_perder_ninguno() -> None:
    """RF-OUT-01: la imagen del PDF es la que se dibujó, píxel a píxel."""
    pixeles = [
        (12, 34, 56, 255), (200, 100, 0, 255), (0, 0, 0, 255),
        (255, 255, 255, 255), (1, 2, 3, 255), (90, 180, 45, 255),
    ]  # fmt: skip
    imagen = _imagen_en_el_pdf(_png_rgba(pixeles, ancho=3))
    assert (imagen.ancho, imagen.alto) == (3, 2)
    assert imagen.pixeles == bytes(canal for r, g, b, _ in pixeles for canal in (r, g, b))


def test_una_imagen_opaca_va_comprimida_sin_mascara_ni_codificacion_de_texto() -> None:
    """Los gráficos se dibujan sobre fondo blanco: su canal alfa es opaco y no se incrusta.

    Tampoco van en ASCII85, que agranda el archivo un 25 % sin que lo necesite nadie. Medido
    con un PDF de cinco gráficos de 3000 × 1875 píxeles: la máscara, sus huellas y el ASCII85,
    que reportlab escribe en Python puro, eran 265 de sus 672 ms.
    """
    imagen = _imagen_en_el_pdf(_png_rgba([(10, 20, 30, 255)] * 4, ancho=2))
    assert imagen.filtros == ("FlateDecode",)
    assert not imagen.con_mascara


def test_la_transparencia_de_una_imagen_se_pinta_sobre_el_blanco_del_papel() -> None:
    """Lo que se vería en la página: lo transparente, blanco; lo opaco, tal cual."""
    imagen = _imagen_en_el_pdf(
        _png_rgba([(0, 0, 0, 0), (0, 0, 0, 255), (200, 100, 0, 128)], ancho=3)
    )
    transparente, opaco, medio = (imagen.pixeles[i : i + 3] for i in range(0, 9, 3))
    assert transparente == bytes((255, 255, 255))
    assert opaco == bytes((0, 0, 0))
    esperado = [c * 128 / 255 + 255 * (1 - 128 / 255) for c in (200, 100, 0)]
    assert all(abs(canal - valor) <= 1 for canal, valor in zip(medio, esperado, strict=True))
    assert not imagen.con_mascara


def test_ningun_caracter_del_pdf_se_queda_sin_glifo(pdf: bytes, puntaje: Analysis) -> None:
    """Un carácter que la fuente no sabe dibujar sale como un hueco: no puede haber ninguno."""
    cobertura = {
        nombre: frozenset(chr(c) for c in TTFont(nombre, str(ruta)).face.charToGlyph)
        for nombre, ruta in PDF_FONTS.items()
    }
    con_explicaciones = build_pdf(_documento((_tarjeta(puntaje),), explicaciones=True))
    for documento in (pdf, con_explicaciones):
        assert caracteres_sin_glifo(documento, cobertura) <= {" "}
    assert set(PDF_FONTS) <= fuentes(pdf)


def test_generar_el_pdf_no_lanza_ningun_proceso_externo(
    documento: ExportDocument, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«La generación de PDF no debe requerir ofimática instalada en el servidor»."""

    def prohibido(*argumentos: object, **opciones: object) -> None:
        raise AssertionError("la exportación no puede lanzar un proceso")

    monkeypatch.setattr(subprocess, "run", prohibido)
    monkeypatch.setattr(subprocess, "Popen", prohibido)
    monkeypatch.setattr(subprocess, "check_output", prohibido)
    assert build_pdf(documento).startswith(b"%PDF-")


def test_el_mismo_documento_da_el_mismo_pdf(documento: ExportDocument) -> None:
    """RF-API-04: lo único que cambia entre dos exportaciones es lo que se le diga."""
    assert build_pdf(documento) == build_pdf(documento)


# ─────────────────────────────── el XLSX ───────────────────────────────


def test_el_libro_tiene_las_hojas_que_pide_la_especificacion(libro: Any) -> None:
    """RF-OUT-02: datos, estadísticos, una por tabla de frecuencias y metadatos."""
    hojas = libro.sheetnames
    assert hojas[0] == text("exportacion", "hoja_datos")
    assert text("exportacion", "hoja_estadisticos") in hojas
    assert hojas[-1] == text("exportacion", "hoja_metadatos")
    frecuencias = [h for h in hojas if h.startswith(text("exportacion", "hoja_frecuencias"))]
    assert len(frecuencias) == 1


def test_la_hoja_de_datos_lleva_el_conjunto_de_origen(libro: Any) -> None:
    hoja = libro[text("exportacion", "hoja_datos")]
    filas = list(hoja.iter_rows(values_only=True))
    assert filas[0] == ("Puntaje", "Facultad")
    assert filas[1] == (B1_PUNTAJE[0], B1_FACULTAD[0])
    assert len(filas) == len(B1_PUNTAJE) + 1


def test_la_hoja_de_estadisticos_lleva_lo_que_se_ve_con_sus_recuentos_y_su_convenio(
    libro: Any, documento: ExportDocument
) -> None:
    """RF-OUT-05, Tabla 16 y RF-CAL-05: el valor presentado, los casos válidos y omitidos de su
    variable, que «se muestran siempre junto a cualquier otro resultado», y el convenio aplicado.

    Ya no lleva la columna «Valor exacto»: exportaba cifras sin los decimales configurados, y
    «las cifras exportadas deberán respetar el número de decimales configurado» (RF-OUT-05). Era
    alcance que la ERS no pide (revisión E-28).
    """
    hoja = libro[text("exportacion", "hoja_estadisticos")]
    filas = list(hoja.iter_rows(values_only=True))
    assert filas[0] == (
        text("exportacion", "columna_variable"),
        text("exportacion", "columna_medida"),
        text("exportacion", "columna_valor"),
        text("exportacion", "columna_validos"),
        text("exportacion", "columna_omitidos"),
        text("exportacion", "columna_convenio"),
    )
    (tarjeta,) = documento.cards
    esperadas = [
        (
            bloque.name,
            fila.label,
            fila.value,
            bloque.valid_n,
            bloque.missing_n,
            tarjeta.view.convention,
        )
        for bloque in tarjeta.view.blocks
        for fila in bloque.measures
        if fila.value is not None
    ]
    assert filas[1:] == esperadas
    (media,) = [fila for fila in filas[1:] if fila[1] == measure_info("media").label]
    assert media == (
        "Puntaje",
        measure_info("media").label,
        "74.125",
        24,
        0,
        CalcOptions().describe(),
    )


_POBLACIONAL_TIPO_6 = {"baseVarianza": "poblacional", "tipoCuartil": 6}
_CONVENIO_POBLACIONAL_TIPO_6 = CalcOptions(
    variance_basis=VarianceBasis.POPULATION, quantile_type=QuantileType.TYPE_6
).describe()


def test_cada_analisis_lleva_su_convenio_en_el_libro(puntaje: Analysis) -> None:
    """RF-CAL-05: con análisis de convenios distintos, el libro solo escribía el del primero."""
    otro = _analisis(
        ("Puntaje",),
        ("desv_tipica", "q3", "tabla_frecuencias"),
        opciones=_POBLACIONAL_TIPO_6,
        identificador="6650a1b2c3d4e5f6a7b8ca02",
    )
    assert otro.convention == _CONVENIO_POBLACIONAL_TIPO_6 != puntaje.convention
    documento = _documento((_tarjeta(puntaje), _tarjeta(otro)))
    libro = load_workbook(io.BytesIO(build_xlsx(documento)))

    filas = list(libro[text("exportacion", "hoja_estadisticos")].iter_rows(values_only=True))
    columna = filas[0].index(text("exportacion", "columna_convenio"))
    desviaciones = {
        fila[columna]: fila[2] for fila in filas[1:] if fila[1] == measure_info("desv_tipica").label
    }
    # Tabla 36: 13.245 con la base muestral y 12.966 con la poblacional.
    assert desviaciones == {
        CalcOptions().describe(): "13.245",
        _CONVENIO_POBLACIONAL_TIPO_6: "12.966",
    }

    convenio = text("exportacion", "columna_convenio")
    assert (convenio, puntaje.convention) in _notas(_hoja_de_frecuencias(libro, "Puntaje"), 7)
    hoja = f"{text('exportacion', 'hoja_frecuencias_de', prefijo=text('exportacion', 'hoja_frecuencias'), variable='Puntaje')} (2)"
    assert (convenio, otro.convention) in _notas(list(libro[hoja].iter_rows(values_only=True)), 7)

    metadatos = list(libro[text("exportacion", "hoja_metadatos")].iter_rows(values_only=True))
    aplicados = [
        fila[1] for fila in metadatos if fila[0] == text("exportacion", "convenios_aplicados")
    ]
    assert aplicados == [puntaje.convention, otro.convention]


def test_los_metadatos_llevan_cada_convenio_aplicado_una_vez_y_en_su_orden(
    puntaje: Analysis,
) -> None:
    """RF-CAL-05 y RF-OUT-04: lo que dice de dónde sale el documento dice también con qué convenios."""
    otro = _analisis(("Puntaje",), ("media",), opciones=_POBLACIONAL_TIPO_6)
    documento = _documento((_tarjeta(puntaje), _tarjeta(otro), _tarjeta(puntaje)))
    clave = text("exportacion", "convenios_aplicados")
    assert [valor for nombre, valor in documento.metadata if nombre == clave] == [
        CalcOptions().describe(),
        _CONVENIO_POBLACIONAL_TIPO_6,
    ]
    portada = _llano(texto(build_pdf(documento)))
    assert CalcOptions().describe() in portada and _CONVENIO_POBLACIONAL_TIPO_6 in portada


def _hoja_de_frecuencias(libro: Any, variable: str) -> list[tuple[Any, ...]]:
    nombre = text(
        "exportacion",
        "hoja_frecuencias_de",
        prefijo=text("exportacion", "hoja_frecuencias"),
        variable=variable,
    )
    return list(libro[nombre].iter_rows(values_only=True))


def test_la_hoja_de_frecuencias_reproduce_la_tabla_de_la_pantalla(
    libro: Any, documento: ExportDocument
) -> None:
    """RF-OUT-05: las mismas clases, las mismas frecuencias y los mismos textos.

    La tabla empieza en la primera fila y termina en la del total. Debajo, desde la revisión E-28,
    van la nota del criterio de cierre, los recuentos y el convenio (ver las pruebas siguientes).
    """
    (tarjeta,) = documento.cards
    (tabla,) = tarjeta.view.blocks[0].tables
    filas = _hoja_de_frecuencias(libro, "Puntaje")
    assert filas[0] == (
        text("pantalla", "frecuencias_intervalo"),
        text("pantalla", "frecuencias_marca"),
        *(text("pantalla", f"frecuencias_{columna}") for columna in ("fi", "hi", "fa", "ha")),
    )
    for escrita, mostrada in zip(filas[1 : len(tabla.rows) + 1], tabla.rows, strict=True):
        assert escrita == (
            mostrada.label,
            mostrada.midpoint,
            mostrada.absolute,
            mostrada.relative,
            mostrada.cumulative_absolute,
            mostrada.cumulative_relative,
        )
    total = filas[len(tabla.rows) + 1]
    assert total == (
        text("pantalla", "frecuencias_total"),
        None,
        tabla.total_absolute,
        tabla.total_relative,
        None,
        None,
    )


def test_una_tabla_por_valores_no_lleva_marca_de_clase_en_el_libro() -> None:
    """RF-FRE-01: «marca de clase (solo en intervalos)». La hoja la escribía, vacía, en todas."""
    tarjeta = _tarjeta(_analisis(("Facultad",), ("tabla_frecuencias",)))
    (tabla,) = tarjeta.view.blocks[0].tables
    libro = load_workbook(io.BytesIO(build_xlsx(_documento((tarjeta,)))))
    filas = _hoja_de_frecuencias(libro, "Facultad")
    assert filas[0][:5] == (
        text("pantalla", "frecuencias_categoria"),
        *(text("pantalla", f"frecuencias_{columna}") for columna in ("fi", "hi", "fa", "ha")),
    )
    assert text("pantalla", "frecuencias_marca") not in filas[0]
    for escrita, mostrada in zip(filas[1 : len(tabla.rows) + 1], tabla.rows, strict=True):
        assert escrita[:5] == (
            mostrada.label,
            mostrada.absolute,
            mostrada.relative,
            mostrada.cumulative_absolute,
            mostrada.cumulative_relative,
        )


def _notas(filas: list[tuple[Any, ...]], desde: int) -> list[tuple[Any, ...]]:
    """Lo que hay debajo de la tabla: las filas con algo escrito, sin las celdas vacías del final."""
    notas = []
    for fila in filas[desde:]:
        escritas = tuple(celda for celda in fila if celda is not None)
        if escritas:
            notas.append(escritas)
    return notas


def test_la_hoja_de_una_tabla_por_intervalos_dice_como_se_cierran(libro: Any) -> None:
    """RF-FRE-05 y decisión 14: la nota del criterio de cierre, junto a la tabla, también en el libro."""
    filas = _hoja_de_frecuencias(libro, "Puntaje")
    notas = _notas(filas, 7)  # cabecera, cinco clases y total
    assert notas[0] == (text("pantalla", "frecuencias_cierre"),)
    facultad = _tarjeta(_analisis(("Facultad",), ("tabla_frecuencias",)))
    otro = load_workbook(io.BytesIO(build_xlsx(_documento((facultad,)))))
    escritas = [celda for fila in _hoja_de_frecuencias(otro, "Facultad") for celda in fila]
    assert text("pantalla", "frecuencias_cierre") not in escritas


def test_la_hoja_de_frecuencias_lleva_los_casos_validos_y_omitidos(libro: Any) -> None:
    """Tabla 16: n y n omitido «se muestran siempre junto a cualquier otro resultado»."""
    notas = _notas(_hoja_de_frecuencias(libro, "Puntaje"), 7)
    assert (text("exportacion", "columna_validos"), 24) in notas
    assert (text("exportacion", "columna_omitidos"), 0) in notas


def test_una_tabla_de_facultad_lleva_su_nota_de_redondeo_en_el_libro() -> None:
    """RF-FRE-07: el total se presenta como 1.0000 y la hoja dice por qué, como la tarjeta."""
    tarjeta = _tarjeta(_analisis(("Facultad",), ("tabla_frecuencias",)))
    (tabla,) = tarjeta.view.blocks[0].tables
    assert tabla.rounding_note is not None
    libro = load_workbook(io.BytesIO(build_xlsx(_documento((tarjeta,)))))
    assert (tabla.rounding_note,) in _notas(_hoja_de_frecuencias(libro, "Facultad"), 7)


def test_la_hoja_de_metadatos_dice_de_donde_sale_el_libro(
    libro: Any, documento: ExportDocument
) -> None:
    """RF-OUT-04."""
    hoja = libro[text("exportacion", "hoja_metadatos")]
    escritas = {fila[0]: fila[1] for fila in hoja.iter_rows(values_only=True)}
    for clave, valor in documento.metadata:
        assert escritas[clave] == valor


@pytest.mark.parametrize(
    "peligroso", ["=1+1", "+34", "-SUM(A1)", "@SUM(A1)", '=HYPERLINK("http://x")']
)
def test_un_texto_que_empieza_por_un_signo_no_se_escribe_como_formula(peligroso: str) -> None:
    """RF-IMP-11 (OWASP): ni fórmula, ni texto alterado."""
    filas = tuple((valor, 1.0) for valor in (peligroso,))
    origen = SourceView(
        name="Conjunto",
        origin=text("exportacion", "origen_manual"),
        row_count=1,
        variables=((peligroso, text("pantalla", "escala_nominal")),),
        columns=(peligroso, "Otra"),
        rows=filas,
    )
    libro = load_workbook(io.BytesIO(build_xlsx(_documento(origenes=(origen,)))))
    hoja = libro[text("exportacion", "hoja_datos")]
    for celda in (hoja["A1"], hoja["A2"]):
        assert celda.value == peligroso
        assert celda.data_type == "s"
        assert celda.quotePrefix is True


def test_la_hoja_de_datos_escribe_lo_que_muestra_la_rejilla_con_los_numeros_como_numeros() -> None:
    """RF-OUT-05 y RNF-I18N-02: la rejilla guarda «74,5» tal como se escribió y lo muestra, y lo
    calcula, como 74.5; la hoja lo escribía como el texto «74,5». Ahora cada celda es lo que muestra
    la rejilla: un número de una métrica, como número; lo incompatible, tal como se escribió; y una
    celda en blanco, vacía."""
    origen = SourceView(
        name="Notas",
        origin=text("exportacion", "origen_manual"),
        row_count=4,
        variables=(
            ("Nota", text("pantalla", "escala_metrica")),
            ("Grupo", text("pantalla", "escala_nominal")),
        ),
        columns=("Nota", "Grupo"),
        rows=(("74,5", "A"), ("62", "B"), ("   ", "=1+1"), ("n/d", None)),
        typings=(Typing(scale=Scale.METRIC), Typing(scale=Scale.NOMINAL)),
    )
    libro = load_workbook(io.BytesIO(build_xlsx(_documento(origenes=(origen,)))))
    hoja = libro[text("exportacion", "hoja_datos")]
    assert list(hoja.iter_rows(values_only=True)) == [
        ("Nota", "Grupo"),
        (74.5, "A"),
        (62, "B"),
        (None, "=1+1"),
        ("n/d", None),
    ]
    assert (hoja["A2"].data_type, hoja["A3"].data_type, hoja["A5"].data_type) == ("n", "n", "s")
    assert hoja["B4"].quotePrefix is True


def test_los_numeros_del_conjunto_siguen_siendo_numeros(libro: Any) -> None:
    """Neutralizar los textos no puede convertir el conjunto en un libro de textos."""
    hoja = libro[text("exportacion", "hoja_datos")]
    assert hoja["A2"].data_type == "n"
    assert hoja["B2"].data_type == "s"
    assert hoja["B2"].quotePrefix in (None, False)


def test_el_mismo_documento_da_el_mismo_libro(documento: ExportDocument) -> None:
    assert build_xlsx(documento) == build_xlsx(documento)


# ─────────────────────────────── las imágenes ───────────────────────────────


def test_el_png_declara_dentro_su_procedencia_y_su_convenio(documento: ExportDocument) -> None:
    """RF-OUT-04 y RF-CAL-05: la imagen dice cuándo, con qué motor, de qué análisis y con qué convenio.

    El convenio lleva el signo menos de «n − 1», que no es Latin-1, el único texto que admite un
    bloque ``tEXt``: va en uno ``iTXt``, el de texto UTF-8 del formato PNG. Antes se omitía.
    """
    assert (text("exportacion", "convenios_aplicados"), CalcOptions().describe()) in (
        documento.metadata
    )
    marcado = png_with_text(_png(), documento.metadata)
    assert marcado.startswith(b"\x89PNG\r\n\x1a\n")
    assert textos_png(marcado) == list(documento.metadata)
    assert marcado.count(b"iTXt") == 1
    # Los bloques de la imagen siguen ahí y en su orden.
    assert marcado.index(b"IHDR") < marcado.index(b"tEXt") < marcado.index(b"IDAT")
    assert marcado.index(b"IHDR") < marcado.index(b"iTXt") < marcado.index(b"IDAT")


def test_el_svg_declara_dentro_su_procedencia_y_su_convenio(documento: ExportDocument) -> None:
    marcado = svg_with_metadata(
        b'<svg xmlns="http://www.w3.org/2000/svg"><g/></svg>', documento.metadata
    )
    escrito = marcado.decode("utf-8")
    assert escrito.startswith("<svg")
    assert metadatos_svg(marcado) == list(documento.metadata)
    assert escrito.rstrip().endswith("</svg>")


def _exportadas_con_chromium(documento: ExportDocument, *formatos: ExportFormat) -> list[bytes]:
    """El documento exportado con el dibujante de la aplicación: Chromium, manejado por Kaleido."""

    async def exportar() -> list[bytes]:
        dibujante = ChartRenderer()
        peticion = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(chart_renderer=dibujante))
        )
        try:
            return [
                bytes((await exports_api.export_response(peticion, formato, documento)).body)  # type: ignore[arg-type]
                for formato in formatos
            ]
        finally:
            await dibujante.close()

    return asyncio.run(exportar())


def test_la_imagen_real_de_un_grafico_dice_cuando_con_que_motor_de_que_grafico_y_con_que_convenio() -> (
    None
):
    """RF-OUT-04, RF-CAL-05 y decisión 11, en las imágenes que dibuja Chromium: la fecha y la hora,
    la versión del motor, el identificador del gráfico, el convenio y el de la exportación."""
    tarjeta = _tarjeta_de_graficos(("histograma",))
    (figura,) = tarjeta.figures
    assert figura.identifier is not None
    documento = _documento((CardExport(view=tarjeta),))
    esperados = [
        (text("exportacion", "metadato_generado"), "15/09/2026 19:30 UTC"),
        (text("exportacion", "metadato_motor"), ENGINE_VERSION),
        (text("exportacion", "metadato_analisis"), figura.identifier),
        (text("exportacion", "convenios_aplicados"), CalcOptions().describe()),
        (text("exportacion", "metadato_identificador"), documento.identifier),
    ]
    png, svg = _exportadas_con_chromium(documento, ExportFormat.PNG, ExportFormat.SVG)
    assert struct.unpack(">II", png[16:24]) == (3000, 1875)
    assert textos_png(png) == esperados
    assert metadatos_svg(svg) == esperados


def test_un_documento_solo_con_graficos_lleva_el_identificador_de_cada_uno() -> None:
    """RF-OUT-04 y decisión 11: un PDF o un XLSX solo con gráficos salía sin identificador."""
    tarjeta = _tarjeta_de_graficos(("histograma", "caja"))
    identificadores = [figura.identifier for figura in tarjeta.figures]
    assert all(re.fullmatch(r"[0-9a-f]{24}", i or "") for i in identificadores)
    assert len(set(identificadores)) == 2
    documento = _documento((CardExport(view=tarjeta),))
    fila = (text("exportacion", "metadato_analisis"), ", ".join(map(str, identificadores)))
    assert fila in documento.metadata
    portada = _llano(texto(build_pdf(documento)))
    assert all(str(identificador) in portada for identificador in identificadores)
    libro = load_workbook(io.BytesIO(build_xlsx(documento)))
    assert fila in list(libro[text("exportacion", "hoja_metadatos")].iter_rows(values_only=True))
    # Un gráfico que no se ha generado no tiene nada que identificar.
    sin_generar = _tarjeta_de_graficos(("histograma",), variables=("Facultad",))
    (figura,) = sin_generar.figures
    assert (figura.error is not None, figura.identifier) == (True, None)
    nombres = [nombre for nombre, _ in _documento((CardExport(view=sin_generar),)).metadata]
    assert text("exportacion", "metadato_analisis") not in nombres


def test_el_identificador_de_la_exportacion_cambia_con_el_de_sus_graficos() -> None:
    """RF-API-04: otra versión de los datos es otra exportación, aunque dibuje lo mismo."""
    receta = Recipe(number=1, module="graficos", variables=("Puntaje",), measures=(), charts=("histograma",))  # fmt: skip
    tarjetas = [
        build_chart_card(
            receta,
            TIPIFICADAS,
            dataset_id=CONJUNTO,
            dataset_modified_at=momento,
            conventions=Conventions(options=CalculationOptions()),
            labels={},
            convention=CalcOptions().describe(),
        )
        for momento in (MODIFICADO, MODIFICADO.replace(minute=1))
    ]
    uno, otro = (_documento((CardExport(view=tarjeta),)) for tarjeta in tarjetas)
    assert tarjetas[0].recipe.fingerprint == tarjetas[1].recipe.fingerprint
    assert uno.identifier != otro.identifier


def test_una_figura_sin_svg_reconocible_no_se_toca() -> None:
    assert svg_with_metadata(b"", (("a", "b"),)) == b""


# ─────────────────────────────── el portapapeles ───────────────────────────────


def test_copiar_una_tabla_ofrece_texto_y_tabla(raiz_repositorio: Path) -> None:
    """RF-OUT-06: pegable en una hoja de cálculo (tabuladores) y en un procesador (tabla)."""
    codigo = (raiz_repositorio / "app" / "static" / "js" / "portapapeles.js").read_text(
        encoding="utf-8"
    )
    assert "text/plain" in codigo and "text/html" in codigo
    assert "\\t" in codigo
    assert "navigator.clipboard" in codigo
    assert "instanceof Element" in codigo
    # Nada se calcula en el navegador: solo se lee lo que ya está en la tabla.
    assert not re.search(r"\b(parseFloat|Number|Math\.)", codigo)


# ─────────────────────────────── las tarjetas de gráficos ───────────────────────────────


def _tarjeta_de_graficos(
    graficos: tuple[str, ...] = ("histograma",),
    ajustes: tuple[FigureSettings, ...] = (),
    *,
    variables: tuple[str, ...] = ("Puntaje",),
) -> CardView:
    receta = Recipe(
        number=1,
        module="graficos",
        variables=variables,
        measures=(),
        charts=graficos,
        figures=ajustes,
    )
    return build_chart_card(
        receta,
        TIPIFICADAS,
        dataset_id=CONJUNTO,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(options=CalculationOptions()),
        labels={},
        convention=CalcOptions().describe(),
    )


def test_una_tarjeta_de_graficos_se_exporta_con_su_tabla_de_datos() -> None:
    """La tarjeta de gráficos no tiene análisis registrado: lo suyo son sus figuras (E-21)."""
    tarjeta = _tarjeta_de_graficos()
    (figura,) = tarjeta.figures
    documento = _documento((CardExport(view=tarjeta),))
    escrito = _llano(texto(build_pdf(documento)))
    assert figura.error is None
    assert figura.title in escrito
    assert figura.table is not None
    for fila in figura.table.rows:
        assert fila.label in escrito


def test_las_lineas_por_filas_se_exportan_con_la_tabla_de_sus_puntos() -> None:
    """RNF-ACC-05 y RF-OUT-05: el documento lleva la misma tabla que la pantalla, fila a fila."""
    receta = Recipe(
        number=1,
        module="graficos",
        variables=("Puntaje",),
        measures=(),
        charts=("lineas",),
        line_order="indice_fila",
    )
    tarjeta = build_chart_card(
        receta,
        TIPIFICADAS,
        dataset_id=CONJUNTO,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(options=CalculationOptions()),
        labels={},
        convention=CalcOptions().describe(),
    )
    (figura,) = tarjeta.figures
    assert figura.series is not None and len(figura.series.rows) == len(B1_PUNTAJE)
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),)))))
    cabecera = f"{figura.series.x_heading} {figura.series.y_heading}"
    filas = " ".join(f"{caso} {valor}" for caso, valor in figura.series.rows)
    assert f"{figura.series.label} {cabecera} {filas}" in escrito


def test_con_mas_de_1000_puntos_el_documento_no_lista_los_puntos_y_dice_donde_estan() -> None:
    """RNF-ACC-05 y RNF-REN-01. El PDF, que es para imprimir, solo lleva la tabla de los puntos si
    está entera. Con más de 1000, la pantalla lista los 1000 primeros; en el documento serían 26
    páginas y 0,19 s más de escritura (medido con 10 000 puntos) en la operación más justa de la
    Tabla 21, el PDF, con 2273 ms de p95 para 3000. En su lugar dice cuántos son y dónde están."""
    variables = {"Serie": type_variable("Serie", [float(i % 97) + 0.5 for i in range(1500)])}
    receta = Recipe(
        number=1,
        module="graficos",
        variables=("Serie",),
        measures=(),
        charts=("lineas",),
        line_order="indice_fila",
    )
    tarjeta = build_chart_card(
        receta,
        variables,
        dataset_id=CONJUNTO,
        dataset_modified_at=MODIFICADO,
        conventions=Conventions(options=CalculationOptions()),
        labels={},
        convention=CalcOptions().describe(),
    )
    (figura,) = tarjeta.figures
    assert figura.series is not None and len(figura.series.rows) == 1000
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=tarjeta),)))))
    assert f"{figura.series.x_heading} {figura.series.y_heading}" not in escrito
    assert "1 0.5 2 1.5 3 2.5" not in escrito
    assert text("exportacion", "puntos_sin_tabla", total=1500, maximo=1000) in escrito


def test_los_ajustes_de_una_figura_viajan_a_la_exportacion() -> None:
    """RF-OUT-05: si la pantalla muestra un título propio, el documento lleva ese."""
    ajustes = FigureSettings(variable="Puntaje", chart="histograma", title="Mi histograma")
    tarjeta = _tarjeta_de_graficos(("histograma",), (ajustes,))
    documento = _documento((CardExport(view=tarjeta),))
    assert "Mi histograma" in _llano(texto(build_pdf(documento)))


# ─────────────────────────────── lo que no sale como se esperaba ───────────────────────────────


def test_un_grafico_que_no_se_ha_podido_dibujar_dice_por_que_en_el_documento() -> None:
    """RF-GRA-02 en el documento: la figura no está, pero su motivo sí (CU-06 E1)."""
    tarjeta = _tarjeta_de_graficos(("histograma",))
    (figura,) = tarjeta.figures
    fallida = dataclasses.replace(
        figura, specification=None, table=None, explanation=None, error="La escala no lo admite."
    )
    vista = dataclasses.replace(tarjeta, figures=(fallida,))
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=vista),)))))
    assert "La escala no lo admite." in escrito


def test_una_tarjeta_sin_datos_o_fallida_lo_dice_en_el_documento() -> None:
    """RNF-FIA-03: lo que no se ha podido calcular no desaparece en silencio."""
    vacia = build_card(
        Recipe(number=1, module="descriptivos", variables=("Puntaje",), measures=("media",)),
        None,
        labels={},
        convention=CalcOptions().describe(),
        without_data=True,
        failure="No se ha podido calcular.",
    )
    escrito = _llano(texto(build_pdf(_documento((CardExport(view=vacia),)))))
    assert "No se ha podido calcular." in escrito
    assert text("pantalla", "tarjeta_sin_datos") in escrito


def test_una_exportacion_sin_nada_lo_dice(documento: ExportDocument) -> None:
    vacio = dataclasses.replace(documento, cards=(), sources=())
    assert text("exportacion", "sin_resultados") in _llano(texto(build_pdf(vacio)))


def test_una_medida_no_calculable_no_da_fila_de_estadistico_pero_sale_en_el_pdf() -> None:
    """RF-CAL-12: la fila dice por qué, y la hoja de estadísticos solo lleva valores."""
    analisis = _analisis(("Facultad",), ("media", "moda"))
    tarjeta = _tarjeta(analisis)
    (fila,) = [f for f in tarjeta.view.blocks[0].measures if f.value is None]
    assert fila.reason is not None
    libro = load_workbook(io.BytesIO(build_xlsx(_documento((tarjeta,)))))
    hoja = libro[text("exportacion", "hoja_estadisticos")]
    medidas = [f[1] for f in hoja.iter_rows(values_only=True)][1:]
    assert fila.label not in medidas
    assert fila.reason in _llano(texto(build_pdf(_documento((tarjeta,)))))


# ─────────────────────────────── el muestreo ───────────────────────────────


def _muestra(peticion: dict[str, Any]) -> SamplingView:
    return sampling_view(sampling_result(SampleSizeRequest.model_validate(peticion)), decimals=3)


def test_el_margen_de_error_se_exporta_con_su_caso_y_su_tamano() -> None:
    """Caso M-5 de la Tabla 19."""
    vista = _muestra(
        {
            "calculo": "margen_error",
            "parametro": "proporcion",
            "nivelConfianza": 0.95,
            "tamanoMuestra": 384,
        }
    )
    filas = dict(vista.rows)
    assert vista.title == text("exportacion", "muestra_titulo_margen", caso="M-5")
    assert filas[text("exportacion", "muestra_tamano")] == "384"
    assert filas[text("exportacion", "muestra_parametro")] == text("exportacion", "muestra_proporcion")  # fmt: skip


def test_el_muestreo_tiene_su_hoja_y_su_explicacion(puntaje: Analysis) -> None:
    """CU-07 en el libro y en el PDF."""
    vista = _muestra(
        {
            "calculo": "tamano_muestra",
            "parametro": "proporcion",
            "nivelConfianza": 0.95,
            "margenError": 0.05,
        }
    )
    documento = dataclasses.replace(
        _documento((_tarjeta(puntaje),), explicaciones=True), samplings=(vista,)
    )
    libro = load_workbook(io.BytesIO(build_xlsx(documento)))
    assert vista.title in libro.sheetnames
    escritas = [fila[:2] for fila in libro[vista.title].iter_rows(values_only=True)]
    assert escritas[1:] == list(vista.rows)
    escrito = _llano(texto(build_pdf(documento)))
    assert vista.title in escrito
    assert _llano(vista.explanation.substitution) in escrito


# ─────────────────────────────── la memoria de un PDF (RNF-REN-04) ───────────────────────────────


class _Dibujante:
    """El dibujante de la aplicación, sin navegador: apunta lo que se le pide."""

    def __init__(self) -> None:
        self.pedidas: list[tuple[RenderPriority, int]] = []
        self.escalas: list[float] = []

    def new_document(self) -> int:
        return 7

    async def render(
        self,
        especificacion: Any,
        formato: Any,
        *,
        priority: RenderPriority,
        document: int,
        scale: float,
    ) -> bytes:
        self.pedidas.append((priority, document))
        self.escalas.append(scale)
        return _png(10 * len(self.pedidas))


def test_un_pdf_reserva_la_memoria_de_preparar_sus_imagenes_despues_de_dibujar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cada imagen se descomprime para incrustarla, de una en una: sube la memoria lo mismo con uno
    que con cinco gráficos, y eso es lo que se reserva, una vez (RNF-REN-04).

    No antes de dibujar. Medido con 20 usuarios en sesión: los PDF que reservaban antes esperaban
    turno del navegador con su memoria tomada, y la pantalla y los análisis de 100 000 filas
    esperaban esa memoria hasta 50 s."""
    sucesos: list[str] = []

    async def espia(cantidad: int) -> None:
        sucesos.append(f"reserva {cantidad}")

    class Dibujante(_Dibujante):
        async def render(self, *args: Any, **kwargs: Any) -> bytes:
            sucesos.append("dibujo")
            return await super().render(*args, **kwargs)

    monkeypatch.setattr(exports_api, "reserve_memory", espia)
    tarjeta = _tarjeta_de_graficos(("histograma", "caja"))
    assert all(figura.specification is not None for figura in tarjeta.figures)
    documento = _documento((CardExport(view=tarjeta),))
    peticion = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chart_renderer=Dibujante()))
    )
    respuesta = asyncio.run(exports_api.export_response(peticion, ExportFormat.PDF, documento))  # type: ignore[arg-type]
    assert bytes(respuesta.body).startswith(b"%PDF-")
    assert sucesos[0] == "dibujo"
    assert sucesos.count("dibujo") == 2
    assert sucesos.count(f"reserva {PDF_PICTURE_BYTES}") == 1


def test_un_pdf_pide_sus_imagenes_como_un_documento() -> None:
    """La primera empieza el documento; las demás siguen uno ya empezado y pasan delante de los
    que empiezan, por orden de comienzo (:class:`RenderPriority`)."""
    dibujante = _Dibujante()
    tarjeta = _tarjeta_de_graficos(("histograma", "caja", "lineas"))
    documento = _documento((CardExport(view=tarjeta),))
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(chart_renderer=dibujante)))
    asyncio.run(exports_api.export_response(peticion, ExportFormat.PDF, documento))  # type: ignore[arg-type]
    dibujadas = sum(figura.specification is not None for figura in tarjeta.figures)
    assert dibujante.pedidas == [
        (RenderPriority.DOCUMENT_START, 7),
        *[(RenderPriority.DOCUMENT_NEXT, 7)] * (dibujadas - 1),
    ]


def test_los_graficos_del_pdf_se_dibujan_a_300_ppp_del_ancho_al_que_se_imprimen() -> None:
    """Decisión del usuario tras medir con 20 usuarios en sesión: a lo ancho de la página, 174 mm,
    300 ppp son 2055 píxeles, y no los 3000 del PNG suelto, que mide 10 pulgadas. Impresos se ven
    igual, y dibujarlos y prepararlos cuesta un 25 % menos por PDF."""
    dibujante = _Dibujante()
    tarjeta = _tarjeta_de_graficos(("histograma", "caja"))
    documento = _documento((CardExport(view=tarjeta),))
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(chart_renderer=dibujante)))
    asyncio.run(exports_api.export_response(peticion, ExportFormat.PDF, documento))  # type: ignore[arg-type]
    assert PDF_PICTURE_WIDTH == 2055
    assert dibujante.escalas == [PDF_PICTURE_WIDTH / IMAGE_WIDTH] * 2


def test_cada_imagen_del_pdf_se_prepara_mientras_se_dibuja_la_siguiente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Medido con 20 usuarios en sesión: descomprimir, pintar sobre blanco y volver a comprimir las
    cinco imágenes al final alargaba el PDF 1,6 s en el p90. Cada una se prepara en cuanto se
    dibuja, en un hilo, mientras el navegador dibuja la siguiente; y el PDF lleva sus píxeles."""
    preparadas: list[bytes] = []
    original = prepare_picture

    def espia(png: bytes) -> Any:
        preparadas.append(png)
        return original(png)

    class Dibujante(_Dibujante):
        async def render(self, *args: Any, **kwargs: Any) -> bytes:
            anteriores = len(self.pedidas)
            async with asyncio.timeout(2):
                while len(preparadas) < anteriores:  # la anterior ya se está preparando
                    await asyncio.sleep(0.005)
            return await super().render(*args, **kwargs)

    monkeypatch.setattr(exports_api, "prepare_picture", espia)
    tarjeta = _tarjeta_de_graficos(("histograma", "caja", "lineas"))
    dibujadas = sum(figura.specification is not None for figura in tarjeta.figures)
    documento = _documento((CardExport(view=tarjeta),))
    peticion = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chart_renderer=Dibujante()))
    )
    respuesta = asyncio.run(exports_api.export_response(peticion, ExportFormat.PDF, documento))  # type: ignore[arg-type]
    assert len(preparadas) == dibujadas
    tonos = sorted({imagen.pixeles[0] for imagen in imagenes_incrustadas(bytes(respuesta.body))})
    assert tonos == [10 * (i + 1) for i in range(dibujadas)]


def test_un_pdf_sin_imagenes_no_reserva_memoria_de_imagenes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reservas: list[int] = []

    async def espia(cantidad: int) -> None:
        reservas.append(cantidad)

    monkeypatch.setattr(exports_api, "reserve_memory", espia)
    documento = _documento((_tarjeta(_analisis(("Puntaje",), ("media",))),))
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(chart_renderer=None)))
    asyncio.run(exports_api.export_response(peticion, ExportFormat.PDF, documento))  # type: ignore[arg-type]
    assert reservas == []


def test_una_hoja_de_calculo_no_reserva_memoria_de_imagenes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reservas: list[int] = []

    async def espia(cantidad: int) -> None:
        reservas.append(cantidad)

    monkeypatch.setattr(exports_api, "reserve_memory", espia)
    documento = _documento((_tarjeta(_analisis(("Puntaje",), ("media",))),))
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(chart_renderer=None)))
    asyncio.run(exports_api.export_response(peticion, ExportFormat.XLSX, documento))  # type: ignore[arg-type]
    assert reservas == []


def test_el_informe_agrupa_los_resultados_por_tipo_de_calculo() -> None:
    """Petición del cliente (bitácora del 23-sep-2026): que el informe exportado incluya los
    resultados según el tipo de análisis.

    Antes salía una sección por tarjeta en el orden en que se calcularon, así que un Descriptivo,
    unos Gráficos y otro Descriptivo aparecían intercalados. Ahora cada tipo tiene su apartado, en
    el orden de la barra de módulos, y la portada lleva su índice.
    """
    primera = _tarjeta(_analisis(("Puntaje",), MEDIDAS))
    graficos = CardExport(view=_tarjeta_de_graficos(("histograma",)))
    tercera = _tarjeta(_analisis(("Puntaje",), ("media",)))
    pdf = build_pdf(_documento((primera, graficos, tercera)))
    escrito = texto(pdf)

    # El índice de la portada dice qué trae, en el orden de la barra de módulos.
    indice = escrito.index(text("exportacion", "indice_titulo"))
    entrada_descriptivo = text(
        "exportacion",
        "indice_entrada_varios",
        tipo=text("pantalla", "modulo_descriptivos"),
        cuantos=2,
    )
    entrada_graficos = text(
        "exportacion", "indice_entrada_uno", tipo=text("pantalla", "modulo_graficos")
    )
    assert indice < escrito.index(entrada_descriptivo) < escrito.index(entrada_graficos)

    # Y las dos tarjetas de Descriptivo salen juntas, antes de la de Gráficos, aunque en el lienzo
    # se hubiera calculado la de Gráficos entre ellas.
    assert primera.view.title == tercera.view.title, "las dos son del mismo tipo y variable"
    titulos = [i for i in range(len(escrito)) if escrito.startswith(primera.view.title, i)]
    assert len(titulos) == 2, titulos
    assert max(titulos) < escrito.index(graficos.view.title)
