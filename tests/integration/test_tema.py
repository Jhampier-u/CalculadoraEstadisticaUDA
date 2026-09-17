"""Tema claro y oscuro con su botón, y la letra servida por la propia aplicación (rediseño).

Lo que estas pruebas comprueban sobre lo que sirve la aplicación, sin MongoDB:

- **Sin elegir nada, el tema es el del sistema.** La página no lleva ``data-tema`` y la hoja de
  estilos deja decidir a ``prefers-color-scheme`` (``tests/unit/test_estilos.py``).
- **El botón de tema lo fija y el navegador lo recuerda.** Una cookie técnica, ``ce_tema``, con
  los mismos atributos que las demás de la aplicación, que el servidor lee para servir cada
  página ya con su tema: sin un destello del otro tema al cargar, y sin guiones en línea.
- **Sin guiones, el botón funciona como un formulario** y vuelve a la página de la que salió, sin
  llevar nunca a otro sitio.
- **El aviso de privacidad la declara** entre las cookies técnicas (RNF-PRI-03).
- **La letra es de la propia aplicación** (RNF-PRI-05), con su tipo y su licencia.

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
from app.resources import text
from app.services.health import DependencyCheck
from arbol_html import Nodo, analizar, nombre_accesible

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "https://testserver",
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
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

COOKIE = "ce_tema"
RUTA = "/preferencias/tema"
PAGINAS = ["/", "/glosario", "/privacidad"]
"""Las páginas con la cabecera de la aplicación que se sirven sin base de datos."""

FUENTES = [
    "/static/fuentes/atkinson-hyperlegible-next-latin-wght-normal.woff2",
    "/static/fuentes/atkinson-hyperlegible-next-latin-ext-wght-normal.woff2",
    "/static/fuentes/atkinson-hyperlegible-mono-latin-wght-normal.woff2",
]
LICENCIAS = [
    "/static/fuentes/OFL-atkinson-hyperlegible-next.txt",
    "/static/fuentes/OFL-atkinson-hyperlegible-mono.txt",
]


async def _responde() -> None:
    return None


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    """Uno por prueba: las cookies de una no pasan a la siguiente."""
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _pagina(cliente: TestClient, ruta: str) -> Nodo:
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200, (ruta, respuesta.status_code)
    return analizar(respuesta.text)


def _html(raiz: Nodo) -> Nodo:
    (html,) = raiz.buscar(lambda n: n.etiqueta == "html")
    return html


def _boton(raiz: Nodo) -> Nodo:
    (boton,) = raiz.buscar(lambda n: n.etiqueta == "button" and n.get("name") == "tema")
    return boton


def _formulario(raiz: Nodo) -> Nodo:
    (formulario,) = raiz.buscar(lambda n: n.etiqueta == "form" and n.get("action") == RUTA)
    return formulario


def _cookie_de(respuesta: Any) -> str:
    (cabecera,) = [
        valor
        for nombre, valor in respuesta.headers.multi_items()
        if nombre == "set-cookie" and valor.startswith(f"{COOKIE}=")
    ]
    return str(cabecera)


# ─────────────────────────────── el tema de cada página ───────────────────────────────


@pytest.mark.parametrize("ruta", PAGINAS)
def test_sin_eleccion_el_tema_lo_decide_el_sistema_y_el_boton_ofrece_el_oscuro(
    cliente: TestClient, ruta: str
) -> None:
    raiz = _pagina(cliente, ruta)
    assert _html(raiz).get("data-tema") is None
    boton = _boton(raiz)
    assert (boton.get("type"), boton.get("value"), boton.get("aria-pressed")) == (
        "submit",
        "oscuro",
        "false",
    )
    assert nombre_accesible(raiz, boton) == _t("tema_oscuro")
    formulario = _formulario(raiz)
    assert (formulario.get("method"), formulario.get("hx-post"), formulario.get("hx-swap")) == (
        "post",
        RUTA,
        "none",
    )
    (volver,) = formulario.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "volver")
    assert (volver.get("type"), volver.get("value")) == ("hidden", ruta)


@pytest.mark.parametrize("ruta", PAGINAS)
@pytest.mark.parametrize(
    ("tema", "pulsado", "siguiente"), [("oscuro", "true", "claro"), ("claro", "false", "oscuro")]
)
def test_con_un_tema_elegido_la_pagina_llega_ya_con_el(
    cliente: TestClient, ruta: str, tema: str, pulsado: str, siguiente: str
) -> None:
    """El servidor pone el tema en ``<html>``: la página no se pinta primero con el otro."""
    cliente.cookies.set(COOKIE, tema)
    raiz = _pagina(cliente, ruta)
    assert _html(raiz).get("data-tema") == tema
    boton = _boton(raiz)
    assert (boton.get("aria-pressed"), boton.get("value")) == (pulsado, siguiente)
    assert nombre_accesible(raiz, boton) == _t("tema_oscuro")


@pytest.mark.parametrize("valor", ["morado", "", "<script>", "OSCURO"])
def test_una_cookie_de_tema_desconocida_no_cambia_nada(cliente: TestClient, valor: str) -> None:
    cliente.cookies.set(COOKIE, valor)
    respuesta = cliente.get("/")
    assert respuesta.status_code == 200
    assert _html(analizar(respuesta.text)).get("data-tema") is None
    assert "<script>" not in respuesta.text.split("<body>")[0]


def test_la_pagina_que_no_existe_tambien_lleva_su_tema(cliente: TestClient) -> None:
    cliente.cookies.set(COOKIE, "oscuro")
    respuesta = cliente.get("/esta-pagina-no-existe")
    assert respuesta.status_code == 404
    assert _html(analizar(respuesta.text)).get("data-tema") == "oscuro"


# ─────────────────────────────── elegirlo ───────────────────────────────


@pytest.mark.parametrize("tema", ["oscuro", "claro"])
def test_con_htmx_elegir_el_tema_lo_recuerda_el_navegador_y_no_pinta_nada(
    cliente: TestClient, tema: str
) -> None:
    respuesta = cliente.post(
        RUTA, data={"tema": tema, "volver": "/"}, headers={"HX-Request": "true"}
    )
    assert respuesta.status_code == 204
    assert respuesta.content == b""
    cookie = _cookie_de(respuesta)
    atributos = {parte.strip().lower() for parte in cookie.split(";")}
    assert f"{COOKIE}={tema}" in atributos
    assert {"httponly", "path=/", "samesite=lax", "secure", "max-age=31536000"} <= atributos
    assert cliente.get("/").text.count(f'data-tema="{tema}"') == 1


@pytest.mark.parametrize(
    ("volver", "destino"),
    [
        ("/", "/"),
        ("/glosario", "/glosario"),
        ("/privacidad", "/privacidad"),
        ("//otro.example", "/"),
        ("https://otro.example/", "/"),
        ("/\\otro.example", "/"),
        ("/glosario?q=media", "/"),
        ("", "/"),
    ],
)
def test_sin_guiones_el_formulario_vuelve_a_su_pagina_y_nunca_a_otro_sitio(
    cliente: TestClient, volver: str, destino: str
) -> None:
    respuesta = cliente.post(
        RUTA, data={"tema": "oscuro", "volver": volver}, follow_redirects=False
    )
    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == destino
    assert _cookie_de(respuesta).startswith(f"{COOKIE}=oscuro;")


@pytest.mark.parametrize("tema", ["morado", "", "OSCURO", "sistema"])
def test_un_tema_desconocido_se_rechaza_sin_tocar_la_cookie(cliente: TestClient, tema: str) -> None:
    respuesta = cliente.post(RUTA, data={"tema": tema}, headers={"HX-Request": "true"})
    assert respuesta.status_code == 422
    assert not [n for n, v in respuesta.headers.multi_items() if n == "set-cookie" and COOKIE in v]


def test_desde_otra_pagina_no_se_puede_cambiar_el_tema(cliente: TestClient) -> None:
    respuesta = cliente.post(
        RUTA,
        data={"tema": "oscuro"},
        headers={"Sec-Fetch-Site": "cross-site", "HX-Request": "true"},
    )
    assert respuesta.status_code == 403
    assert "set-cookie" not in respuesta.headers


def test_el_aviso_de_privacidad_declara_la_cookie_del_tema(cliente: TestClient) -> None:
    """RNF-PRI-03: entre las cookies técnicas, la del tema, que solo existe si se elige."""
    cookies = _t("privacidad_que_cookies")
    assert re.search(r"\btema\b", cookies)
    assert cookies in _pagina(cliente, "/privacidad").texto()


# ─────────────────────────────── guion y letra ───────────────────────────────


def test_el_guion_del_tema_se_sirve_y_no_incrusta_textos(cliente: TestClient) -> None:
    respuesta = cliente.get("/static/js/tema.js")
    assert (respuesta.status_code, respuesta.headers["content-type"]) == (
        200,
        "text/javascript; charset=utf-8",
    )
    codigo = re.sub(r"/\*.*?\*/|//[^\n]*", "", respuesta.text, flags=re.DOTALL)
    assert not re.search(
        r"\beval\b|new Function|\.innerHTML|\.outerHTML|insertAdjacentHTML", codigo
    )
    cadenas = re.findall(r"(['\"`])((?:\\.|(?!\1).)*)\1", codigo)
    frases = [
        valor
        for _, valor in cadenas
        if valor != "use strict"
        and re.search(r"(?<![\w-])[^\W\d_]{2,}\s+[^\W\d_]{2,}(?![\w-])", valor)
    ]
    assert frases == []


@pytest.mark.parametrize("ruta", FUENTES)
def test_la_letra_se_sirve_desde_la_aplicacion_con_su_tipo(cliente: TestClient, ruta: str) -> None:
    respuesta = cliente.get(ruta)
    assert (respuesta.status_code, respuesta.headers["content-type"]) == (200, "font/woff2")
    assert respuesta.content[:4] == b"wOF2"


@pytest.mark.parametrize("ruta", LICENCIAS)
def test_la_licencia_de_la_letra_se_sirve_con_ella(cliente: TestClient, ruta: str) -> None:
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    assert "SIL Open Font License" in respuesta.text


@pytest.mark.parametrize("ruta", PAGINAS)
def test_la_letra_del_texto_se_pide_antes_que_nada(cliente: TestClient, ruta: str) -> None:
    """La del texto normal se precarga, para que el primer pintado ya la use: sin ``crossorigin``,
    el navegador descargaría la letra dos veces."""
    raiz = _pagina(cliente, ruta)
    (precarga,) = raiz.buscar(lambda n: n.etiqueta == "link" and n.get("rel") == "preload")
    assert (precarga.get("href"), precarga.get("as"), precarga.get("type")) == (
        FUENTES[0],
        "font",
        "font/woff2",
    )
    assert "crossorigin" in precarga.atributos
