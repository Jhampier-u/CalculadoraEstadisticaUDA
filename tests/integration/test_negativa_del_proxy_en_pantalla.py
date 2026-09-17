"""La negativa del proxy a un envío demasiado grande, para quien usa la pantalla (E-28, RNF-USA-07).

Un envío que pasa del límite general del proxy lo rechaza Nginx, que pide el mensaje a la aplicación
en ``/interno/envio-demasiado-grande``, sin el cuerpo. Ese mensaje estaba pensado para la interfaz de
programación: aconseja importar el conjunto «como archivo CSV, TSV o XLSX, que ocupa menos que en
JSON». Pero el mismo rechazo le llega a quien pega más de lo que cabe en la rejilla, que no sabe qué
es JSON ni lo ha enviado (nota de WP5 en la integración). La aplicación no puede saber de dónde venía
el envío, porque lo que le llega es la ruta interna: se lo dice el proxy, en ``X-Rejected-Audience``.

Sin servicios: la ruta interna no usa la base de datos.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.proxy import AUDIENCE_HEADER, DECLARED_LENGTH_HEADER, REJECTED_BODY_PATH
from app.resources import text
from app.services.health import DependencyCheck

MIB = 1024 * 1024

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
    "CE_REGISTRO_ACTIVO": False,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 1000,
    "CE_NIVEL_LOG": "WARNING",
}


async def _responde() -> None:
    return None


def _cliente() -> TestClient:
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def _negativa(cabeceras: dict[str, str]) -> tuple[int, dict[str, object]]:
    with _cliente() as cliente:
        respuesta = cliente.get(REJECTED_BODY_PATH, headers=cabeceras)
    cuerpo: dict[str, object] = respuesta.json()
    return respuesta.status_code, cuerpo


def test_un_pegado_demasiado_grande_se_explica_a_quien_usa_la_pantalla() -> None:
    estado, cuerpo = _negativa({AUDIENCE_HEADER: "screen", DECLARED_LENGTH_HEADER: str(12 * MIB)})
    assert estado == 413
    assert cuerpo["codigo"] == "envio_demasiado_grande"
    assert cuerpo["detalles"] == []
    mensaje = str(cuerpo["mensaje"])
    assert mensaje == text(
        "errores", "cuerpo_demasiado_grande_pantalla", recibido="12.00", limite=10
    )
    assert "12.00 MB" in mensaje and "10 MB" in mensaje
    assert "JSON" not in mensaje


def test_sin_tamano_tambien_se_explica_a_quien_usa_la_pantalla() -> None:
    estado, cuerpo = _negativa({AUDIENCE_HEADER: "screen"})
    assert estado == 413
    assert cuerpo["mensaje"] == text(
        "errores", "cuerpo_demasiado_grande_sin_tamano_pantalla", limite=10
    )
    assert "JSON" not in str(cuerpo["mensaje"])


@pytest.mark.parametrize("destinatario", [None, "api", "otra-cosa"])
def test_a_la_interfaz_de_programacion_le_sigue_diciendo_como_cargar_un_conjunto_grande(
    destinatario: str | None,
) -> None:
    """Sin la cabecera, o con cualquier otro valor, el mensaje es el de siempre: la negativa se pedía
    así antes de la E-28, y la interfaz de programación es la que puede cargar un JSON."""
    cabeceras = {DECLARED_LENGTH_HEADER: str(12 * MIB)}
    if destinatario is not None:
        cabeceras[AUDIENCE_HEADER] = destinatario
    estado, cuerpo = _negativa(cabeceras)
    assert estado == 413
    assert cuerpo["mensaje"] == text(
        "errores", "cuerpo_demasiado_grande", recibido="12.00", limite=10
    )


def test_los_textos_de_la_pantalla_dicen_que_hacer_sin_jerga() -> None:
    """RNF-USA-07: la causa y lo que se puede hacer, en las palabras de la pantalla."""
    for clave, valores in (
        ("cuerpo_demasiado_grande_pantalla", {"recibido": "12.00", "limite": 10}),
        ("cuerpo_demasiado_grande_sin_tamano_pantalla", {"limite": 10}),
    ):
        mensaje = text("errores", clave, **valores)
        for jerga in ("JSON", "envío", "petición", "cuerpo", "API", "/api"):
            assert jerga not in mensaje, (clave, jerga)
        assert "impórtelo como archivo" in mensaje
