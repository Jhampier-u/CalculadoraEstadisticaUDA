"""Análisis: varias variables y varias medidas en una petición (E-16, RF-CAL-02, RF-API-04).

El servicio no calcula nada: pide cada medida al núcleo y viste lo que devuelve. Lo que
añade es lo que el núcleo no puede saber:

- que una medida que falla no impide devolver las demás (RNF-FIA-03);
- que el identificador de un análisis se deriva de su contenido, así que repetir la misma
  petición sobre los mismos datos da el mismo análisis (RF-API-04);
- que la instantánea guardada reproduce exactamente la respuesta (RF-SES-06).

Estas pruebas no necesitan la base de datos.

Escritas antes que la implementación.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from app.errors import ApiError
from app.schemas.analyses import AnalysisRequest, MeasureComputed, MeasureFailed, StoredAnalysis
from app.services import analyses
from app.services.analyses import (
    analysis_document,
    analysis_id,
    build_analysis,
    check_request,
    compute_variables,
    snapshot_bytes,
    stored_analysis,
)
from core.analysis import request_measure
from core.models import Scale
from core.scales import Typing, type_variable
from core.version import ENGINE_VERSION

ID = "6650a1b2c3d4e5f6a7b8c9d0"
PROPIETARIO = "sesion:" + "a" * 64
MODIFICADO = datetime(2026, 9, 14, 10, 0, tzinfo=UTC)
PETICION_ID = "4e74c9d3103d4d9ba54c833501f62aba"

PUNTAJE = type_variable(
    "Puntaje",
    (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip
FACULTAD = type_variable(
    "Facultad",
    ("Administración", "Filosofía", "Ciencia y Tecnología", "Administración", "Medicina", "Diseño"),
)
SATISFACCION = type_variable(
    "Satisfacción",
    ("Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja"),
    Typing(scale=Scale.ORDINAL, categories=("Muy baja", "Baja", "Media", "Alta", "Muy alta")),
)
VARIABLES = {t.variable.name: t for t in (PUNTAJE, FACULTAD, SATISFACCION)}


def _peticion(**campos: Any) -> AnalysisRequest:
    return AnalysisRequest.model_validate({"conjuntoId": ID, **campos})


def _por_clave(resultados: list[Any]) -> dict[str, Any]:
    claves = [(r.key, getattr(r, "order", None)) for r in resultados]
    return {
        clave if orden is None else f"{clave}:{orden:g}": r
        for (clave, orden), r in zip(claves, resultados, strict=True)
    }


def test_una_peticion_devuelve_una_tabla_de_medidas_por_variable_en_el_orden_pedido() -> None:
    """RF-CAL-02 y CU-04: la media de Facultad se rechaza y el resto se calcula."""
    peticion = _peticion(variables=["Facultad", "Puntaje"], medidas=["n", "media", "moda"])
    facultad, puntaje = compute_variables(peticion, VARIABLES, request_id=PETICION_ID)
    assert (facultad.name, facultad.scale, facultad.valid_n, facultad.missing_n) == (
        "Facultad",
        "nominal",
        6,
        0,
    )
    assert [r.kind for r in facultad.results] == ["medida", "no_admitida", "medida"]
    assert [r.kind for r in puntaje.results] == ["medida", "medida", "medida"]
    media = puntaje.results[1]
    assert isinstance(media, MeasureComputed) and media.value == 74.125


def test_cada_orden_de_percentil_da_su_resultado_en_el_orden_pedido() -> None:
    peticion = _peticion(
        variables=["Satisfacción"], medidas=["percentil", "mediana"], percentiles=[90, 50]
    )
    (satisfaccion,) = compute_variables(peticion, VARIABLES, request_id=PETICION_ID)
    assert [(r.key, getattr(r, "order", None)) for r in satisfaccion.results] == [
        ("percentil", 90.0),
        ("percentil", 50.0),
        ("mediana", None),
    ]


def test_una_medida_que_falla_no_impide_devolver_las_demas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-FIA-03 y CU-04 E2: la fallida se señala sola, con el identificador de la petición."""

    def falla_la_media(clave: str, *args: Any, **kwargs: Any) -> Any:
        if clave == "media":
            raise ZeroDivisionError("Puntaje 62 71 68")
        return request_measure(clave, *args, **kwargs)

    monkeypatch.setattr(analyses, "request_measure", falla_la_media)
    peticion = _peticion(variables=["Puntaje"], medidas=["n", "media", "mediana"])
    with capture_logs() as registros:
        (puntaje,) = compute_variables(peticion, VARIABLES, request_id=PETICION_ID)

    n, media, mediana = puntaje.results
    assert (n.kind, media.kind, mediana.kind) == ("medida", "fallida", "medida")
    assert isinstance(media, MeasureFailed)
    assert (media.key, media.label, media.order) == ("media", "Media aritmética", None)
    assert media.reason == (
        "No se ha podido calcular esta medida. Si persiste, comuníquelo indicando el "
        f"identificador {PETICION_ID}."
    )
    (registro,) = [r for r in registros if r["event"] == "medida_fallida"]
    assert (registro["error_type"], registro["request_id"], registro["clave"]) == (
        "ZeroDivisionError",
        PETICION_ID,
        "media",
    )
    # Ni el mensaje de la excepción, que puede arrastrar datos, ni el nombre de la variable.
    assert "Puntaje" not in str(registro) and "62 71 68" not in str(registro)


def test_una_variable_o_una_medida_que_no_existen_se_senalan_en_su_posicion() -> None:
    peticion = _peticion(variables=["Puntaje", "Edad"], medidas=["media", "coeficiente_gini", "n"])
    with pytest.raises(ApiError) as error:
        check_request(peticion, list(VARIABLES))
    assert error.value.status_code == 422
    assert [(d.location, d.type) for d in error.value.details] == [
        (["body", "variables", 1], "variable_inexistente"),
        (["body", "medidas", 1], "medida_inexistente"),
    ]
    assert error.value.details[1].message == (
        "No es una medida del catálogo: consulte las claves en GET /api/v1/catalog."
    )
    check_request(_peticion(variables=["Puntaje"], medidas=["tabla_frecuencias"]), list(VARIABLES))


# ─────────────────────────────── identificador e instantánea ───────────────────────────────


def _identificador(peticion: AnalysisRequest, **cambios: Any) -> str:
    datos: dict[str, Any] = {"owner": PROPIETARIO, "dataset_modified_at": MODIFICADO, **cambios}
    return analysis_id(peticion, **datos)


def test_el_identificador_se_deriva_del_contenido() -> None:
    """RF-API-04: mismos datos y misma petición, mismo análisis; cualquier cambio, otro."""
    peticion = _peticion(variables=["Puntaje"], medidas=["media"])
    identificador = _identificador(peticion)
    assert len(identificador) == 24 and int(identificador, 16) >= 0
    assert _identificador(_peticion(variables=["Puntaje"], medidas=["media"])) == identificador

    distintos = {
        _identificador(_peticion(variables=["Puntaje"], medidas=["media", "n"])),
        _identificador(
            _peticion(variables=["Puntaje"], medidas=["media"], opciones={"decimales": 2})
        ),
        _identificador(peticion, owner="sesion:" + "b" * 64),
        _identificador(peticion, dataset_modified_at=MODIFICADO + timedelta(milliseconds=1)),
        _identificador(
            _peticion(
                conjuntoId="6650a1b2c3d4e5f6a7b8c9e0", variables=["Puntaje"], medidas=["media"]
            )
        ),
    }
    assert identificador not in distintos and len(distintos) == 5


def test_la_instantanea_reproduce_el_analisis_tal_como_se_respondio() -> None:
    """RF-SES-06: los mismos resultados y los convenios de entonces."""
    peticion = _peticion(
        variables=["Puntaje", "Satisfacción"],
        medidas=["media", "q3", "tabla_frecuencias", "diagrama_caja"],
        opciones={"tipoCuartil": 6},
    )
    creado = datetime(2026, 9, 14, 10, 30, 0, 123000, tzinfo=UTC)
    analisis = build_analysis(
        peticion,
        compute_variables(peticion, VARIABLES, request_id=PETICION_ID),
        analysis_id="6650a1b2c3d4e5f6a7b8ca01",
        created_at=creado,
    )
    assert analisis.engine_version == ENGINE_VERSION
    assert (
        analisis.convention
        == "muestral (n − 1) · cuartil tipo 6 · regla 2^k · 1.5·RIC · 3 decimales"
    )
    q3 = _por_clave(analisis.variables[0].results)["q3"]
    assert isinstance(q3, MeasureComputed) and q3.value == 84.5

    instantanea = snapshot_bytes(analisis)
    assert b"creadoEn" not in instantanea
    recuperado = stored_analysis(instantanea, created_at=creado)
    assert recuperado == StoredAnalysis.model_validate(
        {**analisis.model_dump(by_alias=True), "motorVersionVigente": ENGINE_VERSION}
    )
    assert snapshot_bytes(recuperado) == instantanea


def test_los_metadatos_guardan_lo_pedido_con_sus_convenios_y_el_motor() -> None:
    """Tabla 22: variables y medidas seleccionadas, opciones aplicadas y versión del motor."""
    peticion = _peticion(
        variables=["Puntaje"], medidas=["percentil"], percentiles=[90], opciones={"decimales": 2}
    )
    creado = datetime(2026, 9, 14, 10, 30, tzinfo=UTC)
    modificado = creado - timedelta(minutes=5)
    documento = analysis_document(
        peticion,
        owner=PROPIETARIO,
        created_at=creado,
        expires_at=creado + timedelta(hours=24),
        dataset_modified_at=modificado,
    )
    escrito = documento.to_mongo()
    assert str(escrito["conjuntoId"]) == ID
    # La versión de los datos con que se calculó: guardarlo comprueba que siguen siendo esos (CU-11).
    assert escrito["conjuntoModificadoEn"] == modificado
    assert (escrito["variables"], escrito["medidas"], escrito["percentiles"]) == (
        ("Puntaje",),
        ("percentil",),
        (90.0,),
    )
    assert escrito["opciones"]["decimales"] == 2 and escrito["opciones"]["tipoCuartil"] == 7
    assert (escrito["motorVersion"], escrito["propietario"]) == (ENGINE_VERSION, PROPIETARIO)
