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

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import MongoClient
from test_rutas_lienzo import AJUSTES, HX, Pantalla
from test_rutas_lienzo import navegador as navegador
from test_rutas_rejilla import _valores as valores_de_la_rejilla
from test_rutas_tutorial import seguir_al_recorrido

from app.api.dependencies import now as reloj_real
from app.config import Settings
from app.main import create_app
from app.pages import accounts as rutas_cuenta
from app.repositories.collections import ANALYSES, DATASETS, USERS
from app.resources import text
from app.services.accounts import LINK_RESEND_SECONDS
from app.sessions import ACCOUNT_COOKIE, LINK_COOKIE, SESSION_COOKIE
from arbol_html import Nodo, analizar, nombre_accesible, por_id
from core import frequency as frecuencias
from core.models import QuantileType
from core.position import quantile_value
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
    visita = _usar_enlace(pantalla.cliente, enlace)
    assert visita.status_code == 200, visita.text
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    return enlace


def _ruta(enlace: str) -> str:
    """La parte del enlace que el navegador pide al servidor: sin el fragmento, que no envía."""
    sin_fragmento = enlace.split("#", 1)[0]
    return sin_fragmento.split("8000", 1)[-1] if "8000" in sin_fragmento else sin_fragmento


def _usar_enlace(cliente: TestClient, enlace: str, *, follow_redirects: bool = True) -> Any:
    """Lo que hace el navegador con el enlace del correo (ASVS 4.0.3 V8.3.1, E-28).

    Pide la página sin el fragmento, y su script envía el testigo del fragmento en el cuerpo del
    formulario de la página.
    """
    pagina = cliente.get(_ruta(enlace))
    assert pagina.status_code == 200, pagina.text
    (formulario,) = analizar(pagina.text).buscar(lambda n: n.get("id") == "cuenta-verificar")
    assert (formulario.get("method"), formulario.get("action")) == ("post", "/cuenta/verificar")
    testigo = parse_qs(urlsplit(enlace).fragment).get("testigo", [""])[0]
    return cliente.post(
        "/cuenta/verificar", data={"testigo": testigo}, follow_redirects=follow_redirects
    )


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
    otra = _usar_enlace(pantalla.cliente, enlace)
    assert _t("cuenta_enlace_no_valido") in otra.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_cualquier_correo_se_puede_registrar(pantalla: Pantalla, buzon: Correo) -> None:
    """RF-SES-04, corregido en la ERS v1.6 (errata E-22): la aplicación se publica en línea y quien
    quiera usarla puede tener su cuenta, sea o no de la Universidad. Antes solo se registraban las
    direcciones terminadas en uazuay.edu.ec."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": "alguien@gmail.com"}, headers=HX
    )
    assert respuesta.status_code == 200
    assert _t("cuenta_revise_su_correo") in respuesta.text
    assert [correo["para"] for correo in buzon.enviados] == ["alguien@gmail.com"]


@pytest.mark.parametrize(
    "correo",
    ["alguien", "alguien@", "@dominio.com", "alguien@dominio", "alguien arroba dominio.com"],
)
def test_un_correo_mal_escrito_se_rechaza_y_no_se_escribe_a_nadie(
    pantalla: Pantalla, buzon: Correo, correo: str
) -> None:
    """Abrir el registro no es aceptar cualquier cosa: sin una dirección con su nombre, su arroba y
    su dominio no hay a quién escribir, y la aplicación lo dice en vez de intentarlo."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": correo}, headers=HX
    )
    assert respuesta.status_code == 422, correo
    assert _t("cuenta_correo_no_valido") in respuesta.text
    assert buzon.enviados == []


def test_un_enlace_inventado_no_abre_nada(pantalla: Pantalla) -> None:
    respuesta = pantalla.cliente.post("/cuenta/verificar", data={"testigo": "a" * 43})
    assert respuesta.status_code == 400
    assert _t("cuenta_enlace_no_valido") in respuesta.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_el_testigo_del_enlace_no_viaja_en_la_direccion(pantalla: Pantalla, buzon: Correo) -> None:
    """ASVS 4.0.3 V8.3.1 (salvedad S-2 del E-28): nada delicado en la consulta.

    El testigo va en el fragmento del enlace (``#testigo=…``), que el navegador no envía al
    servidor, y la página lo manda en el cuerpo de un POST. Hasta el E-28 iba en la consulta
    (``/cuenta/verificar?testigo=…``), y lo usaba la propia petición GET.
    """
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    enlace = urlsplit(buzon.ultimo_enlace)
    testigo = parse_qs(enlace.fragment)["testigo"][0]
    assert (enlace.path, enlace.query, len(testigo) >= 43) == ("/cuenta/verificar", "", True)

    pagina = pantalla.cliente.get("/cuenta/verificar")
    assert pagina.status_code == 200
    raiz = analizar(pagina.text)
    (formulario,) = raiz.buscar(lambda n: n.get("id") == "cuenta-verificar")
    assert _campos_de(formulario) == {"testigo": ""}
    assert raiz.buscar(lambda n: n.etiqueta == "script" and n.get("src") == "/static/js/enlace.js")

    # Con el testigo en la consulta no se entra, no se repite en la página y no se gasta.
    en_la_consulta = pantalla.cliente.get("/cuenta/verificar", params={"testigo": testigo})
    assert testigo not in en_la_consulta.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)

    entrada = pantalla.cliente.post(
        "/cuenta/verificar", data={"testigo": testigo}, follow_redirects=False
    )
    assert (entrada.status_code, entrada.headers["location"]) == (303, "/")
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_el_script_del_enlace_lee_el_fragmento_lo_borra_de_la_direccion_y_lo_envia() -> None:
    """Lo que el cliente de pruebas no ejecuta; la demostración en el navegador lo recorre entero."""
    raiz = Path(__file__).resolve().parents[2]
    script = (raiz / "app/static/js/enlace.js").read_text(encoding="utf-8")
    for pieza in ("cuenta-verificar", "location.hash", "history.replaceState", "requestSubmit"):
        assert pieza in script, pieza


def test_el_correo_y_el_formulario_dicen_que_el_enlace_solo_vale_en_este_navegador(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """ASVS 4.0.3 V2.2.2 (salvedad S-1 del E-28): el correo es el único autenticador, con las
    medidas que limitan su riesgo; quien lo usa tiene que saber la que le afecta."""
    assert _t("cuenta_entrar_ayuda") in _cuenta(pantalla).texto()
    assert "navegador" in _t("cuenta_entrar_ayuda")
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    assert "mismo navegador" in buzon.enviados[-1]["cuerpo"]


def test_mi_cuenta_se_abre_en_otra_pestana_y_da_acceso_al_tutorial(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-TUT-06 (E-28): ir a «Mi cuenta» no se lleva las tarjetas del lienzo, y desde allí el
    tutorial abre la pantalla de trabajo con el recorrido empezado."""
    _entrar(pantalla, buzon)
    (enlace,) = _cuenta(pantalla).buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/cuenta")
    assert (enlace.get("target"), enlace.get("rel")) == ("_blank", "noopener")

    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    (tutorial,) = por_id(pagina, "zona-cabecera").buscar(
        lambda n: n.etiqueta == "a" and n.texto() == _t("tutorial")
    )
    seguir_al_recorrido(pantalla, tutorial)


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

    # En otra sesión del mismo usuario: la lista lo trae y se abre con lo mismo. Desde el E-28,
    # «Abrir» lleva a la pantalla de trabajo, que lo carga en su lienzo.
    assert "Mi primer análisis" in _guardados(pantalla)
    _, carga, devuelto = _abrir_desde_mi_cuenta(pantalla, "Mi primer análisis")
    assert carga.get("hx-post") == "/fragmentos/cuenta/abrir"
    for valor in ("74.125", "175.418"):
        assert valor in devuelto.texto(), valor
    assert "74.125" in mostrado


# ─────────── lo que se conserva de una cuenta (decisión 16 del E-28, PR-5) ───────────
#
# Hasta el E-28, lo de una cuenta no caducaba nunca, guardado o no, y al entrar el trabajo anónimo
# dejaba de caducar: lo fijaba la prueba «lo de una sesión caduca y lo de una cuenta no». La
# decisión 16 lo cambia: una cuenta conserva lo que se guarda, y lo demás caduca como sin ella.

UN_DIA = timedelta(hours=24)


@contextmanager
def _base_de_datos(mongo_uri: str, nombre_base: str) -> Iterator[Any]:
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        yield cliente[nombre_base]
    finally:
        cliente.close()


def _guardar(pantalla: Pantalla, nombre: str) -> None:
    """Guarda con un nombre la tarjeta más reciente del lienzo (CU-11)."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": nombre},
        headers=HX,
    )
    assert respuesta.status_code == 200, respuesta.text
    assert _t("cuenta_guardado", nombre=nombre) in respuesta.text


def _identificador(elemento: Nodo) -> str:
    """El identificador del análisis que llevan los controles de un elemento de la lista."""
    (identificador,) = {
        str(encontrado)
        for nodo in [elemento, *elemento.elementos()]
        for valor in nodo.atributos.values()
        for encontrado in re.findall(r"[0-9a-f]{24}", str(valor or ""))
    }
    return identificador


def _elementos_de(lista: Nodo) -> list[Nodo]:
    """Los elementos de una lista de «Mi cuenta»: la de análisis o, desde WP-B, la de conjuntos."""
    return lista.buscar(lambda n: "cuenta__guardado" in str(n.get("class") or "").split())


def _guardados(pantalla: Pantalla) -> dict[str, str]:
    """Los análisis que lista «Mi cuenta»: su nombre y su identificador."""
    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    elementos = _elementos_de(por_id(pagina, "cuenta-guardados"))
    return {
        elemento.buscar(lambda n: "cuenta__nombre" in str(n.get("class") or ""))[0].texto(): (
            _identificador(elemento)
        )
        for elemento in elementos
    }


def _caducidades(base: Any, conjunto: Any) -> set[Any]:
    """La caducidad de los metadatos y de los bloques de un conjunto."""
    return {
        documento["expiraEn"]
        for documento in base[DATASETS].find({"$or": [{"_id": conjunto}, {"conjuntoId": conjunto}]})
    }


def _filas(base: Any, conjunto: Any) -> list[list[Any]]:
    """Las filas de un conjunto tal como están en la base de datos: las de su generación, en orden."""
    metadatos = base[DATASETS].find_one({"_id": conjunto})
    bloques = base[DATASETS].find(
        {"conjuntoId": conjunto, "tipo": "bloque", "generacion": metadatos["generacion"]},
        sort=[("desde", 1)],
    )
    return [fila for bloque in bloques for fila in bloque["filas"]]


def _conjunto_de_la_rejilla(pantalla: Pantalla) -> ObjectId:
    identificador = por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")
    assert identificador, "la rejilla no tiene conjunto"
    return ObjectId(str(identificador))


def test_al_entrar_el_trabajo_anonimo_pasa_a_la_cuenta_con_su_caducidad(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """Decisión 16: entrar no lo vuelve permanente. Guardarlo, sí."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    with _base_de_datos(mongo_uri, nombre_base) as base:
        antes = {d["_id"]: d["expiraEn"] for c in (DATASETS, ANALYSES) for d in base[c].find()}
        assert antes and None not in antes.values()

        _entrar(pantalla, buzon)

        despues = {d["_id"]: d for c in (DATASETS, ANALYSES) for d in base[c].find()}
        assert {clave: d["expiraEn"] for clave, d in despues.items()} == antes
        assert all(d["propietario"].startswith("usuario:") for d in despues.values())


def test_en_una_cuenta_caduca_lo_que_no_se_guarda(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """Decisión 16: la rejilla y los análisis sin guardar de una cuenta caducan como sin ella, a
    las 24 horas de su última modificación."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.editar_celda(1, 1, "63")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    with _base_de_datos(mongo_uri, nombre_base) as base:
        (conjunto,) = base[DATASETS].find({"tipo": "conjunto"})
        assert conjunto["propietario"].startswith("usuario:")
        assert UN_DIA - timedelta(seconds=5) <= conjunto["expiraEn"] - conjunto["modificadoEn"]
        assert conjunto["expiraEn"] - conjunto["modificadoEn"] <= UN_DIA
        assert _caducidades(base, conjunto["_id"]) == {conjunto["expiraEn"]}
        (analisis,) = base[ANALYSES].find({"tipo": "analisis"})
        assert analisis["nombre"] is None
        assert analisis["expiraEn"] == conjunto["expiraEn"]


def test_guardar_un_analisis_conserva_una_copia_de_sus_datos_y_lo_demas_sigue_caducando(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """Decisión 16 y CU-11, paso 2: lo guardado se conserva hasta que su dueño lo borre, con una
    copia de los datos con los que se calculó. La rejilla y otro análisis sin guardar caducan.

    Hasta el E-28 se conservaba el conjunto de la propia rejilla, que se sigue editando: lo fijaba
    esta prueba con el nombre «guardar un análisis lo conserva con su conjunto».
    """
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    rejilla = _conjunto_de_la_rejilla(pantalla)
    _guardar(pantalla, "Conservado")
    with _base_de_datos(mongo_uri, nombre_base) as base:
        guardado = base[ANALYSES].find_one({"tipo": "analisis", "nombre": "Conservado"})
        assert guardado is not None and guardado["expiraEn"] is None
        copia = guardado["conjuntoId"]
        assert copia != rejilla
        bloques = list(base[ANALYSES].find({"tipo": "bloque", "analisisId": guardado["_id"]}))
        assert bloques and all((b["expiraEn"], b["conjuntoId"]) == (None, copia) for b in bloques)
        metadatos = base[DATASETS].find_one({"_id": copia})
        assert (metadatos["nombre"], metadatos["guardadoDe"]) == ("Conservado", rejilla)
        assert _caducidades(base, copia) == {None}
        assert _filas(base, copia) == _filas(base, rejilla)
        assert len(_filas(base, copia)) == 24
        assert None not in _caducidades(base, rejilla)

        pantalla.calcular("descriptivos", ["Puntaje"], ["mediana"])
        (otro,) = base[ANALYSES].find({"tipo": "analisis", "nombre": None})
        assert otro["expiraEn"] is not None
        assert UN_DIA - timedelta(seconds=5) <= otro["expiraEn"] - otro["creadoEn"] <= UN_DIA

        pantalla.editar_celda(1, 1, "63")
        assert _caducidades(base, copia) == {None}
        assert _filas(base, copia)[0] == [62, "Administración"]
        assert _conjunto_de_la_rejilla(pantalla) == rejilla


def test_borrar_el_ultimo_analisis_guardado_con_unos_datos_borra_su_copia(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """Decisión 16 y PR-5: dos análisis guardados con los mismos datos comparten su copia, que se
    conserva mientras quede uno y se borra, con sus bloques, al borrar el último. La rejilla no se
    toca.

    Hasta el E-28 no había copia: el conjunto de la rejilla volvía a caducar a las 24 horas, y lo
    fijaba esta prueba con el nombre «le devuelve la caducidad».
    """
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Primero")
    pantalla.calcular("descriptivos", ["Puntaje"], ["mediana"])
    _guardar(pantalla, "Segundo")
    guardados = _guardados(pantalla)
    assert set(guardados) == {"Primero", "Segundo"}
    rejilla = _conjunto_de_la_rejilla(pantalla)

    with _base_de_datos(mongo_uri, nombre_base) as base:
        (copia,) = base[DATASETS].find({"tipo": "conjunto", "guardadoDe": rejilla})
        de_la_copia = {"$or": [{"_id": copia["_id"]}, {"conjuntoId": copia["_id"]}]}
        for nombre, queda in (("Primero", True), ("Segundo", False)):
            respuesta = pantalla.cliente.post(
                "/fragmentos/cuenta/eliminar-analisis",
                data={"analisis": guardados[nombre], "confirmado": "true"},
                headers=HX,
            )
            assert respuesta.status_code == 200, respuesta.text
            if queda:
                assert _caducidades(base, copia["_id"]) == {None}, nombre
                assert len(_filas(base, copia["_id"])) == 24
            else:
                assert base[DATASETS].count_documents(de_la_copia) == 0
                assert base[ANALYSES].count_documents({"conjuntoId": copia["_id"]}) == 0
        assert len(_filas(base, rejilla)) == 24
        assert None not in _caducidades(base, rejilla)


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


# Hasta el E-28, «Eliminar» borraba el análisis guardado al instante, y lo fijaba la prueba «un
# análisis guardado se elimina». RNF-USA-03 exige confirmación explícita, como en la rejilla.


def _campos_de(nodo: Nodo) -> dict[str, str]:
    """Lo que envía un formulario: sus campos con nombre."""
    return {
        str(n.get("name")): str(n.get("value") or "")
        for n in nodo.buscar(lambda n: n.etiqueta == "input" and n.get("name") is not None)
    }


def _pedir_eliminar(pantalla: Pantalla, nombre: str) -> Nodo:
    """Pulsa «Eliminar» en el análisis guardado de «Mi cuenta» que tiene ese nombre."""
    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    (elemento,) = [
        e for e in _elementos_de(por_id(pagina, "cuenta-guardados")) if nombre in e.texto()
    ]
    (boton,) = elemento.buscar(
        lambda n: (
            n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/cuenta/eliminar-analisis"
        )
    )
    assert boton.get("hx-target") == "#cuenta-guardados"
    assert por_id(pagina, "cuenta-guardados")
    respuesta = pantalla.cliente.post(
        str(boton.get("hx-post")), data=json.loads(str(boton.get("hx-vals"))), headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    return analizar(respuesta.text)


def test_eliminar_un_analisis_guardado_pide_confirmacion_y_sin_ella_no_lo_borra(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RNF-USA-03: «Toda acción destructiva (…, borrar análisis) deberá poder deshacerse o
    requerir confirmación explícita.» El panel dice qué se pierde, como el de la rejilla."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Para borrar")

    respuesta = _pedir_eliminar(pantalla, "Para borrar")

    (panel,) = respuesta.buscar(
        lambda n: n.etiqueta == "section" and "panel" in str(n.get("class"))
    )
    texto = panel.texto()
    assert _t("cuenta_eliminar_analisis_titulo") in texto
    assert "Para borrar" in texto and "Puntaje" in texto
    # Es el único guardado con sus datos: el panel avisa de que la copia de los datos se borra.
    assert _t("cuenta_eliminar_analisis_conjunto") in texto
    (formulario,) = panel.buscar(lambda n: n.etiqueta == "form")
    assert formulario.get("hx-post") == "/fragmentos/cuenta/eliminar-analisis"
    assert _campos_de(formulario) == {
        "analisis": _guardados(pantalla)["Para borrar"],
        "confirmado": "true",
    }
    # Pedirlo no ha borrado nada.
    assert "Para borrar" in _guardados(pantalla)

    # Cancelar vuelve a la lista tal como estaba.
    (cancelar,) = panel.buscar(lambda n: n.etiqueta == "button" and n.get("hx-get") is not None)
    lista = pantalla.cliente.get(str(cancelar.get("hx-get")), headers=HX)
    assert lista.status_code == 200, lista.text
    devuelta = analizar(lista.text)
    assert devuelta.buscar(lambda n: n.etiqueta == "section") == []
    assert por_id(devuelta, "cuenta-guardados") and "Para borrar" in devuelta.texto()
    assert "Para borrar" in _guardados(pantalla)


def test_al_confirmar_se_elimina_el_analisis_guardado(pantalla: Pantalla, buzon: Correo) -> None:
    """RNF-USA-03: con la confirmación explícita, sí."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Para borrar")
    pantalla.calcular("descriptivos", ["Puntaje"], ["mediana"])
    _guardar(pantalla, "Se queda")

    lista = _pedir_eliminar(pantalla, "Para borrar")
    (panel,) = lista.buscar(lambda n: n.etiqueta == "section" and "panel" in str(n.get("class")))
    assert "Para borrar" in panel.texto() and "Se queda" not in panel.texto()
    # Queda otro guardado con los mismos datos: su copia se sigue conservando y no se avisa.
    assert _t("cuenta_eliminar_analisis_conjunto") not in panel.texto()
    (formulario,) = panel.buscar(lambda n: n.etiqueta == "form")
    respuesta = pantalla.cliente.post(
        str(formulario.get("hx-post")), data=_campos_de(formulario), headers=HX
    )

    assert respuesta.status_code == 200, respuesta.text
    assert _t("cuenta_analisis_eliminado") in respuesta.text
    assert set(_guardados(pantalla)) == {"Se queda"}


def test_confirmar_la_eliminacion_de_un_analisis_ajeno_no_borra_nada(
    pantalla: Pantalla, buzon: Correo
) -> None:
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Mío")
    identificador = _guardados(pantalla)["Mío"]

    pantalla.cliente.cookies.delete(ACCOUNT_COOKIE)
    pantalla.cliente.cookies.delete(SESSION_COOKIE)
    _entrar(pantalla, buzon, "otra@uazuay.edu.ec")
    for datos in ({"analisis": identificador}, {"analisis": identificador, "confirmado": "true"}):
        ajeno = pantalla.cliente.post(
            "/fragmentos/cuenta/eliminar-analisis", data=datos, headers=HX
        )
        assert ajeno.status_code == 404
        assert _t("cuenta_analisis_no_encontrado") in ajeno.text


# ─────────────────────────── borrar la cuenta (RF-SES-08) ───────────────────────────


def test_criterio_de_cierre_borrar_la_cuenta_no_deja_rastro_en_tres_acciones(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """RF-SES-08: tres acciones desde la pantalla principal, sin justificación. Desde WP-B, también con
    un conjunto de datos guardado con su nombre (RF-SES-05)."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Se va a ir"},
        headers=HX,
    )
    assert _guardar_datos(pantalla, "También se va").status_code == 200
    pantalla.editar_celda(1, 1, "99")
    assert _guardar_datos(pantalla, "Y este").status_code == 200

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
    # Desde el E-28, «Recalcular» lleva a la pantalla de trabajo, que enseña los dos en su lienzo.
    _, carga, devuelto = _abrir_desde_mi_cuenta(pantalla, "De otra versión", recalcular=True)
    assert carga.get("hx-post") == "/fragmentos/cuenta/recalcular"
    tarjetas = devuelto.buscar(
        lambda n: n.etiqueta == "article" and "tarjeta" in str(n.get("class") or "")
    )
    assert len(tarjetas) == 2
    assert _t("cuenta_recalculado_igual") in devuelto.texto()


def test_un_analisis_guardado_con_el_motor_0_1_0_avisa_y_su_recalculo_con_el_1_0_0_cambia(
    pantalla: Pantalla,
    buzon: Correo,
    mongo_uri: str,
    nombre_base: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RF-SES-07 y CU-11 5b con el cambio que subió el motor a la 1.0.0 (decisión 6 del E-28).

    La 0.1.0 tomaba el rango intercuartílico de la regla de Freedman-Diaconis siempre con el tipo
    7. Con los datos 0, 1, 2, 3 y 100 y el tipo 6, eso daba 3 clases, y la 1.0.0 da 2 (la cuenta
    está en ``tests/unit/test_frequency.py``). Se guarda la tabla calculada como la 0.1.0 y con esa
    versión, y «Mi cuenta» tiene que avisar del cambio, ofrecer recalcular y enseñar las dos. La
    1.1.0 conserva ese cambio: solo añade la asimetría, la curtosis y advertencias; y la 1.2.0
    también: solo añade las pruebas de normalidad y el gráfico Q-Q (ERS v1.8).
    """
    assert ENGINE_VERSION == "1.2.0"
    _entrar(pantalla, buzon)
    conjunto = pantalla.cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Con un atípico",
            "columnas": [{"nombre": "X"}],
            "filas": [[0], [1], [2], [3], [100]],
        },
    )
    assert conjunto.status_code == 201, conjunto.text
    pantalla.cambiar_convenio(reglaIntervalos="freedman_diaconis", tipoCuartil="6")
    cuantil = quantile_value
    with monkeypatch.context() as motor_0_1_0:
        motor_0_1_0.setattr(
            frecuencias,
            "quantile_value",
            lambda valores, p, _tipo: cuantil(valores, p, QuantileType.TYPE_7),
        )
        pantalla.calcular("frecuencias", ["X"])
    _guardar(pantalla, "Con el motor 0.1.0")
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        cliente[nombre_base][ANALYSES].update_one(
            {"tipo": "analisis", "nombre": "Con el motor 0.1.0"},
            {"$set": {"motorVersion": "0.1.0"}},
        )
    finally:
        cliente.close()

    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    assert _t("cuenta_otro_motor", guardado="0.1.0", vigente=ENGINE_VERSION) in pagina.texto()
    _, carga, devuelto = _abrir_desde_mi_cuenta(pantalla, "Con el motor 0.1.0", recalcular=True)
    assert carga.get("hx-post") == "/fragmentos/cuenta/recalcular"
    guardada, recalculada = devuelto.buscar(
        lambda n: n.etiqueta == "article" and "tarjeta" in str(n.get("class") or "")
    )

    def intervalos(tarjeta: Nodo) -> list[str]:
        (cuerpo,) = tarjeta.buscar(lambda n: n.etiqueta == "tbody")
        return [fila.buscar(lambda n: n.etiqueta == "th")[0].texto() for fila in cuerpo.buscar(lambda n: n.etiqueta == "tr")]  # fmt: skip

    assert intervalos(guardada) == ["[0, 35)", "[35, 70)", "[70, 105]"]
    assert intervalos(recalculada) == ["[0, 50)", "[50, 100]"]
    assert _t("cuenta_recalculado_distinto") in devuelto.texto()


# ─────────── «Abrir» y «Recalcular» desde «Mi cuenta» (RF-SES-05, RF-SES-07, E-28) ───────────
#
# Apuntaban a #tarjetas, que «Mi cuenta» no tiene, así que no hacían nada. El lienzo vive en la
# pantalla de trabajo: desde la cuenta se abre la pantalla, con el conjunto del análisis en la
# rejilla, y su lienzo lo carga con las mismas rutas que lo recuperan y lo recalculan.


def _destinos_que_faltan(pagina: Nodo) -> list[str]:
    """Los ``hx-target`` de una página que apuntan a un elemento que la página no tiene."""
    identificadores = {n.get("id") for n in pagina.elementos() if n.get("id")}
    return [
        destino
        for n in pagina.elementos()
        if (destino := str(n.get("hx-target") or "")).startswith("#")
        and destino[1:] not in identificadores
    ]


def _abrir_desde_mi_cuenta(
    pantalla: Pantalla, nombre: str, *, recalcular: bool = False
) -> tuple[Nodo, Nodo, Nodo]:
    """Pulsa «Abrir» o «Recalcular» en «Mi cuenta» y sigue hasta la pantalla de trabajo.

    Devuelve la pantalla, lo que carga su lienzo al pintarse y lo que responde esa carga.
    """
    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    assert _destinos_que_faltan(pagina) == []
    (elemento,) = [
        e for e in _elementos_de(por_id(pagina, "cuenta-guardados")) if nombre in e.texto()
    ]
    (formulario,) = elemento.buscar(
        lambda n: n.etiqueta == "form" and n.get("action") == "/cuenta/abrir"
    )
    assert formulario.get("method") == "post"
    datos = _campos_de(formulario)
    if recalcular:
        (boton,) = formulario.buscar(
            lambda n: n.etiqueta == "button" and n.get("name") == "recalcular"
        )
        datos["recalcular"] = str(boton.get("value"))
    respuesta = pantalla.cliente.post("/cuenta/abrir", data=datos, follow_redirects=False)
    assert respuesta.status_code == 303, respuesta.text

    pantalla_de_trabajo = analizar(pantalla.cliente.get(respuesta.headers["location"]).text)
    (carga,) = pantalla_de_trabajo.buscar(
        lambda n: (
            n.get("hx-trigger") == "load"
            and str(n.get("hx-post") or "").startswith("/fragmentos/cuenta/")
        )
    )
    assert (carga.get("hx-target"), carga.get("hx-swap")) == ("#tarjetas", "afterbegin")
    assert por_id(pantalla_de_trabajo, "tarjetas")
    lienzo = pantalla.cliente.post(
        str(carga.get("hx-post")), data=json.loads(str(carga.get("hx-vals"))), headers=HX
    )
    assert lienzo.status_code == 200, lienzo.text
    return pantalla_de_trabajo, carga, analizar(lienzo.text)


def test_abrir_desde_mi_cuenta_lleva_el_analisis_y_su_conjunto_a_la_pantalla(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-SES-05 y CU-11, pasos 3 y 4: «restaura el conjunto de datos, los convenios y los
    resultados tal como se guardaron», aunque después se haya trabajado con otro conjunto."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "varianza"])
    _guardar(pantalla, "Para abrir")
    conjunto = _conjunto_de_la_rejilla(pantalla)

    otro = pantalla.cliente.post(
        "/api/v1/datasets",
        json={"nombre": "Otro", "columnas": [{"nombre": "Nota"}], "filas": [[1], [2], [3]]},
    )
    assert otro.status_code == 201, otro.text
    assert _conjunto_de_la_rejilla(pantalla) == ObjectId(otro.json()["id"])

    pantalla_de_trabajo, carga, lienzo = _abrir_desde_mi_cuenta(pantalla, "Para abrir")

    # La rejilla vuelve a tener los datos del análisis. Desde el E-28 son una copia de trabajo de
    # los guardados, y no el conjunto de entonces, que la rejilla pudo cambiar o borrar después.
    abierto = por_id(pantalla_de_trabajo, "rejilla-estado").get("data-conjunto")
    assert abierto and abierto not in {str(conjunto), otro.json()["id"]}
    filas = valores_de_la_rejilla(pantalla_de_trabajo)
    assert [fila[:2] for fila in filas[:2]] == [["62", "Administración"], ["71", "Filosofía"]]
    assert carga.get("hx-post") == "/fragmentos/cuenta/abrir"
    (tarjeta,) = lienzo.buscar(
        lambda n: n.etiqueta == "article" and "tarjeta" in str(n.get("class") or "")
    )
    for valor in ("74.125", "175.418"):
        assert valor in tarjeta.texto(), valor
    assert _t("cuenta_recuperado", nombre="Para abrir") in lienzo.texto()


def test_abrir_desde_mi_cuenta_un_analisis_que_no_existe_o_sin_cuenta_lo_dice(
    pantalla: Pantalla, buzon: Correo
) -> None:
    sin_cuenta = pantalla.cliente.post(
        "/cuenta/abrir", data={"analisis": "6650a1b2c3d4e5f6a7b8ca01"}, follow_redirects=False
    )
    assert sin_cuenta.status_code == 403
    assert _t("cuenta_sin_sesion") in sin_cuenta.text

    _entrar(pantalla, buzon)
    for analisis in ("6650a1b2c3d4e5f6a7b8ca01", "no-es-un-identificador"):
        inexistente = pantalla.cliente.post(
            "/cuenta/abrir", data={"analisis": analisis}, follow_redirects=False
        )
        assert inexistente.status_code == 404, analisis
        assert _t("cuenta_analisis_no_encontrado") in inexistente.text


def test_la_pantalla_solo_carga_un_analisis_guardado_para_una_cuenta(pantalla: Pantalla) -> None:
    """Sin cuenta no hay nada guardado que cargar: la dirección no pinta ninguna carga."""
    for parametros in (
        {"analisis": "6650a1b2c3d4e5f6a7b8ca01"},
        {"analisis": "6650a1b2c3d4e5f6a7b8ca01", "recalcular": "true"},
    ):
        respuesta = pantalla.cliente.get("/", params=parametros)
        assert respuesta.status_code == 200
        cargas = analizar(respuesta.text).buscar(
            lambda n: (
                n.get("hx-trigger") == "load"
                and str(n.get("hx-post") or "").startswith("/fragmentos/cuenta/")
            )
        )
        assert cargas == []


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


# ─────────── lo guardado no depende de la rejilla (CU-11, pasos 2 y 4, E-28) ───────────
#
# Guardar conservaba el conjunto de la rejilla, el mismo que se sigue editando. Vaciar la rejilla,
# cargar otro ejemplo o importar otro archivo lo eliminaba con todos sus análisis, también los
# guardados; y editarlo cambiaba los datos con los que «Abrir» y «Recalcular» los restauraban.
# CU-11 pide almacenar el conjunto y restaurarlo «tal como se guardaron»: guardar conserva una
# copia de los datos del análisis, que la rejilla no toca.


def _vaciar(pantalla: Pantalla) -> None:
    """«Vaciar la rejilla», ya confirmado (RNF-USA-03)."""
    estado = _campos_de(por_id(pantalla.recargar(), "rejilla-estado"))
    respuesta = pantalla.cliente.post(
        "/fragmentos/rejilla/vaciar", data={**estado, "confirmado": "true"}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text


def _recalcular(pantalla: Pantalla, nombre: str) -> Any:
    """Lo que carga el lienzo tras «Recalcular» en «Mi cuenta»: el guardado y el recalculado."""
    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/recalcular", data={"analisis": _guardados(pantalla)[nombre]}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta


def test_vaciar_la_rejilla_o_cargar_otros_datos_no_borra_lo_guardado(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """CU-11: el análisis «queda disponible en el espacio privado del usuario»."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "varianza"])
    _guardar(pantalla, "Antes de vaciar")

    _vaciar(pantalla)
    assert not por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")
    assert "Antes de vaciar" in _guardados(pantalla)
    pantalla.cargar_ejemplo("michelson")
    assert "Antes de vaciar" in _guardados(pantalla)

    pantalla_de_trabajo, _, lienzo = _abrir_desde_mi_cuenta(pantalla, "Antes de vaciar")
    assert _t("cuenta_recuperado", nombre="Antes de vaciar") in lienzo.texto()
    for valor in ("74.125", "175.418"):
        assert valor in lienzo.texto(), valor
    assert valores_de_la_rejilla(pantalla_de_trabajo)[0][:2] == ["62", "Administración"]

    # Y lo abierto se puede sustituir sin perder lo guardado ni sus datos.
    pantalla.cargar_ejemplo("michelson")
    assert _t("cuenta_recalculado_igual") in _recalcular(pantalla, "Antes de vaciar").text


def test_editar_la_rejilla_no_cambia_los_datos_guardados(pantalla: Pantalla, buzon: Correo) -> None:
    """CU-11, pasos 4 y 5b: se restaura y se recalcula con los datos tal como se guardaron, aunque
    después se editen en la rejilla, antes o después de abrirlos."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Datos de entonces")
    pantalla.editar_celda(1, 1, "99")

    pantalla_de_trabajo, _, _ = _abrir_desde_mi_cuenta(pantalla, "Datos de entonces")
    assert valores_de_la_rejilla(pantalla_de_trabajo)[0][:2] == ["62", "Administración"]
    assert _t("cuenta_recalculado_igual") in _recalcular(pantalla, "Datos de entonces").text

    pantalla.editar_celda(1, 1, "10")
    assert _t("cuenta_recalculado_igual") in _recalcular(pantalla, "Datos de entonces").text


def test_no_se_guarda_un_resultado_cuyos_datos_ya_han_cambiado(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """CU-11, paso 2: se almacena el conjunto con el que se calculó el resultado.

    Si los datos han cambiado y el lienzo aún no ha recalculado la tarjeta, esos datos ya no
    existen: no se guarda un análisis con otros, y se dice qué hacer (RF-IUS-07).
    """
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    receta = pantalla.recetas()[0]
    pantalla.editar_celda(1, 1, "99")

    respuesta = pantalla.cliente.post(
        "/fragmentos/cuenta/guardar", data={"receta": receta, "nombre": "A destiempo"}, headers=HX
    )

    assert respuesta.status_code == 409, respuesta.text
    assert _t("cuenta_guardar_datos_cambiados") in respuesta.text
    assert _guardados(pantalla) == {}

    # Con la tarjeta recalculada sobre los datos de ahora, sí.
    pantalla.recalcular("datos")
    _guardar(pantalla, "Con los datos de ahora")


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


# ─────────── conjuntos de datos guardados con nombre propio (RF-SES-05, WP-B) ───────────
#
# RF-SES-05: «El usuario registrado deberá poder guardar conjuntos de datos y análisis con un nombre
# propio, listarlos, recuperarlos y eliminarlos.» Hasta WP-B, un conjunto solo se guardaba como copia
# de los datos de un análisis guardado (decisión 16 del E-28), con el nombre de este.

GUARDAR_DATOS = "/fragmentos/cuenta/guardar-conjunto"


def _formulario_guardar_datos(raiz: Nodo) -> Nodo:
    (formulario,) = raiz.buscar(
        lambda n: n.etiqueta == "form" and n.get("hx-post") == GUARDAR_DATOS
    )
    return formulario


def _guardar_datos(pantalla: Pantalla, nombre: str) -> Any:
    """Pulsa «Guardar datos» en la zona B con un nombre: el formulario envía también la versión que
    muestra la rejilla (``hx-include``)."""
    raiz = pantalla.recargar()
    formulario = _formulario_guardar_datos(raiz)
    assert formulario.get("hx-include") == "#rejilla-estado"
    datos = {
        **_campos_de(por_id(raiz, "rejilla-estado")),
        **_campos_de(formulario),
        "nombre": nombre,
    }
    return pantalla.cliente.post(GUARDAR_DATOS, data=datos, headers=HX)


def _conjuntos(pantalla: Pantalla) -> dict[str, Nodo]:
    """Los conjuntos de datos que lista «Mi cuenta», por su nombre."""
    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    return {
        elemento.buscar(lambda n: "cuenta__nombre" in str(n.get("class") or ""))[
            0
        ].texto(): elemento
        for elemento in _elementos_de(por_id(pagina, "cuenta-conjuntos"))
    }


def _boton(nodo: Nodo, ruta: str) -> Nodo:
    (boton,) = nodo.buscar(lambda n: n.etiqueta == "button" and n.get("hx-post") == ruta)
    return boton


def _pulsar(pantalla: Pantalla, boton: Nodo) -> Any:
    """Lo que envía HTMX al pulsar un botón con ``hx-post`` y ``hx-vals``."""
    return pantalla.cliente.post(
        str(boton.get("hx-post")), data=json.loads(str(boton.get("hx-vals"))), headers=HX
    )


def _pedir_eliminar_conjunto(pantalla: Pantalla, nombre: str) -> Nodo:
    """Pulsa «Eliminar» en el conjunto guardado de «Mi cuenta» que tiene ese nombre: el panel que pide
    confirmarlo (RNF-USA-03)."""
    boton = _boton(_conjuntos(pantalla)[nombre], "/fragmentos/cuenta/eliminar-conjunto")
    assert (boton.get("hx-target"), boton.get("hx-swap")) == ("#cuenta-conjuntos", "outerHTML")
    respuesta = _pulsar(pantalla, boton)
    assert respuesta.status_code == 200, respuesta.text
    return _panel_de(analizar(respuesta.text))


def _panel_de(lista: Nodo) -> Nodo:
    """El panel de confirmación que trae una lista de «Mi cuenta»."""
    (panel,) = lista.buscar(lambda n: n.etiqueta == "section" and "panel" in str(n.get("class")))
    return panel


def _confirmar(pantalla: Pantalla, panel: Nodo) -> Any:
    (formulario,) = panel.buscar(lambda n: n.etiqueta == "form")
    assert _campos_de(formulario)["confirmado"] == "true"
    return pantalla.cliente.post(
        str(formulario.get("hx-post")), data=_campos_de(formulario), headers=HX
    )


def _cita(nombre: str) -> str:
    return _t("cuenta_cita", nombre=nombre)


def test_con_cuenta_la_zona_de_datos_ofrece_guardar_los_datos_con_un_nombre(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-SES-05: «Guardar datos», en la zona B, solo con una cuenta: un nombre y un botón. Envía la
    versión que muestra la rejilla, y dice lo que pasa en su propia región de estado."""
    pantalla.cargar_ejemplo("anexo_b1")
    assert pantalla.recargar().buscar(lambda n: n.get("hx-post") == GUARDAR_DATOS) == []

    _entrar(pantalla, buzon)
    raiz = pantalla.recargar()
    formulario = _formulario_guardar_datos(por_id(raiz, "zona-datos"))
    assert formulario.get("hx-include") == "#rejilla-estado"
    (campo,) = formulario.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "nombre")
    assert nombre_accesible(raiz, campo) == _t("cuenta_guardar_conjunto_nombre")
    assert campo.get("maxlength") == "120"
    (boton,) = formulario.buscar(lambda n: n.etiqueta == "button")
    assert (boton.get("type"), boton.texto()) == ("submit", _t("cuenta_guardar_conjunto"))
    estado = por_id(raiz, str(formulario.get("hx-target")).removeprefix("#"))
    assert (estado.get("role"), formulario.get("hx-swap")) == ("status", "innerHTML")
    assert formulario.get("data-mensaje-pendientes") == _t("cuenta_guardar_conjunto_pendientes")


def test_criterio_de_cierre_un_conjunto_de_datos_se_guarda_se_lista_se_abre_y_se_elimina(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """RF-SES-05: con nombre propio, se lista, se recupera tal como se guardó y se elimina con
    confirmación explícita (RNF-USA-03). Lo guardado es una copia: la rejilla la edita sin tocarla."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    rejilla = _conjunto_de_la_rejilla(pantalla)

    guardado = _guardar_datos(pantalla, "Encuesta de septiembre")

    assert guardado.status_code == 200, guardado.text
    assert analizar(guardado.text).texto() == _t(
        "cuenta_conjunto_guardado", nombre="Encuesta de septiembre"
    )
    conjuntos = _conjuntos(pantalla)
    assert set(conjuntos) == {"Encuesta de septiembre"}
    detalle = conjuntos["Encuesta de septiembre"].texto()
    for parte in (_t("cuenta_conjunto_filas", n=24), _t("cuenta_conjunto_variables", n=2)):
        assert parte in detalle, parte

    # La rejilla se sigue editando, y lo guardado no cambia.
    pantalla.editar_celda(1, 1, "99")
    abrir = _boton(conjuntos["Encuesta de septiembre"], "/fragmentos/cuenta/abrir-conjunto")
    abierto = _pulsar(pantalla, abrir)
    assert abierto.status_code == 204, abierto.text
    assert abierto.headers["hx-redirect"] == "/"
    raiz = pantalla.recargar()
    identificador = por_id(raiz, "rejilla-estado").get("data-conjunto")
    assert identificador and identificador != str(rejilla)
    assert valores_de_la_rejilla(raiz)[0][:2] == ["62", "Administración"]

    # Eliminar pide confirmación, dice qué se pierde y, sin ella, no borra nada.
    panel = _pedir_eliminar_conjunto(pantalla, "Encuesta de septiembre")
    texto = panel.texto()
    assert _t("cuenta_eliminar_conjunto_titulo") in texto
    assert "Encuesta de septiembre" in texto and _t("cuenta_conjunto_filas", n=24) in texto
    assert "Encuesta de septiembre" in _conjuntos(pantalla)
    (cancelar,) = panel.buscar(lambda n: n.etiqueta == "button" and n.get("hx-get") is not None)
    lista = pantalla.cliente.get(str(cancelar.get("hx-get")), headers=HX)
    assert lista.status_code == 200, lista.text
    assert analizar(lista.text).buscar(lambda n: n.etiqueta == "section") == []
    assert "Encuesta de septiembre" in analizar(lista.text).texto()

    eliminado = _confirmar(pantalla, _pedir_eliminar_conjunto(pantalla, "Encuesta de septiembre"))

    assert eliminado.status_code == 200, eliminado.text
    assert _t("cuenta_conjunto_eliminado") in eliminado.text
    assert _conjuntos(pantalla) == {}
    with _base_de_datos(mongo_uri, nombre_base) as base:
        assert base[DATASETS].count_documents({"guardadoEn": {"$ne": None}}) == 0
        assert base[DATASETS].count_documents({"expiraEn": None}) == 0
        trabajo = {str(d["_id"]) for d in base[DATASETS].find({"tipo": "conjunto"})}
        assert trabajo == {str(rejilla), identificador}


def test_guardar_datos_dice_por_que_no_los_guarda(pantalla: Pantalla, buzon: Correo) -> None:
    """RF-IUS-07: sin cuenta, sin nombre, con la rejilla vacía o con unos datos que otra pestaña ya ha
    cambiado, no se guarda nada, y se dice por qué y qué hacer."""
    pantalla.cargar_ejemplo("anexo_b1")
    estado = _campos_de(por_id(pantalla.recargar(), "rejilla-estado"))
    sin_cuenta = pantalla.cliente.post(
        GUARDAR_DATOS, data={**estado, "nombre": "Sin cuenta"}, headers=HX
    )
    assert sin_cuenta.status_code == 403
    assert _t("cuenta_guardar_conjunto_sin_cuenta") in sin_cuenta.text

    _entrar(pantalla, buzon)
    sin_nombre = _guardar_datos(pantalla, "   ")
    assert sin_nombre.status_code == 422
    assert _t("cuenta_guardar_conjunto_sin_nombre") in sin_nombre.text

    viejo = _campos_de(por_id(pantalla.recargar(), "rejilla-estado"))
    pantalla.editar_celda(1, 1, "99")
    a_destiempo = pantalla.cliente.post(
        GUARDAR_DATOS, data={**viejo, "nombre": "A destiempo"}, headers=HX
    )
    assert a_destiempo.status_code == 409
    assert _t("cuenta_guardar_conjunto_cambiados") in a_destiempo.text

    _vaciar(pantalla)
    vacia = _guardar_datos(pantalla, "Nada")
    assert vacia.status_code == 422
    assert _t("cuenta_guardar_conjunto_vacio") in vacia.text
    assert _conjuntos(pantalla) == {}


def test_unos_mismos_datos_se_guardan_una_vez_y_se_dice_con_que_nombre(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """PR-5: guardar otra vez la misma versión de los datos no crea otro conjunto: se dice con qué
    nombre están guardados. Con los datos editados, sí es otro."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    assert _guardar_datos(pantalla, "Primero").status_code == 200

    otra_vez = _guardar_datos(pantalla, "Segundo")

    assert otra_vez.status_code == 200, otra_vez.text
    assert _t("cuenta_conjunto_ya_guardado", nombre="Primero") in otra_vez.text
    assert set(_conjuntos(pantalla)) == {"Primero"}
    igual = _guardar_datos(pantalla, "Primero")
    assert _t("cuenta_conjunto_guardado", nombre="Primero") in igual.text

    pantalla.editar_celda(1, 1, "99")
    assert _guardar_datos(pantalla, "Editado").status_code == 200
    assert set(_conjuntos(pantalla)) == {"Primero", "Editado"}


def test_eliminar_un_conjunto_que_usa_un_analisis_guardado_no_impide_abrir_el_analisis(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """WP-B: el análisis guardado sigue abriéndose con sus datos y recalculándose (CU-11). El conjunto
    deja de estar guardado, pero sus datos se conservan con el análisis, y el panel lo dice antes de
    confirmar. Al eliminar el análisis, la copia sobra y se borra (decisión 16 del E-28)."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    assert _guardar_datos(pantalla, "Encuesta").status_code == 200
    pantalla.calcular("descriptivos", ["Puntaje"], ["media", "varianza"])
    _guardar(pantalla, "Media y varianza")

    panel = _pedir_eliminar_conjunto(pantalla, "Encuesta")
    assert _t("cuenta_eliminar_conjunto_un_analisis", analisis=_cita("Media y varianza")) in (
        panel.texto()
    )
    retirado = _confirmar(pantalla, panel)

    assert retirado.status_code == 200, retirado.text
    assert _t("cuenta_conjunto_retirado") in retirado.text
    assert _conjuntos(pantalla) == {}
    pantalla_de_trabajo, _, lienzo = _abrir_desde_mi_cuenta(pantalla, "Media y varianza")
    assert valores_de_la_rejilla(pantalla_de_trabajo)[0][:2] == ["62", "Administración"]
    for valor in ("74.125", "175.418"):
        assert valor in lienzo.texto(), valor
    assert _t("cuenta_recalculado_igual") in _recalcular(pantalla, "Media y varianza").text

    with _base_de_datos(mongo_uri, nombre_base) as base:
        analisis = base[ANALYSES].find_one({"tipo": "analisis", "nombre": "Media y varianza"})
        assert analisis is not None
        copia = {"$or": [{"_id": analisis["conjuntoId"]}, {"conjuntoId": analisis["conjuntoId"]}]}
        assert base[DATASETS].count_documents(copia) > 0
        panel_analisis = _panel_de(_pedir_eliminar(pantalla, "Media y varianza"))
        assert _t("cuenta_eliminar_analisis_conjunto") in panel_analisis.texto()
        assert _confirmar(pantalla, panel_analisis).status_code == 200
        assert base[DATASETS].count_documents(copia) == 0


def test_eliminar_el_ultimo_analisis_de_unos_datos_guardados_como_conjunto_no_los_borra(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """WP-B: la copia de unos datos se conserva mientras la use algo guardado; el conjunto guardado con
    su nombre también la usa. El panel del análisis no avisa de que se borran sus datos."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Media")
    assert _guardar_datos(pantalla, "Encuesta").status_code == 200

    panel = _panel_de(_pedir_eliminar(pantalla, "Media"))
    assert _t("cuenta_eliminar_analisis_conjunto") not in panel.texto()
    assert _confirmar(pantalla, panel).status_code == 200

    assert _guardados(pantalla) == {}
    abierto = _pulsar(
        pantalla, _boton(_conjuntos(pantalla)["Encuesta"], "/fragmentos/cuenta/abrir-conjunto")
    )
    assert abierto.status_code == 204, abierto.text
    assert valores_de_la_rejilla(pantalla.recargar())[0][:2] == ["62", "Administración"]


def test_los_conjuntos_guardados_de_una_cuenta_no_los_lista_abre_ni_elimina_otra(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-SES-10: privados de su propietario. Para otra cuenta no existen, y sin cuenta no hay nada."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    assert _guardar_datos(pantalla, "Privado").status_code == 200
    identificador = _identificador(_conjuntos(pantalla)["Privado"])

    pantalla.cliente.cookies.delete(ACCOUNT_COOKIE)
    pantalla.cliente.cookies.delete(SESSION_COOKIE)
    ajenas = [
        ("/fragmentos/cuenta/abrir-conjunto", {"conjunto": identificador}),
        ("/fragmentos/cuenta/eliminar-conjunto", {"conjunto": identificador}),
        ("/fragmentos/cuenta/eliminar-conjunto", {"conjunto": identificador, "confirmado": "true"}),
    ]
    for ruta, datos in ajenas:
        sin_cuenta = pantalla.cliente.post(ruta, data=datos, headers=HX)
        assert sin_cuenta.status_code == 403, ruta
        assert _t("cuenta_sin_sesion") in sin_cuenta.text

    _entrar(pantalla, buzon, "otra@uazuay.edu.ec")
    assert _conjuntos(pantalla) == {}
    for ruta, datos in [*ajenas, ("/fragmentos/cuenta/abrir-conjunto", {"conjunto": "no-es-uno"})]:
        ajeno = pantalla.cliente.post(ruta, data=datos, headers=HX)
        assert ajeno.status_code == 404, ruta
        assert _t("cuenta_conjunto_no_encontrado") in ajeno.text


def test_la_descarga_trae_los_conjuntos_guardados_con_su_nombre_y_cuando_se_guardaron(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RNF-PRI-04: todo lo que se conserva, también lo guardado por sí mismo, y dice qué es."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    assert _guardar_datos(pantalla, "Encuesta").status_code == 200

    datos = pantalla.cliente.get("/cuenta/datos").json()

    conjuntos = {conjunto["nombre"]: conjunto for conjunto in datos["conjuntos"]}
    guardado = conjuntos.pop("Encuesta")
    assert guardado["guardadoEn"] and guardado["expiraEn"] is None
    assert guardado["filas"][0] == [62, "Administración"] and len(guardado["filas"]) == 24
    (rejilla,) = conjuntos.values()
    assert rejilla["guardadoEn"] is None and rejilla["expiraEn"] is not None


def _indicador(raiz: Nodo, control: Nodo, texto: str) -> None:
    """El indicador de progreso de un control de HTMX (RF-IUS-05): el que dice ``hx-indicator``."""
    selector = str(control.get("hx-indicator") or "")
    assert selector.startswith("#"), control.atributos
    indicador = por_id(raiz, selector.removeprefix("#"))
    assert "progreso" in str(indicador.get("class") or "").split()
    assert indicador.texto() == texto


def test_las_acciones_de_la_cuenta_que_pueden_tardar_tienen_su_indicador_de_progreso(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RF-IUS-05: «Toda operación que supere un segundo de duración deberá presentar un indicador de
    progreso». Guardar un análisis, guardar, abrir y eliminar un conjunto, eliminar un análisis y borrar
    la cuenta: cada una con su indicador, que HTMX activa mientras dura la petición y que solo se ve
    pasado un segundo (``tests/unit/test_estilos.py``)."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    (tarjeta,) = pantalla.tarjetas
    (guardar_analisis,) = tarjeta.buscar(
        lambda n: n.etiqueta == "form" and n.get("hx-post") == "/fragmentos/cuenta/guardar"
    )
    _indicador(tarjeta, guardar_analisis, _t("cuenta_guardando"))
    raiz = pantalla.recargar()
    _indicador(raiz, _formulario_guardar_datos(raiz), _t("cuenta_guardando"))

    _guardar(pantalla, "Media")
    assert _guardar_datos(pantalla, "Encuesta").status_code == 200
    pagina = analizar(pantalla.cliente.get("/cuenta").text)
    (conjunto,) = _elementos_de(por_id(pagina, "cuenta-conjuntos"))
    _indicador(pagina, _boton(conjunto, "/fragmentos/cuenta/abrir-conjunto"), _t("cuenta_abriendo"))
    paneles = (
        _pedir_eliminar_conjunto(pantalla, "Encuesta"),
        _panel_de(_pedir_eliminar(pantalla, "Media")),
    )
    for panel in paneles:
        (confirmar,) = panel.buscar(lambda n: n.etiqueta == "form")
        _indicador(panel, confirmar, _t("cuenta_eliminando"))

    borrar = analizar(pantalla.cliente.post("/fragmentos/cuenta/borrar", headers=HX).text)
    (confirmar_borrado,) = borrar.buscar(
        lambda n: n.etiqueta == "button" and "confirmado" in str(n.get("hx-vals") or "")
    )
    _indicador(borrar, confirmar_borrado, _t("cuenta_eliminando"))


def test_guardar_datos_no_sale_mientras_la_rejilla_tiene_cambios_sin_guardar() -> None:
    """RF-SES-05: se guarda lo que muestra la rejilla. Tras un fallo de red, lo escrito espera en la cola
    de la rejilla (RNF-FIA-05) y el servidor aún tiene la versión anterior: guardar entonces guardaría
    otra cosa que la que se ve. El script de la cuenta no envía «Guardar datos» mientras alguna celda o
    nombre de la rejilla difiera de lo que pintó el servidor, y lo dice con el aviso que declara la
    página. El cliente de pruebas no ejecuta scripts; la demostración en el navegador lo recorre."""
    raiz = Path(__file__).resolve().parents[2]
    guion = (raiz / "app" / "static" / "js" / "cuenta.js").read_text(encoding="utf-8")
    for pieza in (
        GUARDAR_DATOS,
        "htmx:beforeRequest",
        "#rejilla input[data-x]",
        "defaultValue",
        "preventDefault",
        "mensajePendientes",
    ):
        assert pieza in guion, pieza


def test_pedir_el_enlace_dos_veces_invalida_el_anterior(
    pantalla: Pantalla, buzon: Correo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Entrar otra vez es pedir otro enlace: el anterior deja de valer.

    Pasado el minuto que separa dos enlaces a la misma dirección (E-27).
    """
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    primero = buzon.ultimo_enlace
    _pasa_el_tiempo(monkeypatch, minutos=2)
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    segundo = buzon.ultimo_enlace
    assert primero != segundo

    viejo = _usar_enlace(pantalla.cliente, primero)
    assert _t("cuenta_enlace_no_valido") in viejo.text
    nuevo = _usar_enlace(pantalla.cliente, segundo)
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
    # Guardar un análisis conserva una copia de sus datos con su nombre (CU-11, E-28); la rejilla
    # sigue siendo otro conjunto, que caduca.
    conjuntos = {conjunto["nombre"]: conjunto for conjunto in datos["conjuntos"]}
    assert len(conjuntos) == 2
    copia = conjuntos.pop("Mi primer análisis")
    assert copia["expiraEn"] is None
    assert [columna["nombre"] for columna in copia["columnas"]] == ["Puntaje", "Facultad"]
    assert copia["filas"][0] == [62, "Administración"]
    assert len(copia["filas"]) == 24
    (rejilla,) = conjuntos.values()
    assert rejilla["expiraEn"] is not None and rejilla["filas"] == copia["filas"]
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


def test_la_descarga_trae_tambien_lo_que_no_se_ha_guardado(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """RNF-PRI-04 y decisión 16 (E-28): todo lo que se conserva en ese momento, guardado o no.

    Cada «Calcular» registra un análisis que se conserva hasta que caduca: la descarga solo traía
    los guardados con nombre.
    """
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    _guardar(pantalla, "Guardado")
    pantalla.calcular("descriptivos", ["Puntaje"], ["mediana"])

    datos = pantalla.cliente.get("/cuenta/datos").json()
    # La rejilla, que caduca, y la copia de los datos del análisis guardado, que no (E-28).
    caducidades = sorted(conjunto["expiraEn"] is None for conjunto in datos["conjuntos"])
    assert caducidades == [False, True]
    assert all(len(conjunto["filas"]) == 24 for conjunto in datos["conjuntos"])
    analisis = {a["nombre"]: a for a in datos["analisis"]}
    assert set(analisis) == {"Guardado", None}
    assert analisis["Guardado"]["expiraEn"] is None
    assert "74.125" in str(analisis["Guardado"]["resultados"])
    assert analisis[None]["expiraEn"] is not None
    assert analisis[None]["medidas"] == ["mediana"]
    assert "73.5" in str(analisis[None]["resultados"])


def test_una_sesion_anonima_con_datos_se_lleva_sus_conjuntos_y_sus_analisis(
    pantalla: Pantalla,
) -> None:
    """RNF-PRI-04: una sesión anónima es tan titular de sus datos como una cuenta."""
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])

    descarga = pantalla.cliente.get("/cuenta/datos")
    assert descarga.status_code == 200, descarga.text
    assert "attachment" in descarga.headers["content-disposition"]
    datos = descarga.json()
    assert datos["cuenta"] is None
    (conjunto,) = datos["conjuntos"]
    assert conjunto["filas"][0] == [62, "Administración"] and len(conjunto["filas"]) == 24
    assert conjunto["expiraEn"] is not None
    (analisis,) = datos["analisis"]
    assert (analisis["nombre"], analisis["variables"]) == (None, ["Puntaje"])
    assert analisis["expiraEn"] is not None
    assert "74.125" in str(analisis["resultados"])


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
    victima = _usar_enlace(pantalla.cliente, enlace)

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
    propio = _usar_enlace(pantalla.cliente, enlace)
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


# ───────────── salir cierra la sesión en el servidor (E-27, ASVS 4.0 V3.3.1) ─────────────


def test_salir_invalida_la_sesion_tambien_en_una_copia_de_la_cookie(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """Salir no solo borra la cookie de este navegador: la invalida en el servidor.

    Quien se hubiera llevado una copia antes —un ordenador compartido, una extensión— no puede
    seguir entrando con ella cuando su dueño sale.
    """
    _entrar(pantalla, buzon)
    copia = pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    assert copia and CORREO in _cuenta(pantalla).texto()

    salida = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)
    assert salida.status_code == 200

    pantalla.cliente.cookies.set(ACCOUNT_COOKIE, copia)
    assert CORREO not in _cuenta(pantalla).texto()
    respuesta = pantalla.cliente.get("/cuenta/datos")
    assert respuesta.json()["cuenta"] is None
    # Y la respuesta borra la cookie revocada del navegador que la presentó, con los mismos
    # atributos con que se puso: si no, el navegador no la reconocería como la misma.
    (borrado,) = [
        c for c in respuesta.headers.get_list("set-cookie") if c.startswith(f"{ACCOUNT_COOKIE}=;")
    ]
    atributos = {parte.strip().lower() for parte in borrado.split(";")[1:]}
    assert {"max-age=0", "path=/", "secure", "httponly", "samesite=lax"} <= atributos


def test_tras_salir_se_puede_volver_a_entrar(
    pantalla: Pantalla, buzon: Correo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _entrar(pantalla, buzon)
    pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)
    _pasa_el_tiempo(monkeypatch, minutos=2)
    _entrar(pantalla, buzon)
    assert CORREO in _cuenta(pantalla).texto()


def test_borrar_la_cuenta_invalida_su_cookie(pantalla: Pantalla, buzon: Correo) -> None:
    _entrar(pantalla, buzon)
    copia = pantalla.cliente.cookies.get(ACCOUNT_COOKIE)
    assert copia is not None
    borrado = pantalla.cliente.post(
        "/fragmentos/cuenta/borrar", data={"confirmado": "true"}, headers=HX
    )
    assert borrado.status_code == 200, borrado.text
    pantalla.cliente.cookies.set(ACCOUNT_COOKIE, copia)
    assert pantalla.cliente.get("/cuenta/datos").json()["cuenta"] is None


# ───────────── un enlace por minuto para cada dirección (E-27, ASVS 4.0 V2.2.1) ─────────────


def _pasa_el_tiempo(monkeypatch: pytest.MonkeyPatch, *, minutos: int) -> None:
    """Adelanta el reloj de las rutas de cuenta, como si hubieran pasado unos minutos."""
    monkeypatch.setattr("app.pages.accounts.now", lambda: reloj_real() + timedelta(minutes=minutos))


def test_no_se_puede_pedir_otro_enlace_para_la_misma_direccion_antes_de_un_minuto(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """Nadie puede llenar de enlaces el buzón de otra persona ni anularle el que acaba de pedir.

    El límite por dirección de origen no basta: desde muchas direcciones, o despacio, se podía
    pedir un enlace tras otro para la misma dirección de correo.
    """
    primera = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX
    )
    assert primera.status_code == 200
    enlace = buzon.ultimo_enlace

    segunda = pantalla.cliente.post(
        "/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX
    )
    assert segunda.status_code == 429
    assert _t("cuenta_enlace_reciente", segundos=LINK_RESEND_SECONDS) in segunda.text
    assert len(buzon.enviados) == 1

    # El enlace que ya se envió sigue valiendo.
    assert _usar_enlace(pantalla.cliente, enlace).status_code == 200
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_el_limite_de_enlaces_es_por_direccion(pantalla: Pantalla, buzon: Correo) -> None:
    for correo in (CORREO, "docente@uazuay.edu.ec"):
        respuesta = pantalla.cliente.post(
            "/fragmentos/cuenta/entrar", data={"correo": correo}, headers=HX
        )
        assert respuesta.status_code == 200, correo
    assert len(buzon.enviados) == 2


def test_los_avisos_del_panel_de_cuenta_se_pintan_aunque_lleguen_con_error() -> None:
    """HTMX no pinta por defecto una respuesta 4xx o 5xx: el aviso de un correo que no es
    institucional (422), el del enlace reciente (429) o el de la base caída (503) no llegaban a
    verse. El panel de la cuenta los recibe como lo que son, avisos.

    Desde el E-28, también los de una sesión que ya no existe (403), un análisis que no está (404)
    y unos datos que han cambiado antes de guardar (409): tampoco se veían."""
    raiz = Path(__file__).resolve().parents[2]
    guion = (raiz / "app" / "static" / "js" / "cuenta.js").read_text(encoding="utf-8")
    assert "/fragmentos/cuenta/" in guion
    (lista,) = re.findall(r"AVISOS = \[([^\]]*)\]", guion)
    assert sorted(int(estado) for estado in lista.split(",")) == [403, 404, 409, 422, 429, 503]
    base = (raiz / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    assert 'src="/static/js/cuenta.js"' in base
