"""La comprobación en vivo de las comunicaciones de un despliegue (E-28, RF-COM-01, RF-COM-03).

RF-COM-01 se verifica por prueba y por inspección. La inspección son las pruebas que leen la
plantilla del proxy; la prueba, hasta la E-28, no existía: nadie había comprobado contra el proxy
en marcha que el HTTP redirige a la misma ruta en HTTPS, que TLS 1.2 y 1.3 conectan y que TLS 1.1
se rechaza. ``scripts/comprobar_despliegue.py`` lo comprueba contra cualquier despliegue.

Aquí se comprueba el propio comprobador, contra servidores locales de verdad —HTTP y TLS de la
biblioteca estándar, con un certificado propio—: que da por buena una configuración buena y, sobre
todo, que da por mala una mala. Contra el proxy de verdad, con su plantilla, se comprueba en
``tests/integration/test_proxy_en_contenedor.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import io
import json
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import comprobar_despliegue
from comprobar_despliegue import (
    REDIRECT_PROBE_PATH,
    SECURITY_HEADERS,
    Finding,
    Target,
    Verdict,
    check_health,
    check_redirect,
    check_security_headers,
    check_tls_accepted,
    check_tls_rejected,
    classify_rejection,
    https_url,
    main,
    print_report,
    target_from,
)

# ─────────────────────────────── servidores de juguete ───────────────────────────────


@dataclass
class _Respuestas:
    """Lo que responde el servidor de juguete, cambiable en cada prueba."""

    estado_redireccion: int = 301
    destino: Callable[[str], str] = field(default=lambda ruta: ruta)
    cabeceras: dict[str, str] = field(
        default_factory=lambda: {
            "Content-Security-Policy": "default-src 'self'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        }
    )
    estado_salud: int = 200
    salud: dict[str, object] = field(
        default_factory=lambda: {
            "estado": "operativo",
            "motorVersion": "1.0.0",
            "dependencias": [
                {"nombre": "motor_calculo", "estado": "operativo"},
                {"nombre": "mongodb", "estado": "operativo"},
            ],
        }
    )


def _manejador(respuestas: _Respuestas, *, redirige: bool) -> type[BaseHTTPRequestHandler]:
    class Manejador(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if redirige:
                self.send_response(respuestas.estado_redireccion)
                self.send_header("Location", respuestas.destino(self.path))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/api/v1/health":
                cuerpo = json.dumps(respuestas.salud).encode()
                self.send_response(respuestas.estado_salud)
                self.send_header("Content-Type", "application/json")
            else:
                cuerpo = b"<!doctype html><title>pantalla</title>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            for nombre, valor in respuestas.cabeceras.items():
                self.send_header(nombre, valor)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Manejador


@pytest.fixture(scope="module")
def certificado(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Un certificado propio para 127.0.0.1, como el que genera el arranque del despliegue."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("generar el certificado de las pruebas necesita openssl en el PATH")
    taller = tmp_path_factory.mktemp("tls")
    clave, certificado = taller / "clave.pem", taller / "certificado.pem"
    subprocess.run(
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
            "-keyout", str(clave), "-out", str(certificado),
        ],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    return certificado, clave


def _contexto_de_servidor(
    certificado: tuple[Path, Path], *, minimo: ssl.TLSVersion, maximo: ssl.TLSVersion
) -> ssl.SSLContext:
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(certificado[0], certificado[1])
    with warnings.catch_warnings():
        # Python desaconseja TLS 1.1, que es justo lo que se quiere ofrecer en una prueba.
        warnings.simplefilter("ignore", DeprecationWarning)
        contexto.minimum_version = minimo
        contexto.maximum_version = maximo
    if minimo < ssl.TLSVersion.TLSv1_2:
        contexto.set_ciphers("DEFAULT:@SECLEVEL=0")
    return contexto


class _ServidorCallado(ThreadingHTTPServer):
    """Un saludo TLS rechazado es lo que se prueba, no un error que escribir en la consola."""

    def handle_error(self, request: object, client_address: object) -> None:
        return


class _Servidor:
    def __init__(
        self, manejador: type[BaseHTTPRequestHandler], contexto: ssl.SSLContext | None
    ) -> None:
        self.http = _ServidorCallado(("127.0.0.1", 0), manejador)
        if contexto is not None:
            self.http.socket = contexto.wrap_socket(self.http.socket, server_side=True)
        self.puerto: int = self.http.server_address[1]
        self.hilo = threading.Thread(
            target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.hilo.start()

    def cerrar(self) -> None:
        self.http.shutdown()
        self.http.server_close()
        self.hilo.join()


@pytest.fixture
def respuestas() -> _Respuestas:
    return _Respuestas()


@pytest.fixture
def https(certificado: tuple[Path, Path], respuestas: _Respuestas) -> Iterator[_Servidor]:
    """Como el proxy: TLS 1.2 y 1.3, y nada más."""
    contexto = _contexto_de_servidor(
        certificado, minimo=ssl.TLSVersion.TLSv1_2, maximo=ssl.TLSVersion.TLSv1_3
    )
    servidor = _Servidor(_manejador(respuestas, redirige=False), contexto)
    try:
        yield servidor
    finally:
        servidor.cerrar()


@pytest.fixture
def http(respuestas: _Respuestas) -> Iterator[_Servidor]:
    servidor = _Servidor(_manejador(respuestas, redirige=True), None)
    try:
        yield servidor
    finally:
        servidor.cerrar()


def _objetivo(http_puerto: int, https_puerto: int) -> Target:
    return Target(host="127.0.0.1", http_port=http_puerto, https_port=https_puerto, timeout=5.0)


def _puerto_cerrado() -> int:
    with socket.socket() as sonda:
        sonda.bind(("127.0.0.1", 0))
        puerto: int = sonda.getsockname()[1]
    return puerto


# ─────────────────────────────── HTTP → HTTPS ───────────────────────────────


@pytest.mark.parametrize(
    ("host", "puerto", "esperado"),
    [
        ("localhost", 443, "https://localhost/x?y=1"),
        ("localhost", 18443, "https://localhost:18443/x?y=1"),
        ("fd00::7", 8443, "https://[fd00::7]:8443/x?y=1"),
    ],
)
def test_la_direccion_https_omite_el_puerto_por_defecto(
    host: str, puerto: int, esperado: str
) -> None:
    assert https_url(Target(host=host, http_port=80, https_port=puerto), "/x?y=1") == esperado


def test_un_301_a_la_misma_ruta_en_https_es_correcto(
    http: _Servidor, respuestas: _Respuestas
) -> None:
    """RF-COM-01: «Las peticiones en HTTP deberán redirigirse a HTTPS»."""
    objetivo = _objetivo(http.puerto, 18443)
    respuestas.destino = lambda ruta: https_url(objetivo, ruta)
    hallazgo = check_redirect(objetivo)
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail
    assert REDIRECT_PROBE_PATH in hallazgo.detail


@pytest.mark.parametrize(
    ("estado", "destino"),
    [
        (302, lambda ruta: f"https://127.0.0.1:18443{ruta}"),
        (301, lambda ruta: f"https://127.0.0.1{ruta}"),
        (301, lambda ruta: "https://127.0.0.1:18443/"),
        (301, lambda ruta: f"http://127.0.0.1:18443{ruta}"),
        (301, lambda ruta: f"https://otra.maquina:18443{ruta}"),
        (200, lambda ruta: ""),
    ],
    ids=["temporal", "otro-puerto", "otra-ruta", "sin-https", "otra-maquina", "sin-redireccion"],
)
def test_cualquier_otra_respuesta_del_http_es_un_fallo(
    http: _Servidor, respuestas: _Respuestas, estado: int, destino: Callable[[str], str]
) -> None:
    respuestas.estado_redireccion = estado
    respuestas.destino = destino
    hallazgo = check_redirect(_objetivo(http.puerto, 18443))
    assert hallazgo.verdict is Verdict.FAILED, hallazgo.detail


def test_un_http_que_no_responde_es_un_fallo() -> None:
    assert check_redirect(_objetivo(_puerto_cerrado(), 443)).verdict is Verdict.FAILED


# ─────────────────────────────── versiones de TLS ───────────────────────────────


@pytest.mark.parametrize("version", [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
def test_tls_1_2_y_1_3_conectan_con_un_servidor_que_los_admite(
    https: _Servidor, version: ssl.TLSVersion
) -> None:
    hallazgo = check_tls_accepted(_objetivo(80, https.puerto), version)
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail


def test_una_version_que_el_servidor_no_admite_es_un_fallo_si_se_exige(
    certificado: tuple[Path, Path], respuestas: _Respuestas
) -> None:
    solo_13 = _contexto_de_servidor(
        certificado, minimo=ssl.TLSVersion.TLSv1_3, maximo=ssl.TLSVersion.TLSv1_3
    )
    servidor = _Servidor(_manejador(respuestas, redirige=False), solo_13)
    try:
        hallazgo = check_tls_accepted(_objetivo(80, servidor.puerto), ssl.TLSVersion.TLSv1_2)
    finally:
        servidor.cerrar()
    assert hallazgo.verdict is Verdict.FAILED, hallazgo.detail


@pytest.fixture(scope="module")
def cliente_habla_tls_1_1(certificado: tuple[Path, Path]) -> bool:
    """Si el OpenSSL de esta máquina es capaz de negociar TLS 1.1 consigo mismo."""
    servidor_ctx = _contexto_de_servidor(
        certificado, minimo=ssl.TLSVersion.TLSv1_1, maximo=ssl.TLSVersion.TLSv1_1
    )
    cliente_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cliente_ctx.check_hostname = False
    cliente_ctx.verify_mode = ssl.CERT_NONE
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            cliente_ctx.minimum_version = ssl.TLSVersion.TLSv1_1
            cliente_ctx.maximum_version = ssl.TLSVersion.TLSv1_1
        cliente_ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
        escucha = socket.create_server(("127.0.0.1", 0))
    except (ValueError, ssl.SSLError):
        return False
    resultado: list[bool] = []

    def aceptar() -> None:
        conexion, _ = escucha.accept()
        try:
            with servidor_ctx.wrap_socket(conexion, server_side=True):
                resultado.append(True)
        except (ssl.SSLError, OSError):
            resultado.append(False)

    hilo = threading.Thread(target=aceptar, daemon=True)
    hilo.start()
    try:
        with (
            socket.create_connection(escucha.getsockname(), timeout=5) as crudo,
            cliente_ctx.wrap_socket(crudo, server_hostname="localhost"),
        ):
            pass
    except (ssl.SSLError, OSError):
        pass
    hilo.join(timeout=5)
    escucha.close()
    return resultado == [True]


def test_tls_1_1_rechazado_por_el_servidor_es_correcto(
    https: _Servidor, cliente_habla_tls_1_1: bool
) -> None:
    """RF-COM-01: «TLS 1.2 o superior». Si el cliente de esta máquina no puede ni ofrecer TLS 1.1,
    la comprobación no concluye y lo dice; no lo da por rechazado."""
    hallazgo = check_tls_rejected(_objetivo(80, https.puerto), ssl.TLSVersion.TLSv1_1)
    esperado = Verdict.CORRECT if cliente_habla_tls_1_1 else Verdict.INCONCLUSIVE
    assert hallazgo.verdict is esperado, hallazgo.detail


def test_tls_1_1_aceptado_por_el_servidor_es_un_fallo(
    certificado: tuple[Path, Path], respuestas: _Respuestas, cliente_habla_tls_1_1: bool
) -> None:
    if not cliente_habla_tls_1_1:
        pytest.skip("el OpenSSL de esta máquina no negocia TLS 1.1 ni consigo mismo")
    permisivo = _contexto_de_servidor(
        certificado, minimo=ssl.TLSVersion.TLSv1_1, maximo=ssl.TLSVersion.TLSv1_3
    )
    servidor = _Servidor(_manejador(respuestas, redirige=False), permisivo)
    try:
        hallazgo = check_tls_rejected(_objetivo(80, servidor.puerto), ssl.TLSVersion.TLSv1_1)
    finally:
        servidor.cerrar()
    assert hallazgo.verdict is Verdict.FAILED, hallazgo.detail
    assert "TLSv1.1" in hallazgo.detail


@pytest.mark.parametrize(
    ("motivo", "veredicto"),
    [
        ("NO_PROTOCOLS_AVAILABLE", Verdict.INCONCLUSIVE),
        ("NO_CIPHERS_AVAILABLE", Verdict.INCONCLUSIVE),
        ("TLSV1_ALERT_PROTOCOL_VERSION", Verdict.CORRECT),
        ("UNSUPPORTED_PROTOCOL", Verdict.CORRECT),
        ("SSLV3_ALERT_HANDSHAKE_FAILURE", Verdict.CORRECT),
    ],
)
def test_un_error_del_propio_cliente_no_se_confunde_con_un_rechazo_del_servidor(
    motivo: str, veredicto: Verdict
) -> None:
    """NO_PROTOCOLS_AVAILABLE y NO_CIPHERS_AVAILABLE los da OpenSSL antes de enviar nada: el
    servidor no ha llegado a rechazar ni a aceptar."""
    error = ssl.SSLError(1, motivo)
    error.reason = motivo
    assert classify_rejection(error) is veredicto


def test_si_el_cliente_local_no_puede_ofrecer_la_version_no_concluye(
    https: _Servidor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def sin_tls_1_1(*_: object, **__: object) -> ssl.SSLContext:
        raise ValueError("Unsupported protocol version 0x302")

    monkeypatch.setattr(comprobar_despliegue, "client_context", sin_tls_1_1)
    hallazgo = check_tls_rejected(_objetivo(80, https.puerto), ssl.TLSVersion.TLSv1_1)
    assert hallazgo.verdict is Verdict.INCONCLUSIVE
    assert "cliente" in hallazgo.detail


def test_un_servidor_que_no_responde_es_un_fallo_y_no_un_rechazo() -> None:
    objetivo = _objetivo(80, _puerto_cerrado())
    assert check_tls_accepted(objetivo, ssl.TLSVersion.TLSv1_2).verdict is Verdict.FAILED
    assert check_tls_rejected(objetivo, ssl.TLSVersion.TLSv1_1).verdict is not Verdict.CORRECT


# ─────────────────────────────── cabeceras y estado ───────────────────────────────


def test_las_cuatro_cabeceras_de_rf_com_03_presentes_es_correcto(https: _Servidor) -> None:
    hallazgo = check_security_headers(_objetivo(80, https.puerto), "/")
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail
    assert set(SECURITY_HEADERS) == {
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "Referrer-Policy",
        "Strict-Transport-Security",
    }


@pytest.mark.parametrize("ausente", SECURITY_HEADERS)
def test_una_cabecera_de_seguridad_ausente_es_un_fallo_que_la_nombra(
    https: _Servidor, respuestas: _Respuestas, ausente: str
) -> None:
    del respuestas.cabeceras[ausente]
    hallazgo = check_security_headers(_objetivo(80, https.puerto), "/")
    assert hallazgo.verdict is Verdict.FAILED
    assert ausente in hallazgo.detail


def test_nosniff_con_otro_valor_no_vale(https: _Servidor, respuestas: _Respuestas) -> None:
    respuestas.cabeceras["X-Content-Type-Options"] = "sniff"
    assert check_security_headers(_objetivo(80, https.puerto), "/").verdict is Verdict.FAILED


def test_la_salud_con_mongodb_operativa_es_correcta(https: _Servidor) -> None:
    hallazgo = check_health(_objetivo(80, https.puerto))
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail


def test_la_salud_con_503_o_con_mongodb_caida_es_un_fallo(
    https: _Servidor, respuestas: _Respuestas
) -> None:
    respuestas.estado_salud = 503
    assert check_health(_objetivo(80, https.puerto)).verdict is Verdict.FAILED
    respuestas.estado_salud = 200
    respuestas.salud = {
        "estado": "operativo",
        "dependencias": [{"nombre": "mongodb", "estado": "no_operativo"}],
    }
    assert check_health(_objetivo(80, https.puerto)).verdict is Verdict.FAILED


# ─────────────────────────────── la orden ───────────────────────────────


def test_el_informe_devuelve_1_si_algo_falla_y_dice_lo_que_no_concluye() -> None:
    salida = io.StringIO()
    codigo = print_report(
        [
            Finding("TLS 1.2 conecta", Verdict.CORRECT, "TLSv1.2"),
            Finding("TLS 1.1 se rechaza", Verdict.INCONCLUSIVE, "el cliente local no puede"),
        ],
        out=salida,
    )
    assert codigo == 0
    assert "sin concluir" in salida.getvalue()
    salida = io.StringIO()
    codigo = print_report([Finding("HTTP redirige", Verdict.FAILED, "responde 200")], out=salida)
    assert codigo == 1
    assert "falla" in salida.getvalue()


def test_sin_argumentos_la_orden_apunta_donde_publica_compose() -> None:
    """Las mismas variables que el despliegue: CE_SERVIDOR_NOMBRE, CE_PUERTO_HTTP y CE_PUERTO_HTTPS."""
    assert target_from([], {}) == Target(host="localhost", http_port=80, https_port=443)
    entorno = {
        "CE_SERVIDOR_NOMBRE": "calc.local",
        "CE_PUERTO_HTTP": "18080",
        "CE_PUERTO_HTTPS": "18443",
    }
    assert target_from([], entorno) == Target(host="calc.local", http_port=18080, https_port=18443)
    assert target_from(["--servidor", "127.0.0.1", "--puerto-https", "9443"], entorno) == Target(
        host="127.0.0.1", http_port=18080, https_port=9443
    )


def test_la_orden_contra_un_despliegue_de_juguete_da_todo_correcto(
    http: _Servidor, https: _Servidor, respuestas: _Respuestas, cliente_habla_tls_1_1: bool
) -> None:
    objetivo = _objetivo(http.puerto, https.puerto)
    respuestas.destino = lambda ruta: https_url(objetivo, ruta)
    salida = io.StringIO()
    codigo = main(
        [
            "--servidor", "127.0.0.1",
            "--puerto-http", str(http.puerto),
            "--puerto-https", str(https.puerto),
        ],
        environ={},
        out=salida,
    )  # fmt: skip
    assert codigo == 0, salida.getvalue()
    texto = salida.getvalue()
    assert texto.count("correcto") >= (6 if cliente_habla_tls_1_1 else 5)
