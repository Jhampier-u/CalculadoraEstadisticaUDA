"""El arranque de la imagen de la aplicación toma su configuración del entorno (E-28, RNF-POR-02).

La revisión E-28 encontró CE_HOST, CE_PUERTO y CE_ENTORNO obligatorias y sin nadie que las leyera:
la dirección y el puerto estaban escritos en la orden de la imagen, y la recarga de desarrollo, en
la orden de la superposición de compose. El apartado 6.4 pide «la misma imagen de aplicación y
distinta configuración, aportada exclusivamente mediante variables de entorno».

Aquí se ejecuta ``scripts/entrada.sh`` como lo ejecuta la imagen: con dash, el ``/bin/sh`` de
Debian. La imagen de la aplicación se construye en cada despliegue y no está en una máquina de
integración continua; la de MongoDB, que las pruebas ya usan, es Ubuntu, con el mismo dash y
openssl. En lugar de uvicorn, un uvicorn de mentira escribe cómo lo han llamado.

Escritas antes que la implementación.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from contenedores import MONGO_IMAGE, RAIZ, docker, montaje

pytestmark = pytest.mark.integration

UVICORN_DE_MENTIRA = """#!/bin/sh
for argumento in "$0" "$@"; do
  printf 'argumento=%s\\n' "$argumento"
done
printf 'CE_MONGO_CLAVE=%s\\n' "${CE_MONGO_CLAVE:-}"
"""

CONFIGURACION = {"CE_HOST": "127.0.0.9", "CE_PUERTO": "8123", "CE_ENTORNO": "produccion"}


def _arranca(
    tmp_path: Path, *orden: str, entorno: dict[str, str], clave_en_volumen: str | None = None
) -> subprocess.CompletedProcess[str]:
    falsos = tmp_path / "falsos"
    falsos.mkdir(exist_ok=True)
    uvicorn = falsos / "uvicorn"
    uvicorn.write_bytes(UVICORN_DE_MENTIRA.encode())
    uvicorn.chmod(0o755)
    argumentos = [
        "run", "--rm", "--workdir", "/aplicacion",
        "--env", "PATH=/falsos:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        *montaje(RAIZ / "scripts" / "entrada.sh", "/aplicacion/scripts/entrada.sh"),
        *montaje(falsos, "/falsos"),
    ]  # fmt: skip
    if clave_en_volumen is not None:
        clave = tmp_path / "clave-mongo"
        clave.mkdir()
        (clave / "clave.env").write_bytes(f"CE_MONGO_CLAVE={clave_en_volumen}\n".encode())
        argumentos += [
            *montaje(clave, "/clave-mongo"),
            "--env",
            "CE_DIRECTORIO_CLAVE_MONGO=/clave-mongo",
        ]
    for nombre, valor in entorno.items():
        argumentos += ["--env", f"{nombre}={valor}"]
    argumentos += ["--entrypoint", "sh", MONGO_IMAGE, "/aplicacion/scripts/entrada.sh", *orden]
    return docker(*argumentos, comprobar=False)


def _argumentos(salida: str) -> list[str]:
    return [
        linea.split("=", 1)[1] for linea in salida.splitlines() if linea.startswith("argumento=")
    ]


def test_la_aplicacion_arranca_en_la_direccion_y_el_puerto_de_sus_variables(
    tmp_path: Path,
) -> None:
    resultado = _arranca(tmp_path, "aplicacion", entorno=CONFIGURACION)
    assert resultado.returncode == 0, resultado.stderr
    assert _argumentos(resultado.stdout) == [
        "/falsos/uvicorn",
        "app.main:create_app",
        "--factory",
        "--host",
        "127.0.0.9",
        "--port",
        "8123",
        "--no-server-header",
    ]


@pytest.mark.parametrize(
    ("entorno", "recarga"), [("desarrollo", True), ("pruebas", False), ("produccion", False)]
)
def test_solo_en_desarrollo_la_aplicacion_se_recarga_al_cambiar_el_codigo(
    tmp_path: Path, entorno: str, recarga: bool
) -> None:
    """Tabla 26: «recarga automática» es una particularidad de desarrollo."""
    resultado = _arranca(tmp_path, "aplicacion", entorno={**CONFIGURACION, "CE_ENTORNO": entorno})
    assert resultado.returncode == 0, resultado.stderr
    argumentos = _argumentos(resultado.stdout)
    assert ("--reload" in argumentos) is recarga
    if recarga:
        assert argumentos[-5:] == ["--reload", "--reload-dir", "app", "--reload-dir", "core"]


@pytest.mark.parametrize("falta", ["CE_HOST", "CE_PUERTO", "CE_ENTORNO"])
def test_sin_una_de_sus_variables_no_arranca_y_dice_cual(tmp_path: Path, falta: str) -> None:
    entorno = {nombre: valor for nombre, valor in CONFIGURACION.items() if nombre != falta}
    resultado = _arranca(tmp_path, "aplicacion", entorno=entorno)
    assert resultado.returncode != 0
    assert falta in resultado.stderr
    assert "argumento=" not in resultado.stdout


def test_la_contrasena_de_la_base_se_lee_del_volumen_de_mongo(tmp_path: Path) -> None:
    """La genera el arranque de MongoDB; la aplicación y las copias la leen (RNF-BDD-05)."""
    resultado = _arranca(
        tmp_path, "aplicacion", entorno=CONFIGURACION, clave_en_volumen="la-del-volumen"
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "CE_MONGO_CLAVE=la-del-volumen" in resultado.stdout.splitlines()


def test_la_contrasena_del_entorno_manda_sobre_la_del_volumen(tmp_path: Path) -> None:
    resultado = _arranca(
        tmp_path,
        "aplicacion",
        entorno={**CONFIGURACION, "CE_MONGO_CLAVE": "la-del-entorno"},
        clave_en_volumen="la-del-volumen",
    )
    assert "CE_MONGO_CLAVE=la-del-entorno" in resultado.stdout.splitlines()


def test_cualquier_otra_orden_se_ejecuta_tal_cual(tmp_path: Path) -> None:
    """Como la del servicio de copias, que no es la aplicación."""
    resultado = _arranca(tmp_path, "uvicorn", "otra", "cosa", entorno={}, clave_en_volumen="x")
    assert resultado.returncode == 0, resultado.stderr
    assert _argumentos(resultado.stdout) == ["/falsos/uvicorn", "otra", "cosa"]
    assert "CE_MONGO_CLAVE=x" in resultado.stdout.splitlines()
