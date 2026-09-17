"""Ayudas para las pruebas que levantan contenedores de verdad (E-28).

Las pruebas del despliegue que leen los archivos como texto dicen lo que la configuración
declara; las que usan esto comprueban lo que hace: el arranque de MongoDB con autenticación, el
vigilante de los contenedores, el arranque de la aplicación y el proxy con sus páginas de error.

Solo usan imágenes públicas que las pruebas de integración ya necesitan (``mongo:8.0.30``) o que
el despliegue ya usa (``nginx:1.31.6-alpine3.24``): la de la aplicación se construye en cada
despliegue y no existe en una máquina de integración continua.

Todo lo que se crea lleva el prefijo ``ce-uda-pruebas-`` y un sufijo al azar, y se borra al
terminar aunque la prueba falle.
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent

MONGO_IMAGE = "mongo:8.0.30"
"""La base de datos del despliegue. Su ``/bin/sh`` es dash, como el de la imagen de la aplicación."""

NGINX_IMAGE = "nginx:1.31.6-alpine3.24"
"""El proxy del despliegue. Su ``/bin/sh`` es el de BusyBox."""


def docker(
    *argumentos: str, comprobar: bool = True, limite: float = 180.0
) -> subprocess.CompletedProcess[str]:
    """Ejecuta una orden de docker y devuelve su resultado, con la salida capturada."""
    ejecutable = shutil.which("docker")
    if ejecutable is None:
        pytest.fail("Las pruebas de integración del despliegue necesitan Docker.")
    proceso = subprocess.run(
        [ejecutable, *argumentos],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=limite,
        check=False,
    )
    if comprobar and proceso.returncode != 0:
        raise AssertionError(
            f"docker {' '.join(argumentos)} ha fallado ({proceso.returncode}):\n"
            f"{proceso.stdout}\n{proceso.stderr}"
        )
    return proceso


def nombre_unico(prefijo: str) -> str:
    """Un nombre de contenedor, red o volumen que no choca con nada de otra ejecución."""
    return f"ce-uda-pruebas-{prefijo}-{uuid.uuid4().hex[:8]}"


def montaje(origen: Path, destino: str, *, solo_lectura: bool = True) -> list[str]:
    """Los argumentos de ``docker run`` que montan un archivo o un directorio del repositorio."""
    return ["--volume", f"{origen}:{destino}{':ro' if solo_lectura else ''}"]


@contextmanager
def contenedor(nombre: str, *argumentos: str) -> Iterator[str]:
    """Un contenedor en segundo plano que se elimina al salir, con sus volúmenes anónimos.

    Se para antes de eliminarlo: un MongoDB matado a la fuerza obliga al siguiente que use su
    volumen a recuperar el diario, y eso no es lo que se prueba.
    """
    docker("run", "--detach", "--name", nombre, *argumentos)
    try:
        yield nombre
    finally:
        docker("stop", "--time", "20", nombre, comprobar=False)
        docker("rm", "--force", "--volumes", nombre, comprobar=False)


@contextmanager
def volumen(nombre: str) -> Iterator[str]:
    """Un volumen con nombre que se elimina al salir."""
    docker("volume", "create", nombre)
    try:
        yield nombre
    finally:
        docker("volume", "rm", "--force", nombre, comprobar=False)


@contextmanager
def red(nombre: str) -> Iterator[str]:
    """Una red propia, con el DNS de Docker que usa el despliegue, que se elimina al salir."""
    docker("network", "create", nombre)
    try:
        yield nombre
    finally:
        docker("network", "rm", nombre, comprobar=False)


def estado(nombre: str) -> str:
    """El estado del contenedor: ``running``, ``exited``…"""
    return docker("inspect", "--format", "{{.State.Status}}", nombre).stdout.strip()


def espera(condicion: Callable[[], bool], *, limite: float, motivo: str) -> None:
    """Espera a que se cumpla la condición, o falla la prueba diciendo qué no ha ocurrido."""
    final = time.monotonic() + limite
    while not condicion():
        if time.monotonic() > final:
            pytest.fail(f"Pasados {limite:.0f} s, {motivo}.")
        time.sleep(0.5)


def puerto_libre() -> int:
    """Un puerto TCP libre en 127.0.0.1, para publicar en él un contenedor."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sonda:
        sonda.bind(("127.0.0.1", 0))
        puerto: int = sonda.getsockname()[1]
    return puerto


def puerto_publicado(nombre: str, interno: int) -> int:
    """El puerto de la máquina en el que Docker ha publicado el puerto interno del contenedor."""
    salida = docker("port", nombre, f"{interno}/tcp").stdout.splitlines()[0]
    return int(salida.rsplit(":", 1)[1])
