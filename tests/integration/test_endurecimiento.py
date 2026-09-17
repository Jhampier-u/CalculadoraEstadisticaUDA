"""Endurecimiento de seguridad y privacidad (E-27, apartados 4.7.2 y 4.7.3 de la ERS).

Lo que aquí se comprueba son las tres correcciones que la auditoría encontró abiertas y que
no necesitan base de datos:

- **La documentación de la interfaz no habla con nadie de fuera.** ``/api/v1/docs`` servía
  Swagger UI desde jsDelivr y su icono desde fastapi.tiangolo.com: abrirla contaba a dos
  terceros quién lo hacía (RNF-PRI-05) y, con la política de contenido del E-26, ni
  siquiera se dibujaba, que es lo que exige RF-API-01.
- **Nada con datos del usuario se queda en el navegador.** Sin ``Cache-Control: no-store``,
  un ordenador compartido —una sala de cómputo de la Universidad— devuelve con el botón
  «atrás» los datos de quien estuvo antes (ASVS 4.0 V8.2.1, nivel 1, RNF-SEG-01).
- **El aviso de privacidad existe y se llega a él desde la pantalla principal**, y dice qué
  se conserva, cuánto tiempo y con qué finalidad (RNF-PRI-03).

Escritas antes que la implementación.
"""

from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.resources import text
from app.services.health import DependencyCheck
from arbol_html import Nodo, analizar

RAIZ = Path(__file__).resolve().parents[2]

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


async def _responde() -> None:
    return None


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    """Sin MongoDB: ni la pantalla ni la documentación la necesitan para servirse."""
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


# ────────────── la documentación no habla con nadie de fuera (RNF-PRI-05) ──────────────

SWAGGER_JS = "/static/js/swagger-ui-5.32.15.min.js"
SWAGGER_CSS = "/static/css/swagger-ui-5.32.15.min.css"

#: Huellas de los archivos tal como los publica swagger-ui-dist 5.32.15 (Apache-2.0). Si
#: alguien los sustituye, esta prueba lo dice antes de que llegue a producción.
SWAGGER_SHA256 = {
    SWAGGER_JS: "p+NE8ncLLwdSfOgo4JUWJpg7jy3Nt6gmaJwCMgI/mVs=",
    SWAGGER_CSS: "1/OfdkqhjHtH3QW5r1YT43PkrA81V8JpPVLQq8JGTXY=",
}


def _recursos(html: str) -> list[str]:
    """Todo lo que la página pide al navegador que cargue."""
    return sorted({url for _, url in re.findall(r'\b(src|href)="([^"]+)"', html)})


def test_la_documentacion_navegable_sigue_publicandose(cliente: TestClient) -> None:
    """RF-API-01, prioridad A."""
    respuesta = cliente.get("/api/v1/docs")
    assert respuesta.status_code == 200
    assert "text/html" in respuesta.headers["content-type"]


def test_la_documentacion_no_pide_nada_a_ningun_tercero(cliente: TestClient) -> None:
    """RNF-PRI-05: abrirla no puede contarle a nadie de fuera quién la abre."""
    recursos = _recursos(cliente.get("/api/v1/docs").text)
    assert recursos, "la página no carga nada: algo se ha roto"
    ajenos = [url for url in recursos if not url.startswith("/")]
    assert ajenos == []


def test_la_documentacion_se_dibuja_con_lo_que_sirve_la_aplicacion(cliente: TestClient) -> None:
    recursos = _recursos(cliente.get("/api/v1/docs").text)
    assert SWAGGER_JS in recursos
    assert SWAGGER_CSS in recursos


@pytest.mark.parametrize("ruta", ["/", "/api/v1/docs", "/privacidad", "/glosario", "/admin"])
def test_ninguna_pagina_lleva_scripts_en_linea(cliente: TestClient, ruta: str) -> None:
    """La política del proxy solo admite scripts de /static («script-src 'self'»).

    Un script en línea no se ejecuta: la página sale en blanco sin ningún error en el servidor.
    Así le pasaba a la documentación que genera FastAPI, que arranca Swagger UI desde un
    <script> incrustado; las pruebas de las plantillas no la veían porque no es una plantilla.
    """
    pagina = analizar(cliente.get(ruta).text)
    en_linea = [
        nodo.texto()[:60]
        for nodo in pagina.buscar(lambda nodo: nodo.etiqueta == "script")
        if not nodo.get("src")
    ]
    assert en_linea == []


def test_swagger_no_consulta_al_validador_de_fuera(cliente: TestClient) -> None:
    """Swagger UI envía por defecto la dirección de la especificación a validator.swagger.io."""
    arranque = cliente.get("/static/js/documentacion.js")
    assert arranque.status_code == 200
    assert "validatorUrl: null" in arranque.text


@pytest.mark.parametrize("ruta", sorted(SWAGGER_SHA256))
def test_swagger_es_el_que_se_descargo_byte_a_byte(cliente: TestClient, ruta: str) -> None:
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    huella = base64.b64encode(hashlib.sha256(respuesta.content).digest()).decode()
    assert huella == SWAGGER_SHA256[ruta]


def test_swagger_llega_con_su_licencia_al_lado() -> None:
    """Como htmx y plotly.js: el archivo de terceros no se versiona sin su licencia."""
    licencia = RAIZ / "app" / "static" / "js" / "swagger-ui-5.32.15.LICENSE.txt"
    assert "Apache License" in licencia.read_text(encoding="utf-8")


# ────────────── nada con datos del usuario se queda en el navegador ──────────────

CON_DATOS = ["/", "/glosario", "/api/v1/docs", "/api/v1/openapi.json", "/api/v1/health"]


@pytest.mark.parametrize("ruta", CON_DATOS)
def test_nada_de_la_aplicacion_se_guarda_en_el_navegador(cliente: TestClient, ruta: str) -> None:
    """ASVS 4.0 V8.2.1: en un ordenador compartido, «atrás» no puede enseñar lo de otro."""
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    assert "no-store" in respuesta.headers.get("cache-control", "")


def test_un_fragmento_tampoco_se_guarda(cliente: TestClient) -> None:
    respuesta = cliente.post("/fragmentos/recorrido/salir")
    assert respuesta.status_code == 200
    assert "no-store" in respuesta.headers.get("cache-control", "")


@pytest.mark.parametrize(
    "ruta", ["/static/css/estilos.css", "/static/js/htmx-2.0.10.min.js", SWAGGER_CSS]
)
def test_lo_que_no_lleva_datos_de_nadie_si_se_puede_guardar(cliente: TestClient, ruta: str) -> None:
    """Prohibir la caché de los estáticos costaría una descarga por visita y no protege nada."""
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    assert "no-store" not in respuesta.headers.get("cache-control", "")


def test_toda_cookie_de_la_aplicacion_es_segura_y_no_la_lee_ningun_script(
    cliente: TestClient,
) -> None:
    """RNF-SEG-05 para las sesiones, y lo mismo para la del recorrido guiado (E-27).

    La del recorrido no identifica a nadie —dice en qué paso se dejó—, pero la del E-24 era la
    única que viajaba también sin TLS. No hay motivo para que ninguna lo haga.
    """
    respuesta = cliente.post("/fragmentos/recorrido/salir")
    cookies = respuesta.headers.get_list("set-cookie")
    assert cookies, "la ruta del recorrido ya no deja su cookie: la prueba no comprueba nada"
    for cookie in cookies:
        atributos = {parte.strip().lower() for parte in cookie.split(";")[1:]}
        assert "secure" in atributos, cookie
        assert "httponly" in atributos, cookie


# ────────────── aviso de privacidad (RNF-PRI-03) ──────────────


def _pagina(cliente: TestClient, ruta: str) -> Nodo:
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    return analizar(respuesta.text)


def test_la_pantalla_principal_lleva_al_aviso_de_privacidad(cliente: TestClient) -> None:
    """RNF-PRI-03: «en un aviso accesible desde la pantalla principal»."""
    pagina = _pagina(cliente, "/")
    enlaces = pagina.buscar(lambda nodo: nodo.get("href") == "/privacidad")
    assert enlaces, "no se llega al aviso desde la pantalla"


def test_el_aviso_dice_que_se_conserva_cuanto_tiempo_y_con_que_finalidad(
    cliente: TestClient,
) -> None:
    respuesta = cliente.get("/privacidad")
    assert respuesta.status_code == 200
    texto = respuesta.text
    # Las tres preguntas que RNF-PRI-03 obliga a responder, y el plazo configurado.
    assert "24 horas" in texto
    for titular in ("Qué se conserva", "Cuánto tiempo", "Con qué finalidad"):
        assert titular in texto, titular


def _sin_tildes(texto: str) -> str:
    """El texto en minúsculas y sin tildes, con un espacio entre palabras."""
    descompuesto = unicodedata.normalize("NFD", texto.casefold())
    llano = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", llano)


def _seccion(pagina: Nodo, titulo: str) -> list[str]:
    """Los puntos de una sección del aviso, por el identificador de su titular."""
    (seccion,) = pagina.buscar(
        lambda nodo: nodo.etiqueta == "section" and nodo.get("aria-labelledby") == titulo
    )
    return [_sin_tildes(punto.texto()) for punto in seccion.buscar(lambda n: n.etiqueta == "li")]


def test_el_aviso_dice_lo_que_se_conserva_de_una_cuenta_y_lo_que_caduca(
    cliente: TestClient,
) -> None:
    """RNF-PRI-03 y decisión 16 del E-28: no basta con los titulares, lo que dice tiene que ser
    lo que hace la aplicación.

    Una cuenta conserva lo que guarda: cada conjunto de datos guardado con su nombre (RF-SES-05,
    desde WP-B) y cada análisis guardado con su nombre y una copia de los datos con que se calculó,
    hasta que su dueño lo borre. Lo demás caduca como sin cuenta, a las horas configuradas desde su
    última modificación, también la rejilla después de guardar; unos mismos datos se conservan una
    vez, y su copia se borra cuando ya no la usa nada guardado; y entrar no vuelve permanente el
    trabajo anónimo. Hasta la corrección del CU-11 en el E-28 se conservaba el propio conjunto de la
    rejilla, que volvía a caducar al borrar su último análisis guardado.
    """
    pagina = _pagina(cliente, "/privacidad")
    puntos = _seccion(pagina, "privacidad-cuanto")
    todo = " ".join(puntos)

    def punto(*frases: str) -> str:
        (encontrado,) = [p for p in puntos if all(frase in p for frase in frases)]
        return encontrado

    sin_cuenta = punto("sin cuenta", "24 horas", "ultima modificacion")
    assert "irreversible" in sin_cuenta
    guardado = punto("con cuenta", "analisis", "guarda")
    assert "cada conjunto de datos, tal como estaba en la rejilla al guardarlo" in guardado
    assert "una copia del conjunto de datos" in guardado and "hasta que usted" in guardado
    assert "tal como estaba al guardarlo" in guardado
    resto = punto("24 horas", "los datos de la rejilla")
    assert "tambien despues de guardarlos o de guardar un analisis" in resto
    assert "analisis calculados que no se han guardado" in resto
    copia = punto("una sola vez")
    assert "ultimo analisis guardado" in copia and "se borra en ese momento" in copia
    assert "salvo que tambien los tenga guardados como conjunto" in copia
    assert "sus datos siguen con esos analisis" in copia
    entrar = punto("entrar")
    assert "mismo plazo" in entrar
    copias = punto("copias de seguridad")
    assert "cifradas" in copias and "no llevan nada de lo que caduca" in copias
    # Lo que decía antes del E-28, y que la aplicación ya no hace ni hacía entonces del todo.
    assert "lo que guarde se conserva hasta que usted lo borre" not in todo
    assert "deja de caducar" not in todo
    assert "vuelve a borrarse" not in todo


def test_borrar_la_cuenta_no_promete_lo_que_las_copias_de_seguridad_no_cumplen(
    cliente: TestClient,
) -> None:
    """RNF-PRI-03: lo que dice «Mi cuenta» al borrarla tiene que ser lo que dice el aviso.

    El aviso dice que lo guardado entra en las copias de seguridad cifradas y que, al borrarlo,
    desaparece de ellas cuando vencen. La ayuda de «Eliminar mi cuenta» decía que no se conservaba
    ninguna copia (E-30).
    """
    (copias,) = [
        punto
        for punto in _seccion(_pagina(cliente, "/privacidad"), "privacidad-cuanto")
        if "copias de seguridad" in punto
    ]
    assert "de las copias cuando estas vencen" in copias

    ayuda = _sin_tildes(text("pantalla", "cuenta_borrar_ayuda"))
    assert "ninguna copia" not in ayuda
    assert "copias de seguridad" in ayuda and "cuando estas vencen" in ayuda


def test_el_aviso_dice_que_la_descarga_trae_tambien_lo_que_no_se_ha_guardado(
    cliente: TestClient,
) -> None:
    """RNF-PRI-04 y decisión 16: la portabilidad trae lo que se conserva, guardado o no."""
    derechos = _seccion(_pagina(cliente, "/privacidad"), "privacidad-derechos")
    (portabilidad,) = [p for p in derechos if p.startswith("portabilidad")]
    assert "conjuntos de datos" in portabilidad
    assert "analisis, guardados o no" in portabilidad


def test_el_aviso_dice_desde_donde_se_ven_y_se_borran_los_conjuntos_guardados(
    cliente: TestClient,
) -> None:
    """RNF-PRI-04 y RF-SES-05 (WP-B): «Mi cuenta» lista y borra también los conjuntos de datos
    guardados con su nombre, y el aviso lo dice en los derechos de acceso y de eliminación."""
    derechos = _seccion(_pagina(cliente, "/privacidad"), "privacidad-derechos")
    (acceso,) = [p for p in derechos if p.startswith("acceso")]
    assert "«mi cuenta» lista sus conjuntos de datos y sus analisis guardados" in acceso
    (eliminacion,) = [p for p in derechos if p.startswith("eliminacion")]
    assert "cada conjunto de datos y cada analisis guardados" in eliminacion


def test_el_aviso_nombra_los_derechos_y_lleva_a_ejercerlos(cliente: TestClient) -> None:
    """RNF-PRI-04: los derechos no se anuncian, se ejercen desde la propia aplicación."""
    pagina = _pagina(cliente, "/privacidad")
    destinos = {nodo.get("href") for nodo in pagina.buscar(lambda nodo: nodo.etiqueta == "a")}
    assert "/cuenta/datos" in destinos, "falta la descarga de los propios datos"


def test_el_aviso_no_pide_nada_a_ningun_tercero(cliente: TestClient) -> None:
    ajenos = [url for url in _recursos(cliente.get("/privacidad").text) if not url.startswith("/")]
    assert ajenos == []
