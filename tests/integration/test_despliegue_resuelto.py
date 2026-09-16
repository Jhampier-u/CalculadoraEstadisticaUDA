"""El despliegue, leído por el propio docker compose (E-26, RNF-POR-01, Tabla 25, Tabla 26).

Las pruebas unitarias leen los archivos como texto; estas se los dan a la herramienta que
los va a ejecutar y comprueban **la configuración ya resuelta**: con las variables
sustituidas, las superposiciones aplicadas y los valores por defecto puestos. Es la
diferencia entre «el archivo menciona un puerto» y «el despliegue publica ese puerto».

Se comprueba sin descargar ni construir nada, así que es rápida. Y se comprueba **sin
ninguna variable CE_ en el entorno y sin ningún archivo .env**: si el despliegue las
necesitara, la máquina limpia de RNF-POR-01 tendría un paso manual previo.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]

SIN_DOCKER = pytest.mark.skipif(shutil.which("docker") is None, reason="necesita Docker")

TABLA_25 = ("proxy", "app", "mongo")


def _entorno_limpio() -> dict[str, str]:
    """El entorno de la máquina que despliega: el del sistema, sin una sola variable CE_."""
    limpio = {nombre: valor for nombre, valor in os.environ.items() if not nombre.startswith("CE_")}
    # Todos los perfiles activos, para que la configuración resuelta incluya también los
    # servicios que un entorno concreto decide no levantar.
    limpio["COMPOSE_PROFILES"] = "copias,sin-usar"
    return limpio


def _resuelto(*superposiciones: str) -> dict[str, Any]:
    """La configuración que ejecutaría docker compose, ya resuelta."""
    archivos = ["-f", "docker-compose.yml"]
    for nombre in superposiciones:
        archivos += ["-f", nombre]
    with tempfile.TemporaryDirectory() as taller:
        vacio = Path(taller) / "sin-variables.env"
        vacio.touch()
        proceso = subprocess.run(
            [
                "docker",
                "compose",
                *archivos,
                "--env-file",
                str(vacio),
                "config",
                "--format",
                "json",
            ],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            env=_entorno_limpio(),
        )
    assert proceso.returncode == 0, proceso.stderr
    resuelto: dict[str, Any] = json.loads(proceso.stdout)
    return resuelto


@pytest.fixture(scope="module")
def base() -> dict[str, Any]:
    return _resuelto()


@pytest.fixture(scope="module")
def desarrollo() -> dict[str, Any]:
    return _resuelto("docker-compose.desarrollo.yml")


@pytest.fixture(scope="module")
def pruebas() -> dict[str, Any]:
    return _resuelto("docker-compose.pruebas.yml")


@SIN_DOCKER
def test_el_despliegue_base_se_resuelve_sin_ningun_archivo_env(base: dict[str, Any]) -> None:
    """RNF-POR-01: una máquina limpia no tiene .env, y el despliegue no puede exigirlo."""
    assert set(base["services"]) == {"proxy", "app", "mongo", "copias"}


@SIN_DOCKER
def test_solo_el_proxy_publica_puertos(base: dict[str, Any]) -> None:
    """RF-COM-02 y Tabla 25: «Ningún servicio salvo el proxy publica puertos al exterior»."""
    publicados = {
        nombre: [str(puerto["published"]) for puerto in (servicio.get("ports") or [])]
        for nombre, servicio in base["services"].items()
    }
    assert publicados["mongo"] == []
    assert publicados["app"] == []
    assert publicados["copias"] == []
    assert set(publicados["proxy"]) == {"80", "443"}


@SIN_DOCKER
def test_la_base_de_datos_solo_esta_en_la_red_interna(base: dict[str, Any]) -> None:
    redes = {nombre: set(s.get("networks") or {}) for nombre, s in base["services"].items()}
    internas = {n for n, red in base["networks"].items() if red.get("internal")}
    assert redes["mongo"] and redes["mongo"] <= internas
    assert redes["proxy"].isdisjoint(internas), "el proxy no tiene nada que hacer en los datos"


@SIN_DOCKER
def test_cada_servicio_se_comprueba_y_se_reinicia_solo(base: dict[str, Any]) -> None:
    """RNF-FIA-02: comprobación de estado propia y reinicio automático ante fallo."""
    for nombre in TABLA_25:
        servicio = base["services"][nombre]
        assert servicio.get("healthcheck"), nombre
        assert servicio.get("restart") in {"unless-stopped", "always"}, nombre


@SIN_DOCKER
def test_los_recursos_son_los_de_la_tabla_25(base: dict[str, Any]) -> None:
    limites = {
        nombre: base["services"][nombre]["deploy"]["resources"]["limits"] for nombre in TABLA_25
    }
    mega = 1024 * 1024
    assert (float(limites["proxy"]["cpus"]), int(limites["proxy"]["memory"])) == (0.5, 256 * mega)
    assert (float(limites["app"]["cpus"]), int(limites["app"]["memory"])) == (2.0, 1024 * mega)
    assert (float(limites["mongo"]["cpus"]), int(limites["mongo"]["memory"])) == (1.0, 1024 * mega)


@SIN_DOCKER
def test_los_tres_entornos_comparten_la_imagen(
    base: dict[str, Any], desarrollo: dict[str, Any], pruebas: dict[str, Any]
) -> None:
    """Tabla 26: «la misma imagen de aplicación y distinta configuración»."""
    imagenes = {entorno["services"]["app"]["image"] for entorno in (base, desarrollo, pruebas)}
    assert len(imagenes) == 1
    assert base["services"]["copias"]["image"] == base["services"]["app"]["image"]


@SIN_DOCKER
def test_cada_entorno_declara_el_suyo(
    base: dict[str, Any], desarrollo: dict[str, Any], pruebas: dict[str, Any]
) -> None:
    def entorno_de(resuelto: dict[str, Any]) -> str:
        valor: str = resuelto["services"]["app"]["environment"]["CE_ENTORNO"]
        return valor

    assert entorno_de(base) == "produccion"
    assert entorno_de(desarrollo) == "desarrollo"
    assert entorno_de(pruebas) == "pruebas"


@SIN_DOCKER
def test_la_configuracion_de_la_aplicacion_esta_completa(base: dict[str, Any]) -> None:
    """RNF-POR-02: la aplicación no arranca si falta una variable, así que no falta ninguna."""
    from app.config import BackupSettings, Settings

    esperadas = {
        campo.validation_alias
        for modelo in (Settings, BackupSettings)
        for campo in modelo.model_fields.values()
    }
    for servicio in ("app", "copias"):
        assert esperadas <= set(base["services"][servicio]["environment"]), servicio


@SIN_DOCKER
def test_en_pruebas_la_base_es_efimera_y_no_hay_red_externa(pruebas: dict[str, Any]) -> None:
    """Tabla 26: base de datos efímera que se recrea en cada ejecución, sin red externa."""
    montajes = pruebas["services"]["mongo"].get("volumes") or []
    assert [montaje["type"] for montaje in montajes] == ["tmpfs"]
    assert all(red.get("internal") for red in pruebas["networks"].values())


@SIN_DOCKER
def test_en_desarrollo_se_recarga_y_no_se_levanta_el_proxy(desarrollo: dict[str, Any]) -> None:
    """Tabla 26: recarga automática, registro detallado y sin TLS."""
    app = desarrollo["services"]["app"]
    assert "--reload" in app["command"]
    assert app["environment"]["CE_NIVEL_LOG"] == "DEBUG"
    assert desarrollo["services"]["proxy"].get("profiles"), "sin TLS: el proxy no se levanta"
