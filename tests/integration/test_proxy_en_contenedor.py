"""El proxy de verdad: su plantilla, sus puertos, sus errores y su comprobación de estado (E-28).

Las pruebas unitarias leen la plantilla del proxy como texto. Estas levantan ``nginx:1.31.6-alpine3.24``
con los mismos montajes y variables que ``docker-compose.yml``, delante de una aplicación de juguete
—otro Nginx que responde como la aplicación en las dos rutas que importan—, y comprueban lo que
llega al cliente:

- RF-COM-01 en vivo, con ``scripts/comprobar_despliegue.py``: el 301 a la misma ruta en el puerto
  HTTPS publicado, TLS 1.2 y 1.3 aceptados y TLS 1.1 rechazado, y las cabeceras de RF-COM-03;
- RNF-USA-07: con la aplicación parada, una página en español a la pantalla y el cuerpo de error
  común en JSON a ``/api/`` y ``/fragmentos/``, también cuando la negativa de un envío demasiado
  grande no puede llegar a la aplicación;
- RNF-FIA-02: la comprobación del proxy pasa si la aplicación responde, aunque sea para decir que
  está enferma, y falla si no responde; y el proxy arranca aunque la aplicación no exista, y la
  encuentra cuando vuelve;
- RNF-POR-02: el puerto de la aplicación es el de CE_PUERTO, que aquí no es el de siempre.

Escritas antes que la implementación.
"""

from __future__ import annotations

import http.client
import io
import json
import shutil
import socket
import ssl
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from contenedores import (
    NGINX_IMAGE,
    RAIZ,
    contenedor,
    docker,
    espera,
    estado,
    montaje,
    nombre_unico,
    puerto_libre,
    red,
)

sys.path.insert(0, str(RAIZ / "scripts"))

from comprobar_despliegue import Target, Verdict, check_redirect, check_tls_rejected, main

pytestmark = pytest.mark.integration

PUERTO_DE_LA_APLICACION = 8123
"""No el de siempre: así se ve que el proxy lo toma de CE_PUERTO."""

SALUD = {
    "estado": "operativo",
    "motorVersion": "1.0.0",
    "dependencias": [
        {"nombre": "motor_calculo", "estado": "operativo"},
        {"nombre": "mongodb", "estado": "operativo"},
    ],
}


def _aplicacion_de_juguete(estado_de_salud: int) -> str:
    cuerpo = json.dumps(
        SALUD if estado_de_salud == 200 else {**SALUD, "estado": "no_operativo"},
        separators=(",", ":"),
    )
    return f"""server {{
    listen {PUERTO_DE_LA_APLICACION};
    location = /api/v1/health {{
        default_type application/json;
        return {estado_de_salud} '{cuerpo}';
    }}
    location / {{
        default_type text/html;
        return 200 '<!doctype html><title>aplicacion</title>';
    }}
}}
"""


@dataclass(frozen=True)
class _Despliegue:
    red: str
    proxy: str
    aplicacion: str
    taller: Path
    puerto_http: int
    puerto_https: int

    @property
    def objetivo(self) -> Target:
        return Target(
            host="127.0.0.1",
            http_port=self.puerto_http,
            https_port=self.puerto_https,
            timeout=10.0,
        )


def _peticion(
    despliegue: _Despliegue, metodo: str, ruta: str, cuerpo: bytes | None = None
) -> tuple[int, dict[str, str], bytes]:
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    contexto.check_hostname = False
    contexto.verify_mode = ssl.CERT_NONE
    conexion = http.client.HTTPSConnection(
        "127.0.0.1", despliegue.puerto_https, context=contexto, timeout=15
    )
    try:
        conexion.request(metodo, ruta, body=cuerpo)
        respuesta = conexion.getresponse()
        return respuesta.status, dict(respuesta.getheaders()), respuesta.read()
    finally:
        conexion.close()


def _configura_la_aplicacion(taller: Path, nombre: str, estado_de_salud: int) -> None:
    """Copia la configuración al contenedor: un archivo montado no siempre se refresca dentro."""
    configuracion = taller / f"aplicacion-{estado_de_salud}.conf"
    configuracion.write_text(
        _aplicacion_de_juguete(estado_de_salud), encoding="utf-8", newline="\n"
    )
    docker("cp", str(configuracion), f"{nombre}:/etc/nginx/conf.d/default.conf")


def _arranca_la_aplicacion(red_: str, taller: Path, nombre: str) -> None:
    docker("create", "--name", nombre, "--network", red_, "--network-alias", "app", NGINX_IMAGE)
    _configura_la_aplicacion(taller, nombre, 200)
    docker("start", nombre)


def _para(nombre: str) -> None:
    docker("stop", "--time", "5", nombre, comprobar=False)
    docker("rm", "--force", nombre, comprobar=False)


def _estado_http(despliegue: _Despliegue, ruta: str) -> int | None:
    """El código con el que responde el proxy, o nada si todavía no responde."""
    try:
        estado_http, _, _ = _peticion(despliegue, "GET", ruta)
    except OSError:
        return None
    return estado_http


def _responde_la_aplicacion(despliegue: _Despliegue) -> bool:
    return _estado_http(despliegue, "/api/v1/health") == 200


@pytest.fixture(scope="module")
def despliegue(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Despliegue]:
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("el certificado del proxy se genera con openssl")
    taller = tmp_path_factory.mktemp("proxy")
    tls = taller / "tls"
    tls.mkdir()
    subprocess.run(
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
            "-keyout", str(tls / "clave.pem"), "-out", str(tls / "certificado.pem"),
        ],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    puerto_http, puerto_https = puerto_libre(), puerto_libre()
    with red(nombre_unico("red-proxy")) as nombre_de_red:
        aplicacion = nombre_unico("aplicacion-de-juguete")
        _arranca_la_aplicacion(nombre_de_red, taller, aplicacion)
        arranque = RAIZ / "nginx" / "arranque"
        argumentos = [
            "--network", nombre_de_red,
            "--publish", f"127.0.0.1:{puerto_http}:80",
            "--publish", f"127.0.0.1:{puerto_https}:443",
            "--env", "CE_ENTORNO=pruebas",
            "--env", "CE_SERVIDOR_NOMBRE=localhost",
            "--env", "CE_MAX_MB_ARCHIVO=1",
            "--env", f"CE_PUERTO={PUERTO_DE_LA_APLICACION}",
            "--env", f"CE_PUERTO_HTTPS={puerto_https}",
            "--env", "NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1",
            # Como en docker-compose.yml: sin el servidor de serie de la imagen.
            "--tmpfs", "/etc/nginx/conf.d",
            *montaje(RAIZ / "nginx" / "plantillas", "/etc/nginx/templates"),
            *montaje(arranque / "12-puertos.envsh", "/docker-entrypoint.d/12-puertos.envsh"),
            *montaje(
                arranque / "15-limite-de-subida.envsh",
                "/docker-entrypoint.d/15-limite-de-subida.envsh",
            ),
            *montaje(RAIZ / "nginx" / "errores", "/usr/share/nginx/errores"),
            *montaje(RAIZ / "scripts" / "vigilante.sh", "/ce-uda/vigilante.sh"),
            *montaje(tls, "/tls"),
            NGINX_IMAGE,
        ]  # fmt: skip
        try:
            with contenedor(nombre_unico("proxy"), *argumentos) as proxy:
                listo = _Despliegue(
                    nombre_de_red, proxy, aplicacion, taller, puerto_http, puerto_https
                )

                def arrancado() -> bool:
                    if estado(proxy) != "running":
                        registro = docker("logs", proxy, comprobar=False)
                        pytest.fail(f"El proxy no arranca:\n{registro.stdout}\n{registro.stderr}")
                    return _responde_la_aplicacion(listo)

                espera(arrancado, limite=60, motivo="el proxy no llega a la aplicación")
                yield listo
        finally:
            _para(aplicacion)


@pytest.fixture
def aplicacion_parada(despliegue: _Despliegue) -> Iterator[_Despliegue]:
    """La aplicación detenida mientras dura la prueba, y de vuelta al acabar."""
    _para(despliegue.aplicacion)
    try:
        yield despliegue
    finally:
        _arranca_la_aplicacion(despliegue.red, despliegue.taller, despliegue.aplicacion)
        espera(
            lambda: _responde_la_aplicacion(despliegue),
            limite=60,
            motivo="el proxy no vuelve a encontrar la aplicación",
        )


def _texto_del_error(codigo: int, extension: str) -> bytes:
    return (RAIZ / "nginx" / "errores" / f"{codigo}.{extension}").read_bytes()


# ─────────────────────────────── RF-COM-01 y RF-COM-03 en vivo ───────────────────────────────


def test_http_redirige_a_la_misma_ruta_en_el_puerto_https_publicado(
    despliegue: _Despliegue,
) -> None:
    """RF-COM-01. El 443 está publicado en otro puerto: redirigir a https://$host llevaría fuera."""
    hallazgo = check_redirect(despliegue.objetivo)
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail


def test_http_redirige_tambien_con_el_nombre_localhost(despliegue: _Despliegue) -> None:
    """El servidor de serie de la imagen de Nginx se llama «localhost» y ganaba por nombre: para
    ``http://localhost/`` respondía 404 en lugar de redirigir. Lo encontró la comprobación en vivo
    en la demostración de la E-28; ``localhost`` es además el nombre por defecto del despliegue."""
    local = Target(
        host="localhost",
        http_port=despliegue.puerto_http,
        https_port=despliegue.puerto_https,
        timeout=10.0,
    )
    hallazgo = check_redirect(local)
    assert hallazgo.verdict is Verdict.CORRECT, hallazgo.detail
    conf = docker("exec", despliegue.proxy, "ls", "/etc/nginx/conf.d").stdout.split()
    assert conf == ["calculadora.conf"]


def test_la_comprobacion_en_vivo_de_las_comunicaciones_da_todo_por_bueno(
    despliegue: _Despliegue,
) -> None:
    salida = io.StringIO()
    codigo = main(
        [
            "--servidor", "127.0.0.1",
            "--puerto-http", str(despliegue.puerto_http),
            "--puerto-https", str(despliegue.puerto_https),
        ],
        environ={},
        out=salida,
    )  # fmt: skip
    assert codigo == 0, salida.getvalue()


def test_tls_1_1_lo_rechaza_el_proxy(despliegue: _Despliegue) -> None:
    """Si el cliente de esta máquina no puede ni ofrecerlo, la comprobación lo dice y no concluye."""
    hallazgo = check_tls_rejected(despliegue.objetivo, ssl.TLSVersion.TLSv1_1)
    assert hallazgo.verdict in {Verdict.CORRECT, Verdict.INCONCLUSIVE}, hallazgo.detail


_FUERTES_EN_TLS_1_2 = frozenset(
    {
        "ECDHE-ECDSA-AES128-GCM-SHA256",
        "ECDHE-RSA-AES128-GCM-SHA256",
        "ECDHE-ECDSA-AES256-GCM-SHA384",
        "ECDHE-RSA-AES256-GCM-SHA384",
        "ECDHE-ECDSA-CHACHA20-POLY1305",
        "ECDHE-RSA-CHACHA20-POLY1305",
    }
)
"""Los de TLS 1.2 de la configuración intermedia de Mozilla, sin DHE: intercambio de claves con
secreto hacia adelante y cifrado autenticado."""


def _acepta_en_tls_1_2(despliegue: _Despliegue, cifrado: str) -> bool:
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    contexto.check_hostname = False
    contexto.verify_mode = ssl.CERT_NONE
    contexto.minimum_version = contexto.maximum_version = ssl.TLSVersion.TLSv1_2
    contexto.set_ciphers(f"{cifrado}:@SECLEVEL=0")
    try:
        with (
            socket.create_connection(("127.0.0.1", despliegue.puerto_https), timeout=10) as crudo,
            contexto.wrap_socket(crudo) as tls,
        ):
            negociado = tls.cipher()
            return negociado is not None and negociado[0] == cifrado
    except (ssl.SSLError, ConnectionResetError):
        return False


def test_en_tls_1_2_el_proxy_solo_acepta_cifrados_fuertes(despliegue: _Despliegue) -> None:
    """ASVS 4.0.3 V9.1.2: solo cifrados fuertes. Se ofrece al proxy, uno a uno, cada cifrado de TLS 1.2
    que sabe ofrecer el cliente de esta máquina, como hace testssl.sh, y se anota cuáles acepta.

    Sin ``ssl_ciphers``, Nginx aceptaba los suyos por defecto, entre ellos suites CBC y sin secreto
    hacia adelante. TLS 1.3 solo tiene suites de cifrado autenticado.
    """
    cliente = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cliente.set_ciphers("ALL:@SECLEVEL=0")
    ofrecibles = sorted({c["name"] for c in cliente.get_ciphers() if c["protocol"] == "TLSv1.2"})
    aceptados = {cifrado for cifrado in ofrecibles if _acepta_en_tls_1_2(despliegue, cifrado)}
    assert aceptados, "el proxy no acepta ningún cifrado de TLS 1.2"
    assert aceptados <= _FUERTES_EN_TLS_1_2, sorted(aceptados - _FUERTES_EN_TLS_1_2)


# ─────────────────────────────── RNF-FIA-02 ───────────────────────────────


def _comprobacion_del_proxy(despliegue: _Despliegue) -> int:
    return docker(
        "exec", despliegue.proxy,
        "wget", "--quiet", "--output-document=/dev/null", "http://127.0.0.1/estado-del-proxy",
        comprobar=False,
    ).returncode  # fmt: skip


def test_la_comprobacion_del_proxy_pasa_si_la_aplicacion_responde(despliegue: _Despliegue) -> None:
    assert _comprobacion_del_proxy(despliegue) == 0


def test_la_comprobacion_del_proxy_pasa_aunque_la_aplicacion_diga_que_esta_enferma(
    despliegue: _Despliegue,
) -> None:
    """Una aplicación que responde 503 porque MongoDB no está es una aplicación que responde: su
    dependencia la vigila ella, y reiniciar el proxy no lo arreglaría."""
    _configura_la_aplicacion(despliegue.taller, despliegue.aplicacion, 503)
    docker("exec", despliegue.aplicacion, "nginx", "-s", "reload")
    try:
        espera(
            lambda: _estado_http(despliegue, "/api/v1/health") == 503,
            limite=30,
            motivo="la aplicación de juguete no se ha puesto enferma",
        )
        assert _comprobacion_del_proxy(despliegue) == 0
    finally:
        _configura_la_aplicacion(despliegue.taller, despliegue.aplicacion, 200)
        docker("exec", despliegue.aplicacion, "nginx", "-s", "reload")
        espera(lambda: _responde_la_aplicacion(despliegue), limite=30, motivo="no se ha curado")


def test_la_comprobacion_del_proxy_falla_si_la_aplicacion_no_responde(
    aplicacion_parada: _Despliegue,
) -> None:
    assert _comprobacion_del_proxy(aplicacion_parada) != 0


def test_el_proxy_arranca_aunque_la_aplicacion_no_exista_y_la_encuentra_al_volver(
    aplicacion_parada: _Despliegue,
) -> None:
    """Sin ``resolve``, Nginx no arranca si no resuelve ``app``: un proxy reiniciado por su vigilante
    con la aplicación parada se quedaría parado también, y no podría ni explicar el error."""
    docker("restart", "--time", "5", aplicacion_parada.proxy)
    espera(
        lambda: estado(aplicacion_parada.proxy) == "running",
        limite=30,
        motivo="el proxy no vuelve a arrancar",
    )
    espera(
        lambda: _estado_http(aplicacion_parada, "/") in APLICACION_PARADA,
        limite=30,
        motivo="el proxy no responde con la aplicación parada",
    )
    # Al acabar, la fijación vuelve a arrancar la aplicación y espera a que el proxy la encuentre.


# ─────────────────────────────── RNF-USA-07 ───────────────────────────────

APLICACION_PARADA = {502, 504}
"""Parada del todo, 502. Recién parada, puede ser un 504: la dirección del contenedor que ya no
existe no rechaza la conexión, se pierde hasta que vence el plazo, y el proxy tarda unos segundos
en volver a preguntar por ella. En los dos casos, con la explicación del 502: la aplicación no
responde (``$ce_pagina_del_504`` en la plantilla)."""


def test_con_la_aplicacion_parada_la_pantalla_recibe_una_pagina_en_espanol(
    aplicacion_parada: _Despliegue,
) -> None:
    for ruta in ("/", "/glosario"):
        estado_http, cabeceras, cuerpo = _peticion(aplicacion_parada, "GET", ruta)
        assert estado_http in APLICACION_PARADA
        assert cabeceras["Content-Type"].startswith("text/html")
        assert cuerpo == _texto_del_error(502, "html")
        # Las cabeceras de RF-COM-03 también en los errores: «always».
        for cabecera in ("Content-Security-Policy", "Strict-Transport-Security"):
            assert cabecera in cabeceras


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [
        ("GET", "/api/v1/catalog"),
        ("POST", "/api/v1/analyses"),
        ("POST", "/fragmentos/rejilla/celdas"),
    ],
)
def test_con_la_aplicacion_parada_la_api_y_los_fragmentos_reciben_el_error_comun(
    aplicacion_parada: _Despliegue, metodo: str, ruta: str
) -> None:
    """RF-API-03 y RNF-USA-07. El JavaScript de la rejilla enseña el «mensaje» del cuerpo."""
    estado_http, cabeceras, cuerpo = _peticion(aplicacion_parada, metodo, ruta, b"{}")
    assert estado_http in APLICACION_PARADA
    assert cabeceras["Content-Type"].startswith("application/json")
    assert json.loads(cuerpo) == json.loads(_texto_del_error(502, "json"))


ENVIO_DEMASIADO_GRANDE = b"[" + b"0," * (768 * 1024) + b"0]"
"""Algo más de 1,5 MB: el proxy de la prueba admite 1 MB (CE_MAX_MB_ARCHIVO=1)."""


def test_un_envio_demasiado_grande_con_la_aplicacion_parada_recibe_el_error_del_proxy(
    aplicacion_parada: _Despliegue,
) -> None:
    """La negativa del 413 la escribe la aplicación (RNF-REN-04). Si no responde, el proxy la
    sustituye por su 502, en vez de la página de Nginx. Por HTTP/1.1."""
    estado_http, cabeceras, cuerpo = _peticion(
        aplicacion_parada, "POST", "/api/v1/datasets", ENVIO_DEMASIADO_GRANDE
    )
    assert estado_http in APLICACION_PARADA
    assert cabeceras["Content-Type"].startswith("application/json")
    assert json.loads(cuerpo) == json.loads(_texto_del_error(502, "json"))


@pytest.mark.parametrize("ruta", ["/api/v1/datasets", "/api/v1/datasets/import", "/pagina"])
def test_lo_mismo_por_http2_que_es_lo_que_usan_los_navegadores(
    aplicacion_parada: _Despliegue, ruta: str
) -> None:
    """Por HTTP/2, Nginx no da por descartado el cuerpo tras el 413, y la página del 502 volvía a
    pasar por el límite de tamaño: 413 otra vez, diez veces, y un 500 de Nginx en inglés.
    Encontrado al preparar estas pruebas (E-28). Python no habla HTTP/2: lo pide el curl de la
    imagen de Nginx."""
    docker(
        "exec", aplicacion_parada.proxy, "sh", "-c",
        "head -c 2000000 /dev/zero > /tmp/envio-demasiado-grande",
    )  # fmt: skip
    salida = docker(
        "exec", aplicacion_parada.proxy,
        "curl", "--silent", "--insecure", "--http2", "--max-time", "30",
        "--output", "/dev/stdout", "--write-out", "\n%{http_version} %{http_code}",
        "--request", "POST", "--data-binary", "@/tmp/envio-demasiado-grande",
        f"https://127.0.0.1{ruta}",
    ).stdout  # fmt: skip
    cuerpo, _, final = salida.rpartition("\n")
    assert final in {f"2 {codigo}" for codigo in APLICACION_PARADA}, salida[-300:]
    formato = "html" if ruta == "/pagina" else "json"
    esperado = _texto_del_error(502, formato).decode()
    assert cuerpo.replace("\r\n", "\n").strip() == esperado.replace("\r\n", "\n").strip()


@pytest.mark.parametrize(
    "ruta", ["/interno/subida-demasiado-grande", "/errores-del-proxy/502.html"]
)
def test_las_rutas_internas_del_proxy_no_se_ven_desde_fuera_y_se_explican(
    despliegue: _Despliegue, ruta: str
) -> None:
    estado_http, _, cuerpo = _peticion(despliegue, "GET", ruta)
    assert estado_http == 404
    assert cuerpo == _texto_del_error(404, "html")
