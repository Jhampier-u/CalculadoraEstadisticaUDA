"""El núcleo de cálculo no puede depender de la capa web ni de la base de datos.

Verifica el principio PR-6 y la restricción RES-07 de la ERS. El aislamiento no
es una preferencia de estilo: es lo que permite verificar el motor por completo
con pruebas unitarias deterministas, sin levantar la aplicación ni MongoDB.

Se comprueba de dos maneras complementarias, porque cada una ve lo que a la otra
se le escapa:

* **Estática.** Se analiza el árbol sintáctico de cada módulo de ``core`` y se
  recogen todas las importaciones, incluidas las que están dentro de una función.
  Detecta la importación diferida, que en tiempo de ejecución podría no llegar
  a dispararse.
* **En ejecución.** Se importan todos los módulos de ``core`` en un intérprete
  limpio y se inspecciona ``sys.modules``. Detecta la dependencia transitiva:
  la que entra por culpa de otra biblioteca y que el análisis estático no ve.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

#: Paquetes de primer nivel que el núcleo tiene terminantemente prohibido arrastrar.
PROHIBIDOS: frozenset[str] = frozenset(
    {
        # marco web y servidor
        "fastapi",
        "starlette",
        "uvicorn",
        "jinja2",
        "python_multipart",
        # validación de entrada: es responsabilidad de la capa de API, no del núcleo
        "pydantic",
        "pydantic_core",
        "pydantic_settings",
        # base de datos
        "pymongo",
        "motor",
        "bson",
        "gridfs",
        # red
        "httpx",
        "requests",
        "aiohttp",
        "httpcore",
        # presentación y exportación
        "plotly",
        "kaleido",
        "latex2mathml",
        "markupsafe",
        "openpyxl",
        "reportlab",
        # registro de la aplicación
        "structlog",
    }
)

#: Lo único que el núcleo puede necesitar además de la biblioteca estándar.
PERMITIDOS_EXTERNOS: frozenset[str] = frozenset({"numpy", "scipy"})


def _modulos_de_core(ruta_core: Path) -> list[Path]:
    """Devuelve todos los archivos .py del paquete del núcleo."""
    return sorted(p for p in ruta_core.rglob("*.py") if "__pycache__" not in p.parts)


def _importaciones_de(archivo: Path) -> set[str]:
    """Nombres de módulo de primer nivel importados por un archivo, a cualquier profundidad.

    Recorre el árbol sintáctico completo, de modo que también recoge las
    importaciones escritas dentro de una función o de un bloque ``try``.
    """
    arbol = ast.parse(archivo.read_text(encoding="utf-8"), filename=str(archivo))
    nombres: set[str] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                nombres.add(alias.name.split(".")[0])
        # ``from . import x`` es relativa: no aporta nombre de primer nivel externo
        elif isinstance(nodo, ast.ImportFrom) and nodo.level == 0 and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


# ─────────────────────────── comprobación estática ───────────────────────────


def test_el_paquete_core_existe_y_no_esta_vacio(ruta_core: Path) -> None:
    """Guarda contra un falso positivo: sin módulos, todo lo demás pasaría en vacío."""
    modulos = _modulos_de_core(ruta_core)
    assert len(modulos) >= 5, (
        f"Solo se han encontrado {len(modulos)} módulos en {ruta_core}. "
        "Las comprobaciones de aislamiento no significarían nada."
    )


def test_ningun_modulo_de_core_importa_la_capa_web(ruta_core: Path) -> None:
    """Análisis estático: ni siquiera dentro de una función."""
    infracciones: dict[str, set[str]] = {}
    for archivo in _modulos_de_core(ruta_core):
        prohibidas = _importaciones_de(archivo) & PROHIBIDOS
        if prohibidas:
            infracciones[archivo.name] = prohibidas

    assert not infracciones, (
        "El núcleo de cálculo importa dependencias de la capa web o de la base de datos, "
        f"lo que incumple PR-6 y RES-07: {infracciones}"
    )


def test_las_dependencias_externas_de_core_estan_en_la_lista_permitida(ruta_core: Path) -> None:
    """El núcleo solo puede apoyarse en la biblioteca estándar, NumPy y SciPy."""
    de_la_estandar = sys.stdlib_module_names
    inesperadas: dict[str, set[str]] = {}
    for archivo in _modulos_de_core(ruta_core):
        externas = {
            nombre
            for nombre in _importaciones_de(archivo)
            if nombre not in de_la_estandar
            and nombre != "core"
            and nombre not in PERMITIDOS_EXTERNOS
        }
        if externas:
            inesperadas[archivo.name] = externas

    assert not inesperadas, (
        "El núcleo ha adquirido dependencias externas no previstas. Si alguna es "
        "legítima, añádela a PERMITIDOS_EXTERNOS y justifícalo; si no, quítala del "
        f"código: {inesperadas}"
    )


# ─────────────────────────── comprobación en ejecución ───────────────────────────

_SONDA = """
import importlib
import json
import pkgutil
import sys

import core

modulos = [m.name for m in pkgutil.walk_packages(core.__path__, core.__name__ + ".")]
for nombre in modulos:
    importlib.import_module(nombre)

cargados = {nombre.split(".")[0] for nombre in sys.modules}
print(json.dumps({"modulos": sorted(modulos), "cargados": sorted(cargados)}))
"""


@pytest.fixture(scope="module")
def sonda_de_importacion(raiz_repositorio: Path) -> dict[str, list[str]]:
    """Importa todo el núcleo en un intérprete limpio y devuelve lo que quedó cargado.

    Hace falta un proceso aparte: dentro de pytest, ``sys.modules`` ya contiene
    media biblioteca y la comprobación no diría nada.
    """
    proceso = subprocess.run(
        [sys.executable, "-c", _SONDA],
        cwd=raiz_repositorio,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proceso.returncode != 0:
        pytest.fail(
            "No se ha podido importar el paquete core en un intérprete limpio.\n"
            f"stdout: {proceso.stdout}\nstderr: {proceso.stderr}"
        )
    datos: dict[str, list[str]] = json.loads(proceso.stdout.strip().splitlines()[-1])
    return datos


def test_importar_core_no_arrastra_la_capa_web(
    sonda_de_importacion: dict[str, list[str]],
) -> None:
    """En ejecución: tampoco por dependencia transitiva."""
    cargados = set(sonda_de_importacion["cargados"])
    filtrados = sorted(cargados & PROHIBIDOS)
    assert not filtrados, (
        "Importar el núcleo de cálculo arrastra dependencias prohibidas, "
        f"probablemente de forma transitiva: {filtrados}"
    )


def test_la_sonda_recorre_todos_los_modulos_del_nucleo(
    sonda_de_importacion: dict[str, list[str]], ruta_core: Path
) -> None:
    """Comprueba que la sonda no se quedó corta: si no importa nada, no prueba nada."""
    esperados = {f"core.{p.stem}" for p in _modulos_de_core(ruta_core) if p.name != "__init__.py"}
    recorridos = set(sonda_de_importacion["modulos"])
    assert esperados <= recorridos, f"La sonda no importó: {sorted(esperados - recorridos)}"
