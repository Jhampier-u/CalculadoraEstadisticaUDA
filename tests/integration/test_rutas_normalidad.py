"""Ruta de la prueba de normalidad sobre conjuntos guardados (Tabla 14, Anexos A.8 y B.9, ERS v1.8).

La aplicación arranca contra el MongoDB efímero de ``tests/conftest.py``. Lo que se comprueba
aquí es lo que las pruebas del servicio no pueden ver: que la ruta lee los datos guardados de la
sesión y da los valores del Anexo B.9, que no escribe nada, que la misma petición da la misma
respuesta byte a byte, que un conjunto ajeno no existe y que los rechazos llegan con su motivo.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.config import Settings
from app.main import create_app
from app.repositories.collections import ANALYSES, DATASETS
from app.resources import text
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
FACULTAD = ["Administración", "Filosofía", "Ciencia y Tecnología", "Diseño"] * 6
ANEXO_B1 = {
    "nombre": "Anexo B.1",
    "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
    "filas": [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)],
}
TRES = ["anderson_darling", "kolmogorov_smirnov", "shapiro_wilk"]

# Anexo B.9: R 4.5.3, stats::shapiro.test y nortest 1.0.4 (ad.test y lillie.test), 17 cifras.
ANEXO_B9_PUNTAJE = {
    "shapiro_wilk": (0.91648248632029827, 0.048860008850896704),
    "anderson_darling": (0.44551987560449291, 0.25944457857778441),
    "kolmogorov_smirnov": (0.12863685658654031, 0.3842318476128046),
}
TOLERANCIA = 1e-12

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


def _crear(cliente: TestClient) -> str:
    respuesta = cliente.post("/api/v1/datasets", json=ANEXO_B1)
    assert respuesta.status_code == 201, respuesta.text
    identificador: str = respuesta.json()["id"]
    return identificador


def _normalidad(cliente: TestClient, conjunto: str, **campos: Any) -> Any:
    cuerpo = {"conjuntoId": conjunto, "variables": ["Puntaje"], "pruebas": TRES, **campos}
    return cliente.post("/api/v1/normality", json=cuerpo)


def test_la_prueba_lee_los_datos_guardados_y_da_los_valores_del_anexo_b9(
    aplicacion: TestClient, base: Any
) -> None:
    conjunto = _crear(aplicacion)
    documentos = base[DATASETS].count_documents({}) + base[ANALYSES].count_documents({})
    respuesta = _normalidad(aplicacion, conjunto)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo["conjuntoId"], cuerpo["motorVersion"]) == (conjunto, ENGINE_VERSION)
    (variable,) = cuerpo["variables"]
    assert variable["variable"] == "Puntaje"
    assert variable["pruebasRecomendadas"] == ["shapiro_wilk"]
    assert [r["prueba"] for r in variable["resultados"]] == TRES
    for resultado in variable["resultados"]:
        estadistico, valor_p = ANEXO_B9_PUNTAJE[resultado["prueba"]]
        assert resultado["estadistico"] == pytest.approx(estadistico, rel=TOLERANCIA)
        assert resultado["valorP"] == pytest.approx(valor_p, rel=TOLERANCIA)
        assert (resultado["nValidos"], resultado["nOmitidos"], resultado["alfa"]) == (24, 0, 0.05)
        assert resultado["explicacion"]["sustitucion"].startswith("n = 24 ; x̄ = 74.125")
    shapiro = variable["resultados"][2]
    assert (shapiro["rechazaNormalidad"], shapiro["recomendada"]) == (True, True)
    assert shapiro["conclusion"].startswith("p = 0.04886 < 0.05")
    assert len(variable["qq"]["teoricos"]) == len(variable["qq"]["observados"]) == 24
    # No guarda nada (RF-API-04).
    assert base[DATASETS].count_documents({}) + base[ANALYSES].count_documents({}) == documentos


def test_la_misma_peticion_cien_veces_da_la_misma_respuesta_byte_a_byte(
    aplicacion: TestClient,
) -> None:
    conjunto = _crear(aplicacion)
    primera = _normalidad(aplicacion, conjunto).content
    assert all(_normalidad(aplicacion, conjunto).content == primera for _ in range(100))


def test_una_variable_que_no_es_metrica_se_rechaza_con_su_motivo(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion)
    respuesta = _normalidad(aplicacion, conjunto, variables=["Puntaje", "Facultad"])
    assert respuesta.status_code == 422
    (detalle,) = respuesta.json()["detalles"]
    assert (detalle["ubicacion"], detalle["tipo"], detalle["columna"]) == (
        ["body", "variables", 1],
        "medida_no_admitida",
        "Facultad",
    )
    assert "«Facultad» es nominal" in detalle["mensaje"]


def test_una_variable_que_no_existe_se_rechaza_en_su_posicion(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion)
    respuesta = _normalidad(aplicacion, conjunto, variables=["Edad"])
    assert respuesta.status_code == 422
    (detalle,) = respuesta.json()["detalles"]
    assert (detalle["ubicacion"], detalle["tipo"]) == (
        ["body", "variables", 0],
        "variable_inexistente",
    )


def test_un_conjunto_que_no_existe_o_es_de_otra_sesion_no_existe(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion)
    guardada = aplicacion.cookies.get(SESSION_COOKIE)
    aplicacion.cookies.clear()
    try:
        respuestas = [_normalidad(aplicacion, conjunto), _normalidad(aplicacion, str(ObjectId()))]
    finally:
        aplicacion.cookies.clear()
        if guardada is not None:
            aplicacion.cookies.set(SESSION_COOKIE, guardada)
    mensaje = text("errores", "conjunto_inexistente")
    for respuesta in respuestas:
        assert respuesta.status_code == 404, respuesta.text
        assert respuesta.json() == {
            "codigo": "no_encontrado",
            "mensaje": mensaje,
            "detalles": [
                {
                    "ubicacion": ["body", "conjuntoId"],
                    "fila": None,
                    "columna": None,
                    "tipo": "conjunto_inexistente",
                    "mensaje": mensaje,
                }
            ],
        }


def test_la_ruta_esta_en_la_especificacion_publicada(aplicacion: TestClient) -> None:
    especificacion: Json = aplicacion.get("/api/v1/openapi.json").json()
    operacion = especificacion["paths"]["/api/v1/normality"]["post"]
    assert operacion["tags"] == ["Normalidad"]
    assert {"200", "404", "422"} <= set(operacion["responses"])
