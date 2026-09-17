"""Administración de contenidos: la prueba de interfaz del E-24 (RF-SES-11, RF-TUT-05, RF-EXP-06).

El administrador de contenidos edita el catálogo de estadísticos y el contenido del tutorial sin
tocar el código, y cada cambio queda en el registro de auditoría: quién, qué y cuándo (Tabla 22).

**Lo que no puede hacer** es tan importante como lo que puede: RF-SES-10 dice que los conjuntos
de datos y los análisis son privados de su propietario y que el administrador de contenidos no
tiene acceso. Aquí se comprueba por partida doble, mirando lo que sirven sus rutas y lo que
importa su módulo.

**La puerta tiene dos factores** desde el E-28 (decisión 12, ASVS 4.0.3 V4.3.1): una sesión de
cuenta institucional, abierta con el enlace que llega al correo, cuyo correo figure en
``CE_ADMIN_CORREO`` y que por eso tenga el rol de administrador; y la clave de administración.
Hasta entonces bastaba la clave, y los cambios se atribuían a una cuenta compartida.

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure
from test_rutas_cuenta import Correo, _entrar, _pasa_el_tiempo
from test_rutas_cuenta import buzon as buzon
from test_rutas_cuenta import navegador_con_correo as navegador_con_correo
from test_rutas_lienzo import AJUSTES, HX, Pantalla
from test_rutas_lienzo import navegador as navegador

from app.config import Settings
from app.main import create_app
from app.repositories.collections import AUDIT, USERS
from app.resources import text
from app.resources.anexo_d import glossary
from app.resources.recorrido import TOUR as RECORRIDO
from app.services.tutorial import glossary_order
from app.sessions import ACCOUNT_COOKIE, ADMIN_COOKIE
from arbol_html import Nodo, analizar, por_id

pytestmark = pytest.mark.integration

CLAVE = "clave-de-administracion-de-32-caracteres!"
"""La de ``AJUSTES`` (CE_CLAVE_ADMIN)."""

ADMINISTRADORA = "contenidos@uazuay.edu.ec"
"""El correo de ``CE_ADMIN_CORREO`` en ``AJUSTES``: su cuenta recibe el rol al entrar."""

ESTUDIANTE = "estudiante@uazuay.edu.ec"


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
def pantalla(navegador_con_correo: TestClient) -> Pantalla:
    """Un navegador de una instalación con registro de cuentas: sin él no hay administración."""
    return Pantalla(navegador_con_correo)


@pytest.fixture
def con_cuenta(pantalla: Pantalla, buzon: Correo) -> Pantalla:
    """El primer factor: la cuenta institucional de quien administra, abierta con su enlace."""
    _entrar(pantalla, buzon, ADMINISTRADORA)
    return pantalla


@pytest.fixture
def administrador(con_cuenta: Pantalla) -> Pantalla:
    """Los dos factores: la cuenta con el rol y la clave de administración."""
    respuesta = con_cuenta.cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 200, respuesta.text
    assert con_cuenta.cliente.cookies.get(ADMIN_COOKIE)
    return con_cuenta


def _hay_panel(raiz: Nodo) -> bool:
    return bool(raiz.buscar(lambda n: n.get("href") == "/admin/catalogo/media"))


def _pide_la_clave(raiz: Nodo) -> bool:
    return bool(raiz.buscar(lambda n: n.get("type") == "password"))


# ─────────────────────── la puerta: dos factores (decisión 12, V4.3.1) ───────────────────────


def test_sin_cuenta_no_se_entra_ni_con_la_clave(pantalla: Pantalla) -> None:
    """La clave sola ya no abre nada: primero hay que entrar con la cuenta institucional."""
    raiz = analizar(pantalla.cliente.get("/admin").text)
    assert _t("admin_acceso_dos_factores") in raiz.texto()
    assert _t("admin_acceso_sin_cuenta") in raiz.texto()
    assert raiz.buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/")
    assert not _pide_la_clave(raiz)

    respuesta = pantalla.cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 403
    assert _t("admin_acceso_sin_cuenta") in respuesta.text
    assert pantalla.cliente.cookies.get(ADMIN_COOKIE) is None
    assert not _hay_panel(analizar(respuesta.text))


def test_con_una_cuenta_sin_el_rol_tampoco(pantalla: Pantalla, buzon: Correo) -> None:
    _entrar(pantalla, buzon, ESTUDIANTE)
    raiz = analizar(pantalla.cliente.get("/admin").text)
    assert _t("admin_acceso_sin_rol") in raiz.texto()
    assert not _pide_la_clave(raiz)

    respuesta = pantalla.cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 403
    assert _t("admin_acceso_sin_rol") in respuesta.text
    assert pantalla.cliente.cookies.get(ADMIN_COOKIE) is None


def test_con_el_rol_y_una_clave_equivocada_no_se_entra(con_cuenta: Pantalla) -> None:
    raiz = analizar(con_cuenta.cliente.get("/admin").text)
    (formulario,) = raiz.buscar(lambda n: n.etiqueta == "form")
    assert formulario.get("action") == "/admin/entrar"
    assert _pide_la_clave(raiz)

    respuesta = con_cuenta.cliente.post("/admin/entrar", data={"clave": "no es la clave"})
    assert respuesta.status_code == 401
    assert _t("admin_clave_incorrecta") in respuesta.text
    assert con_cuenta.cliente.cookies.get(ADMIN_COOKIE) is None


def test_con_el_rol_y_la_clave_se_abre_el_panel(administrador: Pantalla) -> None:
    assert _hay_panel(analizar(administrador.cliente.get("/admin").text))


def test_sin_registro_de_cuentas_no_hay_administracion(navegador: TestClient) -> None:
    """SUP-2: sin servicio de correo no hay cuentas, y sin cuentas no hay primer factor."""
    raiz = analizar(navegador.get("/admin").text)
    assert _t("admin_acceso_sin_registro") in raiz.texto()
    assert not _pide_la_clave(raiz)
    respuesta = navegador.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 403
    assert navegador.cookies.get(ADMIN_COOKIE) is None


def test_una_clave_que_no_es_ascii_no_rompe_la_puerta(con_cuenta: Pantalla) -> None:
    """``hmac.compare_digest`` no admite textos con caracteres fuera de ASCII: la puerta
    respondía 500 a «contraseña»."""
    respuesta = con_cuenta.cliente.post("/admin/entrar", data={"clave": "contraseña-ñandú"})
    assert respuesta.status_code == 401
    assert _t("admin_clave_incorrecta") in respuesta.text


def test_la_clave_no_se_puede_probar_sin_freno(con_cuenta: Pantalla) -> None:
    """ASVS 4.0.3 V2.2.1: no más de 100 intentos fallidos por hora sobre una cuenta. Se frena a
    los 10, y entonces tampoco vale la clave buena hasta que pase la hora."""
    for _ in range(10):
        fallo = con_cuenta.cliente.post("/admin/entrar", data={"clave": "probando-otra-clave"})
        assert fallo.status_code == 401
    frenado = con_cuenta.cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert frenado.status_code == 429
    assert _t("admin_clave_intentos", minutos=60) in frenado.text
    assert con_cuenta.cliente.cookies.get(ADMIN_COOKIE) is None


def test_una_cookie_manipulada_no_abre_el_panel(con_cuenta: Pantalla) -> None:
    con_cuenta.cliente.cookies.set(ADMIN_COOKIE, "9999999999:" + "a" * 64)
    raiz = analizar(con_cuenta.cliente.get("/admin").text)
    assert not _hay_panel(raiz)
    assert _pide_la_clave(raiz)


def test_salir_cierra_la_sesion(administrador: Pantalla) -> None:
    """Salir de la administración cierra todas las sesiones de la persona: la de administración
    y la de su cuenta comparten la generación que sube al salir."""
    respuesta = administrador.cliente.post("/admin/salir")
    assert respuesta.status_code == 200, respuesta.text
    assert _t("admin_sesion_cerrada") in respuesta.text
    assert not administrador.cliente.cookies.get(ADMIN_COOKIE)
    assert not administrador.cliente.cookies.get(ACCOUNT_COOKIE)
    raiz = analizar(administrador.cliente.get("/admin").text)
    assert not _hay_panel(raiz)
    assert _t("admin_acceso_sin_cuenta") in raiz.texto()


# ─────────────────────────────── editar contenidos ───────────────────────────────


def test_el_panel_lista_el_catalogo_y_el_tutorial(administrador: Pantalla) -> None:
    """RF-SES-11: una interfaz para editar el catálogo, el glosario y el tutorial."""
    raiz = analizar(administrador.cliente.get("/admin").text)
    enlaces = [str(n.get("href")) for n in raiz.buscar(lambda n: n.etiqueta == "a")]
    assert "/admin/catalogo/media" in enlaces
    assert "/admin/tutorial/glosario/varianza_muestral" in enlaces
    assert "/admin/tutorial/paso/datos" in enlaces


def test_el_panel_lista_el_glosario_por_orden_alfabetico_y_el_recorrido_por_sus_pasos(
    administrador: Pantalla,
) -> None:
    """Como la página del glosario (RF-TUT-03): con más de 70 entradas, el orden en que se
    sembraron, primero el Anexo D y después las de la interfaz, no sirve para encontrar una."""
    raiz = analizar(administrador.cliente.get("/admin").text)

    def titulos(tipo: str) -> list[str]:
        (grupo,) = raiz.buscar(
            lambda n: n.etiqueta == "section" and n.get("aria-labelledby") == f"admin-{tipo}"
        )
        return [enlace.texto() for enlace in grupo.buscar(lambda n: n.etiqueta == "a")]

    glosario = titulos("glosario")
    assert len(glosario) == len(glossary())
    assert glosario == sorted(glosario, key=glossary_order)
    assert titulos("paso") == [paso.title for paso in RECORRIDO]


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


def _medida(pantalla: Pantalla, clave: str) -> dict[str, Any]:
    """Una medida tal como la publica el catálogo de la API."""
    respuesta = pantalla.cliente.get("/api/v1/catalog")
    assert respuesta.status_code == 200, respuesta.text
    (medida,) = [m for m in respuesta.json()["medidas"] if m["clave"] == clave]
    return dict(medida)


@pytest.mark.parametrize("campo", ["nombre", "definicion", "referencia"])
def test_no_se_guarda_una_medida_con_un_texto_vacio_y_todo_sigue_en_pie(
    administrador: Pantalla, campo: str
) -> None:
    """Los tres textos de una medida son obligatorios: los enseñan el selector, el panel y la API.

    El E-30 encontró que, con la referencia en blanco, la ruta escribía un documento que su
    modelo no admite: la respuesta era un 500 y, desde entonces, fallaban la lectura del catálogo,
    el cálculo en pantalla, el propio panel y el arranque de la aplicación (RNF-BDD-03).
    """
    ruta = "/admin/catalogo/moda"
    antes = _medida(administrador, "moda")
    campos = _campos(analizar(administrador.cliente.get(ruta).text))

    respuesta = administrador.cliente.post(ruta, data={**campos, campo: "   "})

    assert respuesta.status_code == 422, respuesta.text
    assert _t("admin_medida_obligatoria") in respuesta.text
    assert _medida(administrador, "moda") == antes
    assert administrador.cliente.get("/admin").status_code == 200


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
    assert _t("admin_acceso_sin_cuenta") in respuesta.text
    assert not _hay_panel(analizar(respuesta.text))
    catalogo = pantalla.cliente.get("/api/v1/catalog").json()
    (media,) = [m for m in catalogo["medidas"] if m["clave"] == "media"]
    assert media["nombre"] != "n"


def test_con_la_cuenta_pero_sin_la_clave_no_se_guarda_nada(con_cuenta: Pantalla) -> None:
    """El primer factor solo no escribe: la cuenta con el rol sin la clave es la puerta."""
    respuesta = con_cuenta.cliente.post(
        "/admin/catalogo/media", data={"nombre": "n", "definicion": "d", "referencia": "r"}
    )
    assert _pide_la_clave(analizar(respuesta.text))
    catalogo = con_cuenta.cliente.get("/api/v1/catalog").json()
    (media,) = [m for m in catalogo["medidas"] if m["clave"] == "media"]
    assert media["nombre"] != "n"


def test_salir_de_la_administracion_invalida_una_copia_de_la_cookie(
    administrador: Pantalla,
) -> None:
    """ASVS 4.0 V3.3.1 (E-27): la sesión de administración también se cierra en el servidor."""
    copias = {
        nombre: administrador.cliente.cookies.get(nombre)
        for nombre in (ADMIN_COOKIE, ACCOUNT_COOKIE)
    }
    assert all(copias.values())
    salida = administrador.cliente.post("/admin/salir")
    assert salida.status_code == 200

    for nombre, copia in copias.items():
        administrador.cliente.cookies.set(nombre, str(copia))
    raiz = analizar(administrador.cliente.get("/admin").text)
    assert not _hay_panel(raiz), "la copia sigue abriendo el panel"


def _atributos(cabecera: str) -> dict[str, str]:
    """Los atributos de una cabecera ``Set-Cookie`` tal como llega, en minúsculas."""
    partes = [parte.strip() for parte in cabecera.split(";")[1:]]
    return {
        clave.lower(): valor.lower()
        for clave, _, valor in (parte.partition("=") for parte in partes)
        if clave.lower() != "expires"
    }


def _set_cookie(respuesta: Any, nombre: str) -> str:
    (cabecera,) = [
        c for c in respuesta.headers.get_list("set-cookie") if c.startswith(f"{nombre}=")
    ]
    return str(cabecera)


def test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo(
    mongo_uri: str, nombre_base: str, buzon: Correo
) -> None:
    """RNF-SEG-05, E-27: la sesión de administración es una sesión como las demás.

    La del E-24 solo se marcaba Secure si la URL pública era https, así que en el entorno de
    desarrollo de la Tabla 26, sin TLS, la clave de administración viajaba en claro. Las de
    sesión y de cuenta son Secure siempre desde el E-25; esta también.

    Desde el E-28 lleva el prefijo ``__Host-`` y no ``__Secure-`` (ASVS 4.0.3 V3.4.4): el
    navegador la rechaza si no es Secure, si no vale para toda la aplicación o si nombra un
    dominio, así que otro subdominio de la Universidad no puede fijarla.
    """
    ajustes = Settings.model_validate(
        {
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_URL_BASE": "http://127.0.0.1:8000",
            "CE_SMTP_URL": "smtp+starttls://correo:clave@correo.uazuay.edu.ec:587",
        }
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        _entrar(Pantalla(cliente), buzon, ADMINISTRADORA)
        respuesta = cliente.post("/admin/entrar", data={"clave": CLAVE})
    assert respuesta.status_code == 200, respuesta.text
    assert ADMIN_COOKIE.startswith("__Host-")
    atributos = _atributos(_set_cookie(respuesta, ADMIN_COOKIE))
    assert {"secure", "httponly"} <= set(atributos)
    assert atributos["samesite"] == "strict"
    assert atributos["path"] == "/"
    assert "domain" not in atributos


# ─────────────── la sesión de administración es de una persona (decisión 12) ───────────────


def test_la_auditoria_guarda_el_correo_de_quien_cambia(
    administrador: Pantalla, mongo_uri: str, nombre_base: str
) -> None:
    """Tabla 22: «quién». Antes era una cuenta compartida por todos los que sabían la clave."""
    campos = _campos(analizar(administrador.cliente.get("/admin/catalogo/mediana").text))
    administrador.cliente.post(
        "/admin/catalogo/mediana", data={**campos, "referencia": "Lind, cap. 3."}
    )
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        base = cliente[nombre_base]
        (entrada,) = list(base[AUDIT].find({"clave": "mediana"}))
        (cuenta,) = list(base[USERS].find({"correo": ADMINISTRADORA}))
    finally:
        cliente.close()
    assert entrada["correo"] == ADMINISTRADORA
    assert entrada["quien"] == f"usuario:{cuenta['_id']}"
    assert cuenta["rol"] == "administrador"
    assert ADMINISTRADORA in analizar(administrador.cliente.get("/admin/auditoria").text).texto()


def test_al_salir_de_la_cuenta_cae_tambien_la_administracion(administrador: Pantalla) -> None:
    """Salir de la cuenta sube la generación de sesión de la persona, y con ella deja de valer
    también la sesión de administración, en este navegador y en cualquier copia."""
    copias = {
        nombre: administrador.cliente.cookies.get(nombre)
        for nombre in (ADMIN_COOKIE, ACCOUNT_COOKIE)
    }
    salida = administrador.cliente.post("/fragmentos/cuenta/salir", headers=HX)
    assert salida.status_code == 200, salida.text
    assert _atributos(_set_cookie(salida, ADMIN_COOKIE))["max-age"] == "0"

    assert not _hay_panel(analizar(administrador.cliente.get("/admin").text))
    for nombre, copia in copias.items():
        administrador.cliente.cookies.set(nombre, str(copia))
    assert not _hay_panel(analizar(administrador.cliente.get("/admin").text))


@pytest.fixture
def dos_administradoras(mongo_uri: str, nombre_base: str) -> Iterator[Pantalla]:
    ajustes = Settings.model_validate(
        {
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_SMTP_URL": "smtp+starttls://correo:clave@correo.uazuay.edu.ec:587",
            "CE_ADMIN_CORREO": f"{ADMINISTRADORA}, docente@uazuay.edu.ec",
        }
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        yield Pantalla(cliente)


def test_la_administracion_queda_ligada_a_la_cuenta_que_la_abrio(
    dos_administradoras: Pantalla, buzon: Correo
) -> None:
    """La cookie de administración de una persona no abre el panel en la cuenta de otra, aunque
    esa otra también tenga el rol: le falta su propia clave."""
    pantalla = dos_administradoras
    _entrar(pantalla, buzon, ADMINISTRADORA)
    assert pantalla.cliente.post("/admin/entrar", data={"clave": CLAVE}).status_code == 200
    ajena = pantalla.cliente.cookies.get(ADMIN_COOKIE)

    pantalla.cliente.cookies.clear()
    _entrar(pantalla, buzon, "docente@uazuay.edu.ec")
    pantalla.cliente.cookies.set(ADMIN_COOKIE, str(ajena))
    raiz = analizar(pantalla.cliente.get("/admin").text)
    assert not _hay_panel(raiz)
    assert _pide_la_clave(raiz)


def _rol(mongo_uri: str, nombre_base: str, correo: str) -> str:
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        cuenta = cliente[nombre_base][USERS].find_one({"correo": correo})
    finally:
        cliente.close()
    assert cuenta is not None
    return str(cuenta["rol"])


def test_el_rol_se_asigna_al_entrar_y_se_retira_si_el_correo_deja_de_figurar(
    dos_administradoras: Pantalla,
    buzon: Correo,
    mongo_uri: str,
    nombre_base: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decisión 12: el rol lo da la lista de ``CE_ADMIN_CORREO`` y se retira al dejar de figurar."""
    docente = "docente@uazuay.edu.ec"
    _entrar(dos_administradoras, buzon, docente)
    assert _rol(mongo_uri, nombre_base, docente) == "administrador"
    galletas = dict(dos_administradoras.cliente.cookies.items())

    # La misma base con una instalación que ya no tiene a la docente en la lista.
    ajustes = Settings.model_validate(
        {
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_SMTP_URL": "smtp+starttls://correo:clave@correo.uazuay.edu.ec:587",
        }
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        for nombre, valor in galletas.items():
            cliente.cookies.set(nombre, valor)
        # Con la sesión que ya tenía abierta: no entra, y el rol se le retira en ese momento.
        intento = cliente.post("/admin/entrar", data={"clave": CLAVE})
        assert intento.status_code == 403
        assert _t("admin_acceso_sin_rol") in intento.text
        assert _rol(mongo_uri, nombre_base, docente) == "usuario"
        # Y al volver a entrar con su cuenta, pasado el minuto entre dos enlaces, sigue sin él.
        cliente.cookies.clear()
        _pasa_el_tiempo(monkeypatch, minutos=2)
        _entrar(Pantalla(cliente), buzon, docente)
        assert _rol(mongo_uri, nombre_base, docente) == "usuario"


def test_salir_borra_las_dos_cookies_con_los_atributos_con_que_se_pusieron(
    con_cuenta: Pantalla,
) -> None:
    """ASVS 4.0.3 V3.3.1: el navegador no borra una cookie ``__Host-`` si el borrado no es Secure.

    Se comprueba sobre la cabecera tal como llega: el almacén de cookies del cliente de pruebas
    no aplica los prefijos, y la borraría igual aunque el navegador no lo hiciera.
    """
    entrada = con_cuenta.cliente.post("/admin/entrar", data={"clave": CLAVE})
    puesta = _atributos(_set_cookie(entrada, ADMIN_COOKIE))

    salida = con_cuenta.cliente.post("/admin/salir")

    borrado = _atributos(_set_cookie(salida, ADMIN_COOKIE))
    assert borrado.pop("max-age") == "0"
    assert borrado == {clave: valor for clave, valor in puesta.items() if clave != "max-age"}
    borrado_cuenta = _atributos(_set_cookie(salida, ACCOUNT_COOKIE))
    assert borrado_cuenta.pop("max-age") == "0"
    assert borrado_cuenta == {"path": "/", "samesite": "lax", "secure": "", "httponly": ""}


def test_salir_sin_poder_cerrar_la_sesion_en_el_servidor_no_finge_que_se_ha_salido(
    administrador: Pantalla, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si MongoDB deja de responder al subir la generación, la sesión sigue abierta: se dice, y
    las cookies se quedan para volver a intentarlo."""

    async def sin_base(*_: object, **__: object) -> None:
        raise ConnectionFailure("mongo no responde")

    with monkeypatch.context() as parche:
        parche.setattr("app.pages.admin.revoke_sessions", sin_base)
        salida = administrador.cliente.post("/admin/salir")
    assert salida.status_code == 503
    assert _t("admin_salida_fallida") in salida.text
    assert "set-cookie" not in salida.headers
    assert administrador.cliente.cookies.get(ADMIN_COOKIE)

    # Cuando la base vuelve, salir funciona.
    assert administrador.cliente.post("/admin/salir").status_code == 200
    assert not administrador.cliente.cookies.get(ADMIN_COOKIE)
