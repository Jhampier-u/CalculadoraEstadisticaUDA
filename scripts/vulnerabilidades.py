"""Análisis de vulnerabilidades conocidas en las dependencias (E-27, RNF-SEG-07).

RNF-SEG-07 pide que las dependencias «se sometan a un análisis automático de vulnerabilidades
conocidas en cada integración». Este script es ese análisis, y se ejecuta con
``python tasks.py vulnerabilidades``, dentro de ``python tasks.py todo`` y en la comprobación
continua del repositorio (``.github/workflows/comprobacion.yml``).

**Qué se analiza.** Lo que de verdad se ejecuta, no lo que el proyecto nombra:

- todas las distribuciones de Python instaladas en el entorno, transitivas incluidas. En la
  comprobación continua, ese entorno es el mismo que construye la imagen;
- el código de terceros que corre en el navegador y que no es una dependencia de Python:
  htmx, plotly.js y Swagger UI, copiados a ``app/static/js``. Un archivo de terceros que
  aparezca allí sin su entrada en :data:`FRONTEND` detiene el análisis: no se puede colar
  nada sin analizar.

**Contra qué.** La base pública OSV (https://osv.dev), que reúne los avisos de PyPI, de npm,
de GitHub y de la Python Packaging Authority. Se le envían solo nombres y versiones de
paquetes públicos: ningún dato del proyecto ni de sus usuarios. Sin dependencias nuevas: la
consulta la hace ``urllib`` de la biblioteca estándar.

**Cuándo falla.** Si algún paquete tiene un aviso, y también si no se ha podido consultar: un
análisis que no se ha hecho no es un análisis limpio.

Códigos de salida: 0, sin avisos; 1, hay avisos, listados en la salida; 2, no se ha podido
hacer el análisis.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, Final, Protocol

OSV_BATCH: Final = "https://api.osv.dev/v1/querybatch"
OSV_AVISO: Final = "https://osv.dev/vulnerability/"
TIMEOUT_SECONDS: Final = 60

FRONTEND: Final[Mapping[str, tuple[str, str]]] = {
    "htmx-2.0.10.min.js": ("htmx.org", "2.0.10"),
    "plotly-4.0.0.min.js": ("plotly.js", "4.0.0"),
    "swagger-ui-5.32.15.min.js": ("swagger-ui-dist", "5.32.15"),
}
"""Los archivos de terceros que se sirven al navegador, con su paquete de npm y su versión.

Las hojas de estilo de Swagger UI salen del mismo paquete y quedan cubiertas por su entrada.
"""

RAIZ: Final = Path(__file__).resolve().parent.parent


@dataclass(frozen=True, order=True, slots=True)
class Package:
    """Un paquete publicado, tal como lo nombra OSV."""

    ecosystem: str
    name: str
    version: str


class Distribution(Protocol):
    """Lo que hace falta saber de una distribución instalada."""

    @property
    def metadata(self) -> Any: ...

    @property
    def version(self) -> str: ...


def _normalized(name: str) -> str:
    """El nombre de un paquete de PyPI como lo compara el índice (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_packages(distributions: Iterable[Distribution]) -> list[Package]:
    """Todas las distribuciones instaladas, una vez cada una, ordenadas."""
    return sorted(
        {
            Package("PyPI", _normalized(str(distribution.metadata["Name"])), distribution.version)
            for distribution in distributions
        }
    )


def frontend_packages(static_js: Path) -> list[Package]:
    """El código de terceros que se sirve al navegador.

    Raises:
        ValueError: si hay un archivo de terceros que el análisis no conoce.
    """
    packages = []
    for file in sorted(static_js.glob("*.min.js")):
        if file.name not in FRONTEND:
            raise ValueError(
                f"{file.name} es código de terceros y no está en FRONTEND: "
                "añádalo con su paquete de npm y su versión antes de servirlo"
            )
        name, version = FRONTEND[file.name]
        packages.append(Package("npm", name, version))
    return packages


def osv_request(packages: Sequence[Package]) -> dict[str, Any]:
    """El cuerpo de la consulta por lotes de OSV: cada paquete con su versión exacta."""
    return {
        "queries": [
            {"package": {"ecosystem": p.ecosystem, "name": p.name}, "version": p.version}
            for p in packages
        ]
    }


def findings(
    packages: Sequence[Package], response: Mapping[str, Any]
) -> list[tuple[Package, tuple[str, ...]]]:
    """Los paquetes con avisos, cada uno con los identificadores de sus avisos.

    Raises:
        ValueError: si la respuesta no trae un resultado por paquete. Dar por limpio lo que
            no se ha mirado sería peor que no mirar.
    """
    results = response.get("results", [])
    if len(results) != len(packages):
        raise ValueError(
            f"OSV ha respondido {len(results)} resultados para {len(packages)} paquetes"
        )
    found = []
    for package, result in zip(packages, results, strict=True):
        identifiers = tuple(sorted(vuln["id"] for vuln in result.get("vulns") or []))
        if identifiers:
            found.append((package, identifiers))
    return found


def query_osv(packages: Sequence[Package]) -> dict[str, Any]:
    """Pregunta a OSV por todos los paquetes a la vez."""
    request = urllib.request.Request(
        OSV_BATCH,
        data=json.dumps(osv_request(packages)).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        answer: dict[str, Any] = json.load(response)
    return answer


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    try:
        python = installed_packages(metadata.distributions())
        browser = frontend_packages(RAIZ / "app" / "static" / "js")
        packages = [*python, *browser]
        found = findings(packages, query_osv(packages))
    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError) as error:
        print(f"No se ha podido hacer el análisis: {error}", file=sys.stderr)
        return 2
    print(
        f"Analizados {len(packages)} paquetes contra OSV: "
        f"{len(python)} de Python instalados y {len(browser)} que se sirven al navegador."
    )
    if not found:
        print("Sin vulnerabilidades conocidas.")
        return 0
    print(f"\n{len(found)} paquetes con vulnerabilidades conocidas:\n")
    for package, identifiers in found:
        print(f"  {package.ecosystem} {package.name} {package.version}")
        for identifier in identifiers:
            print(f"    {identifier}  {OSV_AVISO}{identifier}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
