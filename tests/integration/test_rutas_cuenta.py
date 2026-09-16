"""Sesiones anónimas y cuentas institucionales: la prueba de interfaz del E-25.

RF-SES-01 a RF-SES-10, CU-11 y RNF-SEG-05, con el principio rector PR-4 por delante: **el uso
completo funciona sin registro**, y la cuenta es una comodidad para conservar el trabajo, nunca
una barrera.

Lo que se comprueba aquí:

- sin cuenta se calcula, se grafica, se explica y se exporta igual (RF-SES-01), y la pantalla
  avisa de que el trabajo caduca antes de que se carguen datos (RF-SES-03);
- el alta y el acceso son el mismo enlace de un solo uso, que caduca y no se puede reutilizar
  (RF-SES-04), y sin servicio de correo el registro no existe, pero el modo anónimo sí (SUP-2);
- lo guardado es privado de su dueño (RF-SES-10) y no caduca (RF-SES-05);
- el criterio de cierre: **un análisis guardado se recupera con los mismos valores** (RF-SES-06)
  y **el borrado de la cuenta no deja rastro, en tres acciones** (RF-SES-08).

El correo no se envía de verdad: se sustituye el envío por uno que guarda el mensaje, que es lo
que haría un servidor de pruebas.

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from test_rutas_lienzo import AJUSTES, HX, Pantalla
from test_rutas_lienzo import navegador as navegador

from app.config import Settings
from app.main import create_app
from app.pages import accounts as rutas_cuenta
from app.repositories.collections import ANALYSES, DATASETS, USERS
from app.resources import text
from app.sessions import ACCOUNT_COOKIE, LINK_COOKIE, SESSION_COOKIE
from arbol_html import Nodo, analizar, por_id
from core.version import ENGINE_VERSION

pytestmark = pytest.mark.integration

CORREO = "estudiante@uazuay.edu.ec"


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


class Correo:
    """El buzón de pruebas: lo que la aplicación habría enviado."""

    def __init__(self) -> None:
        self.enviados: list[dict[str, str]] = []

    def __call__(self, settings: Settings, *, to: str, subject: str, body: str) -> None:
        self.enviados.append({"para": to, "asunto": subject, "cuerpo": body})

    @property
    def ultimo_enlace(self) -> str:
        (enlace,) = re.findall(r"https?://\S+", self.enviados[-1]["cuerpo"])
        return str(enlace)


@pytest.fixture
def buzon(monkeypatch: pytest.MonkeyPatch) -> Correo:
    correo = Correo()
    # Se sustituye donde se usa: la ruta importó la función en su propio espacio.
    monkeypatch.setattr(rutas_cuenta, "send_message", correo)
    return correo


@pytest.fixture
def navegador_con_correo(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    """La aplicación con un servidor de correo configurado, para que el registro exista."""
    ajustes = Settings.model_validate(
        {
            **AJUSTES,
            "CE_MONGO_URI": mongo_uri,
            "CE_MONGO_BD": nombre_base,
            "CE_REGISTRO_ACTIVO": True,
            "CE_SMTP_URL": "smtp+starttls://correo:clave@correo.uazuay.edu.ec:587",
        }
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        yield cliente


@pytest.fixture
def pantalla(navegador_con_correo: TestClient) -> Pantalla:
    return Pantalla(navegador_con_correo)


def _entrar(pantalla: Pantalla, buzon: Correo, correo: str = CORREO) -> str:
    """Pide el enlace y lo usa, como quien abre el correo y pulsa (RF-SES-04)."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": correo}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    assert _t("cuenta_revise_su_correo") in respuesta.text
    enlace = buzon.ultimo_enlace
    visita = pantalla.cliente.get(_ruta(enlace))
    assert visita.status_code == 200, visita.text
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    return enlace


def _ruta(enlace: str) -> str:
    """La parte del enlace que se pide al servidor de pruebas."""
    return enlace.split("8000", 1)[-1] if "8000" in enlace else enlace


def _cuenta(pantalla: Pantalla) -> Nodo:
    return por_id(pantalla.recargar(), "cuenta")


# ─────────────────────── sin cuenta se puede todo (PR-4, RF-SES-01) ───────────────────────


def test_sin_cuenta_se_calcula_y_se_exporta(pantalla: Pantalla) -> None:
    """RF-SES-01: el uso completo funciona sin registro."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    assert pantalla.tarjetas
    datos = {**pantalla.vigente, "receta": pantalla.recetas()}
    exportacion = pantalla.cliente.post("/fragmentos/tarjetas/exportar/pdf", data=datos)
    assert exportacion.status_code == 200
    assert exportacion.content.startswith(b"%PDF-")


def test_la_pantalla_avisa_de_que_el_trabajo_caduca_antes_de_cargar_datos(
    pantalla: Pantalla,
) -> None:
    """RF-SES-03: visible y antes de que el usuario cargue datos."""
    raiz = pantalla.recargar()
    aviso = por_id(raiz, "aviso-caducidad")
    assert _t("caducidad_aviso", horas=24) in aviso.texto()
    assert "hidden" not in aviso.atributos
    # Está en la zona de datos, antes de la rejilla.
    assert por_id(raiz, "zona-datos") in aviso.ancestros()


def test_la_cookie_de_sesion_cumple_lo_que_pide_la_norma(pantalla: Pantalla) -> None:
    """RNF-SEG-05: testigo aleatorio, HttpOnly, Secure y SameSite; y prefijo __Host-."""
    respuesta = pantalla.cliente.post("/fragmentos/rejilla/celda", data={"fila": "1", "columna": "1", "valor": "1"}, headers=HX)  # fmt: skip
    (cookie,) = [c for c in respuesta.headers.get_list("set-cookie") if SESSION_COOKIE in c]
    assert SESSION_COOKIE.startswith("__Host-")
    minusculas = cookie.lower()
    assert "httponly" in minusculas and "secure" in minusculas
    assert "samesite=lax" in minusculas
    assert "Domain=" not in cookie
    assert "Path=/;" in cookie or cookie.rstrip().endswith("Path=/")


# ─────────────────────────── entrar con una cuenta (RF-SES-04) ───────────────────────────


def test_sin_servicio_de_correo_no_hay_registro_pero_si_modo_anonimo(
    navegador: TestClient,
) -> None:
    """SUP-2: el registro se desactiva y no se resiente ningún requisito de prioridad A."""
    pantalla = Pantalla(navegador)
    cuenta = por_id(pantalla.recargar(), "cuenta")
    assert cuenta.buscar(lambda n: n.get("hx-post") == "/fragmentos/cuenta/entrar") == []
    assert _t("cuenta_sin_registro") in cuenta.texto()
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX
    )
    assert respuesta.status_code == 404


def test_el_enlace_de_un_solo_uso_abre_la_sesion(pantalla: Pantalla, buzon: Correo) -> None:
    enlace = _entrar(pantalla, buzon)
    assert buzon.enviados[-1]["para"] == CORREO
    assert CORREO in _cuenta(pantalla).texto()

    # De un solo uso: el mismo enlace ya no vale.
    pantalla.cliente.cookies.delete(ACCOUNT_COOKIE)
    otra = pantalla.cliente.get(_ruta(enlace))
    assert _t("cuenta_enlace_no_valido") in otra.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_un_correo_que_no_es_institucional_se_rechaza(pantalla: Pantalla, buzon: Correo) -> None:
    """RF-SES-04: correo institucional de la Universidad del Azuay."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": "alguien@gmail.com"}, headers=HX
    )
    assert respuesta.status_code == 422
    assert _t("cuenta_correo_no_institucional") in respuesta.text
    assert buzon.enviados == []


def test_un_enlace_inventado_no_abre_nada(pantalla: Pantalla) -> None:
    respuesta = pantalla.cliente.get("/cuenta/verificar", params={"testigo": "a" * 43})
    assert _t("cuenta_enlace_no_valido") in respuesta.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_salir_de_la_cuenta_devuelve_a_la_sesion_anonima(pantalla: Pantalla, buzon: Correo) -> None:
    _entrar(pantalla, buzon)
    respuesta = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    assert _t("sesion_anonima") in _cuenta(pantalla).texto()


def test_el_trabajo_de_la_sesion_anonima_pasa_a_la_cuenta(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """Entrar no puede perder lo que se estaba haciendo."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _entrar(pantalla, buzon)

    raiz = pantalla.recargar()
    assert por_id(raiz, "rejilla-estado").get("data-conjunto")
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        base = cliente[nombre_base]
        propietarios = {d["propietario"] for d in base[DATASETS].find({"tipo": "conjunto"})}
        assert all(p.startswith("usuario:") for p in propietarios), propietarios
    finally:
        cliente.close()


# ─────────────────────────── guardar y recuperar (CU-11) ───────────────────────────


def test_criterio_de_cierre_un_analisis_guardado_se_recupera_con_los_mismos_valores(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-SES-06 y CU-11: los mismos resultados, con los convenios de entonces."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "varianza"])
    (tarjeta,) = pantalla.tarjetas
    mostrado = tarjeta.texto()

    guardado = pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Mi primer análisis"},
        headers=HX,
    )
    assert guardado.status_code == 200, guardado.text
    assert _t("cuenta_guardado", nombre="Mi primer análisis") in guardado.text

    # En otra sesión del mismo usuario: la lista lo trae y se abre con lo mismo.
    listado = analizar(pantalla.cliente.get("/cuenta").text)
    (abrir,) = listado.buscar(
        lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/cuenta/abrir"
    )
    assert "Mi primer análisis" in listado.texto()
    recuperado = pantalla.cliente.post(
        "/fragmentos/cuenta/abrir", data={"analisis": str(abrir.get("value"))}, headers=HX
    )
    assert recuperado.status_code == 200, recuperado.text
    devuelto = analizar(recuperado.text)
    for valor in ("74.125", "175.418"):
        assert valor in devuelto.texto(), valor
    assert "74.125" in mostrado


def test_lo_de_una_sesion_caduca_y_lo_de_una_cuenta_no(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """RF-SES-02 frente a RF-SES-05: las 24 horas son de la sesión anónima."""
    pantalla.cargar_ejemplo("anexo_b1")
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        base = cliente[nombre_base]
        anonimo = base[DATASETS].find_one({"tipo": "conjunto"})
        assert anonimo is not None and anonimo["expiraEn"] is not None

        _entrar(pantalla, buzon)  # al entrar, lo que había deja de caducar
        de_la_cuenta = base[DATASETS].find_one({"tipo": "conjunto"})
        assert de_la_cuenta is not None and de_la_cuenta["expiraEn"] is None
        bloques = list(base[DATASETS].find({"tipo": "bloque"}))
        assert bloques and all(b["expiraEn"] is None for b in bloques)

        pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
        pantalla.cliente.post(
            "/fragmentos/cuenta/guardar",
            data={"receta": pantalla.recetas()[0], "nombre": "Conservado"},
            headers=HX,
        )
        guardado = base[ANALYSES].find_one({"tipo": "analisis"})
        assert guardado is not None
        assert (guardado["nombre"], guardado["expiraEn"]) == ("Conservado", None)
    finally:
        cliente.close()


def test_lo_de_una_cuenta_no_lo_ve_otra(pantalla: Pantalla, buzon: Correo) -> None:
    """RF-SES-10: privados de su propietario."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Privado"},
        headers=HX,
    )
    identificador = re.findall(r'value="([0-9a-f]{24})"', pantalla.cliente.get("/cuenta").text)[0]

    pantalla.cliente.cookies.delete(ACCOUNT_COOKIE)
    pantalla.cliente.cookies.delete(SESSION_COOKIE)
    _entrar(pantalla, buzon, "otra@uazuay.edu.ec")
    assert "Privado" not in pantalla.cliente.get("/cuenta").text
    ajeno = pantalla.cliente.post(
        "/fragmentos/cuenta/abrir", data={"analisis": identificador}, headers=HX
    )
    assert _t("cuenta_analisis_no_encontrado") in ajeno.text


def test_un_analisis_guardado_se_elimina(pantalla: Pantalla, buzon: Correo) -> None:
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Para borrar"},
        headers=HX,
    )
    identificador = re.findall(r'value="([0-9a-f]{24})"', pantalla.cliente.get("/cuenta").text)[0]
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/eliminar-analisis", data={"analisis": identificador}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    assert "Para borrar" not in pantalla.cliente.get("/cuenta").text


# ─────────────────────────── borrar la cuenta (RF-SES-08) ───────────────────────────


def test_criterio_de_cierre_borrar_la_cuenta_no_deja_rastro_en_tres_acciones(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """RF-SES-08: tres acciones desde la pantalla principal, sin justificación."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Se va a ir"},
        headers=HX,
    )

    # 1. Abrir «Mi cuenta» desde la cabecera de la pantalla principal.
    (enlace,) = _cuenta(pantalla).buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/cuenta")
    pagina = analizar(pantalla.cliente.get(str(enlace.get("href"))).text)
    # 2. Pedir el borrado.
    (boton,) = pagina.buscar(
        lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/cuenta/borrar"
    )
    confirmacion = pantalla.cliente.post(str(boton.get("hx-post")), headers=HX)
    assert _t("cuenta_borrar_confirmar") in confirmacion.text
    # 3. Confirmar.
    final = pantalla.cliente.post(
        "/fragmentos/cuenta/borrar", data={"confirmado": "true"}, headers=HX
    )
    assert final.status_code == 200, final.text
    assert _t("cuenta_borrada") in final.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)

    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        base = cliente[nombre_base]
        assert base[USERS].count_documents({"correo": CORREO}) == 0
        assert base[DATASETS].count_documents({}) == 0
        assert base[ANALYSES].count_documents({}) == 0
    finally:
        cliente.close()


def test_un_analisis_de_otra_version_del_motor_se_avisa_y_se_puede_recalcular(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """RF-SES-07 y CU-11 5b: se advierte, se ofrece recalcular y se enseñan los dos."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "De otra versión"},
        headers=HX,
    )
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        cliente[nombre_base][ANALYSES].update_one(
            {"tipo": "analisis"}, {"$set": {"motorVersion": "0.0.9"}}
        )
    finally:
        cliente.close()

    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    assert _t("cuenta_otro_motor", guardado="0.0.9", vigente=ENGINE_VERSION) in pagina.texto()
    (recalcular,) = pagina.buscar(
        lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/cuenta/recalcular"
    )
    identificador = re.findall(r'value="([0-9a-f]{24})"', pantalla.cliente.get("/cuenta").text)[0]
    respuesta = pantalla.cliente.post(
        str(recalcular.get("hx-post")), data={"analisis": identificador}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    devuelto = analizar(respuesta.text)
    tarjetas = devuelto.buscar(
        lambda n: n.etiqueta == "article" and "tarjeta" in str(n.get("class") or "")
    )
    assert len(tarjetas) == 2
    assert _t("cuenta_recalculado_igual") in devuelto.texto()


def test_un_analisis_sin_su_conjunto_se_conserva_pero_no_se_recalcula(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """CU-11 E1: se informa y se conserva la instantánea, sin posibilidad de recálculo."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Sin conjunto"},
        headers=HX,
    )
    identificador = re.findall(r'value="([0-9a-f]{24})"', pantalla.cliente.get("/cuenta").text)[0]
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        cliente[nombre_base][DATASETS].delete_many({})
    finally:
        cliente.close()

    abierto = pantalla.cliente.post(
        "/fragmentos/cuenta/abrir", data={"analisis": identificador}, headers=HX
    )
    assert abierto.status_code == 200, abierto.text
    assert _t("cuenta_sin_conjunto") in abierto.text
    assert "74.125" in abierto.text  # la instantánea se conserva

    recalculo = pantalla.cliente.post(
        "/fragmentos/cuenta/recalcular", data={"analisis": identificador}, headers=HX
    )
    assert recalculo.status_code == 409
    assert _t("cuenta_sin_conjunto") in recalculo.text


def test_sin_cuenta_no_se_guarda_nada(pantalla: Pantalla) -> None:
    """RF-SES-05: guardar es de las cuentas; sin ella, se dice y no se escribe."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "No debería"},
        headers=HX,
    )
    assert respuesta.status_code == 403
    assert _t("cuenta_guardar_sin_cuenta") in respuesta.text


def test_pedir_el_enlace_dos_veces_invalida_el_anterior(pantalla: Pantalla, buzon: Correo) -> None:
    """Entrar otra vez es pedir otro enlace: el anterior deja de valer."""
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    primero = buzon.ultimo_enlace
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    segundo = buzon.ultimo_enlace
    assert primero != segundo

    viejo = pantalla.cliente.get(_ruta(primero))
    assert _t("cuenta_enlace_no_valido") in viejo.text
    nuevo = pantalla.cliente.get(_ruta(segundo))
    assert nuevo.status_code == 200
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


# ───────────── los derechos del titular (E-27, RNF-PRI-04, RNF-SEG-01) ─────────────


def test_entrar_renueva_el_testigo_de_la_sesion(pantalla: Pantalla, buzon: Correo) -> None:
    """ASVS 4.0 V3.2.1, nivel 1: autenticarse cambia el testigo de sesión.

    El testigo anónimo se lleva su trabajo a la cuenta y deja de valer para nada. Renovarlo
    cierra la puerta a fijar antes de tiempo el que se usará después de entrar.
    """
    pantalla.cargar_ejemplo("anexo_b1")
    anterior = pantalla.cliente.cookies.get(SESSION_COOKIE)
    assert anterior

    _entrar(pantalla, buzon)

    assert pantalla.cliente.cookies.get(SESSION_COOKIE) != anterior


def test_criterio_de_cierre_el_titular_se_lleva_todos_sus_datos(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RNF-PRI-04: portabilidad. Todo lo que el sistema guarda de él, en un archivo legible."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    guardado = pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Mi primer análisis"},
        headers=HX,
    )
    assert guardado.status_code == 200, guardado.text

    descarga = pantalla.cliente.get("/cuenta/datos")

    assert descarga.status_code == 200, descarga.text
    assert descarga.headers["content-type"].startswith("application/json")
    assert "attachment" in descarga.headers["content-disposition"]
    datos = descarga.json()
    assert datos["cuenta"]["correo"] == CORREO
    assert datos["cuenta"]["altaEn"]
    (conjunto,) = datos["conjuntos"]
    # Guardar un análisis pone su nombre también al conjunto, que es lo que lo conserva (E-25).
    assert conjunto["nombre"] == "Mi primer análisis"
    assert [columna["nombre"] for columna in conjunto["columnas"]] == ["Puntaje", "Facultad"]
    assert conjunto["filas"][0] == [62, "Administración"]
    assert len(conjunto["filas"]) == 24
    (analisis,) = datos["analisis"]
    assert analisis["nombre"] == "Mi primer análisis"
    assert analisis["variables"] == ["Puntaje"]
    assert "74.125" in str(analisis["resultados"])


def test_sin_nada_guardado_la_descarga_sigue_siendo_valida(pantalla: Pantalla) -> None:
    """Una sesión anónima recién abierta tiene derecho a sus datos igual: no hay ninguno."""
    descarga = pantalla.cliente.get("/cuenta/datos")
    assert descarga.status_code == 200, descarga.text
    datos = descarga.json()
    assert datos["cuenta"] is None
    assert datos["conjuntos"] == []
    assert datos["analisis"] == []


def test_la_descarga_no_deja_ver_lo_de_otro(pantalla: Pantalla, buzon: Correo) -> None:
    """El derecho es sobre los datos propios: la ruta no admite decir de quién."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    ajena = pantalla.cliente.get("/cuenta/datos", params={"propietario": "usuario:otro"})
    assert ajena.status_code == 200
    assert ajena.json()["cuenta"]["correo"] == CORREO


def test_un_enlace_abierto_en_otro_navegador_no_entra_ni_se_lleva_el_trabajo_de_nadie(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """ASVS 4.0 V4.2.2, falsificación del acceso (E-27).

    Quien pide un enlace para su propia cuenta y se lo manda a otra persona («mira este
    análisis») no puede conseguir dos cosas: meterla en su cuenta sin que lo sepa y, sobre
    todo, llevarse a su cuenta el trabajo anónimo que esa persona tenía abierto.
    """
    atacante = "curioso@uazuay.edu.ec"
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": atacante}, headers=HX)
    enlace = buzon.ultimo_enlace
    galletas_del_atacante = dict(pantalla.cliente.cookies.items())

    # Otra persona, en su navegador, con su trabajo sin guardar.
    pantalla.cliente.cookies.clear()
    pantalla.cargar_ejemplo("anexo_b1")
    victima = pantalla.cliente.get(_ruta(enlace))

    assert victima.status_code == 400
    assert _t("cuenta_enlace_otro_navegador") in victima.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        propietarios = {
            d["propietario"] for d in cliente[nombre_base][DATASETS].find({"tipo": "conjunto"})
        }
    finally:
        cliente.close()
    assert propietarios and all(p.startswith("sesion:") for p in propietarios), propietarios

    # El intento no ha gastado el enlace: en el navegador que lo pidió sigue valiendo.
    pantalla.cliente.cookies.clear()
    for nombre, valor in galletas_del_atacante.items():
        pantalla.cliente.cookies.set(nombre, valor)
    propio = pantalla.cliente.get(_ruta(enlace))
    assert propio.status_code == 200
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_la_marca_del_enlace_cumple_lo_que_pide_la_norma(pantalla: Pantalla, buzon: Correo) -> None:
    """La marca que liga el enlace al navegador es una cookie de sesión más (RNF-SEG-05)."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX
    )
    (cookie,) = [c for c in respuesta.headers.get_list("set-cookie") if LINK_COOKIE in c]
    assert LINK_COOKIE.startswith("__Host-")
    minusculas = cookie.lower()
    assert "httponly" in minusculas and "secure" in minusculas
    # Lax, no Strict: el enlace llega desde el correo, en una navegación de otro sitio.
    assert "samesite=lax" in minusculas
    # La marca no es el testigo del correo: quien lea las cookies no puede entrar con ella.
    testigo = buzon.ultimo_enlace.rsplit("testigo=", 1)[-1]
    assert testigo not in cookie
