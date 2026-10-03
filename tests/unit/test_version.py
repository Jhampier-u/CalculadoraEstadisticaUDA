"""La versión del motor de cálculo tiene que existir, ser única y seguir semver.

Es lo que viaja con cada resultado y con cada exportación (RF-API-02, RF-OUT-04)
y lo que permite detectar que un análisis guardado se recalcularía hoy con un
valor distinto (RF-SES-07). Si deja de ser fiable, la reproducibilidad prometida
en PR-1 deja de poder demostrarse.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import core
from core.version import ENGINE_VERSION

SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")


def test_la_version_del_motor_sigue_versionado_semantico() -> None:
    assert SEMVER.match(ENGINE_VERSION), (
        f"ENGINE_VERSION = {ENGINE_VERSION!r} no sigue versionado semántico (RNF-MAN-05)."
    )


def test_la_version_se_reexporta_desde_el_paquete() -> None:
    assert core.ENGINE_VERSION == ENGINE_VERSION


def test_las_pruebas_de_normalidad_suben_la_version_menor() -> None:
    """RNF-MAN-05: la 1.1.0 añadió la asimetría, la curtosis y advertencias (RF-CAL-10), y la 1.2.0
    añade las pruebas de normalidad y el gráfico Q-Q (ERS v1.8). Ninguna cambia un valor que diera
    la versión anterior, así que cada una sube la versión menor y no la mayor."""
    assert ENGINE_VERSION == "1.2.0"


def test_la_version_del_motor_coincide_con_la_del_proyecto(raiz_repositorio: Path) -> None:
    """Una sola fuente de verdad: si divergen, el número que se exporta miente."""
    pyproject = tomllib.loads((raiz_repositorio / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == ENGINE_VERSION
