"""MongoDB con autenticación, arrancado como en el despliegue (E-28, RNF-BDD-05).

La revisión E-28 encontró la base sin autenticación: ``mongod --bind_ip_all``, sin ``--auth``, y
CE_MONGO_USUARIO y CE_MONGO_CLAVE no creaban ningún usuario. RNF-BDD-05 pide que las contraseñas
procedan de variables de entorno y no figuren en el código ni en las imágenes, y RNF-POR-01, que el
despliegue funcione con un solo comando y sin .env.

Aquí se arranca un contenedor ``mongo:8.0.30`` con el mismo arranque (``mongo/arranque.sh``) y la
misma orden que ``docker-compose.yml``, y se comprueba lo que hace:

- sin credenciales no se lee nada, y con las de la aplicación sí;
- sin contraseña en el entorno, la genera al primer arranque, la guarda en su volumen y la conserva;
- con contraseña en el entorno, manda la del entorno;
- un volumen de datos creado antes sin autenticación queda protegido en el siguiente arranque;
- la comprobación de estado de la aplicación da la base por caída sin credenciales y por operativa
  con ellas, y la de MongoDB entra con las de la aplicación;
- el servicio de copias se conecta con credenciales;
- y sin ``--auth`` en la orden, el arranque se niega a levantar la base.

Escritas antes que la implementación.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

from app.config import Settings
from app.main import create_app
from app.services.backups import openssl_available
from contenedores import (
    MONGO_IMAGE,
    RAIZ,
    contenedor,
    docker,
    espera,
    estado,
    montaje,
    nombre_unico,
    puerto_publicado,
    volumen,
)

pytestmark = pytest.mark.integration

USUARIO = "calculadora"
BASE = "ce_uda"
DIRECTORIO_DE_LA_CLAVE = "/clave-mongo"
ORDEN = ("mongod", "--auth", "--bind_ip_all")
"""La de ``docker-compose.yml``."""


@contextmanager
def _mongo(
    datos: str,
    clave: str,
    *,
    entorno: dict[str, str] | None = None,
    orden: tuple[str, ...] = ORDEN,
) -> Iterator[str]:
    """Un MongoDB arrancado como el servicio ``mongo`` del despliegue."""
    variables = {
        "CE_MONGO_USUARIO": USUARIO,
        "CE_MONGO_BD": BASE,
        "CE_DIRECTORIO_CLAVE_MONGO": DIRECTORIO_DE_LA_CLAVE,
        "CE_ENTORNO": "pruebas",
        **(entorno or {}),
    }
    argumentos = [
        "--publish", "127.0.0.1::27017",
        *[parte for nombre, valor in variables.items() for parte in ("--env", f"{nombre}={valor}")],
        "--volume", f"{datos}:/data/db",
        "--volume", f"{clave}:{DIRECTORIO_DE_LA_CLAVE}",
        *montaje(RAIZ / "mongo", "/ce-uda/mongo"),
        "--entrypoint", "bash",
        MONGO_IMAGE, "/ce-uda/mongo/arranque.sh", *orden,
    ]  # fmt: skip
    with contenedor(nombre_unico("mongo-auth"), *argumentos) as nombre:
        yield nombre


def _uri(nombre: str) -> str:
    return f"mongodb://127.0.0.1:{puerto_publicado(nombre, 27017)}"


def _clave_guardada(nombre: str) -> str:
    salida = docker("exec", nombre, "cat", f"{DIRECTORIO_DE_LA_CLAVE}/clave.env").stdout
    (linea,) = salida.splitlines()
    variable, valor = linea.split("=", 1)
    assert variable == "CE_MONGO_CLAVE"
    return valor


def _cliente(uri: str, clave: str | None = None) -> MongoClient[dict[str, object]]:
    if clave is None:
        return MongoClient(uri, serverSelectionTimeoutMS=2000)
    return MongoClient(uri, username=USUARIO, password=clave, serverSelectionTimeoutMS=2000)


def _entra(uri: str, clave: str) -> bool:
    cliente = _cliente(uri, clave)
    try:
        cliente[BASE].command("listCollections", nameOnly=True)
    except PyMongoError:
        return False
    finally:
        cliente.close()
    return True


def _responde(uri: str) -> bool:
    """Si el servidor contesta, sin entrar: MongoDB responde a ``ping`` sin credenciales."""
    cliente = _cliente(uri)
    try:
        cliente.admin.command("ping")
    except PyMongoError:
        return False
    finally:
        cliente.close()
    return True


def _espera_a_la_base(nombre: str, clave: str | None = None) -> str:
    """Espera a que la base admita al usuario de la aplicación y devuelve su contraseña."""

    def lista() -> bool:
        if estado(nombre) != "running":
            registro = docker("logs", nombre, comprobar=False)
            pytest.fail(f"MongoDB se ha parado al arrancar:\n{registro.stdout}\n{registro.stderr}")
        contrasena = clave
        if contrasena is None:
            leida = docker(
                "exec", nombre, "cat", f"{DIRECTORIO_DE_LA_CLAVE}/clave.env", comprobar=False
            )
            if leida.returncode != 0:
                return False
            contrasena = leida.stdout.strip().split("=", 1)[1]
        return _entra(_uri(nombre), contrasena)

    espera(lista, limite=90, motivo="MongoDB no admite al usuario de la aplicación")
    return clave if clave is not None else _clave_guardada(nombre)


@pytest.fixture(scope="module")
def base_con_clave_generada() -> Iterator[tuple[str, str, str]]:
    """MongoDB arrancado sin contraseña en el entorno: el despliegue de una máquina limpia."""
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
        _mongo(datos, clave) as nombre,
    ):
        contrasena = _espera_a_la_base(nombre)
        yield nombre, _uri(nombre), contrasena


# ─────────────────────────────── sin credenciales, nada ───────────────────────────────


def test_sin_credenciales_no_se_puede_leer_ni_escribir(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    _, uri, _ = base_con_clave_generada
    cliente = _cliente(uri)
    try:
        with pytest.raises(OperationFailure) as lectura:
            cliente[BASE]["conjuntos_datos"].find_one()
        assert lectura.value.code == 13  # Unauthorized
        with pytest.raises(OperationFailure):
            cliente[BASE]["conjuntos_datos"].insert_one({"intruso": True})
        with pytest.raises(OperationFailure):
            cliente.list_database_names()
    finally:
        cliente.close()


def test_con_las_credenciales_de_la_aplicacion_se_lee_y_se_escribe(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    _, uri, contrasena = base_con_clave_generada
    cliente = _cliente(uri, contrasena)
    try:
        coleccion = cliente[BASE]["prueba_autenticacion"]
        coleccion.insert_one({"valor": 1})
        assert coleccion.count_documents({}) >= 1
    finally:
        cliente.close()


def test_una_contrasena_equivocada_no_entra(base_con_clave_generada: tuple[str, str, str]) -> None:
    _, uri, _ = base_con_clave_generada
    assert not _entra(uri, "una-contrasena-que-no-es")


def test_el_usuario_de_la_aplicacion_no_administra_la_base(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    """Lee y escribe las bases de la aplicación —también la de una restauración, que va a una base
    nueva (RNF-BDD-04)—, pero no crea usuarios ni apaga el servidor."""
    _, uri, contrasena = base_con_clave_generada
    cliente = _cliente(uri, contrasena)
    try:
        cliente["ce_uda_restaurada_prueba"]["x"].insert_one({"valor": 1})
        cliente["ce_uda_restaurada_prueba"].drop_collection("x")
        with pytest.raises(OperationFailure):
            cliente.admin.command("createUser", "otro", pwd="otra-contrasena", roles=["root"])
        with pytest.raises(OperationFailure):
            cliente.admin.command("usersInfo", 1)
    finally:
        cliente.close()


# ─────────────────────────────── la contraseña ───────────────────────────────


def test_sin_contrasena_en_el_entorno_se_genera_al_azar_en_su_volumen(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    """RNF-POR-01 y RNF-BDD-05: ni .env, ni contraseña escrita en ninguna parte."""
    nombre, _, contrasena = base_con_clave_generada
    assert len(contrasena) >= 32
    entorno = docker("inspect", "--format", "{{json .Config.Env}}", nombre).stdout
    assert contrasena not in entorno
    permisos = docker("exec", nombre, "stat", "-c", "%U %a", f"{DIRECTORIO_DE_LA_CLAVE}/clave.env")
    propietario, modo = permisos.stdout.split()
    assert propietario == "root"
    assert modo == "644", "la leen la aplicación y las copias, con otro usuario, en solo lectura"


def test_la_contrasena_generada_sobrevive_a_un_reinicio() -> None:
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
        _mongo(datos, clave) as nombre,
    ):
        contrasena = _espera_a_la_base(nombre)
        docker("restart", nombre)
        assert _espera_a_la_base(nombre, contrasena) == contrasena
        assert _clave_guardada(nombre) == contrasena


def test_la_contrasena_del_entorno_manda_sobre_la_generada() -> None:
    """Quien pasa de la máquina limpia al despliegue de la Universidad y escribe su contraseña en
    el .env no tiene que tocar la base: el siguiente arranque la cambia."""
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
    ):
        with _mongo(datos, clave) as nombre:
            generada = _espera_a_la_base(nombre)
        propia = "contrasena-propia-de-la-universidad-2026"
        with _mongo(datos, clave, entorno={"CE_MONGO_CLAVE": propia}) as nombre:
            _espera_a_la_base(nombre, propia)
            assert not _entra(_uri(nombre), generada)


def test_un_volumen_creado_sin_autenticacion_queda_protegido_al_arrancar() -> None:
    """Los despliegues anteriores a la E-28 tienen su volumen de datos sin ningún usuario. Al
    arrancar con esta versión se crea el de la aplicación y los datos siguen ahí."""
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
    ):
        antiguo = [
            "--publish", "127.0.0.1::27017", "--volume", f"{datos}:/data/db",
            MONGO_IMAGE, "mongod", "--bind_ip_all",
        ]  # fmt: skip
        with contenedor(nombre_unico("mongo-antiguo"), *antiguo) as nombre:
            uri = _uri(nombre)
            espera(lambda: _responde(uri), limite=60, motivo="el MongoDB antiguo no responde")
            cliente = _cliente(uri)
            cliente[BASE]["conjuntos_datos"].insert_one({"conjunto": "de antes"})
            cliente.close()
        with _mongo(datos, clave) as nombre:
            contrasena = _espera_a_la_base(nombre)
            uri = _uri(nombre)
            anonimo = _cliente(uri)
            with pytest.raises(OperationFailure):
                anonimo[BASE]["conjuntos_datos"].find_one()
            anonimo.close()
            cliente = _cliente(uri, contrasena)
            assert cliente[BASE]["conjuntos_datos"].find_one({}, {"_id": 0}) == {
                "conjunto": "de antes"
            }
            cliente.close()


def test_sin_autenticacion_en_la_orden_el_arranque_no_levanta_la_base() -> None:
    """Quien cambie la orden y quite ``--auth`` no deja la base abierta: no arranca, y dice por qué."""
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
        _mongo(datos, clave, orden=("mongod", "--bind_ip_all")) as nombre,
    ):
        espera(lambda: estado(nombre) == "exited", limite=60, motivo="el arranque sigue en pie")
        codigo = docker("inspect", "--format", "{{.State.ExitCode}}", nombre).stdout.strip()
        assert codigo != "0"
        registro = docker("logs", nombre)
        assert "--auth" in registro.stdout + registro.stderr


def test_sin_usuario_el_arranque_no_levanta_la_base() -> None:
    with (
        volumen(nombre_unico("mongo-datos")) as datos,
        volumen(nombre_unico("mongo-clave")) as clave,
        _mongo(datos, clave, entorno={"CE_MONGO_USUARIO": ""}) as nombre,
    ):
        espera(lambda: estado(nombre) == "exited", limite=60, motivo="el arranque sigue en pie")
        registro = docker("logs", nombre)
        assert "CE_MONGO_USUARIO" in registro.stdout + registro.stderr


# ─────────────────────────────── las comprobaciones de estado ───────────────────────────────

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_BD": BASE,
    "CE_MONGO_TIMEOUT_MS": 2000,
    "CE_MAX_MB_ARCHIVO": 10,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": False,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 1000,
    "CE_NIVEL_LOG": "WARNING",
}


def _salud(uri: str, usuario: str, clave: str) -> tuple[int, dict[str, str]]:
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": uri, "CE_MONGO_USUARIO": usuario, "CE_MONGO_CLAVE": clave}
    )
    aplicacion = create_app(ajustes, prepare_database=False)
    with TestClient(aplicacion, base_url="https://testserver") as cliente:
        respuesta = cliente.get("/api/v1/health")
    estados = {d["nombre"]: d["estado"] for d in respuesta.json()["dependencias"]}
    return respuesta.status_code, estados


def test_la_comprobacion_de_estado_de_la_aplicacion_da_la_base_caida_sin_credenciales(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    """MongoDB contesta a ``ping`` sin credenciales: la comprobación de antes la daba por operativa
    con una aplicación que no podía leer nada (RNF-FIA-02)."""
    _, uri, _ = base_con_clave_generada
    assert _salud(uri, "", "") == (503, {"motor_calculo": "operativo", "mongodb": "no_operativo"})
    assert _salud(uri, USUARIO, "equivocada")[1]["mongodb"] == "no_operativo"


def test_la_comprobacion_de_estado_de_la_aplicacion_da_la_base_operativa_con_credenciales(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    _, uri, contrasena = base_con_clave_generada
    assert _salud(uri, USUARIO, contrasena) == (
        200,
        {"motor_calculo": "operativo", "mongodb": "operativo"},
    )


def test_la_comprobacion_de_estado_de_mongo_entra_con_las_credenciales_de_la_aplicacion(
    base_con_clave_generada: tuple[str, str, str],
) -> None:
    nombre, _, _ = base_con_clave_generada
    assert docker("exec", nombre, "bash", "/ce-uda/mongo/salud.sh", comprobar=False).returncode == 0
    equivocada = docker(
        "exec", "--env", "CE_MONGO_CLAVE=equivocada", nombre, "bash", "/ce-uda/mongo/salud.sh",
        comprobar=False,
    )  # fmt: skip
    assert equivocada.returncode != 0


@pytest.mark.skipif(not openssl_available(), reason="las copias se cifran con openssl")
def test_las_copias_se_conectan_con_credenciales(
    base_con_clave_generada: tuple[str, str, str], tmp_path: Path
) -> None:
    """El servicio ``copias`` usa las mismas variables que la aplicación (RNF-BDD-04, RNF-PRI-07)."""
    _, uri, contrasena = base_con_clave_generada
    entorno = {
        **os.environ,
        **{nombre: str(valor) for nombre, valor in AJUSTES.items()},
        "CE_MONGO_URI": uri,
        "CE_MONGO_USUARIO": USUARIO,
        "CE_MONGO_CLAVE": contrasena,
        "CE_CLAVE_COPIAS": "contrasena-de-las-copias-de-la-prueba",
        "CE_COPIAS_DIRECTORIO": str(tmp_path),
        "CE_COPIAS_HORA": "3",
        "CE_COPIAS_DIAS": "7",
        "PYTHONIOENCODING": "utf-8",
    }
    orden = [sys.executable, str(RAIZ / "scripts" / "copia_seguridad.py"), "respaldar"]
    archivo = tmp_path / "copia.zip"
    con = subprocess.run(
        [*orden, "--archivo", str(archivo)],
        env=entorno, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
    )  # fmt: skip
    assert con.returncode == 0, con.stderr
    sin = subprocess.run(
        [*orden, "--archivo", str(tmp_path / "otra.zip")],
        env={**entorno, "CE_MONGO_USUARIO": "", "CE_MONGO_CLAVE": ""},
        capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
    )  # fmt: skip
    assert sin.returncode != 0
    assert not (tmp_path / "otra.zip").exists()
