"""Tamaño de muestra por la interfaz de programación (E-16, CU-07, Tabla 19).

No necesita conjunto de datos ni base de datos (RF-MUE-09), así que tampoco sesión: estas
pruebas arrancan la aplicación sin MongoDB.

Los valores de la Tabla 40 se transcriben de la ERS, sin importarlos de la aplicación.

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.health import DependencyCheck
from core.version import ENGINE_VERSION

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
    "CE_MONGO_BD": "ce_uda_pruebas",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 200,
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

# Tabla 40.
M1 = {
    "calculo": "tamano_muestra",
    "parametro": "proporcion",
    "nivelConfianza": 0.95,
    "margenError": 0.05,
    "proporcion": 0.5,
}
CASOS: dict[str, tuple[dict[str, Any], float, int]] = {
    "M-1": (M1, 384.145882, 385),
    "M-2": ({**M1, "tamanoPoblacion": 8500}, 367.576987, 368),
    "M-3": ({"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15}, 216.082059, 217),
    "M-4": ({"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15, "tamanoPoblacion": 8500}, 210.749306, 211),
}  # fmt: skip
M5 = {"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95, "tamanoMuestra": 384, "proporcion": 0.5}  # fmt: skip
Z_95 = 1.959964


async def _responde() -> None:
    return None


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


def _seis(valor: float) -> float:
    return round(valor, 6)


@pytest.mark.parametrize("caso", list(CASOS))
def test_los_cuatro_tamanos_de_muestra_de_la_tabla_40(cliente: TestClient, caso: str) -> None:
    peticion, sin_redondear, exigido = CASOS[caso]
    respuesta = cliente.post("/api/v1/sample-size", json=peticion)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo["calculo"], cuerpo["caso"], cuerpo["n"]) == ("tamano_muestra", caso, exigido)
    assert _seis(cuerpo["nSinRedondear"]) == sin_redondear
    assert _seis(cuerpo["z"]) == Z_95
    assert cuerpo["fcpAplicado"] is (caso in {"M-2", "M-4"})
    assert cuerpo["motorVersion"] == ENGINE_VERSION
    assert cuerpo["explicacion"]["sustitucion"]


def test_el_margen_de_error_de_la_tabla_40(cliente: TestClient) -> None:
    """M-5: coherente con M-1, y con z = 1.96 de una tabla impresa daría 5.0010 %."""
    respuesta = cliente.post("/api/v1/sample-size", json=M5)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo["calculo"], cuerpo["caso"], cuerpo["tamanoMuestra"]) == (
        "margen_error",
        "M-5",
        384,
    )
    assert _seis(cuerpo["margenError"]) == 0.050009
    assert "(5.0009 %)" in cuerpo["explicacion"]["sustitucion"]


def test_sin_proporcion_estimada_se_usa_0_5_y_se_dice(cliente: TestClient) -> None:
    """RF-MUE-08."""
    peticion = {k: v for k, v in M1.items() if k != "proporcion"}
    cuerpo = cliente.post("/api/v1/sample-size", json=peticion).json()
    assert (cuerpo["proporcion"], cuerpo["proporcionSupuesta"], cuerpo["n"]) == (0.5, True, 385)
    assert "p = 0.5" in cuerpo["explicacion"]["convenio"]
    medias = cliente.post("/api/v1/sample-size", json=CASOS["M-3"][0]).json()
    assert (medias["proporcion"], medias["proporcionSupuesta"]) == (None, False)


def test_un_tamano_que_no_cabe_en_doble_precision_se_rechaza_con_el_motivo(
    cliente: TestClient,
) -> None:
    respuesta = cliente.post("/api/v1/sample-size", json={**M1, "margenError": 1e-200})
    assert respuesta.status_code == 422
    (detalle,) = respuesta.json()["detalles"]
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body"], "resultado_no_representable")
    assert detalle["mensaje"].startswith("El tamaño de muestra resultante supera el mayor valor")


def test_la_misma_peticion_cien_veces_da_la_misma_respuesta_byte_a_byte(
    cliente: TestClient,
) -> None:
    """RF-API-04 y regla invariable 1: sin marcas de tiempo que ignorar en esta respuesta."""
    respuestas = {
        cliente.post("/api/v1/sample-size", json=CASOS["M-4"][0]).content for _ in range(100)
    }
    assert len(respuestas) == 1
    assert not re.search(rb"creadoEn", next(iter(respuestas)))


def test_el_muestreo_no_necesita_sesion(cliente: TestClient) -> None:
    respuesta = cliente.post("/api/v1/sample-size", json=M5)
    assert respuesta.status_code == 200
    assert "set-cookie" not in respuesta.headers


def test_el_margen_de_error_de_una_media(cliente: TestClient) -> None:
    """Anexo A.6: E = z·s/√n = 1.959964 × 15 / √100."""
    peticion = {"calculo": "margen_error", "parametro": "media", "nivelConfianza": 0.95, "tamanoMuestra": 100, "desviacionTipica": 15}  # fmt: skip
    cuerpo = cliente.post("/api/v1/sample-size", json=peticion).json()
    assert (cuerpo["caso"], cuerpo["parametro"], cuerpo["proporcion"]) == ("M-5", "media", None)
    assert _seis(cuerpo["margenError"]) == 2.939946
