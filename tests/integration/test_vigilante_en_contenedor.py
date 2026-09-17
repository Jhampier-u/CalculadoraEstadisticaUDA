"""El vigilante en shell, en las imágenes donde se ejecuta: Nginx y MongoDB (E-28, RNF-FIA-02).

Las imágenes del proxy y de la base de datos no tienen Python, así que su vigilante es un guion
POSIX (``scripts/vigilante.sh``). Se ejecuta con el ``sh`` de BusyBox en la de Nginx y con dash
en la de MongoDB, y lo que decide depende de detalles que cambian de un intérprete a otro —la
aritmética, ``read``, ``kill`` con el proceso -1—: por eso se prueba dentro de las dos imágenes, con
un contenedor arrancado con ``init`` como en el despliegue y un proceso principal cualquiera.

Lo que se comprueba es lo que promete: salir con el código de la comprobación, contar los fallos
seguidos fuera del periodo de arranque, terminar el proceso principal al llegar al umbral solo en
producción, matar a los demás si no acaba, cortar una comprobación que no acaba y empezar de cero
cuando el contenedor se reinicia.

Escritas antes que la implementación.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from contenedores import (
    MONGO_IMAGE,
    NGINX_IMAGE,
    RAIZ,
    contenedor,
    docker,
    espera,
    estado,
    montaje,
    nombre_unico,
)

pytestmark = pytest.mark.integration

IMAGENES = [pytest.param(NGINX_IMAGE, id="busybox"), pytest.param(MONGO_IMAGE, id="dash")]

DORMIR = ("sleep", "600")
SORDO = ("sh", "-c", 'trap "" TERM; while :; do sleep 1; done')
"""Un proceso principal que ignora SIGTERM, como un uvicorn que espera a una petición colgada."""


@contextmanager
def _contenedor_vigilado(
    imagen: str, *, entorno: str = "produccion", proceso: tuple[str, ...] = DORMIR
) -> Iterator[str]:
    argumentos = [
        "--init",
        "--env", f"CE_ENTORNO={entorno}",
        *montaje(RAIZ / "scripts" / "vigilante.sh", "/ce-uda/vigilante.sh"),
        "--entrypoint", proceso[0],
        imagen, *proceso[1:],
    ]  # fmt: skip
    with contenedor(nombre_unico("vigilante"), *argumentos) as nombre:
        espera(lambda: estado(nombre) == "running", limite=30, motivo="el contenedor no arranca")
        yield nombre


def _vigila(
    nombre: str, *comprobacion: str, tras: int = 2, gracia: int = 0, limite: int = 5
) -> int:
    return docker(
        "exec", nombre, "sh", "/ce-uda/vigilante.sh",
        "--reiniciar-tras", str(tras), "--gracia", str(gracia), "--limite", str(limite),
        "--", *comprobacion,
        comprobar=False,
    ).returncode  # fmt: skip


def _sigue_en_marcha(nombre: str, segundos: float = 3.0) -> bool:
    """Si el contenedor sigue en marcha pasado un rato: una señal tarda algo en hacer efecto."""
    time.sleep(segundos)
    return estado(nombre) == "running"


@pytest.mark.parametrize("imagen", IMAGENES)
def test_sale_con_el_codigo_de_la_comprobacion(imagen: str) -> None:
    """Docker lee el código de salida: 0 es sano y cualquier otro, enfermo."""
    with _contenedor_vigilado(imagen) as nombre:
        assert _vigila(nombre, "true") == 0
        assert _vigila(nombre, "false") == 1
        assert _sigue_en_marcha(nombre), "un fallo suelto no reinicia nada"


@pytest.mark.parametrize("imagen", IMAGENES)
def test_tras_los_fallos_seguidos_termina_el_proceso_principal(imagen: str) -> None:
    """RNF-FIA-02: con docker compose, restart solo actúa si el proceso termina."""
    with _contenedor_vigilado(imagen) as nombre:
        assert _vigila(nombre, "false") == 1
        assert _vigila(nombre, "false") == 1
        espera(lambda: estado(nombre) == "exited", limite=30, motivo="el contenedor no ha parado")
        registro = docker("logs", nombre)
        assert "vigilante" in registro.stdout + registro.stderr, "el reinicio queda en el registro"


@pytest.mark.parametrize("imagen", IMAGENES)
def test_un_acierto_pone_la_cuenta_a_cero(imagen: str) -> None:
    with _contenedor_vigilado(imagen) as nombre:
        for comprobacion in ("false", "true", "false", "true", "false"):
            _vigila(nombre, comprobacion)
        assert _sigue_en_marcha(nombre)


@pytest.mark.parametrize("imagen", IMAGENES)
def test_durante_el_periodo_de_arranque_los_fallos_no_cuentan(imagen: str) -> None:
    with _contenedor_vigilado(imagen) as nombre:
        for _ in range(4):
            assert _vigila(nombre, "false", gracia=3600) == 1
        assert _sigue_en_marcha(nombre)
        # Con el arranque ya pasado, dos fallos bastan.
        _vigila(nombre, "false")
        _vigila(nombre, "false")
        espera(lambda: estado(nombre) == "exited", limite=30, motivo="el contenedor no ha parado")


@pytest.mark.parametrize("imagen", IMAGENES)
def test_fuera_de_produccion_no_termina_nada(imagen: str) -> None:
    """Tabla 26: el reinicio automático es de producción."""
    with _contenedor_vigilado(imagen, entorno="pruebas") as nombre:
        for _ in range(4):
            assert _vigila(nombre, "false", tras=1) == 1
        assert _sigue_en_marcha(nombre)


@pytest.mark.parametrize("imagen", IMAGENES)
def test_si_el_proceso_principal_no_acaba_el_siguiente_fallo_mata_a_los_demas(imagen: str) -> None:
    with _contenedor_vigilado(imagen, proceso=SORDO) as nombre:
        assert _vigila(nombre, "false", tras=1) == 1
        assert _sigue_en_marcha(nombre), "ignora SIGTERM, así que sigue ahí"
        assert _vigila(nombre, "false", tras=1) == 1
        espera(lambda: estado(nombre) == "exited", limite=30, motivo="el contenedor no ha parado")


@pytest.mark.parametrize("imagen", IMAGENES)
def test_una_comprobacion_que_no_acaba_se_corta_y_cuenta_como_fallo(imagen: str) -> None:
    """Si la corta Docker por su plazo, el fallo no llega a anotarse; el vigilante la corta antes."""
    with _contenedor_vigilado(imagen) as nombre:
        inicio = time.monotonic()
        assert _vigila(nombre, "sleep", "60", limite=1) != 0
        assert time.monotonic() - inicio < 15
        assert _vigila(nombre, "sleep", "60", limite=1) != 0
        espera(lambda: estado(nombre) == "exited", limite=30, motivo="el contenedor no ha parado")


@pytest.mark.parametrize("imagen", IMAGENES)
def test_un_contenedor_reiniciado_empieza_la_cuenta_de_cero(imagen: str) -> None:
    """El sistema de archivos del contenedor sobrevive al reinicio, y con él la cuenta guardada."""
    with _contenedor_vigilado(imagen) as nombre:
        assert _vigila(nombre, "false") == 1
        docker("restart", "--time", "5", nombre)
        espera(lambda: estado(nombre) == "running", limite=30, motivo="no ha vuelto a arrancar")
        assert _vigila(nombre, "false") == 1
        assert _sigue_en_marcha(nombre), "un fallo antes del reinicio no cuenta después"
