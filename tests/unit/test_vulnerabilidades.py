"""Análisis automático de vulnerabilidades de las dependencias (E-27, RNF-SEG-07).

RNF-SEG-07 pide que las dependencias «se sometan a un análisis automático de vulnerabilidades
conocidas en cada integración». El análisis consulta la base pública OSV (osv.dev), que reúne
los avisos de PyPI, de npm y de GitHub, y lo hace sin ninguna dependencia nueva.

Aquí se comprueba lo que decide el resultado, sin salir a la red:

- se analiza **lo que de verdad se ejecuta**: todas las distribuciones instaladas, también las
  transitivas, y no solo las que el proyecto nombra;
- se analiza también **lo que se sirve al navegador**: htmx, plotly.js y Swagger UI no son
  dependencias de Python, pero son código de terceros que corre en la pantalla;
- ningún archivo de terceros puede colarse en ``app/static/js`` sin quedar dentro del análisis;
- una respuesta con avisos hace fallar la comprobación, y una que no se puede obtener también:
  un análisis que no se ha hecho no es un análisis limpio.

Escritas antes que la implementación.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "scripts"))

from vulnerabilidades import (  # noqa: E402
    FRONTEND,
    Package,
    findings,
    frontend_packages,
    installed_packages,
    osv_request,
)


class Distribucion:
    """Lo que ``importlib.metadata`` sabe de un paquete instalado, y nada más."""

    def __init__(self, nombre: str, version: str) -> None:
        self.metadata = {"Name": nombre}
        self.version = version


def test_se_analiza_todo_lo_instalado_tambien_lo_transitivo() -> None:
    instalados = installed_packages(
        [Distribucion("FastAPI", "0.141.1"), Distribucion("starlette", "1.6.0")]
    )
    assert Package("PyPI", "fastapi", "0.141.1") in instalados
    assert Package("PyPI", "starlette", "1.6.0") in instalados


def test_los_nombres_se_normalizan_como_en_pypi() -> None:
    """PEP 503: «Pydantic_Settings» y «pydantic-settings» son el mismo paquete."""
    (paquete,) = installed_packages([Distribucion("Pydantic_Settings", "2.15.0")])
    assert paquete.name == "pydantic-settings"


def test_un_paquete_instalado_dos_veces_se_analiza_una() -> None:
    instalados = installed_packages(
        [Distribucion("numpy", "2.4.6"), Distribucion("NumPy", "2.4.6")]
    )
    assert len(instalados) == 1


def test_se_analiza_tambien_lo_que_corre_en_el_navegador() -> None:
    paquetes = frontend_packages(RAIZ / "app" / "static" / "js")
    assert Package("npm", "htmx.org", "2.0.10") in paquetes
    assert Package("npm", "plotly.js", "4.0.0") in paquetes
    assert Package("npm", "swagger-ui-dist", "5.32.15") in paquetes


def test_ningun_archivo_de_terceros_queda_fuera_del_analisis() -> None:
    """Un .min.js nuevo en /static sin su entrada en FRONTEND haría fallar esta prueba."""
    de_terceros = sorted(p.name for p in (RAIZ / "app" / "static" / "js").glob("*.min.js"))
    assert de_terceros == sorted(FRONTEND)


def test_un_archivo_de_terceros_desconocido_se_rechaza(tmp_path: Path) -> None:
    (tmp_path / "libreria-1.0.0.min.js").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match=r"libreria-1\.0\.0\.min\.js"):
        frontend_packages(tmp_path)


def test_la_consulta_pide_cada_paquete_con_su_version_exacta() -> None:
    cuerpo = osv_request([Package("PyPI", "jinja2", "3.1.6"), Package("npm", "htmx.org", "2.0.10")])
    assert cuerpo == {
        "queries": [
            {"package": {"ecosystem": "PyPI", "name": "jinja2"}, "version": "3.1.6"},
            {"package": {"ecosystem": "npm", "name": "htmx.org"}, "version": "2.0.10"},
        ]
    }


def test_sin_avisos_no_hay_hallazgos() -> None:
    paquetes = [Package("PyPI", "jinja2", "3.1.6"), Package("PyPI", "numpy", "2.4.6")]
    assert findings(paquetes, {"results": [{}, {"vulns": []}]}) == []


def test_cada_aviso_se_atribuye_a_su_paquete() -> None:
    """OSV responde en el mismo orden en que se pregunta."""
    paquetes = [Package("PyPI", "jinja2", "3.0.0"), Package("PyPI", "numpy", "2.4.6")]
    respuesta = {
        "results": [{"vulns": [{"id": "GHSA-h5c8-rqwp-cp95"}, {"id": "PYSEC-2024-1"}]}, {}]
    }
    assert findings(paquetes, respuesta) == [
        (Package("PyPI", "jinja2", "3.0.0"), ("GHSA-h5c8-rqwp-cp95", "PYSEC-2024-1"))
    ]


def test_una_respuesta_que_no_casa_con_la_pregunta_no_se_da_por_buena() -> None:
    """Menos resultados que preguntas sería dar por limpio lo que no se ha mirado."""
    paquetes = [Package("PyPI", "jinja2", "3.1.6"), Package("PyPI", "numpy", "2.4.6")]
    with pytest.raises(ValueError, match="2 paquetes"):
        findings(paquetes, {"results": [{}]})
