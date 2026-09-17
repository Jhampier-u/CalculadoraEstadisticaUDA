"""Rejilla de datos de la zona B sobre MongoDB (E-18, RF-DAT-01 a RF-DAT-09, RF-IUS-02).

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX: envía formularios a
las rutas de ``/fragmentos/rejilla`` y lee el HTML que responden. La rejilla no valida nada
por su cuenta; lo que se comprueba es lo que el servidor guarda y lo que devuelve para
mostrar, y que ambas cosas coinciden con lo que da la interfaz de programación de la Tabla 14
sobre el mismo conjunto.

El criterio de cierre del E-18 se comprueba aquí sobre HTTP (pegar 24 filas, corregir una
escala y recargar sin perder nada) y en un navegador real, con el portapapeles y el teclado.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.resources import anexo_b, text
from app.sessions import SESSION_COOKIE
from arbol_html import Nodo, analizar, nombre_accesible, por_id

pytestmark = pytest.mark.integration

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 5000,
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
Json = dict[str, Any]
B1_TSV = "Puntaje\tFacultad\r\n" + "".join(
    f"{p}\t{f}\r\n" for p, f in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)
)
"""Lo que pone en el portapapeles una hoja de cálculo al copiar el encabezado y las 24 filas."""


def _ajustes(mongo_uri: str, nombre_base: str, **cambios: object) -> Settings:
    return Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base, **cambios}
    )


@pytest.fixture
def navegador(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base)),
        raise_server_exceptions=False,
        base_url="https://testserver",
    ) as cliente:
        yield cliente


@contextmanager
def _otra_sesion(cliente: TestClient) -> Iterator[TestClient]:
    guardada = cliente.cookies.get(SESSION_COOKIE)
    cliente.cookies.clear()
    try:
        yield cliente
    finally:
        cliente.cookies.clear()
        if guardada is not None:
            cliente.cookies.set(SESSION_COOKIE, guardada)


# ─────────────────────────────── cómo habla la pantalla ───────────────────────────────


class Rejilla:
    """La pantalla de un navegador: lo último que ha pintado de la rejilla y su estado."""

    def __init__(self, cliente: TestClient) -> None:
        self.cliente = cliente
        self.estado: dict[str, str] = {}
        self.raiz = self.recargar()

    def recargar(self) -> Nodo:
        respuesta = self.cliente.get("/")
        assert respuesta.status_code == 200, respuesta.text
        self.raiz = analizar(respuesta.text)
        self._leer_estado(self.raiz)
        return self.raiz

    def _leer_estado(self, raiz: Nodo) -> None:
        estados = raiz.buscar(lambda n: n.get("id") == "rejilla-estado")
        if estados:
            (estado,) = estados
            self.estado = {
                str(n.get("name")): str(n.get("value") or "")
                for n in estado.buscar(lambda n: n.etiqueta == "input")
            }

    def enviar(self, ruta: str, **campos: Any) -> Any:
        datos: dict[str, Any] = {**self.estado, **campos}
        respuesta = self.cliente.post(ruta, data=datos, headers=HX)
        self._leer_estado(analizar(respuesta.text))
        return respuesta

    def celda(self, fila: int, columna: int, valor: str) -> Any:
        return self.enviar("/fragmentos/rejilla/celda", fila=fila, columna=columna, valor=valor)

    def pegar(self, texto: str, *, fila: int = 1, columna: int = 1, destino: str = "datos") -> Any:
        return self.enviar(
            "/fragmentos/rejilla/pegado", fila=fila, columna=columna, destino=destino, texto=texto
        )

    def conjunto(self) -> Json:
        """El conjunto de la rejilla, leído por la interfaz de programación (Tabla 14)."""
        identificador = por_id(self.recargar(), "rejilla-estado").get("data-conjunto")
        assert identificador, "la rejilla no tiene conjunto"
        respuesta = self.cliente.get(f"/api/v1/datasets/{identificador}")
        assert respuesta.status_code == 200, respuesta.text
        conjunto: Json = respuesta.json()
        return conjunto


def _valores(raiz: Nodo) -> list[list[str]]:
    """Los valores de las celdas de datos pintadas, fila a fila."""
    filas: dict[int, list[str]] = {}
    for celda in raiz.buscar(lambda n: n.etiqueta == "input" and "celda" in str(n.get("class"))):
        filas.setdefault(int(str(celda.get("data-y"))), []).append(str(celda.get("value") or ""))
    return [filas[fila] for fila in sorted(filas)]


def _nombres(raiz: Nodo) -> list[str]:
    return [
        str(n.get("value") or "")
        for n in raiz.buscar(
            lambda n: n.etiqueta == "input" and "rejilla__nombre" in str(n.get("class"))
        )
    ]


def _escalas(raiz: Nodo) -> list[str]:
    elegidas = []
    for escala in raiz.buscar(
        lambda n: n.etiqueta == "select" and "rejilla__escala" in str(n.get("class"))
    ):
        opciones = escala.buscar(lambda n: n.etiqueta == "option" and "selected" in n.atributos)
        elegidas.append(str(opciones[0].get("value")) if opciones else "")
    return elegidas


def _formulario(raiz: Nodo) -> tuple[str, dict[str, Any]]:
    """La acción y los campos ocultos del único formulario de confirmación de un panel."""
    (formulario,) = raiz.buscar(lambda n: n.etiqueta == "form")
    campos: dict[str, Any] = {}
    for campo in formulario.buscar(lambda n: n.etiqueta in {"input", "textarea"}):
        nombre, valor = str(campo.get("name")), campo.get("value") or campo.texto()
        if nombre in campos:
            campos[nombre] = [
                *([campos[nombre]] if isinstance(campos[nombre], str) else campos[nombre]),
                valor,
            ]
        else:
            campos[nombre] = valor
    return str(formulario.get("hx-post")), campos


def _mensaje(raiz: Nodo) -> str:
    return por_id(raiz, "rejilla-mensaje").texto()


def _variable(conjunto: Json, nombre: str) -> Json:
    variables: list[Json] = [v for v in conjunto["variables"] if v["nombre"] == nombre]
    (variable,) = variables
    return variable


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


# ─────────────────────────────── cargar y recargar ───────────────────────────────


def test_sin_sesion_la_pantalla_muestra_la_rejilla_vacia_y_no_crea_nada(
    navegador: TestClient,
) -> None:
    """RF-DAT-01: 30 filas y 8 columnas al iniciar. Mirar no crea sesión ni datos."""
    respuesta = navegador.get("/")
    assert respuesta.status_code == 200
    assert SESSION_COOKIE not in respuesta.cookies
    raiz = analizar(respuesta.text)
    assert len(_valores(raiz)) == 30
    assert all(len(fila) == 8 and set(fila) == {""} for fila in _valores(raiz))
    assert _nombres(raiz) == [""] * 8
    assert _escalas(raiz) == [""] * 8
    assert not por_id(raiz, "rejilla-estado").get("data-conjunto")


def test_escribir_una_celda_crea_la_sesion_y_el_conjunto_y_sobrevive_a_la_recarga(
    navegador: TestClient,
) -> None:
    """RF-DAT-02 y RF-DAT-09: lo escrito se guarda al instante y sigue ahí al recargar."""
    rejilla = Rejilla(navegador)
    respuesta = rejilla.celda(1, 1, "62")
    assert respuesta.status_code == 200, respuesta.text
    assert SESSION_COOKIE in respuesta.cookies
    enviada = por_id(analizar(respuesta.text), "t-1-1")
    assert enviada.get("hx-swap-oob") == "true"
    assert por_id(enviada, "c-1-1").get("value") == "62"

    raiz = rejilla.recargar()
    assert _valores(raiz)[0][:2] == ["62", ""]
    assert _nombres(raiz)[:2] == [text("importacion", "columna_sin_nombre", numero=1), ""]
    assert _escalas(raiz)[:2] == ["metrica", ""]

    conjunto = rejilla.conjunto()
    assert (conjunto["origen"], conjunto["nFilas"], conjunto["filas"]) == ("manual", 1, [[62]])


def test_criterio_de_cierre_pegar_24_filas_corregir_una_escala_y_recargar_sin_perder_nada(
    navegador: TestClient,
) -> None:
    """El criterio de cierre del E-18, sobre HTTP."""
    rejilla = Rejilla(navegador)
    pegado = rejilla.pegar(B1_TSV, destino="nombres")
    assert pegado.status_code == 200, pegado.text
    raiz = analizar(pegado.text)
    assert raiz.buscar(lambda n: n.get("id") == "rejilla")
    assert _nombres(raiz)[:3] == ["Puntaje", "Facultad", ""]
    assert _escalas(raiz)[:3] == ["metrica", "nominal", ""]
    assert [fila[:2] for fila in _valores(raiz)[:24]] == [
        [str(p), f] for p, f in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)
    ]
    assert _t("rejilla_pegado", filas=24, columnas=2) in _mensaje(raiz)

    corregida = rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="nominal")
    assert corregida.status_code == 200, corregida.text
    assert _escalas(analizar(corregida.text))[:1] == ["nominal"]

    raiz = rejilla.recargar()
    assert len(_valores(raiz)) == 30
    assert _nombres(raiz)[:2] == ["Puntaje", "Facultad"]
    assert _escalas(raiz)[:2] == ["nominal", "nominal"]
    assert [fila[:2] for fila in _valores(raiz)[:24]] == [
        [str(p), f] for p, f in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)
    ]

    conjunto = rejilla.conjunto()
    assert (conjunto["nFilas"], conjunto["nColumnas"]) == (24, 2)
    puntaje, facultad = _variable(conjunto, "Puntaje"), _variable(conjunto, "Facultad")
    assert (
        puntaje["escala"],
        puntaje["escalaInferida"],
        puntaje["nValido"],
        puntaje["nOmitido"],
    ) == (
        "nominal",
        False,
        24,
        0,
    )
    assert (facultad["escala"], facultad["escalaInferida"], facultad["nCategorias"]) == (
        "nominal",
        True,
        5,
    )
    assert conjunto["filas"] == [
        [str(p), f] for p, f in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, strict=True)
    ]


def test_otra_sesion_no_ve_la_rejilla(navegador: TestClient) -> None:
    """RF-SES-10: la rejilla es la de la sesión que la escribió."""
    Rejilla(navegador).pegar(B1_TSV, destino="nombres")
    with _otra_sesion(navegador) as otra:
        raiz = Rejilla(otra).raiz
        assert {valor for fila in _valores(raiz) for valor in fila} == {""}


# ─────────────────────────────── celdas ───────────────────────────────


def test_la_coma_decimal_se_normaliza_al_punto(navegador: TestClient) -> None:
    """RF-DAT-05: lo que muestra la celda y lo que da la interfaz de programación."""
    rejilla = Rejilla(navegador)
    respuesta = rejilla.celda(1, 1, "74,5")
    assert por_id(analizar(respuesta.text), "c-1-1").get("value") == "74.5"
    assert rejilla.conjunto()["filas"] == [[74.5]]


def test_una_celda_vacia_es_un_valor_ausente_nunca_un_cero(navegador: TestClient) -> None:
    """RF-DAT-06."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    rejilla.celda(3, 1, "")
    conjunto = rejilla.conjunto()
    assert conjunto["filas"][2] == [None, "Ciencia y Tecnología"]
    puntaje = _variable(conjunto, "Puntaje")
    assert (puntaje["nValido"], puntaje["nOmitido"]) == (23, 1)


def test_una_celda_incompatible_se_senala_con_su_motivo_sin_impedir_la_edicion(
    navegador: TestClient,
) -> None:
    """RF-DAT-07 y RNF-ACC-03: marca, estado inválido y motivo, no solo un color."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="nominal")
    rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="metrica")

    respuesta = rejilla.celda(9, 1, "n/d")
    assert respuesta.status_code == 200, respuesta.text
    raiz = rejilla.recargar()
    entrada = por_id(raiz, "c-9-1")
    assert entrada.get("value") == "n/d"
    assert entrada.get("aria-invalid") == "true"
    motivo = por_id(raiz, str(entrada.get("aria-describedby")))
    assert "n/d" in motivo.texto()
    assert "rejilla__celda--incompatible" in str(por_id(raiz, "t-9-1").get("class"))
    (incidencia,) = rejilla.conjunto()["incidencias"]
    assert (incidencia["fila"], incidencia["columna"], incidencia["tipo"]) == (
        9,
        "Puntaje",
        "no_numerico",
    )

    rejilla.celda(9, 1, "32")
    raiz = rejilla.recargar()
    assert por_id(raiz, "c-9-1").get("aria-invalid") is None
    assert rejilla.conjunto()["incidencias"] == []


def test_un_rechazo_que_solo_trae_su_mensaje_no_borra_la_rejilla_ni_el_panel(
    mongo_uri: str, nombre_base: str
) -> None:
    """Un rechazo, como pasar del límite de filas, vuelve solo con su mensaje fuera de banda. Los
    botones que lo piden apuntan a la rejilla o al panel con ``outerHTML``, y sustituirlos por esa
    respuesta, que no trae nada más, los borraba de la página: visto en el navegador con «Insertar
    fila» y con el orden de las categorías (RF-TIP-05). La respuesta dice que no se sustituya nada."""
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base, CE_MAX_FILAS=24)),
        raise_server_exceptions=False,
        base_url="https://testserver",
    ) as cliente:
        rejilla = Rejilla(cliente)
        assert rejilla.pegar(B1_TSV, destino="nombres").status_code == 200
        respuesta = rejilla.enviar("/fragmentos/rejilla/filas/insertar", fila=2)
        assert respuesta.status_code == 422
        assert respuesta.headers["hx-reswap"] == "none"
        assert "24" in _mensaje(analizar(respuesta.text))
        assert not analizar(respuesta.text).buscar(lambda n: n.get("id") == "rejilla")


def test_escribir_mas_alla_del_limite_de_filas_se_rechaza_con_el_limite(
    mongo_uri: str, nombre_base: str
) -> None:
    """RNF-REN-04, con el mensaje en la rejilla."""
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base, CE_MAX_FILAS=40)),
        raise_server_exceptions=False,
        base_url="https://testserver",
    ) as cliente:
        rejilla = Rejilla(cliente)
        respuesta = rejilla.celda(41, 1, "1")
        assert respuesta.status_code == 422
        assert "40" in _mensaje(analizar(respuesta.text))


# ─────────────────────────────── nombres y escalas ───────────────────────────────


def test_renombrar_una_columna(navegador: TestClient) -> None:
    """RF-DAT-03. El nombre de la cabecera da nombre a las celdas de la columna."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    respuesta = rejilla.enviar("/fragmentos/rejilla/nombre", columna=1, nombre="Nota")
    assert respuesta.status_code == 200, respuesta.text
    raiz = rejilla.recargar()
    assert _nombres(raiz)[:2] == ["Nota", "Facultad"]
    assert nombre_accesible(raiz, por_id(raiz, "c-3-1")) == f"Nota {_t('rejilla_fila', fila=3)}"


def test_dos_columnas_no_pueden_llamarse_igual(navegador: TestClient) -> None:
    """RF-DAT-03: el servidor lo rechaza y la rejilla muestra su mensaje."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    respuesta = rejilla.enviar("/fragmentos/rejilla/nombre", columna=1, nombre="Facultad")
    assert respuesta.status_code == 422
    raiz = analizar(respuesta.text)
    assert text("validacion", "nombre_repetido") in _mensaje(raiz)
    assert por_id(raiz, "n-1").get("aria-invalid") == "true"
    assert _nombres(rejilla.recargar())[:2] == ["Puntaje", "Facultad"]


def test_la_escala_de_cada_columna_se_ve_siempre_y_se_corrige_desde_su_desplegable(
    navegador: TestClient,
) -> None:
    """RF-IUS-02 y Tabla 13: la escala es un control desplegable en la cabecera de la columna."""
    rejilla = Rejilla(navegador)
    raiz = analizar(rejilla.pegar(B1_TSV, destino="nombres").text)
    escala = por_id(raiz, "e-1")
    assert (escala.etiqueta, escala.get("name"), escala.get("data-x")) == ("select", "escala", "1")
    assert [o.get("value") for o in escala.buscar(lambda n: n.etiqueta == "option")] == [
        "metrica",
        "ordinal",
        "nominal",
    ]
    assert nombre_accesible(raiz, escala) == _t("rejilla_escala_de", columna="Puntaje")
    assert por_id(raiz, "h-1").buscar(lambda n: n.texto() == _t("rejilla_inferida"))

    respuesta = rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="nominal")
    raiz = analizar(respuesta.text)
    assert "media" in _mensaje(raiz).lower()
    assert not por_id(raiz, "h-1").buscar(lambda n: n.texto() == _t("rejilla_inferida"))


def test_declarar_una_ordinal_pide_el_orden_de_sus_categorias(navegador: TestClient) -> None:
    """RF-TIP-03: el orden lo fija el usuario; hasta que lo confirma no cambia nada."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(
        "Satisfacción\n" + "".join(f"{s or ''}\n" for s in anexo_b.B8_SATISFACCION),
        destino="nombres",
    )

    respuesta = rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="ordinal")
    assert respuesta.status_code == 200, respuesta.text
    assert (respuesta.headers["hx-retarget"], respuesta.headers["hx-reswap"]) == (
        "#rejilla-panel",
        "outerHTML",
    )
    panel = analizar(respuesta.text)
    propuestas = [
        n.texto()
        for n in panel.buscar(lambda n: n.etiqueta == "li" and n.get("data-categoria") is not None)
    ]
    assert [str(n.get("data-categoria")) for n in panel.buscar(lambda n: n.get("data-categoria") is not None)] == [
        "Alta", "Media", "Muy alta", "Baja", "Muy baja",
    ]  # fmt: skip
    assert propuestas
    assert _variable(rejilla.conjunto(), "Satisfacción")["escala"] == "nominal"

    movida = rejilla.enviar(
        "/fragmentos/rejilla/orden",
        columna=1,
        categoria=["Alta", "Media", "Muy alta", "Baja", "Muy baja"],
        mover=4,
        desplazamiento=-1,
    )
    assert movida.status_code == 200, movida.text
    assert [
        str(n.get("data-categoria"))
        for n in analizar(movida.text).buscar(lambda n: n.get("data-categoria") is not None)
    ] == ["Alta", "Media", "Muy alta", "Muy baja", "Baja"]

    orden = list(anexo_b.B8_SATISFACCION_ORDER)
    aplicada = rejilla.enviar(
        "/fragmentos/rejilla/escala", columna=1, escala="ordinal", categoria=orden
    )
    assert aplicada.status_code == 200, aplicada.text
    satisfaccion = _variable(rejilla.conjunto(), "Satisfacción")
    assert (satisfaccion["escala"], satisfaccion["categorias"]) == ("ordinal", orden)
    assert _escalas(rejilla.recargar())[:1] == ["ordinal"]


SATISFACCION_TSV = "Satisfacción\n" + "".join(f"{s or ''}\n" for s in anexo_b.B8_SATISFACCION)
"""El Anexo B.8 pegado con su nombre: sus categorías aparecen en otro orden que el suyo."""

PROPUESTO = ["Alta", "Media", "Muy alta", "Baja", "Muy baja"]
"""El orden en que el panel propone las categorías del Anexo B.8: el de aparición."""


def _categorias_del_panel(raiz: Nodo) -> list[str]:
    return [
        str(n.get("data-categoria"))
        for n in raiz.buscar(lambda n: n.get("data-categoria") is not None)
    ]


def test_el_orden_se_arrastra_por_un_asa_y_conserva_los_botones_como_alternativa(
    navegador: TestClient,
) -> None:
    """RF-TIP-05 y WCAG 2.5.7. Cada categoría se agarra por un asa que solo sirve al puntero y que un
    lector de pantalla no anuncia, y conserva sus botones ↑ y ↓. La lista declara adónde envía el
    arrastre lo que se suelta: a la misma ruta y al mismo panel que los botones."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(SATISFACCION_TSV, destino="nombres")
    panel = analizar(rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="ordinal").text)
    (lista,) = panel.buscar(lambda n: n.etiqueta == "ol")
    botones = [
        b
        for b in panel.buscar(lambda n: n.etiqueta == "button")
        if b.get("hx-post") == "/fragmentos/rejilla/orden"
    ]
    assert len(botones) == 2 * len(PROPUESTO)
    assert {(b.get("hx-post"), b.get("hx-target")) for b in botones} == {
        (lista.get("data-arrastre-ruta"), lista.get("data-arrastre-destino"))
    }
    elementos = lista.buscar(lambda n: n.etiqueta == "li")
    assert len(elementos) == len(PROPUESTO)
    for elemento in elementos:
        (asa,) = elemento.buscar(lambda n: "orden__asa" in str(n.get("class")).split())
        assert (asa.get("aria-hidden"), asa.get("tabindex"), asa.texto()) == ("true", None, "")
        assert len(elemento.buscar(lambda n: n.etiqueta == "button")) == 2
    assert _t("rejilla_orden_arrastre") in panel.texto()


def test_soltar_una_categoria_la_mueve_varios_puestos_y_lo_anuncia_sin_guardar_nada(
    navegador: TestClient,
) -> None:
    """RF-TIP-05. Al soltarla se envía a la ruta de los botones el orden que había, la categoría y
    cuántos puestos se ha movido. El panel vuelve con el orden nuevo y el foco en esa categoría, y la
    región de estado de la rejilla anuncia su puesto. Nada se guarda hasta declarar la ordinal."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(SATISFACCION_TSV, destino="nombres")
    rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="ordinal")

    soltada = rejilla.enviar(
        "/fragmentos/rejilla/orden", columna=1, categoria=PROPUESTO, mover=4, desplazamiento=-4
    )
    assert soltada.status_code == 200, soltada.text
    assert (soltada.headers["hx-retarget"], soltada.headers["hx-reswap"]) == (
        "#rejilla-panel",
        "outerHTML",
    )
    assert "hx-trigger" not in soltada.headers
    raiz = analizar(soltada.text)
    movido = ["Muy baja", "Alta", "Media", "Muy alta", "Baja"]
    assert _categorias_del_panel(raiz) == movido
    mensaje = por_id(raiz, "rejilla-mensaje")
    assert (mensaje.get("hx-swap-oob"), mensaje.texto()) == (
        "innerHTML",
        _t("rejilla_orden_movida", categoria="Muy baja", puesto=1, total=5),
    )
    (enfocado,) = raiz.buscar(lambda n: n.etiqueta == "button" and "autofocus" in n.atributos)
    assert nombre_accesible(raiz, enfocado) == _t("rejilla_bajar", categoria="Muy baja")
    assert _variable(rejilla.conjunto(), "Satisfacción")["escala"] == "nominal"

    # Los botones ↑ y ↓ van por la misma ruta, y su movimiento también se anuncia.
    bajada = rejilla.enviar(
        "/fragmentos/rejilla/orden", columna=1, categoria=movido, mover=1, desplazamiento=1
    )
    assert _mensaje(analizar(bajada.text)) == _t(
        "rejilla_orden_movida", categoria="Alta", puesto=3, total=5
    )

    # Lo que no mueve nada no anuncia nada.
    quieta = rejilla.enviar(
        "/fragmentos/rejilla/orden", columna=1, categoria=PROPUESTO, mover=0, desplazamiento=-1
    )
    assert quieta.status_code == 200, quieta.text
    assert _categorias_del_panel(analizar(quieta.text)) == PROPUESTO
    assert not analizar(quieta.text).buscar(lambda n: n.get("id") == "rejilla-mensaje")


def test_cancelar_el_orden_deja_la_escala_como_estaba(navegador: TestClient) -> None:
    """Cancelar el panel no declara nada, y la cabecera vuelve a su escala guardada."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    abierto = rejilla.enviar("/fragmentos/rejilla/escala", columna=2, escala="ordinal")
    assert abierto.headers["hx-retarget"] == "#rejilla-panel"

    cerrado = navegador.get(
        "/fragmentos/rejilla/panel", params={**rejilla.estado, "columna": 2}, headers=HX
    )
    assert cerrado.status_code == 200
    raiz = analizar(cerrado.text)
    panel = por_id(raiz, "rejilla-panel")
    assert panel.get("hx-swap-oob") is None
    assert list(panel.elementos()) == []
    cabecera = por_id(raiz, "h-2")
    assert cabecera.get("hx-swap-oob") == "true"
    assert _escalas(raiz) == ["nominal"]
    assert _variable(rejilla.conjunto(), "Facultad")["escala"] == "nominal"


def test_una_columna_sin_datos_no_puede_declararse_ordinal(navegador: TestClient) -> None:
    rejilla = Rejilla(navegador)
    respuesta = rejilla.enviar("/fragmentos/rejilla/escala", columna=2, escala="ordinal")
    assert respuesta.status_code == 422
    assert _t("rejilla_ordinal_sin_categorias") in _mensaje(analizar(respuesta.text))


# ─────────────────────── métrica discreta o continua (RF-TIP-06) ───────────────────────


def _discreta(raiz: Nodo, columna: int) -> Nodo | None:
    """El desplegable de una columna que dice si su métrica es discreta o continua, si lo tiene."""
    controles = raiz.buscar(lambda n: n.get("id") == f"d-{columna}")
    return controles[0] if controles else None


def _elegida(control: Nodo | None) -> str:
    assert control is not None
    (opcion,) = control.buscar(lambda n: n.etiqueta == "option" and "selected" in n.atributos)
    return str(opcion.get("value"))


def test_solo_las_metricas_ofrecen_en_su_cabecera_declararse_discretas_o_continuas(
    navegador: TestClient,
) -> None:
    """RF-TIP-06 y Tabla 13: junto al desplegable de la escala, y solo en las columnas métricas.
    Es una parada más de las flechas en la cabecera, debajo de la escala, y no del tabulador."""
    rejilla = Rejilla(navegador)
    raiz = analizar(rejilla.pegar(B1_TSV, destino="nombres").text)
    control = _discreta(raiz, 1)
    assert control is not None
    assert (
        control.etiqueta,
        control.get("name"),
        control.get("data-x"),
        control.get("tabindex"),
    ) == ("select", "discreta", "1", "-1")
    assert [
        (o.get("value"), o.texto()) for o in control.buscar(lambda n: n.etiqueta == "option")
    ] == [("false", _t("rejilla_continua")), ("true", _t("rejilla_discreta"))]
    assert _elegida(control) == "false"
    assert nombre_accesible(raiz, control) == _t("rejilla_discreta_de", columna="Puntaje")
    cabecera = por_id(raiz, "h-1")
    navegables = [n.get("id") for n in cabecera.elementos() if n.get("data-x") is not None]
    assert navegables == ["n-1", "e-1", "d-1"]
    # Su fila de las flechas va entre la de las escalas (0) y la primera de datos (1): a derecha e
    # izquierda se pasa de una métrica a otra, sin mezclarse con los desplegables de la escala.
    assert 0 < float(str(control.get("data-y"))) < 1
    # Facultad es nominal, y la tercera columna todavía no es una variable.
    assert (_discreta(raiz, 2), _discreta(raiz, 3)) == (None, None)

    nominal = analizar(
        rejilla.enviar("/fragmentos/rejilla/escala", columna=1, escala="nominal").text
    )
    assert por_id(nominal, "h-1").get("hx-swap-oob") == "true"
    assert _discreta(nominal, 1) is None


def test_declarar_discreta_una_metrica_se_guarda_con_su_version_y_avisa_de_los_datos_cambiados(
    navegador: TestClient,
) -> None:
    """RF-TIP-06: como las demás ediciones de la rejilla, con la versión del conjunto y el aviso de
    datos cambiados, que recalcula la zona D y las tarjetas. La columna queda declarada, y el mensaje
    dice qué cambia: la tabla de frecuencias."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    respuesta = rejilla.enviar("/fragmentos/rejilla/discreta", columna=1, discreta="true")
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["hx-trigger"] == "datos-cambiados"
    raiz = analizar(respuesta.text)
    assert _mensaje(raiz) == _t("rejilla_discreta_declarada", columna="Puntaje")
    cabecera = por_id(raiz, "h-1")
    assert cabecera.get("hx-swap-oob") == "true"
    assert _elegida(_discreta(cabecera, 1)) == "true"
    assert not cabecera.buscar(lambda n: n.texto() == _t("rejilla_inferida"))
    puntaje = _variable(rejilla.conjunto(), "Puntaje")
    assert (puntaje["escala"], puntaje["discreta"], puntaje["escalaInferida"]) == (
        "metrica",
        True,
        False,
    )
    assert _elegida(_discreta(rejilla.raiz, 1)) == "true"

    continua = rejilla.enviar("/fragmentos/rejilla/discreta", columna=1, discreta="false")
    assert continua.status_code == 200, continua.text
    assert _mensaje(analizar(continua.text)) == _t("rejilla_continua_declarada", columna="Puntaje")
    assert _variable(rejilla.conjunto(), "Puntaje")["discreta"] is False


def test_declarar_discreta_sobre_datos_que_han_cambiado_no_se_aplica(navegador: TestClient) -> None:
    """Dos pestañas de la misma sesión: la que va por detrás recibe un 409 con el contenido actual."""
    primera = Rejilla(navegador)
    primera.pegar(B1_TSV, destino="nombres")
    segunda = Rejilla(navegador)
    assert segunda.celda(1, 1, "63").status_code == 200

    respuesta = primera.enviar("/fragmentos/rejilla/discreta", columna=1, discreta="true")
    assert respuesta.status_code == 409
    assert _t("rejilla_desactualizada") in _mensaje(analizar(respuesta.text))
    assert _variable(primera.conjunto(), "Puntaje")["discreta"] is False


def test_lo_que_no_es_una_metrica_no_se_declara_discreto(navegador: TestClient) -> None:
    """La pantalla no lo ofrece, y si llega se rechaza con su causa y qué hacer, sin cambiar nada."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    antes = rejilla.conjunto()
    for columna in (2, 3):
        respuesta = rejilla.enviar("/fragmentos/rejilla/discreta", columna=columna, discreta="true")
        assert respuesta.status_code == 422, columna
        assert _mensaje(analizar(respuesta.text)) == _t("rejilla_discreta_no_metrica")
        assert "hx-trigger" not in respuesta.headers
    despues = rejilla.conjunto()
    assert (despues["variables"], despues["filas"]) == (antes["variables"], antes["filas"])


# ─────────────────────────────── filas y columnas ───────────────────────────────


def test_insertar_filas_y_columnas(navegador: TestClient) -> None:
    """RF-DAT-02."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    fila = rejilla.enviar("/fragmentos/rejilla/filas/insertar", fila=2)
    assert fila.status_code == 200, fila.text
    columna = rejilla.enviar("/fragmentos/rejilla/columnas/insertar", columna=2)
    assert columna.status_code == 200, columna.text
    conjunto = rejilla.conjunto()
    assert [v["nombre"] for v in conjunto["variables"]] == ["Puntaje", "Columna 2", "Facultad"]
    assert conjunto["filas"][:3] == [
        [62, None, "Administración"],
        [None, None, None],
        [71, None, "Filosofía"],
    ]


@pytest.mark.parametrize(
    ("ruta", "campo", "posicion", "tras_eliminar"),
    [
        ("/fragmentos/rejilla/filas/eliminar", "fila", 1, lambda c: (c["nFilas"], c["filas"][0]) == (23, [71, "Filosofía"])),
        ("/fragmentos/rejilla/columnas/eliminar", "columna", 1, lambda c: [v["nombre"] for v in c["variables"]] == ["Facultad"]),
    ],
    ids=["fila", "columna"],
)  # fmt: skip
def test_eliminar_una_fila_o_una_columna_con_datos_pide_confirmacion(
    navegador: TestClient, ruta: str, campo: str, posicion: int, tras_eliminar: Any
) -> None:
    """RNF-USA-03: una acción destructiva pide confirmación explícita, y sin ella no cambia nada."""
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    antes = rejilla.conjunto()

    respuesta = rejilla.enviar(ruta, **{campo: posicion})
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["hx-retarget"] == "#rejilla-panel"
    panel = analizar(respuesta.text)
    accion, campos = _formulario(panel)
    assert (accion, campos[campo], campos["confirmado"]) == (ruta, str(posicion), "true")
    assert [b.texto() for b in panel.buscar(lambda n: n.etiqueta == "button")]
    assert rejilla.conjunto()["filas"] == antes["filas"]

    confirmada = rejilla.enviar(ruta, **campos)
    assert confirmada.status_code == 200, confirmada.text
    assert "hx-retarget" not in confirmada.headers
    assert tras_eliminar(rejilla.conjunto())


def test_eliminar_una_fila_vacia_no_pide_confirmacion(navegador: TestClient) -> None:
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    respuesta = rejilla.enviar("/fragmentos/rejilla/filas/eliminar", fila=28)
    assert respuesta.status_code == 200
    assert "hx-retarget" not in respuesta.headers
    assert rejilla.conjunto()["nFilas"] == 24


def test_pegar_sobre_datos_pide_confirmacion(navegador: TestClient) -> None:
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    respuesta = rejilla.pegar("62\tMedicina\n\t\n")
    assert respuesta.headers["hx-retarget"] == "#rejilla-panel"
    panel = analizar(respuesta.text)
    assert _t("rejilla_confirmar_pegado", celdas=3) in panel.texto()
    accion, campos = _formulario(panel)
    assert rejilla.conjunto()["filas"][0] == [62, "Administración"]

    confirmada = rejilla.enviar(accion, **campos)
    assert confirmada.status_code == 200, confirmada.text
    assert rejilla.conjunto()["filas"][:2] == [[62, "Medicina"], [None, None]]


def test_una_rejilla_desactualizada_no_pisa_los_cambios_hechos_en_otra_pestana(
    navegador: TestClient,
) -> None:
    """Dos pestañas de la misma sesión: la que va por detrás recibe el contenido actual."""
    primera = Rejilla(navegador)
    primera.pegar(B1_TSV, destino="nombres")
    segunda = Rejilla(navegador)
    segunda.enviar("/fragmentos/rejilla/filas/insertar", fila=1)

    respuesta = primera.celda(1, 1, "99")
    assert respuesta.status_code == 409
    raiz = analizar(respuesta.text)
    assert _t("rejilla_desactualizada") in _mensaje(raiz)
    assert _valores(raiz)[:2] == [["", ""] + [""] * 6, ["62", "Administración"] + [""] * 6]
    assert primera.conjunto()["filas"][:2] == [[None, None], [62, "Administración"]]


# ─────────────────────────────── ejemplos y vaciado ───────────────────────────────


def test_un_ejemplo_que_no_existe_no_se_carga(navegador: TestClient) -> None:
    rejilla = Rejilla(navegador)
    respuesta = rejilla.enviar("/fragmentos/rejilla/ejemplo", ejemplo="regresion")
    assert respuesta.status_code == 422
    assert not por_id(rejilla.recargar(), "rejilla-estado").get("data-conjunto")


def test_los_ejemplos_se_cargan_con_una_sola_accion(navegador: TestClient) -> None:
    """RF-DAT-08: al menos tres, uno de ellos el del Anexo B.1."""
    rejilla = Rejilla(navegador)
    botones = por_id(rejilla.raiz, "zona-datos").buscar(
        lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/rejilla/ejemplo"
    )
    ejemplos = [str(b.get("hx-vals")) for b in botones]
    assert len(ejemplos) >= 3
    assert any('"anexo_b1"' in e for e in ejemplos)

    respuesta = rejilla.enviar("/fragmentos/rejilla/ejemplo", ejemplo="anexo_b1")
    assert respuesta.status_code == 200, respuesta.text
    assert "hx-retarget" not in respuesta.headers
    conjunto = rejilla.conjunto()
    assert (conjunto["nombre"], conjunto["nFilas"]) == (anexo_b.B1_NAME, 24)
    assert _nombres(rejilla.raiz)[:2] == ["Puntaje", "Facultad"]


def test_el_titulo_de_la_rejilla_lleva_sus_recuentos_para_la_barra_de_pasos(
    navegador: TestClient,
) -> None:
    """Rediseño: la barra de pasos dice «24 filas · 2 variables» con las cifras del servidor, que
    viajan en el título de la rejilla y se actualizan con él, también fuera de banda."""
    rejilla = Rejilla(navegador)
    (titulo,) = rejilla.raiz.buscar(lambda n: n.get("id") == "rejilla-titulo")
    assert (titulo.get("data-filas"), titulo.get("data-variables")) == ("0", "0")

    respuesta = rejilla.enviar("/fragmentos/rejilla/ejemplo", ejemplo="anexo_b1")
    assert respuesta.status_code == 200, respuesta.text
    (titulo,) = analizar(respuesta.text).buscar(lambda n: n.get("id") == "rejilla-titulo")
    assert (titulo.get("data-filas"), titulo.get("data-variables")) == ("24", "2")

    respuesta = rejilla.celda(25, 1, "70")
    assert respuesta.status_code == 200, respuesta.text
    (titulo,) = analizar(respuesta.text).buscar(lambda n: n.get("id") == "rejilla-titulo")
    assert (titulo.get("hx-swap-oob"), titulo.get("data-filas")) == ("true", "25")


def test_cargar_un_ejemplo_sobre_datos_pide_confirmacion_y_sustituye_el_conjunto(
    navegador: TestClient,
) -> None:
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    anterior = rejilla.conjunto()["id"]

    respuesta = rejilla.enviar("/fragmentos/rejilla/ejemplo", ejemplo="anexo_b8")
    assert respuesta.headers["hx-retarget"] == "#rejilla-panel"
    accion, campos = _formulario(analizar(respuesta.text))
    assert rejilla.conjunto()["id"] == anterior

    rejilla.enviar(accion, **campos)
    conjunto = rejilla.conjunto()
    assert conjunto["nombre"] == anexo_b.B8_NAME
    satisfaccion = _variable(conjunto, "Satisfacción")
    assert (satisfaccion["escala"], satisfaccion["categorias"]) == (
        "ordinal",
        list(anexo_b.B8_SATISFACCION_ORDER),
    )
    assert navegador.get(f"/api/v1/datasets/{anterior}").status_code == 404


def test_vaciar_la_rejilla_pide_confirmacion_y_elimina_el_conjunto(navegador: TestClient) -> None:
    rejilla = Rejilla(navegador)
    rejilla.pegar(B1_TSV, destino="nombres")
    anterior = rejilla.conjunto()["id"]

    respuesta = rejilla.enviar("/fragmentos/rejilla/vaciar")
    assert respuesta.headers["hx-retarget"] == "#rejilla-panel"
    accion, campos = _formulario(analizar(respuesta.text))
    assert navegador.get(f"/api/v1/datasets/{anterior}").status_code == 200

    vaciada = rejilla.enviar(accion, **campos)
    assert vaciada.status_code == 200, vaciada.text
    raiz = rejilla.recargar()
    assert {valor for fila in _valores(raiz) for valor in fila} == {""}
    assert navegador.get(f"/api/v1/datasets/{anterior}").status_code == 404


# ─────────────────────────────── conjuntos grandes y accesibilidad ───────────────────────────────


def test_un_conjunto_grande_se_muestra_por_paginas(navegador: TestClient) -> None:
    creado = navegador.post(
        "/api/v1/datasets",
        json={
            "nombre": "Grande",
            "columnas": [{"nombre": "x"}],
            "filas": [[i] for i in range(150)],
        },
    )
    assert creado.status_code == 201, creado.text
    rejilla = Rejilla(navegador)
    valores = _valores(rejilla.raiz)
    assert (len(valores), valores[0][0], valores[-1][0]) == (100, "0", "99")
    assert (
        _t("rejilla_pagina_de", pagina=1, paginas=2, primera=1, ultima=100)
        in por_id(rejilla.raiz, "rejilla").texto()
    )

    # Lo que envía el botón: HTMX añade el estado de la rejilla, con su página, y los valores
    # del botón lo sustituyen.
    (siguiente,) = [
        boton
        for boton in por_id(rejilla.raiz, "rejilla").buscar(lambda n: n.etiqueta == "button")
        if boton.texto() == _t("rejilla_siguiente")
    ]
    assert siguiente.get("hx-get") == "/fragmentos/rejilla"
    segunda = navegador.get(
        "/fragmentos/rejilla",
        params={**rejilla.estado, **json.loads(str(siguiente.get("hx-vals")))},
        headers=HX,
    )
    assert segunda.status_code == 200
    valores = _valores(analizar(segunda.text))
    assert (len(valores), valores[0][0], valores[49][0], valores[50][0]) == (51, "100", "149", "")


def test_la_rejilla_con_datos_se_anuncia_a_los_lectores_de_pantalla(navegador: TestClient) -> None:
    """RNF-ACC-04: cada celda dice su columna y su fila; la tabla, cuántos datos tiene."""
    rejilla = Rejilla(navegador)
    raiz = analizar(rejilla.pegar(B1_TSV, destino="nombres").text)
    assert nombre_accesible(raiz, por_id(raiz, "c-3-2")) == f"Facultad {_t('rejilla_fila', fila=3)}"
    (titulo,) = raiz.buscar(lambda n: n.etiqueta == "caption")
    assert _t("rejilla_resumen", filas=24, variables=2) in titulo.texto()
