"""Importación de archivos por la interfaz: ``POST /api/v1/datasets/import`` (E-13).

Con los archivos de ``tests/integration/archivos``: el Anexo B.1 en las tres
codificaciones y con los tres delimitadores, un decimal con coma, un decimal ambiguo y
dos archivos dañados. Los libros XLSX se construyen pieza a pieza en la prueba, para
que se vea qué contiene cada celda: una fórmula con su valor guardado, un error, un
valor lógico.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import io
import json
import tempfile
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from app.api import datasets as datasets_api
from app.capacity import MemoryBudget, reserve_memory
from app.config import Settings
from app.main import create_app
from app.middleware import (
    UPLOAD_FORM_ALLOWANCE,
    MemoryAdmissionMiddleware,
    UploadSizeLimitMiddleware,
)
from app.resources import text
from app.resources.anexo_b import B8_SATISFACCION, B8_SATISFACCION_ORDER
from app.services.datasets import typed_from_import
from app.services.health import DependencyCheck

ARCHIVOS = Path(__file__).with_name("archivos")
MIB = 1024 * 1024

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
    "CE_MONGO_BD": "ce_uda_pruebas",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 200,
    "CE_MAX_MB_ARCHIVO": 10,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

# Tabla 35, casos 1 a 24.
PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip
PRIMERAS_20 = [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)][:20]

Json = dict[str, Any]


async def _responde() -> None:
    return None


def _cliente(**cambios: object) -> TestClient:
    app = create_app(
        settings=Settings.model_validate({**AJUSTES, **cambios}),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    with _cliente() as client:
        yield client


@pytest.fixture
def creados(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Las rutas de los directorios temporales que se crean durante la prueba."""
    rutas: list[str] = []
    original = tempfile.mkdtemp

    def espia(*args: Any, **kwargs: Any) -> str:
        ruta: str = original(*args, **kwargs)
        rutas.append(ruta)
        return ruta

    monkeypatch.setattr(tempfile, "mkdtemp", espia)
    return rutas


def _importar(cliente: TestClient, nombre: str, contenido: bytes, **campos: str) -> Any:
    return cliente.post(
        "/api/v1/datasets/import",
        files={"archivo": (nombre, contenido, "application/octet-stream")},
        data=campos,
    )


def _archivo(nombre: str) -> bytes:
    return (ARCHIVOS / nombre).read_bytes()


def _vista(respuesta: Any) -> Json:
    assert respuesta.status_code == 200, respuesta.text
    cuerpo: Json = respuesta.json()
    return cuerpo


def _detalles(respuesta: Any, estado: int = 422) -> list[Json]:
    assert respuesta.status_code == estado, respuesta.text
    detalles: list[Json] = respuesta.json()["detalles"]
    return detalles


# ─────────────────────────────── codificaciones y delimitadores ───────────────────────────────


@pytest.mark.parametrize(
    ("nombre", "formato", "codificacion", "delimitador"),
    [
        ("anexo_b1_utf8_coma.csv", "csv", "utf-8", "coma"),
        ("anexo_b1_utf8_bom_punto_y_coma.csv", "csv", "utf-8-bom", "punto_y_coma"),
        ("anexo_b1_windows1252_tabulador.tsv", "tsv", "windows-1252", "tabulador"),
    ],
)
def test_el_anexo_b1_se_importa_igual_en_cada_codificacion_y_delimitador(
    cliente: TestClient, nombre: str, formato: str, codificacion: str, delimitador: str
) -> None:
    vista = _vista(_importar(cliente, nombre, _archivo(nombre)))
    assert (vista["formato"], vista["codificacion"], vista["delimitador"]) == (
        formato,
        codificacion,
        delimitador,
    )
    assert (vista["nombre"], vista["nFilas"], vista["encabezado"]) == (Path(nombre).stem, 24, True)
    assert vista["separadorDecimal"] is None
    assert (vista["hojas"], vista["hoja"], vista["confirmacionesPendientes"]) == ([], None, [])
    assert vista["columnas"] == [
        {
            "nombre": "Puntaje",
            "escalaInferida": "metrica",
            "escala": "metrica",
            "categorias": None,
            "identificador": False,
            "nOmitido": 0,
            "nNoInterpretable": 0,
            "separadorDecimal": None,
        },
        {
            "nombre": "Facultad",
            "escalaInferida": "nominal",
            "escala": "nominal",
            "categorias": None,
            "identificador": False,
            "nOmitido": 0,
            "nNoInterpretable": 0,
            "separadorDecimal": None,
        },
    ]
    # RF-IMP-07: las 20 primeras filas, con las tildes intactas en las tres codificaciones.
    assert vista["filas"] == PRIMERAS_20


def test_el_usuario_puede_corregir_el_delimitador(cliente: TestClient) -> None:
    """RF-IMP-02: con punto y coma, el archivo separado por comas es una sola columna."""
    vista = _vista(
        _importar(
            cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), delimitador="punto_y_coma"
        )
    )
    assert [c["nombre"] for c in vista["columnas"]] == ["Puntaje,Facultad"]
    assert vista["delimitador"] == "punto_y_coma"


def test_el_usuario_puede_corregir_la_codificacion(cliente: TestClient) -> None:
    """RF-IMP-03: leído como UTF-8, el Windows-1252 deja ilegibles las celdas con tilde."""
    vista = _vista(
        _importar(
            cliente,
            "anexo_b1.tsv",
            _archivo("anexo_b1_windows1252_tabulador.tsv"),
            codificacion="utf-8",
        )
    )
    facultad = vista["columnas"][1]
    assert vista["codificacion"] == "utf-8"
    assert facultad["nNoInterpretable"] == sum(1 for f in FACULTAD if f != "Medicina")


def test_sin_encabezado_la_primera_fila_es_de_datos(cliente: TestClient) -> None:
    """RF-IMP-04. «Puntaje» pasa a ser un dato de texto, así que la columna ya no es métrica."""
    vista = _vista(
        _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), encabezado="false")
    )
    assert [c["nombre"] for c in vista["columnas"]] == ["Columna 1", "Columna 2"]
    assert vista["nFilas"] == 25
    assert vista["filas"][0] == ["Puntaje", "Facultad"]
    assert vista["columnas"][0]["escalaInferida"] == "nominal"


# ─────────────────────────────── separador decimal ───────────────────────────────


def test_la_coma_decimal_se_decide_con_la_columna_completa(cliente: TestClient) -> None:
    vista = _vista(_importar(cliente, "sobre_10.csv", _archivo("anexo_b1_decimal_coma.csv")))
    assert vista["separadorDecimal"] == "coma"
    assert vista["confirmacionesPendientes"] == []
    assert [fila[1] for fila in vista["filas"]] == [p / 10 for p in PUNTAJE[:20]]
    assert vista["columnas"][1]["escalaInferida"] == "metrica"
    assert [c["separadorDecimal"] for c in vista["columnas"]] == [None, "coma"]


def test_el_separador_decimal_ambiguo_no_se_decide_y_pide_confirmacion(cliente: TestClient) -> None:
    """RF-IMP-05: «1,550» puede ser 1550 o 1.55, y ninguna celda lo resuelve."""
    vista = _vista(_importar(cliente, "ponderado.csv", _archivo("anexo_b1_decimal_ambiguo.csv")))
    assert vista["separadorDecimal"] is None
    (pendiente,) = vista["confirmacionesPendientes"]
    assert (pendiente["tipo"], pendiente["columna"], pendiente["opciones"]) == (
        "separador_decimal_ambiguo",
        "Puntaje ponderado",
        ["punto", "coma"],
    )
    # Mientras no se decide, los valores se enseñan tal como están escritos.
    assert vista["filas"][0] == [1, "1,550"]
    assert vista["columnas"][1]["separadorDecimal"] is None


def test_confirmar_con_la_ambiguedad_pendiente_se_rechaza_en_su_campo(cliente: TestClient) -> None:
    """La decisión pendiente se señala en el campo que la responde, que es por columna desde la
    decisión 1 tras la revisión E-28: antes se señalaba en «separadorDecimal», el de todo el
    archivo, que sigue pudiendo responderla."""
    respuesta = _importar(
        cliente, "ponderado.csv", _archivo("anexo_b1_decimal_ambiguo.csv"), confirmar="true"
    )
    (detalle,) = _detalles(respuesta)
    assert respuesta.json()["codigo"] == "importacion"
    assert (detalle["ubicacion"], detalle["columna"], detalle["tipo"]) == (
        ["body", "separadoresDecimales", "Puntaje ponderado"],
        "Puntaje ponderado",
        "separador_decimal_ambiguo",
    )


@pytest.mark.parametrize(
    ("separador", "esperados"),
    [
        ("punto", [p * 25 for p in PUNTAJE[:20]]),
        ("coma", [p * 25 / 1000 if p * 25 >= 1000 else p * 25 for p in PUNTAJE[:20]]),
    ],
)
def test_la_eleccion_del_usuario_resuelve_la_ambiguedad(
    cliente: TestClient, separador: str, esperados: list[float]
) -> None:
    vista = _vista(
        _importar(
            cliente,
            "ponderado.csv",
            _archivo("anexo_b1_decimal_ambiguo.csv"),
            separadorDecimal=separador,
        )
    )
    assert vista["separadorDecimal"] == separador
    assert vista["confirmacionesPendientes"] == []
    assert [fila[1] for fila in vista["filas"]] == esperados


DOS_AMBIGUAS = b"Caso;Nota;Ponderado;Bonificado\r\n1;74,5;1,550;2,125\r\n2;68;1,775;3,250\r\n3;81,25;1,700;2,000\r\n"
"""Nota lleva coma decimal; Ponderado y Bonificado pueden llevar coma decimal o de miles."""


def _separadores(**por_columna: str) -> str:
    return json.dumps(por_columna, ensure_ascii=False)


def test_cada_columna_ambigua_se_confirma_por_separado(cliente: TestClient) -> None:
    """RF-IMP-05 y decisión 1 tras la revisión E-28: la coma de Nota no decide Ponderado ni
    Bonificado. Cada una se pregunta, y se responde por columna en «separadoresDecimales»."""
    vista = _vista(_importar(cliente, "dos.csv", DOS_AMBIGUAS))
    assert [p["columna"] for p in vista["confirmacionesPendientes"]] == ["Ponderado", "Bonificado"]
    assert [c["separadorDecimal"] for c in vista["columnas"]] == [None, "coma", None, None]

    una = _separadores(Ponderado="coma")
    respondida = _vista(_importar(cliente, "dos.csv", DOS_AMBIGUAS, separadoresDecimales=una))
    assert [p["columna"] for p in respondida["confirmacionesPendientes"]] == ["Bonificado"]
    assert [c["separadorDecimal"] for c in respondida["columnas"]] == [None, "coma", "coma", None]
    assert respondida["filas"][0] == [1, 74.5, 1.55, "2,125"]

    (detalle,) = _detalles(
        _importar(cliente, "dos.csv", DOS_AMBIGUAS, confirmar="true", separadoresDecimales=una)
    )
    assert (detalle["ubicacion"], detalle["columna"], detalle["tipo"]) == (
        ["body", "separadoresDecimales", "Bonificado"],
        "Bonificado",
        "separador_decimal_ambiguo",
    )

    las_dos = _separadores(Ponderado="coma", Bonificado="punto")
    todas = _vista(_importar(cliente, "dos.csv", DOS_AMBIGUAS, separadoresDecimales=las_dos))
    assert (todas["confirmacionesPendientes"], todas["separadorDecimal"]) == ([], None)
    assert todas["filas"][0] == [1, 74.5, 1.55, 2125]


def test_el_separador_de_todo_el_archivo_y_el_de_una_columna_se_combinan(
    cliente: TestClient,
) -> None:
    """«separadorDecimal» sigue fijando el de todo el archivo; lo respondido para una columna
    manda en ella. El del archivo es el de sus columnas con decimales cuando coinciden."""
    vista = _vista(
        _importar(
            cliente,
            "dos.csv",
            DOS_AMBIGUAS,
            separadorDecimal="coma",
            separadoresDecimales=_separadores(Bonificado="punto"),
        )
    )
    assert [c["separadorDecimal"] for c in vista["columnas"]] == [None, "coma", "coma", "punto"]
    assert (vista["separadorDecimal"], vista["filas"][0]) == (None, [1, 74.5, 1.55, 2125])
    comun = _vista(_importar(cliente, "dos.csv", DOS_AMBIGUAS, separadorDecimal="coma"))
    assert comun["separadorDecimal"] == "coma"


@pytest.mark.parametrize(
    ("separadores", "ubicacion", "tipo", "columna"),
    [
        ("coma", ["body", "separadoresDecimales"], "separadores_no_json", None),
        ('["coma"]', ["body", "separadoresDecimales"], "dict_type", None),
        ('{"Ponderado": "auto"}', ["body", "separadoresDecimales", "Ponderado"], "literal_error", "Ponderado"),
        ('{"Nota final": "coma"}', ["body", "separadoresDecimales", "Nota final"], "columna_inexistente", "Nota final"),
    ],
    ids=["no_es_json", "no_es_un_objeto", "valor_no_admitido", "columna_inexistente"],
)  # fmt: skip
def test_unos_separadores_por_columna_mal_escritos_se_rechazan_en_su_campo(
    cliente: TestClient,
    separadores: str,
    ubicacion: list[str],
    tipo: str,
    columna: str | None,
) -> None:
    """RF-IUS-07, como en «escalas»: la causa, la ubicación dentro del campo y qué corregir."""
    detalles = _detalles(
        _importar(cliente, "dos.csv", DOS_AMBIGUAS, separadoresDecimales=separadores)
    )
    assert [(d["ubicacion"], d["tipo"], d["columna"]) for d in detalles] == [
        (ubicacion, tipo, columna)
    ]
    assert detalles[0]["mensaje"] != text("validacion", "por_defecto")


def test_el_separador_de_cada_columna_se_documenta_en_el_contrato(cliente: TestClient) -> None:
    esquemas = cliente.get("/api/v1/openapi.json").json()["components"]["schemas"]
    formulario = esquemas["ImportForm"]["properties"]
    assert "coma" in formulario["separadoresDecimales"]["description"]
    assert "separadorDecimal" in esquemas["PreviewColumn"]["properties"]


# ─────────────────────────────── escalas declaradas (CU-02, 7a) ───────────────────────────────

B8_CSV = ("Satisfacción\r\n" + "".join(f"{valor or ''}\r\n" for valor in B8_SATISFACCION)).encode()
"""El Anexo B.8: el caso 5 está vacío, una fila en blanco entre filas con datos."""


def _escalas(*declaradas: Json) -> str:
    return json.dumps(list(declaradas), ensure_ascii=False)


def test_sin_escalas_declaradas_cada_columna_se_importa_con_la_inferida(
    cliente: TestClient,
) -> None:
    vista = _vista(_importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv")))
    assert [(c["escalaInferida"], c["escala"], c["categorias"]) for c in vista["columnas"]] == [
        ("metrica", "metrica", None),
        ("nominal", "nominal", None),
    ]


def test_la_vista_previa_se_regenera_con_la_escala_que_declara_el_usuario(
    cliente: TestClient,
) -> None:
    """CU-02, 7a: el usuario corrige la escala de una variable y la vista previa se regenera."""
    orden = list(B8_SATISFACCION_ORDER)
    declarada = {"nombre": "Satisfacción", "escala": "ordinal", "categorias": orden}
    vista = _vista(_importar(cliente, "satisfaccion.csv", B8_CSV, escalas=_escalas(declarada)))
    (columna,) = vista["columnas"]
    assert (columna["escalaInferida"], columna["escala"], columna["categorias"]) == (
        "nominal",
        "ordinal",
        orden,
    )
    assert (columna["nOmitido"], columna["nNoInterpretable"]) == (1, 0)


def test_los_valores_que_no_encajan_en_la_escala_declarada_se_cuentan(cliente: TestClient) -> None:
    """RF-IMP-09: se cuentan como no interpretables, sin descartar el archivo."""
    declarada = {"nombre": "Facultad", "escala": "metrica"}
    vista = _vista(
        _importar(
            cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), escalas=_escalas(declarada)
        )
    )
    facultad = vista["columnas"][1]
    assert (facultad["escala"], facultad["nNoInterpretable"]) == ("metrica", 24)


def test_una_escala_de_una_columna_que_no_esta_en_el_archivo_se_rechaza_en_su_campo(
    cliente: TestClient,
) -> None:
    respuesta = _importar(
        cliente,
        "anexo_b1.csv",
        _archivo("anexo_b1_utf8_coma.csv"),
        escalas=_escalas(
            {"nombre": "Facultad", "escala": "nominal"}, {"nombre": "Nota", "escala": "metrica"}
        ),
    )
    (detalle,) = _detalles(respuesta)
    assert (detalle["ubicacion"], detalle["columna"], detalle["tipo"]) == (
        ["body", "escalas", 1, "nombre"],
        "Nota",
        "columna_inexistente",
    )
    assert detalle["mensaje"] == text("validacion", "columna_inexistente")


@pytest.mark.parametrize(
    ("escalas", "ubicacion", "tipo"),
    [
        ("ordinal", ["body", "escalas"], "escalas_no_json"),
        ('{"nombre": "Facultad", "escala": "nominal"}', ["body", "escalas"], "list_type"),
        (
            '[{"nombre": "Facultad", "escala": "ordinal"}]',
            ["body", "escalas", 0, "categorias"],
            "categorias_requeridas",
        ),
        (
            '[{"nombre": "Facultad", "escala": "nominal", "categorias": ["A", "B"]}]',
            ["body", "escalas", 0, "categorias"],
            "categorias_sin_escala_ordinal",
        ),
        ('[{"nombre": "Facultad", "escala": "razon"}]', ["body", "escalas", 0, "escala"], "enum"),
        ('[{"escala": "nominal"}]', ["body", "escalas", 0, "nombre"], "missing"),
        (
            '[{"nombre": "Facultad", "escala": "nominal"}, {"nombre": "Facultad", "escala": "metrica"}]',
            ["body", "escalas", 1, "nombre"],
            "valor_repetido",
        ),
    ],
)
def test_unas_escalas_mal_escritas_se_rechazan_en_su_campo_con_su_motivo(
    cliente: TestClient, escalas: str, ubicacion: list[str | int], tipo: str
) -> None:
    """RF-IUS-07: la causa, la ubicación exacta y qué corregir; nunca el mensaje por defecto."""
    respuesta = _importar(
        cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), escalas=escalas
    )
    detalles = _detalles(respuesta)
    assert [(d["ubicacion"], d["tipo"]) for d in detalles] == [(ubicacion, tipo)]
    assert detalles[0]["mensaje"] != text("validacion", "por_defecto")


def test_un_archivo_enviado_como_texto_se_rechaza_en_su_campo_con_su_motivo(
    cliente: TestClient,
) -> None:
    """RF-IUS-07. La revisión E-28 lo encontró respondiendo «El valor no es válido»."""
    respuesta = cliente.post("/api/v1/datasets/import", data={"archivo": "anexo_b1.csv"})
    (detalle,) = _detalles(respuesta)
    assert (detalle["ubicacion"], detalle["tipo"], detalle["mensaje"]) == (
        ["body", "archivo"],
        "archivo_no_adjunto",
        text("validacion", "archivo_no_adjunto"),
    )


def test_el_campo_de_escalas_se_documenta_en_el_contrato(cliente: TestClient) -> None:
    especificacion = cliente.get("/api/v1/openapi.json").json()
    formulario = especificacion["components"]["schemas"]["ImportForm"]["properties"]
    assert "escalas" in formulario
    assert "categorias" in formulario["escalas"]["description"]


# ─────────────────────────────── celdas ───────────────────────────────


def test_las_celdas_vacias_son_ausentes_nunca_cero(cliente: TestClient) -> None:
    """RF-DAT-06, con el Anexo B.8: el caso 5 de Satisfacción está vacío."""
    satisfaccion = [
        "Alta",
        "Media",
        "Muy alta",
        "Baja",
        "",
        "Alta",
        "Muy baja",
        "Media",
        "Alta",
        "Baja",
        "Muy alta",
        "Media",
        "Alta",
    ]
    contenido = ("Satisfacción\n" + "\n".join(satisfaccion) + "\n").encode()
    vista = _vista(_importar(cliente, "anexo_b8.csv", contenido))
    assert vista["filas"][4] == [None]
    assert vista["columnas"] == [
        {
            "nombre": "Satisfacción",
            "escalaInferida": "nominal",
            "escala": "nominal",
            "categorias": None,
            "identificador": False,
            "nOmitido": 1,
            "nNoInterpretable": 0,
            "separadorDecimal": None,
        }
    ]


def test_un_byte_ilegible_cuenta_como_valor_no_interpretable_sin_descartar_el_archivo(
    cliente: TestClient,
) -> None:
    """RF-IMP-09: el caso 9 lleva «Diseño» con su eñe en Windows-1252 dentro de un UTF-8."""
    contenido = _archivo("anexo_b1_utf8_coma.csv").replace("32,Diseño".encode(), b"32,Dise\xf1o")
    vista = _vista(_importar(cliente, "anexo_b1.csv", contenido))
    assert vista["codificacion"] == "utf-8"
    assert vista["columnas"][1]["nNoInterpretable"] == 1
    assert vista["filas"][8] == [32, None]
    assert vista["filas"][0] == [62, "Administración"]


def test_un_texto_en_una_columna_numerica_la_hace_categorica(cliente: TestClient) -> None:
    """RF-TIP-02 al pie de la letra: la columna es métrica solo si todos sus valores son números."""
    contenido = _archivo("anexo_b1_utf8_coma.csv").replace(b"\n32,", b"\nN/A,")
    puntaje = _vista(_importar(cliente, "anexo_b1.csv", contenido))["columnas"][0]
    assert (puntaje["escalaInferida"], puntaje["identificador"]) == ("nominal", True)


def test_mas_de_15_textos_distintos_se_marcan_como_identificador(cliente: TestClient) -> None:
    filas = "\n".join(f"Estudiante {i:02d},{p}" for i, p in enumerate(PUNTAJE, 1))
    vista = _vista(_importar(cliente, "estudiantes.csv", f"Estudiante,Puntaje\n{filas}\n".encode()))
    assert [(c["nombre"], c["escalaInferida"], c["identificador"]) for c in vista["columnas"]] == [
        ("Estudiante", "nominal", True),
        ("Puntaje", "metrica", False),
    ]


# ─────────────────────────────── archivos dañados y rechazos ───────────────────────────────


def test_un_csv_danado_se_rechaza_indicando_la_fila_donde_falla_la_lectura(
    cliente: TestClient,
) -> None:
    """CU-02, E2: la comilla del caso 5 no se cierra nunca."""
    respuesta = _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_danado_comillas.csv"))
    (detalle,) = _detalles(respuesta)
    assert respuesta.json()["codigo"] == "importacion"
    assert (detalle["ubicacion"], detalle["fila"], detalle["tipo"]) == (
        ["body", "archivo"],
        5,
        "archivo_danado",
    )
    assert "5" in detalle["mensaje"]


def test_un_xlsx_danado_se_rechaza(cliente: TestClient) -> None:
    (detalle,) = _detalles(_importar(cliente, "anexo_b1.xlsx", _archivo("anexo_b1_danado.xlsx")))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "archivo"], "archivo_danado")


def test_un_formato_no_admitido_se_rechaza_con_415(cliente: TestClient) -> None:
    respuesta = _importar(cliente, "anexo_b1.txt", _archivo("anexo_b1_utf8_coma.csv"))
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (415, "formato_no_admitido")
    # RF-IUS-07 y RF-API-03: la causa, qué hacer, con las extensiones que se admiten, y dónde.
    mensaje = text("errores", "formato_no_admitido")
    assert all(extension in mensaje for extension in (".csv", ".tsv", ".xlsx"))
    assert respuesta.json()["mensaje"] == mensaje
    assert respuesta.json()["detalles"] == [
        {
            "ubicacion": ["body", "archivo"],
            "fila": None,
            "columna": None,
            "tipo": "formato_no_admitido",
            "mensaje": mensaje,
        }
    ]


def test_un_archivo_sin_datos_no_crea_ningun_conjunto(cliente: TestClient) -> None:
    """CU-02, E3."""
    (detalle,) = _detalles(_importar(cliente, "vacio.csv", b"Puntaje,Facultad\n,\n\n"))
    assert detalle["tipo"] == "sin_datos"


# ─────────────────────────────── límites ───────────────────────────────


def test_mas_filas_que_el_limite_se_rechazan_indicando_el_limite_y_las_filas() -> None:
    """RF-IMP-08, con el límite configurado a 10 filas."""
    with _cliente(CE_MAX_FILAS=10) as cliente:
        (detalle,) = _detalles(
            _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"))
        )
    assert detalle["tipo"] == "demasiadas_filas"
    assert "24" in detalle["mensaje"] and "10" in detalle["mensaje"]


def test_mas_columnas_que_el_limite_se_rechazan() -> None:
    with _cliente(CE_MAX_COLUMNAS=1) as cliente:
        (detalle,) = _detalles(
            _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"))
        )
    assert detalle["tipo"] == "demasiadas_columnas"


def _csv_de(tamano: int) -> bytes:
    """Un CSV de al menos ``tamano`` bytes, con menos filas que el límite por defecto."""
    linea = "62,Ciencia y Tecnología: Escuela de Ingeniería de Sistemas y Telemática\n".encode()
    return b"Puntaje,Facultad\n" + linea * (tamano // len(linea) + 1)


def test_un_archivo_mayor_que_el_limite_se_rechaza_sin_llegar_a_procesarse(
    creados: list[str],
) -> None:
    """RF-IMP-08 y RNF-REN-04: el tamaño declarado basta para rechazarlo, antes de leerlo."""
    with _cliente(CE_MAX_MB_ARCHIVO=1) as cliente:
        respuesta = _importar(cliente, "grande.csv", _csv_de(int(1.5 * MIB)))
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (413, "archivo_demasiado_grande")
    assert "1.5" in respuesta.json()["mensaje"] and "1 MB" in respuesta.json()["mensaje"]
    assert "x-request-id" in respuesta.headers
    assert not [ruta for ruta in creados if "ce-uda-importacion-" in ruta]


def test_un_archivo_que_apenas_supera_el_limite_se_rechaza_con_su_tamano_exacto() -> None:
    with _cliente(CE_MAX_MB_ARCHIVO=1) as cliente:
        respuesta = _importar(cliente, "grande.csv", _csv_de(MIB + 10 * 1024))
    assert respuesta.status_code == 413
    assert "1.01 MB" in respuesta.json()["mensaje"]


def _subida_por_trozos(ruta: str, trozos: int, max_mb: int) -> tuple[int, int, list[Message]]:
    """Sube sin ``Content-Length`` a través del middleware, en trozos de 64 KB.

    Devuelve cuántos trozos se han leído del cliente, cuántos bytes ha recibido la
    aplicación y los mensajes de respuesta enviados.
    """
    trozo = bytes(64 * 1024)
    leidos = 0
    entregados = 0
    enviados: list[Message] = []

    async def receive() -> Message:
        nonlocal leidos
        leidos += 1
        return {"type": "http.request", "body": trozo, "more_body": leidos < trozos}

    async def send(mensaje: Message) -> None:
        enviados.append(mensaje)

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        """Lee el cuerpo hasta el final o hasta la desconexión, y responde como FastAPI."""
        nonlocal entregados
        while True:
            mensaje = await receive()
            if mensaje["type"] == "http.disconnect":
                estado = 400  # «There was an error parsing the body»
                break
            entregados += len(mensaje["body"])
            if not mensaje["more_body"]:
                estado = 200
                break
        await send({"type": "http.response.start", "status": estado, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    middleware = UploadSizeLimitMiddleware(
        aplicacion, path="/api/v1/datasets/import", max_mb=max_mb
    )
    scope = {"type": "http", "method": "POST", "path": ruta, "headers": []}
    asyncio.run(middleware(scope, receive, send))
    return leidos, entregados, enviados


def test_una_subida_sin_tamano_declarado_se_corta_al_pasar_el_limite() -> None:
    """Sin ``Content-Length``, el cuerpo deja de leerse en cuanto supera el límite.

    El límite del cuerpo es el del archivo más el margen del formulario; los 40 trozos
    ocuparían 2.5 MB, pero del cliente no se lee ni uno más del que lo supera.
    """
    maximo = MIB + UPLOAD_FORM_ALLOWANCE
    leidos, entregados, enviados = _subida_por_trozos(
        "/api/v1/datasets/import", trozos=40, max_mb=1
    )
    assert leidos == maximo // (64 * 1024) + 1
    assert entregados <= maximo
    inicio, cuerpo = enviados
    assert inicio["status"] == 413
    error = json.loads(cuerpo["body"])
    assert error["codigo"] == "archivo_demasiado_grande"
    assert "1 MB" in error["mensaje"]


def test_el_limite_de_subida_solo_se_aplica_a_la_importacion() -> None:
    leidos, entregados, enviados = _subida_por_trozos("/api/v1/datasets", trozos=40, max_mb=1)
    assert (leidos, entregados, enviados[0]["status"]) == (40, 40 * 64 * 1024, 200)


def test_si_la_aplicacion_no_responde_tras_cortar_la_subida_responde_el_middleware() -> None:
    """Y la aplicación sigue viendo una desconexión por mucho que vuelva a leer."""
    enviados: list[Message] = []
    despues: list[str] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": bytes(64 * 1024), "more_body": True}

    async def send(mensaje: Message) -> None:
        enviados.append(mensaje)

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        while (await receive())["type"] != "http.disconnect":
            pass
        despues.append((await receive())["type"])

    middleware = UploadSizeLimitMiddleware(aplicacion, path="/api/v1/datasets/import", max_mb=1)
    scope = {"type": "http", "method": "POST", "path": "/api/v1/datasets/import", "headers": []}
    asyncio.run(middleware(scope, receive, send))
    assert despues == ["http.disconnect"]
    assert [(m["type"], m.get("status")) for m in enviados] == [
        ("http.response.start", 413),
        ("http.response.body", None),
    ]


# ─────────────────── la negativa del proxy (Tabla 24, RNF-REN-04) ───────────────────

NEGATIVA_DEL_PROXY = "/interno/subida-demasiado-grande"
"""Donde el proxy pide el mensaje de una subida que ha rechazado (nginx/plantillas)."""


def test_la_negativa_del_proxy_indica_el_limite_y_el_tamano_recibido() -> None:
    """El límite de la subida está en el proxy (Tabla 24), que no sabe escribir el mensaje de
    RNF-REN-04. Se lo pide a la aplicación sin el cuerpo, con el tamaño que declaraba la
    petición, y la respuesta es la misma que daría ella con ese tamaño."""
    with _cliente() as cliente:
        respuesta = cliente.get(
            NEGATIVA_DEL_PROXY, headers={"X-Original-Content-Length": str(12 * MIB + MIB // 2)}
        )
    assert respuesta.status_code == 413
    assert respuesta.json() == {
        "codigo": "archivo_demasiado_grande",
        "mensaje": "El envío ocupa 12.50 MB y el archivo no puede superar 10 MB.",
        "detalles": [],
    }
    assert "x-request-id" in respuesta.headers


def test_la_negativa_del_proxy_usa_el_limite_configurado() -> None:
    """RNF-REN-03: el mismo CE_MAX_MB_ARCHIVO que el proxy."""
    with _cliente(CE_MAX_MB_ARCHIVO=3) as cliente:
        respuesta = cliente.get(
            NEGATIVA_DEL_PROXY, headers={"X-Original-Content-Length": str(4 * MIB)}
        )
    assert (
        respuesta.json()["mensaje"] == "El envío ocupa 4.00 MB y el archivo no puede superar 3 MB."
    )


@pytest.mark.parametrize("declarado", [None, "", "12abc", "-5", "9" * 40])
def test_sin_un_tamano_declarado_la_negativa_del_proxy_indica_el_limite(
    declarado: str | None,
) -> None:
    """Una petición sin Content-Length, o una que no llega a través del proxy."""
    cabeceras = {} if declarado is None else {"X-Original-Content-Length": declarado}
    with _cliente() as cliente:
        respuesta = cliente.get(NEGATIVA_DEL_PROXY, headers=cabeceras)
    assert (respuesta.status_code, respuesta.json()["codigo"]) == (413, "archivo_demasiado_grande")
    assert respuesta.json()["mensaje"] == (
        "El envío supera el máximo de 10 MB que puede ocupar el archivo."
    )


NEGATIVA_GENERAL_DEL_PROXY = "/interno/envio-demasiado-grande"
"""Donde el proxy pide el mensaje de cualquier otro envío que no cabe."""


def test_la_negativa_general_indica_limite_tamano_y_como_cargar_un_conjunto_grande() -> None:
    """Medido: un conjunto de 100 000 × 50 decimales en JSON (24 MB) recibía la página de Nginx.
    No es un archivo: el mensaje habla del envío. Y dice cómo se carga un conjunto de ese tamaño,
    que por JSON no cabe: importándolo como archivo (decisión 2 tras la revisión E-28, RNF-REN-02)."""
    with _cliente() as cliente:
        respuesta = cliente.get(
            NEGATIVA_GENERAL_DEL_PROXY,
            headers={"X-Original-Content-Length": str(24 * MIB + MIB // 4)},
        )
    assert respuesta.status_code == 413
    assert respuesta.json() == {
        "codigo": "envio_demasiado_grande",
        "mensaje": (
            "El envío ocupa 24.25 MB y no puede superar 10 MB. Para cargar un conjunto de datos "
            "grande, impórtelo como archivo CSV, TSV o XLSX, que ocupa menos que en JSON."
        ),
        "detalles": [],
    }


def test_sin_tamano_la_negativa_general_indica_el_limite_y_como_cargar_un_conjunto_grande() -> None:
    with _cliente(CE_MAX_MB_ARCHIVO=3) as cliente:
        respuesta = cliente.get(NEGATIVA_GENERAL_DEL_PROXY)
    assert (respuesta.status_code, respuesta.json()["mensaje"]) == (
        413,
        "El envío supera el máximo de 3 MB. Para cargar un conjunto de datos grande, impórtelo "
        "como archivo CSV, TSV o XLSX, que ocupa menos que en JSON.",
    )


def test_la_negativa_del_proxy_no_es_parte_de_la_interfaz_de_programacion() -> None:
    """La Tabla 14 no la contiene: no aparece en la especificación OpenAPI."""
    with _cliente() as cliente:
        rutas = cliente.get("/api/v1/openapi.json").json()["paths"]
    assert not [ruta for ruta in rutas if ruta.startswith("/interno")]


# ─────────────────── la memoria de la importación (RNF-REN-04, medida de rendimiento) ───────────────────


def _cliente_con(presupuesto: MemoryBudget) -> TestClient:
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
        memory_budget=presupuesto,
    )
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def test_una_importacion_sin_memoria_libre_recibe_servidor_ocupado() -> None:
    """Medido con 20 importaciones de 10 MB a la vez: la aplicación se quedaba sin memoria y el
    núcleo la mataba. Ahora la que no consigue memoria a tiempo recibe una negativa explicada."""
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=0.05)
    presupuesto.borrow(presupuesto.total)  # lo ocupan otras peticiones
    with _cliente_con(presupuesto) as cliente:
        respuesta = _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"))
    assert respuesta.status_code == 503
    assert respuesta.json() == {
        "codigo": "servidor_ocupado",
        "mensaje": (
            "El servidor está atendiendo ahora otras operaciones con muchos datos y no ha podido "
            "empezar la suya. Vuelva a intentarlo en unos segundos."
        ),
        "detalles": [],
    }
    assert respuesta.headers["retry-after"] == "30"


def test_la_memoria_de_una_importacion_se_devuelve_al_responder() -> None:
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=1)
    with _cliente_con(presupuesto) as cliente:
        _vista(_importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv")))
    assert presupuesto.available == presupuesto.total


@pytest.mark.parametrize(("confirmar", "factor"), [(False, 17), (True, 35)])
def test_la_importacion_reserva_segun_el_tamano_del_archivo(
    monkeypatch: pytest.MonkeyPatch, confirmar: bool, factor: int
) -> None:
    """Calibrado con el despliegue: leer un archivo de 10 MB ocupa unos 164 MB, y confirmarlo,
    que además tipifica y guarda todas sus columnas, unos 324 MB (343 MB con 100 000 × 50)."""
    reservas: list[int] = []

    async def espia(cantidad: int) -> None:
        reservas.append(cantidad)

    monkeypatch.setattr(datasets_api, "reserve_memory", espia)
    contenido = _archivo("anexo_b1_utf8_coma.csv")
    campos = {"confirmar": "true"} if confirmar else {}
    with _cliente() as cliente:
        _importar(cliente, "anexo_b1.csv", contenido, **campos)
    assert reservas == [factor * len(contenido)]


def _en_el_bucle_de_eventos() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def test_confirmar_una_importacion_tipifica_fuera_del_bucle_de_eventos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-REN-06: tipificar lo importado son cientos de milisegundos de CPU con un archivo de
    10 MB. En el bucle de eventos, ninguna otra petición recibiría respuesta mientras tanto."""
    en_el_bucle: list[bool] = []
    original = typed_from_import

    def espia(resultado: Any) -> Any:
        en_el_bucle.append(_en_el_bucle_de_eventos())
        return original(resultado)

    monkeypatch.setattr(datasets_api, "typed_from_import", espia)
    with _cliente() as cliente:
        _importar(cliente, "anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), confirmar="true")
    assert en_el_bucle == [False]


def test_un_envio_grande_no_se_lee_sin_memoria_para_el() -> None:
    """Un conjunto de 100 000 × 50 en JSON ocupa en memoria unas 45 veces lo que pesa: se espera
    memoria antes de leerlo, no después."""
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=0.05)
    presupuesto.borrow(presupuesto.total)
    leido: list[bool] = []
    enviados: list[Message] = []

    async def receive() -> Message:
        leido.append(True)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(mensaje: Message) -> None:
        enviados.append(mensaje)

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("la petición no debía llegar a la aplicación")

    middleware = MemoryAdmissionMiddleware(
        aplicacion, budget=presupuesto, skip_paths=("/api/v1/datasets/import",)
    )
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/datasets",
        "headers": [(b"content-length", str(2 * MIB).encode())],
    }
    asyncio.run(middleware(scope, receive, send))
    assert leido == []
    inicio, cuerpo = enviados
    assert inicio["status"] == 503
    assert (b"retry-after", b"30") in inicio["headers"]
    assert json.loads(cuerpo["body"])["codigo"] == "servidor_ocupado"


@pytest.mark.parametrize(
    ("metodo", "ruta", "tamano"),
    [
        ("POST", "/api/v1/datasets", 512 * 1024),  # pequeño
        ("GET", "/api/v1/datasets/abc", 2 * MIB),  # sin cuerpo que leer
        ("POST", "/api/v1/datasets/import", 2 * MIB),  # la importación reserva por su cuenta
    ],
)
def test_lo_que_no_es_un_envio_grande_pasa_sin_reservar(
    metodo: str, ruta: str, tamano: int
) -> None:
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=0.05)
    presupuesto.borrow(presupuesto.total)
    llegadas: list[str] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(mensaje: Message) -> None:
        return None

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        llegadas.append(scope["path"])

    middleware = MemoryAdmissionMiddleware(
        aplicacion, budget=presupuesto, skip_paths=("/api/v1/datasets/import",)
    )
    scope = {
        "type": "http",
        "method": metodo,
        "path": ruta,
        "headers": [(b"content-length", str(tamano).encode())],
    }
    asyncio.run(middleware(scope, receive, send))
    assert llegadas == [ruta]


def test_las_rutas_de_la_pantalla_esperan_memoria_sin_limite() -> None:
    """Las de la interfaz de programación reciben la negativa a los ``wait_seconds``; las de la
    pantalla esperan su turno: sus fragmentos no saben enseñar un 503 en JSON, y quien está
    delante prefiere esperar."""
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=0.02)
    presupuesto.borrow(presupuesto.total)
    llegadas: list[str] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(mensaje: Message) -> None:
        return None

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        await reserve_memory(10 * MIB)
        llegadas.append(scope["path"])

    async def probar() -> None:
        middleware = MemoryAdmissionMiddleware(aplicacion, budget=presupuesto, skip_paths=())
        scope = {"type": "http", "method": "POST", "path": "/fragmentos/tarjetas", "headers": []}
        espera = asyncio.ensure_future(middleware(scope, receive, send))
        await asyncio.sleep(0.1)
        assert not espera.done(), "la ruta de la pantalla ha dejado de esperar"
        presupuesto.give_back(presupuesto.total)
        await espera

    asyncio.run(probar())
    assert llegadas == ["/fragmentos/tarjetas"]


def test_lo_que_reserva_una_peticion_dentro_se_devuelve_al_terminar() -> None:
    presupuesto = MemoryBudget(64 * MIB, wait_seconds=1)
    durante: list[int] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(mensaje: Message) -> None:
        return None

    async def aplicacion(scope: Scope, receive: Receive, send: Send) -> None:
        await reserve_memory(10 * MIB)
        durante.append(presupuesto.available)

    middleware = MemoryAdmissionMiddleware(aplicacion, budget=presupuesto, skip_paths=())
    scope = {"type": "http", "method": "POST", "path": "/fragmentos/tarjetas", "headers": []}
    asyncio.run(middleware(scope, receive, send))
    assert durante == [54 * MIB]
    assert presupuesto.available == presupuesto.total


# ─────────────────────────────── temporales ───────────────────────────────


@pytest.fixture
def temporales(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Directorio temporal del sistema durante la prueba, para ver qué queda en él."""
    directorio = tmp_path / "temporales"
    directorio.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directorio))
    return directorio


def test_ningun_archivo_temporal_sobrevive_a_la_peticion(
    temporales: Path, creados: list[str]
) -> None:
    """RNF-SEG-03: ni el directorio de la importación ni la copia de la subida, vaya bien o mal.

    El archivo grande supera el megabyte a partir del cual Starlette guarda la subida en
    disco, así que también se comprueba esa copia. Los tres libros fallan con openpyxl a
    medio leer: al abrir el libro, al recorrer sus filas y en una fila que se rechaza
    mientras la hoja sigue abierta. En Windows, un archivo abierto no se puede borrar.
    """
    with _cliente() as cliente:
        casos = [
            ("anexo_b1.csv", _archivo("anexo_b1_utf8_coma.csv"), 200),
            ("anexo_b1.csv", _archivo("anexo_b1_danado_comillas.csv"), 422),
            ("anexo_b1.xlsx", _archivo("anexo_b1_danado.xlsx"), 422),
            ("rota_al_abrir.xlsx", _libro({"Hoja": _hoja_rota(1, dimension=False)}), 422),
            ("rota_al_recorrer.xlsx", _libro({"Hoja": _hoja_rota(10)}), 422),
            ("fila_de_mas.xlsx", _libro({"Hoja": _hoja([["Puntaje"], [62, "sobra"], [71]])}), 422),
            ("grande.csv", _csv_de(2 * MIB), 200),
        ]
        for nombre, contenido, estado in casos:
            respuesta = _importar(cliente, nombre, contenido)
            assert respuesta.status_code == estado, (nombre, respuesta.text)
            assert list(temporales.iterdir()) == [], nombre
    importaciones = [ruta for ruta in creados if Path(ruta).name.startswith("ce-uda-importacion-")]
    assert len(importaciones) == len(casos)
    assert not any(Path(ruta).exists() for ruta in importaciones)


# ─────────────────────────────── XLSX ───────────────────────────────


@dataclass(frozen=True)
class Formula:
    expresion: str
    guardado: object | None


@dataclass(frozen=True)
class Error:
    codigo: str


def _celda(referencia: str, valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, Formula):
        if valor.guardado is None:
            return f'<c r="{referencia}"><f>{valor.expresion}</f></c>'
        tipo = ' t="str"' if isinstance(valor.guardado, str) else ""
        return f'<c r="{referencia}"{tipo}><f>{valor.expresion}</f><v>{valor.guardado}</v></c>'
    if isinstance(valor, Error):
        return f'<c r="{referencia}" t="e"><v>{valor.codigo}</v></c>'
    if isinstance(valor, bool):
        return f'<c r="{referencia}" t="b"><v>{int(valor)}</v></c>'
    if isinstance(valor, int | float):
        return f'<c r="{referencia}"><v>{valor}</v></c>'
    return f'<c r="{referencia}" t="inlineStr"><is><t>{valor}</t></is></c>'


def _hoja(
    filas: Sequence[Sequence[object]], prologo: str = "", dimension: bool | str = True
) -> str:
    """El XML de una hoja. Con ``dimension``, declara su rango al principio, como Excel.

    ``dimension`` puede ser también un rango escrito a mano, aunque no sea el real.
    """
    xml_filas = "".join(
        f'<row r="{i}">'
        + "".join(_celda(f"{chr(65 + j)}{i}", v) for j, v in enumerate(fila))
        + "</row>"
        for i, fila in enumerate(filas, 1)
    )
    if dimension is True:
        dimension = f"A1:{chr(64 + max(len(fila) for fila in filas))}{len(filas)}"
    rango = f'<dimension ref="{dimension}"/>' if dimension else ""
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>{prologo}'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{rango}<sheetData>{xml_filas}</sheetData></worksheet>"
    )


def _hoja_rota(filas_correctas: int, *, dimension: bool = True) -> str:
    """Una hoja cuyo XML se rompe tras ``filas_correctas`` filas de datos bien formadas.

    Con el rango declarado, openpyxl descubre el error al recorrer las filas; sin él, al
    abrir el libro, porque entonces analiza la hoja entera para saber su tamaño.
    """
    datos: list[list[object]] = [[62] for _ in range(filas_correctas)]
    filas: list[list[object]] = [["Puntaje"], *datos, ["ROTO"]]
    return _hoja(filas, dimension=dimension).replace("<t>ROTO</t>", "<t>ROTO")


def _libro(hojas: dict[str, str], extra: dict[str, bytes] | None = None) -> bytes:
    """Un XLSX mínimo, con las hojas dadas en XML."""
    relaciones = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    tipos = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(hojas) + 1)
    )
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as libro:
        libro.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            f"{tipos}</Types>",
        )
        libro.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{relaciones}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        libro.writestr(
            "xl/workbook.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{relaciones}"><sheets>'
            + "".join(
                f'<sheet name="{nombre}" sheetId="{i}" r:id="rId{i}"/>'
                for i, nombre in enumerate(hojas, 1)
            )
            + "</sheets></workbook>",
        )
        libro.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="{relaciones}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(hojas) + 1)
            )
            + "</Relationships>",
        )
        for i, xml in enumerate(hojas.values(), 1):
            libro.writestr(f"xl/worksheets/sheet{i}.xml", xml)
        for nombre, contenido in (extra or {}).items():
            libro.writestr(nombre, contenido)
    return salida.getvalue()


def test_de_un_xlsx_solo_se_leen_los_valores_guardados_sin_ejecutar_formulas(
    cliente: TestClient,
) -> None:
    """RF-IMP-10: una fórmula aporta el valor que guardó la hoja de cálculo, nunca se evalúa.

    La de «Consulta» llamaría a un servicio externo si se ejecutara; la de «Pendiente» no
    tiene valor guardado, así que es una celda vacía. Un error de la hoja no es un valor
    (RF-IMP-09) y un valor lógico es una categoría.
    """
    filas: list[list[object]] = [
        ["Puntaje", "Facultad", "Doble", "Consulta", "Cociente", "Aprobado", "Pendiente"],
        [
            62,
            "Administración",
            Formula("A2*2", 124),
            Formula('WEBSERVICE("http://ejemplo.invalid")', "sin conexión"),
            Error("#DIV/0!"),
            True,
            Formula("A2+1", None),
        ],
        [
            71,
            "Filosofía",
            Formula("A3*2", 142),
            Formula('WEBSERVICE("http://ejemplo.invalid")', "sin conexión"),
            35.5,
            False,
            72,
        ],
        [
            68,
            "Ciencia y Tecnología",
            Formula("A4*2", 136),
            Formula('WEBSERVICE("http://ejemplo.invalid")', "sin conexión"),
            34,
            True,
            69,
        ],
    ]
    vista = _vista(_importar(cliente, "anexo_b1.xlsx", _libro({"Anexo B.1": _hoja(filas)})))
    assert (vista["formato"], vista["codificacion"], vista["delimitador"]) == ("xlsx", None, None)
    assert (vista["hojas"], vista["hoja"], vista["nFilas"]) == (["Anexo B.1"], "Anexo B.1", 3)
    assert vista["filas"] == [
        [62, "Administración", 124, "sin conexión", None, "VERDADERO", None],
        [71, "Filosofía", 142, "sin conexión", 35.5, "FALSO", 72],
        [68, "Ciencia y Tecnología", 136, "sin conexión", 34, "VERDADERO", 69],
    ]
    por_nombre = {c["nombre"]: c for c in vista["columnas"]}
    assert por_nombre["Doble"]["escalaInferida"] == "metrica"
    assert (
        por_nombre["Cociente"]["escalaInferida"],
        por_nombre["Cociente"]["nNoInterpretable"],
    ) == ("metrica", 1)
    assert (por_nombre["Pendiente"]["nOmitido"], por_nombre["Aprobado"]["escalaInferida"]) == (
        1,
        "nominal",
    )


def test_un_libro_con_varias_hojas_pide_elegir_una(cliente: TestClient) -> None:
    """RF-IMP-06 y CU-02, 3a."""
    hojas = {
        "Anexo B.1": _hoja([["Puntaje"], *[[p] for p in PUNTAJE]]),
        "Notas": _hoja([["Facultad"], *[[f] for f in FACULTAD]]),
    }
    libro = _libro(hojas)
    vista = _vista(_importar(cliente, "libro.xlsx", libro))
    assert (vista["hojas"], vista["hoja"], vista["columnas"], vista["filas"]) == (
        ["Anexo B.1", "Notas"],
        None,
        [],
        [],
    )
    (pendiente,) = vista["confirmacionesPendientes"]
    assert (pendiente["tipo"], pendiente["opciones"]) == ("hoja_sin_elegir", ["Anexo B.1", "Notas"])

    notas = _vista(_importar(cliente, "libro.xlsx", libro, hoja="Notas"))
    assert (notas["hoja"], notas["nFilas"], notas["columnas"][0]["nombre"]) == (
        "Notas",
        24,
        "Facultad",
    )

    (detalle,) = _detalles(_importar(cliente, "libro.xlsx", libro, confirmar="true"))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "hoja"], "hoja_sin_elegir")

    (detalle,) = _detalles(_importar(cliente, "libro.xlsx", libro, hoja="Resumen"))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "hoja"], "hoja_inexistente")


@pytest.mark.parametrize(
    ("dimension", "fila"), [(True, 1), (False, None)], ids=["con_rango_como_excel", "sin_rango"]
)
def test_una_bomba_de_entidades_xml_se_rechaza_sin_expandirse(
    cliente: TestClient, dimension: bool, fila: int | None
) -> None:
    """El «billion laughs»: diez niveles de entidades que multiplican por diez cada uno.

    Con el rango declarado al principio de la hoja, como lo escribe Excel, openpyxl no
    analiza la hoja hasta recorrer sus filas, y el rechazo indica la fila. Sin él, la
    analiza entera al abrir el libro. Son dos caminos distintos hasta el mismo rechazo.
    """
    entidades = '<!ENTITY r0 "risa">' + "".join(
        f'<!ENTITY r{i} "{"".join(f"&r{i - 1};" for _ in range(10))}">' for i in range(1, 10)
    )
    hoja = _hoja(
        [["Texto"], ["&r9;"]], prologo=f"<!DOCTYPE worksheet [{entidades}]>", dimension=dimension
    )
    (detalle,) = _detalles(_importar(cliente, "bomba.xlsx", _libro({"Hoja": hoja})))
    assert (detalle["tipo"], detalle["fila"]) == ("archivo_danado", fila)


def test_una_hoja_que_se_rompe_a_medio_leer_se_rechaza_indicando_la_fila(
    cliente: TestClient,
) -> None:
    """CU-02, E2, en un libro: las 2000 filas anteriores se leen y la 2001 no."""
    (detalle,) = _detalles(_importar(cliente, "rota.xlsx", _libro({"Hoja": _hoja_rota(2000)})))
    assert (detalle["tipo"], detalle["fila"]) == ("archivo_danado", 2001)


def test_un_rango_declarado_erroneo_no_recorta_los_datos(cliente: TestClient) -> None:
    """Hay exportadores que declaran el rango «A1» sea cual sea el tamaño de la hoja.

    openpyxl, en modo de solo lectura, se fía del rango: sin corregirlo, del Anexo B.1 se
    importaría una sola celda.
    """
    filas: list[list[object]] = [["Puntaje", "Facultad"], *PRIMERAS_20]
    vista = _vista(
        _importar(cliente, "anexo_b1.xlsx", _libro({"Hoja": _hoja(filas, dimension="A1")}))
    )
    assert (vista["nFilas"], [c["nombre"] for c in vista["columnas"]]) == (
        20,
        ["Puntaje", "Facultad"],
    )
    assert vista["filas"] == PRIMERAS_20


def test_un_libro_que_se_descomprime_en_exceso_se_rechaza_antes_de_abrirlo() -> None:
    """Una bomba de descompresión: pocos kilobytes que ocuparían 25 MB."""
    libro = _libro({"Hoja": _hoja([["Puntaje"], [62]])}, extra={"xl/relleno.bin": bytes(25 * MIB)})
    assert len(libro) < MIB
    with _cliente(CE_MAX_MB_ARCHIVO=1) as cliente:
        (detalle,) = _detalles(_importar(cliente, "bomba.xlsx", libro))
    assert detalle["tipo"] == "contenido_demasiado_grande"
