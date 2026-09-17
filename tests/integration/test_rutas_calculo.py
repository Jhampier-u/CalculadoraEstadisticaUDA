"""Rutas de análisis y gráficos sobre conjuntos guardados (E-16, Tabla 14, RF-API-04).

La aplicación arranca contra el MongoDB efímero de ``tests/conftest.py``. Cada cliente de
pruebas es un navegador con su propia sesión anónima, y ``_otra_sesion`` hace de otra
persona con el mismo cliente.

Lo que se comprueba aquí es lo que las pruebas del servicio no pueden ver: que el análisis
queda registrado y se recupera tal como se calculó, que repetir la petición no crea nada,
que la misma petición cien veces da la misma respuesta byte a byte, y que ni un análisis
ni un gráfico de un conjunto ajeno existen para quien no lo creó.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import base64
import re
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.api import analyses as analyses_api
from app.api import charts as charts_api
from app.config import Settings
from app.main import create_app
from app.repositories.collections import ANALYSES, DATASETS
from app.resources import text
from app.services.chart_images import ChartImageError, ChartRenderer
from app.services.datasets import typed_columns
from app.sessions import SESSION_COOKIE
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

PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip
ANEXO_B1 = {
    "nombre": "Anexo B.1",
    "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
    "filas": [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)],
}
MEDIDAS = ["n", "media", "mediana", "moda", "desv_tipica", "q3", "tabla_frecuencias", "diagrama_caja"]  # fmt: skip

Json = dict[str, Any]


@pytest.fixture
def aplicacion(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base}
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        yield cliente


@pytest.fixture
def base(mongo_uri: str, nombre_base: str) -> Iterator[Any]:
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri, tz_aware=True)
    try:
        yield cliente[nombre_base]
    finally:
        cliente.close()


@contextmanager
def _otra_sesion(cliente: TestClient) -> Iterator[TestClient]:
    """Otra persona: el mismo cliente sin la cookie de sesión, que recupera al salir."""
    guardada = cliente.cookies.get(SESSION_COOKIE)
    cliente.cookies.clear()
    try:
        yield cliente
    finally:
        cliente.cookies.clear()
        if guardada is not None:
            cliente.cookies.set(SESSION_COOKIE, guardada)


def _crear(cliente: TestClient, cuerpo: Json = ANEXO_B1) -> str:
    respuesta = cliente.post("/api/v1/datasets", json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    identificador: str = respuesta.json()["id"]
    return identificador


def _analisis(cliente: TestClient, conjunto: str, **campos: Any) -> Any:
    cuerpo = {
        "conjuntoId": conjunto,
        "variables": ["Puntaje", "Facultad"],
        "medidas": MEDIDAS,
        **campos,
    }
    return cliente.post("/api/v1/analyses", json=cuerpo)


def _sin_fecha(contenido: bytes) -> bytes:
    """La respuesta sin su marca de tiempo, que el E-16 pide ignorar al compararla."""
    return re.sub(rb'"creadoEn":"[^"]*"', b'"creadoEn":""', contenido)


# ─────────────────────────────── análisis ───────────────────────────────


def test_un_analisis_queda_registrado_y_se_recupera_tal_como_se_calculo(
    aplicacion: TestClient, base: Any
) -> None:
    """CU-04, RF-SES-06 y RF-SES-07."""
    conjunto = _crear(aplicacion)
    respuesta = _analisis(aplicacion, conjunto)
    assert respuesta.status_code == 201, respuesta.text
    analisis: Json = respuesta.json()
    assert respuesta.headers["location"] == f"/api/v1/analyses/{analisis['id']}"
    assert (analisis["conjuntoId"], analisis["motorVersion"]) == (conjunto, ENGINE_VERSION)
    puntaje, facultad = analisis["variables"]
    assert [r["tipo"] for r in facultad["resultados"]] == [
        "medida", "no_admitida", "no_admitida", "medida", "no_admitida", "no_admitida",
        "tabla_frecuencias", "no_admitida",
    ]  # fmt: skip
    assert puntaje["resultados"][1]["valor"] == 74.125

    recuperado = aplicacion.get(respuesta.headers["location"])
    assert recuperado.status_code == 200, recuperado.text
    assert recuperado.json() == {**analisis, "motorVersionVigente": ENGINE_VERSION}

    metadatos = base[ANALYSES].find_one({"tipo": "analisis"})
    conjunto_guardado = base[DATASETS].find_one({"tipo": "conjunto"})
    assert metadatos["_id"] == ObjectId(analisis["id"])
    assert (metadatos["conjuntoId"], metadatos["propietario"], metadatos["expiraEn"]) == (
        ObjectId(conjunto),
        conjunto_guardado["propietario"],
        conjunto_guardado["expiraEn"],
    )
    assert (metadatos["variables"], metadatos["medidas"], metadatos["motorVersion"]) == (
        ["Puntaje", "Facultad"],
        MEDIDAS,
        ENGINE_VERSION,
    )
    assert base[ANALYSES].count_documents({"tipo": "bloque", "analisisId": metadatos["_id"]}) >= 1


def test_la_misma_peticion_cien_veces_da_la_misma_respuesta_byte_a_byte(
    aplicacion: TestClient, base: Any
) -> None:
    """RF-API-04 y regla invariable 1: ignorando las marcas de tiempo, como pide el E-16.

    Cada petición vuelve a leer el conjunto y a calcularlo todo: el análisis guardado solo
    aporta su fecha de registro. Repetirla no crea nada nuevo.
    """
    conjunto = _crear(aplicacion)
    respuestas = [
        _analisis(aplicacion, conjunto, percentiles=[90], medidas=[*MEDIDAS, "percentil"])
        for _ in range(100)
    ]
    assert {r.status_code for r in respuestas} == {201}
    assert len({_sin_fecha(r.content) for r in respuestas}) == 1
    assert len({r.content for r in respuestas}) == 1
    assert base[ANALYSES].count_documents({"tipo": "analisis"}) == 1


def test_cambiar_la_escala_de_una_variable_da_otro_analisis(aplicacion: TestClient) -> None:
    """RF-API-04: el identificador depende de los datos tal como están tipificados."""
    conjunto = _crear(aplicacion)
    antes = _analisis(aplicacion, conjunto).json()
    cambio = aplicacion.patch(
        f"/api/v1/datasets/{conjunto}/variables/Puntaje", json={"escala": "nominal"}
    )
    assert cambio.status_code == 200, cambio.text
    despues = _analisis(aplicacion, conjunto).json()
    assert despues["id"] != antes["id"]
    assert despues["variables"][0]["resultados"][1]["tipo"] == "no_admitida"
    assert aplicacion.get(f"/api/v1/analyses/{antes['id']}").status_code == 200


def test_un_analisis_de_otra_sesion_no_existe(aplicacion: TestClient) -> None:
    """RF-SES-10."""
    conjunto = _crear(aplicacion)
    analisis = _analisis(aplicacion, conjunto).json()
    with _otra_sesion(aplicacion) as otra:
        assert otra.get(f"/api/v1/analyses/{analisis['id']}").status_code == 404
        assert _analisis(otra, conjunto).status_code == 404
    assert aplicacion.get(f"/api/v1/analyses/{analisis['id']}").status_code == 200


def test_eliminar_el_conjunto_elimina_sus_analisis(aplicacion: TestClient, base: Any) -> None:
    conjunto = _crear(aplicacion)
    analisis = _analisis(aplicacion, conjunto).json()
    assert aplicacion.delete(f"/api/v1/datasets/{conjunto}").status_code == 204
    assert aplicacion.get(f"/api/v1/analyses/{analisis['id']}").status_code == 404
    assert base[ANALYSES].count_documents({}) == 0


def test_una_variable_o_una_medida_que_no_existen_se_rechazan_sin_registrar_nada(
    aplicacion: TestClient, base: Any
) -> None:
    conjunto = _crear(aplicacion)
    respuesta = _analisis(aplicacion, conjunto, variables=["Edad"], medidas=["coeficiente_gini"])
    assert respuesta.status_code == 422
    assert [(d["ubicacion"], d["tipo"]) for d in respuesta.json()["detalles"]] == [
        (["body", "variables", 0], "variable_inexistente"),
        (["body", "medidas", 0], "medida_inexistente"),
    ]
    assert base[ANALYSES].count_documents({}) == 0


def test_el_analisis_y_el_grafico_leen_sus_variables_fuera_del_bucle_de_eventos(
    aplicacion: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-REN-06: leer 100 000 filas de una variable y tipificarlas es trabajo de CPU. Medido
    con 20 usuarios en sesión: el cálculo del tamaño de muestra, 1 ms en la aplicación, tardaba
    hasta 400 ms en el servidor esperando a que el bucle de eventos quedara libre."""
    en_el_bucle: list[bool] = []

    def espia(stored: Any, names: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            en_el_bucle.append(False)
        else:
            en_el_bucle.append(True)
        return typed_columns(stored, names)

    monkeypatch.setattr(analyses_api, "typed_columns", espia)
    monkeypatch.setattr(charts_api, "typed_columns", espia)
    conjunto = _crear(aplicacion)
    assert _analisis(aplicacion, conjunto).status_code == 201
    grafico = {"conjuntoId": conjunto, "variable": "Puntaje", "tipo": "histograma"}
    assert aplicacion.post("/api/v1/charts", json=grafico).status_code == 200
    assert en_el_bucle == [False, False]


def test_un_analisis_que_no_existe_responde_404(aplicacion: TestClient) -> None:
    assert aplicacion.get(f"/api/v1/analyses/{ObjectId()}").status_code == 404


def _no_encontrado(respuesta: Any, tipo: str, ubicacion: list[str | int]) -> None:
    """RF-API-03 y RF-IUS-07: qué no existe, dónde se pidió y qué hacer, en el mensaje y en detalles."""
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


def test_un_analisis_de_un_conjunto_que_no_existe_localiza_el_conjunto_en_el_cuerpo(
    aplicacion: TestClient,
) -> None:
    respuesta = _analisis(aplicacion, str(ObjectId()))
    _no_encontrado(respuesta, "conjunto_inexistente", ["body", "conjuntoId"])


def test_un_analisis_pedido_por_su_identificador_que_no_existe_lo_localiza_en_la_ruta(
    aplicacion: TestClient,
) -> None:
    respuesta = aplicacion.get(f"/api/v1/analyses/{ObjectId()}")
    _no_encontrado(respuesta, "analisis_inexistente", ["path", "id"])


# ─────────────────────────────── gráficos ───────────────────────────────


def test_un_grafico_usa_los_datos_guardados_y_no_modifica_nada(
    aplicacion: TestClient, base: Any
) -> None:
    """RF-GRA-04 y RF-API-04: el histograma usa la tabla que daría el análisis."""
    conjunto = _crear(aplicacion)
    documentos = base[DATASETS].count_documents({}) + base[ANALYSES].count_documents({})
    respuesta = aplicacion.post(
        "/api/v1/charts", json={"conjuntoId": conjunto, "variable": "Puntaje", "tipo": "histograma"}
    )
    assert respuesta.status_code == 200, respuesta.text
    grafico = respuesta.json()
    assert (grafico["tipo"], grafico["nCasos"], grafico["motorVersion"]) == (
        "histograma",
        24,
        ENGINE_VERSION,
    )
    assert base[DATASETS].count_documents({}) + base[ANALYSES].count_documents({}) == documentos

    tabla = next(
        r
        for r in _analisis(aplicacion, conjunto, variables=["Puntaje"]).json()["variables"][0][
            "resultados"
        ]
        if r["tipo"] == "tabla_frecuencias"
    )
    assert grafico["datos"] == tabla


def test_un_grafico_de_lineas_por_filas_trae_como_datos_los_puntos_que_dibuja(
    aplicacion: TestClient,
) -> None:
    """RNF-ACC-05: los datos que sustentan la figura van en ``datos``, como la tabla de frecuencias
    del histograma o los cuartiles de la caja. En las líneas por filas o por otra variable eran
    ``null``. Son los valores tal cual, así que no llevan explicación."""
    conjunto = _crear(aplicacion)
    peticion = {
        "conjuntoId": conjunto,
        "variable": "Puntaje",
        "tipo": "lineas",
        "criterioOrden": "indice_fila",
    }
    respuesta = aplicacion.post("/api/v1/charts", json=peticion)
    assert respuesta.status_code == 200, respuesta.text
    grafico = respuesta.json()
    (traza,) = grafico["especificacion"]["data"]
    assert grafico["datos"] == {
        "tipo": "serie",
        "criterioOrden": "indice_fila",
        "variableOrden": None,
        "x": traza["x"],
        "y": traza["y"],
        "nValido": 24,
        "nOmitido": 0,
    }
    assert (grafico["datos"]["x"], grafico["datos"]["y"]) == (list(range(1, 25)), PUNTAJE)


def test_la_misma_peticion_de_grafico_cien_veces_da_la_misma_respuesta(
    aplicacion: TestClient,
) -> None:
    conjunto = _crear(aplicacion)
    peticion = {"conjuntoId": conjunto, "variable": "Puntaje", "tipo": "caja"}
    respuestas = {aplicacion.post("/api/v1/charts", json=peticion).content for _ in range(100)}
    assert len(respuestas) == 1


def test_el_grafico_trae_sus_imagenes_dibujadas_de_su_misma_especificacion(
    aplicacion: TestClient,
) -> None:
    """RF-GRA-06 y RF-GRA-10 (E-21): PNG a 300 ppp y SVG, y la misma petición da las mismas."""
    conjunto = _crear(aplicacion)
    peticion = {
        "conjuntoId": conjunto,
        "variable": "Puntaje",
        "tipo": "histograma",
        "representaciones": ["png", "svg"],
    }
    respuesta = aplicacion.post("/api/v1/charts", json=peticion)
    assert respuesta.status_code == 200, respuesta.text
    grafico = respuesta.json()
    png = base64.b64decode(grafico["png"], validate=True)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", png[16:24]) == (3000, 1875)
    assert b"pHYs" + struct.pack(">IIB", 11811, 11811, 1) in png[:128]
    svg = grafico["svg"]
    assert svg.startswith("<svg") and "Histograma de Puntaje" in svg
    assert re.findall(r'<g class="xtick"><text[^>]*>([^<]+)</text>', svg) == [
        "30", "45", "60", "75", "90", "105",
    ]  # fmt: skip

    # La especificación es la misma que sin imágenes: las imágenes derivan de ella.
    sin_imagenes = aplicacion.post(
        "/api/v1/charts", json={**peticion, "representaciones": []}
    ).json()
    assert grafico["especificacion"] == sin_imagenes["especificacion"]
    assert (sin_imagenes["png"], sin_imagenes["svg"]) == (None, None)
    assert aplicacion.post("/api/v1/charts", json=peticion).content == respuesta.content


def test_sin_navegador_que_las_dibuje_las_imagenes_no_se_inventan(
    aplicacion: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def sin_chrome(*args: Any, **kwargs: Any) -> bytes:
        raise ChartImageError("simulado")

    monkeypatch.setattr(ChartRenderer, "render", sin_chrome)
    conjunto = _crear(aplicacion)
    respuesta = aplicacion.post(
        "/api/v1/charts",
        json={
            "conjuntoId": conjunto,
            "variable": "Puntaje",
            "tipo": "histograma",
            "representaciones": ["svg"],
        },
    )
    assert respuesta.status_code == 503
    assert respuesta.json()["codigo"] == "imagenes_no_disponibles"
    assert respuesta.json()["mensaje"] == text("errores", "imagenes_no_disponibles")
    assert respuesta.headers["retry-after"] == "30"
    # Sin imágenes, el gráfico se sigue generando.
    del_grafico = aplicacion.post(
        "/api/v1/charts", json={"conjuntoId": conjunto, "variable": "Puntaje", "tipo": "histograma"}
    )
    assert del_grafico.status_code == 200


def test_un_grafico_de_un_conjunto_ajeno_no_existe(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion)
    with _otra_sesion(aplicacion) as otra:
        respuesta = otra.post(
            "/api/v1/charts",
            json={"conjuntoId": conjunto, "variable": "Puntaje", "tipo": "histograma"},
        )
    assert respuesta.status_code == 404
    # Para otra sesión no existe, y se dice igual que si no existiera (RF-SES-10).
    _no_encontrado(respuesta, "conjunto_inexistente", ["body", "conjuntoId"])


def test_un_grafico_que_no_procede_se_rechaza_con_su_motivo(aplicacion: TestClient) -> None:
    """Tabla 41: histograma de Facultad."""
    conjunto = _crear(aplicacion)
    respuesta = aplicacion.post(
        "/api/v1/charts",
        json={"conjuntoId": conjunto, "variable": "Facultad", "tipo": "histograma"},
    )
    assert respuesta.status_code == 422
    (detalle,) = respuesta.json()["detalles"]
    assert (detalle["ubicacion"], detalle["tipo"], detalle["columna"]) == (
        ["body", "tipo"],
        "grafico_no_admitido",
        "Facultad",
    )
    assert "«Facultad» es nominal" in detalle["mensaje"]
