"""Pantalla de trabajo: el armazón de las siete zonas de la Tabla 13 (E-17, RES-05).

Lo que el E-17 no negocia y estas pruebas comprueban sobre el HTML que sirve la aplicación:

- una única pantalla, en español, con las zonas A a G en el orden de la Tabla 13, que es
  también el orden de lectura y el del tabulador (RF-IUS-01);
- navegación completa con teclado: enlaces de salto, controles nativos con nombre accesible
  y ningún ``tabindex`` que altere el orden (RNF-USA-05);
- interacciones parciales con HTMX, servido por la propia aplicación y nunca por terceros
  (RNF-PRI-05): cada una devuelve un fragmento, sin recargar la página;
- plantillas sin textos incrustados (RNF-I18N-01), sin aritmética y sin código ni estilos en
  línea, para la política de seguridad de contenidos (RF-COM-03).

Los contrastes, el foco visible y la anchura mínima se comprueban sobre la hoja de estilos en
``tests/unit/test_estilos.py``. La anchura de 360 px y el recorrido con teclado se verifican
además en un navegador real.

Escritas antes que la implementación.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.resources import text
from app.services.health import DependencyCheck
from app.sessions import SESSION_COOKIE
from arbol_html import Nodo, analizar, nombre_accesible, por_id
from core.catalog import measure_info
from core.models import BinningRule, CalcOptions, QuantileType, VarianceBasis

RAIZ = Path(__file__).resolve().parents[2]
PLANTILLAS = sorted((RAIZ / "app" / "templates").rglob("*.html"))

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
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

ZONAS = {
    "A": "zona-cabecera",
    "B": "zona-datos",
    "C": "zona-modulos",
    "D": "zona-variables",
    "E": "zona-convenios",
    "F": "zona-resultados",
    "G": "zona-exportacion",
}
"""Las siete zonas de la Tabla 13, en su orden."""

MODULOS = ["descriptivos", "frecuencias", "graficos", "normalidad", "muestra"]

HTMX = "/static/js/htmx-2.0.10.min.js"
REJILLA_JS = "/static/js/rejilla.js"
GRAFICOS_JS = "/static/js/graficos.js"
PORTAPAPELES_JS = "/static/js/portapapeles.js"
CUENTA_JS = "/static/js/cuenta.js"
AVISOS_JS = "/static/js/avisos.js"
TEMA_JS = "/static/js/tema.js"
PASOS_JS = "/static/js/pasos.js"
ORDEN_JS = "/static/js/orden.js"
EXPORTACION_JS = "/static/js/exportacion.js"
PLOTLY_JS = "/static/js/plotly-4.0.0.min.js"
HTMX_SHA256 = "cepnGFv6jJjDnTFxfG/OXYUjcPzf0SnbRUN3TTFFwN4="
"""Huella publicada del archivo de htmx.org 2.0.10 que se sirve (dist/htmx.min.js)."""


# ─────────────────────────────── la pantalla servida ───────────────────────────────


async def _responde() -> None:
    return None


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    """Sin MongoDB: la pantalla no necesita la base de datos para servirse."""
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


@pytest.fixture(scope="module")
def pagina(cliente: TestClient) -> tuple[Any, Nodo]:
    respuesta = cliente.get("/")
    return respuesta, analizar(respuesta.text)


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def test_la_pantalla_de_trabajo_se_sirve_en_espanol(pagina: tuple[Any, Nodo]) -> None:
    respuesta, raiz = pagina
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "text/html; charset=utf-8"
    assert respuesta.text.lstrip().lower().startswith("<!doctype html>")
    (html,) = raiz.buscar(lambda n: n.etiqueta == "html")
    assert html.get("lang") == "es"
    (titulo,) = raiz.buscar(lambda n: n.etiqueta == "title")
    assert titulo.texto() == _t("titulo")
    (vista,) = raiz.buscar(lambda n: n.etiqueta == "meta" and n.get("name") == "viewport")
    assert "width=device-width" in str(vista.get("content"))


def _pantalla_con(**cambios: object) -> Nodo:
    """La pantalla servida con otra configuración, sin MongoDB."""
    app = create_app(
        settings=Settings.model_validate({**AJUSTES, **cambios}),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        respuesta = client.get("/")
    assert respuesta.status_code == 200
    return analizar(respuesta.text)


def test_sin_registro_el_aviso_dice_que_el_trabajo_caduca_y_que_se_conserva_exportandolo(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-SES-03 con el registro desactivado, que es la configuración por defecto (E-28).

    La cabecera dice que no hay registro, así que el aviso no puede mandar a entrar con una
    cuenta: dice que el trabajo caduca y que lo conserva exportándolo antes, en los formatos que
    ofrece la barra de exportación.
    """
    _, raiz = pagina
    assert _t("cuenta_sin_registro") in por_id(raiz, "cuenta").texto()
    aviso = por_id(raiz, "aviso-caducidad")
    assert aviso.texto() == _t("caducidad_aviso_sin_registro", horas=24)
    assert "24" in aviso.texto()
    for formato in ("exportar_pdf", "exportar_xlsx"):
        assert _t(formato) in aviso.texto(), formato
    assert aviso.texto() != _t("caducidad_aviso", horas=24)


def test_con_registro_el_aviso_invita_a_entrar_para_conservar_el_trabajo() -> None:
    """RF-SES-03 con el registro activo y un servidor de correo: el texto de siempre."""
    raiz = _pantalla_con(CE_SMTP_URL="smtp+starttls://correo:clave@correo.uazuay.edu.ec:587")
    assert raiz.buscar(lambda n: n.get("hx-post") == "/fragmentos/cuenta/entrar")
    assert por_id(raiz, "aviso-caducidad").texto() == _t("caducidad_aviso", horas=24)


def test_tiene_las_siete_zonas_de_la_tabla_13_en_su_orden_y_con_nombre(
    pagina: tuple[Any, Nodo],
) -> None:
    """Tabla 13 y RF-IUS-01: el orden del documento es el de lectura y el del tabulador."""
    _, raiz = pagina
    zonas = {letra: por_id(raiz, identificador) for letra, identificador in ZONAS.items()}
    assert all(nombre_accesible(raiz, zona) for zona in zonas.values())

    orden = [n.get("id") for n in raiz.elementos() if n.get("id") in ZONAS.values()]
    assert orden == list(ZONAS.values())

    assert zonas["A"].etiqueta == "header"
    (principal,) = raiz.buscar(lambda n: n.etiqueta == "main")
    for letra in "BCDEFG":
        assert principal in zonas[letra].ancestros(), letra
    assert len(raiz.buscar(lambda n: n.etiqueta == "h1")) == 1


def test_los_enlaces_de_salto_son_lo_primero_y_llevan_a_sus_zonas(pagina: tuple[Any, Nodo]) -> None:
    _, raiz = pagina
    (cuerpo,) = raiz.buscar(lambda n: n.etiqueta == "body")
    enfocables = cuerpo.buscar(
        lambda n: n.etiqueta in {"a", "button", "input", "select", "summary", "textarea"}
    )
    saltos = [n for n in enfocables[:2] if n.etiqueta == "a"]
    assert [s.get("href") for s in saltos] == ["#zona-datos", "#zona-resultados"]
    assert [s.texto() for s in saltos] == [_t("saltar_datos"), _t("saltar_resultados")]


def test_la_barra_de_modulos_ofrece_los_cinco_tipos_de_calculo_con_seleccion_exclusiva(
    pagina: tuple[Any, Nodo],
) -> None:
    """Tabla 13, zona C: Descriptivo, Frecuencias, Gráficos, Prueba de normalidad (ERS v1.8) y
    Tamaño de muestra."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["C"])
    opciones = zona.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "modulo")
    assert [o.get("type") for o in opciones] == ["radio"] * 5
    assert [o.get("value") for o in opciones] == MODULOS
    assert [o.get("value") for o in opciones if "checked" in o.atributos] == ["descriptivos"]
    assert [nombre_accesible(raiz, o) for o in opciones] == [
        _t("modulo_descriptivos"),
        _t("modulo_frecuencias"),
        _t("modulo_graficos"),
        _t("modulo_normalidad"),
        _t("modulo_muestra"),
    ]
    (formulario,) = zona.buscar(lambda n: n.etiqueta == "form")
    assert (
        formulario.get("hx-post"),
        formulario.get("hx-trigger"),
        formulario.get("hx-target"),
        formulario.get("hx-include"),
    ) == (
        "/fragmentos/variables",
        "change",
        "#variables-contenido",
        "#seleccion",
    )
    assert por_id(raiz, "variables-contenido") in por_id(raiz, ZONAS["D"]).elementos()


def test_la_barra_de_pasos_guia_de_los_datos_a_los_resultados(pagina: tuple[Any, Nodo]) -> None:
    """Rediseño, «pasos guiados»: Datos → Análisis → Resultados, en ese orden y cada paso enlazado a su
    parte de la pantalla, que sigue siendo la de las siete zonas de la Tabla 13. Análisis agrupa las
    zonas C, D y E con su propio título. Sin guiones, la barra enlaza; con ``pasos.js``, marca lo
    hecho y el paso actual con los textos que la propia barra trae del servidor."""
    _, raiz = pagina
    (principal,) = raiz.buscar(lambda n: n.etiqueta == "main")
    barra = por_id(raiz, "pasos")
    assert barra.etiqueta == "nav" and principal in barra.ancestros()
    assert nombre_accesible(raiz, barra) == _t("pasos")
    orden = [n.get("id") for n in raiz.elementos() if n.get("id") in {"pasos", ZONAS["B"]}]
    assert orden == ["pasos", ZONAS["B"]]

    (lista,) = barra.buscar(lambda n: n.etiqueta == "ol")
    pasos = [n for n in lista.hijos if not isinstance(n, str) and n.etiqueta == "li"]
    assert [p.get("data-paso") for p in pasos] == ["datos", "analisis", "resultados"]
    enlaces = [p.buscar(lambda n: n.etiqueta == "a")[0] for p in pasos]
    assert [e.get("href") for e in enlaces] == ["#zona-datos", "#paso-analisis", "#zona-resultados"]
    nombres = [_t("paso_datos"), _t("paso_analisis"), _t("paso_resultados")]
    for enlace, nombre in zip(enlaces, nombres, strict=True):
        (texto,) = enlace.buscar(lambda n: n.get("class") == "paso__nombre")
        assert texto.texto() == nombre
        (numero,) = enlace.buscar(lambda n: n.get("class") == "paso__marca")
        assert numero.get("aria-hidden") == "true"
        (hecho,) = enlace.buscar(lambda n: "data-hecho" in n.atributos)
        assert "hidden" in hecho.atributos and hecho.texto() == _t("paso_hecho")
        assert enlace.get("aria-current") is None
    plantillas = {
        "data-una-fila": _t("paso_una_fila"),
        "data-filas": _t("paso_filas", n="{n}"),
        "data-una-variable": _t("paso_una_variable"),
        "data-variables": _t("paso_variables", n="{n}"),
        "data-una-tarjeta": _t("paso_una_tarjeta"),
        "data-tarjetas": _t("paso_tarjetas", n="{n}"),
        "data-datos-opcional": _t("paso_datos_opcional"),
    }
    assert {atributo: barra.get(atributo) for atributo in plantillas} == plantillas

    analisis = por_id(raiz, "paso-analisis")
    assert (analisis.etiqueta, analisis.get("tabindex")) == ("section", "-1")
    assert nombre_accesible(raiz, analisis) == _t("paso_analisis")
    for letra in "CDE":
        assert analisis in por_id(raiz, ZONAS[letra]).ancestros(), letra
    assert analisis not in por_id(raiz, ZONAS["B"]).ancestros()
    assert analisis not in por_id(raiz, ZONAS["F"]).ancestros()


def test_la_zona_d_sigue_a_los_datos_y_anuncia_lo_que_se_retira_de_la_seleccion(
    pagina: tuple[Any, Nodo],
) -> None:
    """E-19: la zona D se vuelve a pintar cuando cambian los datos de la rejilla, sin anunciar el
    formulario entero; lo que se retira de la selección se anuncia en su región de estado."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["D"])
    contenido = por_id(raiz, "variables-contenido")
    assert (
        contenido.get("hx-post"),
        contenido.get("hx-trigger"),
        contenido.get("hx-include"),
    ) == (
        "/fragmentos/variables",
        "datos-cambiados from:body delay:600ms",
        "#seleccion, #zona-modulos input[name='modulo']:checked",
    )
    assert contenido.get("aria-live") is None
    estado = por_id(raiz, "seleccion-estado")
    assert estado.get("role") == "status"
    assert estado in zona.elementos() and contenido not in estado.ancestros()


def test_toda_peticion_que_repinta_la_zona_d_ensena_su_indicador(pagina: tuple[Any, Nodo]) -> None:
    """RF-IUS-05: la zona D se vuelve a pintar entera —leyendo el conjunto— cada vez que cambian los
    datos, el módulo o la selección, y es la que más tarda de las que quedan. Su indicador vive en la
    cabecera de la zona, fuera de lo que sustituyen las respuestas, y la zona lo declara para que lo
    hereden todas sus peticiones; el formulario de módulos, que la repinta desde la zona C, lo declara
    también."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["D"])
    progreso = por_id(raiz, "variables-progreso")
    assert "progreso" in str(progreso.get("class")).split()
    assert progreso.texto() == _t("variables_actualizando")
    assert progreso in zona.elementos()
    assert progreso not in por_id(raiz, "variables-contenido").elementos()
    assert zona.get("hx-indicator") == "#variables-progreso"
    (modulos,) = por_id(raiz, ZONAS["C"]).buscar(lambda n: n.etiqueta == "form")
    assert modulos.get("hx-indicator") == "#variables-progreso"


def test_el_panel_de_convenios_esta_colapsado_y_muestra_el_convenio_vigente(
    pagina: tuple[Any, Nodo],
) -> None:
    """Tabla 13, zona E, y RF-IUS-03: el resumen se ve siempre, también con el panel cerrado."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["E"])
    (panel,) = zona.buscar(lambda n: n.etiqueta == "details")
    assert "open" not in panel.atributos
    resumen = por_id(raiz, "convenio-resumen")
    assert resumen.texto() == CalcOptions().describe()
    assert resumen.get("aria-live") == "polite"
    assert panel not in resumen.ancestros()

    (formulario,) = panel.buscar(lambda n: n.etiqueta == "form")
    assert (
        formulario.get("hx-get"),
        formulario.get("hx-trigger"),
        formulario.get("hx-target"),
    ) == (
        "/fragmentos/convenio",
        "change",
        "#convenio-resumen",
    )
    marcados = {
        n.get("name"): n.get("value")
        for n in formulario.buscar(lambda n: n.get("type") == "radio" and "checked" in n.atributos)
    }
    assert marcados == {
        "baseVarianza": "muestral",
        "tipoCuartil": "7",
        "reglaIntervalos": "potencia_2",
        "criterioAtipicos": "1.5_ric",
    }
    manuales = por_id(raiz, "intervalos-manuales")
    assert manuales.etiqueta == "fieldset" and manuales in formulario.elementos()
    campos = manuales.buscar(lambda n: n.etiqueta == "input")
    assert [c.get("name") for c in campos] == ["numeroClases", "amplitud", "limiteInferior"]
    assert [nombre_accesible(raiz, c) for c in campos] == [
        _t("intervalos_numero_clases"),
        _t("intervalos_amplitud"),
        _t("intervalos_limite_inferior"),
    ]
    assert por_id(raiz, "convenio-aviso").get("role") == "status"
    (decimales,) = formulario.buscar(lambda n: n.etiqueta == "select")
    assert decimales.get("name") == "decimales"
    valores = decimales.buscar(lambda n: n.etiqueta == "option")
    assert [v.get("value") for v in valores] == [str(d) for d in range(11)]
    assert [v.get("value") for v in valores if "selected" in v.atributos] == ["3"]


def test_el_lienzo_anuncia_sus_cambios_y_la_exportacion_espera_a_que_haya_resultados(
    pagina: tuple[Any, Nodo],
) -> None:
    """Tabla 13, zonas F y G. Desde el E-20 las tarjetas no se anuncian enteras: lo que pasa en
    el lienzo se dice en su región de estado. La exportación llega con el E-23."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["F"])
    tarjetas = por_id(raiz, "tarjetas")
    assert tarjetas.get("aria-live") is None
    assert tarjetas.buscar(lambda n: n.etiqueta == "article") == []
    estado = por_id(raiz, "lienzo-estado")
    assert estado.get("role") == "status"
    assert estado in zona.elementos() and tarjetas not in estado.ancestros()
    assert _t("resultados_vacio") in zona.texto()
    assert por_id(raiz, "resultados-titulo").get("tabindex") == "-1"
    # Zona G (E-23): exporta el lienzo entero a PDF o a XLSX; las imágenes son de un solo
    # gráfico (RF-OUT-03), así que sus botones van en cada figura. «Aparece al existir al menos
    # un resultado» lo resuelve la hoja de estilos, así el botón tampoco recibe el foco.
    exportacion = por_id(raiz, ZONAS["G"])
    assert exportacion.etiqueta == "form"
    assert exportacion.get("method") == "post"
    botones = exportacion.buscar(lambda n: n.etiqueta == "button")
    assert [b.texto() for b in botones] == ["PDF", "XLSX"]
    assert all(b.get("type") == "submit" for b in botones)
    assert all(
        str(b.get("formaction")).startswith("/fragmentos/tarjetas/exportar/") for b in botones
    )


def test_el_lienzo_se_recalcula_cuando_cambian_el_convenio_o_los_datos(
    pagina: tuple[Any, Nodo],
) -> None:
    """CU-04 6a y RF-TIP-04 (E-20): dos oyentes estables piden el recálculo de las tarjetas con
    sus recetas y el convenio vigente, en la misma cola que las demás peticiones del lienzo."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["F"])
    oyentes = zona.buscar(lambda n: n.get("hx-post") == "/fragmentos/tarjetas/recalcular")
    assert sorted((str(n.get("hx-trigger")), str(n.get("hx-vals"))) for n in oyentes) == [
        ("convenios-cambiados from:body", '{"motivo": "convenios"}'),
        ("datos-cambiados from:body delay:600ms", '{"motivo": "datos"}'),
    ]
    tarjetas = por_id(raiz, "tarjetas")
    for oyente in oyentes:
        assert "hidden" in oyente.atributos and oyente not in tarjetas.ancestros()
        assert oyente not in list(tarjetas.elementos())
        assert (
            oyente.get("hx-include"),
            oyente.get("hx-target"),
            oyente.get("hx-swap"),
            oyente.get("hx-sync"),
            oyente.get("hx-indicator"),
        ) == (
            # Solo las recetas: los formularios de las figuras (E-21) no viajan con el recálculo.
            "#tarjetas input[name='receta'], #convenio-vigente",
            "#tarjetas",
            "innerHTML",
            "#zona-resultados:queue all",
            "#lienzo-progreso",
        )
    progreso = por_id(raiz, "lienzo-progreso")
    assert "progreso" in str(progreso.get("class")).split()
    assert _t("calculando") in progreso.texto()


def test_la_exportacion_tiene_su_indicador_de_progreso_a_la_vista_desde_cualquier_tarjeta(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-IUS-05 y E-23. La barra de la zona G, cada tarjeta y cada figura envían el mismo formulario,
    así que un solo indicador sirve a todas; flota abajo para verse desde la tarjeta más lejana. Es un
    ``.progreso``: solo se ve si la exportación pasa de un segundo. El formulario declara el texto con
    que se anuncia lo descargado. Sin guiones, sigue abriéndose en otra pestaña."""
    _, raiz = pagina
    formulario = por_id(raiz, ZONAS["G"])
    assert (formulario.get("method"), formulario.get("target")) == ("post", "_blank")
    assert formulario.get("data-mensaje-descargada") == _t(
        "exportacion_descargada", archivo="{archivo}"
    )
    indicador = por_id(raiz, "exportacion-progreso")
    assert {"progreso", "progreso--flotante"} <= set(str(indicador.get("class")).split())
    assert indicador.buscar(lambda n: "progreso__barra" in str(n.get("class")).split())
    assert indicador.texto() == _t("exportacion_preparando")
    assert indicador not in list(formulario.elementos())


def test_el_guion_de_exportacion_descarga_sin_salir_de_la_pantalla_y_dice_lo_que_falla() -> None:
    """RF-IUS-05. ``exportacion.js`` atiende el envío del formulario de la zona G, sea cual sea el
    botón, y pide el documento con fetch: con los campos del formulario, el nombre y el valor del botón
    y su ``formaction``. Mientras tanto marca el indicador con la clase de una petición en curso, la de
    las reglas de ``.progreso``. Descarga con el nombre que da el servidor y lo anuncia en la región de
    estado del lienzo. Un fallo lo dice el aviso de la pantalla: el mensaje de la aplicación (el de
    su detalle, que es el de la pantalla, y si no, el general), el de su página de exportación fallida,
    el declarado para su estado o el de un estado inesperado, nunca el código solo; sin conexión, el
    suyo. Nada va al almacenamiento del navegador."""
    codigo = _sin_comentarios("exportacion.js")
    assert 'addEventListener("submit"' in codigo
    for pieza in (
        '"zona-exportacion"',
        '"exportacion-progreso"',
        '"htmx-request"',
        "evento.submitter",
        "formAction",
        "new FormData(formulario)",
        "fetch(",
        "Content-Disposition",
        "URL.createObjectURL(",
        "URL.revokeObjectURL(",
        ".download = ",
        '"lienzo-estado"',
        "dataset.mensajeDescargada",
        '"aviso-pantalla"',
        "dataset.mensajeSinConexion",
    ):
        assert pieza in codigo, pieza
    orden = [
        "datos?.detalles?.[0]?.mensaje",
        "datos?.mensaje",
        "[data-mensaje-exportacion]",
        "data-mensaje-${",
        "dataset.mensajeError",
    ]
    posiciones = [codigo.find(parte) for parte in orden]
    assert -1 not in posiciones, dict(zip(orden, posiciones, strict=True))
    assert posiciones == sorted(posiciones)
    assert not re.search(r"localStorage|sessionStorage|indexedDB", codigo)


def test_la_zona_e_guarda_el_convenio_vigente_con_el_que_se_calcula(
    pagina: tuple[Any, Nodo],
) -> None:
    """E-20: el lienzo calcula con el convenio vigente, que solo cambia cuando es válido (E-19)."""
    _, raiz = pagina
    vigente = por_id(raiz, "convenio-vigente")
    assert "hidden" in vigente.atributos
    assert vigente in por_id(raiz, ZONAS["E"]).elementos()
    (formulario,) = por_id(raiz, ZONAS["E"]).buscar(lambda n: n.etiqueta == "form")
    assert vigente not in formulario.elementos()
    campos = {
        str(n.get("name")): (n.get("type"), str(n.get("value") or ""))
        for n in vigente.buscar(lambda n: n.etiqueta == "input")
    }
    assert campos == {
        "baseVarianza": ("hidden", "muestral"),
        "tipoCuartil": ("hidden", "7"),
        "reglaIntervalos": ("hidden", "potencia_2"),
        "criterioAtipicos": ("hidden", "1.5_ric"),
        "decimales": ("hidden", "3"),
        "numeroClases": ("hidden", ""),
        "amplitud": ("hidden", ""),
        "limiteInferior": ("hidden", ""),
    }


def test_todo_control_tiene_nombre_y_ninguno_altera_el_orden_del_tabulador(
    pagina: tuple[Any, Nodo],
) -> None:
    """RNF-USA-05 y WCAG 2.2, criterios 2.4.3 y 4.1.2."""
    _, raiz = pagina
    controles = raiz.buscar(
        lambda n: (
            n.etiqueta in {"input", "select", "textarea", "button", "summary"}
            and n.get("type") != "hidden"
        )
    )
    assert len(controles) >= 15
    sin_nombre = [c.atributos for c in controles if not nombre_accesible(raiz, c)]
    assert sin_nombre == []
    con_tabindex = [n.atributos for n in raiz.elementos() if int(n.get("tabindex") or 0) > 0]
    assert con_tabindex == []
    grupos = raiz.buscar(lambda n: n.etiqueta == "fieldset")
    assert grupos and all(g.buscar(lambda n: n.etiqueta == "legend") for g in grupos)


def test_estilos_y_htmx_se_sirven_desde_la_propia_aplicacion(
    cliente: TestClient, pagina: tuple[Any, Nodo]
) -> None:
    """RNF-PRI-05: ningún recurso de terceros. HTMX es el 2.0.10 publicado, byte a byte."""
    _, raiz = pagina
    externos = [
        n.atributos
        for n in raiz.elementos()
        if re.match(r"^(https?:)?//", str(n.get("src") or n.get("href") or ""))
    ]
    assert externos == []
    (hoja,) = raiz.buscar(lambda n: n.etiqueta == "link" and n.get("rel") == "stylesheet")
    scripts = raiz.buscar(lambda n: n.etiqueta == "script")
    assert hoja.get("href") == "/static/css/estilos.css"
    # plotly.js no se carga con la pantalla: lo pide graficos.js con el primer gráfico (E-21).
    assert [s.get("src") for s in scripts] == [
        HTMX,
        REJILLA_JS,
        GRAFICOS_JS,
        PORTAPAPELES_JS,
        CUENTA_JS,
        AVISOS_JS,
        TEMA_JS,
        PASOS_JS,
        ORDEN_JS,
        EXPORTACION_JS,
    ]
    assert all("defer" in s.atributos for s in scripts)
    for ruta in (GRAFICOS_JS, PLOTLY_JS, ORDEN_JS, EXPORTACION_JS):
        servido = cliente.get(ruta)
        assert (servido.status_code, servido.headers["content-type"]) == (
            200,
            "text/javascript; charset=utf-8",
        ), ruta

    estilos = cliente.get("/static/css/estilos.css")
    assert (estilos.status_code, estilos.headers["content-type"]) == (
        200,
        "text/css; charset=utf-8",
    )
    htmx = cliente.get(HTMX)
    assert (htmx.status_code, htmx.headers["content-type"]) == (
        200,
        "text/javascript; charset=utf-8",
    )
    assert base64.b64encode(hashlib.sha256(htmx.content).digest()).decode() == HTMX_SHA256
    rejilla = cliente.get(REJILLA_JS)
    assert (rejilla.status_code, rejilla.headers["content-type"]) == (
        200,
        "text/javascript; charset=utf-8",
    )


def test_htmx_se_configura_sin_evaluar_codigo_ni_guardar_la_pantalla(
    pagina: tuple[Any, Nodo],
) -> None:
    """Sin ``eval`` ni estilos inyectados (RF-COM-03), y sin copias de la pantalla en el almacenamiento
    de sesión del navegador, donde acabarían los datos del usuario (RNF-PRI-01)."""
    _, raiz = pagina
    (meta,) = raiz.buscar(lambda n: n.etiqueta == "meta" and n.get("name") == "htmx-config")
    configuracion = json.loads(str(meta.get("content")))
    assert configuracion == {
        "allowEval": False,
        "allowScriptTags": False,
        "includeIndicatorStyles": False,
        "historyCacheSize": 0,
        "historyEnabled": False,
        "selfRequestsOnly": True,
    }


# ─────────────────────────────── zona B: la rejilla de datos (E-18) ───────────────────────────────


def _celdas(raiz: Nodo) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta == "input" and n.get("class") == "celda")


def test_la_rejilla_vacia_tiene_30_filas_y_8_columnas_con_su_escala_en_la_cabecera(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-DAT-01, RF-IUS-02 y Tabla 13: nombre y, debajo, la escala en un desplegable."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["B"])
    (tabla,) = zona.buscar(lambda n: n.etiqueta == "table")
    columnas = tabla.buscar(lambda n: n.etiqueta == "th" and n.get("scope") == "col")
    filas = tabla.buscar(lambda n: n.etiqueta == "th" and n.get("scope") == "row")
    assert (len(columnas), len(filas), len(_celdas(tabla))) == (8, 30, 240)
    for posicion, columna in enumerate(columnas, start=1):
        (nombre,) = columna.buscar(lambda n: n.etiqueta == "input")
        (escala,) = columna.buscar(lambda n: n.etiqueta == "select")
        assert nombre_accesible(raiz, nombre) == _t("rejilla_nombre_columna", numero=posicion)
        assert nombre.get("placeholder") == text(
            "importacion", "columna_sin_nombre", numero=posicion
        )
        assert nombre_accesible(raiz, escala) == _t(
            "rejilla_escala_de", columna=text("importacion", "columna_sin_nombre", numero=posicion)
        )
        assert [o.get("value") for o in escala.buscar(lambda n: n.etiqueta == "option")] == [
            "",
            "metrica",
            "ordinal",
            "nominal",
        ]


def test_cada_celda_dice_su_columna_y_su_fila_y_la_tabla_explica_como_moverse(
    pagina: tuple[Any, Nodo],
) -> None:
    """RNF-ACC-04: estructura de tabla con encabezados y una sola parada de tabulador."""
    _, raiz = pagina
    (tabla,) = por_id(raiz, ZONAS["B"]).buscar(lambda n: n.etiqueta == "table")
    (titulo,) = tabla.buscar(lambda n: n.etiqueta == "caption")
    assert titulo.texto()
    ayuda = por_id(raiz, str(tabla.get("aria-describedby")))
    assert ayuda.texto() == _t("rejilla_ayuda")
    celda = por_id(raiz, "c-3-2")
    assert nombre_accesible(raiz, celda) == (
        f"{text('importacion', 'columna_sin_nombre', numero=2)} {_t('rejilla_fila', fila=3)}"
    )
    navegables = [n for n in tabla.elementos() if n.get("data-x") is not None]
    assert len(navegables) == 8 + 8 + 240
    assert [n.get("id") for n in navegables if n.get("tabindex") == "0"] == ["c-1-1"]
    assert all(n.get("tabindex") == "-1" for n in navegables if n.get("id") != "c-1-1")
    assert all(c.get("autocomplete") == "off" for c in _celdas(tabla))


def test_la_zona_de_datos_ofrece_filas_columnas_ejemplos_y_vaciado(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-DAT-02 y RF-DAT-08: insertar y eliminar, tres ejemplos y vaciar, con nombre accesible."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["B"])
    rutas = [b.get("hx-post") for b in zona.buscar(lambda n: n.etiqueta == "button")]
    for ruta in (
        "/fragmentos/rejilla/filas/insertar",
        "/fragmentos/rejilla/filas/eliminar",
        "/fragmentos/rejilla/columnas/insertar",
        "/fragmentos/rejilla/columnas/eliminar",
        "/fragmentos/rejilla/vaciar",
    ):
        assert rutas.count(ruta) == 1, ruta
    assert rutas.count("/fragmentos/rejilla/ejemplo") >= 3
    assert all(b.get("type") == "button" for b in zona.buscar(lambda n: n.etiqueta == "button"))
    assert zona.get("hx-sync") == "this:queue all"
    assert zona.get("hx-include") == "#rejilla-estado"


def test_toda_peticion_de_la_zona_de_datos_ensena_el_indicador_de_progreso(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-IUS-05. La zona B declara su indicador, y lo heredan todas sus peticiones (``hx-indicator``
    se hereda): las ediciones de la cola de rejilla.js, que salen de la propia zona; los ejemplos,
    vaciar, filas y columnas; y lo que se pinta después dentro de ella. La importación tiene el suyo.
    Es un ``.progreso``, así que solo se ve si la operación pasa de un segundo."""
    _, raiz = pagina
    zona = por_id(raiz, ZONAS["B"])
    assert zona.get("hx-indicator") == "#rejilla-progreso"
    indicador = por_id(zona, "rejilla-progreso")
    assert "progreso" in str(indicador.get("class")).split()
    assert indicador.buscar(lambda n: "progreso__barra" in str(n.get("class")).split())
    assert indicador.texto() == _t("rejilla_actualizando")
    propios = {
        str(n.get("hx-indicator"))
        for n in zona.elementos()
        if n is not zona and n.get("hx-indicator") is not None
    }
    assert propios == {"#importacion-progreso"}
    entregar = _funcion(_sin_comentarios("rejilla.js"), "entregar(escritura)")
    assert "const origen = zona();" in entregar and "source: origen" in entregar


@pytest.mark.parametrize(
    "plantilla",
    [
        "fragmentos/rejilla.html",
        "fragmentos/rejilla_panel.html",
        "fragmentos/importacion_orden.html",
    ],
)
def test_lo_que_se_pinta_dentro_de_la_zona_de_datos_hereda_su_indicador(plantilla: str) -> None:
    """RF-IUS-05: las páginas de la rejilla, las confirmaciones y el orden de las categorías no
    declaran otro indicador, así que muestran el de la zona B, donde se pintan."""
    arbol = analizar(_JINJA.sub("", (RAIZ / "app" / "templates" / plantilla).read_text("utf-8")))
    peticiones = [n for n in arbol.elementos() if n.get("hx-get") or n.get("hx-post")]
    assert peticiones
    assert [n.atributos for n in peticiones if n.get("hx-indicator") is not None] == []


def test_sin_base_de_datos_la_pantalla_se_sirve_y_dice_que_no_puede_mostrar_los_datos(
    cliente: TestClient,
) -> None:
    """Con una sesión abierta, la rejilla necesita MongoDB. Si no responde, lo dice y no pinta
    una rejilla vacía que invitaría a empezar de nuevo."""
    cliente.cookies.set(SESSION_COOKIE, "a" * 43)
    try:
        respuesta = cliente.get("/")
        assert respuesta.status_code == 200
        raiz = analizar(respuesta.text)
        assert _t("rejilla_sin_base_de_datos") in por_id(raiz, ZONAS["B"]).texto()
        assert _celdas(raiz) == []
        assert _t("variables_sin_base_de_datos") in por_id(raiz, ZONAS["D"]).texto()

        # La zona D tampoco puede decir qué se ofrece ni por qué no: lo dice, sin inventarlo.
        seleccion = cliente.post(
            "/fragmentos/variables", data={"modulo": "descriptivos", "variables": "Facultad"}
        )
        assert seleccion.status_code == 200
        assert _t("variables_sin_base_de_datos") in analizar(seleccion.text).texto()
        motivo = cliente.post(
            "/fragmentos/variables/motivo",
            data={"modulo": "descriptivos", "variables": "Facultad", "medida": "media"},
        )
        assert motivo.status_code == 200
        esperado = f"{measure_info('media').label} {_t('variables_sin_base_de_datos')}"
        assert analizar(motivo.text).texto() == esperado

        # El lienzo (E-20): ni añade tarjetas ni sustituye las que hay; lo dice en su estado.
        vigente = {
            "baseVarianza": "muestral",
            "tipoCuartil": "7",
            "reglaIntervalos": "potencia_2",
            "criterioAtipicos": "1.5_ric",
            "decimales": "3",
        }
        receta = (
            '{"tarjeta": 1, "modulo": "descriptivos", "variables": ["Puntaje"], "medidas": '
            '["media"], "percentiles": [], "huella": "", "analisis": null}'
        )
        for ruta, datos in (
            ("/fragmentos/tarjetas", {"modulo": "descriptivos", "variables": "Puntaje", "medidas": "media", **vigente}),
            ("/fragmentos/tarjetas/recalcular", {"motivo": "convenios", "receta": receta, **vigente}),
        ):  # fmt: skip
            lienzo = cliente.post(ruta, data=datos, headers={"HX-Request": "true"})
            assert lienzo.status_code == 200, (ruta, lienzo.text)
            assert lienzo.headers["hx-reswap"] == "none", ruta
            assert analizar(lienzo.text).texto() == _t("lienzo_sin_base_de_datos"), ruta
        explicacion = cliente.get(
            "/fragmentos/tarjetas/explicacion",
            params={"analisis": "0123456789abcdef01234567", "variable": 0, "resultado": 0},
        )
        assert explicacion.status_code == 200
        assert analizar(explicacion.text).texto() == _t("explicacion_sin_base_de_datos")

        edicion = cliente.post(
            "/fragmentos/rejilla/celda",
            data={"version": "", "pagina": "1", "fila": "1", "columna": "1", "valor": "62"},
            headers={"HX-Request": "true"},
        )
        assert edicion.status_code == 503
        assert text("errores", "base_de_datos_no_disponible") in analizar(edicion.text).texto()
        # Solo el mensaje, fuera de banda: sin HX-Reswap, el panel o la rejilla que apuntan a esta
        # respuesta con outerHTML desaparecían de la página. También al mover una categoría.
        assert edicion.headers["hx-reswap"] == "none"
        orden = cliente.post(
            "/fragmentos/rejilla/orden",
            data={
                "columna": "1",
                "categoria": ["Alta", "Baja"],
                "mover": "1",
                "desplazamiento": "-1",
            },
            headers={"HX-Request": "true"},
        )
        assert (orden.status_code, orden.headers["hx-reswap"]) == (503, "none")
    finally:
        cliente.cookies.clear()


def _sin_comentarios(script: str) -> str:
    codigo = (RAIZ / "app" / "static" / "js" / script).read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", codigo, flags=re.DOTALL)


@pytest.mark.parametrize(
    "script", ["rejilla.js", "graficos.js", "tema.js", "pasos.js", "orden.js", "exportacion.js"]
)
def test_los_scripts_propios_no_evaluan_codigo_ni_incrustan_textos(script: str) -> None:
    """RF-COM-03 y RNF-I18N-01: los mensajes que muestran llegan en el HTML del servidor."""
    sin_comentarios = _sin_comentarios(script)
    assert not re.search(
        r"\beval\b|new Function|\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write",
        sin_comentarios,
    )
    cadenas = re.findall(r"(['\"`])((?:\\.|(?!\1).)*)\1", sin_comentarios)
    # Dos palabras seguidas son una frase; las clases de CSS, con guiones, y la directiva no.
    frases = [
        valor
        for _, valor in cadenas
        if valor != "use strict"
        and re.search(r"(?<![\w-])[^\W\d_]{2,}\s+[^\W\d_]{2,}(?![\w-])", valor)
    ]
    assert frases == []


ESTADOS_DE_ERROR = (400, 403, 404, 405, 409, 413, 415, 422, 429, 500, 502, 503, 504)
"""Los estados de error que puede recibir la rejilla: de la aplicación, del límite de peticiones,
de la protección de los envíos y del proxy, que responde sin el cuerpo de error de la aplicación."""


def test_la_zona_de_datos_declara_un_mensaje_con_causa_y_accion_para_cada_estado(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-IUS-07 y RNF-USA-07: la rejilla ya no enseña «No se ha podido completar la operación
    (código N)». Si una respuesta de error no trae el mensaje de la aplicación, el script usa el
    que la pantalla declara para su estado; y para uno que no declara, uno que también dice qué
    ha pasado y qué hacer, además del código."""
    _, raiz = pagina
    zona = por_id(raiz, "zona-datos")
    declarados = {estado: zona.get(f"data-mensaje-{estado}") for estado in ESTADOS_DE_ERROR}
    assert declarados == {estado: _t(f"rejilla_error_{estado}") for estado in ESTADOS_DE_ERROR}
    assert len(set(declarados.values())) == len(ESTADOS_DE_ERROR)
    desconocido = str(zona.get("data-mensaje-error"))
    assert desconocido == _t("rejilla_error_desconocido", estado="{estado}")
    for mensaje in (*map(str, declarados.values()), desconocido):
        # La causa y, detrás, la acción: nunca un código solo.
        assert re.search(r"[.:;] \S", mensaje), mensaje
        assert len(mensaje.replace("{estado}", "").split()) >= 10, mensaje


def test_el_script_de_la_rejilla_usa_el_mensaje_de_la_respuesta_o_el_de_su_estado() -> None:
    """Primero el mensaje de la aplicación, que lleva la ubicación; si no lo hay, el de su estado; y
    si el estado no tiene uno propio, el de un estado desconocido."""
    codigo = _sin_comentarios("rejilla.js")
    orden = ["cuerpo?.mensaje", "data-mensaje-${", "dataset.mensajeError"]
    posiciones = [codigo.find(parte) for parte in orden]
    assert -1 not in posiciones, dict(zip(orden, posiciones, strict=True))
    assert posiciones == sorted(posiciones)


# RNF-FIA-05: la rejilla no pierde lo editado ante un fallo de red transitorio. Hasta la revisión de los
# requisitos B y C solo se reenviaban celdas y nombres, y solo tras un fallo de red: un bloque pegado sin
# conexión se perdía aunque el aviso dijera «Lo escrito sigue en su celda», un cambio de escala no se
# reintentaba y tras un 502 o un 504 del proxy no se reintentaba nada. La demostración en el navegador
# está en informes/demostraciones-e28.md; aquí, lo que se puede leer del script y de la página.

REINTENTABLES = (502, 503, 504)


def test_la_rejilla_avisa_de_lo_que_espera_en_su_cola_sin_prometer_lo_que_no_hace(
    pagina: tuple[Any, Nodo],
) -> None:
    """Lo que no se ha guardado lo dice, dice por qué, que no se pierde y qué no hacer mientras tanto:
    la cola vive en la memoria de la página. Lo que no va en la cola, como insertar una fila, no se
    reintenta, y su aviso pide repetirlo; tampoco sale mientras se reintenta, y su aviso lo dice."""
    _, raiz = pagina
    zona = por_id(raiz, "zona-datos")
    pendientes = {
        "sin-conexion": _t("rejilla_sin_conexion"),
        **{f"reintento-{estado}": _t(f"rejilla_reintento_{estado}") for estado in REINTENTABLES},
    }
    for atributo, mensaje in pendientes.items():
        assert zona.get(f"data-mensaje-{atributo}") == mensaje, atributo
        assert re.search(r"no (se han guardado todavía|se sabe si)", mensaje), mensaje
        assert "no cierre ni recargue la página" in mensaje, mensaje
        assert "sigue en su celda" not in mensaje, mensaje
    otros = {
        "sin-conexion-operacion": _t("rejilla_sin_conexion_operacion"),
        "operacion-en-espera": _t("rejilla_operacion_en_espera"),
        "reintento-desactualizada": _t("rejilla_reintento_desactualizada"),
        "pegado-pendiente": _t("rejilla_pegado_pendiente"),
        "pendientes-guardados": _t("rejilla_pendientes_guardados"),
    }
    for atributo, mensaje in otros.items():
        assert zona.get(f"data-mensaje-{atributo}") == mensaje, atributo
    explicados = ("sin-conexion-operacion", "operacion-en-espera", "reintento-desactualizada")
    for mensaje in (*pendientes.values(), *(otros[atributo] for atributo in explicados)):
        assert re.search(r"[.:;] \S", mensaje), mensaje
        assert len(mensaje.split()) >= 10, mensaje
    assert "repít" in otros["sin-conexion-operacion"]
    assert "no se ha hecho" in otros["operacion-en-espera"]
    assert "Repítala cuando se hayan guardado" in otros["operacion-en-espera"]


def _funcion(codigo: str, firma: str) -> str:
    (cuerpo,) = re.findall(rf"function {re.escape(firma)} \{{(.*?)\n  \}}", codigo, flags=re.DOTALL)
    return str(cuerpo)


def _manejador(codigo: str, evento: str) -> str:
    patron = rf'addEventListener\("{re.escape(evento)}", \(evento\) => \{{(.*?)\n  \}}\);'
    (cuerpo,) = re.findall(patron, codigo, flags=re.DOTALL)
    return str(cuerpo)


def test_celdas_nombres_escalas_y_bloques_pegados_se_guardan_por_la_cola() -> None:
    """Toda edición de la rejilla pasa por la cola, que es la única que la entrega a HTMX. También
    declarar una métrica discreta o continua (RF-TIP-06), que va a su propia ruta."""
    codigo = _sin_comentarios("rejilla.js")
    for ruta in ("celda", "nombre", "escala", "discreta", "pegado"):
        assert re.search(rf"escribir\(\s*RUTAS\.{ruta}\b", codigo), ruta
    assert re.search(r'discreta:\s*"/fragmentos/rejilla/discreta"', codigo)
    assert codigo.count("htmx.ajax(") == 1
    assert "htmx.ajax(" in _funcion(codigo, "entregar(escritura)")


def test_ninguna_accion_de_la_rejilla_se_adelanta_a_lo_escrito_antes() -> None:
    """Si nada ha fallado, cada edición se entrega a HTMX en cuanto se hace, sin esperar a que se
    guarde la anterior: la zona B envía sus peticiones de una en una y en el orden en que se hicieron
    (hx-sync), así que insertar o eliminar una fila no pasa por delante de lo escrito antes, y lo
    escrito antes no se aplica sobre las posiciones que deja la fila insertada. De la cola solo sale la
    primera edición: las que llegan a su turno detrás de una que ha fallado vuelven a esperar. Y
    mientras se reintenta no sale ninguna otra acción de la rejilla que escriba, porque cambiaría de
    sitio lo que espera. Hasta esta revisión la cola retenía cada edición hasta que se guardaba la
    anterior, y una fila insertada entretanto se le adelantaba."""
    codigo = _sin_comentarios("rejilla.js")
    assert "enCurso" not in codigo
    escribir = _funcion(codigo, "escribir(ruta, valores, opciones)")
    entrega = r"if \(fallos > 0\) \{.*\breturn;\s*\}\s*entregar\(escritura\);\s*$"
    assert re.search(entrega, escribir, re.DOTALL)
    antes = _manejador(codigo, "htmx:beforeRequest")
    assert antes.count("evento.preventDefault();") == 2
    assert re.search(r"escritura !== cola\[0\]", antes)
    assert re.search(r"fallos > 0 && deLaRejilla\(detalle\) && .*\"post\"", antes)
    assert "mensajeOperacionEnEspera" in antes


def test_un_reintento_que_falla_igual_no_borra_el_aviso_de_la_operacion() -> None:
    """El aviso de la cola cambia cuando empieza a fallar o cuando cambia la causa, y no con cada
    reintento. Si no, el reintento que sale al pulsar «Insertar fila» mientras el servidor no responde
    borra en unos milisegundos el aviso de que la fila no se ha insertado y hay que repetirlo: así se
    vio en la demostración, antes de esta corrección."""
    codigo = _sin_comentarios("rejilla.js")
    atendida = _funcion(codigo, "atendida(escritura, detalle)")
    cambia = (
        r"if \(fallos === 0 \|\| estado !== estadoDelFallo\) \{"
        r"\s*avisarPendientes\(estado\);\s*\}"
    )
    assert re.search(cambia, atendida)
    assert atendida.count("avisarPendientes(") == 1
    reintentar = _funcion(codigo, "reintentarYa()")
    sin_red = r"if \(estadoDelFallo !== 0\) \{\s*estadoDelFallo = 0;\s*avisarPendientes\(0\);\s*\}"
    assert re.search(sin_red, reintentar)


def test_un_nombre_rechazado_no_se_reenvia_solo() -> None:
    """Un nombre de columna rechazado, como uno repetido, vuelve pintado tal cual para corregirlo, con
    el nombre guardado en data-guardado, y su respuesta (422 con HTML) cuenta como atendida. Tras cada
    respuesta atendida se envía lo escrito sin guardar, y ese nombre no se ha guardado: se reenviaba,
    se rechazaba otra vez y así sin fin, unas 70 peticiones por segundo mientras la página siguiera
    abierta. Pasaba desde antes de WP-R y se vio en la demostración de RNF-FIA-05. No se reenvía solo:
    sale cuando se cambia y se deja el campo."""
    codigo = _sin_comentarios("rejilla.js")
    cuerpo = _funcion(codigo, "guardarLoEscrito()")
    assert re.search(r"entrada\.dataset\.guardado === undefined", cuerpo)


def test_el_reintento_lleva_la_version_de_su_primer_envio() -> None:
    """Un reintento no escribe dos veces: si el primer envío llegó a guardarse, el servidor ya tiene
    otra versión y responde 409 sin aplicarlo. Para eso el reintento lleva la versión con que se envió
    la primera vez, no la que muestre la rejilla cuando se reintenta."""
    codigo = _sin_comentarios("rejilla.js")
    atendida = _funcion(codigo, "atendida(escritura, detalle)")
    fijada = r'escritura\.valores\.version = detalle\.requestConfig\?\.formData\?\.get\("version"\)'
    assert re.search(fijada, atendida)
    assert re.search(r'if \(!\("version" in escritura\.valores\)\)', atendida)


def test_la_cola_reintenta_con_los_estados_que_avisa_la_pantalla_y_no_sale_de_la_memoria() -> None:
    """Se reintenta al volver la conexión y tras un 502, 503 o 504, los mismos estados cuyo aviso
    declara la pantalla, con esperas cada vez más largas y acotadas. Nada va al almacenamiento del
    navegador (RNF-PRI-01), y salir de la página con algo pendiente pide confirmación."""
    from app.pages.templating import GRID_RETRY_STATUSES

    codigo = _sin_comentarios("rejilla.js")
    (reintentables,) = re.findall(r"const REINTENTABLES = \[([^\]]*)\]", codigo)
    assert tuple(int(e) for e in reintentables.split(",")) == REINTENTABLES == GRID_RETRY_STATUSES
    (esperas,) = re.findall(r"const ESPERAS_MS = \[([^\]]*)\]", codigo)
    esperas_ms = [int(e) for e in esperas.split(",")]
    assert esperas_ms == sorted(esperas_ms) and esperas_ms[-1] <= 30_000
    assert re.search(r'addEventListener\("online"', codigo)
    assert re.search(r'addEventListener\("beforeunload"', codigo)
    assert not re.search(r"localStorage|sessionStorage|indexedDB", codigo)


# Fuera de la rejilla, un error sin pintar no decía nada: el lienzo, las variables, los convenios, el
# muestreo o «Mi cuenta» se quedaban igual si el proxy respondía 502 o 504, o si fallaba la red.


def test_la_pagina_declara_un_aviso_con_causa_y_accion_para_los_errores_de_fuera_de_la_rejilla(
    pagina: tuple[Any, Nodo],
) -> None:
    """RF-IUS-07 y RNF-USA-07: un mensaje para cada estado, uno para un estado inesperado y uno
    para la falta de conexión, en una región que se anuncia y que se puede cerrar."""
    _, raiz = pagina
    aviso = por_id(raiz, "aviso-pantalla")
    assert (aviso.get("role"), "hidden" in aviso.atributos) == ("alert", True)
    declarados = {estado: aviso.get(f"data-mensaje-{estado}") for estado in ESTADOS_DE_ERROR}
    assert declarados == {estado: _t(f"pantalla_error_{estado}") for estado in ESTADOS_DE_ERROR}
    assert len(set(declarados.values())) == len(ESTADOS_DE_ERROR)
    desconocido = str(aviso.get("data-mensaje-error"))
    assert desconocido == _t("pantalla_error_desconocido", estado="{estado}")
    sin_conexion = str(aviso.get("data-mensaje-sin-conexion"))
    assert sin_conexion == _t("pantalla_sin_conexion")
    for mensaje in (*map(str, declarados.values()), desconocido, sin_conexion):
        assert re.search(r"[.:;] \S", mensaje), mensaje
        assert len(mensaje.replace("{estado}", "").split()) >= 10, mensaje
    (cerrar,) = aviso.buscar(
        lambda n: n.etiqueta == "button" and "data-cerrar-aviso" in n.atributos
    )
    assert (cerrar.get("type"), cerrar.texto()) == ("button", _t("pantalla_aviso_cerrar"))
    assert aviso.buscar(lambda n: "data-texto-aviso" in n.atributos)


def test_el_script_de_los_avisos_atiende_lo_que_no_atiende_la_rejilla() -> None:
    """Primero el mensaje de la aplicación; si no lo hay, el de su estado; si el estado no tiene uno
    propio, el de un estado inesperado. Sin conexión, el suyo. La rejilla tiene su propio aviso."""
    codigo = _sin_comentarios("avisos.js")
    for pieza in (
        "htmx:responseError",
        "htmx:sendError",
        "htmx:afterRequest",
        "/fragmentos/rejilla/",
        "aviso-pantalla",
        "dataset.mensajeSinConexion",
        "data-cerrar-aviso",
    ):
        assert pieza in codigo, pieza
    orden = ["cuerpo?.mensaje", "data-mensaje-${", "dataset.mensajeError"]
    posiciones = [codigo.find(parte) for parte in orden]
    assert -1 not in posiciones, dict(zip(orden, posiciones, strict=True))
    assert posiciones == sorted(posiciones)
    # Los textos los declara la página: el script no lleva ninguno.
    assert not re.search(r"[\"'`][A-ZÁÉÍÓÚ][a-záéíóúñ]+ [a-záéíóúñ]+", codigo)


def test_el_arrastre_del_orden_usa_el_puntero_y_la_ruta_de_los_botones() -> None:
    """RF-TIP-05. ``orden.js`` arrastra con Pointer Events, que sirven al ratón, al lápiz y al dedo, y
    captura el puntero en la lista, que no se mueve mientras se arrastra. Al soltar envía por HTMX, a
    la ruta y al panel que declara la lista, el orden que había y cuántos puestos se ha movido la
    categoría: el orden nuevo lo decide el servidor, como con los botones. Esc o un gesto que cancela
    el navegador la devuelven a su sitio. No escribe estilos en línea (RF-COM-03): lo que se ve lo
    dicen las clases, y el desplazamiento de las demás categorías se anima con la interfaz de
    animaciones, y solo sin la preferencia de movimiento reducido."""
    codigo = _sin_comentarios("orden.js")
    for evento in ("pointerdown", "pointermove", "pointerup", "pointercancel", "keydown"):
        assert f'addEventListener("{evento}"' in codigo, evento
    assert "lista.setPointerCapture(" in codigo and "releasePointerCapture(" in codigo
    assert "dataset.arrastreRuta" in codigo and "dataset.arrastreDestino" in codigo
    assert codigo.count("htmx.ajax(") == 1
    for campo in ("categoria", "mover", "desplazamiento"):
        assert re.search(rf"\b{campo}\s*:", codigo), campo
    assert '"Escape"' in codigo
    # Lo que no llega a salir o falla vuelve a su sitio, también un error que rejilla.js da por bueno
    # para pintar su mensaje: se mira el estado.
    antes = _manejador(codigo, "htmx:beforeRequest")
    assert "evento.defaultPrevented" in antes and "restaurar(actual)" in antes
    despues = _manejador(codigo, "htmx:afterRequest")
    assert re.search(r"estado >= 400", despues) and "restaurar(actual)" in despues
    assert re.search(r"matchMedia\(\s*\"\(prefers-reduced-motion: reduce\)\"\s*\)", codigo)
    assert ".animate(" in codigo
    assert not re.search(r"\.style\b|[\"']style[\"']|cssText", codigo)
    assert not re.search(
        r"\b(mousedown|mousemove|touchstart|touchmove|dragstart|draggable)\b", codigo
    )


def test_el_script_de_graficos_dibuja_la_especificacion_del_servidor_tal_cual() -> None:
    """RF-GRA-06 (E-21): la figura llega del servidor y se entrega a Plotly sin tocarla, y sin la
    barra de Plotly, cuyo botón de descarga dibujaría imágenes por una segunda ruta."""
    codigo = _sin_comentarios("graficos.js")
    assert "JSON.parse(lienzo.dataset.figura)" in codigo
    assert re.search(r"Plotly\.newPlot\(lienzo, figura\.data, figura\.layout, \{", codigo)
    assert re.search(r"displayModeBar:\s*false", codigo)
    assert not re.search(r"figura\.(data|layout)\s*(\[[^\]]*\]|\.\w+)\s*=", codigo)
    assert "downloadImage" not in codigo and "toImage" not in codigo
    # La ruta de plotly.js la da la pantalla, no el script.
    assert "plotly-" not in codigo and "lienzo.dataset.plotly" in codigo
    # HTMX también limpia y carga nodos de texto: solo un elemento puede ser un lienzo.
    oyentes = re.findall(r"htmx\.onLoad\(\w+\)|htmx:beforeCleanupElement", codigo)
    assert oyentes == ["htmx.onLoad(dibujarEn)", "htmx:beforeCleanupElement"]
    assert codigo.count("instanceof Element") == 2


# ─────────────────────────────── interacciones parciales ───────────────────────────────


@pytest.mark.parametrize("modulo", MODULOS)
def test_cambiar_de_modulo_devuelve_solo_el_fragmento_del_selector(
    cliente: TestClient, modulo: str
) -> None:
    """RF-IUS-01: una parte de la pantalla, sin recargarla. Los resultados no se tocan."""
    respuesta = cliente.post(
        "/fragmentos/variables", data={"modulo": modulo}, headers={"HX-Request": "true"}
    )
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "text/html; charset=utf-8"
    assert "<html" not in respuesta.text and "<body" not in respuesta.text
    fragmento = analizar(respuesta.text)
    assert _t(f"modulo_{modulo}_ayuda") in fragmento.texto()
    esperado = _t("variables_muestra") if modulo == "muestra" else _t("variables_vacio")
    assert esperado in fragmento.texto()
    # Sin datos, solo el tamaño de muestra tiene algo que rellenar: su formulario (CU-07, RF-MUE-09).
    campos = fragmento.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "margenError")
    assert len(campos) == (1 if modulo == "muestra" else 0)


def test_un_modulo_que_no_existe_se_rechaza(cliente: TestClient) -> None:
    assert cliente.post("/fragmentos/variables", data={"modulo": "regresion"}).status_code == 422


def test_la_seleccion_de_la_zona_d_viaja_en_el_cuerpo_y_no_en_la_direccion(
    cliente: TestClient,
) -> None:
    """ASVS 4.0.3 V8.3.1 (salvedad S-2 del E-28): los nombres de las variables son datos del usuario
    y no van en la consulta. Hasta el E-28 la zona D los enviaba por GET, y quedaban en la dirección
    de cada petición."""
    for ruta in ("/fragmentos/variables", "/fragmentos/variables/motivo"):
        consulta = {"modulo": "descriptivos", "variables": "Puntaje", "medida": "media"}
        assert cliente.get(ruta, params=consulta).status_code == 405, ruta
    for archivo in sorted((RAIZ / "app" / "templates").rglob("*.html")):
        texto = archivo.read_text(encoding="utf-8")
        assert 'hx-get="/fragmentos/variables' not in texto, archivo.name
        for etiqueta in re.findall(r"<[^>]*\bhx-get=[^>]*>", texto):
            assert "#seleccion" not in etiqueta, (archivo.name, etiqueta)


def test_cambiar_un_convenio_devuelve_el_resumen_que_da_el_nucleo(cliente: TestClient) -> None:
    """RF-IUS-03: el resumen lo escribe el núcleo (``CalcOptions.describe``), no la plantilla."""
    respuesta = cliente.get(
        "/fragmentos/convenio",
        params={
            "baseVarianza": "poblacional",
            "tipoCuartil": "6",
            "reglaIntervalos": "freedman_diaconis",
            "criterioAtipicos": "desactivado",
            "decimales": "2",
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    esperado = CalcOptions(
        variance_basis=VarianceBasis.POPULATION,
        quantile_type=QuantileType.TYPE_6,
        binning_rule=BinningRule.FREEDMAN_DIACONIS,
        outlier_factor=None,
        decimals=2,
    ).describe()
    raiz = analizar(respuesta.text)
    assert raiz.texto() == esperado
    # El aviso de convenio nuevo sale cuando el vigente ya ha cambiado en la pantalla (E-20): el
    # lienzo lo lee para recalcular.
    assert "hx-trigger" not in respuesta.headers
    assert respuesta.headers["hx-trigger-after-settle"] == "convenios-cambiados"
    vigente = por_id(raiz, "convenio-vigente")
    assert vigente.get("hx-swap-oob") == "true"
    assert {str(n.get("name")): n.get("value") for n in vigente.buscar(lambda n: n.etiqueta == "input")} == {
        "baseVarianza": "poblacional",
        "tipoCuartil": "6",
        "reglaIntervalos": "freedman_diaconis",
        "criterioAtipicos": "desactivado",
        "decimales": "2",
        "numeroClases": "",
        "amplitud": "",
        "limiteInferior": "",
    }  # fmt: skip


_CONVENIO_MANUAL = {
    "baseVarianza": "muestral",
    "tipoCuartil": "7",
    "reglaIntervalos": "manual",
    "criterioAtipicos": "1.5_ric",
    "decimales": "3",
}


def test_la_regla_manual_sin_intervalos_lo_dice_y_no_cambia_el_convenio(
    cliente: TestClient,
) -> None:
    """Tabla 17: la regla manual necesita el número de clases, la amplitud o el límite inferior."""
    respuesta = cliente.get("/fragmentos/convenio", params=_CONVENIO_MANUAL)
    assert respuesta.status_code == 200
    assert "hx-trigger-after-settle" not in respuesta.headers
    assert respuesta.headers["hx-reswap"] == "none"
    raiz = analizar(respuesta.text)
    aviso = por_id(raiz, "convenio-aviso")
    assert aviso.get("hx-swap-oob") == "innerHTML"
    assert text("validacion", "intervalos_requeridos") in aviso.texto()
    assert raiz.buscar(lambda n: n.get("id") == "convenio-vigente") == []


@pytest.mark.parametrize(
    ("campos", "detalle"),
    [
        (
            {"numeroClases": "5", "amplitud": "12,5", "limiteInferior": ""},
            [_t("intervalos_clases", clases=5), _t("intervalos_de_amplitud", amplitud="12.5")],
        ),
        ({"limiteInferior": "10,5"}, [_t("intervalos_desde", limite="10.5")]),
        (
            {"numeroClases": "4", "limiteInferior": "-2"},
            [_t("intervalos_clases", clases=4), _t("intervalos_desde", limite="-2")],
        ),
    ],
    ids=["clases_y_amplitud", "solo_limite", "clases_y_limite"],
)
def test_la_regla_manual_con_sus_intervalos_se_resume_con_ellos(
    cliente: TestClient, campos: dict[str, str], detalle: list[str]
) -> None:
    """Solo lo fijado, en el orden de la interfaz de programación y con punto decimal."""
    respuesta = cliente.get("/fragmentos/convenio", params={**_CONVENIO_MANUAL, **campos})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["hx-trigger-after-settle"] == "convenios-cambiados"
    raiz = analizar(respuesta.text)
    assert por_id(raiz, "convenio-aviso").texto() == ""
    resumen = CalcOptions(binning_rule=BinningRule.MANUAL).describe()
    assert raiz.texto() == f"{resumen} · {', '.join(detalle)}"
    # El vigente guarda lo fijado, ya leído: con punto decimal y sin lo que se dejó vacío.
    vigente = por_id(raiz, "convenio-vigente")
    fijado = {
        str(n.get("name")): n.get("value") for n in vigente.buscar(lambda n: n.etiqueta == "input")
    }
    assert fijado["reglaIntervalos"] == "manual"
    assert {nombre: fijado[nombre] for nombre in ("numeroClases", "amplitud", "limiteInferior")} == {
        nombre: str(campos.get(nombre, "")).replace(",", ".")
        for nombre in ("numeroClases", "amplitud", "limiteInferior")
    }  # fmt: skip


@pytest.mark.parametrize(
    ("campos", "etiqueta", "mensaje"),
    [
        ({"numeroClases": "0"}, "intervalos_numero_clases", text("validacion", "greater_than_equal", ge=1)),
        ({"numeroClases": "2,5"}, "intervalos_numero_clases", text("validacion", "int_parsing")),
        ({"amplitud": "-3"}, "intervalos_amplitud", text("validacion", "greater_than", gt=0)),
        ({"limiteInferior": "diez"}, "intervalos_limite_inferior", text("validacion", "float_parsing")),
    ],
    ids=["clases_cero", "clases_decimales", "amplitud_negativa", "limite_texto"],
)  # fmt: skip
def test_un_intervalo_manual_imposible_lo_dice_en_su_campo(
    cliente: TestClient, campos: dict[str, str], etiqueta: str, mensaje: str
) -> None:
    """El campo y el motivo, con los límites escritos como números: «mayor que 0», no «0.0»."""
    respuesta = cliente.get("/fragmentos/convenio", params={**_CONVENIO_MANUAL, **campos})
    assert respuesta.status_code == 200
    assert "hx-trigger-after-settle" not in respuesta.headers
    raiz = analizar(respuesta.text)
    aviso = por_id(raiz, "convenio-aviso").texto()
    assert aviso == _t("intervalos_error", campo=_t(etiqueta), mensaje=mensaje)
    assert raiz.buscar(lambda n: n.get("id") == "convenio-vigente") == []


@pytest.mark.parametrize(
    "cambio",
    [{"decimales": "11"}, {"tipoCuartil": "5"}, {"baseVarianza": "otra"}, {"sobrante": "1"}],
    ids=["decimales", "cuartil", "varianza", "campo_no_declarado"],
)
def test_un_convenio_imposible_se_rechaza(cliente: TestClient, cambio: dict[str, str]) -> None:
    parametros = {
        "baseVarianza": "muestral",
        "tipoCuartil": "7",
        "reglaIntervalos": "potencia_2",
        "criterioAtipicos": "1.5_ric",
        "decimales": "3",
        **cambio,
    }
    assert cliente.get("/fragmentos/convenio", params=parametros).status_code == 422


def test_la_pantalla_no_forma_parte_del_contrato_de_la_interfaz(cliente: TestClient) -> None:
    """La especificación OpenAPI describe los doce endpoints de la Tabla 14 y nada más."""
    rutas = cliente.get("/api/v1/openapi.json").json()["paths"]
    assert all(ruta.startswith("/api/v1/") for ruta in rutas)


# ─────────────────────────────── lo que no se puede atender ───────────────────────────────

NAVEGADOR = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
"""Lo que envía un navegador al abrir una dirección."""


@pytest.mark.parametrize("cabeceras", [NAVEGADOR, {}], ids=["navegador", "sin_accept"])
def test_una_direccion_que_no_existe_abre_una_pagina_en_espanol_con_el_camino_de_vuelta(
    cliente: TestClient, cabeceras: dict[str, str]
) -> None:
    """RNF-USA-07 y RF-IUS-07: quien abre en el navegador una dirección que no existe lee una página
    en español con la causa y un enlace a la calculadora, no un cuerpo de error en JSON."""
    respuesta = cliente.get("/resultados-de-ayer", headers=cabeceras)
    assert respuesta.status_code == 404
    assert respuesta.headers["content-type"] == "text/html; charset=utf-8"
    assert "no-store" in respuesta.headers["cache-control"]
    raiz = analizar(respuesta.text)
    (html,) = raiz.buscar(lambda n: n.etiqueta == "html")
    assert html.get("lang") == "es"
    (titulo,) = raiz.buscar(lambda n: n.etiqueta == "title")
    assert titulo.texto() == _t("titulo")
    (principal,) = raiz.buscar(lambda n: n.etiqueta == "main")
    (encabezado,) = raiz.buscar(lambda n: n.etiqueta == "h1")
    assert encabezado.texto() == _t("no_encontrada_titulo")
    assert _t("no_encontrada_causa") in principal.texto()
    enlaces = principal.buscar(lambda n: n.etiqueta == "a" and n.get("href") == "/")
    assert [nombre_accesible(raiz, enlace) for enlace in enlaces] == [_t("no_encontrada_volver")]
    en_linea = [n for n in raiz.buscar(lambda n: n.etiqueta == "script") if not n.get("src")]
    assert en_linea == []


@pytest.mark.parametrize(
    ("metodo", "ruta", "cabeceras"),
    [
        ("GET", "/api/v1/no-existe", NAVEGADOR),
        ("GET", "/api/v1/datasets/6650a1b2c3d4e5f6a7b8c9d0/otra", NAVEGADOR),
        ("GET", "/api", NAVEGADOR),
        ("GET", "/api/v2/datasets", NAVEGADOR),
        ("GET", "/fragmentos/no-existe", {**NAVEGADOR, "HX-Request": "true"}),
        ("POST", "/no-existe", NAVEGADOR),
    ],
    ids=[
        "interfaz",
        "interfaz_anidada",
        "raiz_de_la_interfaz",
        "otra_version",
        "fragmento",
        "envio",
    ],
)
def test_la_interfaz_los_fragmentos_y_los_envios_siguen_respondiendo_en_json(
    cliente: TestClient, metodo: str, ruta: str, cabeceras: dict[str, str]
) -> None:
    """RF-API-03: la página es para quien abre una dirección en el navegador; lo demás lo lee un
    programa o el script de la pantalla, que esperan el cuerpo de error común."""
    respuesta = cliente.request(metodo, ruta, headers=cabeceras)
    assert respuesta.status_code == 404
    assert respuesta.headers["content-type"] == "application/json"
    assert respuesta.json()["codigo"] == "no_encontrado"


@pytest.mark.parametrize(
    ("ruta", "datos", "ubicacion", "tipo"),
    [
        ("/fragmentos/rejilla/ejemplo", {"ejemplo": "anexo_b9"}, ["body", "ejemplo"], "ejemplo_inexistente"),
        ("/fragmentos/rejilla/importacion", {"archivo": "notas.csv"}, ["body", "archivo"], "archivo_no_adjunto"),
        ("/fragmentos/tarjetas/cerrar", {"receta": "{}"}, ["body", "receta"], "receta_no_valida"),
    ],
    ids=["ejemplo_que_no_existe", "archivo_como_texto", "receta_ilegible"],
)  # fmt: skip
def test_lo_que_la_pantalla_nunca_envia_se_rechaza_con_su_causa_y_su_accion(
    cliente: TestClient, ruta: str, datos: dict[str, str], ubicacion: list[str], tipo: str
) -> None:
    """Una página de una versión anterior, o manipulada, no recibe «El valor no es válido»: la causa
    y qué hacer, que casi siempre es recargar la página."""
    respuesta = cliente.post(ruta, data=datos, headers={"HX-Request": "true"})
    assert respuesta.status_code == 422, respuesta.text
    (detalle,) = [d for d in respuesta.json()["detalles"] if d["ubicacion"] == ubicacion]
    assert (detalle["tipo"], detalle["mensaje"]) == (tipo, text("validacion", tipo))


# ─────────────────────────────── las plantillas ───────────────────────────────

_JINJA = re.compile(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", re.DOTALL)
_ATRIBUTOS_LEGIBLES = {"aria-label", "aria-description", "title", "alt", "placeholder"}


def test_hay_plantillas() -> None:
    assert {p.name for p in PLANTILLAS} >= {"base.html", "pantalla.html"}


@pytest.mark.parametrize("plantilla", PLANTILLAS, ids=[p.name for p in PLANTILLAS])
def test_ninguna_plantilla_incrusta_textos(plantilla: Path) -> None:
    """RNF-I18N-01: todo texto visible o leído por un lector de pantalla sale de ``es.toml``."""
    arbol = analizar(_JINJA.sub("", plantilla.read_text(encoding="utf-8")))
    textos = [
        parte.strip()
        for nodo in [arbol, *arbol.elementos()]
        if nodo.etiqueta not in {"script", "style"}
        for parte in nodo.hijos
        if isinstance(parte, str) and re.search(r"[^\W\d_]", parte)
    ]
    assert textos == []
    atributos = [
        (nodo.etiqueta, nombre, valor)
        for nodo in arbol.elementos()
        for nombre, valor in nodo.atributos.items()
        if nombre in _ATRIBUTOS_LEGIBLES and valor and re.search(r"[^\W\d_]", valor)
    ]
    assert atributos == []


@pytest.mark.parametrize("plantilla", PLANTILLAS, ids=[p.name for p in PLANTILLAS])
def test_ninguna_plantilla_calcula(plantilla: Path) -> None:
    """El E-17: si hace falta aritmética, el cálculo va en el núcleo."""
    for bloque in re.findall(
        r"\{\{(.*?)\}\}|\{%(.*?)%\}", plantilla.read_text(encoding="utf-8"), re.DOTALL
    ):
        codigo = "".join(bloque).strip("-+ \n")
        sin_cadenas = re.sub(r"'[^']*'|\"[^\"]*\"", "''", codigo)
        assert not re.search(
            r"[+*/%]|(?<![\w])-(?![\w])|\|\s*(sum|round|abs|float|int)\b", sin_cadenas
        ), (
            plantilla.name,
            codigo,
        )


@pytest.mark.parametrize("plantilla", PLANTILLAS, ids=[p.name for p in PLANTILLAS])
def test_ninguna_plantilla_lleva_codigo_ni_estilos_en_linea(plantilla: Path) -> None:
    """RF-COM-03: preparadas para una política de seguridad de contenidos sin ``unsafe-inline``."""
    arbol = analizar(plantilla.read_text(encoding="utf-8"))
    for nodo in arbol.elementos():
        assert nodo.etiqueta != "style", plantilla.name
        if nodo.etiqueta == "script":
            assert nodo.get("src") and not nodo.texto(), plantilla.name
        for nombre, valor in nodo.atributos.items():
            assert nombre != "style" and not nombre.startswith(("on", "hx-on")), (
                plantilla.name,
                nombre,
            )
            assert not str(valor or "").strip().lower().startswith("javascript:"), plantilla.name
