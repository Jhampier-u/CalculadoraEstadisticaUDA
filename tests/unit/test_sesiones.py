"""Sesión anónima mínima: el testigo que identifica al propietario de los datos (E-15).

Es el adelanto del E-25 que necesitan las rutas de conjuntos de datos para que cada
conjunto solo lo vea quien lo creó (RF-SES-10): un testigo aleatorio de 256 bits en una
cookie HttpOnly y SameSite, que se renueva en cada respuesta correcta. En la base no se
guarda el testigo, sino una huella con la clave de sesión: quien lea la base no puede
suplantar a nadie.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import session_owner
from app.config import Settings
from app.sessions import (
    ACCOUNT_COOKIE,
    ADMIN_HOURS,
    SESSION_COOKIE,
    SessionClaim,
    account_claim,
    account_cookie,
    account_of,
    account_options,
    admin_claim,
    admin_cookie,
    admin_of,
    cookie_options,
    is_valid_token,
    new_token,
    owner_id,
)

CLAVE = SecretStr("clave-de-pruebas-de-32-caracteres!")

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
    "CE_CLAVE_SESION": CLAVE.get_secret_value(),
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}


def test_un_testigo_nuevo_tiene_256_bits_y_no_se_repite() -> None:
    testigos = {new_token() for _ in range(1000)}
    assert len(testigos) == 1000
    assert all(len(t) == 43 and is_valid_token(t) for t in testigos)


@pytest.mark.parametrize(
    "valor", [None, "", "corto", "a" * 44, "a" * 42 + "=", "a" * 42 + "$", "{'$ne': ''}"]
)
def test_un_testigo_mal_formado_no_se_acepta(valor: str | None) -> None:
    assert is_valid_token(valor) is False


def test_el_propietario_es_una_huella_del_testigo_con_la_clave_de_sesion() -> None:
    testigo = new_token()
    propietario = owner_id(testigo, CLAVE)
    assert propietario.startswith("sesion:") and len(propietario) == len("sesion:") + 64
    assert testigo not in propietario
    assert owner_id(testigo, CLAVE) == propietario
    assert owner_id(testigo, SecretStr("otra-clave-de-pruebas-de-32-caracteres")) != propietario
    assert owner_id(new_token(), CLAVE) != propietario


def test_la_cookie_es_httponly_samesite_y_segura_siempre() -> None:
    """RNF-SEG-05: HttpOnly, Secure y SameSite. Secure no depende del despliegue: la
    aplicación se sirve por HTTPS (RF-COM-01) y los navegadores lo admiten en localhost."""
    for url in ("http://localhost:8000", "https://estadistica.uazuay.edu.ec"):
        opciones = cookie_options(Settings.model_validate({**AJUSTES, "CE_URL_BASE": url}))
        assert opciones == {
            "max_age": 24 * 3600,
            "httponly": True,
            "samesite": "lax",
            "secure": True,
            "path": "/",
        }, url


def test_la_cookie_lleva_el_prefijo_que_impide_fijarla_desde_otro_subdominio() -> None:
    """``__Host-`` obliga al navegador a exigir Secure, Path=/ y ningún dominio: otro
    subdominio de uazuay.edu.ec no puede escribir la sesión de nadie."""
    assert SESSION_COOKIE.startswith("__Host-")
    assert ACCOUNT_COOKIE.startswith("__Host-")
    opciones = cookie_options(Settings.model_validate(AJUSTES))
    assert (opciones["secure"], opciones["path"]) == (True, "/")
    assert (account_options()["secure"], account_options()["path"]) == (True, "/")


# ─────────────────────────────── dependencia ───────────────────────────────


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    app = FastAPI()
    app.state.settings = Settings.model_validate(AJUSTES)

    @app.get("/propietario")
    async def propietario(dueno: Annotated[str, Depends(session_owner)]) -> dict[str, str]:
        return {"propietario": dueno}

    @app.get("/ajeno")
    async def ajeno(dueno: Annotated[str, Depends(session_owner)]) -> None:
        raise HTTPException(status_code=404)

    with TestClient(app, base_url="https://testserver") as client:
        yield client


def test_la_primera_peticion_recibe_una_sesion(cliente: TestClient) -> None:
    respuesta = cliente.get("/propietario")
    testigo = respuesta.cookies[SESSION_COOKIE]
    assert is_valid_token(testigo)
    assert respuesta.json() == {"propietario": owner_id(testigo, CLAVE)}
    cabecera = respuesta.headers["set-cookie"].lower()
    assert "httponly" in cabecera and "samesite=lax" in cabecera and "max-age=86400" in cabecera


def test_una_sesion_valida_se_conserva_y_se_renueva(cliente: TestClient) -> None:
    primera = cliente.get("/propietario")
    segunda = cliente.get("/propietario")
    assert segunda.json() == primera.json()
    assert segunda.cookies[SESSION_COOKIE] == primera.cookies[SESSION_COOKIE]


def test_una_respuesta_de_error_no_crea_ni_renueva_la_sesion(cliente: TestClient) -> None:
    """Solo una respuesta correcta lleva la cookie. Una de error no ha guardado nada a nombre
    de la sesión, así que no hace falta crearla, y la que ya tiene el navegador sigue igual."""
    assert "set-cookie" not in cliente.get("/ajeno").headers
    testigo = cliente.get("/propietario").cookies[SESSION_COOKIE]
    respuesta = cliente.get("/ajeno")
    assert respuesta.status_code == 404 and "set-cookie" not in respuesta.headers
    assert cliente.get("/propietario").cookies[SESSION_COOKIE] == testigo


def test_una_cookie_manipulada_se_sustituye_por_una_sesion_nueva(cliente: TestClient) -> None:
    cliente.cookies.set(SESSION_COOKIE, "{'$ne': ''}")
    respuesta = cliente.get("/propietario")
    testigo = respuesta.cookies[SESSION_COOKIE]
    assert is_valid_token(testigo)
    assert respuesta.json() == {"propietario": owner_id(testigo, CLAVE)}


# ─────────────────── sesión del administrador de contenidos (E-24) ───────────────────


def test_la_sesion_de_administrador_va_firmada_y_caduca() -> None:
    """RF-SES-11: la puerta es provisional, pero su sesión no se puede falsificar."""
    ahora = 1_800_000_000
    usuario = "a" * 24
    galleta = admin_cookie(usuario, 0, CLAVE, now=ahora)
    assert admin_of(galleta, CLAVE, now=ahora) == usuario
    assert admin_of(galleta, CLAVE, now=ahora + ADMIN_HOURS * 3600) is None
    assert admin_of(galleta, SecretStr("otra clave de treinta y dos caracteres"), now=ahora) is None


@pytest.mark.parametrize(
    "valor",
    [
        None,
        "",
        "sin-partes",
        "a:b:c",
        "a:b:c:d",
        "zzz:0:1800000000:" + "0" * 64,
        "a" * 24 + ":x:1800000000:" + "0" * 64,
        "a" * 24 + ":0:x:" + "0" * 64,
        "a" * 24 + ":-1:1800000000:" + "0" * 64,
    ],
)
def test_una_sesion_firmada_con_otra_forma_se_descarta(valor: str | None) -> None:
    assert admin_of(valor, CLAVE, now=1_800_000_000) is None
    assert account_of(valor, CLAVE, now=1_800_000_000) is None


@pytest.mark.parametrize(
    ("fabrica", "lectura"),
    [(account_cookie, account_claim), (admin_cookie, admin_claim)],
    ids=["cuenta", "administracion"],
)
def test_la_sesion_lleva_firmada_su_generacion(fabrica: Any, lectura: Any) -> None:
    """ASVS 4.0 V3.3.1 (E-27): salir invalida en el servidor todas las cookies anteriores.

    Cada usuario tiene una generación de sesión que se incrementa al salir. La cookie la lleva
    firmada: quien la cambie a mano para ponerla al día invalida la firma.
    """
    ahora = 1_800_000_000
    usuario = "b" * 24
    galleta = fabrica(usuario, 3, CLAVE, now=ahora)
    assert lectura(galleta, CLAVE, now=ahora) == SessionClaim(user=usuario, generation=3)
    retocada = galleta.replace(f"{usuario}:3:", f"{usuario}:4:", 1)
    assert lectura(retocada, CLAVE, now=ahora) is None


def test_una_cookie_de_cuenta_no_vale_como_de_administracion() -> None:
    """Las firmas llevan cada una su nombre: la de una cuenta no abre la administración."""
    ahora = 1_800_000_000
    galleta = account_cookie("c" * 24, 0, CLAVE, now=ahora)
    assert admin_of(galleta, CLAVE, now=ahora) is None
