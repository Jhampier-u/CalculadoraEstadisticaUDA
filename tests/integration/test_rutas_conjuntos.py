"""Rutas de conjuntos de datos y catálogo sobre MongoDB (E-15, Tabla 14, RF-SES-02, RF-SES-10).

La aplicación arranca contra el MongoDB efímero de ``tests/conftest.py``: prepara las
colecciones y vuelca el catálogo al arrancar. Cada cliente de pruebas es un navegador con
su propia sesión anónima, así que dos clientes son dos personas distintas.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.config import Settings
from app.main import create_app
from app.repositories.collections import CATALOG
from app.resources import text
from app.resources.anexo_b import B8_SATISFACCION, B8_SATISFACCION_ORDER
from app.sessions import SESSION_COOKIE
from core.compatibility import MEASURE_RULES

pytestmark = pytest.mark.integration

ARCHIVOS = Path(__file__).with_name("archivos")

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 5000,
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

PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip
SATISFACCION = ["Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta"]  # fmt: skip
ORDEN = ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]

ANEXO_B1 = {
    "nombre": "Anexo B.1",
    "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
    "filas": [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)],
}
ANEXO_B8 = {
    "nombre": "Anexo B.8",
    "columnas": [{"nombre": "Satisfacción"}],
    "filas": [[s] for s in SATISFACCION],
}

Json = dict[str, Any]


def _ajustes(mongo_uri: str, nombre_base: str, **cambios: object) -> Settings:
    return Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base, **cambios}
    )


@pytest.fixture
def aplicacion(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    """Un navegador contra la aplicación. ``_otra_sesion(aplicacion)`` hace de otra persona."""
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base)),
        raise_server_exceptions=False,
        base_url="https://testserver",
    ) as cliente:
        yield cliente


@contextmanager
def _otra_sesion(cliente: TestClient) -> Iterator[TestClient]:
    """Otra persona: el mismo cliente sin la cookie de sesión, que recupera al salir.

    No sirve un segundo cliente de pruebas: correría en otro bucle de eventos, y el cliente
    asíncrono de MongoDB pertenece al bucle en que arrancó la aplicación.
    """
    guardada = cliente.cookies.get(SESSION_COOKIE)
    cliente.cookies.clear()
    try:
        yield cliente
    finally:
        cliente.cookies.clear()
        if guardada is not None:
            cliente.cookies.set(SESSION_COOKIE, guardada)


def _crear(cliente: TestClient, cuerpo: Json) -> Json:
    respuesta = cliente.post("/api/v1/datasets", json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    conjunto: Json = respuesta.json()
    return conjunto


def _variable(conjunto: Json, nombre: str) -> Json:
    coincidencias: list[Json] = [v for v in conjunto["variables"] if v["nombre"] == nombre]
    (variable,) = coincidencias
    return variable


# ─────────────────────────────── crear y consultar ───────────────────────────────


def test_crear_el_anexo_b1_devuelve_el_conjunto_tipificado_su_ubicacion_y_la_sesion(
    aplicacion: TestClient,
) -> None:
    antes = datetime.now(UTC) - timedelta(seconds=1)
    respuesta = aplicacion.post("/api/v1/datasets", json=ANEXO_B1)
    assert respuesta.status_code == 201, respuesta.text
    conjunto = respuesta.json()
    assert respuesta.headers["location"] == f"/api/v1/datasets/{conjunto['id']}"
    assert SESSION_COOKIE in respuesta.cookies

    assert (conjunto["nombre"], conjunto["origen"], conjunto["nFilas"], conjunto["nColumnas"]) == (
        "Anexo B.1",
        "manual",
        24,
        2,
    )
    assert conjunto["filas"] == ANEXO_B1["filas"]
    assert conjunto["incidencias"] == []
    puntaje, facultad = _variable(conjunto, "Puntaje"), _variable(conjunto, "Facultad")
    assert (
        puntaje["escala"],
        puntaje["escalaInferida"],
        puntaje["nValido"],
        puntaje["nCategorias"],
    ) == ("metrica", True, 24, None)
    assert (facultad["escala"], facultad["nCategorias"], facultad["medidasAdmitidas"]) == (
        "nominal", 5, ["n", "n_omitido", "moda", "tabla_frecuencias"],
    )  # fmt: skip

    creado = datetime.fromisoformat(conjunto["creadoEn"])
    assert antes <= creado <= datetime.now(UTC) + timedelta(seconds=1)
    assert datetime.fromisoformat(conjunto["expiraEn"]) == datetime.fromisoformat(
        conjunto["modificadoEn"]
    ) + timedelta(hours=24)


def test_solo_la_sesion_que_creo_el_conjunto_lo_ve_y_lo_elimina(aplicacion: TestClient) -> None:
    """RF-SES-10: otra sesión recibe 404, como si no existiera."""
    conjunto = _crear(aplicacion, ANEXO_B1)
    ruta = f"/api/v1/datasets/{conjunto['id']}"
    with _otra_sesion(aplicacion) as intruso:
        assert (intruso.get(ruta).status_code, intruso.get(ruta).json()["codigo"]) == (
            404,
            "no_encontrado",
        )
        assert intruso.delete(ruta).status_code == 404
    consultado = aplicacion.get(ruta)
    assert consultado.status_code == 200
    assert consultado.json() == conjunto
    assert aplicacion.delete(ruta).status_code == 204
    assert aplicacion.get(ruta).status_code == 404


def test_un_texto_en_una_columna_metrica_declarada_se_conserva_y_se_senala(
    aplicacion: TestClient,
) -> None:
    """RF-DAT-05 y RF-DAT-07: «74,5» se lee con coma decimal; «N/A» se señala y no se usa."""
    conjunto = _crear(
        aplicacion,
        {
            "nombre": "Notas",
            "columnas": [{"nombre": "Nota", "escala": "metrica"}],
            "filas": [[62], ["74,5"], ["N/A"], [None]],
        },
    )
    assert conjunto["filas"] == [[62], [74.5], ["N/A"], [None]]
    (incidencia,) = conjunto["incidencias"]
    assert (incidencia["fila"], incidencia["columna"], incidencia["tipo"]) == (
        3,
        "Nota",
        "no_numerico",
    )
    nota = _variable(conjunto, "Nota")
    assert (
        nota["escalaInferida"],
        nota["nValido"],
        nota["nOmitido"],
        nota["nNoInterpretable"],
    ) == (False, 2, 1, 1)


def test_los_limites_de_filas_y_columnas_se_aplican_al_crear(
    mongo_uri: str, nombre_base: str
) -> None:
    """RNF-REN-02 y RNF-REN-04: se rechaza indicando el límite y el valor recibido."""
    with TestClient(
        create_app(_ajustes(mongo_uri, nombre_base, CE_MAX_FILAS=10, CE_MAX_COLUMNAS=1)),
        base_url="https://testserver",
    ) as cliente:
        respuesta = cliente.post("/api/v1/datasets", json=ANEXO_B1)
    assert respuesta.status_code == 422
    tipos = {d["tipo"]: d["mensaje"] for d in respuesta.json()["detalles"]}
    assert set(tipos) == {"demasiadas_filas", "demasiadas_columnas"}
    assert "24" in tipos["demasiadas_filas"] and "10" in tipos["demasiadas_filas"]


# ─────────────────────────────── cambiar la escala (RF-TIP-04) ───────────────────────────────


def test_pasar_puntaje_a_nominal_retira_lo_que_la_nominal_no_admite_y_queda_guardado(
    aplicacion: TestClient,
) -> None:
    conjunto = _crear(aplicacion, ANEXO_B1)
    ruta = f"/api/v1/datasets/{conjunto['id']}"
    respuesta = aplicacion.patch(f"{ruta}/variables/Puntaje", json={"escala": "nominal"})
    assert respuesta.status_code == 200, respuesta.text
    cambio = respuesta.json()
    assert (
        cambio["variable"]["escala"],
        cambio["variable"]["escalaInferida"],
        cambio["variable"]["nCategorias"],
    ) == ("nominal", False, 22)
    assert [m["clave"] for m in cambio["medidasRetiradas"]][:3] == ["suma", "media", "mediana"]
    # Las 16 métricas u ordinales de la Tabla 16 y, desde el motor 1.1.0, la asimetría y la curtosis.
    assert len(cambio["medidasRetiradas"]) == 18
    assert [g["tipo"] for g in cambio["graficosRetirados"]] == ["histograma", "caja", "lineas"]
    assert all(
        "«Puntaje» es nominal" in r["motivo"]
        for r in (*cambio["medidasRetiradas"], *cambio["graficosRetirados"])
    )

    guardado = aplicacion.get(ruta).json()
    assert _variable(guardado, "Puntaje")["escala"] == "nominal"
    assert guardado["modificadoEn"] > conjunto["modificadoEn"]
    assert datetime.fromisoformat(guardado["expiraEn"]) == datetime.fromisoformat(
        guardado["modificadoEn"]
    ) + timedelta(hours=24)


def test_declarar_ordinal_satisfaccion_y_renombrarla(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion, ANEXO_B8)
    ruta = f"/api/v1/datasets/{conjunto['id']}"
    assert _variable(conjunto, "Satisfacción")["escala"] == "nominal"

    ordinal = aplicacion.patch(
        f"{ruta}/variables/{quote('Satisfacción')}", json={"escala": "ordinal", "categorias": ORDEN}
    )
    assert ordinal.status_code == 200, ordinal.text
    assert (ordinal.json()["medidasRetiradas"], ordinal.json()["graficosRetirados"]) == ([], [])
    assert ordinal.json()["variable"]["categorias"] == ORDEN

    reordenada = aplicacion.patch(
        f"{ruta}/variables/{quote('Satisfacción')}", json={"categorias": list(reversed(ORDEN))}
    )
    assert reordenada.status_code == 200, reordenada.text

    renombrada = aplicacion.patch(
        f"{ruta}/variables/{quote('Satisfacción')}",
        json={"nombre": "Satisfacción/general", "unidad": "escala"},
    )
    assert renombrada.status_code == 200, renombrada.text
    guardado = aplicacion.get(ruta).json()
    variable = _variable(guardado, "Satisfacción/general")
    assert (variable["escala"], variable["categorias"], variable["unidad"]) == (
        "ordinal",
        list(reversed(ORDEN)),
        "escala",
    )

    sin_unidad = aplicacion.patch(
        f"{ruta}/variables/{quote('Satisfacción/general', safe='')}", json={"unidad": None}
    )
    assert sin_unidad.status_code == 200, sin_unidad.text
    assert sin_unidad.json()["variable"]["unidad"] is None


@pytest.mark.parametrize(
    ("variable", "cuerpo", "estado", "ubicacion"),
    [
        ("Inexistente", {"escala": "nominal"}, 404, ["path", "nombre"]),
        ("Facultad", {"nombre": "Puntaje"}, 422, ["body", "nombre"]),
        ("Facultad", {"categorias": ["A", "B"]}, 422, ["body", "categorias"]),
        ("Puntaje", {"identificador": True}, 422, ["body", "identificador"]),
    ],
    ids=["variable_inexistente", "nombre_repetido", "orden_sin_ordinal", "identificador_metrico"],
)
def test_un_cambio_imposible_se_rechaza_en_su_campo(
    aplicacion: TestClient, variable: str, cuerpo: Json, estado: int, ubicacion: list[str] | None
) -> None:
    conjunto = _crear(aplicacion, ANEXO_B1)
    respuesta = aplicacion.patch(
        f"/api/v1/datasets/{conjunto['id']}/variables/{variable}", json=cuerpo
    )
    assert respuesta.status_code == estado, respuesta.text
    if ubicacion is not None:
        (detalle,) = respuesta.json()["detalles"]
        assert detalle["ubicacion"] == ubicacion


def test_otra_sesion_no_puede_cambiar_la_escala(aplicacion: TestClient) -> None:
    conjunto = _crear(aplicacion, ANEXO_B1)
    with _otra_sesion(aplicacion) as intruso:
        respuesta = intruso.patch(
            f"/api/v1/datasets/{conjunto['id']}/variables/Puntaje", json={"escala": "nominal"}
        )
    assert respuesta.status_code == 404
    assert (
        _variable(aplicacion.get(f"/api/v1/datasets/{conjunto['id']}").json(), "Puntaje")["escala"]
        == "metrica"
    )


def _no_encontrado(
    respuesta: Any, tipo: str, ubicacion: list[str | int], columna: str | None = None
) -> None:
    """RF-API-03 y RF-IUS-07: qué no existe, dónde se pidió y qué hacer, en el mensaje y en detalles."""
    assert respuesta.status_code == 404, respuesta.text
    mensaje = text("errores", tipo)
    assert respuesta.json() == {
        "codigo": "no_encontrado",
        "mensaje": mensaje,
        "detalles": [
            {"ubicacion": ubicacion, "fila": None, "columna": columna, "tipo": tipo, "mensaje": mensaje}
        ],
    }  # fmt: skip


@pytest.mark.parametrize("metodo", ["GET", "DELETE"])
def test_un_conjunto_que_no_existe_se_localiza_en_la_ruta(
    aplicacion: TestClient, metodo: str
) -> None:
    respuesta = aplicacion.request(metodo, "/api/v1/datasets/6650a1b2c3d4e5f6a7b8c9d0")
    _no_encontrado(respuesta, "conjunto_inexistente", ["path", "id"])


def test_el_conjunto_o_la_variable_que_no_existen_al_cambiar_una_escala_se_localizan(
    aplicacion: TestClient,
) -> None:
    conjunto = _crear(aplicacion, ANEXO_B1)
    sin_conjunto = aplicacion.patch(
        "/api/v1/datasets/6650a1b2c3d4e5f6a7b8c9d0/variables/Puntaje", json={"escala": "nominal"}
    )
    _no_encontrado(sin_conjunto, "conjunto_inexistente", ["path", "id"])
    sin_variable = aplicacion.patch(
        f"/api/v1/datasets/{conjunto['id']}/variables/Edad", json={"escala": "nominal"}
    )
    _no_encontrado(sin_variable, "variable_inexistente", ["path", "nombre"], columna="Edad")


# ─────────────────────────────── importación confirmada ───────────────────────────────


def test_confirmar_una_importacion_crea_el_conjunto(aplicacion: TestClient) -> None:
    """CU-02, paso 8: el sistema crea el conjunto y fija su fecha de caducidad."""
    contenido = (ARCHIVOS / "anexo_b1_windows1252_tabulador.tsv").read_bytes()
    respuesta = aplicacion.post(
        "/api/v1/datasets/import",
        files={"archivo": ("anexo_b1.tsv", contenido, "text/tab-separated-values")},
        data={"confirmar": "true", "nombre": "Anexo B.1 importado"},
    )
    assert respuesta.status_code == 201, respuesta.text
    conjunto = respuesta.json()
    assert respuesta.headers["location"] == f"/api/v1/datasets/{conjunto['id']}"
    assert SESSION_COOKIE in respuesta.cookies
    assert (conjunto["nombre"], conjunto["origen"], conjunto["nFilas"]) == (
        "Anexo B.1 importado",
        "tsv",
        24,
    )
    assert conjunto["filas"] == ANEXO_B1["filas"]
    assert aplicacion.get(respuesta.headers["location"]).json() == conjunto


def test_confirmar_una_importacion_crea_las_variables_con_las_escalas_declaradas(
    aplicacion: TestClient,
) -> None:
    """CU-02, 7a y 8: lo que el usuario corrige en la vista previa es con lo que se crea."""
    contenido = ("Satisfacción\r\n" + "".join(f"{v or ''}\r\n" for v in B8_SATISFACCION)).encode()
    orden = list(B8_SATISFACCION_ORDER)
    respuesta = aplicacion.post(
        "/api/v1/datasets/import",
        files={"archivo": ("satisfaccion.csv", contenido, "text/csv")},
        data={
            "confirmar": "true",
            "escalas": json.dumps(
                [{"nombre": "Satisfacción", "escala": "ordinal", "categorias": orden}]
            ),
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    (variable,) = respuesta.json()["variables"]
    assert (variable["escala"], variable["escalaInferida"], variable["categorias"]) == (
        "ordinal",
        False,
        orden,
    )
    assert (variable["nValido"], variable["nOmitido"], variable["nCategorias"]) == (12, 1, 5)


def test_lo_creado_al_confirmar_es_lo_que_mostro_la_vista_previa(aplicacion: TestClient) -> None:
    """Encontrado en la revisión E-28 (RF-IMP-05, RF-IMP-07): con el punto como separador, «74,5»
    es un texto y la vista previa muestra la columna nominal; se creaba métrica."""
    campos = {"delimitador": "punto_y_coma", "separadorDecimal": "punto"}

    def importar(**mas: str) -> Any:
        return aplicacion.post(
            "/api/v1/datasets/import",
            files={"archivo": ("notas.csv", b"Nota\r\n74,5\r\n74.25\r\n", "text/csv")},
            data={**campos, **mas},
        )

    vista = importar()
    assert vista.status_code == 200, vista.text
    assert vista.json()["columnas"][0]["escala"] == "nominal"
    creado = importar(confirmar="true")
    assert creado.status_code == 201, creado.text
    (variable,) = creado.json()["variables"]
    assert (variable["escala"], variable["escalaInferida"], variable["nCategorias"]) == (
        "nominal",
        True,
        2,
    )
    assert creado.json()["filas"] == [["74,5"], ["74.25"]]


# ─────────────────────────────── catálogo ───────────────────────────────


def test_el_catalogo_sirve_el_contenido_editable_de_la_base_de_datos(
    aplicacion: TestClient, mongo_uri: str, nombre_base: str
) -> None:
    """RF-EXP-06: lo que edita el administrador se ve sin tocar el código."""
    catalogo = aplicacion.get("/api/v1/catalog")
    assert catalogo.status_code == 200, catalogo.text
    medidas = {m["clave"]: m for m in catalogo.json()["medidas"]}
    assert list(medidas) == list(MEASURE_RULES)
    assert medidas["media"]["escalasAdmitidas"] == ["metrica"]
    assert medidas["media"]["formulaLatex"]
    assert len(catalogo.json()["graficos"]) == 5

    cliente: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
    try:
        cliente[nombre_base][CATALOG].update_one(
            {"clave": "media"}, {"$set": {"definicion": "Definición del administrador."}}
        )
    finally:
        cliente.close()
    editado = {m["clave"]: m for m in aplicacion.get("/api/v1/catalog").json()["medidas"]}
    assert editado["media"]["definicion"] == "Definición del administrador."
