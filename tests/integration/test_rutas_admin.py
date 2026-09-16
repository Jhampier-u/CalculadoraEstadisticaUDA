"""Administración de contenidos: la prueba de interfaz del E-24 (RF-SES-11, RF-TUT-05, RF-EXP-06).

El administrador de contenidos edita el catálogo de estadísticos y el contenido del tutorial sin
tocar el código, y cada cambio queda en el registro de auditoría: quién, qué y cuándo (Tabla 22).

**Lo que no puede hacer** es tan importante como lo que puede: RF-SES-10 dice que los conjuntos
de datos y los análisis son privados de su propietario y que el administrador de contenidos no
tiene acceso. Aquí se comprueba por partida doble, mirando lo que sirven sus rutas y lo que
importa su módulo.

La puerta de entrada es provisional: una clave de configuración mientras el E-25 no traiga las
cuentas institucionales y su rol de administrador (RF-SES-04, RF-SES-11).

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_rutas_lienzo import AJUSTES, HX, Pantalla
from test_rutas_lienzo import navegador as navegador

from app.config import Settings
from app.main import create_app
from app.repositories.collections import AUDIT
from app.resources import text
from app.sessions import ADMIN_COOKIE
from arbol_html import Nodo, analizar, por_id

pytestmark = pytest.mark.integration

CLAVE = "clave-de-administracion-de-32-caracteres!"
"""La misma que ajusta la fijación ``navegador`` a través de .env.example (CE_CLAVE_ADMIN)."""


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _campos(nodo: Nodo) -> dict[str, str]:
    """Los campos de un formulario como los enviaría un navegador: el área de texto lleva su
    contenido dentro, no en un atributo."""
    campos: dict[str, str] = {}
    controles = nodo.buscar(
        lambda n: n.etiqueta in ("input", "textarea") and n.get("name") is not None
    )
    for control in controles:
        valor = control.texto() if control.etiqueta == "textarea" else (control.get("value") or "")
        campos[str(control.get("name"))] = str(valor)
    return campos


@pytest.fixture
def pantalla(navegador: TestClient) -> Pantalla:
    return Pantalla(navegador)


@pytest.fixture
def administrador(pantalla: Pantalla) -> Pantalla:
    respuesta = pantalla.cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 200, respuesta.text
    assert pantalla.cliente.cookies.get(ADMIN_COOKIE)
    return pantalla


# ─────────────────────────────── la puerta ───────────────────────────────


def test_sin_clave_no_se_entra(pantalla: Pantalla) -> None:
    raiz = analizar(pantalla.cliente.get("/admin").text)
    (formulario,) = raiz.buscar(lambda n: n.etiqueta == "form")
    assert formulario.get("action") == "/admin/entrar"
    assert raiz.buscar(lambda n: n.get("type") == "password")
    assert pantalla.cliente.cookies.get(ADMIN_COOKIE) is None


def test_una_clave_equivocada_no_abre_nada(pantalla: Pantalla) -> None:
    respuesta = pantalla.cliente.post("/admin/entrar", data={"clave": "no es la clave"})
    assert respuesta.status_code == 401
    assert _t("admin_clave_incorrecta") in respuesta.text
    assert pantalla.cliente.cookies.get(ADMIN_COOKIE) is None


def test_una_cookie_manipulada_no_abre_el_panel(pantalla: Pantalla) -> None:
    pantalla.cliente.cookies.set(ADMIN_COOKIE, "9999999999:" + "a" * 64)
    raiz = analizar(pantalla.cliente.get("/admin").text)
    assert raiz.buscar(lambda n: n.get("type") == "password")


def test_salir_cierra_la_sesion(administrador: Pantalla) -> None:
    respuesta = administrador.cliente.post("/admin/salir")
    assert respuesta.status_code == 200, respuesta.text
    assert not administrador.cliente.cookies.get(ADMIN_COOKIE)
    raiz = analizar(administrador.cliente.get("/admin").text)
    assert raiz.buscar(lambda n: n.get("type") == "password")


# ─────────────────────────────── editar contenidos ───────────────────────────────


def test_el_panel_lista_el_catalogo_y_el_tutorial(administrador: Pantalla) -> None:
    """RF-SES-11: una interfaz para editar el catálogo, el glosario y el tutorial."""
    raiz = analizar(administrador.cliente.get("/admin").text)
    enlaces = [str(n.get("href")) for n in raiz.buscar(lambda n: n.etiqueta == "a")]
    assert "/admin/catalogo/media" in enlaces
    assert "/admin/tutorial/glosario/varianza_muestral" in enlaces
    assert "/admin/tutorial/paso/datos" in enlaces


def test_editar_una_medida_cambia_lo_que_ve_todo_el_mundo(administrador: Pantalla) -> None:
    """RF-EXP-06: el contenido del panel de explicación es el de la base de datos."""
    editada = "Definición escrita por el administrador de contenidos."
    formulario = analizar(administrador.cliente.get("/admin/catalogo/media").text)
    campos = _campos(formulario)
    respuesta = administrador.cliente.post(
        "/admin/catalogo/media", data={**campos, "definicion": editada}
    )
    assert respuesta.status_code == 200, respuesta.text
    assert _t("admin_guardado") in respuesta.text

    catalogo = administrador.cliente.get("/api/v1/catalog").json()
    (media,) = [m for m in catalogo["medidas"] if m["clave"] == "media"]
    assert media["definicion"] == editada


def test_editar_una_entrada_del_glosario_cambia_el_glosario(administrador: Pantalla) -> None:
    """RF-TUT-05."""
    editada = "Definición del glosario escrita por el administrador."
    ruta = "/admin/tutorial/glosario/contenedor"
    campos = _campos(analizar(administrador.cliente.get(ruta).text))
    respuesta = administrador.cliente.post(ruta, data={**campos, "texto": editada})
    assert respuesta.status_code == 200, respuesta.text

    glosario = analizar(administrador.cliente.get("/glosario").text)
    assert editada in por_id(glosario, "glosario-contenedor").texto()


def test_editar_un_paso_cambia_el_recorrido(administrador: Pantalla) -> None:
    editado = "Texto del primer paso, escrito por el administrador."
    ruta = "/admin/tutorial/paso/datos"
    campos = _campos(analizar(administrador.cliente.get(ruta).text))
    administrador.cliente.post(ruta, data={**campos, "texto": editado})
    panel = administrador.cliente.post("/fragmentos/recorrido/empezar", headers=HX)
    assert editado in panel.text


def test_cada_cambio_queda_en_la_auditoria(administrador: Pantalla) -> None:
    """Tabla 22: quién, qué y cuándo. Nunca datos de los usuarios."""
    campos = _campos(analizar(administrador.cliente.get("/admin/catalogo/mediana").text))
    administrador.cliente.post(
        "/admin/catalogo/mediana", data={**campos, "referencia": "Lind, cap. 3."}
    )
    raiz = analizar(administrador.cliente.get("/admin/auditoria").text)
    filas = raiz.buscar(lambda n: n.etiqueta == "tr")
    escrito = " ".join(fila.texto() for fila in filas)
    assert "catalogo_estadisticos" in escrito
    assert "mediana" in escrito
    assert _t("admin_accion_modificar") in escrito


def test_lo_editado_sube_de_version(administrador: Pantalla) -> None:
    """Tabla 22: el contenido del tutorial está versionado."""
    ruta = "/admin/tutorial/glosario/openapi"
    campos = _campos(analizar(administrador.cliente.get(ruta).text))
    administrador.cliente.post(ruta, data={**campos, "texto": "Primera edición."})
    administrador.cliente.post(ruta, data={**campos, "texto": "Segunda edición."})
    formulario = analizar(administrador.cliente.get(ruta).text)
    assert _t("admin_version", version=3) in formulario.texto()


def test_no_se_guarda_una_entrada_vacia(administrador: Pantalla) -> None:
    ruta = "/admin/tutorial/glosario/openapi"
    campos = _campos(analizar(administrador.cliente.get(ruta).text))
    respuesta = administrador.cliente.post(ruta, data={**campos, "texto": "   "})
    assert respuesta.status_code == 422
    assert _t("admin_texto_obligatorio") in respuesta.text


# ─────────────────────────────── lo que no puede hacer (RF-SES-10) ───────────────────────────────


def test_el_administrador_no_ve_los_datos_ni_los_analisis_de_nadie(
    administrador: Pantalla,
) -> None:
    """RF-SES-10: «El administrador de contenidos no tendrá acceso»."""
    administrador.cargar_ejemplo("anexo_b1")
    administrador.calcular("descriptivos", ["Puntaje"], ["media"])

    for ruta in ("/admin", "/admin/auditoria"):
        escrito = administrador.cliente.get(ruta).text
        assert "Puntaje" not in escrito
        assert "Administración" not in escrito.replace(_t("admin_titulo"), "")
        assert "74.125" not in escrito


def test_las_paginas_de_administracion_no_saben_leer_datos_ni_analisis(
    raiz_repositorio: Path,
) -> None:
    """RF-SES-10 por construcción: su módulo no conoce los repositorios que los guardan."""
    codigo = (raiz_repositorio / "app" / "pages" / "admin.py").read_text(encoding="utf-8")
    importa = set(re.findall(r"^from ([\w.]+) import (.+)$", codigo, re.MULTILINE))
    nombres = {nombre.strip() for _, importados in importa for nombre in importados.split(",")}
    assert "DatasetRepository" not in nombres
    assert "AnalysisRepository" not in nombres
    assert not any(modulo.endswith(("repositories.datasets", "repositories.analyses")) for modulo, _ in importa)  # fmt: skip


def test_la_auditoria_no_guarda_nada_de_los_usuarios(administrador: Pantalla) -> None:
    """Tabla 22: «Solo sobre contenidos administrativos»."""
    campos = _campos(analizar(administrador.cliente.get("/admin/catalogo/moda").text))
    administrador.cliente.post("/admin/catalogo/moda", data={**campos, "nombre": "Moda editada"})
    raiz = analizar(administrador.cliente.get("/admin/auditoria").text)
    escrito = raiz.texto()
    assert "sesion:" not in escrito
    assert AUDIT not in escrito


@pytest.mark.parametrize(
    "ruta",
    [
        "/admin/catalogo/no_existe",
        "/admin/tutorial/glosario/no_existe",
        "/admin/tutorial/inventado/datos",
    ],
)
def test_un_contenido_que_no_existe_se_dice(administrador: Pantalla, ruta: str) -> None:
    respuesta = administrador.cliente.get(ruta)
    assert respuesta.status_code == 404
    assert _t("admin_no_encontrado") in respuesta.text
    completo = {"titulo": "x", "texto": "y", "nombre": "n", "definicion": "d", "referencia": "r"}
    assert administrador.cliente.post(ruta, data=completo).status_code == 404


def test_sin_sesion_no_se_guarda_nada(pantalla: Pantalla) -> None:
    """La puerta protege también lo que escribe, no solo lo que muestra."""
    respuesta = pantalla.cliente.post(
        "/admin/catalogo/media", data={"nombre": "n", "definicion": "d", "referencia": "r"}
    )
    assert respuesta.status_code == 200
    assert analizar(respuesta.text).buscar(lambda n: n.get("type") == "password")
    catalogo = pantalla.cliente.get("/api/v1/catalog").json()
    (media,) = [m for m in catalogo["medidas"] if m["clave"] == "media"]
    assert media["nombre"] != "n"


def test_salir_de_la_administracion_invalida_una_copia_de_la_cookie(
    administrador: Pantalla,
) -> None:
    """ASVS 4.0 V3.3.1 (E-27): la sesión de administración también se cierra en el servidor."""
    copia = administrador.cliente.cookies.get(ADMIN_COOKIE)
    assert copia
    salida = administrador.cliente.post("/admin/salir")
    assert salida.status_code == 200

    administrador.cliente.cookies.set(ADMIN_COOKIE, copia)
    raiz = analizar(administrador.cliente.get("/admin").text)
    assert raiz.buscar(lambda n: n.get("type") == "password"), "la copia sigue abriendo el panel"


def test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo(
    mongo_uri: str, nombre_base: str
) -> None:
    """RNF-SEG-05, E-27: la sesión de administración es una sesión como las demás.

    La del E-24 solo se marcaba Secure si la URL pública era https, así que en el entorno de
    desarrollo de la Tabla 26, sin TLS, la clave de administración viajaba en claro. Las de
    sesión y de cuenta son Secure siempre desde el E-25; esta también, con el prefijo
    __Secure-, que el navegador solo acepta de un origen seguro.
    """
    ajustes = Settings.model_validate(
        {
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_URL_BASE": "http://127.0.0.1:8000",
        }
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        respuesta = cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 200, respuesta.text
    (cookie,) = [c for c in respuesta.headers.get_list("set-cookie") if ADMIN_COOKIE in c]
    assert ADMIN_COOKIE.startswith("__Secure-")
    minusculas = cookie.lower()
    assert "secure" in minusculas.replace("__secure-", "")
    assert "httponly" in minusculas
    assert "samesite=strict" in minusculas
