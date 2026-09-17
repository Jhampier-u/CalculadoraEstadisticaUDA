"""Exportación sobre MongoDB: la prueba de interfaz del E-23 (RF-OUT-01 a RF-OUT-07, RF-IMP-11).

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX: carga el Anexo B.1,
pide tarjetas en la zona D y, con lo que tiene pintado, aprieta los botones de la barra de
exportación de la zona G. Lo que vuelve es el archivo, y se abre para comprobar lo que lleva.

El criterio de cierre está aquí:

- **ninguna cifra difiere de la mostrada en pantalla** (RF-OUT-05). La comparación es valor a
  valor: se leen todos los números y textos de las tarjetas del lienzo y se exige que estén,
  todos, en el PDF y en el libro;
- **el PDF, el XLSX y las imágenes se generan en menos de 5 segundos** para diez resultados y
  cinco gráficos (RF-OUT-07), medidos en el servidor como pide el apartado 4.4 de la ERS.

Los valores de referencia se transcriben de la ERS, sin importarlos de la aplicación.

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from test_rutas_lienzo import PRIORIDAD_A, Pantalla, _numero
from test_rutas_lienzo import navegador as navegador

from app.repositories.datasets import DatasetRepository, StoredDataset
from app.resources import text
from arbol_html import Nodo, analizar, por_id
from core.catalog import measure_info
from core.models import CalcOptions, QuantileType, VarianceBasis
from core.version import ENGINE_VERSION
from imagen_texto import metadatos_svg, textos_png
from pdf_texto import imagenes, texto, textos

pytestmark = pytest.mark.integration

PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Tabla 38: los cinco intervalos del histograma de Puntaje.
TABLA_38_CLASES = ["[30, 45)", "[45, 60)", "[60, 75)", "[75, 90)", "[90, 105]"]


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _e(clave: str, **valores: object) -> str:
    return text("exportacion", clave, **valores)


def _llano(escrito: str) -> str:
    """El texto de un PDF con los espacios normalizados: los párrafos llegan partidos."""
    return re.sub(r"\s+", " ", escrito)


class Exportacion:
    """La barra de exportación de la zona G, tal como la usa el navegador."""

    def __init__(self, pantalla: Pantalla) -> None:
        self.pantalla = pantalla

    def _formulario(self) -> Nodo:
        return por_id(self.pantalla.recargar(), "zona-exportacion")

    def _datos(self, **extra: str) -> dict[str, Any]:
        return {**self.pantalla.vigente, "receta": self.pantalla.recetas(), **extra}

    def pedir(self, formato: str, **extra: str) -> Any:
        return self.pantalla.cliente.post(
            f"/fragmentos/tarjetas/exportar/{formato}", data=self._datos(**extra)
        )

    def botones(self) -> list[Nodo]:
        return self._formulario().buscar(lambda n: n.etiqueta == "button")


@pytest.fixture
def pantalla(navegador: TestClient) -> Pantalla:
    pantalla = Pantalla(navegador)
    pantalla.cargar_ejemplo("anexo_b1")
    return pantalla


@pytest.fixture
def exportacion(pantalla: Pantalla) -> Exportacion:
    return Exportacion(pantalla)


_ADVERTENCIA = "medidas__advertencia"


def _es_advertencia(nodo: Nodo) -> bool:
    return _ADVERTENCIA in str(nodo.get("class") or "").split()


def _sin_advertencias(nodo: Nodo) -> str:
    """El texto de una celda sin las advertencias que la tarjeta pinta junto a la cifra."""
    partes = [
        hijo if isinstance(hijo, str) else _sin_advertencias(hijo)
        for hijo in nodo.hijos
        if isinstance(hijo, str) or not _es_advertencia(hijo)
    ]
    return re.sub(r"\s+", " ", " ".join(partes)).strip()


def _valores_en_pantalla(tarjetas: Sequence[Nodo]) -> list[str]:
    """Lo que las tarjetas muestran como dato: el nombre de cada fila y su valor.

    No son datos ni las cabeceras de columna, que llevan la abreviatura y, para los lectores de
    pantalla, su nombre largo en el mismo hueco, ni las celdas que solo contienen un control,
    como el acceso a la explicación. Las advertencias de una medida (RF-CAL-10), que la tarjeta
    pinta en la celda de su valor, se leen aparte: :func:`_advertencias_en_pantalla`.
    """
    valores: list[str] = []
    for tarjeta in tarjetas:
        for tabla in tarjeta.buscar(lambda n: n.etiqueta == "table"):
            celdas = tabla.buscar(
                lambda n: n.etiqueta == "td" or (n.etiqueta == "th" and n.get("scope") == "row")
            )
            valores += [
                _sin_advertencias(celda)
                for celda in celdas
                if not celda.buscar(lambda n: n.etiqueta == "button")
            ]
    return [valor for valor in valores if valor]


def _advertencias_en_pantalla(tarjetas: Sequence[Nodo]) -> list[str]:
    """Las advertencias de las medidas, cada una como la lee una persona."""
    return [aviso.texto() for tarjeta in tarjetas for aviso in tarjeta.buscar(_es_advertencia)]


# ─────────────────────────────── criterio de cierre ───────────────────────────────


def test_criterio_de_cierre_ninguna_cifra_difiere_de_la_mostrada_en_pantalla(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-05, valor a valor: lo que está en la tarjeta está en el PDF y en el libro."""
    pantalla.calcular("descriptivos", ["Puntaje"], list(PRIORIDAD_A))
    pantalla.calcular("frecuencias", ["Puntaje", "Facultad"], ["tabla_frecuencias"])

    mostrados = _valores_en_pantalla(pantalla.tarjetas)
    assert len(mostrados) > 40
    # RF-CAL-10: el 32 del Anexo B.1 es atípico, y las medidas sensibles a los extremos lo dicen.
    avisos = _advertencias_en_pantalla(pantalla.tarjetas)
    assert avisos

    respuesta = exportacion.pedir("pdf")
    assert respuesta.status_code == 200, respuesta.text
    escrito = _llano(texto(respuesta.content))
    assert [valor for valor in mostrados if valor not in escrito] == []
    # El PDF escribe cada advertencia en la celda de su valor, detrás de la cifra. La hoja de
    # estadísticos del libro no las lleva: solo la cifra, con sus recuentos y su convenio.
    assert [aviso for aviso in avisos if aviso not in escrito] == []

    respuesta = exportacion.pedir("xlsx")
    assert respuesta.status_code == 200, respuesta.text
    libro = load_workbook(io.BytesIO(respuesta.content))
    escritas = {
        str(celda)
        for hoja in libro.worksheets
        for fila in hoja.iter_rows(values_only=True)
        for celda in fila
        if celda is not None
    }
    faltan = [valor for valor in mostrados if valor not in escritas]
    assert faltan == [], faltan


def test_criterio_de_cierre_diez_resultados_y_cinco_graficos_en_menos_de_cinco_segundos(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-07, medido en el servidor como indica el apartado 4.4 de la ERS.

    El navegador que dibuja las imágenes se abre con la primera, como en la aplicación: se
    calienta antes de medir, porque lo que se mide es la generación, no el arranque de Chrome.
    """
    pantalla.calcular("descriptivos", ["Puntaje"], list(PRIORIDAD_A))
    pantalla.calcular(
        "graficos",
        ["Puntaje"],
        graficos=["histograma", "barras", "pastel", "lineas", "caja"],
        agrupar=True,
        orden="indice_fila",
    )
    figuras = [
        figura
        for tarjeta in pantalla.tarjetas
        for figura in tarjeta.buscar(lambda n: n.get("data-figura") is not None)
    ]
    assert len(figuras) == 5, pantalla.estado

    exportacion.pedir("pdf")  # calienta el navegador de las imágenes

    for formato, tipo in (("pdf", PDF), ("xlsx", XLSX)):
        inicio = time.perf_counter()
        respuesta = exportacion.pedir(formato)
        tardanza = time.perf_counter() - inicio
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.headers["content-type"].startswith(tipo)
        assert tardanza < 5, (formato, tardanza)


# ─────────────────────────────── la barra de exportación (zona G) ───────────────────────────────


def test_la_barra_de_exportacion_solo_se_ve_con_alguna_tarjeta(pantalla: Pantalla) -> None:
    """Tabla 13, zona G: «aparece al existir al menos un resultado»."""
    hoja = pantalla.cliente.get("/static/css/estilos.css").text
    (oculta,) = re.findall(r"(?m)^\.exportacion\s*\{([^}]*)\}", hoja)
    assert re.search(r"display\s*:\s*none", oculta)
    assert re.search(r"#zona-resultados:has\(#tarjetas > \.tarjeta\)\s*\.exportacion", hoja)


def test_la_exportacion_lleva_las_recetas_y_el_convenio_sin_copiarlos(pantalla: Pantalla) -> None:
    """Los campos viven en las tarjetas y en la zona E, y se asocian al formulario de la zona G."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    raiz = pantalla.recargar()
    formulario = por_id(raiz, "zona-exportacion")
    assert formulario.get("method") == "post"
    assert formulario.get("target") == "_blank"
    for campo in por_id(raiz, "convenio-vigente").buscar(lambda n: n.etiqueta == "input"):
        assert campo.get("form") == "zona-exportacion"
    (receta,) = pantalla.tarjetas[0].buscar(lambda n: n.get("name") == "receta")
    assert receta.get("form") == "zona-exportacion"


def test_cada_tarjeta_se_exporta_sola(pantalla: Pantalla, exportacion: Exportacion) -> None:
    """Tabla 13, zona G: «el contenido completo del lienzo o la tarjeta seleccionada»."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.calcular("descriptivos", ["Facultad"], ["moda"])
    (_, puntaje) = pantalla.tarjetas
    respuesta = exportacion.pedir("pdf", tarjeta=str(_numero(puntaje)))
    assert respuesta.status_code == 200, respuesta.text
    escrito = _llano(texto(respuesta.content))
    titulos = (
        _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje"),
        _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Facultad"),
    )
    # La portada resume el conjunto entero (RF-OUT-01); las tarjetas, solo la elegida.
    assert titulos[0] in escrito
    assert titulos[1] not in escrito
    entero = _llano(texto(exportacion.pedir("pdf").content))
    assert titulos[0] in entero and titulos[1] in entero


def test_cada_grafico_se_exporta_en_png_y_en_svg(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-03: cada gráfico, individualmente, en las dos representaciones."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    figura = json.dumps({"tarjeta": 1, "variable": "Puntaje", "tipo": "histograma"})
    png = exportacion.pedir("png", figura=figura)
    assert png.status_code == 200, png.text
    assert png.headers["content-type"].startswith("image/png")
    assert png.content.startswith(b"\x89PNG\r\n\x1a\n")
    svg = exportacion.pedir("svg", figura=figura)
    assert svg.status_code == 200, svg.text
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert svg.content.lstrip().startswith(b"<svg")
    # RF-OUT-04: la imagen dice dentro cuándo y con qué motor se generó.
    assert ENGINE_VERSION.encode("ascii") in png.content
    assert ENGINE_VERSION in svg.content.decode("utf-8")


def test_el_archivo_se_descarga_con_su_nombre(pantalla: Pantalla, exportacion: Exportacion) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    respuesta = exportacion.pedir("pdf")
    disposicion = respuesta.headers["content-disposition"]
    assert disposicion.startswith("attachment; ")
    (nombre,) = re.findall(r'filename="([^"]+)"', disposicion)
    assert nombre.endswith(".pdf") and nombre.isascii()


def test_exportar_sin_tarjetas_no_se_lleva_por_delante_el_lienzo(exportacion: Exportacion) -> None:
    """La barra envía a otra pestaña: un fallo se explica allí y la pantalla sigue intacta."""
    respuesta = exportacion.pedir("pdf")
    assert respuesta.status_code == 409
    assert _t("exportacion_sin_tarjetas") in respuesta.text
    assert _t("exportacion_no_generada") in respuesta.text


def test_la_pagina_de_una_exportacion_fallida_senala_su_mensaje(exportacion: Exportacion) -> None:
    """RF-IUS-05. Con guiones, exportacion.js pide el documento sin salir de la pantalla y, si no se
    ha podido generar, el aviso de la pantalla dice lo mismo que diría la pestaña nueva: el mensaje
    que esta página señala."""
    respuesta = exportacion.pedir("pdf")
    assert respuesta.status_code == 409
    (mensaje,) = analizar(respuesta.text).buscar(
        lambda n: "data-mensaje-exportacion" in n.atributos
    )
    assert mensaje.texto() == _t("exportacion_sin_tarjetas")


def test_la_exportacion_pedida_con_fetch_desde_la_pantalla_se_atiende_igual(
    pantalla: Pantalla,
) -> None:
    """RF-IUS-05. exportacion.js la pide con fetch: el navegador la marca como de la propia página,
    pero no como una navegación. Se atiende igual, con el archivo y su nombre, que es lo que descarga."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    respuesta = pantalla.cliente.post(
        "/fragmentos/tarjetas/exportar/pdf",
        data={**pantalla.vigente, "receta": pantalla.recetas()},
        headers={
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"].startswith(PDF)
    assert re.fullmatch(
        r'attachment; filename="[\w.-]+\.pdf"', respuesta.headers["content-disposition"]
    )


# ─────────────────────────────── lo que lleva cada formato ───────────────────────────────


def test_el_pdf_lleva_portada_datos_de_origen_convenios_tablas_y_graficos(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-01 de principio a fin, sobre el conjunto de la sesión."""
    pantalla.calcular("frecuencias", ["Puntaje"], ["tabla_frecuencias"])
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    respuesta = exportacion.pedir("pdf")
    assert respuesta.status_code == 200, respuesta.text
    escrito = _llano(texto(respuesta.content))
    assert _e("titulo") in escrito
    assert _e("datos_de_origen") in escrito
    assert _e("convenios_aplicados") in escrito
    assert ENGINE_VERSION in escrito
    for clase in TABLA_38_CLASES:
        assert clase in escrito
    # A 300 ppp del ancho al que se imprime, 174 mm: 2055 × 1284 píxeles (decisión del usuario).
    assert imagenes(respuesta.content) == [(2055, 1284)]


def test_las_explicaciones_van_en_el_pdf_si_se_piden(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-EXP-07."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    sin = _llano(texto(exportacion.pedir("pdf").content))
    con = _llano(texto(exportacion.pedir("pdf", incluirExplicaciones="true").content))
    assert _e("explicacion_titulo") not in sin
    assert _e("explicacion_titulo") in con
    assert "74.125" in con


def test_el_libro_tiene_una_hoja_por_tabla_de_frecuencias(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-02: datos, estadísticos, una hoja por tabla y metadatos."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.calcular("frecuencias", ["Puntaje", "Facultad"], ["tabla_frecuencias"])
    respuesta = exportacion.pedir("xlsx")
    libro = load_workbook(io.BytesIO(respuesta.content))
    hojas = libro.sheetnames
    assert hojas[0] == _e("hoja_datos")
    assert _e("hoja_estadisticos") in hojas
    assert hojas[-1] == _e("hoja_metadatos")
    assert len([h for h in hojas if h.startswith(_e("hoja_frecuencias"))]) == 2
    metadatos = {fila[0]: fila[1] for fila in libro[_e("hoja_metadatos")].iter_rows(values_only=True)}  # fmt: skip
    assert metadatos[_e("metadato_motor")] == ENGINE_VERSION
    assert re.fullmatch(r"[0-9a-f]{16}", str(metadatos[_e("metadato_identificador")]))


def test_un_dato_que_parece_formula_no_lo_es_en_el_libro(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-IMP-11, desde la rejilla hasta la hoja: el texto llega intacto y no se interpreta."""
    pantalla.editar_celda(1, 2, '=HYPERLINK("http://ejemplo")')
    pantalla.calcular("frecuencias", ["Facultad"], ["tabla_frecuencias"])
    respuesta = exportacion.pedir("xlsx")
    libro = load_workbook(io.BytesIO(respuesta.content))
    hoja = libro[_e("hoja_datos")]
    (celda,) = [c for fila in hoja.iter_rows() for c in fila if c.value == '=HYPERLINK("http://ejemplo")']  # fmt: skip
    assert celda.data_type == "s"
    assert celda.quotePrefix is True
    with zipfile.ZipFile(io.BytesIO(respuesta.content)) as archivo:
        for nombre in archivo.namelist():
            if nombre.startswith("xl/worksheets/"):
                assert b"<f>" not in archivo.read(nombre), nombre


def test_la_hoja_de_datos_lleva_el_numero_que_muestra_la_rejilla_con_punto(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-05 y RNF-I18N-02: «74,5» escrito en la rejilla se muestra como 74.5, y así se exporta,
    como número; salía como el texto «74,5»."""
    pantalla.editar_celda(1, 1, "74,5")
    assert por_id(pantalla.recargar(), "c-1-1").get("value") == "74.5"
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    libro = load_workbook(io.BytesIO(exportacion.pedir("xlsx").content))
    hoja = libro[_e("hoja_datos")]
    assert (hoja["A2"].value, hoja["A2"].data_type) == (74.5, "n")
    assert all(fila[0] is None or isinstance(fila[0], int | float) for fila in hoja.iter_rows(min_row=2, values_only=True))  # fmt: skip


def _pares(nodo: Nodo, clase: str) -> list[tuple[str, str]]:
    """Las filas de una tabla de la tarjeta, como las lee una persona: el nombre y el valor."""
    return [
        (fila.buscar(lambda n: n.etiqueta == "th")[0].texto(), valor.texto())
        for fila in nodo.buscar(lambda n: n.etiqueta == "tr")
        for valor in fila.buscar(lambda n: clase in str(n.get("class") or "").split())
    ]


def _filas_de_tabla(nodo: Nodo) -> list[list[str]]:
    (cuerpo,) = nodo.buscar(lambda n: n.etiqueta == "tbody")
    return [
        [celda.texto() for celda in fila.buscar(lambda n: n.etiqueta in {"th", "td"})]
        for fila in cuerpo.buscar(lambda n: n.etiqueta == "tr")
    ]


def _seguidas(escritas: list[str], buscadas: Sequence[str]) -> bool:
    """Si ``buscadas`` están, enteras y una detrás de otra, entre las cadenas que dibuja el PDF."""
    return any(
        escritas[inicio : inicio + len(buscadas)] == list(buscadas)
        for inicio in range(len(escritas) - len(buscadas) + 1)
    )


def _cifra_tras_su_nombre(escritas: list[str], nombre: str, cifra: str) -> bool:
    """Si el PDF dibuja la cifra de una medida justo detrás de su nombre, entera.

    La cadena de la cifra es la cifra sola o, si la medida trae advertencias (RF-CAL-10), la cifra
    seguida de un espacio y de la primera línea de la advertencia, que el PDF escribe en la misma
    celda. La cifra sigue teniendo que estar entera: «74.1» no vale por «74.125 Hay…».
    """
    return any(
        escritas[inicio] == nombre
        and (escritas[inicio + 1] == cifra or escritas[inicio + 1].startswith(f"{cifra} "))
        for inicio in range(len(escritas) - 1)
    )


@pytest.mark.parametrize("decimales", [1, 5])
def test_con_1_y_con_5_decimales_cada_cifra_exportada_es_la_de_la_tarjeta(
    pantalla: Pantalla, exportacion: Exportacion, decimales: int
) -> None:
    """RF-OUT-05: «las cifras exportadas deberán respetar el número de decimales configurado y
    coincidir exactamente con las mostradas en pantalla».

    Cifra a cifra: cada valor de la tarjeta tiene que ser entero una de las cadenas que dibuja el PDF,
    junto a su nombre, y una celda del libro. Buscarlo como subcadena no detecta decimales de más:
    «74.1» está dentro de «74.125». Las medidas, la tabla de frecuencias, con su marca de clase, y
    los datos de un diagrama de caja llevan los decimales del convenio.
    """
    pantalla.cambiar_convenio(decimales=str(decimales))
    pantalla.calcular("descriptivos", ["Puntaje"], list(PRIORIDAD_A))
    pantalla.calcular("frecuencias", ["Puntaje"])
    pantalla.calcular("graficos", ["Puntaje"], graficos=["caja"])
    caja, frecuencias, descriptivos = pantalla.tarjetas

    medidas = _pares(descriptivos, "medidas__numero")
    assert len(medidas) == len(PRIORIDAD_A)
    (media,) = [valor for nombre, valor in medidas if nombre == measure_info("media").label]
    assert media == f"{74.125:.{decimales}f}"
    tabla = _filas_de_tabla(frecuencias)
    assert tabla[0][:2] == ["[30, 45)", f"{37.5:.{decimales}f}"]
    datos_de_la_caja = _pares(caja, "medidas__numero")
    assert (measure_info("q3").label, f"{83.5:.{decimales}f}") in datos_de_la_caja

    escritas = [linea.strip() for linea in textos(exportacion.pedir("pdf").content)]
    for nombre, cifra in medidas:
        assert _cifra_tras_su_nombre(escritas, nombre, cifra), (nombre, cifra)
    for par in datos_de_la_caja:
        assert _seguidas(escritas, par), par
    for fila in tabla:
        assert _seguidas(escritas, fila), fila

    libro = load_workbook(io.BytesIO(exportacion.pedir("xlsx").content))
    estadisticos = list(libro[_e("hoja_estadisticos")].iter_rows(min_row=2, values_only=True))
    assert [(fila[1], fila[2]) for fila in estadisticos] == medidas
    hoja = next(h for h in libro.sheetnames if h.startswith(_e("hoja_frecuencias")))
    escritas_en_la_hoja = list(libro[hoja].iter_rows(min_row=2, max_row=len(tabla) + 1, values_only=True))  # fmt: skip
    assert [[str(celda) for celda in fila] for fila in escritas_en_la_hoja] == tabla


# ─────────────────────────────── la interfaz de programación ───────────────────────────────


def _conjunto(pantalla: Pantalla) -> str:
    return str(por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto"))


def _analisis(pantalla: Pantalla, medidas: list[str]) -> str:
    respuesta = pantalla.cliente.post(
        "/api/v1/analyses",
        json={"conjuntoId": _conjunto(pantalla), "variables": ["Puntaje"], "medidas": medidas},
    )
    assert respuesta.status_code == 201, respuesta.text
    identificador: str = respuesta.json()["id"]
    return identificador


@pytest.mark.parametrize(("formato", "tipo"), [("pdf", PDF), ("xlsx", XLSX)])
def test_la_ruta_de_la_interfaz_exporta_un_analisis_registrado(
    pantalla: Pantalla, formato: str, tipo: str
) -> None:
    """Tabla 14: la exportación cita análisis por su identificador."""
    identificador = _analisis(pantalla, ["media", "tabla_frecuencias"])
    respuesta = pantalla.cliente.post(
        f"/api/v1/exports/{formato}",
        json={"elementos": [{"tipo": "analisis", "analisisId": identificador}]},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"].startswith(tipo)
    if formato == "pdf":
        assert identificador in _llano(texto(respuesta.content))


def test_la_ruta_de_la_interfaz_exporta_un_grafico_como_imagen(pantalla: Pantalla) -> None:
    """RF-OUT-03 desde la interfaz: exactamente un gráfico por imagen."""
    peticion = {
        "elementos": [
            {
                "tipo": "grafico",
                "grafico": {
                    "conjuntoId": _conjunto(pantalla),
                    "variable": "Puntaje",
                    "tipo": "histograma",
                },
            }
        ]
    }
    respuesta = pantalla.cliente.post("/api/v1/exports/png", json=peticion)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_un_conjunto_se_lee_una_vez_aunque_lo_citen_varios_elementos(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un análisis y dos gráficos del mismo conjunto: una lectura de la base de datos, no tres.

    Medida de rendimiento (Tabla 21): el PDF de un análisis y cinco gráficos leía seis veces
    el mismo conjunto, con todas sus filas.
    """
    identificador = _analisis(pantalla, ["media"])
    conjunto = _conjunto(pantalla)
    lecturas: list[str] = []
    original = DatasetRepository.get

    async def contar(
        self: DatasetRepository, dataset_id: str, owner: str, *, now: datetime
    ) -> StoredDataset | None:
        lecturas.append(dataset_id)
        return await original(self, dataset_id, owner, now=now)

    monkeypatch.setattr(DatasetRepository, "get", contar)
    graficos = [
        {
            "tipo": "grafico",
            "grafico": {"conjuntoId": conjunto, "variable": "Puntaje", "tipo": tipo},
        }
        for tipo in ("histograma", "caja")
    ]
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/xlsx",
        json={"elementos": [{"tipo": "analisis", "analisisId": identificador}, *graficos]},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert lecturas == [conjunto]


def test_un_analisis_que_no_existe_no_se_exporta(pantalla: Pantalla) -> None:
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/pdf",
        json={"elementos": [{"tipo": "analisis", "analisisId": "6650a1b2c3d4e5f6a7b8ca01"}]},
    )
    assert respuesta.status_code == 404, respuesta.text
    assert respuesta.json()["codigo"] == "no_encontrado"


def _no_encontrado(respuesta: Any, tipo: str, ubicacion: list[str | int]) -> None:
    """RF-API-03 y RF-IUS-07: qué no existe, en qué elemento y qué hacer."""
    assert respuesta.status_code == 404, respuesta.text
    mensaje = text("errores", tipo)
    assert respuesta.json() == {
        "codigo": "no_encontrado",
        "mensaje": mensaje,
        "detalles": [
            {
                "ubicacion": ubicacion,
                "fila": None,
                "columna": None,
                "tipo": tipo,
                "mensaje": mensaje,
            }
        ],
    }


def test_lo_que_no_existe_se_localiza_en_su_elemento_de_la_exportacion(pantalla: Pantalla) -> None:
    """Una exportación de varios elementos dice cuál es el que no existe, por su posición."""
    identificador = _analisis(pantalla, ["media"])
    grafico = {"conjuntoId": _conjunto(pantalla), "variable": "Puntaje", "tipo": "histograma"}
    otro_conjunto = {**grafico, "conjuntoId": "6650a1b2c3d4e5f6a7b8c9d0"}
    sin_conjunto = pantalla.cliente.post(
        "/api/v1/exports/xlsx",
        json={
            "elementos": [
                {"tipo": "analisis", "analisisId": identificador},
                {"tipo": "grafico", "grafico": otro_conjunto},
            ]
        },
    )
    _no_encontrado(
        sin_conjunto, "conjunto_inexistente", ["body", "elementos", 1, "grafico", "conjuntoId"]
    )
    sin_analisis = pantalla.cliente.post(
        "/api/v1/exports/pdf",
        json={
            "elementos": [
                {"tipo": "grafico", "grafico": grafico},
                {"tipo": "analisis", "analisisId": "6650a1b2c3d4e5f6a7b8ca01"},
            ]
        },
    )
    _no_encontrado(sin_analisis, "analisis_inexistente", ["body", "elementos", 1, "analisisId"])


def test_un_analisis_cuyo_conjunto_ya_no_existe_lo_dice_en_su_elemento(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El análisis sigue, pero sus datos no: sin ellos no hay resumen de origen que exportar."""
    identificador = _analisis(pantalla, ["media"])

    async def sin_datos(
        self: DatasetRepository, dataset_id: str, owner: str, *, now: datetime
    ) -> StoredDataset | None:
        return None

    monkeypatch.setattr(DatasetRepository, "get", sin_datos)
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/pdf",
        json={"elementos": [{"tipo": "analisis", "analisisId": identificador}]},
    )
    _no_encontrado(
        respuesta, "conjunto_del_analisis_inexistente", ["body", "elementos", 0, "analisisId"]
    )


def test_la_misma_peticion_da_el_mismo_libro(pantalla: Pantalla) -> None:
    """RF-API-04: exportar dos veces lo mismo da el mismo archivo, salvo la hora de generación."""
    identificador = _analisis(pantalla, ["media"])
    peticion = {"elementos": [{"tipo": "analisis", "analisisId": identificador}]}
    primero = pantalla.cliente.post("/api/v1/exports/xlsx", json=peticion)
    segundo = pantalla.cliente.post("/api/v1/exports/xlsx", json=peticion)
    assert primero.status_code == segundo.status_code == 200
    (uno,) = re.findall(r"-([0-9a-f]{8})\.xlsx", primero.headers["content-disposition"])
    (otro,) = re.findall(r"-([0-9a-f]{8})\.xlsx", segundo.headers["content-disposition"])
    assert uno == otro


def test_el_muestreo_se_exporta_con_su_caso(pantalla: Pantalla) -> None:
    """CU-07 en el documento: el cálculo de muestreo no necesita conjunto de datos."""
    identificador = _analisis(pantalla, ["media"])
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/pdf",
        json={
            "elementos": [
                {"tipo": "analisis", "analisisId": identificador},
                {
                    "tipo": "muestra",
                    "muestra": {
                        "calculo": "tamano_muestra",
                        "parametro": "proporcion",
                        "nivelConfianza": 0.95,
                        "margenError": 0.05,
                    },
                },
            ]
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    escrito = _llano(texto(respuesta.content))
    assert _e("muestra_titulo", caso="M-1") in escrito
    assert "385" in escrito


# ─────────── de dónde sale toda exportación (RF-OUT-04, RF-CAL-05, decisión 11 del E-28) ───────────

_FIGURA_HISTOGRAMA = json.dumps({"tarjeta": 1, "variable": "Puntaje", "tipo": "histograma"})


def _analisis_con_opciones(pantalla: Pantalla, medidas: list[str], opciones: dict[str, Any]) -> str:
    respuesta = pantalla.cliente.post(
        "/api/v1/analyses",
        json={
            "conjuntoId": _conjunto(pantalla),
            "variables": ["Puntaje"],
            "medidas": medidas,
            "opciones": opciones,
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    identificador: str = respuesta.json()["id"]
    return identificador


def test_la_imagen_de_un_grafico_dice_cuando_con_que_motor_de_que_grafico_y_con_que_convenio(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-04, RF-CAL-05 y decisión 11, en las imágenes que dibuja Chromium desde la pantalla.

    Un gráfico no registra análisis, y sus imágenes salían sin identificador del análisis y sin
    convenio: ahora llevan la huella de su petición y el convenio vigente, el tipo 6 aquí.
    """
    pantalla.cambiar_convenio(tipoCuartil="6")
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    png = exportacion.pedir("png", figura=_FIGURA_HISTOGRAMA)
    svg = exportacion.pedir("svg", figura=_FIGURA_HISTOGRAMA)
    assert png.status_code == svg.status_code == 200
    en_el_png, en_el_svg = textos_png(png.content), metadatos_svg(svg.content)
    for leidos in (en_el_png, en_el_svg):
        assert [nombre for nombre, _ in leidos] == [
            _e("metadato_generado"),
            _e("metadato_motor"),
            _e("metadato_analisis"),
            _e("convenios_aplicados"),
            _e("metadato_identificador"),
        ]
        datos = dict(leidos)
        assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2} UTC", datos[_e("metadato_generado")])
        assert datos[_e("metadato_motor")] == ENGINE_VERSION
        assert re.fullmatch(r"[0-9a-f]{24}", datos[_e("metadato_analisis")])
        assert (
            datos[_e("convenios_aplicados")]
            == CalcOptions(quantile_type=QuantileType.TYPE_6).describe()
        )
        assert re.fullmatch(r"[0-9a-f]{16}", datos[_e("metadato_identificador")])
    assert dict(en_el_png)[_e("metadato_analisis")] == dict(en_el_svg)[_e("metadato_analisis")]


def test_la_misma_peticion_de_un_grafico_da_el_mismo_identificador_y_otra_no(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """Decisión 11: la huella de la petición, calculada sin escribir nada. La misma desde la
    interfaz de programación, en PNG o en SVG, y desde la pantalla; otra con otro gráfico o con
    otra versión de los datos."""
    grafico = {"conjuntoId": _conjunto(pantalla), "variable": "Puntaje", "tipo": "histograma"}

    def identificador(formato: str, **cambios: str) -> str:
        respuesta = pantalla.cliente.post(
            f"/api/v1/exports/{formato}",
            json={"elementos": [{"tipo": "grafico", "grafico": {**grafico, **cambios}}]},
        )
        assert respuesta.status_code == 200, respuesta.text
        leidos = textos_png if formato == "png" else metadatos_svg
        return dict(leidos(respuesta.content))[_e("metadato_analisis")]

    uno = identificador("png")
    assert identificador("png") == identificador("svg") == uno
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    desde_la_pantalla = exportacion.pedir("png", figura=_FIGURA_HISTOGRAMA)
    assert dict(textos_png(desde_la_pantalla.content))[_e("metadato_analisis")] == uno
    assert identificador("png", tipo="caja") != uno
    pantalla.editar_celda(fila=9, columna=1, valor="52")
    assert _conjunto(pantalla) == grafico["conjuntoId"]
    assert identificador("png") != uno


def test_un_pdf_y_un_libro_solo_con_graficos_llevan_el_identificador_de_cada_uno(
    pantalla: Pantalla, exportacion: Exportacion
) -> None:
    """RF-OUT-04 y decisión 11: salían sin identificador del análisis."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma", "caja"])
    identificadores = []
    for grafico in ("histograma", "caja"):
        figura = json.dumps({"tarjeta": 1, "variable": "Puntaje", "tipo": grafico})
        imagen = exportacion.pedir("png", figura=figura)
        identificadores.append(dict(textos_png(imagen.content))[_e("metadato_analisis")])
    assert len(set(identificadores)) == 2

    portada = _llano(texto(exportacion.pedir("pdf").content))
    assert all(identificador in portada for identificador in identificadores)
    libro = load_workbook(io.BytesIO(exportacion.pedir("xlsx").content))
    metadatos = list(libro[_e("hoja_metadatos")].iter_rows(values_only=True))
    assert (_e("metadato_analisis"), ", ".join(identificadores)) in metadatos


def test_el_libro_de_dos_analisis_con_convenios_distintos_lleva_el_de_cada_uno(
    pantalla: Pantalla,
) -> None:
    """RF-CAL-05: con análisis de convenios distintos, el libro solo escribía el del primero."""
    muestral = _analisis(pantalla, ["desv_tipica", "tabla_frecuencias"])
    poblacional = _analisis_con_opciones(
        pantalla, ["desv_tipica", "tabla_frecuencias"], {"baseVarianza": "poblacional"}
    )
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/xlsx",
        json={
            "elementos": [
                {"tipo": "analisis", "analisisId": muestral},
                {"tipo": "analisis", "analisisId": poblacional},
            ]
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    libro = load_workbook(io.BytesIO(respuesta.content))
    convenios = (
        CalcOptions().describe(),
        CalcOptions(variance_basis=VarianceBasis.POPULATION).describe(),
    )

    filas = list(libro[_e("hoja_estadisticos")].iter_rows(values_only=True))
    columna = filas[0].index(_e("columna_convenio"))
    # Tabla 36: 13.245 con la base muestral y 12.966 con la poblacional.
    assert {fila[columna]: fila[2] for fila in filas[1:]} == dict(
        zip(convenios, ("13.245", "12.966"), strict=True)
    )
    hojas = [h for h in libro.sheetnames if h.startswith(_e("hoja_frecuencias"))]
    for hoja, convenio in zip(hojas, convenios, strict=True):
        escritas = list(libro[hoja].iter_rows(values_only=True))
        assert (_e("columna_convenio"), convenio) in [fila[:2] for fila in escritas]
    metadatos = list(libro[_e("hoja_metadatos")].iter_rows(values_only=True))
    assert [valor for nombre, valor in metadatos if nombre == _e("convenios_aplicados")] == list(
        convenios
    )
