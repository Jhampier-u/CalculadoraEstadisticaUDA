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


def _entorno_limpio(**variables: str) -> dict[str, str]:
    """El entorno de la máquina que despliega: el del sistema, sin una sola variable CE_ salvo las
    que se den."""
    limpio = {nombre: valor for nombre, valor in os.environ.items() if not nombre.startswith("CE_")}
    # Todos los perfiles activos, para que la configuración resuelta incluya también los
    # servicios que un entorno concreto decide no levantar.
    limpio["COMPOSE_PROFILES"] = "copias,sin-usar"
    return {**limpio, **variables}


def _resuelto(*superposiciones: str, **variables: str) -> dict[str, Any]:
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
            env=_entorno_limpio(**variables),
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
    """Tabla 26: base de datos efímera que se recrea en cada ejecución, sin red externa.

    Antes se exigía que el único montaje de ``mongo`` fuera el tmpfs. Desde la E-28 monta también su
    contraseña y sus guiones de arranque y de comprobación (RNF-BDD-05, RNF-FIA-02); lo que la
    Tabla 26 pide es que los **datos** sean efímeros, y eso es lo que se comprueba.
    """
    montajes = pruebas["services"]["mongo"].get("volumes") or []
    datos = [montaje for montaje in montajes if montaje["target"] == "/data/db"]
    assert [montaje["type"] for montaje in datos] == ["tmpfs"]
    assert all(red.get("internal") for red in pruebas["networks"].values())


@SIN_DOCKER
def test_en_desarrollo_se_recarga_y_no_se_levanta_el_proxy(
    base: dict[str, Any], desarrollo: dict[str, Any]
) -> None:
    """Tabla 26: recarga automática, registro detallado y sin TLS.

    Antes la superposición sustituía la orden por una con ``--reload``. Desde la E-28 la recarga la
    decide CE_ENTORNO en el arranque de la imagen (apartado 6.4, «exclusivamente mediante variables
    de entorno»): la orden es la misma que en producción, y la recarga se comprueba ejecutando el
    arranque (``tests/integration/test_arranque_de_la_aplicacion.py``).
    """
    app = desarrollo["services"]["app"]
    assert app["environment"]["CE_ENTORNO"] == "desarrollo"
    assert app.get("command") == base["services"]["app"].get("command")
    assert app["environment"]["CE_NIVEL_LOG"] == "DEBUG"
    assert desarrollo["services"]["proxy"].get("profiles"), "sin TLS: el proxy no se levanta"


# ─────────────────────────────── E-28 ───────────────────────────────


@SIN_DOCKER
def test_mongo_exige_credenciales_y_ninguna_contrasena_queda_en_la_configuracion(
    base: dict[str, Any],
) -> None:
    """RNF-BDD-05. Sin .env, la contraseña de la base no está en ninguna parte de la configuración:
    la genera el arranque de MongoDB y la guarda en su volumen."""
    mongo = base["services"]["mongo"]
    assert "--auth" in mongo["command"]
    usuario = mongo["environment"]["CE_MONGO_USUARIO"]
    assert usuario
    for nombre, servicio in base["services"].items():
        entorno = servicio.get("environment") or {}
        for variable, valor in entorno.items():
            if variable == "CE_MONGO_CLAVE" or variable.startswith("CE_CLAVE_"):
                assert valor == "", f"{nombre}: {variable}"


@SIN_DOCKER
def test_la_aplicacion_y_las_copias_entran_con_el_usuario_de_la_base(base: dict[str, Any]) -> None:
    """La aplicación y el servicio de copias se conectan con credenciales: el mismo usuario que crea
    el arranque de MongoDB, y su contraseña leída del volumen que solo MongoDB escribe."""
    mongo = base["services"]["mongo"]
    for nombre in ("app", "copias"):
        servicio = base["services"][nombre]
        entorno = servicio["environment"]
        assert entorno["CE_MONGO_USUARIO"] == mongo["environment"]["CE_MONGO_USUARIO"]
        directorio = entorno["CE_DIRECTORIO_CLAVE_MONGO"]
        assert directorio == mongo["environment"]["CE_DIRECTORIO_CLAVE_MONGO"]
        (clave,) = [m for m in servicio["volumes"] if m["target"] == directorio]
        assert (clave["type"], clave["source"], clave.get("read_only")) == (
            "volume",
            "ce-clave-mongo",
            True,
        )
    (propia,) = [m for m in mongo["volumes"] if m["target"] == "/clave-mongo"]
    assert propia["source"] == "ce-clave-mongo" and not propia.get("read_only")


@SIN_DOCKER
def test_cada_servicio_se_comprueba_con_su_vigilante(base: dict[str, Any]) -> None:
    """RNF-FIA-02: la comprobación de cada servicio lo termina tras ``retries`` + 1 fallos."""
    for nombre, servicio in base["services"].items():
        comprobacion = servicio["healthcheck"]
        assert not comprobacion.get("disable"), nombre
        orden = comprobacion["test"]
        assert any("vigilante" in parte for parte in orden), nombre
        tras = int(orden[orden.index("--reiniciar-tras") + 1])
        assert tras == comprobacion["retries"] + 1, nombre
        assert servicio.get("init") is True, nombre


@SIN_DOCKER
def test_cada_entorno_lo_decide_su_variable_en_todos_sus_servicios(
    base: dict[str, Any], desarrollo: dict[str, Any], pruebas: dict[str, Any]
) -> None:
    """Tabla 26 y apartado 6.4: el entorno es una variable, y la leen todos los servicios que se
    comportan distinto según él (la recarga, el reinicio automático)."""
    for resuelto, entorno in (
        (base, "produccion"),
        (desarrollo, "desarrollo"),
        (pruebas, "pruebas"),
    ):
        for nombre, servicio in resuelto["services"].items():
            if entorno != "produccion" and servicio.get("profiles"):
                continue  # el proxy y las copias no se levantan en ese entorno
            assert servicio["environment"]["CE_ENTORNO"] == entorno, f"{entorno}: {nombre}"


@SIN_DOCKER
def test_los_puertos_salen_de_sus_variables() -> None:
    """RNF-POR-02: el puerto de la aplicación es uno solo para ella y para el proxy, y los puertos
    publicados en la máquina se eligen sin tocar los archivos (así se levanta la demostración en
    18080 y 18443 junto a otro servidor que ya ocupa el 80 y el 443)."""
    resuelto = _resuelto(CE_PUERTO="8123", CE_PUERTO_HTTP="18080", CE_PUERTO_HTTPS="18443")
    servicios = resuelto["services"]
    assert servicios["app"]["environment"]["CE_PUERTO"] == "8123"
    assert servicios["copias"]["environment"]["CE_PUERTO"] == "8123"
    assert servicios["proxy"]["environment"]["CE_PUERTO"] == "8123"
    assert servicios["proxy"]["environment"]["CE_PUERTO_HTTPS"] == "18443"
    publicados = {(str(p["published"]), p["target"]) for p in servicios["proxy"]["ports"]}
    assert publicados == {("18080", 80), ("18443", 443)}
    # La comprobación de la aplicación no lleva el puerto: lo lee de CE_PUERTO.
    assert not any("8123" in parte for parte in servicios["app"]["healthcheck"]["test"])
