"""Registro estructurado: JSON por líneas y ningún mensaje de excepción (RNF-FIA-04).

El mensaje de una excepción puede arrastrar valores de los datos del usuario
(«could not convert string to float: 'Juan'»). Por eso ningún registro lo
contiene, lo emita la aplicación o una biblioteca: se anota el tipo y dónde
ocurrió. Escritas antes que la implementación.
"""

from __future__ import annotations

import json
import logging
import warnings
from collections.abc import Iterator

import pytest

from app.logging_config import configure_logging, get_logger

DATO = "Juan Pérez"


@pytest.fixture
def registro_json() -> Iterator[None]:
    """Configura el registro y deja el registrador raíz como estaba al terminar."""
    raiz = logging.getLogger()
    manejadores, nivel = raiz.handlers[:], raiz.level
    configure_logging("INFO")
    yield
    raiz.handlers, raiz.level = manejadores, nivel


def _lineas(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    salida = capsys.readouterr().out
    return [json.loads(linea) for linea in salida.splitlines() if linea.strip()]


def _falla() -> None:
    raise ValueError(f"no se pudo convertir {DATO!r} a número")


@pytest.mark.usefixtures("registro_json")
def test_una_excepcion_registrada_por_la_aplicacion_no_incluye_su_mensaje(
    capsys: pytest.CaptureFixture[str],
) -> None:
    try:
        _falla()
    except ValueError:
        get_logger("prueba").exception("fallo_al_importar")
    (evento,) = _lineas(capsys)
    assert evento["event"] == "fallo_al_importar"
    assert evento["error_type"] == "ValueError"
    assert any("_falla" in marco for marco in evento["stack"])  # type: ignore[attr-defined]
    assert DATO not in json.dumps(evento, ensure_ascii=False)


@pytest.mark.usefixtures("registro_json")
def test_la_excepcion_que_registra_uvicorn_tampoco_incluye_su_mensaje(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Starlette relanza la excepción tras responder 500, y Uvicorn la registra con su traza."""
    try:
        _falla()
    except ValueError as error:
        logging.getLogger("uvicorn.error").error("Exception in ASGI application\n", exc_info=error)
    (evento,) = _lineas(capsys)
    assert evento["level"] == "error"
    assert evento["error_type"] == "ValueError"
    assert DATO not in json.dumps(evento, ensure_ascii=False)
    assert "Traceback" not in json.dumps(evento)


@pytest.mark.usefixtures("registro_json")
def test_los_registros_del_servidor_salen_en_json_y_el_de_acceso_no_sale(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El registro de acceso de Uvicorn anota la IP de origen y la consulta completa."""
    logging.getLogger("uvicorn.error").info("Application startup complete.")
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/1.1" %d', "203.0.113.7", "GET", "/api/v1/datasets?nombre=Juan", 200
    )
    (evento,) = _lineas(capsys)
    assert evento["event"] == "Application startup complete."
    assert {"timestamp", "level"} <= set(evento)


def test_los_avisos_de_openpyxl_no_llegan_a_la_salida(capsys: pytest.CaptureFixture[str]) -> None:
    """openpyxl avisa con ``warnings`` y alguno lleva el valor de una celda del usuario.

    Python los escribiría en la salida de errores, fuera del registro estructurado. Los
    filtros de pytest se retiran dentro de la prueba para ver los de la aplicación.
    """
    aviso = f"Cell B2 is marked as a date but the serial value {DATO} is outside the limits"
    with warnings.catch_warnings(record=True) as avisos:
        warnings.resetwarnings()
        warnings.simplefilter("always")
        configure_logging("INFO")
        warnings.warn_explicit(
            aviso, UserWarning, "_reader.py", 1, module="openpyxl.worksheet._reader"
        )
        warnings.warn_explicit("otro aviso", UserWarning, "otro.py", 1, module="otra_biblioteca")
    assert [str(a.message) for a in avisos] == ["otro aviso"]
    assert DATO not in capsys.readouterr().err
