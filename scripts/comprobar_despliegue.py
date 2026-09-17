"""Comprobación en vivo de las comunicaciones de un despliegue en marcha (RF-COM-01, RF-COM-03).

RF-COM-01 se verifica por prueba y por inspección: «Toda comunicación entre el navegador y el
servidor deberá realizarse sobre HTTPS con TLS 1.2 o superior. Las peticiones en HTTP deberán
redirigirse a HTTPS.» La inspección es la de la plantilla del proxy; esto es la prueba, contra el
proxy de verdad y desde fuera, como llega un navegador:

1. el HTTP responde 301 hacia la misma ruta, con su consulta, en el puerto HTTPS publicado;
2. TLS 1.2 y TLS 1.3 conectan;
3. TLS 1.1 se rechaza. Si el OpenSSL de esta máquina no puede ni ofrecerlo, no se da por
   rechazado: se dice que no se ha podido comprobar;
4. llegan las cuatro cabeceras de seguridad de RF-COM-03, en la pantalla y en la interfaz;
5. ``/api/v1/health`` responde 200, con MongoDB operativa.

Uso, contra el despliegue de esta máquina o contra cualquier otro::

    python scripts/comprobar_despliegue.py
    python scripts/comprobar_despliegue.py --servidor localhost --puerto-http 18080 --puerto-https 18443
    python tasks.py comunicaciones

Sin argumentos toma el servidor y los puertos de las mismas variables que ``docker-compose.yml``:
CE_SERVIDOR_NOMBRE, CE_PUERTO_HTTP y CE_PUERTO_HTTPS, con ``localhost``, 80 y 443 por defecto. El
certificado propio del primer arranque no lo firma nadie conocido, así que por defecto no se
verifica; con ``--ca`` se verifica contra la autoridad que se indique.

Sale con 0 si todo lo comprobado es correcto, aunque algo no se haya podido comprobar, y con 1 si
algo falla. No necesita nada fuera de la biblioteca estándar.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import socket
import ssl
import sys
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, TextIO
from urllib.parse import urlsplit

__all__ = [
    "HEALTH_PATH",
    "REDIRECT_PROBE_PATH",
    "SECURITY_HEADERS",
    "Finding",
    "Target",
    "Verdict",
    "check_health",
    "check_redirect",
    "check_security_headers",
    "check_tls_accepted",
    "check_tls_rejected",
    "classify_rejection",
    "client_context",
    "https_url",
    "main",
    "print_report",
    "run_checks",
    "target_from",
]

REDIRECT_PROBE_PATH: Final = "/api/v1/health?comprobacion=rf-com-01"
"""Una ruta con consulta: la redirección tiene que conservar las dos."""

HEALTH_PATH: Final = "/api/v1/health"

SECURITY_HEADERS: Final = (
    "Content-Security-Policy",
    "X-Content-Type-Options",
    "Referrer-Policy",
    "Strict-Transport-Security",
)
"""Las cuatro que nombra RF-COM-03."""

_OPENSSL_NAMES: Final = {
    ssl.TLSVersion.TLSv1_1: "TLSv1.1",
    ssl.TLSVersion.TLSv1_2: "TLSv1.2",
    ssl.TLSVersion.TLSv1_3: "TLSv1.3",
}

CLIENT_CANNOT_OFFER: Final = frozenset({"NO_PROTOCOLS_AVAILABLE", "NO_CIPHERS_AVAILABLE"})
"""Errores que OpenSSL da antes de enviar nada: el servidor no ha llegado a responder."""

SERVER_REJECTIONS: Final = frozenset(
    {
        # El servidor responde con la alerta de versión no admitida: es lo que hace Nginx.
        "TLSV1_ALERT_PROTOCOL_VERSION",
        # El servidor responde con una versión que el cliente no ha ofrecido.
        "UNSUPPORTED_PROTOCOL",
        "WRONG_VERSION_NUMBER",
        # El servidor corta el saludo sin aceptar nada de lo ofrecido.
        "SSLV3_ALERT_HANDSHAKE_FAILURE",
        "UNEXPECTED_EOF_WHILE_READING",
    }
)


class Verdict(StrEnum):
    CORRECT = "correcto"
    FAILED = "falla"
    INCONCLUSIVE = "sin concluir"


@dataclass(frozen=True)
class Finding:
    check: str
    verdict: Verdict
    detail: str


@dataclass(frozen=True)
class Target:
    host: str
    http_port: int
    https_port: int
    ca_file: Path | None = None
    timeout: float = 10.0


def _host_in_url(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def https_url(target: Target, path: str) -> str:
    """La dirección HTTPS de una ruta del despliegue, sin el puerto si es el 443."""
    port = "" if target.https_port == 443 else f":{target.https_port}"
    return f"https://{_host_in_url(target.host)}{port}{path}"


def _label(version: ssl.TLSVersion) -> str:
    return _OPENSSL_NAMES[version].replace("TLSv", "TLS ")


def client_context(target: Target, version: ssl.TLSVersion) -> ssl.SSLContext:
    """Un cliente TLS que solo ofrece ``version``.

    Levanta ``ValueError`` o ``ssl.SSLError`` si el OpenSSL de esta máquina no puede ofrecerla.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if target.ca_file is None:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    else:
        context.load_verify_locations(target.ca_file)
    with warnings.catch_warnings():
        # Python desaconseja TLS 1.1; aquí se ofrece a propósito, para ver que el servidor lo rechaza.
        warnings.simplefilter("ignore", DeprecationWarning)
        context.minimum_version = version
        context.maximum_version = version
    if version < ssl.TLSVersion.TLSv1_2:
        # Con el nivel de seguridad por defecto, OpenSSL 3 no ofrece ningún cifrado para TLS 1.1.
        context.set_ciphers("DEFAULT:@SECLEVEL=0")
    return context


def _handshake(target: Target, context: ssl.SSLContext) -> str:
    with (
        socket.create_connection((target.host, target.https_port), timeout=target.timeout) as raw,
        context.wrap_socket(raw, server_hostname=target.host) as tls,
    ):
        return tls.version() or "desconocida"


def _unreachable(target: Target, port: int, error: BaseException) -> str:
    return f"no se ha podido conectar con {target.host}:{port} ({type(error).__name__})"


def check_tls_accepted(target: Target, version: ssl.TLSVersion) -> Finding:
    """Que el servidor acepta ``version`` y la negocia."""
    name = f"{_label(version)} conecta"
    try:
        context = client_context(target, version)
    except (ValueError, ssl.SSLError) as error:
        return Finding(
            name, Verdict.INCONCLUSIVE, f"el cliente de esta máquina no puede ofrecerla: {error}"
        )
    try:
        negotiated = _handshake(target, context)
    except ssl.SSLError as error:
        if error.reason in CLIENT_CANNOT_OFFER:
            return Finding(
                name, Verdict.INCONCLUSIVE, f"el cliente de esta máquina no puede: {error.reason}"
            )
        return Finding(name, Verdict.FAILED, f"el saludo TLS falla: {error.reason or error}")
    except OSError as error:
        return Finding(name, Verdict.FAILED, _unreachable(target, target.https_port, error))
    if negotiated != _OPENSSL_NAMES[version]:
        return Finding(name, Verdict.FAILED, f"se ha negociado {negotiated}")
    return Finding(name, Verdict.CORRECT, f"negociado {negotiated}")


def classify_rejection(error: ssl.SSLError) -> Verdict:
    """Si un saludo fallido es un rechazo del servidor, un límite del cliente o no se sabe."""
    if error.reason in CLIENT_CANNOT_OFFER:
        return Verdict.INCONCLUSIVE
    if error.reason in SERVER_REJECTIONS or isinstance(error, ssl.SSLEOFError):
        return Verdict.CORRECT
    return Verdict.INCONCLUSIVE


def check_tls_rejected(target: Target, version: ssl.TLSVersion) -> Finding:
    """Que el servidor rechaza ``version``, que RF-COM-01 no admite."""
    name = f"{_label(version)} se rechaza"
    try:
        context = client_context(target, version)
    except (ValueError, ssl.SSLError) as error:
        return Finding(
            name,
            Verdict.INCONCLUSIVE,
            "el cliente de esta máquina no puede ni ofrecerla, así que no se ha podido comprobar "
            f"({error})",
        )
    try:
        negotiated = _handshake(target, context)
    except ssl.SSLError as error:
        verdict = classify_rejection(error)
        reason = error.reason or type(error).__name__
        details = {
            Verdict.CORRECT: f"el servidor la rechaza ({reason})",
            Verdict.INCONCLUSIVE: (
                f"el saludo falla sin que se sepa si la ha rechazado el servidor ({reason})"
                if reason not in CLIENT_CANNOT_OFFER
                else f"el cliente de esta máquina no puede ni ofrecerla ({reason})"
            ),
        }
        return Finding(name, verdict, details[verdict])
    except (ConnectionResetError, ConnectionAbortedError) as error:
        return Finding(
            name,
            Verdict.INCONCLUSIVE,
            f"la conexión se corta en el saludo sin respuesta TLS ({type(error).__name__})",
        )
    except OSError as error:
        return Finding(name, Verdict.FAILED, _unreachable(target, target.https_port, error))
    return Finding(name, Verdict.FAILED, f"el servidor la acepta: negociado {negotiated}")


def _same_address(location: str, expected: str) -> bool:
    found, wanted = urlsplit(location), urlsplit(expected)
    return (
        found.scheme == wanted.scheme
        and (found.hostname or "").lower() == (wanted.hostname or "").lower()
        and (found.port or 443) == (wanted.port or 443)
        and found.path == wanted.path
        and found.query == wanted.query
    )


def check_redirect(target: Target) -> Finding:
    """Que el HTTP responde 301 hacia la misma ruta, con su consulta, en el puerto HTTPS."""
    name = "HTTP redirige a la misma ruta en HTTPS"
    expected = https_url(target, REDIRECT_PROBE_PATH)
    connection = http.client.HTTPConnection(target.host, target.http_port, timeout=target.timeout)
    try:
        connection.request("GET", REDIRECT_PROBE_PATH)
        response = connection.getresponse()
        response.read()
        status, location = response.status, response.getheader("Location") or ""
    except (OSError, http.client.HTTPException) as error:
        return Finding(name, Verdict.FAILED, _unreachable(target, target.http_port, error))
    finally:
        connection.close()
    if status != 301:
        return Finding(name, Verdict.FAILED, f"responde {status}, y no 301")
    if not _same_address(location, expected):
        return Finding(name, Verdict.FAILED, f"lleva a «{location}», y no a «{expected}»")
    return Finding(name, Verdict.CORRECT, f"301 a {location}")


def _https_context(target: Target) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=target.ca_file)
    if target.ca_file is None:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _https_get(target: Target, path: str) -> tuple[int, http.client.HTTPMessage, bytes]:
    connection = http.client.HTTPSConnection(
        target.host, target.https_port, timeout=target.timeout, context=_https_context(target)
    )
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


def check_security_headers(target: Target, path: str) -> Finding:
    """Que llegan las cuatro cabeceras de RF-COM-03, con un valor que sirva."""
    name = f"Cabeceras de seguridad en {path}"
    try:
        _, headers, _ = _https_get(target, path)
    except (OSError, http.client.HTTPException) as error:
        return Finding(name, Verdict.FAILED, _unreachable(target, target.https_port, error))
    problems = [f"falta {header}" for header in SECURITY_HEADERS if not headers.get(header)]
    nosniff = (headers.get("X-Content-Type-Options") or "").strip()
    if nosniff and nosniff != "nosniff":
        problems.append("X-Content-Type-Options no es «nosniff»")
    hsts = (headers.get("Strict-Transport-Security") or "").replace(" ", "")
    max_age = next(
        (part.split("=", 1)[1] for part in hsts.split(";") if part.startswith("max-age=")), "0"
    )
    if hsts and (not max_age.isdigit() or int(max_age) <= 0):
        problems.append("Strict-Transport-Security sin «max-age» positivo")
    csp = headers.get("Content-Security-Policy") or ""
    if csp and "default-src" not in csp:
        problems.append("Content-Security-Policy sin «default-src»")
    if problems:
        return Finding(name, Verdict.FAILED, "; ".join(problems))
    return Finding(name, Verdict.CORRECT, ", ".join(SECURITY_HEADERS))


def check_health(target: Target) -> Finding:
    """Que la comprobación de estado responde 200, con MongoDB operativa."""
    name = f"{HEALTH_PATH} con MongoDB operativa"
    try:
        status, _, body = _https_get(target, HEALTH_PATH)
    except (OSError, http.client.HTTPException) as error:
        return Finding(name, Verdict.FAILED, _unreachable(target, target.https_port, error))
    try:
        report = json.loads(body)
        dependencies = {d["nombre"]: d["estado"] for d in report["dependencias"]}
        overall = report["estado"]
    except (ValueError, KeyError, TypeError):
        return Finding(name, Verdict.FAILED, f"responde {status} sin el informe de estado")
    if status != 200 or overall != "operativo":
        return Finding(name, Verdict.FAILED, f"responde {status}: {overall}, {dependencies}")
    if dependencies.get("mongodb") != "operativo":
        return Finding(name, Verdict.FAILED, f"MongoDB: {dependencies.get('mongodb', 'no figura')}")
    return Finding(name, Verdict.CORRECT, "200, operativo, con MongoDB operativa")


def run_checks(target: Target) -> list[Finding]:
    return [
        check_redirect(target),
        check_tls_accepted(target, ssl.TLSVersion.TLSv1_2),
        check_tls_accepted(target, ssl.TLSVersion.TLSv1_3),
        check_tls_rejected(target, ssl.TLSVersion.TLSv1_1),
        check_security_headers(target, "/"),
        check_security_headers(target, HEALTH_PATH),
        check_health(target),
    ]


def print_report(findings: Sequence[Finding], *, out: TextIO) -> int:
    """Escribe una línea por comprobación y el recuento. Devuelve 1 si algo falla."""
    width = max(len(verdict.value) for verdict in Verdict)
    for finding in findings:
        print(f"  {finding.verdict.value:<{width}}  {finding.check}: {finding.detail}", file=out)
    count = {verdict: sum(f.verdict is verdict for f in findings) for verdict in Verdict}
    print(
        f"\n{count[Verdict.CORRECT]} correctas, {count[Verdict.FAILED]} fallidas y "
        f"{count[Verdict.INCONCLUSIVE]} sin concluir.",
        file=out,
    )
    return 1 if count[Verdict.FAILED] else 0


def target_from(argv: Sequence[str], environ: Mapping[str, str]) -> Target:
    parser = argparse.ArgumentParser(
        prog="comprobar_despliegue.py",
        description="Comprueba en vivo HTTPS, TLS, cabeceras y estado de un despliegue (RF-COM-01).",
    )
    parser.add_argument("--servidor", default=environ.get("CE_SERVIDOR_NOMBRE") or "localhost")
    parser.add_argument("--puerto-http", type=int, default=int(environ.get("CE_PUERTO_HTTP") or 80))
    parser.add_argument(
        "--puerto-https", type=int, default=int(environ.get("CE_PUERTO_HTTPS") or 443)
    )
    parser.add_argument("--ca", type=Path, default=None, help="autoridad con la que verificar")
    parser.add_argument("--plazo", type=float, default=10.0, help="segundos por conexión")
    arguments = parser.parse_args(list(argv))
    return Target(
        host=arguments.servidor,
        http_port=arguments.puerto_http,
        https_port=arguments.puerto_https,
        ca_file=arguments.ca,
        timeout=arguments.plazo,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    out: TextIO | None = None,
) -> int:
    out = out or sys.stdout
    target = target_from(
        sys.argv[1:] if argv is None else argv, os.environ if environ is None else environ
    )
    verification = (
        f"verificando el certificado con {target.ca_file}"
        if target.ca_file
        else "sin verificar el certificado"
    )
    print(
        f"Comunicaciones de {https_url(target, '/')} y de "
        f"http://{_host_in_url(target.host)}:{target.http_port}/ ({verification}):",
        file=out,
    )
    return print_report(run_checks(target), out=out)


if __name__ == "__main__":
    # La consola de Windows escribe en cp1252: sin esto, las tildes del informe salen rotas.
    for _stream in (sys.stdout, sys.stderr):
        if isinstance(_stream, io.TextIOWrapper):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
