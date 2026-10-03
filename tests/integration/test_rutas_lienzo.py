"""Lienzo de resultados de la zona F sobre MongoDB: la prueba de interfaz del E-20.

Tabla 13 (zona F), RF-CAL-09, RF-IUS-05, RNF-FIA-03 y el caso de uso CU-04, con el recálculo del
flujo 6a que el E-19 dejó preparado. Cada prueba es un navegador que habla con la pantalla como lo
hace HTMX: carga el Anexo B.1 con el botón de ejemplos de la rejilla, elige en la zona D y pide
tarjetas, envía el convenio vigente que guarda la zona E y las recetas de las tarjetas que tiene
pintadas, y lee el HTML que vuelve.

El criterio de cierre está aquí: diez tarjetas conviven en el lienzo, el fallo simulado de una
medida no afecta a las demás y los valores mostrados coinciden con la Tabla 36.

**Las diez medidas de prioridad A.** La guía dice «diez»; la Tabla 16 marca con prioridad A
once claves: media, mediana, moda, varianza, desviación típica, mínimo, máximo, rango y los tres
cuartiles. Se piden las once, que cubren cualquier forma de contar diez.

Los valores se transcriben de la ERS v1.3, sin importarlos de la aplicación, y se comparan con
los decimales del convenio vigente, que son los que muestra la pantalla.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
from collections.abc import Iterator, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure

from app.api.analyses import register_analysis
from app.config import Settings
from app.main import create_app
from app.pages import canvas
from app.resources import text
from app.services import analyses
from app.services.chart_images import PLOTLY_JS
from app.services.datasets import typed_columns
from arbol_html import Nodo, analizar, nombre_accesible, por_id
from core.analysis import request_measure
from core.catalog import measure_info
from core.models import CalcOptions, QuantileType, VarianceBasis
from core.version import ENGINE_VERSION

pytestmark = pytest.mark.integration

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 5000,
    "CE_MAX_MB_ARCHIVO": 10,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

HX = {"HX-Request": "true"}
Json = dict[str, Any]

PRIORIDAD_A = ("media", "mediana", "moda", "varianza", "desv_tipica", "minimo", "maximo", "rango", "q1", "q2", "q3")  # fmt: skip

# Tabla 35, casos 1 a 24: el puntaje de cada estudiante, en el orden de las filas.
PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip

# Tabla 36, con el convenio por defecto: muestral (n − 1) y cuartiles de tipo 7.
TABLA_36: dict[str, float | list[float]] = {
    "media": 74.125000, "mediana": 73.500000, "moda": [68], "varianza": 175.418478,
    "desv_tipica": 13.244564, "minimo": 32, "maximo": 95, "rango": 63, "q1": 68.000000,
    "q2": 73.500000, "q3": 83.500000,
}  # fmt: skip
TABLA_36_POBLACIONAL = {"varianza": 168.109375, "desv_tipica": 12.965700}
TABLA_36_TIPO_6 = {"q1": 68.000000, "q3": 84.500000}

# Tabla 38: intervalo, marca, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_38 = [
    ("[30, 45)", "37.500", "1", "0.0417", "1", "0.0417"),
    ("[45, 60)", "52.500", "1", "0.0417", "2", "0.0833"),
    ("[60, 75)", "67.500", "11", "0.4583", "13", "0.5417"),
    ("[75, 90)", "82.500", "8", "0.3333", "21", "0.8750"),
    ("[90, 105]", "97.500", "3", "0.1250", "24", "1.0000"),
]

# Tabla 39: categoría, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_39 = [
    ("Administración", "8", "0.3333", "8", "0.3333"),
    ("Filosofía", "6", "0.2500", "14", "0.5833"),
    ("Ciencia y Tecnología", "5", "0.2083", "19", "0.7917"),
    ("Medicina", "3", "0.1250", "22", "0.9167"),
    ("Diseño", "2", "0.0833", "24", "1.0000"),
]


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _con_decimales(valor: float, decimales: int = 3) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


def _campos(nodo: Nodo) -> dict[str, str]:
    return {
        str(n.get("name")): str(n.get("value") or "")
        for n in nodo.buscar(lambda n: n.etiqueta == "input" and n.get("name") is not None)
    }


def _clases(nodo: Nodo) -> set[str]:
    return set(str(nodo.get("class") or "").split())


def _t_medida(clave: str) -> str:
    """El nombre de una medida en el catálogo, que es el del núcleo mientras nadie lo edite."""
    return measure_info(clave).label


def _espacios(texto: str) -> str:
    """Un texto con los espacios como los lee ``Nodo.texto``: uno entre palabras."""
    return re.sub(r"\s+", " ", texto).strip()


# ─────────────────────────────── cómo habla la pantalla ───────────────────────────────


class Pantalla:
    """Un navegador con la pantalla de trabajo abierta: lo que tiene pintado y cómo lo pide."""

    def __init__(self, cliente: TestClient) -> None:
        self.cliente = cliente
        raiz = self.recargar()
        self.vigente = _campos(por_id(raiz, "convenio-vigente"))
        self.tarjetas: list[Nodo] = []
        self.estado = ""

    def recargar(self) -> Nodo:
        respuesta = self.cliente.get("/")
        assert respuesta.status_code == 200, respuesta.text
        return analizar(respuesta.text)

    # La rejilla (zona B) y la zona E, con las rutas del E-18 y del E-19.

    def cargar_ejemplo(self, clave: str) -> None:
        estado = _campos(por_id(self.recargar(), "rejilla-estado"))
        respuesta = self.cliente.post(
            "/fragmentos/rejilla/ejemplo", data={**estado, "ejemplo": clave}, headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        formularios = analizar(respuesta.text).buscar(lambda n: n.etiqueta == "form")
        if formularios:
            # Sobre datos, la rejilla pide confirmación; el formulario viaja con su estado.
            (formulario,) = formularios
            respuesta = self.cliente.post(
                str(formulario.get("hx-post")),
                data={**estado, **_campos(formulario)},
                headers=HX,
            )
            assert respuesta.status_code == 200, respuesta.text
        assert respuesta.headers.get("hx-trigger") == "datos-cambiados"

    def editar_celda(self, fila: int, columna: int, valor: str) -> None:
        estado = _campos(por_id(self.recargar(), "rejilla-estado"))
        respuesta = self.cliente.post(
            "/fragmentos/rejilla/celda",
            data={**estado, "fila": str(fila), "columna": str(columna), "valor": valor},
            headers=HX,
        )
        assert respuesta.status_code == 200, respuesta.text
        assert respuesta.headers.get("hx-trigger") == "datos-cambiados"

    def cambiar_convenio(self, **cambios: str) -> Any:
        """Lo que hace el panel de convenios: pide el resumen y, si vale, cambia el vigente."""
        respuesta = self.cliente.get(
            "/fragmentos/convenio", params={**self.vigente, **cambios}, headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        vigentes = analizar(respuesta.text).buscar(lambda n: n.get("id") == "convenio-vigente")
        if vigentes:
            (vigente,) = vigentes
            assert vigente.get("hx-swap-oob") == "true"
            self.vigente = _campos(vigente)
        return respuesta

    # El lienzo (zona F).

    def recetas(self) -> list[str]:
        return [
            str(n.get("value"))
            for tarjeta in self.tarjetas
            for n in tarjeta.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "receta")
        ]

    def _leer_estado(self, raiz: Nodo) -> None:
        estados = raiz.buscar(lambda n: n.get("id") == "lienzo-estado")
        if estados:
            (estado,) = estados
            assert estado.get("hx-swap-oob") == "innerHTML"
            self.estado = estado.texto()

    def calcular(
        self,
        modulo: str,
        variables: Sequence[str],
        medidas: Sequence[str] = (),
        percentiles: str = "",
        *,
        graficos: Sequence[str] = (),
        agrupar: bool = False,
        orden: str | None = None,
        variable_orden: str | None = None,
        pruebas: Sequence[str] = (),
    ) -> Any:
        datos = {
            "modulo": modulo,
            "variables": list(variables),
            "medidas": list(medidas),
            "percentiles": percentiles,
            "graficos": list(graficos),
            "pruebas": list(pruebas),
            **({"agruparEnIntervalos": "true"} if agrupar else {}),
            **({} if orden is None else {"criterioOrden": orden}),
            **({} if variable_orden is None else {"variableOrden": variable_orden}),
            **self.vigente,
            "receta": self.recetas(),
        }
        respuesta = self.cliente.post("/fragmentos/tarjetas", data=datos, headers=HX)
        assert respuesta.status_code == 200, respuesta.text
        raiz = analizar(respuesta.text)
        self._leer_estado(raiz)
        nuevas = _tarjetas(raiz)
        if respuesta.headers.get("hx-reswap") == "none":
            assert nuevas == []
        else:
            (nueva,) = nuevas
            self.tarjetas.insert(0, nueva)
        return respuesta

    def recalcular(self, motivo: str) -> Any:
        datos = {"motivo": motivo, **self.vigente, "receta": self.recetas()}
        respuesta = self.cliente.post("/fragmentos/tarjetas/recalcular", data=datos, headers=HX)
        assert respuesta.status_code in {200, 204}, respuesta.text
        if respuesta.status_code == 200:
            raiz = analizar(respuesta.text)
            self._leer_estado(raiz)
            if respuesta.headers.get("hx-reswap") != "none":
                self.tarjetas = _tarjetas(raiz)
        return respuesta

    def cerrar(self, tarjeta: Nodo) -> Any:
        (boton,) = tarjeta.buscar(
            lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/tarjetas/cerrar"
        )
        assert (boton.get("hx-include"), boton.get("hx-target"), boton.get("hx-swap")) == (
            "closest .tarjeta",
            "closest .tarjeta",
            "delete",
        )
        respuesta = self.cliente.post(
            "/fragmentos/tarjetas/cerrar", data=_campos(tarjeta), headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        self._leer_estado(analizar(respuesta.text))
        self.tarjetas = [t for t in self.tarjetas if t.get("id") != tarjeta.get("id")]
        return respuesta

    def explicacion(self, tarjeta: Nodo, clave: str, variable: str = "Puntaje") -> Nodo:
        """Lo que carga el panel de un resultado al abrirse."""
        fila = _fila(tarjeta, variable, clave)
        (boton,) = fila.buscar(
            lambda n: n.etiqueta == "button" and n.get("popovertarget") is not None
        )
        panel = por_id(tarjeta, str(boton.get("popovertarget")))
        assert panel.get("popover") is not None
        assert (panel.get("hx-trigger"), panel.get("hx-get")) == (
            "toggle once",
            "/fragmentos/tarjetas/explicacion",
        )
        respuesta = self.cliente.get(
            str(panel.get("hx-get")), params=json.loads(str(panel.get("hx-vals"))), headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        return analizar(respuesta.text)

    # Las figuras de una tarjeta de gráficos (E-21).

    def ajustar(self, tarjeta: Nodo, formulario: Nodo, **cambios: str) -> Any:
        """Lo que envía un formulario de una figura: sus campos, la receta y el convenio vigente."""
        n = _numero(tarjeta)
        assert (
            formulario.get("hx-post"),
            formulario.get("hx-target"),
            formulario.get("hx-swap"),
            formulario.get("hx-include"),
            formulario.get("hx-sync"),
        ) == (
            "/fragmentos/tarjetas/ajustar",
            f"#tarjeta-{n}",
            "outerHTML",
            f"#tarjeta-{n}-receta, #convenio-vigente",
            "#zona-resultados:queue all",
        )
        receta = por_id(tarjeta, f"tarjeta-{n}-receta")
        datos = {
            **self.vigente,
            "receta": str(receta.get("value")),
            **_campos(formulario),
            **cambios,
        }
        respuesta = self.cliente.post("/fragmentos/tarjetas/ajustar", data=datos, headers=HX)
        assert respuesta.status_code == 200, respuesta.text
        raiz = analizar(respuesta.text)
        self._leer_estado(raiz)
        if respuesta.headers.get("hx-reswap") != "none":
            (nueva,) = _tarjetas(raiz)
            assert nueva.get("id") == tarjeta.get("id")
            self.tarjetas = [nueva if t.get("id") == nueva.get("id") else t for t in self.tarjetas]
        return respuesta

    def grafico(self, **campos: Any) -> Json:
        """El gráfico que da ``POST /api/v1/charts`` para lo mismo, con el conjunto de la rejilla."""
        conjunto = por_id(self.recargar(), "rejilla-estado").get("data-conjunto")
        respuesta = self.cliente.post("/api/v1/charts", json={"conjuntoId": conjunto, **campos})
        assert respuesta.status_code == 200, respuesta.text
        grafico: Json = respuesta.json()
        return grafico


def _tarjetas(raiz: Nodo) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta == "article" and "tarjeta" in _clases(n))


def _numero(tarjeta: Nodo) -> int:
    return int(str(tarjeta.get("id")).removeprefix("tarjeta-"))


def _bloque(tarjeta: Nodo, variable: str) -> Nodo:
    (bloque,) = tarjeta.buscar(lambda n: n.get("data-variable") == variable)
    return bloque


def _fila(tarjeta: Nodo, variable: str, clave: str, orden: str | None = None) -> Nodo:
    (fila,) = _bloque(tarjeta, variable).buscar(
        lambda n: (
            n.etiqueta == "tr"
            and n.get("data-clave") == clave
            and (orden is None or n.get("data-orden") == orden)
        )
    )
    return fila


def _valor(tarjeta: Nodo, variable: str, clave: str) -> str:
    (numero,) = _fila(tarjeta, variable, clave).buscar(lambda n: "medidas__numero" in _clases(n))
    return numero.texto()


def _convenio(tarjeta: Nodo) -> str:
    (convenio,) = tarjeta.buscar(lambda n: "tarjeta__convenio" in _clases(n))
    return convenio.texto()


def _aviso(tarjeta: Nodo) -> str | None:
    avisos = tarjeta.buscar(lambda n: "tarjeta__aviso" in _clases(n))
    return avisos[0].texto() if avisos else None


def _coincide_con_la_tabla_36(
    mostrado: str, esperado: float | list[float], decimales: int = 3
) -> bool:
    if isinstance(esperado, list):
        return [Decimal(parte) for parte in mostrado.split("; ")] == [
            _con_decimales(valor, decimales) for valor in esperado
        ]
    return Decimal(mostrado) == _con_decimales(esperado, decimales)


@pytest.fixture
def navegador(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base}
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        yield cliente


@pytest.fixture
def pantalla(navegador: TestClient) -> Pantalla:
    """La pantalla con el Anexo B.1 cargado desde el botón de ejemplos de la rejilla."""
    pantalla = Pantalla(navegador)
    pantalla.cargar_ejemplo("anexo_b1")
    return pantalla


# ─────────────────────────────── criterio de cierre ───────────────────────────────


def test_criterio_de_cierre_las_tarjetas_conviven_y_sus_valores_son_los_de_la_tabla_36(
    pantalla: Pantalla,
) -> None:
    """Una tarjeta por cada medida de prioridad A, sin que ninguna borre las anteriores."""
    for clave in PRIORIDAD_A:
        pantalla.calcular("descriptivos", ["Puntaje"], [clave])
        titulo = _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje")
        assert pantalla.estado == _t("lienzo_tarjeta_anadida", titulo=titulo)

    assert len(pantalla.tarjetas) == len(PRIORIDAD_A) >= 10
    assert [_numero(t) for t in pantalla.tarjetas] == list(range(len(PRIORIDAD_A), 0, -1))
    convenio = CalcOptions().describe()
    for tarjeta, clave in zip(reversed(pantalla.tarjetas), PRIORIDAD_A, strict=True):
        mostrado = _valor(tarjeta, "Puntaje", clave)
        assert _coincide_con_la_tabla_36(mostrado, TABLA_36[clave]), (clave, mostrado)
        assert convenio in _convenio(tarjeta)
        recuentos = _bloque(tarjeta, "Puntaje").buscar(lambda n: "tarjeta__recuentos" in _clases(n))
        assert [r.texto() for r in recuentos] == [
            _t("tarjeta_recuentos", escala=_t("escala_metrica"), validos=24, omitidos=0)
        ]
        # Su propio acceso a la explicación y su propio cierre (Tabla 13, zona F).
        assert _fila(tarjeta, "Puntaje", clave).buscar(lambda n: n.get("popovertarget") is not None)
        assert tarjeta.buscar(lambda n: n.get("hx-post") == "/fragmentos/tarjetas/cerrar")


def test_una_tarjeta_con_las_medidas_de_prioridad_a_da_la_tabla_36(pantalla: Pantalla) -> None:
    """RF-CAL-02: varias medidas a la vez, en una sola tarjeta."""
    pantalla.calcular("descriptivos", ["Puntaje"], PRIORIDAD_A)
    (tarjeta,) = pantalla.tarjetas
    filas = _bloque(tarjeta, "Puntaje").buscar(
        lambda n: n.etiqueta == "tr" and n.get("data-clave") is not None
    )
    assert [fila.get("data-clave") for fila in filas] == list(PRIORIDAD_A)
    for clave, esperado in TABLA_36.items():
        assert _coincide_con_la_tabla_36(_valor(tarjeta, "Puntaje", clave), esperado), clave


def test_con_varias_variables_la_tarjeta_lleva_una_tabla_de_medidas_por_variable(
    pantalla: Pantalla,
) -> None:
    """RF-CAL-02 con PR-3: de lo pedido se calcula lo que admiten todas las elegidas (E-19)."""
    pantalla.calcular("descriptivos", ["Puntaje", "Facultad"], ["media", "moda"])
    (tarjeta,) = pantalla.tarjetas
    bloques = tarjeta.buscar(lambda n: n.get("data-variable") is not None)
    assert [bloque.get("data-variable") for bloque in bloques] == ["Puntaje", "Facultad"]
    for bloque in bloques:
        (tabla,) = bloque.buscar(lambda n: n.etiqueta == "table")
        filas = tabla.buscar(lambda n: n.etiqueta == "tr" and n.get("data-clave") is not None)
        assert [fila.get("data-clave") for fila in filas] == ["moda"]
    assert _valor(tarjeta, "Puntaje", "moda") == "68"
    assert _valor(tarjeta, "Facultad", "moda") == "Administración"
    titulo = _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje, Facultad")
    assert titulo in tarjeta.texto()


def test_el_fallo_simulado_de_una_medida_no_afecta_a_las_demas(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-FIA-03 y CU-04 E2: la fallida se señala sola, con el identificador de la petición."""

    def falla_la_media(clave: str, *args: Any, **kwargs: Any) -> Any:
        if clave == "media":
            raise ZeroDivisionError("simulado")
        return request_measure(clave, *args, **kwargs)

    monkeypatch.setattr(analyses, "request_measure", falla_la_media)
    respuesta = pantalla.calcular("descriptivos", ["Puntaje"], PRIORIDAD_A)
    (tarjeta,) = pantalla.tarjetas

    media = _fila(tarjeta, "Puntaje", "media")
    assert "medidas__fila--fallida" in _clases(media)
    assert media.buscar(lambda n: "medidas__numero" in _clases(n)) == []
    identificador = respuesta.headers["x-request-id"]
    assert _t("resultado_fallida") in media.texto() and identificador in media.texto()
    for clave, esperado in TABLA_36.items():
        if clave != "media":
            assert _coincide_con_la_tabla_36(_valor(tarjeta, "Puntaje", clave), esperado), clave


def test_la_tarjeta_muestra_exactamente_lo_que_presenta_la_interfaz_de_programacion(
    pantalla: Pantalla,
) -> None:
    """RF-OUT-05: una sola presentación para la pantalla, la interfaz y las exportaciones."""
    pantalla.calcular("descriptivos", ["Puntaje"], PRIORIDAD_A)
    (tarjeta,) = pantalla.tarjetas
    conjunto = por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")
    respuesta = pantalla.cliente.post(
        "/api/v1/analyses",
        json={"conjuntoId": conjunto, "variables": ["Puntaje"], "medidas": list(PRIORIDAD_A)},
    )
    assert respuesta.status_code == 201, respuesta.text
    for resultado in respuesta.json()["variables"][0]["resultados"]:
        presentado = resultado["valorPresentado"]
        esperado = "; ".join(presentado) if isinstance(presentado, list) else presentado
        assert _valor(tarjeta, "Puntaje", resultado["clave"]) == esperado
    receta = json.loads(pantalla.recetas()[0])
    assert receta["analisis"] == respuesta.json()["id"]


# ─────────────────────────────── cada tarjeta ───────────────────────────────


def test_la_tarjeta_indica_su_convenio_su_motor_y_los_valores_validos_y_omitidos(
    pantalla: Pantalla,
) -> None:
    """RF-CAL-05 y RF-CAL-09, con el mismo convenio que el resumen permanente de la zona E."""
    pantalla.cargar_ejemplo("anexo_b8")
    pantalla.calcular("descriptivos", ["Satisfacción"], ["mediana", "moda"])
    (tarjeta,) = pantalla.tarjetas
    resumen = por_id(pantalla.recargar(), "convenio-resumen").texto()
    assert _convenio(tarjeta) == _t("tarjeta_convenio_aplicado", convenio=resumen)
    (recuentos,) = _bloque(tarjeta, "Satisfacción").buscar(
        lambda n: "tarjeta__recuentos" in _clases(n)
    )
    assert recuentos.texto() == _t(
        "tarjeta_recuentos", escala=_t("escala_ordinal"), validos=12, omitidos=1
    )
    (motor,) = tarjeta.buscar(lambda n: "tarjeta__motor" in _clases(n))
    assert motor.texto() == _t("tarjeta_motor", version=ENGINE_VERSION)


def test_la_tarjeta_es_una_region_con_nombre_y_su_cierre_dice_que_cierra(
    pantalla: Pantalla,
) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    (tarjeta,) = pantalla.tarjetas
    raiz = Nodo("#documento", {}, None)
    raiz.hijos.append(tarjeta)
    titulo = _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje")
    assert nombre_accesible(raiz, tarjeta) == titulo
    (cerrar,) = tarjeta.buscar(lambda n: n.get("hx-post") == "/fragmentos/tarjetas/cerrar")
    assert nombre_accesible(raiz, cerrar) == _t("tarjeta_cerrar_nombre", titulo=titulo)
    assert nombre_accesible(raiz, cerrar).startswith(cerrar.texto())
    assert cerrar.get("hx-sync") == "#zona-resultados:queue all"


def test_cerrar_una_tarjeta_solo_quita_esa_y_lo_anuncia(pantalla: Pantalla) -> None:
    """Tabla 13: cada tarjeta puede cerrarse individualmente. El foco no se pierde."""
    for clave in ("media", "mediana", "moda"):
        pantalla.calcular("descriptivos", ["Puntaje"], [clave])
    mediana = pantalla.tarjetas[1]
    respuesta = pantalla.cerrar(mediana)

    titulo = _t("tarjeta_titulo", modulo=_t("modulo_descriptivos"), variables="Puntaje")
    assert pantalla.estado == _t("lienzo_tarjeta_cerrada", titulo=titulo)
    (encabezado,) = analizar(respuesta.text).buscar(lambda n: n.get("id") == "resultados-titulo")
    assert (encabezado.get("hx-swap-oob"), encabezado.get("tabindex")) == ("true", "-1")
    assert "autofocus" in encabezado.atributos
    assert [_numero(t) for t in pantalla.tarjetas] == [3, 1]

    # La siguiente tarjeta no reutiliza el número de la cerrada.
    pantalla.calcular("descriptivos", ["Puntaje"], ["q1"])
    assert [_numero(t) for t in pantalla.tarjetas] == [4, 3, 1]


def test_cada_resultado_abre_su_explicacion_con_la_del_analisis_registrado(
    pantalla: Pantalla,
) -> None:
    """RF-EXP-01: un acceso junto a cada resultado, y el panel con lo que se calculó."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "q3"])
    (tarjeta,) = pantalla.tarjetas
    raiz = Nodo("#documento", {}, None)
    raiz.hijos.append(tarjeta)
    (boton,) = _fila(tarjeta, "Puntaje", "q3").buscar(lambda n: n.get("popovertarget") is not None)
    assert nombre_accesible(raiz, boton).startswith(boton.texto())
    panel = por_id(tarjeta, str(boton.get("popovertarget")))
    assert panel.get("role") == "dialog" and panel.get("aria-label")
    assert panel.buscar(
        lambda n: (
            n.get("popovertarget") == panel.get("id") and n.get("popovertargetaction") == "hide"
        )
    )

    explicacion = pantalla.explicacion(tarjeta, "q3")
    receta = json.loads(pantalla.recetas()[0])
    guardado = pantalla.cliente.get(f"/api/v1/analyses/{receta['analisis']}")
    assert guardado.status_code == 200, guardado.text
    q3 = guardado.json()["variables"][0]["resultados"][1]
    texto = explicacion.texto()
    for campo in ("definicion", "convenio", "sustitucion", "referencia", "alternativa"):
        assert _espacios(q3["explicacion"][campo]) in texto, campo
    assert q3["valorPresentado"] in texto
    (formula,) = explicacion.buscar(lambda n: n.etiqueta == "code")
    assert formula.texto() == _espacios(q3["explicacion"]["formulaLatex"])


# ─────────────────────── el panel «¿Cómo se calculó?» (E-22) ───────────────────────


def _panel(pantalla: Pantalla, clave: str, variable: str = "Puntaje") -> Nodo:
    (tarjeta,) = pantalla.tarjetas
    return pantalla.explicacion(tarjeta, clave, variable)


def _definiciones(panel: Nodo) -> dict[str, str]:
    """Lo que muestra el panel, por el nombre de cada apartado."""
    nombres = [n.texto() for n in panel.buscar(lambda n: n.etiqueta == "dt")]
    valores = [n.texto() for n in panel.buscar(lambda n: n.etiqueta == "dd")]
    return dict(zip(nombres, valores, strict=True))


def test_el_panel_muestra_los_siete_apartados_del_caso_de_uso(pantalla: Pantalla) -> None:
    """CU-08 y RF-EXP-02: nombre, definición, fórmula, convenio, sustitución, resultado,
    referencia y lo que daría el convenio alternativo."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["q3"])
    panel = _panel(pantalla, "q3")
    apartados = _definiciones(panel)
    assert apartados[_t("explicacion_medida")] == measure_info("q3").label
    assert apartados[_t("explicacion_definicion")] == _espacios(measure_info("q3").definition)
    assert apartados[_t("explicacion_resultado")] == "83.500"
    assert "84.5" in apartados[_t("explicacion_alternativa")]
    assert apartados[_t("explicacion_referencia")] == measure_info("q3").reference
    for clave in ("explicacion_formula", "explicacion_convenio", "explicacion_sustitucion"):
        assert _t(clave) in apartados


def test_la_formula_se_representa_en_notacion_matematica(pantalla: Pantalla) -> None:
    """RF-EXP-02: MathML del servidor, sin JavaScript, y el LaTeX al lado para copiarlo."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    panel = _panel(pantalla, "media")
    (formula,) = panel.buscar(lambda n: n.etiqueta == "math")
    assert formula.get("display") == "block"
    assert formula.buscar(lambda n: n.etiqueta == "mfrac")
    assert "∑" in formula.texto()
    # El LaTeX sigue a mano, para reproducir el cálculo en otra herramienta (CU-08).
    (latex,) = panel.buscar(lambda n: n.etiqueta == "code")
    assert latex.texto() == _espacios(r"\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i")


def test_el_tercer_cuartil_muestra_donde_cae_y_entre_que_valores(pantalla: Pantalla) -> None:
    """La comprobación de sentido del E-22: h = 18.25 entre x₍18₎ y x₍19₎, y 84.5 con el tipo 6."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["q3"])
    apartados = _definiciones(_panel(pantalla, "q3"))
    assert apartados[_t("explicacion_posicion")] == _t(
        "explicacion_posicion_valor", posicion="18.25"
    )
    interpolados = apartados[_t("explicacion_valores_interpolados")]
    assert "x₍18₎ = 83" in interpolados and "x₍19₎ = 85" in interpolados
    assert apartados[_t("explicacion_fraccion")] == "0.25"
    assert "84.5" in apartados[_t("explicacion_alternativa")]


def test_tres_medidas_se_reproducen_con_lo_que_muestra_el_panel(pantalla: Pantalla) -> None:
    """El criterio de cierre del E-22, automatizado: con los números del panel, y solo con ellos,
    se llega a la media, a la varianza y al tercer cuartil del Anexo B."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "varianza", "q3"])

    media = _definiciones(_panel(pantalla, "media"))
    division = re.search(r"= ([\d.]+) / (\d+) = ", media[_t("explicacion_sustitucion")])
    assert division is not None, media[_t("explicacion_sustitucion")]
    suma, casos = division.groups()
    assert Decimal(suma) / Decimal(casos) == Decimal(media[_t("explicacion_resultado")])

    varianza = _definiciones(_panel(pantalla, "varianza"))
    cociente = re.search(r"s² = ([\d.]+) / (\d+) = ", varianza[_t("explicacion_sustitucion")])
    assert cociente is not None, varianza[_t("explicacion_sustitucion")]
    cuadrados, grados = cociente.groups()
    a_mano = (Decimal(cuadrados) / Decimal(grados)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )
    assert a_mano == Decimal(varianza[_t("explicacion_resultado")])

    q3 = _definiciones(_panel(pantalla, "q3"))
    interpolados = re.findall(r"= (-?[\d.]+)", q3[_t("explicacion_valores_interpolados")])
    inferior, superior = (Decimal(valor) for valor in interpolados)
    fraccion = Decimal(q3[_t("explicacion_fraccion")])
    assert inferior + fraccion * (superior - inferior) == Decimal(q3[_t("explicacion_resultado")])


def test_un_cuartil_ordinal_muestra_su_frecuencia_acumulada_y_su_limite(
    navegador: TestClient,
) -> None:
    """RF-EXP-04 en escala ordinal, con el Anexo B.8."""
    pantalla = Pantalla(navegador)
    pantalla.cargar_ejemplo("anexo_b8")
    pantalla.calcular("descriptivos", ["Satisfacción"], ["q1"])
    apartados = _definiciones(_panel(pantalla, "q1", "Satisfacción"))
    assert apartados[_t("explicacion_posicion_ordinal")] == "3"
    assert "«Baja»" in apartados[_t("explicacion_categoria_alcanza")]
    assert apartados[_t("explicacion_limite")] == _t(
        "explicacion_limite_valor", categoria="Baja", siguiente="Media"
    )


def test_el_panel_muestra_lo_que_el_administrador_edita_en_el_catalogo(
    pantalla: Pantalla, mongo_uri: str, nombre_base: str
) -> None:
    """RF-EXP-06: nombre, definición y referencia viven en la base de datos."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    with cliente:
        cliente[nombre_base]["catalogo_estadisticos"].update_one(
            {"clave": "media"},
            {"$set": {"definicion": "La definición que escribió el administrador."}},
        )
    apartados = _definiciones(_panel(pantalla, "media"))
    assert apartados[_t("explicacion_definicion")] == "La definición que escribió el administrador."
    # Lo que depende del cálculo no se toca.
    assert apartados[_t("explicacion_resultado")] == "74.125"


def test_una_explicacion_que_ya_no_existe_lo_dice(pantalla: Pantalla) -> None:
    respuesta = pantalla.cliente.get(
        "/fragmentos/tarjetas/explicacion",
        params={"analisis": "0123456789abcdef01234567", "variable": 0, "resultado": 0},
        headers=HX,
    )
    assert respuesta.status_code == 200
    assert analizar(respuesta.text).texto() == _t("explicacion_no_disponible")


def test_el_percentil_se_calcula_con_sus_ordenes_y_se_nombra_con_ellos(pantalla: Pantalla) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], ["percentil"], percentiles="25; 62,5")
    (tarjeta,) = pantalla.tarjetas
    fila = _fila(tarjeta, "Puntaje", "percentil", orden="62.5")
    (numero,) = fila.buscar(lambda n: "medidas__numero" in _clases(n))
    assert numero.texto() == "77.750"
    assert _t("medida_con_orden", etiqueta="Percentil", orden="62.5") in fila.texto()


def test_las_frecuencias_de_puntaje_y_facultad_son_las_de_las_tablas_38_y_39(
    pantalla: Pantalla,
) -> None:
    """Tabla 13: el lienzo también apila tablas de frecuencia (Anexo B.4 y B.5)."""
    pantalla.calcular("frecuencias", ["Puntaje", "Facultad"])
    (tarjeta,) = pantalla.tarjetas
    assert _t("tarjeta_titulo", modulo=_t("modulo_frecuencias"), variables="Puntaje, Facultad") in (
        tarjeta.texto()
    )

    def filas(variable: str) -> list[list[str]]:
        (tabla,) = _bloque(tarjeta, variable).buscar(lambda n: "frecuencias" in _clases(n))
        (cuerpo,) = tabla.buscar(lambda n: n.etiqueta == "tbody")
        return [
            [celda.texto() for celda in fila.buscar(lambda n: n.etiqueta in {"th", "td"})]
            for fila in cuerpo.buscar(lambda n: n.etiqueta == "tr")
        ]

    assert filas("Puntaje") == [list(fila) for fila in TABLA_38]
    assert filas("Facultad") == [list(fila) for fila in TABLA_39]
    (nota,) = _bloque(tarjeta, "Facultad").buscar(lambda n: "frecuencias__nota" in _clases(n))
    assert nota.texto() and _bloque(tarjeta, "Facultad").texto().count(nota.texto()) == 1


def test_la_tabla_por_intervalos_dice_junto_a_ella_como_se_cierran_y_que_son_sus_filas(
    pantalla: Pantalla,
) -> None:
    """RF-FRE-01, RF-FRE-05 y decisión 14: «Intervalo» o «Categoría», y el criterio de cierre."""
    pantalla.calcular("frecuencias", ["Puntaje", "Facultad"])
    (tarjeta,) = pantalla.tarjetas

    def cabecera(bloque: Nodo) -> str:
        (thead,) = bloque.buscar(lambda n: n.etiqueta == "thead")
        return thead.buscar(lambda n: n.etiqueta == "th")[0].texto()

    puntaje = _bloque(tarjeta, "Puntaje")
    (tabla,) = puntaje.buscar(lambda n: n.etiqueta == "table")
    (cierre,) = puntaje.buscar(lambda n: "frecuencias__cierre" in _clases(n))
    assert cierre.texto() == _t("frecuencias_cierre")
    assert tabla.get("aria-describedby") == cierre.get("id")
    assert cabecera(puntaje) == _t("frecuencias_intervalo")
    facultad = _bloque(tarjeta, "Facultad")
    assert facultad.buscar(lambda n: "frecuencias__cierre" in _clases(n)) == []
    assert cabecera(facultad) == _t("frecuencias_categoria")


def test_el_acceso_que_sigue_a_una_tabla_de_frecuencias_abre_su_explicacion_con_su_resultado(
    pantalla: Pantalla,
) -> None:
    """RF-EXP-01 y RF-EXP-02: junto a cada tabla, su acceso; el panel, con lo que resulta de ella."""
    pantalla.calcular("frecuencias", ["Puntaje", "Facultad"])
    (tarjeta,) = pantalla.tarjetas
    raiz = Nodo("#documento", {}, None)
    raiz.hijos.append(tarjeta)
    receta = json.loads(pantalla.recetas()[0])
    guardado = pantalla.cliente.get(f"/api/v1/analyses/{receta['analisis']}")
    assert guardado.status_code == 200, guardado.text
    esperados = {
        "Puntaje": _t(
            "explicacion_resultado_intervalos",
            clases=_t("explicacion_clases", n=5),
            amplitud="15",
            desde="30",
            casos=_t("explicacion_casos", n=24),
            frecuencias="; ".join(f"{clase}: {fi}" for clase, _, fi, *_ in TABLA_38),
        ),
        "Facultad": _t(
            "explicacion_resultado_valores",
            clases=_t("explicacion_clases", n=5),
            casos=_t("explicacion_casos", n=24),
            frecuencias="; ".join(f"{categoria}: {fi}" for categoria, fi, *_ in TABLA_39),
        ),
    }
    for posicion, (variable, resultado) in enumerate(esperados.items()):
        elementos = list(_bloque(tarjeta, variable).elementos())
        (tabla,) = [n for n in elementos if n.etiqueta == "table"]
        (boton,) = [n for n in elementos if n.get("popovertarget") is not None]
        assert elementos.index(tabla) < elementos.index(boton)
        assert nombre_accesible(raiz, boton) == _t(
            "como_se_calculo_nombre", medida=_t_medida("tabla_frecuencias"), variable=variable
        )
        panel = por_id(tarjeta, str(boton.get("popovertarget")))
        assert (panel.get("hx-trigger"), panel.get("hx-get")) == (
            "toggle once",
            "/fragmentos/tarjetas/explicacion",
        )
        respuesta = pantalla.cliente.get(
            str(panel.get("hx-get")), params=json.loads(str(panel.get("hx-vals"))), headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        apartados = _definiciones(analizar(respuesta.text))
        (de_la_api,) = guardado.json()["variables"][posicion]["resultados"]
        assert apartados[_t("explicacion_sustitucion")] == _espacios(
            de_la_api["explicacion"]["sustitucion"]
        )
        assert apartados[_t("explicacion_resultado")] == resultado


# ─────────────────────────────── recalcular (CU-04 6a) ───────────────────────────────


def test_cambiar_el_convenio_recalcula_las_tarjetas_afectadas_y_lo_senala(
    pantalla: Pantalla,
) -> None:
    for clave in ("media", "varianza", "q3"):
        pantalla.calcular("descriptivos", ["Puntaje"], [clave])

    respuesta = pantalla.cambiar_convenio(baseVarianza="poblacional")
    assert respuesta.headers["hx-trigger-after-settle"] == "convenios-cambiados"
    pantalla.recalcular("convenios")

    q3, varianza, media = pantalla.tarjetas
    assert [_numero(t) for t in pantalla.tarjetas] == [3, 2, 1]
    assert _coincide_con_la_tabla_36(
        _valor(varianza, "Puntaje", "varianza"), TABLA_36_POBLACIONAL["varianza"]
    )
    assert _aviso(varianza) == _t("tarjeta_recalculada_convenios")
    assert "tarjeta--recalculada" in _clases(varianza)
    assert (_aviso(media), _aviso(q3)) == (None, None)
    convenio = CalcOptions(variance_basis=VarianceBasis.POPULATION).describe()
    assert all(convenio in _convenio(t) for t in pantalla.tarjetas)
    assert pantalla.estado == _t("lienzo_recalculadas_convenios", cambian=1, total=3)

    pantalla.cambiar_convenio(tipoCuartil="6")
    pantalla.recalcular("convenios")
    q3, varianza, media = pantalla.tarjetas
    assert _coincide_con_la_tabla_36(_valor(q3, "Puntaje", "q3"), TABLA_36_TIPO_6["q3"])
    assert (_aviso(q3), _aviso(varianza), _aviso(media)) == (
        _t("tarjeta_recalculada_convenios"),
        None,
        None,
    )
    convenio = CalcOptions(
        variance_basis=VarianceBasis.POPULATION, quantile_type=QuantileType.TYPE_6
    ).describe()
    assert all(convenio in _convenio(t) for t in pantalla.tarjetas)


def test_los_decimales_del_convenio_se_aplican_a_los_valores_mostrados(pantalla: Pantalla) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], PRIORIDAD_A)
    pantalla.cambiar_convenio(decimales="1")
    pantalla.recalcular("convenios")
    (tarjeta,) = pantalla.tarjetas
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_convenios")
    for clave, esperado in TABLA_36.items():
        mostrado = _valor(tarjeta, "Puntaje", clave)
        assert _coincide_con_la_tabla_36(mostrado, esperado, decimales=1), (clave, mostrado)
    assert _valor(tarjeta, "Puntaje", "media") == "74.1"


def test_un_convenio_manual_incompleto_no_cambia_el_vigente_con_el_que_se_calcula(
    pantalla: Pantalla,
) -> None:
    """E-19: sin intervalos válidos, la regla manual no llega a ser el convenio vigente."""
    vigente = dict(pantalla.vigente)
    respuesta = pantalla.cambiar_convenio(reglaIntervalos="manual")
    assert "hx-trigger-after-settle" not in respuesta.headers
    assert pantalla.vigente == vigente

    pantalla.cambiar_convenio(reglaIntervalos="manual", numeroClases="4")
    assert (pantalla.vigente["reglaIntervalos"], pantalla.vigente["numeroClases"]) == (
        "manual",
        "4",
    )
    pantalla.calcular("frecuencias", ["Puntaje"])
    (tarjeta,) = pantalla.tarjetas
    (tabla,) = _bloque(tarjeta, "Puntaje").buscar(lambda n: "frecuencias" in _clases(n))
    (cuerpo,) = tabla.buscar(lambda n: n.etiqueta == "tbody")
    assert len(cuerpo.buscar(lambda n: n.etiqueta == "tr")) == 4
    assert _t("intervalos_clases", clases=4) in _convenio(tarjeta)


def test_un_cambio_en_los_datos_recalcula_las_tarjetas(pantalla: Pantalla) -> None:
    """RF-TIP-04 aplicado al lienzo: lo que depende de los datos sigue a los datos."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.calcular("descriptivos", ["Facultad"], ["moda"])
    pantalla.editar_celda(fila=9, columna=1, valor="52")
    pantalla.recalcular("datos")

    facultad, puntaje = pantalla.tarjetas
    assert _valor(puntaje, "Puntaje", "media") == "74.958"
    assert _aviso(puntaje) == _t("tarjeta_recalculada_datos")
    assert _aviso(facultad) is None
    assert pantalla.estado == _t("lienzo_recalculadas_datos", cambian=1, total=2)


def test_declarar_discreta_una_metrica_pasa_su_tabla_de_frecuencias_de_intervalos_a_valores(
    pantalla: Pantalla,
) -> None:
    """RF-TIP-06 y RF-FRE-02. El cambio sale del desplegable de la cabecera de la rejilla, con la
    versión del conjunto, y avisa de que los datos han cambiado; con ese aviso se recalculan las
    tarjetas, y la tabla de Puntaje pasa de los cinco intervalos de la Tabla 38 a una fila por valor."""

    def tabla(tarjeta: Nodo) -> tuple[str, list[str], bool]:
        bloque = _bloque(tarjeta, "Puntaje")
        (thead,) = bloque.buscar(lambda n: n.etiqueta == "thead")
        (tbody,) = bloque.buscar(lambda n: n.etiqueta == "tbody")
        filas = [
            fila.buscar(lambda n: n.etiqueta == "th")[0].texto()
            for fila in tbody.buscar(lambda n: n.etiqueta == "tr")
        ]
        cierre = bool(bloque.buscar(lambda n: "frecuencias__cierre" in _clases(n)))
        return thead.buscar(lambda n: n.etiqueta == "th")[0].texto(), filas, cierre

    pantalla.calcular("frecuencias", ["Puntaje"])
    (tarjeta,) = pantalla.tarjetas
    assert tabla(tarjeta) == (_t("frecuencias_intervalo"), [f[0] for f in TABLA_38], True)

    estado = _campos(por_id(pantalla.recargar(), "rejilla-estado"))
    respuesta = pantalla.cliente.post(
        "/fragmentos/rejilla/discreta",
        data={**estado, "columna": "1", "discreta": "true"},
        headers=HX,
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers.get("hx-trigger") == "datos-cambiados"
    pantalla.recalcular("datos")

    (tarjeta,) = pantalla.tarjetas
    encabezado, valores, cierre = tabla(tarjeta)
    assert (encabezado, cierre) == (_t("frecuencias_valor"), False)
    assert [float(valor) for valor in valores] == sorted(set(PUNTAJE))
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_datos")
    assert pantalla.estado == _t("lienzo_recalculadas_datos", cambian=1, total=1)


def test_una_variable_que_desaparece_de_los_datos_se_dice_en_su_tarjeta(
    pantalla: Pantalla,
) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cargar_ejemplo("anexo_b8")
    pantalla.recalcular("datos")
    (tarjeta,) = pantalla.tarjetas
    assert _t("tarjeta_variable_ausente", variable="Puntaje") in tarjeta.texto()
    assert tarjeta.buscar(lambda n: "medidas__numero" in _clases(n)) == []
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_datos")
    # Sigue pudiendo cerrarse, y conserva lo que se pidió.
    assert json.loads(pantalla.recetas()[0])["variables"] == ["Puntaje"]


def test_una_tarjeta_que_no_se_puede_recalcular_no_impide_recalcular_las_demas(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-FIA-03 a la escala del lienzo: el fallo inesperado de una tarjeta se dice en ella."""
    for clave in ("media", "varianza"):
        pantalla.calcular("descriptivos", ["Puntaje"], [clave])

    async def falla_la_varianza(*args: Any, **kwargs: Any) -> Any:
        if list(args[3].measures) == ["varianza"]:
            raise RuntimeError("simulado")
        return await register_analysis(*args, **kwargs)

    monkeypatch.setattr(canvas, "register_analysis", falla_la_varianza)
    pantalla.cambiar_convenio(decimales="2")
    respuesta = pantalla.recalcular("convenios")

    varianza, media = pantalla.tarjetas
    assert _valor(media, "Puntaje", "media") == "74.13"
    assert _aviso(media) == _t("tarjeta_recalculada_convenios")
    identificador = respuesta.headers["x-request-id"]
    assert _t("tarjeta_fallida", identificador=identificador) in varianza.texto()
    assert varianza.buscar(lambda n: "medidas__numero" in _clases(n)) == []
    assert _aviso(varianza) is None
    assert json.loads(pantalla.recetas()[0])["medidas"] == ["varianza"]


def test_una_tarjeta_nueva_que_falla_lo_dice_y_no_se_anade(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def falla(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("simulado")

    monkeypatch.setattr(canvas, "register_analysis", falla)
    respuesta = pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.tarjetas == []
    identificador = respuesta.headers["x-request-id"]
    assert pantalla.estado == _t("lienzo_tarjeta_fallida", identificador=identificador)


def test_vaciar_la_rejilla_retira_los_resultados_de_las_tarjetas(pantalla: Pantalla) -> None:
    """RF-TIP-04: sin datos no quedan resultados que los presenten como vigentes."""
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    estado = _campos(por_id(pantalla.recargar(), "rejilla-estado"))
    respuesta = pantalla.cliente.post("/fragmentos/rejilla/vaciar", data=estado, headers=HX)
    (formulario,) = analizar(respuesta.text).buscar(lambda n: n.etiqueta == "form")
    vaciada = pantalla.cliente.post(
        str(formulario.get("hx-post")), data={**estado, **_campos(formulario)}, headers=HX
    )
    assert vaciada.headers.get("hx-trigger") == "datos-cambiados"

    pantalla.recalcular("datos")
    (tarjeta,) = pantalla.tarjetas
    assert _t("tarjeta_sin_datos") in tarjeta.texto()
    assert tarjeta.buscar(lambda n: n.etiqueta == "table") == []
    assert tarjeta.buscar(lambda n: n.get("popover") is not None) == []
    assert json.loads(pantalla.recetas()[0])["analisis"] is None

    respuesta = pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == _t("lienzo_sin_datos")


def test_si_la_base_de_datos_cae_a_mitad_del_recalculo_no_se_toca_ninguna_tarjeta(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un corte no es un fallo de la tarjeta: lo dice el lienzo y las tarjetas se quedan como estaban."""
    for clave in ("media", "varianza"):
        pantalla.calcular("descriptivos", ["Puntaje"], [clave])
    antes = pantalla.recetas()

    async def se_corta(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionFailure("simulado")

    monkeypatch.setattr(canvas, "register_analysis", se_corta)
    respuesta = pantalla.recalcular("convenios")
    assert respuesta.headers["hx-reswap"] == "none"
    assert analizar(respuesta.text).buscar(lambda n: n.etiqueta == "article") == []
    assert pantalla.estado == _t("lienzo_sin_base_de_datos")
    assert pantalla.recetas() == antes

    respuesta = pantalla.calcular("descriptivos", ["Puntaje"], ["q1"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == _t("lienzo_sin_base_de_datos")


@pytest.mark.parametrize(
    ("ruta", "campos"),
    [
        ("/fragmentos/tarjetas/recalcular", {"motivo": "convenios", "receta": "no es una receta"}),
        ("/fragmentos/tarjetas/cerrar", {"receta": '{"tarjeta": 1}'}),
        ("/fragmentos/tarjetas/recalcular", {"motivo": "convenios", "reglaIntervalos": "manual", "receta": []}),
    ],
    ids=["receta_ilegible", "receta_incompleta", "regla_manual_sin_intervalos"],
)  # fmt: skip
def test_lo_que_no_ha_podido_salir_de_la_pantalla_se_rechaza(
    pantalla: Pantalla, ruta: str, campos: dict[str, Any]
) -> None:
    """Las recetas y el convenio vigente los escribe el servidor: otra cosa es una petición manipulada."""
    respuesta = pantalla.cliente.post(ruta, data={**pantalla.vigente, **campos}, headers=HX)
    assert respuesta.status_code == 422


def test_sin_sesion_no_hay_explicacion_que_mostrar(navegador: TestClient) -> None:
    respuesta = navegador.get(
        "/fragmentos/tarjetas/explicacion",
        params={"analisis": "0123456789abcdef01234567", "variable": 0, "resultado": 0},
        headers=HX,
    )
    assert respuesta.status_code == 200
    assert analizar(respuesta.text).texto() == _t("explicacion_no_disponible")
    assert "set-cookie" not in respuesta.headers


def test_recalcular_sin_tarjetas_no_responde_nada(pantalla: Pantalla) -> None:
    respuesta = pantalla.recalcular("convenios")
    assert respuesta.status_code == 204


# ─────────────────────────────── lo que no añade tarjeta ───────────────────────────────


def test_sin_datos_calcular_lo_dice_y_no_anade_tarjeta(navegador: TestClient) -> None:
    pantalla = Pantalla(navegador)
    respuesta = pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.tarjetas == []
    assert pantalla.estado == _t("lienzo_sin_datos")
    assert "set-cookie" not in respuesta.headers


@pytest.mark.parametrize(
    ("modulo", "variables", "medidas", "percentiles", "mensaje"),
    [
        ("descriptivos", ["Puntaje"], [], "", ("pantalla", "lienzo_seleccion_incompleta")),
        ("descriptivos", [], ["media"], "", ("pantalla", "lienzo_seleccion_incompleta")),
        ("descriptivos", ["Facultad"], ["media"], "", ("pantalla", "lienzo_seleccion_incompleta")),
        ("descriptivos", ["Puntaje"], ["percentil"], "25; 120", ("validacion", "fuera_de_rango_cerrado")),
        ("descriptivos", ["Puntaje"], ["percentil"], "", ("validacion", "percentiles_requeridos")),
        ("graficos", ["Puntaje"], [], "", ("pantalla", "lienzo_seleccion_incompleta")),
    ],
    ids=["sin_medidas", "sin_variables", "medida_no_admitida", "percentil_fuera_de_rango", "percentil_sin_ordenes", "graficos"],
)  # fmt: skip
def test_una_seleccion_que_no_se_puede_calcular_lo_dice_y_no_anade_tarjeta(
    pantalla: Pantalla,
    modulo: str,
    variables: list[str],
    medidas: list[str],
    percentiles: str,
    mensaje: tuple[str, str],
) -> None:
    respuesta = pantalla.calcular(modulo, variables, medidas, percentiles)
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.tarjetas == []
    seccion, clave = mensaje
    esperado = text(seccion, clave, minimo=0, maximo=100) if seccion == "validacion" else _t(clave)
    assert pantalla.estado == esperado


# ─────────────────────────────── la pantalla ───────────────────────────────


def test_la_zona_d_ofrece_calcular_solo_cuando_hay_algo_que_calcular(pantalla: Pantalla) -> None:
    """CU-04 pasos 5 y 6: la selección añade la tarjeta con una acción explícita."""

    def zona_d(**seleccion: Any) -> tuple[Nodo, list[Nodo]]:
        respuesta = pantalla.cliente.post("/fragmentos/variables", data=seleccion, headers=HX)
        assert respuesta.status_code == 200, respuesta.text
        raiz = analizar(respuesta.text)
        return raiz, raiz.buscar(
            lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/tarjetas"
        )

    assert zona_d(modulo="descriptivos", variables="Puntaje")[1] == []
    assert zona_d(modulo="graficos", variables="Puntaje")[1] == []
    # El tamaño de muestra no elige variables: se calcula en cuanto tiene su margen (CU-07).
    assert zona_d(modulo="muestra", variables="Puntaje")[1] == []
    (muestra,) = zona_d(modulo="muestra", margenError="0.05")[1]
    assert len(zona_d(modulo="frecuencias", variables="Facultad")[1]) == 1
    raiz, (calcular,) = zona_d(modulo="descriptivos", variables="Puntaje", medidas="media")
    assert (calcular.texto(), calcular.get("type")) == (_t("calcular"), "button")
    for boton in (calcular, muestra):
        assert (
            boton.get("hx-include"),
            boton.get("hx-target"),
            boton.get("hx-swap"),
            boton.get("hx-sync"),
        ) == (
            "#seleccion, #zona-modulos input[name='modulo']:checked, #convenio-vigente, #tarjetas input[name='receta']",
            "#tarjetas",
            "afterbegin show:#zona-resultados:top",
            "#zona-resultados:queue all",
        )  # fmt: skip
        # Con identificador: al volver a pintar la zona D tras el último campo, HTMX le devuelve el
        # foco que le había dado el tabulador (visto en el navegador).
        assert boton.get("id") == "seleccion-calcular"
    # RF-IUS-05: el indicador de progreso, junto al botón y en el lienzo.
    assert calcular.get("hx-indicator") == "#seleccion-progreso, #lienzo-progreso"
    assert "progreso" in _clases(por_id(raiz, "seleccion-progreso"))
    assert "progreso" in _clases(por_id(pantalla.recargar(), "lienzo-progreso"))


# ─────────────────────────────── tarjetas de gráficos (E-21) ───────────────────────────────

# Filas de Facultad del Anexo B.1, todas de Administración, que pasan a otra facultad: el pastel
# tiene entonces 10 sectores, más de los 8 de la Tabla 18.
FACULTADES_NUEVAS = {1: "Artes", 4: "Derecho", 7: "Economía", 10: "Música", 13: "Química"}


def _figura(tarjeta: Nodo, variable: str, grafico: str) -> Nodo:
    (figura,) = tarjeta.buscar(
        lambda n: n.get("data-variable") == variable and n.get("data-grafico") == grafico
    )
    return figura


def _lienzo(figura: Nodo) -> Nodo:
    (lienzo,) = figura.buscar(lambda n: "grafico__lienzo" in _clases(n))
    return lienzo


def _especificacion(figura: Nodo) -> Json:
    especificacion: Json = json.loads(str(_lienzo(figura).get("data-figura")))
    return especificacion


def _titulo_de(figura: Nodo) -> Nodo:
    (titulo,) = figura.buscar(lambda n: n.etiqueta == "h4")
    return titulo


def _formulario(figura: Nodo, clase: str) -> Nodo:
    (formulario,) = figura.buscar(lambda n: n.etiqueta == "form" and clase in _clases(n))
    return formulario


def _control(formulario: Nodo, nombre: str) -> Nodo:
    (control,) = formulario.buscar(lambda n: n.get("name") == nombre)
    return control


def _filas(nodo: Nodo) -> list[list[str]]:
    (cuerpo,) = nodo.buscar(lambda n: n.etiqueta == "tbody")
    return [
        [celda.texto() for celda in fila.buscar(lambda n: n.etiqueta in {"th", "td"})]
        for fila in cuerpo.buscar(lambda n: n.etiqueta == "tr")
    ]


def _receta(pantalla: Pantalla, posicion: int = 0) -> Json:
    receta: Json = json.loads(pantalla.recetas()[posicion])
    return receta


def _advertencias(figura: Nodo) -> list[str]:
    return [n.texto() for n in figura.buscar(lambda n: "medidas__advertencia" in _clases(n))]


def test_una_tarjeta_de_graficos_lee_sus_variables_fuera_del_bucle_de_eventos(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-REN-06, como el análisis y el gráfico de la interfaz de programación."""
    en_el_bucle: list[bool] = []
    original = typed_columns

    def espia(stored: Any, names: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            en_el_bucle.append(False)
        else:
            en_el_bucle.append(True)
        return original(stored, names)

    monkeypatch.setattr(canvas, "typed_columns", espia)
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    assert en_el_bucle == [False]


def test_criterio_de_cierre_los_cinco_graficos_salen_de_la_especificacion_del_servidor(
    pantalla: Pantalla,
) -> None:
    """RF-GRA-01, RF-GRA-03 y RF-GRA-06: cada figura del lienzo es la de ``POST /api/v1/charts``
    para lo mismo, con su título, sus casos y su descripción alternativa."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma", "caja"])
    pantalla.calcular("graficos", ["Puntaje"], graficos=["lineas"], orden="indice_fila")
    pantalla.calcular("graficos", ["Facultad"], graficos=["barras", "pastel"])
    facultad, lineas, puntaje = pantalla.tarjetas
    assert pantalla.estado == _t(
        "lienzo_tarjeta_anadida",
        titulo=_t("tarjeta_titulo", modulo=_t("modulo_graficos"), variables="Facultad"),
    )
    pedidos: list[tuple[Nodo, Json]] = [
        (puntaje, {"variable": "Puntaje", "tipo": "histograma"}),
        (puntaje, {"variable": "Puntaje", "tipo": "caja"}),
        (lineas, {"variable": "Puntaje", "tipo": "lineas", "criterioOrden": "indice_fila"}),
        (facultad, {"variable": "Facultad", "tipo": "barras"}),
        (facultad, {"variable": "Facultad", "tipo": "pastel"}),
    ]
    for tarjeta, campos in pedidos:
        figura = _figura(tarjeta, campos["variable"], campos["tipo"])
        servicio = pantalla.grafico(**campos)
        assert _especificacion(figura) == servicio["especificacion"], campos
        assert _titulo_de(figura).texto() == servicio["titulo"]
        assert _t("grafico_casos", casos=servicio["nCasos"]) in figura.texto()
        descripcion = por_id(tarjeta, str(_lienzo(figura).get("aria-describedby")))
        assert descripcion.texto() == servicio["descripcionAlternativa"]
        assert _advertencias(figura) == servicio["advertencias"]
    assert _receta(pantalla, 2)["graficos"] == ["histograma", "caja"]
    assert (_receta(pantalla, 1)["criterioOrden"], _receta(pantalla, 0)["medidas"]) == (
        "indice_fila",
        [],
    )


def test_un_grafico_que_la_escala_no_admite_no_se_dibuja_y_explica_por_que(
    pantalla: Pantalla,
) -> None:
    """RF-GRA-02: la zona D no lo ofrece y, si la escala cambia después, la figura da el motivo."""
    respuesta = pantalla.calcular("graficos", ["Facultad"], graficos=["histograma"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == _t("lienzo_seleccion_incompleta")

    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma", "caja"])
    estado = _campos(por_id(pantalla.recargar(), "rejilla-estado"))
    cambio = pantalla.cliente.post(
        "/fragmentos/rejilla/escala",
        data={**estado, "columna": "1", "escala": "nominal"},
        headers=HX,
    )
    assert "datos-cambiados" in cambio.headers["hx-trigger"]
    pantalla.recalcular("datos")
    (tarjeta,) = pantalla.tarjetas
    conjunto = por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")
    for grafico in ("histograma", "caja"):
        rechazo = pantalla.cliente.post(
            "/api/v1/charts",
            json={"conjuntoId": conjunto, "variable": "Puntaje", "tipo": grafico},
        )
        assert rechazo.status_code == 422
        figura = _figura(tarjeta, "Puntaje", grafico)
        (motivo,) = figura.buscar(lambda n: "tarjeta__retirada" in _clases(n))
        assert motivo.texto() == rechazo.json()["detalles"][0]["mensaje"]
        assert figura.buscar(lambda n: "grafico__lienzo" in _clases(n)) == []
        assert figura.buscar(lambda n: n.etiqueta == "form") == []
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_datos")


def test_un_grafico_sin_valores_que_representar_no_anade_tarjeta_y_dice_por_que(
    navegador: TestClient,
) -> None:
    """CU-06 E1 y decisión 7: «el sistema lo indica y no genera la tarjeta». Se añadía la tarjeta
    con el motivo en lugar del gráfico; ahora el lienzo lo dice, como con cualquier otra petición
    que no se puede atender, y no añade nada."""
    pantalla = Pantalla(navegador)
    creado = pantalla.cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Con una columna sin valores",
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Vacía", "escala": "metrica"}],
            "filas": [[62, None], [71, None], [68, None], [85, None]],
        },
    )
    assert creado.status_code == 201, creado.text

    respuesta = pantalla.calcular("graficos", ["Vacía", "Puntaje"], graficos=["histograma"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.tarjetas == []
    titulo = text("graficos", "titulo_histograma", variable="Vacía")
    # El motivo es el que da el servicio de gráficos para lo mismo (RF-GRA-02, CU-06 E1).
    rechazo = pantalla.cliente.post(
        "/api/v1/charts",
        json={"conjuntoId": creado.json()["id"], "variable": "Vacía", "tipo": "histograma"},
    )
    assert rechazo.status_code == 422, rechazo.text
    motivo = rechazo.json()["detalles"][0]["mensaje"]
    assert pantalla.estado == _t(
        "lienzo_tarjeta_no_anadida",
        motivos=_t("lienzo_grafico_no_generado", titulo=titulo, motivo=motivo),
    )
    assert (analizar(respuesta.text).buscar(lambda n: n.etiqueta == "article")) == []

    # Sin la variable que no tiene valores, la tarjeta se añade.
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    assert len(pantalla.tarjetas) == 1


def test_el_histograma_de_puntaje_del_lienzo_usa_los_cinco_intervalos_de_la_tabla_38(
    pantalla: Pantalla,
) -> None:
    """La prueba obligatoria del E-21, en la pantalla: figura y tabla de frecuencias no discrepan
    (RF-GRA-04)."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    pantalla.calcular("frecuencias", ["Puntaje"])
    frecuencias, graficos = pantalla.tarjetas
    figura = _figura(graficos, "Puntaje", "histograma")
    especificacion = _especificacion(figura)
    (traza,) = especificacion["data"]
    assert traza["x"] == [37.5, 52.5, 67.5, 82.5, 97.5]
    assert traza["y"] == [1, 1, 11, 8, 3]
    assert traza["width"] == [15.0] * 5
    assert especificacion["layout"]["xaxis"]["ticktext"] == ["30", "45", "60", "75", "90", "105"]
    assert _filas(figura) == [list(fila) for fila in TABLA_38]
    assert _filas(_bloque(frecuencias, "Puntaje")) == _filas(figura)


def test_barras_de_una_variable_metrica_se_dibujan_sobre_sus_intervalos_si_se_acepta(
    pantalla: Pantalla,
) -> None:
    """CU-06 2a: agrupar lo acepta quien pide el gráfico; sin aceptarlo no se dibuja."""
    respuesta = pantalla.calcular("graficos", ["Puntaje"], graficos=["barras"])
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == _t("lienzo_seleccion_incompleta")

    pantalla.calcular("graficos", ["Puntaje", "Facultad"], graficos=["barras"], agrupar=True)
    (tarjeta,) = pantalla.tarjetas
    (puntaje,) = _especificacion(_figura(tarjeta, "Puntaje", "barras"))["data"]
    assert puntaje["x"] == [fila[0] for fila in TABLA_38]
    (facultad,) = _especificacion(_figura(tarjeta, "Facultad", "barras"))["data"]
    assert facultad["x"] == [fila[0] for fila in TABLA_39]
    assert _receta(pantalla)["agruparEnIntervalos"] is True


def test_las_lineas_se_ordenan_por_lo_que_se_eligio(pantalla: Pantalla) -> None:
    """CU-06 3a: sin criterio de orden no hay gráfico de líneas."""
    respuesta = pantalla.calcular("graficos", ["Puntaje"], graficos=["lineas"])
    assert respuesta.headers["hx-reswap"] == "none"
    respuesta = pantalla.calcular("graficos", ["Puntaje"], graficos=["lineas"], orden="variable")
    assert respuesta.headers["hx-reswap"] == "none"

    pantalla.calcular(
        "graficos", ["Puntaje"], graficos=["lineas"], orden="variable", variable_orden="Puntaje"
    )
    (tarjeta,) = pantalla.tarjetas
    servicio = pantalla.grafico(
        variable="Puntaje", tipo="lineas", criterioOrden="variable", variableOrden="Puntaje"
    )
    figura = _figura(tarjeta, "Puntaje", "lineas")
    assert _especificacion(figura) == servicio["especificacion"]
    assert (_receta(pantalla)["criterioOrden"], _receta(pantalla)["variableOrden"]) == (
        "variable",
        "Puntaje",
    )
    # Las líneas por otra variable dibujan los datos tal cual: su tabla son los puntos, en el orden
    # del eje (RNF-ACC-05), y no hay explicación, porque no se calcula nada.
    (traza,) = servicio["especificacion"]["data"]
    assert (servicio["datos"]["x"], servicio["datos"]["y"]) == (traza["x"], traza["y"])
    assert _filas(figura) == [[str(valor), str(valor)] for valor in sorted(PUNTAJE)]
    assert figura.buscar(lambda n: n.get("popovertarget") is not None) == []


def test_las_lineas_por_filas_llevan_la_tabla_de_sus_puntos_y_una_descripcion_con_sus_valores(
    pantalla: Pantalla,
) -> None:
    """RNF-ACC-05. Las líneas por el orden de las filas o por otra variable no tenían tabla de datos,
    y su descripción no daba ningún valor: solo el número de casos."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["lineas"], orden="indice_fila")
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Puntaje", "lineas")
    servicio = pantalla.grafico(variable="Puntaje", tipo="lineas", criterioOrden="indice_fila")
    datos = servicio["datos"]
    (traza,) = servicio["especificacion"]["data"]
    assert (datos["tipo"], datos["x"], datos["y"]) == ("serie", traza["x"], traza["y"])

    (tabla,) = figura.buscar(lambda n: n.etiqueta == "table")
    (titulo,) = tabla.buscar(lambda n: n.etiqueta == "caption")
    assert titulo.texto() == _t("grafico_serie_titulo")
    cabeceras = [c.texto() for c in tabla.buscar(lambda n: n.etiqueta == "th" and n.get("scope") == "col")]  # fmt: skip
    assert cabeceras == [servicio["etiquetaEjeX"], servicio["etiquetaEjeY"]]
    assert _filas(figura) == [[str(caso), str(valor)] for caso, valor in enumerate(PUNTAJE, 1)]
    (copiar,) = figura.buscar(lambda n: n.get("data-copiar") is not None)
    assert copiar.get("data-copiar") == tabla.get("id")

    descripcion = por_id(tarjeta, str(_lienzo(figura).get("aria-describedby"))).texto()
    assert descripcion == servicio["descripcionAlternativa"]
    # Como las demás descripciones, abreviada a partir de 20 y diciendo cuántos más hay (RF-EXP-03).
    enumerados = "; ".join(f"{caso}: {valor}" for caso, valor in enumerate(PUNTAJE[:20], 1))
    assert descripcion.endswith(f"Valores por número de caso: {enumerados} y 4 más.")
    assert figura.buscar(lambda n: n.get("popovertarget") is not None) == []


def test_un_pastel_de_mas_de_ocho_sectores_advierte_y_puede_reunir_los_menores_en_otros(
    pantalla: Pantalla,
) -> None:
    """Tabla 18 y CU-06 3b, con el foco en la figura que se ha rehecho."""
    for fila, facultad in FACULTADES_NUEVAS.items():
        pantalla.editar_celda(fila=fila, columna=2, valor=facultad)
    pantalla.calcular("graficos", ["Facultad"], graficos=["pastel"])
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Facultad", "pastel")
    (traza,) = _especificacion(figura)["data"]
    assert len(traza["labels"]) == 10
    assert any("más de 8" in aviso for aviso in _advertencias(figura))
    otros = _formulario(figura, "grafico__otros")
    (boton,) = otros.buscar(lambda n: n.etiqueta == "button")
    assert (boton.texto(), boton.get("type")) == (_t("grafico_reunir_otros"), "submit")

    pantalla.ajustar(tarjeta, otros)
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Facultad", "pastel")
    servicio = pantalla.grafico(variable="Facultad", tipo="pastel", agruparOtros=True)
    assert _especificacion(figura) == servicio["especificacion"]
    (traza,) = _especificacion(figura)["data"]
    assert len(traza["labels"]) == 8 and traza["labels"][-1].startswith("Otros")
    assert not any("más de 8" in aviso for aviso in _advertencias(figura))
    assert "autofocus" in _titulo_de(figura).atributos
    assert _titulo_de(figura).get("tabindex") == "-1"
    assert pantalla.estado == _t("lienzo_figura_ajustada", titulo=servicio["titulo"])
    assert _receta(pantalla)["figuras"] == [
        {
            "variable": "Facultad",
            "tipo": "pastel",
            "titulo": None,
            "etiquetaEjeX": None,
            "etiquetaEjeY": None,
            "agruparOtros": True,
        }
    ]
    assert "tarjeta--recalculada" not in _clases(tarjeta)

    separar = _formulario(figura, "grafico__otros")
    (boton,) = separar.buscar(lambda n: n.etiqueta == "button")
    assert boton.texto() == _t("grafico_separar_otros")
    pantalla.ajustar(tarjeta, separar)
    (tarjeta,) = pantalla.tarjetas
    (traza,) = _especificacion(_figura(tarjeta, "Facultad", "pastel"))["data"]
    assert len(traza["labels"]) == 10
    assert _receta(pantalla)["figuras"] == []


def test_el_titulo_y_los_ejes_se_cambian_en_la_figura_y_se_conservan_al_recalcular(
    pantalla: Pantalla,
) -> None:
    """RF-GRA-07 y CU-06 paso 6: lo escribe el servidor en la especificación, no el navegador."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Puntaje", "histograma")
    rotulos = _formulario(figura, "grafico__rotulos-formulario")
    campos = _campos(rotulos)
    assert (campos["titulo"], campos["etiquetaEjeX"], campos["etiquetaEjeY"]) == (
        "Histograma de Puntaje",
        "Puntaje",
        "Frecuencia absoluta",
    )
    for nombre, clave in (
        ("titulo", "grafico_rotulo_titulo"),
        ("etiquetaEjeX", "grafico_rotulo_eje_x"),
        ("etiquetaEjeY", "grafico_rotulo_eje_y"),
    ):
        control = _control(rotulos, nombre)
        assert nombre_accesible(tarjeta, control) == _t(clave)
        assert control.get("maxlength") == "200"

    pantalla.ajustar(tarjeta, rotulos, titulo="Puntajes del curso", etiquetaEjeX="Puntos")
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Puntaje", "histograma")
    servicio = pantalla.grafico(
        variable="Puntaje", tipo="histograma", titulo="Puntajes del curso", etiquetaEjeX="Puntos"
    )
    assert _especificacion(figura) == servicio["especificacion"]
    assert _titulo_de(figura).texto() == "Puntajes del curso"
    assert _campos(_formulario(figura, "grafico__rotulos-formulario"))["titulo"] == (
        "Puntajes del curso"
    )
    (ajustes,) = _receta(pantalla)["figuras"]
    assert (ajustes["titulo"], ajustes["etiquetaEjeX"], ajustes["etiquetaEjeY"]) == (
        "Puntajes del curso",
        "Puntos",
        None,
    )

    pantalla.cambiar_convenio(reglaIntervalos="freedman_diaconis")
    pantalla.recalcular("convenios")
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Puntaje", "histograma")
    especificacion = _especificacion(figura)
    assert especificacion["layout"]["title"]["text"] == "Puntajes del curso"
    assert len(especificacion["data"][0]["x"]) == 6
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_convenios")

    # Un campo vacío vuelve al rótulo automático, y la receta no guarda lo de siempre.
    pantalla.ajustar(tarjeta, _formulario(figura, "grafico__rotulos-formulario"), titulo=" ")
    (tarjeta,) = pantalla.tarjetas
    assert _titulo_de(_figura(tarjeta, "Puntaje", "histograma")).texto() == (
        "Histograma de Puntaje"
    )
    assert _receta(pantalla)["figuras"][0]["titulo"] is None


def test_cambiar_el_convenio_o_los_datos_senala_solo_los_graficos_que_cambian(
    pantalla: Pantalla,
) -> None:
    """CU-04 6a en los gráficos: el cuartil no cambia el histograma, pero sí la caja."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    pantalla.calcular("graficos", ["Puntaje"], graficos=["caja"])
    pantalla.calcular("graficos", ["Facultad"], graficos=["pastel"])

    pantalla.cambiar_convenio(tipoCuartil="6")
    pantalla.recalcular("convenios")
    pastel, caja, histograma = pantalla.tarjetas
    assert (_aviso(pastel), _aviso(caja), _aviso(histograma)) == (
        None,
        _t("tarjeta_recalculada_convenios"),
        None,
    )
    filas = {fila[0]: fila[1] for fila in _filas(_figura(caja, "Puntaje", "caja"))}
    assert filas[_t_medida("q3")] == str(_con_decimales(TABLA_36_TIPO_6["q3"]))
    assert pantalla.estado == _t("lienzo_recalculadas_convenios", cambian=1, total=3)
    convenio = CalcOptions(quantile_type=QuantileType.TYPE_6).describe()
    assert all(convenio in _convenio(t) for t in pantalla.tarjetas)

    pantalla.editar_celda(fila=9, columna=1, valor="52")
    pantalla.recalcular("datos")
    pastel, caja, histograma = pantalla.tarjetas
    assert (_aviso(pastel), _aviso(caja), _aviso(histograma)) == (
        None,
        _t("tarjeta_recalculada_datos"),
        _t("tarjeta_recalculada_datos"),
    )


def test_la_figura_es_una_imagen_con_nombre_y_descripcion_que_explica_sus_datos(
    pantalla: Pantalla,
) -> None:
    """RF-GRA-09 y RF-EXP-01: la figura se anuncia con su título y su descripción, sus datos se
    leen en una tabla y su método se consulta, con la explicación del servicio de gráficos."""
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma", "caja"])
    (tarjeta,) = pantalla.tarjetas
    raiz = pantalla.recargar()
    servicio = pantalla.grafico(variable="Puntaje", tipo="caja")
    figura = _figura(tarjeta, "Puntaje", "caja")
    lienzo = _lienzo(figura)
    assert lienzo.get("role") == "img"
    assert lienzo.get("aria-labelledby") == _titulo_de(figura).get("id")
    assert nombre_accesible(tarjeta, lienzo) == servicio["titulo"]
    # plotly.js lo sirve la aplicación, el mismo archivo con el que se dibujan las imágenes.
    plotly = pantalla.cliente.get(str(lienzo.get("data-plotly")))
    assert plotly.status_code == 200 and plotly.content == PLOTLY_JS.read_bytes()
    aviso = por_id(tarjeta, str(lienzo.get("data-fallo")))
    assert "hidden" in aviso.atributos and aviso.texto() == _t("grafico_no_dibujado")
    assert raiz.buscar(
        lambda n: n.etiqueta == "script" and n.get("src") == "/static/js/graficos.js"
    )

    presentados = servicio["datos"]["presentados"]
    assert _filas(figura) == [
        [_t_medida("q1"), presentados["q1"]],
        [_t_medida("mediana"), presentados["mediana"]],
        [_t_medida("q3"), presentados["q3"]],
        [_t_medida("ric"), presentados["ric"]],
        [text("graficos", "vallado_inferior"), presentados["valladoInferior"]],
        [text("graficos", "vallado_superior"), presentados["valladoSuperior"]],
        [_t("caja_bigote_inferior"), presentados["bigoteInferior"]],
        [_t("caja_bigote_superior"), presentados["bigoteSuperior"]],
        [text("graficos", "atipicos"), "; ".join(presentados["atipicos"])],
    ]
    (boton,) = figura.buscar(lambda n: n.get("popovertarget") is not None)
    panel = por_id(tarjeta, str(boton.get("popovertarget")))
    assert (panel.get("popover"), panel.get("hx-get")) == ("auto", None)
    assert nombre_accesible(tarjeta, boton) == _t(
        "como_se_calculo_nombre", medida=_t_medida("diagrama_caja"), variable="Puntaje"
    )
    explicacion = servicio["datos"]["explicacion"]
    for campo in ("definicion", "convenio", "sustitucion", "referencia"):
        assert _espacios(explicacion[campo]) in panel.texto(), campo


@pytest.mark.parametrize(
    "cambio",
    [{"variable": "Facultad"}, {"tipo": "caja"}, {"titulo": "x" * 201}],
    ids=["variable_que_no_es_de_la_tarjeta", "grafico_que_no_es_de_la_tarjeta", "titulo_demasiado_largo"],
)  # fmt: skip
def test_ajustar_lo_que_la_tarjeta_no_tiene_se_rechaza(
    pantalla: Pantalla, cambio: dict[str, str]
) -> None:
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    (tarjeta,) = pantalla.tarjetas
    figura = _figura(tarjeta, "Puntaje", "histograma")
    datos = {
        **pantalla.vigente,
        "receta": pantalla.recetas()[0],
        **_campos(_formulario(figura, "grafico__rotulos-formulario")),
        **cambio,
    }
    respuesta = pantalla.cliente.post("/fragmentos/tarjetas/ajustar", data=datos, headers=HX)
    assert respuesta.status_code == 422


def test_ajustar_una_tarjeta_de_medidas_se_rechaza(pantalla: Pantalla) -> None:
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    datos = {
        **pantalla.vigente,
        "receta": pantalla.recetas()[0],
        "variable": "Puntaje",
        "tipo": "histograma",
    }
    respuesta = pantalla.cliente.post("/fragmentos/tarjetas/ajustar", data=datos, headers=HX)
    assert respuesta.status_code == 422


def test_si_la_base_de_datos_cae_al_ajustar_la_figura_no_se_toca(
    pantalla: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    pantalla.calcular("graficos", ["Puntaje"], graficos=["histograma"])
    (tarjeta,) = pantalla.tarjetas
    antes = pantalla.recetas()

    async def se_corta(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionFailure("simulado")

    monkeypatch.setattr(canvas, "_editorial", se_corta)
    figura = _figura(tarjeta, "Puntaje", "histograma")
    respuesta = pantalla.ajustar(
        tarjeta, _formulario(figura, "grafico__rotulos-formulario"), titulo="Otro"
    )
    assert respuesta.headers["hx-reswap"] == "none"
    assert pantalla.estado == _t("lienzo_sin_base_de_datos")
    assert pantalla.recetas() == antes


# ─────────────────────────────── prueba de normalidad (ERS v1.8) ───────────────────────────────

TRES_PRUEBAS = ("anderson_darling", "kolmogorov_smirnov", "shapiro_wilk")


def _normalidad_api(pantalla: Pantalla, pruebas: Sequence[str], decimales: int = 3) -> Json:
    """Lo que da ``POST /api/v1/normality`` para lo mismo, con el conjunto de la rejilla."""
    conjunto = por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")
    respuesta = pantalla.cliente.post(
        "/api/v1/normality",
        json={
            "conjuntoId": conjunto,
            "variables": ["Puntaje"],
            "pruebas": list(pruebas),
            "decimales": decimales,
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    (variable,) = respuesta.json()["variables"]
    resultado: Json = variable
    return resultado


def _fila_normalidad(tarjeta: Nodo, clave: str) -> Nodo:
    """El grupo de filas de una prueba: sus cifras y, debajo, su conclusión."""
    (seccion,) = tarjeta.buscar(lambda n: "normalidad-tarjeta" in _clases(n))
    (fila,) = seccion.buscar(lambda n: n.etiqueta == "tbody" and n.get("data-clave") == clave)
    return fila


def _numeros(fila: Nodo) -> list[str]:
    return [n.texto() for n in fila.buscar(lambda n: "medidas__numero" in _clases(n))]


def test_la_prueba_de_normalidad_anade_su_tarjeta_con_lo_que_da_la_interfaz(
    pantalla: Pantalla,
) -> None:
    """La tarjeta presenta lo que da ``POST /api/v1/normality``: con 24 datos, Shapiro-Wilk, la
    recomendada, rechaza la normalidad (p = 0.049 < 0.05)."""
    pantalla.calcular("normalidad", ["Puntaje"], pruebas=TRES_PRUEBAS)
    (tarjeta,) = pantalla.tarjetas
    titulo = _t("tarjeta_titulo", modulo=_t("modulo_normalidad"), variables="Puntaje")
    assert pantalla.estado == _t("lienzo_tarjeta_anadida", titulo=titulo)
    assert _convenio(tarjeta) == _t(
        "tarjeta_convenio_aplicado", convenio=_t("normalidad_criterio", decimales=3)
    )
    variable = _normalidad_api(pantalla, TRES_PRUEBAS)
    for resultado in variable["resultados"]:
        fila = _fila_normalidad(tarjeta, resultado["prueba"])
        assert _numeros(fila) == [
            f"{resultado['simbolo']} = {resultado['estadisticoPresentado']}",
            resultado["valorPPresentado"],
        ]
        # Su explicación llega con la tarjeta, con la sustitución del núcleo.
        assert _espacios(resultado["explicacion"]["sustitucion"]) in tarjeta.texto()
    shapiro = _fila_normalidad(tarjeta, "shapiro_wilk")
    assert _numeros(shapiro) == ["W = 0.916", "0.049"]
    assert _t("normalidad_rechaza") in shapiro.texto()
    assert _t("normalidad_recomendada") in shapiro.texto()


def test_el_grafico_q_q_de_la_tarjeta_dibuja_lo_que_da_la_interfaz_sin_rotulos_que_ajustar(
    pantalla: Pantalla,
) -> None:
    pantalla.calcular("normalidad", ["Puntaje"], pruebas=("shapiro_wilk",))
    (tarjeta,) = pantalla.tarjetas
    (lienzo,) = tarjeta.buscar(lambda n: "grafico__lienzo" in _clases(n))
    puntos, recta = json.loads(str(lienzo.get("data-figura")))["data"]
    qq = _normalidad_api(pantalla, ("shapiro_wilk",))["qq"]
    assert (puntos["x"], puntos["y"]) == (qq["teoricos"], qq["observados"])
    assert (recta["x"], recta["y"]) == (qq["rectaX"], qq["rectaY"])
    assert tarjeta.buscar(lambda n: "grafico__rotulos" in _clases(n)) == []
    imagenes = tarjeta.buscar(lambda n: n.etiqueta == "button" and n.get("name") == "figura")
    assert imagenes and {json.loads(str(b.get("value")))["tipo"] for b in imagenes} == {"qq"}


def test_los_decimales_del_criterio_recalculan_la_tarjeta_de_normalidad(pantalla: Pantalla) -> None:
    pantalla.calcular("normalidad", ["Puntaje"], pruebas=("shapiro_wilk",))
    pantalla.cambiar_convenio(decimales="6")
    pantalla.recalcular("convenios")
    (tarjeta,) = pantalla.tarjetas
    assert _numeros(_fila_normalidad(tarjeta, "shapiro_wilk")) == ["W = 0.916482", "0.048860"]
    assert _aviso(tarjeta) == _t("tarjeta_recalculada_convenios")


def test_sin_una_variable_metrica_no_se_anade_tarjeta_de_normalidad(pantalla: Pantalla) -> None:
    pantalla.calcular("normalidad", ["Facultad"], pruebas=("shapiro_wilk",))
    assert pantalla.tarjetas == []
    assert pantalla.estado == _t("lienzo_seleccion_incompleta")


def test_la_tarjeta_de_normalidad_se_exporta_al_libro_con_su_hoja(pantalla: Pantalla) -> None:
    pantalla.calcular("normalidad", ["Puntaje"], pruebas=("shapiro_wilk",))
    respuesta = pantalla.cliente.post(
        "/fragmentos/tarjetas/exportar/xlsx",
        data={**pantalla.vigente, "receta": pantalla.recetas()},
    )
    assert respuesta.status_code == 200, respuesta.text
    libro = load_workbook(io.BytesIO(respuesta.content))
    _, fila = libro[text("exportacion", "hoja_normalidad")].iter_rows(values_only=True)
    assert fila[:4] == ("Puntaje", _t_medida("shapiro_wilk"), "W = 0.916", "0.049")
