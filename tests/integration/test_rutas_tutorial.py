"""Recorrido guiado y glosario sobre MongoDB: la prueba de interfaz del E-24.

RF-TUT-01 a RF-TUT-06 y Tabla 20. Cada prueba es un navegador que abre la pantalla como lo hace
HTMX y sigue el recorrido paso a paso, o consulta el glosario.

El criterio de cierre está aquí: el recorrido se puede seguir de principio a fin y el glosario
contiene los términos del Anexo D. Que el administrador pueda editarlos se comprueba en
``tests/integration/test_rutas_admin.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_rutas_lienzo import HX, Pantalla
from test_rutas_lienzo import navegador as navegador

from app.resources import text
from app.resources.anexo_d import GLOSSARY
from app.resources.recorrido import TOUR
from app.services.tutorial import RECORRIDO_COOKIE
from arbol_html import Nodo, analizar, por_id

pytestmark = pytest.mark.integration


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _panel(raiz: Nodo) -> Nodo | None:
    paneles = raiz.buscar(lambda n: n.get("id") == "recorrido")
    return paneles[0] if paneles else None


def _boton(nodo: Nodo, ruta: str) -> Nodo:
    (boton,) = nodo.buscar(lambda n: n.etiqueta == "button" and n.get("hx-post") == ruta)
    return boton


@pytest.fixture
def pantalla(navegador: TestClient) -> Pantalla:
    return Pantalla(navegador)


# ─────────────────────────────── el recorrido (RF-TUT-01, RF-TUT-02) ───────────────────────────────


def test_la_primera_visita_ofrece_el_recorrido(pantalla: Pantalla) -> None:
    """Tabla 20: «aprender a usar la herramienta la primera vez»."""
    panel = _panel(pantalla.recargar())
    assert panel is not None
    assert _t("recorrido_invitacion", total=len(TOUR)) in panel.texto()
    _boton(panel, "/fragmentos/recorrido/empezar")


def test_el_recorrido_se_sigue_de_principio_a_fin(pantalla: Pantalla) -> None:
    """Criterio de cierre del E-24, con las cinco etapas de RF-TUT-01."""
    respuesta = pantalla.cliente.post("/fragmentos/recorrido/empezar", headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    panel = _panel(analizar(respuesta.text))
    assert panel is not None
    for posicion, paso in enumerate(TOUR, start=1):
        assert panel is not None, paso.key
        assert paso.title in panel.texto()
        assert _t("recorrido_posicion", paso=posicion, total=len(TOUR)) in panel.texto()
        assert panel.get("data-zona") == paso.zone
        respuesta = pantalla.cliente.post(
            "/fragmentos/recorrido/paso", data={"direccion": "1"}, headers=HX
        )
        assert respuesta.status_code == 200, respuesta.text
        panel = _panel(analizar(respuesta.text))
    # Pasado el último, el recorrido queda completado y el panel desaparece.
    assert panel is None
    assert pantalla.cliente.cookies.get(RECORRIDO_COOKIE) == "hecho"
    assert _panel(pantalla.recargar()) is None


def test_el_recorrido_se_interrumpe_y_se_reanuda_donde_iba(pantalla: Pantalla) -> None:
    """RF-TUT-02."""
    pantalla.cliente.post("/fragmentos/recorrido/empezar", headers=HX)
    pantalla.cliente.post("/fragmentos/recorrido/paso", data={"direccion": "1"}, headers=HX)
    assert pantalla.cliente.cookies.get(RECORRIDO_COOKIE) == "paso:2"

    panel = _panel(pantalla.recargar())  # recargar es interrumpir
    assert panel is not None
    assert TOUR[1].title in panel.texto()

    atras = pantalla.cliente.post(
        "/fragmentos/recorrido/paso", data={"direccion": "-1"}, headers=HX
    )
    panel = _panel(analizar(atras.text))
    assert panel is not None and TOUR[0].title in panel.texto()


def test_descartar_el_recorrido_lo_quita_y_no_vuelve_solo(pantalla: Pantalla) -> None:
    """RF-TUT-02: «no deberá volver a mostrarse automáticamente una vez completado o descartado»."""
    respuesta = pantalla.cliente.post("/fragmentos/recorrido/salir", headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    assert _panel(analizar(respuesta.text)) is None
    assert pantalla.cliente.cookies.get(RECORRIDO_COOKIE) == "hecho"
    assert _panel(pantalla.recargar()) is None


def test_el_tutorial_se_abre_desde_la_cabecera_sin_perder_el_trabajo(pantalla: Pantalla) -> None:
    """RF-TUT-06: accesible desde cualquier punto, sin recargar la pantalla."""
    pantalla.cliente.post("/fragmentos/recorrido/salir", headers=HX)
    cabecera = por_id(pantalla.recargar(), "zona-cabecera")
    boton = _boton(cabecera, "/fragmentos/recorrido/empezar")
    assert boton.get("hx-target") == "#recorrido-panel"
    respuesta = pantalla.cliente.post(str(boton.get("hx-post")), headers=HX)
    panel = _panel(analizar(respuesta.text))
    assert panel is not None and TOUR[0].title in panel.texto()


def test_empezar_el_recorrido_carga_el_ejemplo_si_la_rejilla_esta_vacia(
    pantalla: Pantalla,
) -> None:
    """Tabla 20: «con un conjunto de datos de ejemplo ya cargado». Lo carga la propia rejilla."""
    respuesta = pantalla.cliente.post("/fragmentos/recorrido/empezar", headers=HX)
    raiz = analizar(respuesta.text)
    (carga,) = raiz.buscar(lambda n: n.get("hx-post") == "/fragmentos/rejilla/ejemplo")
    assert carga.get("hx-trigger") == "load"
    assert carga.get("hx-target") == "#rejilla"

    # Con datos ya cargados, el recorrido no los toca.
    pantalla.cargar_ejemplo("anexo_b1")
    pantalla.cliente.post("/fragmentos/recorrido/salir", headers=HX)
    otra = pantalla.cliente.post("/fragmentos/recorrido/empezar", headers=HX)
    assert analizar(otra.text).buscar(lambda n: n.get("hx-post") == "/fragmentos/rejilla/ejemplo") == []  # fmt: skip


def test_un_estado_manipulado_no_rompe_la_pantalla(pantalla: Pantalla) -> None:
    pantalla.cliente.cookies.set(RECORRIDO_COOKIE, "paso:99")
    assert _panel(pantalla.recargar()) is None
    pantalla.cliente.cookies.set(RECORRIDO_COOKIE, "<script>")
    assert pantalla.cliente.get("/").status_code == 200


# ─────────────────────────────── el glosario (RF-TUT-03, RF-TUT-04) ───────────────────────────────


def _entradas(raiz: Nodo) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta == "article" and "glosario__entrada" in str(n.get("class") or ""))  # fmt: skip


def test_el_glosario_lista_los_terminos_del_anexo_d(pantalla: Pantalla) -> None:
    """Criterio de cierre: los términos del Anexo D, consultables."""
    respuesta = pantalla.cliente.get("/glosario")
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    entradas = _entradas(raiz)
    assert len(entradas) == len(GLOSSARY) == 31
    titulos = [e.buscar(lambda n: n.etiqueta == "h3")[0].texto() for e in entradas]
    assert titulos == [termino.term for termino in GLOSSARY]


def test_cada_entrada_lleva_lo_que_pide_la_especificacion(pantalla: Pantalla) -> None:
    """RF-TUT-04: definición, fórmula cuando procede, ejemplo numérico y referencia."""
    raiz = analizar(pantalla.cliente.get("/glosario").text)
    entrada = por_id(raiz, "glosario-varianza_muestral")
    escrito = entrada.texto()
    assert "n − 1" in escrito or "n - 1" in escrito
    assert "175.418" in escrito
    assert "Lind" in escrito
    assert entrada.buscar(lambda n: n.etiqueta == "math")


def test_el_glosario_se_busca(pantalla: Pantalla) -> None:
    """RF-TUT-03: «consultable y buscable»."""
    respuesta = pantalla.cliente.get("/glosario", params={"buscar": "atípico"})
    entradas = _entradas(analizar(respuesta.text))
    assert 0 < len(entradas) < len(GLOSSARY)
    assert any("Valor atípico" in e.texto() for e in entradas)

    vacio = pantalla.cliente.get("/glosario", params={"buscar": "zzz"})
    assert _entradas(analizar(vacio.text)) == []
    assert _t("glosario_sin_resultados") in vacio.text


def test_el_glosario_se_abre_sin_perder_el_trabajo(pantalla: Pantalla) -> None:
    """RF-TUT-06: el enlace de la cabecera abre el glosario en otra pestaña."""
    cabecera = por_id(pantalla.recargar(), "zona-cabecera")
    (enlace,) = cabecera.buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/glosario")
    assert enlace.get("target") == "_blank"
    assert enlace.get("rel") == "noopener"
