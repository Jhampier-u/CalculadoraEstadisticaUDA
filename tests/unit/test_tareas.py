"""La tarea de cobertura mide lo que pide la ERS (RNF-MAN-01, RNF-MAN-02, E-28).

RNF-MAN-01: «El núcleo de cálculo deberá alcanzar una cobertura de pruebas unitarias no inferior
al 90 % de líneas y ramas.» La revisión E-28 encontró dos desviaciones en ``python tasks.py
cobertura``:

- medía el núcleo con todas las pruebas, también las de integración contra MongoDB, que no son
  pruebas unitarias;
- comparaba una sola cifra que sumaba líneas y ramas, así que unas ramas por debajo del 90 %
  pasaban escondidas detrás de unas líneas por encima.

RNF-MAN-02 no cambia: el resto del sistema se mide como hasta ahora, con todas las pruebas salvo
la batería de validación, y se le exige un 70 %.

Escritas antes que la tarea.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import tasks


def _informe(tmp_path: Path, archivos: dict[str, tuple[int, int, int, int]]) -> Path:
    """Un informe JSON de coverage.py con, por archivo, (líneas cubiertas, líneas, ramas
    cubiertas, ramas)."""
    datos: dict[str, Any] = {
        "files": {
            ruta: {
                "summary": {
                    "covered_lines": lineas_cubiertas,
                    "num_statements": lineas,
                    "covered_branches": ramas_cubiertas,
                    "num_branches": ramas,
                }
            }
            for ruta, (lineas_cubiertas, lineas, ramas_cubiertas, ramas) in archivos.items()
        }
    }
    informe = tmp_path / "cobertura.json"
    informe.write_text(json.dumps(datos), encoding="utf-8")
    return informe


# ─────────────────────────────── qué pruebas miden qué ───────────────────────────────


def _argumentos_de_pytest(orden: list[str]) -> list[str]:
    """Lo que recibe pytest, sin el intérprete que lo lanza con ``-m pytest``."""
    assert orden[:3] == [tasks.PY, "-m", "pytest"]
    return orden[3:]


def test_el_nucleo_se_mide_solo_con_las_pruebas_unitarias(tmp_path: Path) -> None:
    """RNF-MAN-01: «cobertura de pruebas unitarias», las de ``tests/unit``, sin MongoDB."""
    argumentos = _argumentos_de_pytest(tasks.orden_cobertura_nucleo(tmp_path / "nucleo.json"))
    assert "--cov=core" in argumentos
    assert "--cov-branch" in argumentos
    assert not any(argumento.startswith("--cov=app") for argumento in argumentos)
    # Ni marcadores que añadan las de integración, ni otra carpeta de pruebas.
    assert "-m" not in argumentos
    assert [a for a in argumentos if not a.startswith("--")] == ["tests/unit"]


def test_el_resto_se_sigue_midiendo_con_todas_las_pruebas_salvo_la_validacion(
    tmp_path: Path,
) -> None:
    """RNF-MAN-02, como antes del E-28: también las de MongoDB, y con el informe navegable."""
    argumentos = _argumentos_de_pytest(tasks.orden_cobertura_resto(tmp_path / "cobertura.json"))
    marcador = argumentos.index("-m")
    assert argumentos[marcador : marcador + 2] == tasks.SIN_VALIDACION
    assert "--cov=app" in argumentos
    assert any(argumento.startswith("--cov-report=html") for argumento in argumentos)
    assert not any(argumento.startswith("tests") for argumento in argumentos)


# ─────────────────────────────── los umbrales ───────────────────────────────


def test_lineas_y_ramas_del_nucleo_se_exigen_por_separado(tmp_path: Path) -> None:
    """95 % de líneas y 85 % de ramas suman un 93.3 % que antes pasaba; las ramas no llegan."""
    informe = _informe(tmp_path, {"core/descriptive.py": (95, 100, 17, 20)})
    assert tasks.comprueba_nucleo(informe) == 1


def test_con_lineas_por_debajo_el_nucleo_tampoco_pasa(tmp_path: Path) -> None:
    informe = _informe(tmp_path, {"core/descriptive.py": (89, 100, 20, 20)})
    assert tasks.comprueba_nucleo(informe) == 1


def test_con_lineas_y_ramas_al_noventa_el_nucleo_pasa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    informe = _informe(
        tmp_path,
        {"core/descriptive.py": (45, 50, 9, 10), "core\\position.py": (45, 50, 9, 10)},
    )
    assert tasks.comprueba_nucleo(informe) == 0
    salida = capsys.readouterr().out
    assert "líneas" in salida and "ramas" in salida
    assert "90.00 %" in salida


def test_el_nucleo_solo_cuenta_sus_archivos(tmp_path: Path) -> None:
    """Un archivo de la aplicación mal cubierto no afecta al núcleo, ni uno bien cubierto lo salva."""
    bien = _informe(
        tmp_path, {"core/models.py": (100, 100, 10, 10), "app/main.py": (0, 100, 0, 10)}
    )
    assert tasks.comprueba_nucleo(bien) == 0
    mal = _informe(
        tmp_path, {"core/models.py": (50, 100, 5, 10), "app/main.py": (900, 900, 90, 90)}
    )
    assert tasks.comprueba_nucleo(mal) == 1


def test_el_resto_conserva_su_umbral_del_setenta(tmp_path: Path) -> None:
    """RNF-MAN-02 no distingue líneas de ramas: se mide como antes, con las dos juntas."""
    justo = _informe(tmp_path, {"app/main.py": (60, 80, 10, 20), "core/models.py": (0, 50, 0, 5)})
    assert tasks.comprueba_resto(justo) == 0
    corto = _informe(tmp_path, {"app/main.py": (59, 80, 10, 20)})
    assert tasks.comprueba_resto(corto) == 1


def test_sin_informe_la_comprobacion_falla(tmp_path: Path) -> None:
    assert tasks.comprueba_nucleo(tmp_path / "no-existe.json") == 1
    assert tasks.comprueba_resto(tmp_path / "no-existe.json") == 1
