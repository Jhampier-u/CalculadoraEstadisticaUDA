"""La aplicación FastAPI: estado, OpenAPI, errores, correlación y límite de peticiones (E-11).

Pruebas con el cliente de pruebas de FastAPI y sin servicios externos: la base
de datos se sustituye por comprobaciones simuladas, salvo en la prueba que
verifica que una MongoDB que no responde se declara caída sin filtrar detalles.

Escritas antes que la implementación.
"""

from __future__ import annotations

import gc
import json
import socket
import sys
import threading
import warnings
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from structlog.testing import capture_logs

from app.capacity import GIL_SWITCH_SECONDS
from app.config import Settings
from app.logging_config import configure_logging
from app.main import create_app
from app.resources import text, texts
from app.services.health import DependencyCheck
from core.version import ENGINE_VERSION

VARIABLES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    # Dominio reservado (RFC 6761) que nunca resuelve. Ninguna prueba llega a usarlo:
    # las que no sustituyen la comprobación de MongoDB dan su propia URI.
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
    "CE_PETICIONES_POR_MINUTO": 120,
    "CE_NIVEL_LOG": "INFO",
}


def configuracion(**cambios: object) -> Settings:
    return Settings.model_validate({**VARIABLES, **cambios})


async def _responde() -> None:
    return None


async def _no_responde() -> None:
    raise ConnectionError("mongo-interno.ce-uda:27017 rechazó la conexión")


class Reloj:
    """Reloj monótono controlable, para probar la ventana del límite de peticiones."""

    def __init__(self) -> None:
        self.ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora


class Entrada(BaseModel):
    n: int
    nombre: str


def aplicacion(**opciones: object) -> FastAPI:
    """Aplicación de pruebas con dos rutas extra: una que valida y otra que falla."""
    # Sin preparar la base al arrancar: estas pruebas no usan MongoDB.
    app = create_app(**{"prepare_database": False, **opciones})  # type: ignore[arg-type]

    @app.post("/api/v1/prueba/validacion")
    async def valida(entrada: Entrada) -> dict[str, int]:
        return {"n": entrada.n}

    @app.get("/api/v1/prueba/fallo")
    async def falla() -> None:
        raise RuntimeError(r"fallo en C:\servidor\app\secreto.py con el dato 'Juan Pérez'")

    @app.get("/api/v1/prueba/rechazo")
    async def rechaza() -> None:
        # Así levantan Starlette y FastAPI sus errores HTTP: con un detalle en inglés
        # que puede describir el funcionamiento interno.
        raise HTTPException(status_code=400, detail="Error parsing the body at C:\\servidor")

    return app


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    app = aplicacion(
        settings=configuracion(), checks=[DependencyCheck(name="mongodb", probe=_responde)]
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


# ─────────────────────────── comprobación de estado ───────────────────────────


def test_health_responde_con_el_estado_de_cada_dependencia(cliente: TestClient) -> None:
    respuesta = cliente.get("/api/v1/health")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "operativo"
    assert cuerpo["motorVersion"] == ENGINE_VERSION
    assert {d["nombre"]: d["estado"] for d in cuerpo["dependencias"]} == {
        "motor_calculo": "operativo",
        "mongodb": "operativo",
    }


def test_la_aplicacion_hace_ceder_el_gil_cada_milisegundo() -> None:
    """RNF-REN-06, medido con 20 usuarios en sesión: el cálculo del tamaño de muestra, 1 ms en la
    aplicación, tardaba 86 ms en el servidor. Era espera: el bucle de eventos pide el GIL a los
    hilos que calculan, y cada uno lo suelta a los 5 ms, que es lo que Python hace por defecto.
    Soltándolo cada milisegundo, el bucle atiende antes y el cálculo apenas lo nota."""
    anterior = sys.getswitchinterval()
    try:
        sys.setswitchinterval(0.005)
        create_app(configuracion(), checks=[], prepare_database=False)
        assert sys.getswitchinterval() == pytest.approx(GIL_SWITCH_SECONDS)
        assert GIL_SWITCH_SECONDS == 0.001
    finally:
        sys.setswitchinterval(anterior)


def test_health_devuelve_503_si_una_dependencia_falla() -> None:
    app = aplicacion(
        settings=configuracion(), checks=[DependencyCheck(name="mongodb", probe=_no_responde)]
    )
    with TestClient(app, base_url="https://testserver") as client:
        respuesta = client.get("/api/v1/health")
    assert respuesta.status_code == 503
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "no_operativo"
    mongo = next(d for d in cuerpo["dependencias"] if d["nombre"] == "mongodb")
    assert mongo["estado"] == "no_operativo"
    assert "mongo-interno" not in respuesta.text
    assert "ConnectionError" not in respuesta.text


def _recoger_socket_huerfano(puerto: int) -> None:
    """Cierra en el acto el socket que el cliente de MongoDB puede dejar a medias contra ese
    servidor, para que su aviso no caiga sobre otra prueba.

    `AsyncMongoClient` vigila el servidor con una tarea de asyncio propia. Si el plazo de
    `CE_MONGO_TIMEOUT_MS` (200 ms en las pruebas) vence mientras esa tarea conecta —cosa que
    pasa en una máquina cargada, como la de la integración continua—, el socket se queda sin
    cerrar cuando el bucle de eventos termina, y solo el recolector puede liberarlo. Al
    hacerlo avisa, la batería convierte los avisos en errores (`filterwarnings = ["error"]`)
    y el error cae sobre la prueba que tocara en ese momento: así falló la primera ejecución
    de la integración continua, el 18 de septiembre de 2026, en la preparación de la prueba
    siguiente a las tres que usan este servidor.

    Se calla solo el aviso de los sockets conectados a ESTE servidor; cualquier otro sigue
    siendo un error, porque taparlos todos escondería una fuga de verdad.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=rf"unclosed .*'127\.0\.0\.1', {puerto}\)",
            category=ResourceWarning,
        )
        gc.collect()
        gc.collect()


def _socket_huerfano(puerto: int) -> None:
    """Deja un socket conectado a ese puerto sin cerrar y sin más dueño que un ciclo.

    Es lo que hace el monitor del cliente de MongoDB cuando el bucle de eventos termina
    mientras conecta: solo el recolector puede liberarlo, y al hacerlo avisa.
    """
    ciclo: list[object] = []
    ciclo.append(ciclo)
    ciclo.append(socket.create_connection(("127.0.0.1", puerto)))
    del ciclo


def test_el_socket_que_el_cliente_de_mongodb_deja_a_medias_se_recoge_en_su_prueba() -> None:
    """RNF-MAN-03: la batería convierte los avisos en errores, así que un socket sin cerrar
    revienta la preparación de cualquier prueba posterior, no la que lo provocó. La fixture
    lo recoge al terminar, y el aviso no sale de ahí."""
    servidor = socket.create_server(("127.0.0.1", 0))
    puerto = servidor.getsockname()[1]
    try:
        _socket_huerfano(puerto)
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            _recoger_socket_huerfano(puerto)
        assert [str(a.message) for a in avisos if issubclass(a.category, ResourceWarning)] == []
    finally:
        servidor.close()


def test_un_socket_sin_cerrar_de_otro_sitio_sigue_siendo_un_error() -> None:
    """La recogida se calla solo lo de su propio servidor: si callara todo, taparía una fuga
    de verdad en el código de la aplicación."""
    servidor = socket.create_server(("127.0.0.1", 0))
    otro = socket.create_server(("127.0.0.1", 0))
    try:
        _socket_huerfano(otro.getsockname()[1])
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            _recoger_socket_huerfano(servidor.getsockname()[1])
        fugas = [str(a.message) for a in avisos if issubclass(a.category, ResourceWarning)]
        assert len(fugas) == 1, fugas
        assert "unclosed" in fugas[0]
    finally:
        servidor.close()
        otro.close()


@pytest.fixture
def mongo_que_no_responde() -> Iterator[str]:
    """URI de un servidor local que acepta cada conexión y la cierra sin responder.

    No sirve un puerto cerrado. En Windows el rechazo tarda unos 2 s, y si la
    aplicación cierra el cliente mientras la comprobación de fondo de PyMongo
    4.18.1 sigue conectando, PyMongo no cierra ese socket: el aviso de recurso sin
    cerrar salta después, en otra prueba cualquiera. Aquí la conexión se completa
    en el acto y falla en el saludo, así que no queda ninguna a medias.
    """
    servidor = socket.create_server(("127.0.0.1", 0))
    servidor.settimeout(0.05)
    parar = threading.Event()

    def atender() -> None:
        while not parar.is_set():
            try:
                conexion, _ = servidor.accept()
            except TimeoutError:
                continue
            conexion.close()

    hilo = threading.Thread(target=atender, daemon=True)
    hilo.start()
    try:
        yield f"mongodb://127.0.0.1:{servidor.getsockname()[1]}"
    finally:
        parar.set()
        hilo.join()
        puerto = servidor.getsockname()[1]
        servidor.close()
        _recoger_socket_huerfano(puerto)


def test_una_mongodb_que_no_responde_se_declara_caida_sin_filtrar_su_direccion(
    mongo_que_no_responde: str,
) -> None:
    """Las comprobaciones reales: el motor responde y la base de datos no."""
    app = aplicacion(settings=configuracion(CE_MONGO_URI=mongo_que_no_responde))
    with TestClient(app, base_url="https://testserver") as client:
        respuesta = client.get("/api/v1/health")
    assert respuesta.status_code == 503
    estados = {d["nombre"]: d["estado"] for d in respuesta.json()["dependencias"]}
    assert estados == {"motor_calculo": "operativo", "mongodb": "no_operativo"}
    assert "127.0.0.1" not in respuesta.text
    assert "ServerSelection" not in respuesta.text


def test_sin_base_de_datos_las_rutas_que_la_usan_responden_503_sin_detalles(
    mongo_que_no_responde: str,
) -> None:
    """La aplicación arranca aunque MongoDB no responda; las rutas que lo necesitan, 503."""
    app = aplicacion(
        settings=configuracion(CE_MONGO_URI=mongo_que_no_responde), prepare_database=True
    )
    with TestClient(app, base_url="https://testserver") as client:
        catalogo = client.get("/api/v1/catalog")
        conjunto = client.get("/api/v1/datasets/6650a1b2c3d4e5f6a7b8c9d0")
        analisis = client.get("/api/v1/analyses/6650a1b2c3d4e5f6a7b8ca01")
        grafico = client.post(
            "/api/v1/charts",
            json={"conjuntoId": "6650a1b2c3d4e5f6a7b8c9d0", "variable": "Puntaje", "tipo": "caja"},
        )
        invalido = client.post(
            "/api/v1/datasets", json={"nombre": "X", "columnas": [], "filas": []}
        )
    for respuesta in (catalogo, conjunto, analisis, grafico):
        assert respuesta.status_code == 503
        assert respuesta.json()["codigo"] == "base_de_datos_no_disponible"
        assert "127.0.0.1" not in respuesta.text and "ServerSelection" not in respuesta.text
        assert respuesta.headers["retry-after"] == "30"
    # Una petición mal formada se rechaza antes de tocar la base de datos.
    assert invalido.status_code == 422


def test_el_registro_explica_por_que_mongodb_no_responde(mongo_que_no_responde: str) -> None:
    """La respuesta no da detalles, así que el registro interno debe darlos: el error del controlador.

    Un plazo propio que venciera a la vez que el de PyMongo dejaría solo un
    «TimeoutError» sin mensaje, que no dice si la base de datos rechaza la
    conexión, no existe o no acepta las credenciales.
    """
    app = aplicacion(settings=configuracion(CE_MONGO_URI=mongo_que_no_responde))
    with TestClient(app, base_url="https://testserver") as client, capture_logs() as registros:
        client.get("/api/v1/health")
    (caida,) = [r for r in registros if r["event"] == "dependencia_no_operativa"]
    assert caida["dependency"] == "mongodb"
    assert caida["error_type"] == "ServerSelectionTimeoutError"
    assert caida["error"]


# ─────────────────────────── OpenAPI ───────────────────────────


def test_la_especificacion_openapi_31_y_la_documentacion_se_publican_bajo_api_v1(
    cliente: TestClient,
) -> None:
    especificacion = cliente.get("/api/v1/openapi.json")
    assert especificacion.status_code == 200
    assert especificacion.json()["openapi"].startswith("3.1")
    assert "/api/v1/health" in especificacion.json()["paths"]
    documentacion = cliente.get("/api/v1/docs")
    assert documentacion.status_code == 200
    assert "text/html" in documentacion.headers["content-type"]
    for ruta in ("/docs", "/openapi.json", "/redoc", "/api/v1/redoc"):
        assert cliente.get(ruta).status_code == 404, ruta


# ─────────────────────────── errores ───────────────────────────


def test_un_error_de_validacion_devuelve_codigo_mensaje_y_detalles(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/api/v1/prueba/validacion", json={"n": "no-es-un-numero", "nombre": "Juan Pérez"}
    )
    assert respuesta.status_code == 422
    cuerpo = respuesta.json()
    assert set(cuerpo) == {"codigo", "mensaje", "detalles"}
    assert cuerpo["codigo"] == "validacion"
    assert cuerpo["detalles"] == [
        {
            "ubicacion": ["body", "n"],
            "fila": None,
            "columna": None,
            "tipo": "int_parsing",
            "mensaje": "Debe ser un número entero.",
        }
    ]
    # Ni el valor recibido, ni enlaces a la documentación de la biblioteca con su versión.
    assert "no-es-un-numero" not in respuesta.text
    assert "pydantic" not in respuesta.text.lower()


def test_un_campo_ausente_se_localiza_en_los_detalles(cliente: TestClient) -> None:
    respuesta = cliente.post("/api/v1/prueba/validacion", json={"n": 3})
    assert respuesta.json()["detalles"] == [
        {
            "ubicacion": ["body", "nombre"],
            "fila": None,
            "columna": None,
            "tipo": "missing",
            "mensaje": "Falta este campo.",
        }
    ]


def test_una_excepcion_no_controlada_no_filtra_la_traza(cliente: TestClient) -> None:
    respuesta = cliente.get("/api/v1/prueba/fallo")
    assert respuesta.status_code == 500
    cuerpo = respuesta.json()
    assert set(cuerpo) == {"codigo", "mensaje", "detalles"}
    assert cuerpo["codigo"] == "error_interno"
    assert cuerpo["detalles"] == []
    texto = respuesta.text.lower()
    for filtracion in (
        "traceback",
        "runtimeerror",
        "secreto",
        ".py",
        "juan",
        "fastapi",
        "starlette",
        "python",
    ):
        assert filtracion not in texto, filtracion
    identificador = respuesta.headers["x-request-id"]
    assert identificador in cuerpo["mensaje"]


def test_una_ruta_inexistente_y_un_metodo_no_permitido_usan_la_misma_estructura(
    cliente: TestClient,
) -> None:
    inexistente = cliente.get("/api/v1/no-existe")
    assert inexistente.status_code == 404
    assert inexistente.json()["codigo"] == "no_encontrado"
    no_permitido = cliente.post("/api/v1/health")
    assert no_permitido.status_code == 405
    assert no_permitido.json()["codigo"] == "metodo_no_permitido"
    for respuesta in (inexistente, no_permitido):
        assert set(respuesta.json()) == {"codigo", "mensaje", "detalles"}


def _detalle_del_cuerpo(tipo: str, mensaje: str) -> dict[str, object]:
    return {"ubicacion": ["body"], "fila": None, "columna": None, "tipo": tipo, "mensaje": mensaje}


def test_un_error_http_de_la_biblioteca_se_explica_sin_su_detalle(cliente: TestClient) -> None:
    """RF-IUS-07: ni mensajes genéricos ni códigos sin explicación. Antes decía «La petición no se
    ha podido atender (código 400)». FastAPI y Starlette solo levantan un 400 cuando no pueden leer
    el cuerpo: se dice eso, dónde está el problema y qué hacer, y nunca su detalle en inglés."""
    respuesta = cliente.get("/api/v1/prueba/rechazo")
    assert respuesta.status_code == 400
    mensaje = text("errores", "cuerpo_ilegible")
    assert respuesta.json() == {
        "codigo": "cuerpo_ilegible",
        "mensaje": mensaje,
        "detalles": [_detalle_del_cuerpo("cuerpo_ilegible", mensaje)],
    }
    assert "parsing" not in respuesta.text and "C:" not in respuesta.text


MIB = 1024 * 1024


@pytest.mark.parametrize(
    ("ruta", "peticion", "codigo", "clave", "valores"),
    [
        (
            "/api/v1/prueba/validacion",
            {"content": b'{"n": 1, "nombre": "Juan P\xe9rez"}', "headers": {"Content-Type": "application/json"}},
            "cuerpo_ilegible", "cuerpo_ilegible", {},
        ),
        (
            "/api/v1/datasets/import",
            {"content": b"--x--\r\n", "headers": {"Content-Type": "multipart/form-data"}},
            "formulario_mal_formado", "formulario_mal_formado", {},
        ),
        (
            "/api/v1/datasets/import",
            {"files": {"archivo": ("a.csv", b"x\n1\n", "text/csv")}, "data": {"escalas": "x" * (MIB + 1)}},
            "campo_demasiado_grande", "campo_demasiado_grande", {"limite": "1 MB"},
        ),
        (
            "/api/v1/datasets/import",
            {"files": {"archivo": ("a.csv", b"x\n1\n", "text/csv")}, "data": {"orden": [str(i) for i in range(1001)]}},
            "demasiados_campos", "demasiados_campos", {"limite": 1000},
        ),
        (
            "/fragmentos/rejilla/pegado",
            {"data": {"columna": "1", "texto": "62\tAdministración\n" * 60_000}},
            "campo_demasiado_grande", "campo_demasiado_grande_pantalla", {"limite": "1 MB"},
        ),
        (
            "/fragmentos/rejilla/importacion",
            {"content": b"--x--\r\n", "headers": {"Content-Type": "multipart/form-data"}},
            "formulario_mal_formado", "formulario_mal_formado_pantalla", {},
        ),
    ],
    ids=["json_que_no_es_utf8", "formulario_sin_separador", "campo_de_mas_de_1_mb", "mas_de_1000_campos", "pegado_de_mas_de_1_mb", "formulario_de_la_pantalla"],
)  # fmt: skip
def test_un_cuerpo_que_no_se_puede_leer_se_explica_en_el_cuerpo_con_su_causa_y_su_accion(
    cliente: TestClient,
    ruta: str,
    peticion: dict[str, Any],
    codigo: str,
    clave: str,
    valores: dict[str, object],
) -> None:
    """RF-API-03 y RF-IUS-07: el problema está en el cuerpo, y el mensaje dice por qué no se ha
    podido leer y qué hacer. La pantalla, que muestra el mensaje tal cual, recibe el suyo: quien
    pega un bloque demasiado grande no sabe de campos de formulario."""
    respuesta = cliente.post(ruta, **peticion)
    assert respuesta.status_code == 400, respuesta.text
    mensaje = text("errores", clave, **valores)
    assert respuesta.json() == {
        "codigo": codigo,
        "mensaje": mensaje,
        "detalles": [_detalle_del_cuerpo(codigo, mensaje)],
    }
    assert "código" not in mensaje and "Juan" not in respuesta.text


def test_un_json_mal_escrito_dice_donde_falla_y_que_corregir(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/api/v1/prueba/validacion",
        content=b'{"n": 3,',
        headers={"Content-Type": "application/json"},
    )
    assert respuesta.status_code == 422
    (detalle,) = respuesta.json()["detalles"]
    assert (detalle["ubicacion"], detalle["tipo"], detalle["mensaje"]) == (
        ["body", 8],
        "json_invalid",
        text("validacion", "json_invalid"),
    )


def test_un_json_enviado_sin_su_tipo_de_contenido_dice_que_cabecera_falta(
    cliente: TestClient,
) -> None:
    """Sin «Content-Type: application/json», FastAPI no lee el cuerpo como JSON y pydantic diría
    «Debe ser un objeto» de algo que sí lo es. La causa es la cabecera, y eso es lo que se dice."""
    respuesta = cliente.post("/api/v1/prueba/validacion", content=b'{"n": 3, "nombre": "x"}')
    assert respuesta.status_code == 422
    assert respuesta.json()["detalles"] == [
        {
            "ubicacion": ["body"],
            "fila": None,
            "columna": None,
            "tipo": "cuerpo_sin_json",
            "mensaje": text("validacion", "cuerpo_sin_json"),
        }
    ]


def test_un_metodo_no_permitido_dice_cuales_admite_la_ruta(cliente: TestClient) -> None:
    """RF-IUS-07: la acción correctora es el método que sí admite, que da la cabecera Allow."""
    respuesta = cliente.post("/api/v1/health")
    assert respuesta.status_code == 405
    assert respuesta.headers["allow"] == "GET"
    assert respuesta.json() == {
        "codigo": "metodo_no_permitido",
        "mensaje": text("errores", "metodo_no_permitido", metodo="POST", permitidos="GET"),
        "detalles": [],
    }


def test_un_metodo_no_permitido_en_un_archivo_estatico_dice_que_solo_se_lee(
    cliente: TestClient,
) -> None:
    """Los archivos estáticos no declaran la cabecera Allow: solo se leen, con GET."""
    respuesta = cliente.delete("/static/css/estilos.css")
    assert respuesta.status_code == 405
    assert respuesta.json()["mensaje"] == text(
        "errores", "metodo_no_permitido_lectura", metodo="DELETE"
    )


def test_un_metodo_no_permitido_en_una_operacion_de_la_pantalla_pide_recargarla(
    cliente: TestClient,
) -> None:
    respuesta = cliente.get("/fragmentos/rejilla/celda", headers={"HX-Request": "true"})
    assert respuesta.status_code == 405
    assert respuesta.json()["mensaje"] == text(
        "errores", "metodo_no_permitido_pantalla", metodo="GET"
    )


def test_una_ruta_inexistente_de_la_interfaz_se_localiza_en_la_ruta(cliente: TestClient) -> None:
    respuesta = cliente.get("/api/v1/no-existe")
    mensaje = text("errores", "ruta_inexistente")
    assert respuesta.json() == {
        "codigo": "no_encontrado",
        "mensaje": mensaje,
        "detalles": [
            {"ubicacion": ["path"], "fila": None, "columna": None, "tipo": "ruta_inexistente", "mensaje": mensaje}
        ],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("metodo", "cabeceras"),
    [("GET", {"HX-Request": "true"}), ("POST", {}), ("POST", {"HX-Request": "true"})],
    ids=["fragmento", "envio", "envio_de_un_fragmento"],
)
def test_una_operacion_inexistente_de_la_pantalla_responde_en_json_y_pide_recargar(
    cliente: TestClient, metodo: str, cabeceras: dict[str, str]
) -> None:
    """Solo abrir una dirección en el navegador recibe una página; un fragmento o un envío, que
    los atiende el script de la pantalla, reciben el cuerpo de error con su mensaje."""
    respuesta = cliente.request(metodo, "/fragmentos/no-existe", headers=cabeceras)
    assert respuesta.status_code == 404
    assert respuesta.headers["content-type"] == "application/json"
    assert respuesta.json()["mensaje"] == text("errores", "ruta_inexistente_pantalla")


@pytest.mark.parametrize("estado", [401, 403, 406, 409, 415, 418, 500, 502, 503])
def test_otro_error_http_se_explica_con_su_causa_y_su_accion(
    estado: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ningún error HTTP se queda en «código N»: si alguno llega sin mensaje propio, se dice qué
    clase de problema es y qué hacer, además del código."""
    app = aplicacion(settings=configuracion(), checks=[])

    @app.get("/api/v1/prueba/estado")
    async def responde() -> None:
        raise HTTPException(status_code=estado, detail="Internal detail")

    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        respuesta = client.get("/api/v1/prueba/estado")
    clave = "http_cliente" if estado < 500 else "http_servidor"
    identificador = respuesta.headers["x-request-id"]
    assert respuesta.status_code == estado
    assert respuesta.json() == {
        "codigo": "error_http",
        "mensaje": text("errores", clave, estado=estado, identificador=identificador),
        "detalles": [],
    }
    assert "Internal" not in respuesta.text


def test_ya_no_hay_mensajes_genericos_de_error() -> None:
    """Los que señaló la revisión E-28: «La petición no se ha podido atender (código N)» y «El
    recurso solicitado no existe» ya no existen, y el de validación por defecto dice qué hacer."""
    errores = texts()["errores"]
    assert "http" not in errores and "no_encontrado" not in errores
    assert texts()["validacion"]["por_defecto"] != "El valor no es válido."


# ─────────────────────────── correlación y registro ───────────────────────────


def test_cada_peticion_lleva_identificador_de_correlacion_y_se_registra_sin_datos(
    cliente: TestClient,
) -> None:
    with capture_logs() as registros:
        respuesta = cliente.post(
            "/api/v1/prueba/validacion", json={"n": "dos", "nombre": "Juan Pérez"}
        )
    identificador = respuesta.headers["x-request-id"]
    accesos = [r for r in registros if r["event"] == "peticion"]
    assert len(accesos) == 1
    acceso = accesos[0]
    assert acceso["request_id"] == identificador
    assert (acceso["method"], acceso["route"], acceso["status"]) == (
        "POST",
        "/api/v1/prueba/validacion",
        422,
    )
    assert "duration_ms" in acceso
    volcado = json.dumps(registros, default=str)
    assert "Juan" not in volcado
    assert "dos" not in volcado.replace("duration", "")


def test_la_linea_de_acceso_anota_la_plantilla_completa_de_las_rutas_de_la_api(
    cliente: TestClient,
) -> None:
    """Con el prefijo /api/v1: FastAPI 0.141 guarda en el scope la ruta sin el prefijo del include."""
    with capture_logs() as registros:
        cliente.get("/api/v1/health")
    (acceso,) = [r for r in registros if r["event"] == "peticion"]
    assert acceso["route"] == "/api/v1/health"


def test_un_identificador_valido_se_respeta_y_uno_invalido_se_sustituye(
    cliente: TestClient,
) -> None:
    propio = cliente.get("/api/v1/health", headers={"X-Request-ID": "nginx-7f3a9c"})
    assert propio.headers["x-request-id"] == "nginx-7f3a9c"
    inyectado = cliente.get("/api/v1/health", headers={"X-Request-ID": "a\nlinea-falsa " * 10})
    assert inyectado.headers["x-request-id"] != "a\nlinea-falsa " * 10
    assert "\n" not in inyectado.headers["x-request-id"]


def test_el_error_interno_se_registra_con_el_identificador_y_sin_el_mensaje(
    cliente: TestClient,
) -> None:
    with capture_logs() as registros:
        respuesta = cliente.get("/api/v1/prueba/fallo")
    errores = [r for r in registros if r["event"] == "excepcion_no_controlada"]
    assert len(errores) == 1
    assert errores[0]["request_id"] == respuesta.headers["x-request-id"]
    assert errores[0]["error_type"] == "RuntimeError"
    assert "Juan" not in json.dumps(registros, default=str)


def test_los_registros_se_escriben_en_json_por_lineas(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    app = aplicacion(
        settings=configuracion(), checks=[DependencyCheck(name="mongodb", probe=_responde)]
    )
    with TestClient(app, base_url="https://testserver") as client:
        client.get("/api/v1/health")
    lineas = [linea for linea in capsys.readouterr().out.splitlines() if linea.strip()]
    assert lineas
    eventos = [json.loads(linea) for linea in lineas]
    acceso = next(e for e in eventos if e.get("event") == "peticion")
    assert {"timestamp", "level", "request_id"} <= set(acceso)


# ─────────────────────────── límite de peticiones ───────────────────────────


def test_el_limite_de_peticiones_se_aplica_por_direccion_de_origen() -> None:
    reloj = Reloj()
    app = aplicacion(
        settings=configuracion(CE_PETICIONES_POR_MINUTO=3),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        clock=reloj,
    )
    with (
        TestClient(app, base_url="https://testserver", client=("203.0.113.7", 50000)) as uno,
        TestClient(app, base_url="https://testserver", client=("198.51.100.2", 50000)) as otro,
    ):
        assert [uno.get("/api/v1/health").status_code for _ in range(3)] == [200, 200, 200]
        excedida = uno.get("/api/v1/health")
        assert excedida.status_code == 429
        assert excedida.json()["codigo"] == "limite_de_peticiones"
        assert set(excedida.json()) == {"codigo", "mensaje", "detalles"}
        assert "3" in excedida.json()["mensaje"]
        assert int(excedida.headers["retry-after"]) == 60
        assert "x-request-id" in excedida.headers

        assert otro.get("/api/v1/health").status_code == 200

        reloj.ahora += 30
        assert int(uno.get("/api/v1/health").headers["retry-after"]) == 30
        reloj.ahora += 30.5
        assert uno.get("/api/v1/health").status_code == 200
