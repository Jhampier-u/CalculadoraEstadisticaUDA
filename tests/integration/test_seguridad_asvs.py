"""Controles de ASVS 4.0.3 nivel 1 que no necesitan base de datos (E-28, RNF-SEG-01).

La revisión de conformidad del E-28 encontró cinco controles de nivel 1 que la auditoría del
E-27 no vio. Aquí están los que se comprueban sin MongoDB, o con un MongoDB que no responde:

- **V4.2.2 y V13.2.3, falsificación de peticiones (CSRF).** Una petición que cambia algo y
  llega desde otra página no se atiende. ``SameSite=Lax`` no bastaba: una página de otro
  subdominio de uazuay.edu.ec es del mismo sitio, y el navegador le manda las cookies.
- **V3.3.1, salir.** Si la base de datos no responde, salir no puede fingir que ha salido: la
  sesión sigue abierta en el servidor y la cookie tiene que seguir en el navegador para volver
  a intentarlo.
- **V14.4.2, respuestas de la interfaz de programación.** Toda respuesta JSON de ``/api/`` se
  descarga como archivo si alguien la abre en el navegador, con lo que ningún JSON manipulado
  se interpreta como página.

Y tres que salieron al hacer la matriz de nivel 1 (``informes/asvs-nivel-1.md``): V12.5.1, que
``/static`` sirva solo lo que la pantalla usa; V14.4.1, el juego de caracteres de lo que es XML;
y V14.4.7, que ninguna página se deje enmarcar.

Escritas antes que la implementación.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.applications import Starlette
from starlette.routing import Mount

from app.config import Settings
from app.main import create_app
from app.resources import text
from app.security import ExtensionStaticFiles
from app.services.health import DependencyCheck
from app.sessions import ACCOUNT_COOKIE, ADMIN_COOKIE, account_cookie, admin_cookie
from arbol_html import analizar

CLAVE_SESION = "clave-de-pruebas-de-32-caracteres!"

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "https://estadistica.uazuay.edu.ec",
    "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
    "CE_MONGO_BD": "ce_uda_pruebas",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 200,
    "CE_MAX_MB_ARCHIVO": 1,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": CLAVE_SESION,
    "CE_REGISTRO_ACTIVO": False,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

HX = {"HX-Request": "true"}
API_JSON = 'attachment; filename="api.json"'

# Tabla 40, caso M-1: no necesita datos ni base de datos (RF-MUE-09).
MUESTRA = {
    "calculo": "tamano_muestra",
    "parametro": "proporcion",
    "nivelConfianza": 0.95,
    "margenError": 0.05,
    "proporcion": 0.5,
}
CONJUNTO = "6650a1b2c3d4e5f6a7b8c9d0"


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


async def _responde() -> None:
    return None


def _aplicacion(**cambios: object) -> FastAPI:
    """La aplicación sin MongoDB, con dos rutas de la interfaz que no existen en producción."""
    app = create_app(
        settings=Settings.model_validate({**AJUSTES, **cambios}),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )

    @app.get("/api/v1/prueba/fallo")
    async def falla() -> None:
        raise RuntimeError("fallo interno")

    @app.get("/api/v1/prueba/descarga")
    async def descarga() -> JSONResponse:
        # Como las exportaciones y la descarga de datos: la respuesta ya dice cómo se llama.
        return JSONResponse(
            {"propio": True}, headers={"Content-Disposition": 'attachment; filename="propio.json"'}
        )

    return app


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    with TestClient(
        _aplicacion(), base_url="https://testserver", raise_server_exceptions=False
    ) as client:
        yield client


# ─────────────────────── falsificación de peticiones (V4.2.2, V13.2.3) ───────────────────────

ESCRITURAS: list[tuple[str, str, dict[str, Any]]] = [
    ("POST", "/api/v1/sample-size", {"json": MUESTRA}),
    ("POST", "/api/v1/datasets", {"json": {"nombre": "X", "columnas": [], "filas": []}}),
    ("DELETE", f"/api/v1/datasets/{CONJUNTO}", {}),
    ("PATCH", f"/api/v1/datasets/{CONJUNTO}/variables/Puntaje", {"json": {"escala": "nominal"}}),
    ("PUT", "/api/v1/sample-size", {"json": MUESTRA}),
    ("POST", "/fragmentos/recorrido/salir", {"headers": HX}),
    ("POST", "/fragmentos/cuenta/salir", {"headers": HX}),
    ("POST", "/fragmentos/cuenta/borrar", {"data": {"confirmado": "true"}, "headers": HX}),
    ("POST", "/admin/entrar", {"data": {"clave": "clave-de-administracion-de-32-caracteres!"}}),
    ("POST", "/admin/salir", {}),
]
IDS_ESCRITURAS = [f"{metodo} {ruta}" for metodo, ruta, _ in ESCRITURAS]


def _pedir(
    cliente: TestClient, metodo: str, ruta: str, opciones: dict[str, Any], **cabeceras: str
) -> Any:
    return cliente.request(
        metodo, ruta, **{**opciones, "headers": {**opciones.get("headers", {}), **cabeceras}}
    )


def _es_la_negativa_de_origen(respuesta: Any) -> None:
    assert respuesta.status_code == 403, respuesta.text
    assert respuesta.json() == {
        "codigo": "origen_no_permitido",
        "mensaje": text("errores", "origen_no_permitido"),
        "detalles": [],
    }


@pytest.mark.parametrize(("metodo", "ruta", "opciones"), ESCRITURAS, ids=IDS_ESCRITURAS)
def test_una_peticion_de_otro_sitio_se_rechaza(
    cliente: TestClient, metodo: str, ruta: str, opciones: dict[str, Any]
) -> None:
    """Un formulario de otra web que el navegador envía con las cookies de quien lo visita."""
    respuesta = _pedir(
        cliente,
        metodo,
        ruta,
        opciones,
        **{"Sec-Fetch-Site": "cross-site", "Origin": "https://atacante.example"},
    )
    _es_la_negativa_de_origen(respuesta)


@pytest.mark.parametrize(("metodo", "ruta", "opciones"), ESCRITURAS, ids=IDS_ESCRITURAS)
def test_una_peticion_de_un_subdominio_hermano_se_rechaza(
    cliente: TestClient, metodo: str, ruta: str, opciones: dict[str, Any]
) -> None:
    """``SameSite=Lax`` no la frena: otra web de uazuay.edu.ec es del mismo sitio.

    Es el ataque que anotó la revisión contra ``POST /fragmentos/cuenta/borrar``: cualquier
    página alojada en otro subdominio de la Universidad podía borrarle la cuenta a quien la
    visitara con la sesión abierta.
    """
    respuesta = _pedir(
        cliente,
        metodo,
        ruta,
        opciones,
        **{"Sec-Fetch-Site": "same-site", "Origin": "https://blogs.uazuay.edu.ec"},
    )
    _es_la_negativa_de_origen(respuesta)


@pytest.mark.parametrize(
    "origen",
    [
        "https://atacante.example",
        "https://blogs.uazuay.edu.ec",
        "null",
        "http://estadistica.uazuay.edu.ec",
        "https://estadistica.uazuay.edu.ec:8443",
        "http://testserver",
        "no es un origen",
    ],
)
def test_sin_sec_fetch_site_se_decide_por_el_origin(cliente: TestClient, origen: str) -> None:
    """Un navegador que no envía ``Sec-Fetch-Site`` envía ``Origin`` en toda petición que
    modifica algo: si no es el de la aplicación, no se atiende. «null» es el de un documento
    sin origen, como un iframe aislado, y tampoco vale."""
    respuesta = cliente.post("/api/v1/sample-size", json=MUESTRA, headers={"Origin": origen})
    _es_la_negativa_de_origen(respuesta)


@pytest.mark.parametrize(
    "cabeceras",
    [
        {"Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "same-origin", "Origin": "https://testserver"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "https://estadistica.uazuay.edu.ec"},
        {"Origin": "https://ESTADISTICA.uazuay.edu.ec:443"},
        {"Origin": "https://testserver"},
        {},
    ],
    ids=[
        "misma-pagina",
        "misma-pagina-con-origin",
        "escrita-por-el-usuario",
        "origin-de-ce-url-base",
        "origin-de-ce-url-base-con-puerto",
        "origin-de-la-propia-peticion",
        "sin-cabeceras-de-navegador",
    ],
)
def test_la_propia_aplicacion_y_los_clientes_que_no_son_navegadores_se_atienden(
    cliente: TestClient, cabeceras: dict[str, str]
) -> None:
    """La pantalla, la documentación navegable y cualquier cliente de la interfaz de
    programación, como curl o un script, que no envían cabeceras de navegador (RF-API-01)."""
    muestreo = cliente.post("/api/v1/sample-size", json=MUESTRA, headers=cabeceras)
    assert muestreo.status_code == 200, muestreo.text
    recorrido = cliente.post("/fragmentos/recorrido/salir", headers={**HX, **cabeceras})
    assert recorrido.status_code == 200, recorrido.text


@pytest.mark.parametrize("ruta", ["/", "/api/v1/health", "/privacidad", "/glosario"])
def test_una_lectura_nunca_se_rechaza_por_su_origen(cliente: TestClient, ruta: str) -> None:
    """Un enlace desde otra web, o desde el correo, tiene que seguir abriendo la aplicación."""
    respuesta = cliente.get(
        ruta, headers={"Sec-Fetch-Site": "cross-site", "Origin": "https://atacante.example"}
    )
    assert respuesta.status_code != 403, respuesta.text


def test_una_subida_de_otro_sitio_no_se_llega_a_recibir(cliente: TestClient) -> None:
    """La negativa llega antes que el límite de la subida: no se lee ni un byte de otro sitio."""
    respuesta = cliente.post(
        "/api/v1/datasets/import",
        files={"archivo": ("grande.csv", b"x" * (1024 * 1024 + 200_000), "text/csv")},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    _es_la_negativa_de_origen(respuesta)


def test_la_negativa_dice_la_causa_y_que_hacer(cliente: TestClient) -> None:
    """RNF-USA-07: el mensaje explica por qué no se ha atendido y cómo seguir."""
    mensaje = text("errores", "origen_no_permitido")
    assert "otra página" in mensaje or "otro sitio" in mensaje
    assert "Calculadora" in mensaje


def test_la_interfaz_no_abre_la_puerta_a_otros_origenes(cliente: TestClient) -> None:
    """V14.5.3: sin cabeceras CORS, ningún otro origen puede leer una respuesta."""
    respuesta = cliente.options(
        "/api/v1/sample-size",
        headers={"Origin": "https://atacante.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in respuesta.headers
    lectura = cliente.get("/api/v1/health", headers={"Origin": "https://atacante.example"})
    assert "access-control-allow-origin" not in lectura.headers


# ─────────────────────── respuestas de la interfaz (V14.4.2) ───────────────────────


@pytest.mark.parametrize(
    ("metodo", "ruta", "opciones", "estado"),
    [
        ("GET", "/api/v1/health", {}, 200),
        ("GET", "/api/v1/openapi.json", {}, 200),
        ("POST", "/api/v1/sample-size", {"json": MUESTRA}, 200),
        ("POST", "/api/v1/sample-size", {"json": {"calculo": "otro"}}, 422),
        ("GET", "/api/v1/no-existe", {}, 404),
        ("POST", "/api/v1/health", {}, 405),
        ("POST", "/api/v1/sample-size", {"json": MUESTRA, "headers": {"Sec-Fetch-Site": "cross-site"}}, 403),
        ("GET", "/api/v1/prueba/fallo", {}, 500),
    ],
)  # fmt: skip
def test_toda_respuesta_json_de_la_api_se_descarga_como_archivo(
    cliente: TestClient, metodo: str, ruta: str, opciones: dict[str, Any], estado: int
) -> None:
    """Las correctas, las de error de la aplicación y la del error interno, que se escribe fuera
    de todos los middleware."""
    respuesta = cliente.request(metodo, ruta, **opciones)
    assert respuesta.status_code == estado, respuesta.text
    assert respuesta.headers["content-type"].startswith("application/json")
    assert respuesta.headers["content-disposition"] == API_JSON


def test_tambien_la_negativa_del_limite_de_peticiones() -> None:
    app = _aplicacion(CE_PETICIONES_POR_MINUTO=1)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/api/v1/health").status_code == 200
        excedida = client.get("/api/v1/health")
    assert excedida.status_code == 429
    assert excedida.headers["content-disposition"] == API_JSON


def test_tambien_la_negativa_de_una_subida_demasiado_grande(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/api/v1/datasets/import",
        files={"archivo": ("grande.csv", b"x" * (1024 * 1024 + 200_000), "text/csv")},
    )
    assert respuesta.status_code == 413
    assert respuesta.headers["content-disposition"] == API_JSON


def test_tambien_la_de_una_base_de_datos_que_no_responde() -> None:
    # CE_MONGO_URI apunta a mongo.invalid, un dominio reservado que nunca resuelve (RFC 6761).
    app = create_app(settings=Settings.model_validate(AJUSTES), prepare_database=False)
    with TestClient(app, base_url="https://testserver") as client:
        respuesta = client.get("/api/v1/catalog")
    assert respuesta.status_code == 503
    assert respuesta.headers["content-disposition"] == API_JSON


def test_la_que_ya_dice_su_nombre_lo_conserva(cliente: TestClient) -> None:
    """Las exportaciones y la descarga de datos se llaman como se llaman."""
    respuesta = cliente.get("/api/v1/prueba/descarga")
    assert respuesta.headers["content-disposition"] == 'attachment; filename="propio.json"'


@pytest.mark.parametrize("ruta", ["/api/v1/docs", "/", "/no-existe"])
def test_lo_que_no_es_json_de_la_api_no_se_descarga(cliente: TestClient, ruta: str) -> None:
    """La documentación navegable es una página, y lo de fuera de /api/ no es la interfaz."""
    respuesta = cliente.get(ruta)
    assert "content-disposition" not in respuesta.headers


# ─────────────────────── salir sin base de datos (V3.3.1) ───────────────────────


@pytest.fixture
def sin_base() -> Iterator[TestClient]:
    """La aplicación con una MongoDB que no responde: la de mongo.invalid, que nunca resuelve.

    No sirve el servidor que acepta y cierra de ``test_aplicacion``: aquí cada petición con sesión
    consulta la base, y PyMongo deja a veces a medio cerrar el socket de su comprobación de fondo,
    cuyo aviso salta después en otra prueba.
    """
    app = create_app(settings=Settings.model_validate(AJUSTES), prepare_database=False)
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


def _borra(respuesta: Any, nombre: str) -> bool:
    return any(c.startswith(f"{nombre}=") for c in respuesta.headers.get_list("set-cookie"))


def test_salir_de_la_cuenta_sin_base_de_datos_no_finge_que_se_ha_salido(
    sin_base: TestClient,
) -> None:
    """La sesión no se ha cerrado en el servidor: una copia de la cookie seguiría valiendo.
    Decir «ha salido» y borrarla de este navegador dejaría al usuario creyendo que está a salvo."""
    galleta = account_cookie("a" * 24, 0, SecretStr(CLAVE_SESION), now=int(time.time()))
    sin_base.cookies.set(ACCOUNT_COOKIE, galleta)

    respuesta = sin_base.post("/fragmentos/cuenta/salir", headers=HX)

    assert respuesta.status_code == 503, respuesta.text
    assert _t("cuenta_salida_fallida") in respuesta.text
    assert _t("cuenta_sesion_cerrada") not in respuesta.text
    assert not _borra(respuesta, ACCOUNT_COOKIE)
    assert "hx-redirect" not in respuesta.headers
    assert sin_base.cookies.get(ACCOUNT_COOKIE) == galleta
    # El panel conserva «Salir», para volver a intentarlo.
    raiz = analizar(respuesta.text)
    assert raiz.buscar(lambda n: n.get("hx-post") == "/fragmentos/cuenta/salir")


def test_salir_de_la_administracion_sin_base_de_datos_no_finge_que_se_ha_salido(
    sin_base: TestClient,
) -> None:
    galleta = admin_cookie("a" * 24, 0, SecretStr(CLAVE_SESION), now=int(time.time()))
    sin_base.cookies.set(ADMIN_COOKIE, galleta)

    respuesta = sin_base.post("/admin/salir")

    assert respuesta.status_code == 503, respuesta.text
    assert _t("admin_salida_fallida") in respuesta.text
    assert not _borra(respuesta, ADMIN_COOKIE)
    assert not _borra(respuesta, ACCOUNT_COOKIE)
    assert sin_base.cookies.get(ADMIN_COOKIE) == galleta
    formularios = analizar(respuesta.text).buscar(lambda n: n.etiqueta == "form")
    assert [f.get("action") for f in formularios] == ["/admin/salir"]


# ─────────────── /static solo sirve lo que la pantalla usa (V12.5.1, V4.3.2) ───────────────


@pytest.mark.parametrize("ruta", ["/static/.gitkeep", "/static/", "/static/js", "/static/js/"])
def test_static_no_sirve_ocultos_ni_directorios(cliente: TestClient, ruta: str) -> None:
    assert cliente.get(ruta).status_code == 404


def test_static_solo_sirve_las_extensiones_de_la_pantalla(tmp_path: Path) -> None:
    """Un ``.bak`` o un ``.swp`` olvidado en el directorio no llega a servirse, ni un ``.env``."""
    servidos = ["estilos.css", "rejilla.js", "icono.svg", "htmx.LICENSE.txt", "letra.woff2"]
    ocultos = ["estilos.css.bak", "rejilla.js.swp", "copia.zip", ".env", "notas.md", "clave.pem"]
    for nombre in servidos + ocultos:
        (tmp_path / nombre).write_text("contenido", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config.js").write_text("contenido", encoding="utf-8")
    app = Starlette(routes=[Mount("/static", app=ExtensionStaticFiles(directory=tmp_path))])
    with TestClient(app) as client:
        for nombre in servidos:
            assert client.get(f"/static/{nombre}").status_code == 200, nombre
        for nombre in [*ocultos, ".git/config.js"]:
            assert client.get(f"/static/{nombre}").status_code == 404, nombre


# ─────────────── cabeceras de toda respuesta (V14.4.1, V14.4.7) ───────────────


@pytest.mark.parametrize(
    "ruta", ["/", "/api/v1/health", "/api/v1/docs", "/glosario", "/static/css/estilos.css"]
)
def test_ninguna_respuesta_se_deja_enmarcar(cliente: TestClient, ruta: str) -> None:
    """V14.4.7 nombra dos cabeceras: ``frame-ancestors``, que pone el proxy, y esta, para los
    navegadores que solo entienden la antigua."""
    assert cliente.get(ruta).headers["x-frame-options"] == "DENY"


def test_lo_que_es_xml_declara_su_juego_de_caracteres(cliente: TestClient) -> None:
    """V14.4.1: los tipos text/*, */*+xml y application/xml con su juego de caracteres."""
    icono = cliente.get("/static/img/icono.svg")
    assert icono.status_code == 200
    assert icono.headers["content-type"] == "image/svg+xml; charset=utf-8"
    assert "charset=utf-8" in cliente.get("/").headers["content-type"]
