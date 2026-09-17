"""Importación de un archivo desde la zona B, sobre MongoDB (CU-02, RF-IMP-01 a RF-IMP-09).

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX. Elige un archivo en
«Importar archivo», lee la vista previa que pinta el servidor y la corrige como lo haría
alguien delante: cambia un desplegable del formulario tal como está pintado y lo vuelve a
enviar con el mismo archivo, porque el servidor no lo guarda entre una petición y otra
(RNF-SEG-03). Al confirmar, el conjunto se crea con la interfaz de programación de la Tabla 14 y
se carga en la rejilla.

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.middleware import MemoryAdmissionMiddleware, UploadSizeLimitMiddleware
from app.pages import grid as pantalla_rejilla
from app.resources import anexo_b, text
from app.sessions import SESSION_COOKIE
from arbol_html import Nodo, analizar, nombre_accesible, por_id

pytestmark = pytest.mark.integration

ARCHIVOS = Path(__file__).with_name("archivos")
IMPORTACION = "/fragmentos/rejilla/importacion"
ORDEN = "/fragmentos/rejilla/importacion/orden"
HX = {"HX-Request": "true"}
Json = dict[str, Any]
Campos = list[tuple[str, str]]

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

B1 = (ARCHIVOS / "anexo_b1_utf8_coma.csv").read_bytes()
B1_WINDOWS_1252 = (ARCHIVOS / "anexo_b1_windows1252_tabulador.tsv").read_bytes()
B8 = ("Satisfacción\r\n" + "".join(f"{v or ''}\r\n" for v in anexo_b.B8_SATISFACCION)).encode()
"""El Anexo B.8: el caso 5 está vacío, una fila en blanco entre filas con datos."""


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


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


def _agrupar(campos: Campos) -> dict[str, list[str]]:
    """Los campos como los envía un formulario: los repetidos, en su orden."""
    agrupados: dict[str, list[str]] = {}
    for nombre, valor in campos:
        agrupados.setdefault(nombre, []).append(valor)
    return agrupados


# ─────────────────────────────── cómo habla la pantalla ───────────────────────────────


class Pantalla:
    """Un navegador con la pantalla de trabajo abierta: el estado de la rejilla y lo último pintado."""

    def __init__(self, cliente: TestClient) -> None:
        self.cliente = cliente
        self.estado: Campos = []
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
            self.estado = [
                (str(n.get("name")), str(n.get("value") or ""))
                for n in estado.buscar(lambda n: n.etiqueta == "input")
            ]

    def importar(
        self, nombre: str, contenido: bytes, campos: Sequence[tuple[str, str]] = ()
    ) -> Any:
        """Envía el archivo con los campos del formulario, y el estado de la rejilla (hx-include)."""
        respuesta = self.cliente.post(
            IMPORTACION,
            data=_agrupar([*self.estado, *campos]),
            files={"archivo": (nombre, contenido, "application/octet-stream")},
            headers=HX,
        )
        self._leer_estado(analizar(respuesta.text))
        return respuesta

    def elegir(self, nombre: str, contenido: bytes) -> Any:
        """Elegir un archivo en «Importar archivo»: solo viajan el archivo y el estado de la rejilla."""
        (entrada,) = por_id(self.raiz, "zona-datos").buscar(
            lambda n: n.etiqueta == "input" and n.get("type") == "file"
        )
        assert set(str(entrada.get("hx-params")).replace(" ", "").split(",")) == {
            "archivo",
            "version",
            "pagina",
        }
        return self.importar(nombre, contenido)

    def conjunto(self) -> Json | None:
        identificador = por_id(self.recargar(), "rejilla-estado").get("data-conjunto")
        if not identificador:
            return None
        respuesta = self.cliente.get(f"/api/v1/datasets/{identificador}")
        assert respuesta.status_code == 200, respuesta.text
        conjunto: Json = respuesta.json()
        return conjunto


def _panel(respuesta: Any, estado: int = 200) -> Nodo:
    assert respuesta.status_code == estado, respuesta.text
    return por_id(analizar(respuesta.text), "rejilla-panel")


def _formulario(panel: Nodo) -> Nodo:
    """El formulario de la vista previa; el orden de cada ordinal tiene el suyo aparte."""
    formulario = por_id(panel, "importacion")
    assert formulario.etiqueta == "form"
    return formulario


def _campos(panel: Nodo) -> Campos:
    """Lo que envía el formulario de la vista previa tal como está pintado, sin el archivo: sus
    controles y, del orden de cada ordinal, su campo «orden» (``hx-include``)."""
    campos: Campos = []
    for nodo in _formulario(panel).elementos():
        nombre = nodo.get("name")
        if not nombre or "disabled" in nodo.atributos:
            continue
        if nodo.etiqueta == "input":
            tipo = nodo.get("type") or "text"
            if tipo == "file" or (
                tipo in {"radio", "checkbox"} and "checked" not in nodo.atributos
            ):
                continue
            campos.append((nombre, str(nodo.get("value") or "")))
        elif nodo.etiqueta == "select":
            opciones = nodo.buscar(lambda n: n.etiqueta == "option")
            elegida = next((o for o in opciones if "selected" in o.atributos), opciones[0])
            campos.append((nombre, str(elegida.get("value") or "")))
    ordenes = por_id(panel, "importacion-ordenes").buscar(
        lambda n: n.etiqueta == "input" and n.get("name") == "orden"
    )
    return [*campos, *(("orden", str(n.get("value") or "")) for n in ordenes)]


def _con(campos: Campos, **cambios: str) -> Campos:
    """Los campos con otro valor en un desplegable o un botón de opción de lectura del archivo."""
    for nombre in cambios:
        assert any(n == nombre for n, _ in campos), f"el formulario no tiene «{nombre}»"
    return [(n, cambios.get(n, v)) for n, v in campos]


def _con_escala(campos: Campos, columna: str, escala: str) -> Campos:
    """Los campos con otra escala elegida en el desplegable de una columna."""
    nombres = [v for n, v in campos if n == "columna"]
    posicion = nombres.index(columna)
    resultado: Campos = []
    vistas = 0
    for nombre, valor in campos:
        if nombre == "escala":
            valor = escala if vistas == posicion else valor
            vistas += 1
        resultado.append((nombre, valor))
    return resultado


def _elegido(panel: Nodo, nombre: str) -> str:
    """El valor elegido en un desplegable o un botón de opción del formulario."""
    (valor,) = [v for n, v in _campos(panel) if n == nombre]
    return valor


def _cabeceras(panel: Nodo) -> list[Nodo]:
    return panel.buscar(lambda n: n.etiqueta == "th" and n.get("scope") == "col")


def _nombres(panel: Nodo) -> list[str]:
    return [v for n, v in _campos(panel) if n == "columna"]


def _escalas(panel: Nodo) -> list[str]:
    return [v for n, v in _campos(panel) if n == "escala"]


def _filas(panel: Nodo) -> list[list[str]]:
    (tabla,) = panel.buscar(lambda n: n.etiqueta == "table")
    (cuerpo,) = tabla.buscar(lambda n: n.etiqueta == "tbody")
    return [
        [celda.texto() for celda in fila.buscar(lambda n: n.etiqueta == "td")]
        for fila in cuerpo.buscar(lambda n: n.etiqueta == "tr")
    ]


def _vacio(nodo: Nodo) -> bool:
    return not nodo.texto() and not list(nodo.elementos())


def _boton(panel: Nodo, nombre: str) -> Nodo:
    (boton,) = panel.buscar(
        lambda n: n.etiqueta == "button" and nombre_accesible(panel, n) == nombre
    )
    return boton


def _confirmar(pantalla: Pantalla, nombre: str, contenido: bytes, panel: Nodo) -> Any:
    """Pulsar «Importar»: el formulario tal como está, con lo que añade el botón (hx-vals)."""
    boton = _boton(panel, _t("importacion_confirmar"))
    assert boton.get("hx-post") == IMPORTACION
    extra = json.loads(str(boton.get("hx-vals")))
    return pantalla.importar(nombre, contenido, [*_campos(panel), *extra.items()])


def _libro(hojas: dict[str, Sequence[Sequence[object]]]) -> bytes:
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        hoja = libro.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ─────────────────────────────── el botón ───────────────────────────────


def test_la_zona_de_datos_ofrece_importar_un_archivo_csv_tsv_o_xlsx(navegador: TestClient) -> None:
    """CU-02, paso 1: la acción de importar está en la pantalla de trabajo, con nombre accesible."""
    raiz = Pantalla(navegador).raiz
    zona = por_id(raiz, "zona-datos")
    (entrada,) = zona.buscar(lambda n: n.etiqueta == "input" and n.get("type") == "file")
    assert (entrada.get("name"), entrada.get("accept")) == ("archivo", ".csv,.tsv,.xlsx")
    assert (entrada.get("hx-post"), entrada.get("hx-encoding")) == (
        IMPORTACION,
        "multipart/form-data",
    )
    assert (entrada.get("hx-trigger"), entrada.get("hx-target")) == ("change", "#rejilla-panel")
    assert nombre_accesible(raiz, entrada) == _t("importacion_importar")
    # El texto del árbol junta los espacios, también el duro de «100 000».
    formatos = " ".join(_t("importacion_formatos", megas=10, filas="100\u00a0000").split())
    assert formatos in por_id(raiz, str(entrada.get("aria-describedby"))).texto()


# ─────────────────────────────── la vista previa ───────────────────────────────


def test_elegir_un_archivo_muestra_la_vista_previa_de_20_filas_sin_crear_nada(
    navegador: TestClient,
) -> None:
    """RF-IMP-07 y CU-02, pasos 2 a 6: 20 filas, la escala inferida y los recuentos por columna."""
    pantalla = Pantalla(navegador)
    respuesta = pantalla.elegir("anexo_b1.csv", B1)
    panel = _panel(respuesta)
    assert SESSION_COOKIE in respuesta.cookies

    assert _t("importacion_titulo", archivo="anexo_b1.csv") in panel.texto()
    assert _t("importacion_resumen", filas=24, variables=2, mostradas=20) in panel.texto()
    assert _nombres(panel) == ["Puntaje", "Facultad"]
    assert _escalas(panel) == ["metrica", "nominal"]
    filas = _filas(panel)
    assert len(filas) == 20
    assert filas[0] == ["62", "Administración"]
    assert filas[19] == ["95", "Administración"]
    for cabecera in _cabeceras(panel):
        assert _t("rejilla_inferida") in cabecera.texto()
        assert _t("importacion_recuentos", ausentes=0, no_interpretables=0) in cabecera.texto()
    assert (_elegido(panel, "delimitador"), _elegido(panel, "codificacion")) == ("coma", "utf-8")
    assert _elegido(panel, "encabezado") == "true"
    assert not panel.buscar(lambda n: n.get("name") in {"separadorDecimal", "hoja"})

    assert pantalla.conjunto() is None


def test_cada_escala_de_la_vista_previa_tiene_su_desplegable_con_nombre(
    navegador: TestClient,
) -> None:
    """RF-IUS-02 y RNF-USA-05: como en la rejilla, la escala se corrige desde su columna."""
    panel = _panel(Pantalla(navegador).elegir("anexo_b1.csv", B1))
    desplegables = panel.buscar(lambda n: n.etiqueta == "select" and n.get("name") == "escala")
    assert [nombre_accesible(panel, d) for d in desplegables] == [
        _t("rejilla_escala_de", columna="Puntaje"),
        _t("rejilla_escala_de", columna="Facultad"),
    ]
    opciones = [o.get("value") for o in desplegables[0].buscar(lambda n: n.etiqueta == "option")]
    assert opciones == ["metrica", "ordinal", "nominal"]
    controles = panel.buscar(
        lambda n: n.etiqueta in {"select", "button", "input"} and n.get("type") != "hidden"
    )
    assert [c.atributos for c in controles if not nombre_accesible(panel, c)] == []
    assert _formulario(panel).get("hx-trigger") == "change, submit"


def test_corregir_el_delimitador_regenera_la_vista_previa(navegador: TestClient) -> None:
    """RF-IMP-02 y CU-02, 7a: con punto y coma, el CSV con comas es una sola columna."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    corregido = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con(_campos(panel), delimitador="punto_y_coma"))
    )
    assert _elegido(corregido, "delimitador") == "punto_y_coma"
    assert _nombres(corregido) == ["Puntaje,Facultad"]
    assert _filas(corregido)[0] == ["62,Administración"]
    assert pantalla.conjunto() is None


def test_corregir_la_codificacion_regenera_la_vista_previa(navegador: TestClient) -> None:
    """RF-IMP-03: leído como UTF-8, el archivo de Windows-1252 pierde sus tildes, y se cuentan."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.tsv", B1_WINDOWS_1252))
    assert _elegido(panel, "codificacion") == "windows-1252"
    assert _filas(panel)[0] == ["62", "Administración"]

    como_utf8 = _panel(
        pantalla.importar(
            "anexo_b1.tsv", B1_WINDOWS_1252, _con(_campos(panel), codificacion="utf-8")
        )
    )
    facultad = _cabeceras(como_utf8)[1]
    assert _t("importacion_recuentos", ausentes=0, no_interpretables=21) in facultad.texto()
    otra_vez = _panel(
        pantalla.importar(
            "anexo_b1.tsv", B1_WINDOWS_1252, _con(_campos(como_utf8), codificacion="windows-1252")
        )
    )
    assert _filas(otra_vez)[0] == ["62", "Administración"]


def test_por_defecto_la_primera_fila_trae_los_nombres_y_se_puede_indicar_que_no(
    navegador: TestClient,
) -> None:
    """RF-IMP-04: sin encabezado, las columnas se nombran por su posición y la fila 1 es de datos."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    opciones = panel.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "encabezado")
    assert [(o.get("value"), "checked" in o.atributos) for o in opciones] == [
        ("true", True),
        ("false", False),
    ]
    sin_encabezado = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con(_campos(panel), encabezado="false"))
    )
    columna = text("importacion", "columna_sin_nombre", numero=1)
    assert _nombres(sin_encabezado)[0] == columna
    assert _filas(sin_encabezado)[0] == ["Puntaje", "Facultad"]
    assert _escalas(sin_encabezado) == ["nominal", "nominal"]
    assert _t("importacion_resumen", filas=25, variables=2, mostradas=20) in sin_encabezado.texto()


# ─────────────────────────────── lo que se pregunta ───────────────────────────────


def test_un_separador_decimal_ambiguo_se_pregunta_y_no_se_importa_hasta_elegirlo(
    navegador: TestClient,
) -> None:
    """RF-IMP-05 y CU-02, 4a: el sistema pide confirmación en lugar de decidir."""
    pantalla = Pantalla(navegador)
    contenido = (ARCHIVOS / "anexo_b1_decimal_ambiguo.csv").read_bytes()
    panel = _panel(pantalla.elegir("ponderado.csv", contenido))
    assert text("importacion", "separador_decimal_ambiguo") in panel.texto()
    (separador,) = panel.buscar(lambda n: n.get("name") == "separadorDecimal")
    assert separador.get("aria-invalid") == "true"
    assert _elegido(panel, "separadorDecimal") == "auto"

    rechazada = pantalla.importar(
        "ponderado.csv", contenido, [*_campos(panel), ("confirmar", "true")]
    )
    assert rechazada.headers["hx-retarget"] == "#rejilla-panel"
    assert _t("importacion_pendiente") in _panel(rechazada, 422).texto()
    assert pantalla.conjunto() is None

    elegido = _panel(
        pantalla.importar("ponderado.csv", contenido, _con(_campos(panel), separadorDecimal="coma"))
    )
    assert text("importacion", "separador_decimal_ambiguo") not in elegido.texto()
    assert _filas(elegido)[0] == ["1", "1.55"]
    creado = _confirmar(pantalla, "ponderado.csv", contenido, elegido)
    assert creado.status_code == 200, creado.text
    conjunto = pantalla.conjunto()
    assert conjunto is not None
    assert conjunto["filas"][0] == [1, 1.55]


DOS_AMBIGUAS = b"Caso;Nota;Ponderado;Bonificado\r\n1;74,5;1,550;2,125\r\n2;68;1,775;3,250\r\n3;81,25;1,700;2,000\r\n"
"""Nota lleva coma decimal; Ponderado y Bonificado pueden llevar coma decimal o de miles."""


def _separadores_por_columna(panel: Nodo) -> list[tuple[str, str]]:
    """Las columnas que tienen su propio desplegable del separador decimal, y lo elegido en él."""
    campos = _campos(panel)
    columnas = [v for n, v in campos if n == "separadorColumna"]
    elegidos = [v for n, v in campos if n == "separadorDeColumna"]
    return list(zip(columnas, elegidos, strict=True))


def _con_separador(campos: Campos, columna: str, separador: str) -> Campos:
    """Los campos con otro separador elegido en el desplegable de una columna."""
    posicion = [v for n, v in campos if n == "separadorColumna"].index(columna)
    resultado: Campos = []
    vistos = 0
    for nombre, valor in campos:
        if nombre == "separadorDeColumna":
            valor = separador if vistos == posicion else valor
            vistos += 1
        resultado.append((nombre, valor))
    return resultado


def test_cada_columna_ambigua_tiene_su_desplegable_y_no_se_importa_hasta_responderlas(
    navegador: TestClient,
) -> None:
    """RF-IMP-05 y decisión 1 tras la revisión E-28: cada columna ambigua se pregunta aparte, en su
    propio desplegable y sin perder el de todo el archivo. Lo respondido se conserva al regenerar la
    vista previa, y no se importa mientras quede alguna columna sin responder."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("notas.csv", DOS_AMBIGUAS))
    # Nota no se pregunta: la deciden sus valores, y ella no decide las demás.
    assert _separadores_por_columna(panel) == [("Ponderado", ""), ("Bonificado", "")]
    desplegables = panel.buscar(
        lambda n: n.etiqueta == "select" and n.get("name") == "separadorDeColumna"
    )
    assert [nombre_accesible(panel, d) for d in desplegables] == [
        _t("importacion_separador_de", columna="Ponderado"),
        _t("importacion_separador_de", columna="Bonificado"),
    ]
    aviso = text("importacion", "separador_decimal_ambiguo")
    for desplegable, columna in zip(desplegables, ("Ponderado", "Bonificado"), strict=True):
        assert desplegable.get("aria-invalid") == "true"
        descripcion = por_id(panel, str(desplegable.get("aria-describedby"))).texto()
        assert _t("importacion_aviso_columna", columna=columna, aviso=aviso) in descripcion
    assert _elegido(panel, "separadorDecimal") == "auto"
    assert _filas(panel)[0] == ["1", "74.5", "1,550", "2,125"]

    ponderado = _panel(
        pantalla.importar(
            "notas.csv", DOS_AMBIGUAS, _con_separador(_campos(panel), "Ponderado", "coma")
        )
    )
    assert _separadores_por_columna(ponderado) == [("Ponderado", "coma"), ("Bonificado", "")]
    assert [
        d.get("aria-invalid")
        for d in ponderado.buscar(lambda n: n.get("name") == "separadorDeColumna")
    ] == [None, "true"]
    assert _filas(ponderado)[0] == ["1", "74.5", "1.55", "2,125"]

    rechazada = pantalla.importar(
        "notas.csv", DOS_AMBIGUAS, [*_campos(ponderado), ("confirmar", "true")]
    )
    assert _t("importacion_pendiente") in _panel(rechazada, 422).texto()
    assert pantalla.conjunto() is None

    # Otra lectura del archivo vuelve a generar la vista previa sin perder lo respondido.
    releida = _panel(
        pantalla.importar(
            "notas.csv", DOS_AMBIGUAS, _con(_campos(ponderado), codificacion="windows-1252")
        )
    )
    assert _separadores_por_columna(releida) == [("Ponderado", "coma"), ("Bonificado", "")]

    las_dos = _panel(
        pantalla.importar(
            "notas.csv", DOS_AMBIGUAS, _con_separador(_campos(releida), "Bonificado", "punto")
        )
    )
    assert _separadores_por_columna(las_dos) == [("Ponderado", "coma"), ("Bonificado", "punto")]
    assert aviso not in las_dos.texto()
    creado = _confirmar(pantalla, "notas.csv", DOS_AMBIGUAS, las_dos)
    assert creado.status_code == 200, creado.text
    conjunto = pantalla.conjunto()
    assert conjunto is not None
    assert [fila[2:] for fila in conjunto["filas"]] == [[1.55, 2125], [1.775, 3250], [1.7, 2000]]


def test_el_separador_de_todo_el_archivo_responde_a_todas_las_columnas_ambiguas(
    navegador: TestClient,
) -> None:
    """Sigue siendo posible fijarlo para todo el archivo de una vez (decisión 1)."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("notas.csv", DOS_AMBIGUAS))
    coma = _panel(
        pantalla.importar("notas.csv", DOS_AMBIGUAS, _con(_campos(panel), separadorDecimal="coma"))
    )
    assert _elegido(coma, "separadorDecimal") == "coma"
    assert _separadores_por_columna(coma) == []
    assert _filas(coma)[0] == ["1", "74.5", "1.55", "2.125"]
    creado = _confirmar(pantalla, "notas.csv", DOS_AMBIGUAS, coma)
    assert creado.status_code == 200, creado.text


def test_el_separador_que_dicen_los_valores_se_ve_sin_fijarlo_para_todo_el_archivo(
    navegador: TestClient,
) -> None:
    """Con la coma de sus valores, el desplegable del archivo lo dice, pero no la fija: si se fijara
    al volver a leer el archivo, dejaría de valer lo que se responda para cada columna."""
    contenido = (ARCHIVOS / "anexo_b1_decimal_coma.csv").read_bytes()
    panel = _panel(Pantalla(navegador).elegir("sobre_10.csv", contenido))
    (separador,) = panel.buscar(lambda n: n.get("name") == "separadorDecimal")
    opciones = separador.buscar(lambda n: n.etiqueta == "option")
    (elegida,) = [o for o in opciones if "selected" in o.atributos]
    detectada = _t("importacion_separador_detectado", separador=_t("importacion_separador_coma"))
    assert (elegida.get("value"), elegida.texto()) == ("auto", detectada)
    assert [o.get("value") for o in opciones] == ["auto", "punto", "coma"]
    assert separador.get("aria-invalid") is None


def test_un_libro_con_varias_hojas_pide_elegir_cual_importar(navegador: TestClient) -> None:
    """RF-IMP-06 y CU-02, 3a: se elige la hoja antes de continuar."""
    pantalla = Pantalla(navegador)
    libro = _libro(
        {
            "Notas": [["Puntaje"], *[[p] for p in anexo_b.B1_PUNTAJE]],
            "Encuesta": [["Satisfacción"], *[[v] for v in anexo_b.B8_SATISFACCION]],
        }
    )
    panel = _panel(pantalla.elegir("libro.xlsx", libro))
    assert text("importacion", "hoja_sin_elegir") in panel.texto()
    (hoja,) = panel.buscar(lambda n: n.get("name") == "hoja")
    assert [o.get("value") for o in hoja.buscar(lambda n: n.etiqueta == "option")] == [
        "",
        "Notas",
        "Encuesta",
    ]
    assert not panel.buscar(lambda n: n.get("name") in {"delimitador", "codificacion"})

    encuesta = _panel(pantalla.importar("libro.xlsx", libro, _con(_campos(panel), hoja="Encuesta")))
    assert _elegido(encuesta, "hoja") == "Encuesta"
    assert _nombres(encuesta) == ["Satisfacción"]
    assert _filas(encuesta)[0] == ["Alta"]


# ─────────────────────────────── corregir la escala (CU-02, 7a) ───────────────────────────────


def _mover(pantalla: Pantalla, orden: Nodo, categoria: str, sentido: str) -> Nodo:
    """Pulsar ↑ o ↓ junto a una categoría: el botón envía su formulario, que no lleva el archivo,
    con lo que añade (``hx-vals``) y solo lo que deja pasar (``hx-params``)."""
    clave = "rejilla_subir" if sentido == "subir" else "rejilla_bajar"
    boton = _boton(orden, _t(clave, categoria=categoria))
    assert boton.get("hx-post") == ORDEN
    permitidos = {parte.strip() for parte in str(boton.get("hx-params")).split(",")}
    campos: Campos = [
        (str(n.get("name")), str(n.get("value") or ""))
        for n in orden.buscar(lambda n: n.etiqueta == "input")
    ]
    campos += [(k, str(v)) for k, v in json.loads(str(boton.get("hx-vals"))).items()]
    enviados = [(n, v) for n, v in campos if n in permitidos]
    assert "archivo" not in {n for n, _ in enviados}
    respuesta = pantalla.cliente.post(ORDEN, data=_agrupar(enviados), headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    return por_id(analizar(respuesta.text), str(orden.get("id")))


def _orden(panel: Nodo) -> Nodo:
    (orden,) = panel.buscar(lambda n: "importacion__orden" in str(n.get("class")).split())
    return orden


def _categorias(orden: Nodo) -> list[str]:
    return [
        n.texto() for n in orden.buscar(lambda n: "orden__nombre" in str(n.get("class")).split())
    ]


def test_declarar_ordinal_una_columna_pide_su_orden_y_lo_conserva_al_importar(
    navegador: TestClient,
) -> None:
    """CU-02, 7a, y RF-TIP-03: el usuario declara la ordinal y fija el orden antes de confirmar."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("satisfaccion.csv", B8))
    assert _escalas(panel) == ["nominal"]

    ordinal = _panel(
        pantalla.importar(
            "satisfaccion.csv", B8, _con_escala(_campos(panel), "Satisfacción", "ordinal")
        )
    )
    assert _escalas(ordinal) == ["ordinal"]
    assert _t("rejilla_inferida") not in _cabeceras(ordinal)[0].texto()
    orden = _orden(ordinal)
    assert _t("rejilla_orden_titulo", columna="Satisfacción") in orden.texto()
    assert _categorias(orden) == ["Alta", "Media", "Muy alta", "Baja", "Muy baja"]

    for categoria, subidas in (("Muy baja", 4), ("Baja", 3), ("Media", 1)):
        for _ in range(subidas):
            orden = _mover(pantalla, orden, categoria, "subir")
    assert _categorias(orden) == list(anexo_b.B8_SATISFACCION_ORDER)

    # El orden movido viaja en el formulario: el panel de la vista previa, con el orden nuevo.
    campos = [
        *[(n, v) for n, v in _campos(ordinal) if n != "orden"],
        *[
            (str(n.get("name")), str(n.get("value")))
            for n in orden.buscar(lambda n: n.get("name") == "orden")
        ],
    ]
    boton = _boton(ordinal, _t("importacion_confirmar"))
    creado = pantalla.importar(
        "satisfaccion.csv", B8, [*campos, *json.loads(str(boton.get("hx-vals"))).items()]
    )
    assert creado.status_code == 200, creado.text
    conjunto = pantalla.conjunto()
    assert conjunto is not None
    (satisfaccion,) = conjunto["variables"]
    assert (satisfaccion["escala"], satisfaccion["escalaInferida"], satisfaccion["categorias"]) == (
        "ordinal",
        False,
        list(anexo_b.B8_SATISFACCION_ORDER),
    )


def test_el_orden_de_la_vista_previa_se_arrastra_y_lo_soltado_vuelve_movido_y_anunciado(
    navegador: TestClient,
) -> None:
    """RF-TIP-05, también al importar. Cada categoría se agarra por un asa que solo sirve al puntero,
    con sus botones ↑ y ↓ como alternativa, y la lista declara la ruta y el formulario de esos botones.
    Lo soltado vuelve con el orden nuevo, que viaja en el campo «orden» del formulario, y con su anuncio
    en la región de estado de la rejilla. La vista previa entera no anuncia nada."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("satisfaccion.csv", B8))
    ordinal = _panel(
        pantalla.importar(
            "satisfaccion.csv", B8, _con_escala(_campos(panel), "Satisfacción", "ordinal")
        )
    )
    assert not ordinal.buscar(lambda n: n.get("id") == "rejilla-mensaje")
    orden = _orden(ordinal)
    (lista,) = orden.buscar(lambda n: n.etiqueta == "ol")
    boton = _boton(orden, _t("rejilla_bajar", categoria="Alta"))
    assert lista.get("data-arrastre-ruta") == boton.get("hx-post") == ORDEN
    assert (boton.get("hx-target"), lista.get("data-arrastre-destino")) == (
        "closest form",
        f"#{orden.get('id')}",
    )
    for elemento in lista.buscar(lambda n: n.etiqueta == "li"):
        (asa,) = elemento.buscar(lambda n: "orden__asa" in str(n.get("class")).split())
        assert (asa.get("aria-hidden"), asa.texto()) == ("true", "")
        assert len(elemento.buscar(lambda n: n.etiqueta == "button")) == 2
    assert _t("rejilla_orden_arrastre") in orden.texto()

    # Lo que envía el arrastre al soltar: los campos del formulario del orden, con lo movido.
    campos: Campos = [
        (str(n.get("name")), str(n.get("value") or ""))
        for n in orden.buscar(lambda n: n.etiqueta == "input")
    ]
    respuesta = pantalla.cliente.post(
        ORDEN, data=_agrupar([*campos, ("mover", "4"), ("desplazamiento", "-4")]), headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    movido = por_id(raiz, str(orden.get("id")))
    esperado = ["Muy baja", "Alta", "Media", "Muy alta", "Baja"]
    assert _categorias(movido) == esperado
    (valor,) = movido.buscar(lambda n: n.get("name") == "orden")
    assert json.loads(str(valor.get("value")))["categorias"] == esperado
    mensaje = por_id(raiz, "rejilla-mensaje")
    assert (mensaje.get("hx-swap-oob"), mensaje.texto()) == (
        "innerHTML",
        _t("rejilla_orden_movida", categoria="Muy baja", puesto=1, total=5),
    )


def test_declarar_metrica_una_columna_de_texto_cuenta_lo_que_no_encaja(
    navegador: TestClient,
) -> None:
    """RF-IMP-09: los textos de una columna declarada métrica se cuentan como no interpretables."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    metrica = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con_escala(_campos(panel), "Facultad", "metrica"))
    )
    assert _escalas(metrica) == ["metrica", "metrica"]
    facultad = _cabeceras(metrica)[1]
    assert _t("importacion_recuentos", ausentes=0, no_interpretables=24) in facultad.texto()
    assert _t("rejilla_inferida") not in facultad.texto()

    vuelta = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con_escala(_campos(metrica), "Facultad", "nominal"))
    )
    assert _escalas(vuelta) == ["metrica", "nominal"]
    assert _t("rejilla_inferida") in _cabeceras(vuelta)[1].texto()


def test_al_cambiar_la_lectura_una_escala_declarada_se_conserva_si_la_columna_sigue(
    navegador: TestClient,
) -> None:
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    metrica = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con_escala(_campos(panel), "Facultad", "metrica"))
    )
    # Otra codificación no cambia las columnas: Facultad sigue declarada métrica.
    otra = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con(_campos(metrica), codificacion="windows-1252"))
    )
    assert _escalas(otra) == ["metrica", "metrica"]
    # Sin encabezado, «Facultad» ya no es una columna: su escala no se aplica a nada.
    sin_encabezado = _panel(
        pantalla.importar("anexo_b1.csv", B1, _con(_campos(metrica), encabezado="false"))
    )
    assert _escalas(sin_encabezado) == ["nominal", "nominal"]


# ─────────────────────────────── confirmar (CU-02, pasos 7 y 8) ───────────────────────────────


def test_importar_carga_el_conjunto_en_la_rejilla_con_su_caducidad(navegador: TestClient) -> None:
    """CU-02, paso 8: el conjunto se crea, se carga en la rejilla y caduca a las 24 horas."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    assert _t("importacion_sustituye") not in panel.texto()

    respuesta = _confirmar(pantalla, "anexo_b1.csv", B1, panel)
    assert respuesta.status_code == 200, respuesta.text
    assert "hx-retarget" not in respuesta.headers
    assert respuesta.headers["hx-trigger"] == "datos-cambiados"
    raiz = analizar(respuesta.text)
    assert _vacio(por_id(raiz, "rejilla-panel"))
    assert (
        _t("importacion_hecha", nombre="anexo_b1", filas=24, variables=2)
        in por_id(raiz, "rejilla-mensaje").texto()
    )
    # El archivo elegido se olvida: elegir el mismo otra vez vuelve a pedir la vista previa.
    assert por_id(raiz, "importacion-archivo").get("hx-swap-oob") == "true"

    conjunto = pantalla.conjunto()
    assert conjunto is not None
    assert (conjunto["nombre"], conjunto["origen"], conjunto["nFilas"]) == ("anexo_b1", "csv", 24)
    assert [(v["nombre"], v["escala"]) for v in conjunto["variables"]] == [
        ("Puntaje", "metrica"),
        ("Facultad", "nominal"),
    ]
    creado = datetime.fromisoformat(conjunto["modificadoEn"])
    assert datetime.fromisoformat(conjunto["expiraEn"]) - creado == timedelta(hours=24)
    celdas = [
        n.get("value")
        for n in pantalla.raiz.buscar(lambda n: n.get("id") in {"c-1-1", "c-1-2", "c-24-1"})
    ]
    assert celdas == ["62", "Administración", "67"]


def test_lo_importado_desde_la_pantalla_es_lo_que_crea_la_interfaz_de_programacion(
    navegador: TestClient,
) -> None:
    """Apartado 4.1.2: la pantalla no tiene un camino propio; el mismo archivo da el mismo conjunto."""
    pantalla = Pantalla(navegador)
    _confirmar(
        pantalla,
        "anexo_b1.tsv",
        B1_WINDOWS_1252,
        _panel(pantalla.elegir("anexo_b1.tsv", B1_WINDOWS_1252)),
    )
    desde_la_pantalla = pantalla.conjunto()
    assert desde_la_pantalla is not None
    por_la_api = navegador.post(
        "/api/v1/datasets/import",
        files={"archivo": ("anexo_b1.tsv", B1_WINDOWS_1252, "text/tab-separated-values")},
        data={"confirmar": "true"},
    )
    assert por_la_api.status_code == 201, por_la_api.text
    for campo in ("nombre", "origen", "nFilas", "nColumnas", "variables", "filas", "incidencias"):
        assert desde_la_pantalla[campo] == por_la_api.json()[campo], campo


def test_importar_sobre_datos_lo_avisa_en_la_vista_previa_y_elimina_el_conjunto_anterior(
    navegador: TestClient,
) -> None:
    """RNF-USA-03: la vista previa dice qué se pierde, y solo su botón «Importar» lo confirma."""
    pantalla = Pantalla(navegador)
    ejemplo = navegador.post(
        "/fragmentos/rejilla/ejemplo",
        data={**dict(pantalla.estado), "ejemplo": "anexo_b8"},
        headers=HX,
    )
    assert ejemplo.status_code == 200, ejemplo.text
    anterior = pantalla.conjunto()
    assert anterior is not None

    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    assert _t("importacion_sustituye") in panel.texto()
    conjunto = pantalla.conjunto()
    assert conjunto is not None and conjunto["id"] == anterior["id"]

    respuesta = _confirmar(pantalla, "anexo_b1.csv", B1, panel)
    assert respuesta.status_code == 200, respuesta.text
    nuevo = pantalla.conjunto()
    assert nuevo is not None and nuevo["nombre"] == "anexo_b1"
    assert navegador.get(f"/api/v1/datasets/{anterior['id']}").status_code == 404


def test_si_la_rejilla_ha_cambiado_en_otra_pestana_la_importacion_no_se_aplica(
    navegador: TestClient,
) -> None:
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    otra = navegador.post(
        "/fragmentos/rejilla/celda",
        data={**dict(pantalla.estado), "fila": "1", "columna": "1", "valor": "7"},
        headers=HX,
    )
    assert otra.status_code == 200, otra.text
    respuesta = _confirmar(pantalla, "anexo_b1.csv", B1, panel)
    assert respuesta.status_code == 409
    assert (
        _t("rejilla_desactualizada") in por_id(analizar(respuesta.text), "rejilla-mensaje").texto()
    )
    conjunto = pantalla.conjunto()
    assert conjunto is not None and conjunto["origen"] == "manual"


def test_los_valores_no_interpretables_se_informan_tambien_al_importar(
    navegador: TestClient,
) -> None:
    """RF-IMP-09, «tras la importación»: se dicen al confirmar, además de en la vista previa."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.tsv", B1_WINDOWS_1252))
    como_utf8 = _panel(
        pantalla.importar(
            "anexo_b1.tsv", B1_WINDOWS_1252, _con(_campos(panel), codificacion="utf-8")
        )
    )
    respuesta = _confirmar(pantalla, "anexo_b1.tsv", B1_WINDOWS_1252, como_utf8)
    assert respuesta.status_code == 200, respuesta.text
    mensaje = por_id(analizar(respuesta.text), "rejilla-mensaje").texto()
    assert _t("importacion_no_interpretables", lista="Facultad (21)") in mensaje


def test_cancelar_cierra_la_vista_previa_sin_crear_nada(navegador: TestClient) -> None:
    """CU-02, 7b: no se crea ningún conjunto, y el archivo no se ha guardado en ningún sitio."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("anexo_b1.csv", B1))
    boton = _boton(panel, _t("rejilla_cancelar"))
    assert boton.get("hx-params") == "none"
    respuesta = navegador.get(str(boton.get("hx-get")), headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    assert _vacio(por_id(raiz, "rejilla-panel"))
    assert por_id(raiz, "importacion-archivo").get("hx-swap-oob") == "true"
    assert pantalla.conjunto() is None


# ─────────────────────────────── lo que no se puede importar ───────────────────────────────


def test_un_archivo_danado_dice_donde_falla_la_lectura_y_no_crea_nada(
    navegador: TestClient,
) -> None:
    """CU-02, E2, y RF-IUS-07: la causa y la fila, en el panel, como aviso."""
    pantalla = Pantalla(navegador)
    contenido = (ARCHIVOS / "anexo_b1_danado_comillas.csv").read_bytes()
    respuesta = pantalla.elegir("danado.csv", contenido)
    panel = _panel(respuesta, 422)
    (aviso,) = panel.buscar(lambda n: n.get("role") == "alert")
    assert _t("importacion_no_se_pudo_leer", archivo="danado.csv") in panel.texto()
    assert text("importacion", "archivo_danado_en_fila", fila=5) in aviso.texto()
    assert por_id(analizar(respuesta.text), "importacion-archivo").get("hx-swap-oob") == "true"
    assert pantalla.conjunto() is None


def test_un_formato_que_no_se_importa_se_rechaza_con_su_motivo(navegador: TestClient) -> None:
    panel = _panel(Pantalla(navegador).elegir("notas.txt", B1), 415)
    assert text("errores", "formato_no_admitido") in panel.texto()


def test_un_archivo_sin_datos_no_crea_ningun_conjunto(navegador: TestClient) -> None:
    """CU-02, E3."""
    pantalla = Pantalla(navegador)
    panel = _panel(pantalla.elegir("vacio.csv", b"Puntaje,Facultad\r\n"), 422)
    assert text("importacion", "sin_datos") in panel.texto()
    assert pantalla.conjunto() is None


def test_un_archivo_mayor_que_el_limite_se_rechaza_con_el_limite_y_su_tamano(
    mongo_uri: str, nombre_base: str
) -> None:
    """RF-IMP-08: la pantalla tiene el mismo límite que la interfaz de programación."""
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base, CE_MAX_MB_ARCHIVO=1)),
        raise_server_exceptions=False,
        base_url="https://testserver",
    ) as cliente:
        linea = "62,Ciencia y Tecnología: Escuela de Ingeniería de Sistemas y Telemática\n".encode()
        grande = b"Puntaje,Facultad\n" + linea * (int(1.5 * 1024 * 1024) // len(linea) + 1)
        respuesta = cliente.post(
            IMPORTACION, files={"archivo": ("grande.csv", grande, "text/csv")}, headers=HX
        )
        assert respuesta.status_code == 413
        assert "1 MB" in respuesta.json()["mensaje"]
        justo = b"Puntaje,Facultad\n" + linea * ((1024 * 1024 + 10 * 1024) // len(linea) + 1)
        encima = cliente.post(
            IMPORTACION, files={"archivo": ("justo.csv", justo, "text/csv")}, headers=HX
        )
        assert encima.status_code == 413
        assert "1.01 MB" in por_id(analizar(encima.text), "rejilla-panel").texto()


@pytest.mark.parametrize(("confirmar", "factor"), [(False, 17), (True, 35)])
def test_la_pantalla_reserva_la_memoria_de_la_importacion_segun_el_archivo(
    navegador: TestClient, monkeypatch: pytest.MonkeyPatch, confirmar: bool, factor: int
) -> None:
    """RNF-REN-04: la misma reserva que la interfaz de programación, antes de leer el archivo."""
    reservas: list[int] = []

    async def espia(cantidad: int) -> None:
        reservas.append(cantidad)

    monkeypatch.setattr(pantalla_rejilla, "reserve_memory", espia)
    Pantalla(navegador).importar("anexo_b1.csv", B1, [("confirmar", "true")] if confirmar else [])
    assert reservas == [factor * len(B1)]


def test_la_subida_de_la_pantalla_tiene_el_limite_y_la_reserva_de_la_importacion(
    mongo_uri: str, nombre_base: str
) -> None:
    """El middleware de la subida corta la de la pantalla como la de la interfaz de programación, y
    el de la memoria no reserva por su envío: reserva la ruta, que sabe si se confirma."""
    aplicacion = create_app(_ajustes(mongo_uri, nombre_base))
    capas: list[tuple[object, dict[str, Any]]] = [
        (m.cls, dict(m.kwargs)) for m in aplicacion.user_middleware
    ]
    subidas = [str(k.get("path")) for clase, k in capas if clase is UploadSizeLimitMiddleware]
    assert IMPORTACION in subidas
    (memoria,) = [k for clase, k in capas if clase is MemoryAdmissionMiddleware]
    assert IMPORTACION in memoria["skip_paths"]
