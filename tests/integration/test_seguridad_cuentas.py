"""Cuentas institucionales frente a ASVS 4.0.3 nivel 1, sobre MongoDB (E-28, RNF-SEG-01).

Lo que la revisión de conformidad del E-28 encontró abierto en las cuentas, y lo que salió al
recorrer los controles de nivel 1 uno por uno (``informes/asvs-nivel-1.md``):

- **V3.3.1.** Salir borraba la cookie sin ``Secure``, y el navegador no borra así una cookie
  ``__Host-``: la sesión se cerraba en el servidor, pero la cookie seguía en el navegador. Y si
  la base no respondía, salir decía que había salido sin haber cerrado nada.
- **V8.2.3.** Salir solo repintaba el panel de la cuenta: la rejilla y el lienzo de la cuenta
  seguían a la vista de quien se sentara después. Borrar la cuenta dejaba a la vista su correo y
  sus análisis guardados.
- **V4.2.2 y V13.2.3.** Otra web de la Universidad podía borrarle la cuenta a quien la visitara.
- **V2.7.2.** El enlace de acceso valía 30 minutos; un código fuera de banda vale 10.
- **V8.3.3.** Quien pedía el enlace no leía, al darlo, qué se guarda de su correo.
- **V14.4.2.** Las exportaciones de la interfaz conservan su propio nombre de archivo.

Escritas antes que la implementación.
"""

from __future__ import annotations

from typing import Any

import pytest
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure
from test_rutas_cuenta import CORREO, Correo, _cuenta, _entrar, _pasa_el_tiempo, _usar_enlace
from test_rutas_cuenta import buzon as buzon
from test_rutas_cuenta import navegador_con_correo as navegador_con_correo
from test_rutas_cuenta import pantalla as pantalla
from test_rutas_lienzo import HX, Pantalla

from app.repositories.collections import USERS
from app.resources import text
from app.sessions import ACCOUNT_COOKIE
from arbol_html import analizar, por_id

pytestmark = pytest.mark.integration


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _atributos(cabecera: str) -> dict[str, str]:
    """Los atributos de una cabecera ``Set-Cookie`` tal como llega, en minúsculas y sin la fecha."""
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


def _entrar_viendo_la_cookie(pantalla: Pantalla, buzon: Correo) -> dict[str, str]:
    """Entra como ``_entrar`` y devuelve los atributos con que se puso la cookie de la cuenta."""
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    visita = _usar_enlace(pantalla.cliente, buzon.ultimo_enlace, follow_redirects=False)
    assert visita.status_code == 303, visita.text
    atributos = _atributos(_set_cookie(visita, ACCOUNT_COOKIE))
    pantalla.cliente.get("/")
    return atributos


# ─────────────────────────────── salir (V3.3.1, V8.2.3) ───────────────────────────────


def test_salir_borra_la_cookie_con_los_mismos_atributos_con_que_se_puso(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """Sobre la cabecera tal como llega: el almacén de cookies del cliente de pruebas no aplica
    los prefijos, y daría por borrada una cookie que el navegador conservaría."""
    puesta = _entrar_viendo_la_cookie(pantalla, buzon)

    salida = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)

    assert salida.status_code == 200, salida.text
    borrado = _atributos(_set_cookie(salida, ACCOUNT_COOKIE))
    assert borrado.pop("max-age") == "0"
    assert borrado == {clave: valor for clave, valor in puesta.items() if clave != "max-age"}
    assert {"secure", "httponly"} <= set(borrado) and borrado["path"] == "/"


def test_salir_vuelve_a_cargar_la_pantalla_entera_como_anonima(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """V8.2.3: lo de la cuenta no se queda en la pantalla de quien se siente después."""
    _entrar(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    assert por_id(pantalla.recargar(), "rejilla-estado").get("data-conjunto")

    salida = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)

    assert salida.status_code == 200, salida.text
    assert salida.headers["hx-redirect"] == "/"
    # Lo que carga la pantalla al volver: la sesión anónima, sin los datos de la cuenta.
    raiz = pantalla.recargar()
    assert not por_id(raiz, "rejilla-estado").get("data-conjunto")
    assert _t("sesion_anonima") in _cuenta(pantalla).texto()
    assert CORREO not in raiz.texto()


def test_salir_sin_poder_cerrar_la_sesion_en_el_servidor_no_finge_que_se_ha_salido(
    pantalla: Pantalla, buzon: Correo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si MongoDB deja de responder al subir la generación, la sesión sigue abierta en el
    servidor: se dice, la cookie no se borra y la pantalla no se recarga, para volver a pulsar."""
    _entrar(pantalla, buzon)
    galleta = pantalla.cliente.cookies.get(ACCOUNT_COOKIE)

    async def sin_base(*_: object, **__: object) -> None:
        raise ConnectionFailure("mongo no responde")

    with monkeypatch.context() as parche:
        parche.setattr("app.pages.accounts.revoke_sessions", sin_base)
        salida = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)

    assert salida.status_code == 503, salida.text
    assert _t("cuenta_salida_fallida") in salida.text
    assert "hx-redirect" not in salida.headers
    assert not [c for c in salida.headers.get_list("set-cookie") if c.startswith(ACCOUNT_COOKIE)]
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE) == galleta
    assert analizar(salida.text).buscar(lambda n: n.get("hx-post") == "/fragmentos/cuenta/salir")

    # Cuando la base vuelve, salir funciona.
    otra = pantalla.cliente.post("/fragmentos/cuenta/salir", headers=HX)
    assert otra.status_code == 200 and otra.headers["hx-redirect"] == "/"


def test_borrar_la_cuenta_retira_de_la_pantalla_todo_lo_de_la_cuenta(
    pantalla: Pantalla, buzon: Correo
) -> None:
    """V8.2.3 también al borrar: la página «Mi cuenta» enseñaba el correo y los análisis
    guardados de una cuenta que ya no existe. La respuesta sustituye la página entera."""
    puesta = _entrar_viendo_la_cookie(pantalla, buzon)
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.calcular("descriptivos", ["Puntaje"], ["media"])
    pantalla.cliente.post(
        "/fragmentos/cuenta/guardar",
        data={"receta": pantalla.recetas()[0], "nombre": "Análisis que se va"},
        headers=HX,
    )
    assert "Análisis que se va" in pantalla.cliente.get("/cuenta").text

    final = pantalla.cliente.post(
        "/fragmentos/cuenta/borrar", data={"confirmado": "true"}, headers=HX
    )

    assert final.status_code == 200, final.text
    assert final.headers["hx-retarget"] == "body"
    assert final.headers["hx-reswap"] == "innerHTML"
    raiz = analizar(final.text)
    assert _t("cuenta_borrada") in raiz.texto()
    assert raiz.buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/")
    assert CORREO not in final.text and "Análisis que se va" not in final.text
    borrado = _atributos(_set_cookie(final, ACCOUNT_COOKIE))
    assert borrado.pop("max-age") == "0"
    assert borrado == {clave: valor for clave, valor in puesta.items() if clave != "max-age"}


# ─────────────────────── falsificación de peticiones (V4.2.2) ───────────────────────


def test_otra_web_de_la_universidad_no_puede_borrar_la_cuenta(
    pantalla: Pantalla, buzon: Correo, mongo_uri: str, nombre_base: str
) -> None:
    """El caso que anotó la revisión: ``SameSite=Lax`` deja pasar las cookies desde otro
    subdominio de uazuay.edu.ec, que es el mismo sitio."""
    _entrar(pantalla, buzon)
    ataque = pantalla.cliente.post(
        "/fragmentos/cuenta/borrar",
        data={"confirmado": "true"},
        headers={**HX, "Sec-Fetch-Site": "same-site", "Origin": "https://blogs.uazuay.edu.ec"},
    )
    assert ataque.status_code == 403
    assert ataque.json()["codigo"] == "origen_no_permitido"
    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        assert cliente[nombre_base][USERS].count_documents({"correo": CORREO}) == 1
    finally:
        cliente.close()
    assert CORREO in _cuenta(pantalla).texto()


# ─────────────────────── el enlace de acceso (V2.7.2, V8.3.3) ───────────────────────


def test_el_enlace_de_acceso_caduca_a_los_diez_minutos(
    pantalla: Pantalla, buzon: Correo, monkeypatch: pytest.MonkeyPatch
) -> None:
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    assert "10 minutos" in buzon.enviados[-1]["cuerpo"]
    _pasa_el_tiempo(monkeypatch, minutos=11)
    tarde = _usar_enlace(pantalla.cliente, buzon.ultimo_enlace)
    assert _t("cuenta_enlace_no_valido") in tarde.text
    assert not pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_el_enlace_de_acceso_vale_antes_de_los_diez_minutos(
    pantalla: Pantalla, buzon: Correo, monkeypatch: pytest.MonkeyPatch
) -> None:
    pantalla.cliente.post("/fragmentos/cuenta/entrar", data={"correo": CORREO}, headers=HX)
    _pasa_el_tiempo(monkeypatch, minutos=9)
    a_tiempo = _usar_enlace(pantalla.cliente, buzon.ultimo_enlace)
    assert a_tiempo.status_code == 200
    assert pantalla.cliente.cookies.get(ACCOUNT_COOKIE)


def test_quien_pide_el_enlace_lee_antes_que_se_guarda_de_su_correo(pantalla: Pantalla) -> None:
    """V8.3.3: lenguaje claro sobre lo que se guarda y acceso al aviso, en el mismo formulario
    con el que la persona da su correo. Pedir el enlace es el consentimiento."""
    raiz = pantalla.recargar()
    (formulario,) = por_id(raiz, "cuenta").buscar(
        lambda n: n.etiqueta == "form" and n.get("hx-post") == "/fragmentos/cuenta/entrar"
    )
    assert _t("cuenta_entrar_privacidad") in formulario.texto()
    assert formulario.buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/privacidad")


# ─────────────────────── la interfaz de programación (V14.4.2) ───────────────────────


def test_una_exportacion_de_la_interfaz_conserva_su_nombre_de_archivo(pantalla: Pantalla) -> None:
    """Toda respuesta JSON de /api/ se descarga como ``api.json``, salvo las que ya dicen el
    suyo: un documento exportado se llama como su identificador (RF-OUT-04)."""
    muestra = {
        "calculo": "tamano_muestra",
        "parametro": "proporcion",
        "nivelConfianza": 0.95,
        "margenError": 0.05,
        "proporcion": 0.5,
    }
    respuesta = pantalla.cliente.post(
        "/api/v1/exports/pdf", json={"elementos": [{"tipo": "muestra", "muestra": muestra}]}
    )
    assert respuesta.status_code == 200, respuesta.text
    disposicion = respuesta.headers["content-disposition"]
    assert disposicion.startswith("attachment; ") and disposicion.endswith('.pdf"')
    assert "api.json" not in disposicion
