"""El módulo «Tamaño de muestra» de la pantalla sobre MongoDB: la prueba de interfaz de CU-07.

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX: elige el módulo, rellena
el formulario de la zona D —cada cambio lo vuelve a pedir con lo escrito—, aprieta «Calcular» con
lo que el formulario envía, el convenio vigente de la zona E y las recetas del lienzo, y lee la
tarjeta que vuelve. Con ella abre la explicación, recalcula al cambiar el convenio, la cierra y la
exporta desde la zona G.

- **Tabla 40.** Los cuatro tamaños y el cálculo inverso, con seis decimales: el tamaño exigido y
  sin redondear (RF-MUE-05), z = 1.959964 (RF-MUE-04) y si se ha corregido por población finita
  (RF-MUE-06). Los valores se transcriben de la ERS, sin importarlos de la aplicación.
- **Sin datos ni sesión** (RF-MUE-09, RF-SES-01): la tarjeta se calcula, se explica y se exporta
  sin haber cargado nada.
- **La misma cifra en todas partes** (RF-OUT-05): la de ``POST /api/v1/sample-size``, la de la
  tarjeta, la del PDF y la del libro.

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from test_rutas_exportacion import _valores_en_pantalla
from test_rutas_lienzo import (
    TABLA_36,
    TABLA_36_POBLACIONAL,
    Pantalla,
    _con_decimales,
    _numero,
    _tarjetas,
)
from test_rutas_lienzo import navegador as navegador

from app.resources import text
from arbol_html import Nodo, analizar, nombre_accesible, por_id
from core.catalog import measure_info
from core.version import ENGINE_VERSION
from pdf_texto import texto

pytestmark = pytest.mark.integration

HX = {"HX-Request": "true"}
Z_95 = "1.959964"

# Tabla 40: lo que se escribe en el formulario, el valor sin redondear y el exigido.
M1 = {"margenError": "0.05", "proporcion": "0.5"}
M3 = {"parametro": "media", "margenError": "2", "desviacionTipica": "15"}
TABLA_40: dict[str, tuple[dict[str, str], str, str]] = {
    "M-1": (M1, "384.145882", "385"),
    "M-2": ({**M1, "tamanoPoblacion": "8500"}, "367.576987", "368"),
    "M-3": (M3, "216.082059", "217"),
    "M-4": ({**M3, "tamanoPoblacion": "8500"}, "210.749306", "211"),
}
M5 = {"calculo": "margen_error", "tamanoMuestra": "384", "proporcion": "0.5"}
M5_MARGEN = "0.050009"

# Las mismas peticiones en la interfaz de programación.
API_M1 = {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}  # fmt: skip
API_M2 = {**API_M1, "tamanoPoblacion": 8500}


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _e(clave: str, **valores: object) -> str:
    return text("exportacion", clave, **valores)


def _llano(escrito: str) -> str:
    return re.sub(r"\s+", " ", escrito)


def _enviado(formulario: Nodo) -> dict[str, list[str]]:
    """Lo que envía un formulario: sus campos de texto y ocultos, y las opciones marcadas."""
    campos: dict[str, list[str]] = {}
    for control in formulario.buscar(lambda n: n.etiqueta == "input" and n.get("name") is not None):
        if control.get("type") in {"radio", "checkbox"} and "checked" not in control.atributos:
            continue
        campos.setdefault(str(control.get("name")), []).append(str(control.get("value") or ""))
    return campos


class Muestreo:
    """El módulo «Tamaño de muestra» de una pantalla: su formulario de la zona D y su «Calcular»."""

    def __init__(self, pantalla: Pantalla) -> None:
        self.pantalla = pantalla

    def formulario(self, **escrito: Any) -> Nodo:
        """La zona D con lo escrito, como la pide HTMX a cada cambio del formulario."""
        respuesta = self.pantalla.cliente.post(
            "/fragmentos/variables", data={"modulo": "muestra", **escrito}, headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        return por_id(analizar(respuesta.text), "seleccion")

    def enviar(self, campos: dict[str, Any]) -> Any:
        """Lo que envía «Calcular»: el formulario, el módulo, el convenio vigente y las recetas."""
        pantalla = self.pantalla
        datos = {**campos, "modulo": "muestra", **pantalla.vigente, "receta": pantalla.recetas()}
        respuesta = pantalla.cliente.post("/fragmentos/tarjetas", data=datos, headers=HX)
        assert respuesta.status_code == 200, respuesta.text
        raiz = analizar(respuesta.text)
        pantalla._leer_estado(raiz)
        nuevas = _tarjetas(raiz)
        if respuesta.headers.get("hx-reswap") == "none":
            assert nuevas == []
        else:
            (nueva,) = nuevas
            pantalla.tarjetas.insert(0, nueva)
        return respuesta

    def calcular(self, **escrito: Any) -> Any:
        """Escribe en el formulario y aprieta «Calcular», que tiene que estar ofrecido."""
        formulario = self.formulario(**escrito)
        (boton,) = formulario.buscar(
            lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/tarjetas"
        )
        assert "#seleccion" in str(boton.get("hx-include"))
        return self.enviar(_enviado(formulario))


@pytest.fixture
def pantalla(navegador: TestClient) -> Pantalla:
    """La pantalla recién abierta, sin datos cargados (RF-MUE-09)."""
    return Pantalla(navegador)


@pytest.fixture
def muestreo(pantalla: Pantalla) -> Muestreo:
    return Muestreo(pantalla)


def _resultados(tarjeta: Nodo) -> dict[str, str]:
    """Los resultados de la tarjeta, por su clave: lo que se lee en su celda de valor."""
    (seccion,) = tarjeta.buscar(lambda n: n.get("data-muestra") == "resultados")
    return {
        str(fila.get("data-clave")): fila.buscar(lambda n: n.etiqueta == "td")[0].texto()
        for fila in seccion.buscar(lambda n: n.etiqueta == "tr" and n.get("data-clave") is not None)
    }


def _datos(tarjeta: Nodo) -> dict[str, str]:
    (seccion,) = tarjeta.buscar(lambda n: n.get("data-muestra") == "datos")
    return {
        str(fila.get("data-clave")): fila.buscar(lambda n: n.etiqueta == "td")[0].texto()
        for fila in seccion.buscar(lambda n: n.etiqueta == "tr" and n.get("data-clave") is not None)
    }


def _aviso(tarjeta: Nodo) -> str | None:
    avisos = tarjeta.buscar(lambda n: "tarjeta__aviso" in str(n.get("class")).split())
    return avisos[0].texto() if avisos else None


def _correccion(tarjeta: Nodo) -> Nodo:
    """La señal de si se ha corregido por población finita, en los resultados (RF-MUE-06)."""
    (seccion,) = tarjeta.buscar(lambda n: n.get("data-muestra") == "resultados")
    (senal,) = seccion.buscar(lambda n: n.get("data-clave") == "correccion")
    return senal


def _definiciones(panel: Nodo) -> dict[str, str]:
    (lista,) = panel.buscar(lambda n: n.etiqueta == "dl")
    nombres = [n.texto() for n in lista.buscar(lambda n: n.etiqueta == "dt")]
    valores = [n.texto() for n in lista.buscar(lambda n: n.etiqueta == "dd")]
    return dict(zip(nombres, valores, strict=True))


# ─────────────────────────────── la tarjeta ───────────────────────────────


@pytest.mark.parametrize("caso", list(TABLA_40))
def test_los_cuatro_casos_de_la_tabla_40_anaden_su_tarjeta_sin_datos_ni_sesion(
    pantalla: Pantalla, muestreo: Muestreo, caso: str
) -> None:
    """CU-07 pasos 6 y 7, con seis decimales para leer la Tabla 40: el tamaño exigido, el valor sin
    redondear, la z empleada y si se ha aplicado la corrección por población finita."""
    escrito, sin_redondear, exigido = TABLA_40[caso]
    pantalla.cambiar_convenio(decimales="6")
    respuesta = muestreo.calcular(**escrito)
    assert "set-cookie" not in respuesta.headers
    (tarjeta,) = pantalla.tarjetas
    titulo = _e("muestra_titulo", caso=caso)
    assert pantalla.estado == _t("lienzo_tarjeta_anadida", titulo=titulo)
    raiz = Nodo("#documento", {}, None)
    raiz.hijos.append(tarjeta)
    assert nombre_accesible(raiz, tarjeta) == titulo
    resultados = _resultados(tarjeta)
    corregido = caso in {"M-2", "M-4"}
    assert (resultados["n"], resultados["n_sin_redondear"], resultados["z"]) == (
        exigido,
        sin_redondear,
        Z_95,
    )
    assert ("fcp" in resultados, "n0" in resultados) == (corregido, corregido)
    # RF-MUE-06: la señal se ve junto a los resultados, antes que la tabla, y no solo por su color.
    senal = _correccion(tarjeta)
    assert (senal.etiqueta, senal.texto()) == (
        "p",
        _t("muestra_senal_aplicada", poblacion=8500)
        if corregido
        else _t("muestra_senal_no_aplicada"),
    )
    (seccion,) = tarjeta.buscar(lambda n: n.get("data-muestra") == "resultados")
    orden = [n for n in seccion.elementos() if n is senal or n.etiqueta == "table"]
    assert orden[0] is senal
    (motor,) = tarjeta.buscar(lambda n: "tarjeta__motor" in str(n.get("class")).split())
    assert motor.texto() == _t("tarjeta_motor", version=ENGINE_VERSION)
    receta = json.loads(pantalla.recetas()[0])
    assert (receta["modulo"], receta["variables"], receta["analisis"]) == ("muestra", [], None)


def test_la_tarjeta_presenta_lo_que_da_la_interfaz_de_programacion(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """Apartado 4.1.2: no hay ruta de cálculo privilegiada. Lo que presenta la tarjeta es lo que
    responde ``POST /api/v1/sample-size`` para lo mismo, con los decimales del convenio."""
    muestreo.calcular(**TABLA_40["M-2"][0])
    (tarjeta,) = pantalla.tarjetas
    api = pantalla.cliente.post("/api/v1/sample-size", json=API_M2).json()
    receta = json.loads(pantalla.recetas()[0])
    assert receta["muestra"] == API_M2

    def tres(valor: float) -> str:
        return str(Decimal(repr(valor)).quantize(Decimal("0.001"), ROUND_HALF_UP))

    resultados = _resultados(tarjeta)
    assert resultados["n"] == str(api["n"])
    assert (resultados["n_sin_redondear"], resultados["n0"], resultados["fcp"]) == (
        tres(api["nSinRedondear"]),
        tres(api["n0"]),
        tres(api["fcp"]),
    )
    assert _datos(tarjeta) == {
        "parametro": _e("muestra_proporcion"),
        "confianza": _t("muestra_confianza_nivel", nivel="95"),
        "margen": "0.05",
        "proporcion": "0.5",
        "poblacion": "8500",
    }


def test_cada_resultado_abre_la_explicacion_del_calculo(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """RF-EXP-01, RF-EXP-02, CU-07 paso 8 y CU-08: junto a cada resultado numérico, su acceso a un
    panel con el nombre, la definición, la fórmula en notación matemática, el convenio, la
    sustitución numérica completa, el resultado y la referencia."""
    muestreo.calcular(**TABLA_40["M-2"][0])
    (tarjeta,) = pantalla.tarjetas
    (seccion,) = tarjeta.buscar(lambda n: n.get("data-muestra") == "resultados")
    filas = seccion.buscar(lambda n: n.etiqueta == "tr" and n.get("data-clave") is not None)
    assert [f.get("data-clave") for f in filas] == ["n", "n_sin_redondear", "z", "n0", "fcp"]
    paneles: set[str] = set()
    for fila in filas:
        (boton,) = fila.buscar(lambda n: n.etiqueta == "button")
        etiqueta = fila.buscar(lambda n: n.etiqueta == "th")[0].texto()
        assert boton.texto() == _t("como_se_calculo")
        assert nombre_accesible(tarjeta, boton) == _t("como_se_calculo_muestra", resultado=etiqueta)
        paneles.add(str(boton.get("popovertarget")))
    (identificador,) = paneles
    panel = por_id(tarjeta, identificador)
    assert (panel.get("popover"), panel.get("role")) == ("auto", "dialog")
    nombre = measure_info("tamano_muestra").label
    assert panel.get("aria-label") == _t("como_se_calculo_muestra", resultado=nombre)
    assert panel.buscar(
        lambda n: n.get("popovertarget") == identificador and n.get("popovertargetaction") == "hide"
    )

    api = pantalla.cliente.post("/api/v1/sample-size", json=API_M2).json()["explicacion"]
    apartados = _definiciones(panel)
    assert apartados[_t("explicacion_medida")] == nombre
    assert apartados[_t("explicacion_definicion")] == api["definicion"]
    assert apartados[_t("explicacion_convenio")] == api["convenio"]
    assert apartados[_t("explicacion_sustitucion")] == api["sustitucion"]
    assert apartados[_t("explicacion_resultado")] == "368"
    assert apartados[_t("explicacion_alternativa")] == api["alternativa"]
    assert apartados[_t("explicacion_referencia")] == api["referencia"]
    for cifra in (Z_95, "384.145882", "367.576987", "368"):
        assert cifra in apartados[_t("explicacion_sustitucion")]
    (formula,) = panel.buscar(lambda n: n.etiqueta == "math")
    assert formula.buscar(lambda n: n.etiqueta == "mfrac")
    (latex,) = panel.buscar(lambda n: n.etiqueta == "code")
    assert latex.texto() == re.sub(r"\s+", " ", api["formulaLatex"]).strip()


def test_el_calculo_inverso_da_el_margen_alcanzable_de_la_tabla_40(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """CU-07 2a y caso M-5: con 384 casos, E = 0.050009, coherente con M-1."""
    pantalla.cambiar_convenio(decimales="6")
    muestreo.calcular(**M5)
    (tarjeta,) = pantalla.tarjetas
    assert pantalla.estado == _t("lienzo_tarjeta_anadida", titulo=_e("muestra_titulo_margen", caso="M-5"))  # fmt: skip
    assert _resultados(tarjeta) == {"margen_alcanzable": M5_MARGEN, "z": Z_95}
    assert _correccion(tarjeta).texto() == _t("muestra_senal_no_aplicada")
    assert _datos(tarjeta)["tamano"] == "384"
    (panel,) = tarjeta.buscar(lambda n: n.get("role") == "dialog")
    apartados = _definiciones(panel)
    assert apartados[_t("explicacion_medida")] == measure_info("margen_error").label
    assert apartados[_t("explicacion_resultado")] == M5_MARGEN
    assert "(5.0009 %)" in apartados[_t("explicacion_sustitucion")]


def test_sin_proporcion_la_tarjeta_dice_que_usa_0_5_por_ser_lo_mas_conservador(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """RF-MUE-08 y CU-07 4a: el campo se deja vacío y el sistema usa 0.5 y lo explica."""
    muestreo.calcular(margenError="0.05", proporcion="")
    (tarjeta,) = pantalla.tarjetas
    nota = _t("muestra_nota_proporcion", proporcion="0.5")
    assert nota in tarjeta.texto()
    assert _resultados(tarjeta)["n"] == "385"
    assert _datos(tarjeta)["proporcion"] == "0.5"
    (panel,) = tarjeta.buscar(lambda n: n.get("role") == "dialog")
    assert "p = 0.5" in _definiciones(panel)[_t("explicacion_convenio")]
    # Con la proporción escrita, aunque sea 0.5, no se ha supuesto nada.
    muestreo.calcular(**M1)
    assert nota not in pantalla.tarjetas[0].texto()


def test_una_muestra_de_mas_de_la_mitad_de_la_poblacion_advierte_del_censo(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """RF-MUE-07 y CU-07 E2: se calcula igual y se advierte. Con N = 300, el Anexo A.6 da
    384.145882 × 300 / (300 + 384.145882 − 1) = 168.70, con el n₀ de la Tabla 40: 169 casos."""
    muestreo.calcular(**M1, tamanoPoblacion="300")
    (tarjeta,) = pantalla.tarjetas
    assert _resultados(tarjeta)["n"] == "169"
    avisos = [
        n.texto() for n in tarjeta.buscar(lambda n: "tarjeta__retirada" in str(n.get("class")).split())
    ]  # fmt: skip
    (aviso,) = avisos
    assert "169" in aviso and "censo" in aviso


# ─────────────────────────────── lo que no añade tarjeta ───────────────────────────────


@pytest.mark.parametrize(
    ("campos", "mensaje"),
    [
        ({"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": "95", "margenError": "0"}, ("muestra_campo_margen", "fuera_de_rango", {"minimo": 0, "maximo": 1})),
        ({"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": "95", "margenError": "2"}, (None, "muestra_falta_desviacion", {})),
        ({"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": "otro", "nivelConfianzaOtro": "120", "margenError": "0.05"}, ("muestra_confianza_otro_campo", "fuera_de_rango_cerrado", {"minimo": 50, "maximo": 99.9})),
    ],
    ids=["margen_cero", "sin_desviacion", "confianza_imposible"],
)  # fmt: skip
def test_calcular_con_datos_imposibles_no_anade_tarjeta_y_dice_por_que(
    pantalla: Pantalla,
    muestreo: Muestreo,
    campos: dict[str, str],
    mensaje: tuple[str | None, str, dict[str, object]],
) -> None:
    """Lo que la zona D ya no ofrece calcular, si llega igualmente, lo rechaza el servidor y lo dice
    el lienzo, con el campo y el motivo; ninguna tarjeta cambia."""
    muestreo.calcular(**M1)
    antes = pantalla.recetas()
    respuesta = muestreo.enviar(campos)
    assert respuesta.headers["hx-reswap"] == "none"
    campo, clave, valores = mensaje
    if campo is None:
        esperado = _t(clave)
    else:
        esperado = _t(
            "muestra_error", campo=_t(campo), mensaje=text("validacion", clave, **valores)
        )
    assert pantalla.estado == esperado
    assert pantalla.recetas() == antes


def test_un_tamano_que_no_cabe_en_doble_precision_lo_dice_sin_anadir_tarjeta(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """Tabla 31: el mismo motivo que da la interfaz de programación."""
    api = pantalla.cliente.post("/api/v1/sample-size", json={**API_M1, "margenError": 1e-200})
    (detalle,) = api.json()["detalles"]
    respuesta = muestreo.calcular(margenError="1e-200", proporcion="0.5")
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == detalle["mensaje"]
    assert pantalla.tarjetas == []


# ─────────────────────────────── recalcular y cerrar ───────────────────────────────


def test_cambiar_los_decimales_vuelve_a_presentar_la_tarjeta_y_la_z_no_cambia(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """CU-04 6a: el convenio vigente cambia lo que presenta la tarjeta, salvo la z (RF-MUE-04)."""
    muestreo.calcular(**TABLA_40["M-2"][0])
    (tarjeta,) = pantalla.tarjetas
    assert _resultados(tarjeta)["n_sin_redondear"] == "367.577"

    respuesta = pantalla.cambiar_convenio(decimales="1")
    assert respuesta.headers["hx-trigger-after-settle"] == "convenios-cambiados"
    pantalla.recalcular("convenios")
    (tarjeta,) = pantalla.tarjetas
    resultados = _resultados(tarjeta)
    assert (resultados["n_sin_redondear"], resultados["z"], resultados["n"]) == (
        "367.6",
        Z_95,
        "368",
    )
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_convenios")
    assert pantalla.estado == _t("lienzo_recalculadas_convenios", cambian=1, total=1)

    # Un convenio que no toca lo que presenta no la señala.
    pantalla.cambiar_convenio(baseVarianza="poblacional")
    pantalla.recalcular("convenios")
    assert _aviso(pantalla.tarjetas[0]) is None


def test_los_datos_no_cambian_la_tarjeta_de_muestreo_y_conviven_con_las_demas(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """RF-MUE-09: cargar o cambiar datos no la toca. Y el lienzo sigue siendo acumulativo."""
    muestreo.calcular(**M1)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.editar_celda(fila=9, columna=1, valor="52")
    pantalla.recalcular("datos")
    descriptivos, muestra = pantalla.tarjetas
    assert [_numero(t) for t in pantalla.tarjetas] == [2, 1]
    assert _aviso(muestra) is None and _aviso(descriptivos) == _t("tarjeta_recalculada_datos")
    assert _resultados(muestra)["n"] == "385"
    assert pantalla.estado == _t("lienzo_recalculadas_datos", cambian=1, total=2)


def test_la_tarjeta_de_muestreo_se_cierra_y_lo_anuncia(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    muestreo.calcular(**M5)
    (tarjeta,) = pantalla.tarjetas
    pantalla.cerrar(tarjeta)
    assert pantalla.estado == _t("lienzo_tarjeta_cerrada", titulo=_e("muestra_titulo_margen", caso="M-5"))  # fmt: skip
    assert pantalla.tarjetas == []


def test_una_receta_de_muestreo_manipulada_se_rechaza(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    muestreo.calcular(**M1)
    receta = json.loads(pantalla.recetas()[0])
    for cambio in (
        {"muestra": {**receta["muestra"], "margenError": 0}},
        {"variables": ["Puntaje"]},
    ):
        datos = {
            "motivo": "convenios",
            **pantalla.vigente,
            "receta": json.dumps({**receta, **cambio}),
        }
        respuesta = pantalla.cliente.post("/fragmentos/tarjetas/recalcular", data=datos, headers=HX)
        assert respuesta.status_code == 422, cambio


# ─────────────────────────────── la exportación (zona G) ───────────────────────────────


def _exportar(pantalla: Pantalla, formato: str, **extra: str) -> Any:
    datos = {**pantalla.vigente, "receta": pantalla.recetas(), **extra}
    respuesta = pantalla.cliente.post(f"/fragmentos/tarjetas/exportar/{formato}", data=datos)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta


def _celdas(contenido: bytes) -> set[str]:
    libro = load_workbook(io.BytesIO(contenido))
    return {
        str(celda)
        for hoja in libro.worksheets
        for fila in hoja.iter_rows(values_only=True)
        for celda in fila
        if celda is not None
    }


def test_las_tarjetas_de_muestreo_se_exportan_con_lo_que_muestran_sin_datos(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """CU-07 postcondición y RF-OUT-05: cada dato y cada resultado de la tarjeta, con la z a seis
    decimales, está en el PDF y en el libro, sin haber cargado datos."""
    pantalla.cambiar_convenio(decimales="2")
    muestreo.calcular(**TABLA_40["M-4"][0])
    muestreo.calcular(**M5)
    mostrados = _valores_en_pantalla(pantalla.tarjetas)
    assert Z_95 in mostrados and "210.75" in mostrados and "0.05" in mostrados
    assert len(mostrados) >= 20

    pdf = _exportar(pantalla, "pdf", incluirExplicaciones="true")
    assert pdf.headers["content-type"].startswith("application/pdf")
    escrito = _llano(texto(pdf.content))
    assert [valor for valor in mostrados if valor not in escrito] == []
    assert _e("muestra_titulo", caso="M-4") in escrito
    assert _e("muestra_titulo_margen", caso="M-5") in escrito
    assert _e("datos_de_origen") not in escrito
    assert _e("explicacion_titulo") in escrito and "(5.0009 %)" in escrito
    # La señal de la corrección por población finita, que en el documento es una fila (RF-MUE-06).
    aplicada = (_t("muestra_correccion"), _t("muestra_correccion_aplicada", poblacion=8500))
    no_aplicada = (_t("muestra_correccion"), _t("muestra_correccion_no_aplicada"))
    assert all(texto in escrito for texto in (*aplicada, *no_aplicada))

    libro = _exportar(pantalla, "xlsx")
    celdas = _celdas(libro.content)
    faltan = [valor for valor in (*mostrados, *aplicada, *no_aplicada) if valor not in celdas]
    assert faltan == []
    nombres = load_workbook(io.BytesIO(libro.content)).sheetnames
    assert _e("muestra_titulo", caso="M-4") in nombres


def test_cada_tarjeta_de_muestreo_se_exporta_sola(pantalla: Pantalla, muestreo: Muestreo) -> None:
    """Tabla 13, zona G: el lienzo entero o la tarjeta elegida, con sus propios botones."""
    muestreo.calcular(**TABLA_40["M-1"][0])
    muestreo.calcular(**M5)
    margen, tamano = pantalla.tarjetas
    botones = margen.buscar(
        lambda n: n.etiqueta == "button" and n.get("form") == "zona-exportacion"
    )
    assert [b.get("formaction") for b in botones] == [
        "/fragmentos/tarjetas/exportar/pdf",
        "/fragmentos/tarjetas/exportar/xlsx",
    ]
    escrito = _llano(texto(_exportar(pantalla, "pdf", tarjeta=str(_numero(tamano))).content))
    assert _e("muestra_titulo", caso="M-1") in escrito
    assert _e("muestra_titulo_margen", caso="M-5") not in escrito


def test_un_lienzo_con_datos_y_muestreo_se_exporta_entero(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    muestreo.calcular(**TABLA_40["M-2"][0])
    escrito = _llano(texto(_exportar(pantalla, "pdf").content))
    for valor in _valores_en_pantalla(pantalla.tarjetas):
        assert valor in escrito, valor
    assert _e("datos_de_origen") in escrito and "74.125" in escrito


def test_en_la_api_un_muestreo_se_presenta_con_sus_decimales_y_no_con_los_del_anterior(
    pantalla: Pantalla,
) -> None:
    """RF-OUT-05 en ``POST /api/v1/exports/{formato}``: un elemento «muestra» no trae convenio y se
    presenta con el de la Tabla 17, la z con seis decimales. Antes de la revisión E-28 tomaba los
    decimales del elemento anterior: tras un análisis con 1 decimal, «367.6»."""
    pantalla.cargar_ejemplo("anexo_b1")
    conjunto = por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")

    def libro(decimales: int) -> dict[str, list[tuple[Any, ...]]]:
        analisis = pantalla.cliente.post(
            "/api/v1/analyses",
            json={"conjuntoId": conjunto, "variables": ["Puntaje"], "medidas": ["media"], "opciones": {"decimales": decimales}},
        )  # fmt: skip
        assert analisis.status_code == 201, analisis.text
        elementos = [
            {"tipo": "analisis", "analisisId": analisis.json()["id"]},
            {"tipo": "muestra", "muestra": API_M2},
        ]
        respuesta = pantalla.cliente.post("/api/v1/exports/xlsx", json={"elementos": elementos})
        assert respuesta.status_code == 200, respuesta.text
        hojas = load_workbook(io.BytesIO(respuesta.content))
        return {h.title: list(h.iter_rows(values_only=True)) for h in hojas.worksheets}

    con_uno, con_seis = libro(1), libro(6)
    hoja = _e("muestra_titulo", caso="M-2")
    assert con_uno[hoja] == con_seis[hoja]
    filas = {fila[0]: fila[1] for fila in con_uno[hoja]}
    assert filas[_e("muestra_z")] == Z_95
    assert filas[_e("muestra_n_sin_redondear")] == "367.577"
    assert filas[_e("muestra_n")] == "368"
    # El análisis sí lleva los suyos.
    estadisticos = {fila[1]: fila[2] for fila in con_uno[_e("hoja_estadisticos")][1:]}
    assert estadisticos[measure_info("media").label] == "74.1"


# ─────────────────────────────── la zona D con datos ───────────────────────────────


def test_cambiar_de_modulo_conserva_la_seleccion_y_lo_escrito(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """Tabla 13, zona C: pasar por el tamaño de muestra no pierde las variables ni las medidas
    elegidas, y volver a él no pierde lo escrito."""
    pantalla.cargar_ejemplo("anexo_b1")
    descriptivos = pantalla.cliente.post(
        "/fragmentos/variables",
        data={"modulo": "descriptivos", "variables": "Puntaje", "medidas": ["media", "moda"]},
        headers=HX,
    )
    seleccion = por_id(analizar(descriptivos.text), "seleccion")
    formulario = muestreo.formulario(**_enviado(seleccion))
    formulario = muestreo.formulario(**{**_enviado(formulario), "margenError": "0.05"})
    assert formulario.buscar(lambda n: n.get("name") == "variables" and n.get("type") == "hidden")
    vuelta = pantalla.cliente.post(
        "/fragmentos/variables",
        data={**_enviado(formulario), "modulo": "descriptivos"},
        headers=HX,
    )
    raiz = analizar(vuelta.text)
    marcadas = {
        (str(n.get("name")), str(n.get("value")))
        for n in raiz.buscar(lambda n: n.get("type") == "checkbox" and "checked" in n.atributos)
    }
    assert marcadas == {("variables", "Puntaje"), ("medidas", "media"), ("medidas", "moda")}
    otra_vez = muestreo.formulario(**_enviado(por_id(raiz, "seleccion")))
    (margen,) = otra_vez.buscar(lambda n: n.get("name") == "margenError" and n.get("type") is None)
    assert margen.get("value") == "0.05"


# ─────────────────────────────── tomar s de una variable cargada (RF-MUE-10) ───────────────────────────────


def _botones_tomar(formulario: Nodo) -> list[Nodo]:
    return formulario.buscar(
        lambda n: n.etiqueta == "button" and n.get("name") == "tomarDesviacion"
    )


def _tomar(muestreo: Muestreo, formulario: Nodo, variable: str) -> Nodo:
    """Lo que hace «Tomar s de …» con un clic: envía el formulario, el módulo, el convenio vigente de
    la zona E y la variable, y la zona D vuelve con la s escrita. Devuelve la respuesta entera, con
    la región de estado que se sustituye fuera de banda."""
    (boton,) = [b for b in _botones_tomar(formulario) if b.get("value") == variable]
    assert (
        boton.get("type"),
        boton.get("hx-post"),
        boton.get("hx-target"),
        boton.get("hx-sync"),
    ) == (
        "button",
        "/fragmentos/variables",
        "#variables-contenido",
        "#variables-contenido:replace",
    )
    assert boton.get("hx-include") == (
        "#seleccion, #zona-modulos input[name='modulo']:checked, #convenio-vigente"
    )
    pantalla = muestreo.pantalla
    datos = {
        **_enviado(formulario),
        "modulo": "muestra",
        **pantalla.vigente,
        "tomarDesviacion": variable,
    }
    respuesta = pantalla.cliente.post("/fragmentos/variables", data=datos, headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    # HTMX devuelve el foco al elemento con el mismo identificador: el botón sigue ahí.
    assert por_id(raiz, str(boton.get("id"))).get("value") == variable
    return raiz


def _desviacion(raiz: Nodo) -> tuple[str, list[str]]:
    """Lo escrito en la desviación típica y lo que describe su campo: la procedencia y la ayuda."""
    (campo,) = raiz.buscar(lambda n: n.get("name") == "desviacionTipica" and n.get("type") is None)
    descripciones = [por_id(raiz, i).texto() for i in str(campo.get("aria-describedby")).split()]
    return str(campo.get("value")), descripciones


def _estado(raiz: Nodo) -> str:
    estado = por_id(raiz, "seleccion-estado")
    assert estado.get("hx-swap-oob") == "innerHTML"
    return estado.texto()


def _origen(base: str = "muestral", validos: int = 24) -> str:
    return _t(
        "muestra_origen", variable="Puntaje", base=_t(f"muestra_base_{base}"), validos=validos
    )


def test_con_el_anexo_b1_un_clic_escribe_la_s_de_puntaje_de_la_tabla_36(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """RF-MUE-10 y CU-07 4b: con el Anexo B.1 cargado y la media, se ofrece tomar s de Puntaje, la
    única métrica. Con seis decimales, lo escrito es la desviación típica muestral de la Tabla 36; su
    procedencia queda bajo el campo, y la tarjeta se calcula con ella."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.cambiar_convenio(decimales="6")
    formulario = muestreo.formulario(parametro="media", margenError="2")
    botones = _botones_tomar(formulario)
    assert [(b.get("value"), b.texto()) for b in botones] == [
        ("Puntaje", _t("muestra_tomar", variable="Puntaje"))
    ]
    (grupo,) = [n for n in botones[0].ancestros() if n.get("role") == "group"]
    assert nombre_accesible(formulario, grupo) == _t("muestra_tomar_titulo")

    raiz = _tomar(muestreo, formulario, "Puntaje")
    esperado = str(_con_decimales(float(TABLA_36["desv_tipica"]), 6))  # type: ignore[arg-type]
    valor, descripciones = _desviacion(raiz)
    assert valor == esperado == "13.244564"
    assert descripciones == [_origen(), _t("muestra_desviacion_ayuda")]
    assert _estado(raiz) == _t("muestra_tomada", valor=esperado, origen=_origen())

    muestreo.enviar(_enviado(por_id(raiz, "seleccion")))
    (tarjeta,) = pantalla.tarjetas
    assert _datos(tarjeta)["desviacion"] == esperado


def test_la_s_se_toma_con_la_base_y_los_decimales_del_convenio_vigente(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """Con los 3 decimales por defecto, la muestral de la Tabla 36 presentada; con la base poblacional,
    la poblacional, y su procedencia lo dice."""
    pantalla.cargar_ejemplo("anexo_b1")
    formulario = muestreo.formulario(parametro="media", margenError="2")
    raiz = _tomar(muestreo, formulario, "Puntaje")
    assert _desviacion(raiz) == (
        str(_con_decimales(float(TABLA_36["desv_tipica"]), 3)),  # type: ignore[arg-type]
        [_origen(), _t("muestra_desviacion_ayuda")],
    )

    pantalla.cambiar_convenio(baseVarianza="poblacional")
    raiz = _tomar(muestreo, por_id(raiz, "seleccion"), "Puntaje")
    assert _desviacion(raiz) == (
        str(_con_decimales(TABLA_36_POBLACIONAL["desv_tipica"], 3)),
        [_origen("poblacional"), _t("muestra_desviacion_ayuda")],
    )


def test_sin_datos_no_se_ofrece_tomar_s(pantalla: Pantalla, muestreo: Muestreo) -> None:
    """Sin datos cargados no hay de dónde tomarla; si llega igualmente, no escribe nada y lo dice."""
    formulario = muestreo.formulario(parametro="media", margenError="2")
    assert _botones_tomar(formulario) == []
    datos = {
        **_enviado(formulario),
        "modulo": "muestra",
        **pantalla.vigente,
        "tomarDesviacion": "Puntaje",
    }
    respuesta = pantalla.cliente.post("/fragmentos/variables", data=datos, headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    assert _desviacion(raiz) == ("", [_t("muestra_desviacion_ayuda")])
    assert _estado(raiz) == _t("muestra_tomar_no_disponible", variable="Puntaje")
    # Un convenio vigente que no llega no se sustituye por el de la Tabla 17: se rechaza.
    sin_convenio = {**_enviado(formulario), "modulo": "muestra", "tomarDesviacion": "Puntaje"}
    rechazo = pantalla.cliente.post("/fragmentos/variables", data=sin_convenio, headers=HX)
    assert rechazo.status_code == 422


def test_lo_tomado_se_conserva_al_cambiar_de_modulo(pantalla: Pantalla, muestreo: Muestreo) -> None:
    """Tabla 13, zona C: como el resto de lo escrito en el formulario, la s tomada y su procedencia
    viajan ocultas en la zona D de los demás módulos y vuelven a su campo."""
    pantalla.cargar_ejemplo("anexo_b1")
    raiz = _tomar(muestreo, muestreo.formulario(parametro="media", margenError="2"), "Puntaje")
    tomado = _desviacion(raiz)
    descriptivos = pantalla.cliente.post(
        "/fragmentos/variables",
        data={**_enviado(por_id(raiz, "seleccion")), "modulo": "descriptivos"},
        headers=HX,
    )
    assert descriptivos.status_code == 200, descriptivos.text
    oculto = por_id(analizar(descriptivos.text), "seleccion")
    ocultos = {
        str(n.get("name"))
        for n in oculto.buscar(lambda n: n.etiqueta == "input" and n.get("type") == "hidden")
    }
    assert {"desviacionTipica", "desviacionTipicaOrigen"} <= ocultos
    vuelta = muestreo.formulario(**_enviado(oculto))
    assert _desviacion(vuelta) == tomado


def test_si_cambian_los_datos_la_procedencia_se_retira_y_se_anuncia(
    pantalla: Pantalla, muestreo: Muestreo
) -> None:
    """La zona D se vuelve a pintar cuando la rejilla guarda un cambio (E-19). Si ese cambio altera
    Puntaje, la s escrita ya no es la suya: se queda escrita, pero sin procedencia, y se anuncia."""
    pantalla.cargar_ejemplo("anexo_b1")
    raiz = _tomar(muestreo, muestreo.formulario(parametro="media", margenError="2"), "Puntaje")
    valor, _ = _desviacion(raiz)
    pantalla.editar_celda(fila=9, columna=1, valor="52")
    # Lo que envía la zona D con «datos-cambiados»: el formulario y el módulo.
    respuesta = pantalla.cliente.post(
        "/fragmentos/variables",
        data={**_enviado(por_id(raiz, "seleccion")), "modulo": "muestra"},
        headers=HX,
    )
    assert respuesta.status_code == 200, respuesta.text
    despues = analizar(respuesta.text)
    assert _desviacion(despues) == (valor, [_t("muestra_desviacion_ayuda")])
    assert _estado(despues) == _t("muestra_origen_retirado", variable="Puntaje")
    assert not despues.buscar(lambda n: n.get("name") == "desviacionTipicaOrigen")
