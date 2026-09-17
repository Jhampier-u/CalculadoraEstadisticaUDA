"""El formulario del módulo «Tamaño de muestra» en la zona D, sin base de datos (CU-07, RF-MUE-09).

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX: elige el módulo en la
zona C, escribe en el formulario y, con cada cambio, pide la zona D con lo escrito y lee el HTML
que vuelve. El módulo no necesita datos, sesión ni MongoDB, así que la aplicación arranca sin ella.

- Los campos son los del contrato de ``POST /api/v1/sample-size``: parámetro, nivel de confianza
  (los seis de RF-MUE-02 y otro libre), margen de error o tamaño disponible (CU-07 2a), proporción
  con 0.5 propuesto (RF-MUE-08) o desviación típica, y población opcional.
- Cada error se dice junto a su campo, con el mensaje que da la interfaz de programación para el
  mismo dato (RF-IUS-07, CU-07 E1). Hasta que no falta nada, no se ofrece calcular.
- Controles nativos con nombre, en grupos con leyenda (WCAG 2.2, RNF-USA-05).

Las tarjetas que añade «Calcular» se prueban sobre MongoDB en ``test_rutas_muestreo_pantalla.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.resources import text
from app.services.health import DependencyCheck
from app.sessions import SESSION_COOKIE
from arbol_html import Nodo, analizar, nombre_accesible, por_id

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

HX = {"HX-Request": "true"}
CALCULAR = "/fragmentos/tarjetas"
M1 = {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}  # fmt: skip
M3 = {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15}  # fmt: skip
M5 = {"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95, "tamanoMuestra": 384, "proporcion": 0.5}  # fmt: skip


async def _responde() -> None:
    return None


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    """Sin MongoDB: el formulario del muestreo no la necesita."""
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _zona_d(cliente: TestClient, **campos: Any) -> tuple[Any, Nodo]:
    respuesta = cliente.post("/fragmentos/variables", data={"modulo": "muestra", **campos}, headers=HX)  # fmt: skip
    assert respuesta.status_code == 200, respuesta.text
    return respuesta, analizar(respuesta.text)


def _formulario(raiz: Nodo) -> Nodo:
    return por_id(raiz, "seleccion")


def _controles(raiz: Nodo, nombre: str) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta == "input" and n.get("name") == nombre)


def _control(raiz: Nodo, nombre: str) -> Nodo:
    (control,) = [c for c in _controles(raiz, nombre) if c.get("type") != "hidden"]
    return control


def _descripciones(raiz: Nodo, control: Nodo) -> list[str]:
    return [por_id(raiz, i).texto() for i in str(control.get("aria-describedby")).split()]


def _calcular(raiz: Nodo) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta == "button" and n.get("hx-post") == CALCULAR)


def _pistas(raiz: Nodo) -> list[str]:
    return [n.texto() for n in raiz.buscar(lambda n: "seleccion__pista" in str(n.get("class")))]


def _enviado(formulario: Nodo) -> dict[str, list[str]]:
    """Lo que envía el formulario: sus campos de texto y ocultos, y las opciones marcadas."""
    campos: dict[str, list[str]] = {}
    for control in formulario.buscar(lambda n: n.etiqueta == "input" and n.get("name") is not None):
        if control.get("type") == "radio" and "checked" not in control.atributos:
            continue
        campos.setdefault(str(control.get("name")), []).append(str(control.get("value") or ""))
    return campos


def _cambiar(cliente: TestClient, raiz: Nodo, **cambios: str) -> tuple[Any, Nodo]:
    """Lo que hace HTMX con un cambio en el formulario: lo pide entero, con lo nuevo escrito."""
    return _zona_d(cliente, **{**_enviado(_formulario(raiz)), **cambios})


def _mensaje_de_la_api(cliente: TestClient, peticion: dict[str, Any], campo: str) -> str:
    respuesta = cliente.post("/api/v1/sample-size", json=peticion)
    assert respuesta.status_code == 422, respuesta.text
    (mensaje,) = [d["mensaje"] for d in respuesta.json()["detalles"] if d["ubicacion"] == ["body", campo]]  # fmt: skip
    return str(mensaje)


# ─────────────────────────────── el formulario ───────────────────────────────


def test_el_modulo_ofrece_su_formulario_sin_datos_ni_sesion(cliente: TestClient) -> None:
    """RF-MUE-09 y CU-07 pasos 1 a 5, con lo que propone el sistema: una proporción, al 95 %, con
    p = 0.5 (RF-MUE-08), y la población opcional."""
    respuesta, raiz = _zona_d(cliente)
    assert "set-cookie" not in respuesta.headers
    assert _t("modulo_muestra_ayuda") in raiz.texto() and _t("variables_muestra") in raiz.texto()
    formulario = _formulario(raiz)
    assert (
        formulario.etiqueta,
        formulario.get("hx-post"),
        formulario.get("hx-trigger"),
        formulario.get("hx-target"),
        formulario.get("hx-sync"),
        formulario.get("hx-include"),
    ) == (
        "form",
        "/fragmentos/variables",
        "change",
        "#variables-contenido",
        "#variables-contenido:replace",
        "#zona-modulos input[name='modulo']:checked",
    )
    radios = {
        nombre: [(c.get("value"), "checked" in c.atributos) for c in _controles(raiz, nombre)]
        for nombre in ("calculo", "parametro", "nivelConfianza")
    }
    assert radios == {
        "calculo": [("tamano_muestra", True), ("margen_error", False)],
        "parametro": [("proporcion", True), ("media", False)],
        "nivelConfianza": [
            ("80", False), ("85", False), ("90", False), ("95", True), ("98", False), ("99", False),
            ("otro", False),
        ],
    }  # fmt: skip
    assert [nombre_accesible(raiz, c) for c in _controles(raiz, "nivelConfianza")] == [
        *(_t("muestra_confianza_nivel", nivel=nivel) for nivel in ("80", "85", "90", "95", "98", "99")),
        _t("muestra_confianza_otro"),
    ]  # fmt: skip
    textos = raiz.buscar(lambda n: n.etiqueta == "input" and n.get("type") is None)
    assert [(c.get("name"), c.get("value")) for c in textos] == [
        ("margenError", ""),
        ("proporcion", "0.5"),
        ("tamanoPoblacion", ""),
    ]
    assert [nombre_accesible(raiz, c) for c in textos] == [
        _t("muestra_campo_margen"),
        _t("muestra_campo_proporcion"),
        _t("muestra_campo_poblacion"),
    ]
    assert [c.get("inputmode") for c in textos] == ["decimal", "decimal", "numeric"]
    assert _descripciones(raiz, textos[1]) == [_t("muestra_proporcion_ayuda", propuesta="0.5")]
    # Lo que falta se pide, sin darlo por error, y hasta tenerlo no se ofrece calcular.
    assert [c.get("aria-invalid") for c in textos] == [None, None, None]
    assert _pistas(raiz) == [_t("muestra_falta_margen")]
    assert _calcular(raiz) == []


def test_los_grupos_tienen_leyenda_y_cada_control_su_nombre(cliente: TestClient) -> None:
    """WCAG 2.2, criterios 1.3.1, 2.4.3 y 4.1.2: fieldset con legend y ningún tabindex."""
    _, raiz = _zona_d(cliente, nivelConfianza="otro", calculo="margen_error", parametro="media")
    formulario = _formulario(raiz)
    leyendas = [
        grupo.buscar(lambda n: n.etiqueta == "legend")[0].texto()
        for grupo in formulario.buscar(lambda n: n.etiqueta == "fieldset")
    ]
    assert leyendas == [
        _t("muestra_calculo"),
        _t("muestra_parametro_leyenda"),
        _t("muestra_confianza_leyenda"),
        _t("muestra_datos_leyenda"),
    ]
    controles = formulario.buscar(
        lambda n: n.etiqueta in {"input", "select", "button"} and n.get("type") != "hidden"
    )
    assert [c.atributos for c in controles if not nombre_accesible(raiz, c)] == []
    assert [n.atributos for n in formulario.elementos() if n.get("tabindex") is not None] == []
    ids = [n.get("id") for n in raiz.elementos() if n.get("id")]
    assert len(ids) == len(set(ids))


def test_con_el_margen_escrito_se_ofrece_calcular_como_en_los_demas_modulos(
    cliente: TestClient,
) -> None:
    """CU-07 paso 6: «Calcular» añade la tarjeta al lienzo con el convenio vigente, en la misma cola
    que las demás peticiones del lienzo (E-20)."""
    _, raiz = _zona_d(cliente)
    _, raiz = _cambiar(cliente, raiz, margenError="0,05")
    assert _control(raiz, "margenError").get("value") == "0,05"
    assert _pistas(raiz) == []
    (calcular,) = _calcular(raiz)
    assert (calcular.texto(), calcular.get("type")) == (_t("calcular"), "button")
    assert (
        calcular.get("hx-include"),
        calcular.get("hx-target"),
        calcular.get("hx-swap"),
        calcular.get("hx-sync"),
        calcular.get("hx-indicator"),
    ) == (
        "#seleccion, #zona-modulos input[name='modulo']:checked, #convenio-vigente, #tarjetas input[name='receta']",
        "#tarjetas",
        "afterbegin show:#zona-resultados:top",
        "#zona-resultados:queue all",
        "#seleccion-progreso, #lienzo-progreso",
    )  # fmt: skip
    assert "progreso" in str(por_id(raiz, "seleccion-progreso").get("class")).split()
    # Visto en el navegador con el teclado: desde el último campo, Tab lleva a «Calcular», y el cambio
    # de ese campo vuelve a pintar el formulario. HTMX devuelve el foco al elemento con el mismo
    # identificador; sin él, el foco se perdía al principio del documento.
    assert calcular.get("id") == "seleccion-calcular"


def test_la_media_pide_la_desviacion_tipica_y_el_calculo_inverso_el_tamano_disponible(
    cliente: TestClient,
) -> None:
    """CU-07 paso 4 y flujo 2a."""
    _, raiz = _zona_d(cliente, parametro="media", margenError="2")
    textos = raiz.buscar(lambda n: n.etiqueta == "input" and n.get("type") is None)
    assert [c.get("name") for c in textos] == ["margenError", "desviacionTipica", "tamanoPoblacion"]
    assert _descripciones(raiz, _control(raiz, "margenError")) == [_t("muestra_margen_ayuda_media")]
    assert _pistas(raiz) == [_t("muestra_falta_desviacion")]

    _, raiz = _zona_d(cliente, calculo="margen_error")
    tamano = _control(raiz, "tamanoMuestra")
    assert (nombre_accesible(raiz, tamano), tamano.get("inputmode")) == (
        _t("muestra_campo_tamano"),
        "numeric",
    )
    assert _controles(raiz, "margenError") == []
    assert _pistas(raiz) == [_t("muestra_falta_tamano")]
    _, raiz = _cambiar(cliente, raiz, tamanoMuestra="384")
    assert len(_calcular(raiz)) == 1


def test_otro_nivel_de_confianza_abre_su_campo_con_el_rango_admitido(cliente: TestClient) -> None:
    """RF-MUE-02: además de los seis niveles, un valor arbitrario entre 50 % y 99.9 %."""
    _, raiz = _zona_d(cliente, margenError="0.05")
    assert _controles(raiz, "nivelConfianzaOtro") == []
    _, raiz = _cambiar(cliente, raiz, nivelConfianza="otro")
    otro = _control(raiz, "nivelConfianzaOtro")
    assert nombre_accesible(raiz, otro) == _t("muestra_confianza_otro_campo")
    assert _descripciones(raiz, otro) == [_t("muestra_confianza_otro_ayuda", minimo=50, maximo=99.9)]  # fmt: skip
    (grupo,) = [n for n in otro.ancestros() if n.etiqueta == "fieldset"]
    assert grupo.buscar(lambda n: n.etiqueta == "legend")[0].texto() == _t("muestra_confianza_leyenda")  # fmt: skip
    assert (_pistas(raiz), _calcular(raiz)) == ([_t("muestra_falta_confianza")], [])
    _, raiz = _cambiar(cliente, raiz, nivelConfianzaOtro="99,9")
    assert (_control(raiz, "nivelConfianzaOtro").get("aria-invalid"), len(_calcular(raiz))) == (None, 1)  # fmt: skip


@pytest.mark.parametrize(
    ("campos", "campo", "peticion", "en_la_api"),
    [
        ({"margenError": "0"}, "margenError", {**M1, "margenError": 0.0}, "margenError"),
        ({"margenError": "-0,05"}, "margenError", {**M1, "margenError": -0.05}, "margenError"),
        ({"parametro": "media", "margenError": "0", "desviacionTipica": "15"}, "margenError", {**M3, "margenError": 0.0}, "margenError"),
        ({"margenError": "0.05", "proporcion": "1"}, "proporcion", {**M1, "proporcion": 1.0}, "proporcion"),
        ({"parametro": "media", "margenError": "2", "desviacionTipica": "-15"}, "desviacionTipica", {**M3, "desviacionTipica": -15.0}, "desviacionTipica"),
        ({"margenError": "0.05", "tamanoPoblacion": "1"}, "tamanoPoblacion", {**M1, "tamanoPoblacion": 1}, "tamanoPoblacion"),
        ({"calculo": "margen_error", "tamanoMuestra": "9000", "tamanoPoblacion": "8500"}, "tamanoMuestra", {**M5, "tamanoMuestra": 9000, "tamanoPoblacion": 8500}, "tamanoMuestra"),
        ({"margenError": "0.05", "nivelConfianza": "otro", "nivelConfianzaOtro": "100"}, "nivelConfianzaOtro", {**M1, "nivelConfianza": 1.0}, "nivelConfianza"),
    ],
    ids=["margen_cero", "margen_negativo", "margen_de_media_cero", "proporcion_uno", "desviacion_negativa", "poblacion_de_uno", "muestra_mayor_que_la_poblacion", "confianza_del_100"],
)  # fmt: skip
def test_cada_error_se_dice_junto_a_su_campo_como_en_la_interfaz_de_programacion(
    cliente: TestClient,
    campos: dict[str, str],
    campo: str,
    peticion: dict[str, Any],
    en_la_api: str,
) -> None:
    """RF-IUS-07 y CU-07 E1: el campo se marca inválido y su descripción dice por qué, con el rango
    admisible, antes de la ayuda de cómo escribirlo. Los rangos y los mensajes son los de
    ``POST /api/v1/sample-size``; el del nivel de confianza, en tanto por ciento, como se escribe."""
    _, raiz = _zona_d(cliente, **campos)
    control = _control(raiz, campo)
    assert control.get("aria-invalid") == "true"
    error, ayuda = _descripciones(raiz, control)
    esperado = _mensaje_de_la_api(cliente, peticion, en_la_api)
    if campo == "nivelConfianzaOtro":
        assert esperado == text("validacion", "fuera_de_rango_cerrado", minimo=0.5, maximo=0.999)
        esperado = text("validacion", "fuera_de_rango_cerrado", minimo=50, maximo=99.9)
    assert error == esperado
    assert ayuda and ayuda != error
    # El error queda junto a su campo: en el mismo bloque, justo detrás.
    (bloque,) = [n for n in control.ancestros() if "campo" in str(n.get("class")).split()]
    assert por_id(raiz, str(control.get("aria-describedby")).split()[0]) in bloque.elementos()
    assert (
        raiz.buscar(lambda n: n.get("aria-invalid") == "true") == [control]
        and _calcular(raiz) == []
        and _pistas(raiz) == [_t("muestra_corrija")]
    )


def test_el_margen_cero_dice_el_rango_admisible_con_sus_palabras(cliente: TestClient) -> None:
    """CU-07 E1, tal como lo lee el usuario."""
    _, raiz = _zona_d(cliente, margenError="0")
    assert _descripciones(raiz, _control(raiz, "margenError"))[0] == (
        "Debe estar entre 0 y 1, sin incluirlos."
    )


@pytest.mark.parametrize(
    ("campos", "campo", "tipo"),
    [
        ({"margenError": "cinco"}, "margenError", "float_parsing"),
        ({"margenError": "0.05", "tamanoPoblacion": "8,5"}, "tamanoPoblacion", "int_parsing"),
        ({"calculo": "margen_error", "tamanoMuestra": "38.4"}, "tamanoMuestra", "int_parsing"),
    ],
    ids=["margen_texto", "poblacion_decimal", "muestra_decimal"],
)
def test_lo_que_no_es_un_numero_se_dice_junto_a_su_campo(
    cliente: TestClient, campos: dict[str, str], campo: str, tipo: str
) -> None:
    _, raiz = _zona_d(cliente, **campos)
    control = _control(raiz, campo)
    assert control.get("aria-invalid") == "true"
    assert _descripciones(raiz, control)[0] == text("validacion", tipo)
    assert control.get("value") == campos[campo]


def test_lo_escrito_se_conserva_al_cambiar_de_parametro_y_de_calculo(cliente: TestClient) -> None:
    """Lo escrito en un campo que deja de intervenir vuelve a su campo cuando interviene otra vez."""
    _, raiz = _zona_d(cliente, margenError="0.05", proporcion="0.3", tamanoPoblacion="8500")
    _, raiz = _cambiar(cliente, raiz, parametro="media")
    ocultos = {
        str(n.get("name")): n.get("value")
        for n in raiz.buscar(lambda n: n.etiqueta == "input" and n.get("type") == "hidden")
    }
    assert ocultos == {"proporcion": "0.3"}
    _, raiz = _cambiar(cliente, raiz, desviacionTipica="15", calculo="margen_error")
    _, raiz = _cambiar(cliente, raiz, parametro="proporcion", calculo="tamano_muestra")
    assert [
        (c.get("name"), c.get("value"))
        for c in raiz.buscar(lambda n: n.etiqueta == "input" and n.get("type") is None)
    ] == [("margenError", "0.05"), ("proporcion", "0.3"), ("tamanoPoblacion", "8500")]
    assert _control(raiz, "margenError").get("aria-invalid") is None


def test_lo_escrito_se_conserva_al_cambiar_de_modulo_aunque_no_haya_datos(
    cliente: TestClient,
) -> None:
    """Tabla 13, zona C: cambiar de módulo conserva lo elegido. Sin datos, la zona D de los demás
    módulos no tiene selección que pintar, pero guarda lo escrito en el muestreo."""
    _, raiz = _zona_d(cliente, margenError="0.05", nivelConfianza="99", tamanoPoblacion="8500")
    enviado = _enviado(_formulario(raiz))
    otro = cliente.post(
        "/fragmentos/variables", data={**enviado, "modulo": "descriptivos"}, headers=HX
    )
    assert otro.status_code == 200
    raiz_otro = analizar(otro.text)
    assert _t("variables_vacio") in raiz_otro.texto()
    oculto = _formulario(raiz_otro)
    assert "hidden" in oculto.atributos
    _, vuelta = _zona_d(cliente, **_enviado(oculto))
    assert _control(vuelta, "margenError").get("value") == "0.05"
    assert _control(vuelta, "tamanoPoblacion").get("value") == "8500"
    assert [c.get("value") for c in _controles(vuelta, "nivelConfianza") if "checked" in c.atributos] == ["99"]  # fmt: skip


def test_el_formulario_se_sirve_aunque_la_base_de_datos_no_responda(cliente: TestClient) -> None:
    """RF-MUE-09: con una proporción, el módulo no lee nada de la sesión, ni siquiera cuando la hay."""
    cliente.cookies.set(SESSION_COOKIE, "a" * 43)
    try:
        _, raiz = _zona_d(cliente, margenError="0.05")
        assert _t("variables_sin_base_de_datos") not in raiz.texto()
        assert len(_calcular(raiz)) == 1
    finally:
        cliente.cookies.clear()


def test_con_la_media_y_sin_base_de_datos_el_formulario_funciona_sin_ofrecer_tomar_s(
    cliente: TestClient,
) -> None:
    """RF-MUE-09 y RF-MUE-10: con la media, la zona D lee la sesión para ofrecer tomar s de una
    variable cargada. Si la base de datos no responde, no ofrece nada y el formulario sigue igual; y
    si se pide tomarla, dice por qué no se ha podido, sin tocar lo escrito."""
    cliente.cookies.set(SESSION_COOKIE, "a" * 43)
    try:
        campos = {"parametro": "media", "margenError": "2", "desviacionTipica": "15"}
        _, raiz = _zona_d(cliente, **campos)
        assert raiz.buscar(lambda n: n.get("name") == "tomarDesviacion") == []
        assert _t("variables_sin_base_de_datos") not in raiz.texto()
        assert _control(raiz, "desviacionTipica").get("value") == "15"
        assert len(_calcular(raiz)) == 1
        vigente = {"baseVarianza": "muestral", "decimales": "3"}
        _, raiz = _zona_d(cliente, **campos, **vigente, tomarDesviacion="Puntaje")
        assert _control(raiz, "desviacionTipica").get("value") == "15"
        assert por_id(raiz, "seleccion-estado").texto() == _t("muestra_tomar_sin_datos")
    finally:
        cliente.cookies.clear()


def test_sin_base_de_datos_calcular_no_anade_la_tarjeta_y_lo_dice_como_en_los_demas_modulos(
    cliente: TestClient,
) -> None:
    """La tarjeta lleva la explicación con el nombre, la definición y la referencia que edita el
    administrador en el catálogo de la base de datos (RF-EXP-06). Si MongoDB no responde, el lienzo
    no añade nada y lo dice en su estado, como con las tarjetas de datos."""
    vigente = {"baseVarianza": "muestral", "tipoCuartil": "7", "reglaIntervalos": "potencia_2", "criterioAtipicos": "1.5_ric", "decimales": "3"}  # fmt: skip
    respuesta = cliente.post(
        CALCULAR, data={"modulo": "muestra", "margenError": "0.05", **vigente}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["hx-reswap"] == "none"
    assert analizar(respuesta.text).texto() == _t("lienzo_sin_base_de_datos")


def test_un_campo_con_un_valor_que_no_existe_se_rechaza(cliente: TestClient) -> None:
    for campos in ({"calculo": "censo"}, {"parametro": "mediana"}, {"nivelConfianza": "97"}):
        respuesta = cliente.post(
            "/fragmentos/variables", data={"modulo": "muestra", **campos}, headers=HX
        )
        assert respuesta.status_code == 422, campos
