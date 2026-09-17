"""El vigilante de los contenedores con Python: la aplicación y las copias (E-28, RNF-FIA-02).

RNF-FIA-02 pide que cada servicio exponga una comprobación de estado que verifique también sus
dependencias, y que se reinicie solo ante un fallo persistente. Con docker compose, la política
``restart`` solo actúa cuando el proceso principal termina: un contenedor ``unhealthy`` sigue en
marcha indefinidamente. El vigilante es la propia comprobación de estado y, además, cuenta sus
fallos seguidos y termina el proceso principal cuando el fallo es persistente.

Aquí se comprueba sin contenedores lo que decide: cuándo cuenta un fallo, cuándo termina y con qué
señal, que un reinicio empieza la cuenta de cero y qué mira en cada servicio. Lo demás —que la
señal llegue y que Docker reinicie— se ve en la demostración con el despliegue de verdad, y con el
vigilante en shell en ``tests/integration/test_vigilante_en_contenedor.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import json
import socket
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from vigilante import (
    BACKUP_MAX_SECONDS,
    HEALTH_PATH,
    HEARTBEAT_MAX_AGE_SECONDS,
    Action,
    CheckResult,
    Heartbeat,
    Policy,
    SchedulerState,
    WatchState,
    application_url,
    check_application,
    check_backups,
    decide,
    load_state,
    main,
    policy_from,
    process_start,
    process_uptime,
    read_heartbeat,
    save_state,
    watch,
    write_heartbeat,
)

PRODUCCION = Policy(restart_after=4, grace_seconds=45, enforce=True)
ARRANQUE = 123_456
"""El momento de arranque del proceso 1 de un contenedor, en tics desde el arranque del sistema."""


def _tras(
    estado: WatchState, *resultados: bool, vida: float = 600.0, politica: Policy = PRODUCCION
) -> tuple[WatchState, list[Action]]:
    """Aplica una serie de comprobaciones y devuelve el estado final y la acción de cada una."""
    acciones: list[Action] = []
    for correcto in resultados:
        estado, accion = decide(estado, ok=correcto, start=ARRANQUE, uptime=vida, policy=politica)
        acciones.append(accion)
    return estado, acciones


# ─────────────────────────────── la cuenta de fallos ───────────────────────────────


def test_los_fallos_seguidos_se_cuentan_y_un_acierto_los_pone_a_cero() -> None:
    estado, acciones = _tras(WatchState(), False, False, False)
    assert estado.failures == 3
    assert acciones == [Action.NONE] * 3
    estado, acciones = _tras(estado, True)
    assert estado.failures == 0
    assert acciones == [Action.NONE]


def test_al_llegar_al_umbral_en_produccion_se_termina_el_proceso_principal() -> None:
    """Docker lo marca enfermo tras 3 fallos (``retries``) y el vigilante lo termina al cuarto."""
    _, acciones = _tras(WatchState(), False, False, False, False)
    assert acciones == [Action.NONE, Action.NONE, Action.NONE, Action.TERMINATE]


def test_si_el_proceso_no_acaba_la_siguiente_comprobacion_mata_a_los_demas() -> None:
    """Uvicorn, al recibir SIGTERM, espera a que acaben las peticiones en curso, sin plazo: si la
    que lo tiene enfermo está colgada, no acabaría nunca."""
    _, acciones = _tras(WatchState(), False, False, False, False, False, False)
    assert acciones[3:] == [Action.TERMINATE, Action.KILL, Action.KILL]


def test_un_acierto_tras_la_senal_vuelve_a_empezar_la_cuenta() -> None:
    estado, _ = _tras(WatchState(), False, False, False, False, True)
    assert (estado.failures, estado.terminated) == (0, False)


def test_durante_el_arranque_los_fallos_no_cuentan() -> None:
    """Como el ``start_period`` de Docker: la aplicación tarda en arrancar y MongoDB en responder."""
    estado, acciones = _tras(WatchState(), False, False, False, False, False, vida=30.0)
    assert estado.failures == 0
    assert set(acciones) == {Action.NONE}


def test_tras_el_primer_acierto_el_arranque_ya_no_protege() -> None:
    """También como Docker: el periodo de arranque acaba con la primera comprobación correcta."""
    estado, _ = _tras(WatchState(), True, vida=10.0)
    estado, acciones = _tras(estado, False, False, False, False, vida=20.0)
    assert estado.failures == 4
    assert acciones[-1] is Action.TERMINATE


def test_fuera_de_produccion_el_vigilante_no_termina_nada() -> None:
    """Tabla 26: el reinicio automático es de producción. En desarrollo, reiniciar la aplicación
    cada dos minutos por un error de sintaxis a medio escribir solo taparía el error."""
    desarrollo = Policy(restart_after=4, grace_seconds=45, enforce=False)
    estado, acciones = _tras(WatchState(), *([False] * 10), politica=desarrollo)
    assert estado.failures == 10
    assert set(acciones) == {Action.NONE}


def test_un_contenedor_reiniciado_empieza_la_cuenta_de_cero() -> None:
    """El sistema de archivos del contenedor sobrevive al reinicio, y con él la cuenta: por eso se
    guarda junto al arranque del proceso 1, que cambia en cada reinicio."""
    viejo = WatchState(start=ARRANQUE - 1, failures=4, healthy_once=True, terminated=True)
    estado, accion = decide(viejo, ok=False, start=ARRANQUE, uptime=10.0, policy=PRODUCCION)
    assert estado == WatchState(start=ARRANQUE, failures=0, healthy_once=False, terminated=False)
    assert accion is Action.NONE


# ─────────────────────────────── el estado guardado ───────────────────────────────


def test_el_estado_se_guarda_y_se_lee_tal_cual(tmp_path: Path) -> None:
    ruta = tmp_path / "estado.json"
    estado = WatchState(start=ARRANQUE, failures=2, healthy_once=True, terminated=False)
    save_state(ruta, estado)
    assert load_state(ruta) == estado
    assert not list(tmp_path.glob("*.tmp")), "la escritura no deja archivos a medias"


@pytest.mark.parametrize("contenido", [None, "", "{no es json", '{"inicio": "x"}', "[]"])
def test_un_estado_ausente_o_danado_empieza_de_cero(tmp_path: Path, contenido: str | None) -> None:
    ruta = tmp_path / "estado.json"
    if contenido is not None:
        ruta.write_text(contenido, encoding="utf-8")
    assert load_state(ruta) == WatchState()


# ─────────────────────────────── el proceso 1 ───────────────────────────────


def _proc(tmp_path: Path, *, nombre: str, arranque: int, vida_del_sistema: str) -> Path:
    proc = tmp_path / "proc"
    (proc / "1").mkdir(parents=True)
    campos = ["S", "0", "1", "1", "0", "-1", "4194560"] + ["0"] * 12 + [str(arranque), "0", "0"]
    (proc / "1" / "stat").write_text(f"1 ({nombre}) {' '.join(campos)}\n", encoding="ascii")
    (proc / "uptime").write_text(f"{vida_del_sistema} 999.00\n", encoding="ascii")
    return proc


def test_el_arranque_del_proceso_1_se_lee_aunque_su_nombre_lleve_espacios_y_parentesis(
    tmp_path: Path,
) -> None:
    """El segundo campo de /proc/1/stat es el nombre del programa entre paréntesis, y puede
    contener ambos: se lee desde el último paréntesis."""
    proc = _proc(tmp_path, nombre="un (raro) nombre", arranque=4321, vida_del_sistema="100.50")
    assert process_start(proc) == 4321


def test_la_vida_del_proceso_1_es_la_del_sistema_menos_su_arranque(tmp_path: Path) -> None:
    proc = _proc(tmp_path, nombre="docker-init", arranque=5000, vida_del_sistema="80.25")
    assert process_uptime(proc, ticks_per_second=100) == pytest.approx(30.25)


# ─────────────────────────────── la aplicación ───────────────────────────────


@pytest.mark.parametrize(
    ("host", "puerto", "url"),
    [
        ("0.0.0.0", "8000", "http://127.0.0.1:8000/api/v1/health"),
        ("::", "8123", "http://[::1]:8123/api/v1/health"),
        ("10.1.2.3", "9000", "http://10.1.2.3:9000/api/v1/health"),
        ("fd00::7", "9000", "http://[fd00::7]:9000/api/v1/health"),
    ],
)
def test_la_comprobacion_llama_a_la_aplicacion_donde_dicen_ce_host_y_ce_puerto(
    host: str, puerto: str, url: str
) -> None:
    """RNF-POR-02: la dirección y el puerto no están escritos. Una aplicación que escucha en todas
    las direcciones se comprueba por la de bucle local."""
    assert application_url({"CE_HOST": host, "CE_PUERTO": puerto}) == url
    assert url.endswith(HEALTH_PATH)


class _Aplicacion(BaseHTTPRequestHandler):
    """Una aplicación de juguete: responde en la ruta de estado con el código que se le pida."""

    estado: ClassVar[int] = 200
    rutas: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        type(self).rutas.append(self.path)
        cuerpo = json.dumps({"estado": "operativo" if self.estado == 200 else "no_operativo"})
        self.send_response(self.estado)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo.encode())

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def aplicacion() -> Iterator[tuple[type[_Aplicacion], int]]:
    manejador = type("Aplicacion", (_Aplicacion,), {"estado": 200, "rutas": []})
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), manejador)
    hilo = threading.Thread(
        target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    hilo.start()
    try:
        yield manejador, servidor.server_address[1]
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo.join()


def test_la_aplicacion_esta_bien_si_su_comprobacion_de_estado_responde_200(
    aplicacion: tuple[type[_Aplicacion], int],
) -> None:
    manejador, puerto = aplicacion
    resultado = check_application(f"http://127.0.0.1:{puerto}{HEALTH_PATH}", timeout=5)
    assert resultado.ok
    assert manejador.rutas == [HEALTH_PATH]


def test_la_aplicacion_esta_mal_si_una_dependencia_suya_no_responde(
    aplicacion: tuple[type[_Aplicacion], int],
) -> None:
    """RNF-FIA-02: «que verifique también sus dependencias». La aplicación responde 503 cuando
    MongoDB no está operativa, y eso es un fallo de su comprobación."""
    manejador, puerto = aplicacion
    manejador.estado = 503
    resultado = check_application(f"http://127.0.0.1:{puerto}{HEALTH_PATH}", timeout=5)
    assert not resultado.ok
    assert "503" in resultado.reason


def test_la_aplicacion_esta_mal_si_no_responde() -> None:
    with socket.socket() as sonda:
        sonda.bind(("127.0.0.1", 0))
        puerto = sonda.getsockname()[1]
    resultado = check_application(f"http://127.0.0.1:{puerto}{HEALTH_PATH}", timeout=2)
    assert not resultado.ok
    assert "no responde" in resultado.reason


def test_la_comprobacion_no_pasa_por_ningun_proxy_del_entorno(
    aplicacion: tuple[type[_Aplicacion], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """urllib usa HTTP_PROXY si está en el entorno: la comprobación de un servicio local no debe
    depender de que exista, ni irse a otra máquina."""
    _, puerto = aplicacion
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    assert check_application(f"http://127.0.0.1:{puerto}{HEALTH_PATH}", timeout=5).ok


# ─────────────────────────────── las copias ───────────────────────────────

AHORA = 1_800_000_000.0


def test_el_latido_se_escribe_y_se_lee_tal_cual(tmp_path: Path) -> None:
    ruta = tmp_path / "latido.json"
    latido = Heartbeat(moment=AHORA, state=SchedulerState.WAITING, since=AHORA - 60, mongodb=True)
    write_heartbeat(ruta, latido)
    assert read_heartbeat(ruta) == latido


@pytest.mark.parametrize("contenido", [None, "", "{", '{"momento": 1}'])
def test_sin_latido_legible_no_hay_latido(tmp_path: Path, contenido: str | None) -> None:
    ruta = tmp_path / "latido.json"
    if contenido is not None:
        ruta.write_text(contenido, encoding="utf-8")
    assert read_heartbeat(ruta) is None


def _latido(
    tmp_path: Path,
    *,
    moment: float = AHORA - 10,
    state: SchedulerState = SchedulerState.WAITING,
    since: float = AHORA - 3600,
    mongodb: bool = True,
) -> Path:
    ruta = tmp_path / "latido.json"
    write_heartbeat(ruta, Heartbeat(moment=moment, state=state, since=since, mongodb=mongodb))
    return ruta


def test_las_copias_estan_bien_con_un_latido_reciente_y_mongodb_respondiendo(
    tmp_path: Path,
) -> None:
    assert check_backups(_latido(tmp_path), now=AHORA).ok


def test_las_copias_estan_mal_si_el_programador_no_da_senales_de_vida(tmp_path: Path) -> None:
    assert not check_backups(tmp_path / "no-existe.json", now=AHORA).ok
    viejo = _latido(tmp_path, moment=AHORA - HEARTBEAT_MAX_AGE_SECONDS - 1)
    resultado = check_backups(viejo, now=AHORA)
    assert not resultado.ok
    assert "programador" in resultado.reason


def test_las_copias_estan_mal_si_mongodb_no_le_responde(tmp_path: Path) -> None:
    """RNF-FIA-02: la dependencia de las copias es la base de datos."""
    resultado = check_backups(_latido(tmp_path, mongodb=False), now=AHORA)
    assert not resultado.ok
    assert "MongoDB" in resultado.reason


def test_una_copia_en_curso_no_es_un_programador_colgado(tmp_path: Path) -> None:
    """Mientras copia, el programador no late: una copia grande tarda más que un latido."""
    en_curso = _latido(
        tmp_path, state=SchedulerState.COPYING, moment=AHORA - 600, since=AHORA - 600
    )
    assert check_backups(en_curso, now=AHORA).ok


def test_una_copia_que_no_acaba_nunca_si_es_un_fallo(tmp_path: Path) -> None:
    eterna = _latido(
        tmp_path,
        state=SchedulerState.COPYING,
        moment=AHORA - BACKUP_MAX_SECONDS - 1,
        since=AHORA - BACKUP_MAX_SECONDS - 1,
    )
    assert not check_backups(eterna, now=AHORA).ok


# ─────────────────────────────── el vigilante entero ───────────────────────────────


class _Registro:
    def __init__(self) -> None:
        self.lineas: list[str] = []
        self.senales: list[Action] = []

    def escribir(self, linea: str) -> None:
        self.lineas.append(linea)

    def senalar(self, accion: Action) -> None:
        self.senales.append(accion)


def _vigila(
    tmp_path: Path, registro: _Registro, resultado: CheckResult, *, veces: int = 1
) -> list[int]:
    salida = io.StringIO()
    return [
        watch(
            "aplicacion",
            lambda: resultado,
            policy=PRODUCCION,
            state_path=tmp_path / "estado.json",
            start=lambda: ARRANQUE,
            uptime=lambda: 600.0,
            signal_processes=registro.senalar,
            log=registro.escribir,
            out=salida,
        )
        for _ in range(veces)
    ]


def test_el_vigilante_devuelve_lo_que_dice_la_comprobacion(tmp_path: Path) -> None:
    """Docker lee el código de salida: 0 es sano y 1 es enfermo."""
    registro = _Registro()
    assert _vigila(tmp_path, registro, CheckResult(True, "operativa")) == [0]
    assert _vigila(tmp_path, registro, CheckResult(False, "no responde"), veces=3) == [1, 1, 1]
    assert registro.senales == []


def test_al_terminar_el_proceso_lo_deja_escrito_en_el_registro_del_contenedor(
    tmp_path: Path,
) -> None:
    """Lo que escribe una comprobación solo se ve con docker inspect; el reinicio tiene que verse
    en docker compose logs, en el formato estructurado de la aplicación (RNF-FIA-04)."""
    registro = _Registro()
    _vigila(
        tmp_path, registro, CheckResult(False, "la comprobación de estado responde 503"), veces=4
    )
    assert registro.senales == [Action.TERMINATE]
    (linea,) = registro.lineas
    evento = json.loads(linea)
    assert evento["event"] == "vigilante_termina_el_proceso"
    assert evento["level"] == "warning"
    assert evento["servicio"] == "aplicacion"
    assert evento["fallos"] == 4
    assert evento["senal"] == "SIGTERM"
    assert evento["motivo"] == "la comprobación de estado responde 503"
    assert "timestamp" in evento


def test_la_orden_rechaza_un_servicio_que_no_conoce() -> None:
    with pytest.raises(SystemExit) as salida:
        main(["proxy", "--reiniciar-tras", "4", "--gracia", "45", "--limite", "8"], environ={})
    assert salida.value.code == 2


@pytest.mark.parametrize(
    ("entorno", "impone"), [("produccion", True), ("desarrollo", False), ("pruebas", False)]
)
def test_solo_produccion_termina_procesos(entorno: str, impone: bool) -> None:
    """Tabla 26: «reinicio automático» es una particularidad de producción. Lo decide CE_ENTORNO."""
    politica = policy_from({"CE_ENTORNO": entorno}, restart_after=4, grace_seconds=45)
    assert politica == Policy(restart_after=4, grace_seconds=45, enforce=impone)
