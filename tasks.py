#!/usr/bin/env python
"""Ejecutor de tareas del proyecto, sin dependencias externas.

Se usa igual en Windows, macOS y Linux, que es el motivo de que no sea un
Makefile: en Windows no hay ``make`` de serie. El Makefile del repositorio
existe por comodidad en entornos POSIX y se limita a delegar aquí.

    python tasks.py instalar
    python tasks.py probar
    python tasks.py todo
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import cast

RAIZ = Path(__file__).resolve().parent
PY = sys.executable

# La consola de Windows usa cp1252 por defecto y no sabe escribir acentos ni
# caracteres de dibujo. Se fuerza UTF-8; si el flujo no lo admite, se degrada a
# sustitución en lugar de romper la tarea.
for _flujo in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, OSError):  # depende de la consola
        cast(io.TextIOWrapper, _flujo).reconfigure(encoding="utf-8", errors="replace")

_COLOR = sys.stdout.isatty()


def _c(codigo: str) -> str:
    """Devuelve la secuencia de color solo si la salida es una terminal."""
    return codigo if _COLOR else ""


VERDE = _c("\033[92m")
ROJO = _c("\033[91m")
AZUL = _c("\033[94m")
GRIS = _c("\033[90m")
FIN = _c("\033[0m")
REGLA = "-" * 3


def _corre(orden: Sequence[str], variables: Mapping[str, str] | None = None) -> int:
    print(f"{GRIS}$ {' '.join(orden)}{FIN}", flush=True)
    # Los procesos hijos heredan la página de códigos de la consola, que en
    # Windows es cp1252. Sin esto, los mensajes de error en español salen con
    # los acentos rotos, justo cuando más falta hace leerlos.
    entorno = {**os.environ, **(variables or {}), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    return subprocess.run(orden, cwd=RAIZ, env=entorno, check=False).returncode


def instalar() -> int:
    """Instala el núcleo de cálculo en modo editable con las herramientas de desarrollo."""
    return _corre([PY, "-m", "pip", "install", "-e", ".", "--group", "dev"])


def instalar_app() -> int:
    """Añade las dependencias de la capa web, que la suite de pruebas necesita desde el E-11."""
    return _corre([PY, "-m", "pip", "install", "-e", ".[app]", "--group", "dev"])


def formatear() -> int:
    """Aplica el formateador y corrige lo que se pueda corregir solo."""
    codigo = _corre([PY, "-m", "ruff", "format", "."])
    return codigo or _corre([PY, "-m", "ruff", "check", ".", "--fix"])


def revisar() -> int:
    """Formato, análisis estático y tipos. No modifica nada."""
    codigo = _corre([PY, "-m", "ruff", "format", "--check", "."])
    codigo = _corre([PY, "-m", "ruff", "check", "."]) or codigo
    return _corre([PY, "-m", "mypy"]) or codigo


#: Marcador de la batería de validación. La batería tarda más que el resto de
#: las pruebas y necesita R, así que tiene su propia tarea.
SIN_VALIDACION = ["-m", "not validation"]

#: Las pruebas contra MongoDB (marcador integration) arrancan un contenedor efímero: necesitan
#: Docker y la imagen mongo:8.0.30, así que también tienen su propia tarea.
SIN_SERVICIOS = ["-m", "not validation and not integration"]

#: Informe que deja la batería de validación (tests/validation/informe.py).
INFORME_VALIDACION = RAIZ / "informes" / "validacion-numerica.md"


def probar() -> int:
    """Pruebas unitarias y de la interfaz, sin la batería de validación ni MongoDB."""
    return _corre([PY, "-m", "pytest", *SIN_SERVICIOS])


def integracion() -> int:
    """Pruebas contra un MongoDB efímero en Docker: persistencia, TTL, copias y rutas."""
    return _corre([PY, "-m", "pytest", "-m", "integration"])


def validar() -> int:
    """Batería de validación numérica: NIST, SciPy y R, Anexo B, propiedades y casos límite."""
    codigo = _corre([PY, "-m", "pytest", "-m", "validation"])
    if INFORME_VALIDACION.exists():
        print(f"\n{GRIS}Informe de la batería en {INFORME_VALIDACION}{FIN}")
    return codigo


#: RNF-MAN-01: el núcleo, con sus pruebas unitarias, al 90 % de líneas y al 90 % de ramas.
UMBRAL_NUCLEO = 90.0

#: RNF-MAN-02: el resto del sistema al 70 %, con todas las pruebas salvo la validación.
UMBRAL_RESTO = 70.0

#: Donde quedan los informes de cobertura, el navegable incluido.
INFORMES_COBERTURA = RAIZ / ".cobertura"


def orden_cobertura_nucleo(informe: Path) -> list[str]:
    """RNF-MAN-01: el núcleo medido solo con las pruebas unitarias, las de ``tests/unit``.

    Las de integración también ejecutan el núcleo, pero no son pruebas unitarias: con ellas,
    una función sin prueba unitaria contaba como cubierta.
    """
    return [
        PY,
        "-m",
        "pytest",
        "tests/unit",
        "--cov=core",
        "--cov-branch",
        "--cov-report=term-missing",
        f"--cov-report=json:{informe}",
    ]


def orden_cobertura_resto(informe: Path) -> list[str]:
    """RNF-MAN-02: la aplicación, con todas las pruebas salvo la validación, las de MongoDB
    incluidas, y el informe navegable de las dos capas."""
    return [
        PY,
        "-m",
        "pytest",
        *SIN_VALIDACION,
        "--cov=core",
        "--cov=app",
        "--cov-report=term-missing",
        f"--cov-report=html:{INFORMES_COBERTURA.name}",
        f"--cov-report=json:{informe}",
    ]


def cobertura() -> int:
    """El núcleo con sus pruebas unitarias, al 90 % de líneas y de ramas; el resto, al 70 %."""
    nucleo = INFORMES_COBERTURA / "nucleo.json"
    resto = INFORMES_COBERTURA / "cobertura.json"
    codigo = _corre(orden_cobertura_nucleo(nucleo))
    if codigo:
        return codigo
    # Se comprueba ya: la segunda medición reescribe los datos de cobertura.
    fallo_nucleo = comprueba_nucleo(nucleo)
    codigo = _corre(orden_cobertura_resto(resto))
    if codigo:
        return codigo
    fallo_resto = comprueba_resto(resto)
    print(f"\n{GRIS}Informe navegable en {INFORMES_COBERTURA / 'index.html'}{FIN}")
    return 1 if fallo_nucleo or fallo_resto else 0


def _capa(ruta: str) -> str:
    """La capa de un archivo del informe, con la ruta escrita con barras de Windows o de POSIX."""
    return ruta.replace("\\", "/").split("/", 1)[0]


def _resumenes(informe: Path, capa: str) -> list[dict[str, int]] | None:
    """Los resúmenes de los archivos de una capa, o nada si el informe no existe."""
    if not informe.exists():
        print(f"{ROJO}No se ha generado {informe}{FIN}")
        return None
    datos = json.loads(informe.read_text(encoding="utf-8"))
    return [medida["summary"] for ruta, medida in datos["files"].items() if _capa(ruta) == capa]


def _porcentaje(cubierto: int, total: int) -> float:
    """Lo cubierto sobre el total; sin nada que cubrir, no falta nada."""
    return 100.0 if total == 0 else 100.0 * cubierto / total


def _linea_umbral(nombre: str, pct: float, minimo: float) -> bool:
    """Escribe una medida con su mínimo y dice si lo alcanza."""
    alcanza = pct + 1e-9 >= minimo
    color = VERDE if alcanza else ROJO
    print(f"  {color}{nombre:<28} {pct:6.2f} %  (mínimo {minimo:.0f} %){FIN}")
    return alcanza


def comprueba_nucleo(informe: Path) -> int:
    """RNF-MAN-01: líneas y ramas del núcleo, cada una por su lado.

    Sumarlas en una sola cifra dejaba pasar unas ramas por debajo del 90 % escondidas detrás de
    unas líneas por encima. Devuelve 0 si las dos alcanzan el umbral y 1 si no.
    """
    resumenes = _resumenes(informe, "core")
    if resumenes is None:
        return 1
    lineas = _porcentaje(
        sum(r["covered_lines"] for r in resumenes), sum(r["num_statements"] for r in resumenes)
    )
    ramas = _porcentaje(
        sum(r["covered_branches"] for r in resumenes), sum(r["num_branches"] for r in resumenes)
    )
    print(f"\n{GRIS}Núcleo, con las pruebas unitarias (RNF-MAN-01):{FIN}")
    alcanzan = [
        _linea_umbral("core · líneas", lineas, UMBRAL_NUCLEO),
        _linea_umbral("core · ramas", ramas, UMBRAL_NUCLEO),
    ]
    return 0 if all(alcanzan) else 1


def comprueba_resto(informe: Path) -> int:
    """RNF-MAN-02: la aplicación, con líneas y ramas juntas, como se ha medido siempre.

    pytest-cov solo sabe imponer un umbral global, y un umbral global dejaría que una capa mal
    cubierta se escondiera detrás de otra: aquí solo cuentan los archivos de ``app``.
    """
    resumenes = _resumenes(informe, "app")
    if resumenes is None:
        return 1
    cubierto = sum(r["covered_lines"] + r["covered_branches"] for r in resumenes)
    total = sum(r["num_statements"] + r["num_branches"] for r in resumenes)
    print(
        f"\n{GRIS}Resto del sistema, con todas las pruebas salvo la validación (RNF-MAN-02):{FIN}"
    )
    return (
        0
        if _linea_umbral("app · líneas y ramas", _porcentaje(cubierto, total), UMBRAL_RESTO)
        else 1
    )


#: Especificación OpenAPI revisada. Las pruebas del contrato fallan si la que publica
#: la aplicación no coincide con ella, de modo que ningún cambio del contrato pasa
#: sin verse (tests/integration/test_contratos.py).
CONTRATO = RAIZ / "contratos" / "openapi-v1.json"

_GENERA_CONTRATO = """\
import json, sys
from pathlib import Path
from app.main import create_app
destino = Path(sys.argv[1])
destino.parent.mkdir(exist_ok=True)
esquema = json.dumps(create_app().openapi(), ensure_ascii=False, indent=2)
destino.write_text(esquema + "\\n", encoding="utf-8")
"""


def contrato() -> int:
    """Regenera contratos/openapi-v1.json, la especificación OpenAPI revisada."""
    codigo = _corre([PY, "-c", _GENERA_CONTRATO, str(CONTRATO)], _variables_de_ejemplo())
    if codigo == 0:
        print(f"\n{GRIS}Contrato en {CONTRATO}. Revise la diferencia antes de aceptarla.{FIN}")
    return codigo


def _variables_de_ejemplo() -> dict[str, str]:
    """Las variables de .env.example: la aplicación no se construye sin configuración.

    Salvo sus claves, que la aplicación rechaza por ser de ejemplo (RNF-SEG-05, E-28): para
    escribir el contrato basta con unas de usar y tirar, que no se guardan en ningún sitio.
    """
    ejemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    variables = {
        nombre: valor.strip()
        for nombre, valor in re.findall(r"^(CE_[A-Z_]+)=([^#\n]*)", ejemplo, flags=re.MULTILINE)
    }
    for nombre in variables:
        if nombre.startswith("CE_CLAVE_"):
            variables[nombre] = secrets.token_urlsafe(32)
    return variables


def vulnerabilidades() -> int:
    """Busca vulnerabilidades conocidas en las dependencias instaladas y en las del navegador."""
    return _corre([PY, str(RAIZ / "scripts" / "vulnerabilidades.py")])


def rendimiento() -> int:
    """Mide un despliegue en marcha contra la Tabla 21: 20 usuarios en sesiones con pausas."""
    return _corre(
        [
            PY,
            str(RAIZ / "scripts" / "rendimiento.py"),
            "--sesiones",
            "10",
            "--limites",
            "--bloqueo",
            "--salida",
            str(RAIZ / "informes" / "rendimiento.json"),
        ]
    )


def robustez() -> int:
    """Peor caso sobre un despliegue en marcha: 20 usuarios a la vez en cada operación."""
    return _corre(
        [
            PY,
            str(RAIZ / "scripts" / "rendimiento.py"),
            "--salida",
            str(RAIZ / "informes" / "robustez.json"),
        ]
    )


def comunicaciones() -> int:
    """Comprueba en vivo un despliegue en marcha: HTTPS, TLS, cabeceras y estado (RF-COM-01)."""
    # Toma el servidor y los puertos de CE_SERVIDOR_NOMBRE, CE_PUERTO_HTTP y CE_PUERTO_HTTPS,
    # como docker compose (scripts/comprobar_despliegue.py).
    return _corre([PY, str(RAIZ / "scripts" / "comprobar_despliegue.py")])


def limpiar() -> int:
    """Borra artefactos de construcción y de pruebas."""
    objetivos = [
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".hypothesis",
        ".cobertura",
        "dist",
        "build",
    ]
    for nombre in objetivos:
        ruta = RAIZ / nombre
        if ruta.exists():
            shutil.rmtree(ruta, ignore_errors=True)
            print(f"{GRIS}borrado {nombre}{FIN}")
    for cache in RAIZ.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    return 0


def todo() -> int:
    """Revisión completa: lo que debe pasar antes de dar una tarea por terminada."""
    # El análisis de vulnerabilidades va en cada integración (RNF-SEG-07): necesita red, y si
    # no la hay falla, porque un análisis que no se ha hecho no es un análisis limpio.
    for tarea in (revisar, probar, integracion, vulnerabilidades):
        codigo = tarea()
        if codigo:
            return codigo
    return 0


TAREAS: dict[str, Callable[[], int]] = {
    "instalar": instalar,
    "instalar-app": instalar_app,
    "formatear": formatear,
    "revisar": revisar,
    "probar": probar,
    "integracion": integracion,
    "validar": validar,
    "cobertura": cobertura,
    "contrato": contrato,
    "vulnerabilidades": vulnerabilidades,
    "rendimiento": rendimiento,
    "robustez": robustez,
    "comunicaciones": comunicaciones,
    "limpiar": limpiar,
    "todo": todo,
}


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1 or argv[0] not in TAREAS:
        print("Tareas disponibles:\n")
        ancho = max(len(n) for n in TAREAS)
        for nombre, funcion in TAREAS.items():
            doc = (funcion.__doc__ or "").strip().splitlines()[0]
            print(f"  {AZUL}{nombre:<{ancho}}{FIN}  {doc}")
        print("\nUso: python tasks.py <tarea>")
        return 0 if not argv else 2

    nombre = argv[0]
    print(f"{AZUL}{REGLA} {nombre} {REGLA}{FIN}")
    codigo = TAREAS[nombre]()
    marca = f"{VERDE}correcto{FIN}" if codigo == 0 else f"{ROJO}fallo (código {codigo}){FIN}"
    print(f"{AZUL}{REGLA} {nombre}: {marca}{FIN}")
    return codigo


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
