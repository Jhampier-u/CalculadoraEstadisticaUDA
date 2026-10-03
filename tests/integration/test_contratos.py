"""Contratos de la interfaz de programación: los trece endpoints de la Tabla 14 (E-12).

El contrato es la especificación OpenAPI que publica la aplicación. Estas pruebas la
leen como lo haría un cliente y comprueban lo que exige el E-12:

- describe exactamente los trece endpoints de la Tabla 14, todos implementados: el E-23
  cerró los doce primeros con la exportación, y la ERS v1.8 añade la prueba de normalidad;
- ningún modelo de entrada acepta campos no declarados, a ninguna profundidad;
- toda respuesta de cálculo lleva ``motorVersion`` y, por cada medida, el bloque de
  explicación del E-08;
- los errores localizan el problema por fila, columna o campo;
- los ejemplos salen del Anexo B, y sus valores son los de las Tablas 35 a 44.

Los datos y los valores del Anexo B se transcriben aquí de la ERS, sin importarlos de la
aplicación: comparar los ejemplos con los mismos datos de los que salen no probaría nada.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.health import DependencyCheck
from core.version import ENGINE_VERSION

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
    # Estas pruebas hacen muchas peticiones seguidas desde la misma dirección.
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

# ─────────────────────────── Anexo B, transcrito de la ERS ───────────────────────────

# Tabla 35, casos 1 a 24.
PUNTAJE = [
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip

# Tabla 42, casos 1 a 13; el caso 5 está vacío.
SATISFACCION = [
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
]  # fmt: skip
ORDEN_SATISFACCION = ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]

# Tabla 36: medidas de Puntaje con los convenios por defecto, también la asimetría y la
# curtosis, de prioridad C, desde el motor 1.1.0.
TABLA_36: dict[str, float | list[float]] = {
    "n": 24,
    "n_omitido": 0,
    "suma": 1779,
    "media": 74.125,
    "mediana": 73.5,
    "moda": [68],
    "varianza": 175.418478,
    "desv_tipica": 13.244564,
    "minimo": 32,
    "maximo": 95,
    "rango": 63,
    "q1": 68.0,
    "q2": 73.5,
    "q3": 83.5,
    "ric": 15.5,
    "cv": 17.867877,
    "error_tipico": 2.703535,
    "asimetria": -1.098989,
    "curtosis": 2.388923,
}

# Tabla 37: caja de Puntaje, tipo 7 y factor 1.5.
TABLA_37 = {
    "q1": 68.0,
    "mediana": 73.5,
    "q3": 83.5,
    "ric": 15.5,
    "valladoInferior": 44.75,
    "valladoSuperior": 106.75,
    "bigoteInferior": 59,
    "bigoteSuperior": 95,
    "atipicos": [32],
}

# Tabla 38: intervalo, marca, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_38 = [
    ("[30, 45)", 37.5, 1, "0.0417", 1, "0.0417"),
    ("[45, 60)", 52.5, 1, "0.0417", 2, "0.0833"),
    ("[60, 75)", 67.5, 11, "0.4583", 13, "0.5417"),
    ("[75, 90)", 82.5, 8, "0.3333", 21, "0.8750"),
    ("[90, 105]", 97.5, 3, "0.1250", 24, "1.0000"),
]

# Tabla 39: categoría, fᵢ, hᵢ, Fᵢ, Hᵢ.
TABLA_39 = [
    ("Administración", 8, "0.3333", 8, "0.3333"),
    ("Filosofía", 6, "0.2500", 14, "0.5833"),
    ("Ciencia y Tecnología", 5, "0.2083", 19, "0.7917"),
    ("Medicina", 3, "0.1250", 22, "0.9167"),
    ("Diseño", 2, "0.0833", 24, "1.0000"),
]

# Tabla 40: parámetros y valores esperados de los cinco casos de muestreo.
TABLA_40_PETICIONES: dict[str, dict[str, object]] = {
    "M-1": {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95,
            "margenError": 0.05, "proporcion": 0.5},
    "M-2": {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95,
            "margenError": 0.05, "proporcion": 0.5, "tamanoPoblacion": 8500},
    "M-3": {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95,
            "margenError": 2, "desviacionTipica": 15},
    "M-4": {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95,
            "margenError": 2, "desviacionTipica": 15, "tamanoPoblacion": 8500},
    "M-5": {"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95,
            "tamanoMuestra": 384, "proporcion": 0.5},
}  # fmt: skip
TABLA_40_TAMANOS = {
    "M-1": (384.145882, 385),
    "M-2": (367.576987, 368),
    "M-3": (216.082059, 217),
    "M-4": (210.749306, 211),
}
Z_95 = 1.959964

# Tabla 43: categoría, fᵢ, hᵢ, Fᵢ, Hᵢ, en el orden declarado.
TABLA_43 = [
    ("Muy baja", 1, "0.0833", 1, "0.0833"),
    ("Baja", 2, "0.1667", 3, "0.2500"),
    ("Media", 3, "0.2500", 6, "0.5000"),
    ("Alta", 4, "0.3333", 10, "0.8333"),
    ("Muy alta", 2, "0.1667", 12, "1.0000"),
]

# Tabla 44: medidas de Satisfacción.
TABLA_44: dict[str, object] = {
    "n": 12,
    "n_omitido": 1,
    "moda": ["Alta"],
    "minimo": "Muy baja",
    "maximo": "Muy alta",
    "q1": "Baja",
    "mediana": "Media",
    "q3": "Alta",
}

# Anexo B.9 (ERS v1.8): las tres pruebas de normalidad sobre el Puntaje del Anexo B.1, con R 4.5.3
# (stats::shapiro.test y nortest 1.0.4, ad.test y lillie.test): estadístico y valor p.
ANEXO_B9_PUNTAJE = {
    "anderson_darling": (0.44551987560449291, 0.25944457857778441),
    "kolmogorov_smirnov": (0.12863685658654031, 0.3842318476128046),
    "shapiro_wilk": (0.91648248632029827, 0.048860008850896704),
}

# ─────────────────────────── Tabla 14 ───────────────────────────

TABLA_14 = [
    ("post", "/api/v1/datasets"),
    ("post", "/api/v1/datasets/import"),
    ("get", "/api/v1/datasets/{id}"),
    ("patch", "/api/v1/datasets/{id}/variables/{nombre}"),
    ("delete", "/api/v1/datasets/{id}"),
    ("post", "/api/v1/analyses"),
    ("get", "/api/v1/analyses/{id}"),
    ("post", "/api/v1/charts"),
    ("post", "/api/v1/normality"),
    ("post", "/api/v1/sample-size"),
    ("post", "/api/v1/exports/{formato}"),
    ("get", "/api/v1/catalog"),
    ("get", "/api/v1/health"),
]
IMPLEMENTADAS = {
    ("get", "/api/v1/health"),
    ("post", "/api/v1/datasets"),
    ("post", "/api/v1/datasets/import"),
    ("get", "/api/v1/datasets/{id}"),
    ("patch", "/api/v1/datasets/{id}/variables/{nombre}"),
    ("delete", "/api/v1/datasets/{id}"),
    ("get", "/api/v1/catalog"),
    ("post", "/api/v1/analyses"),
    ("get", "/api/v1/analyses/{id}"),
    ("post", "/api/v1/charts"),
    ("post", "/api/v1/normality"),
    ("post", "/api/v1/sample-size"),
    ("post", "/api/v1/exports/{formato}"),
}
"""Estado desde el E-11, importación desde el E-13, conjuntos y catálogo desde el E-15,
análisis, gráficos y muestreo desde el E-16, la exportación desde el E-23, que completó la
Tabla 14 de la ERS v1.0, y la prueba de normalidad desde la ERS v1.8.

Las que usan MongoDB se prueban contra una instancia efímera en
``tests/integration/test_rutas_conjuntos.py`` y ``tests/integration/test_rutas_calculo.py``;
el muestreo, en ``tests/integration/test_rutas_muestreo.py``; la exportación, en
``tests/integration/test_rutas_exportacion.py``, y la normalidad, en
``tests/integration/test_rutas_normalidad.py``.
"""
CON_CUERPO_JSON = [
    ("post", "/api/v1/datasets"),
    ("patch", "/api/v1/datasets/{id}/variables/{nombre}"),
    ("post", "/api/v1/analyses"),
    ("post", "/api/v1/charts"),
    ("post", "/api/v1/normality"),
    ("post", "/api/v1/sample-size"),
    ("post", "/api/v1/exports/{formato}"),
]
RESPUESTAS_DE_CALCULO = [
    ("post", "/api/v1/analyses", "201"),
    ("get", "/api/v1/analyses/{id}", "200"),
    ("post", "/api/v1/charts", "200"),
    ("post", "/api/v1/normality", "200"),
    ("post", "/api/v1/sample-size", "200"),
]
CAMPOS_DE_LA_EXPLICACION = {"definicion", "formulaLatex", "convenio", "sustitucion", "referencia"}

Json = dict[str, Any]


async def _responde() -> None:
    return None


@pytest.fixture(scope="module")
def cliente() -> Iterator[TestClient]:
    app = create_app(
        settings=Settings.model_validate(AJUSTES),
        checks=[DependencyCheck(name="mongodb", probe=_responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        yield client


@pytest.fixture(scope="module")
def especificacion(cliente: TestClient) -> Json:
    respuesta = cliente.get("/api/v1/openapi.json")
    assert respuesta.status_code == 200
    esquema: Json = respuesta.json()
    return esquema


# ─────────────────────────── utilidades de lectura del contrato ───────────────────────────


def _operacion(especificacion: Json, metodo: str, ruta: str) -> Json:
    operacion: Json = especificacion["paths"][ruta][metodo]
    return operacion


def _resolver(especificacion: Json, esquema: Json) -> Json:
    esquemas: Json = especificacion["components"]["schemas"]
    while "$ref" in esquema:
        esquema = esquemas[esquema["$ref"].rsplit("/", 1)[-1]]
    return esquema


def _ejemplos(contenido: Json) -> Json:
    return {nombre: ejemplo["value"] for nombre, ejemplo in contenido["examples"].items()}


def _ejemplos_de_peticion(operacion: Json) -> Json:
    return _ejemplos(operacion["requestBody"]["content"]["application/json"])


def _ejemplos_de_respuesta(operacion: Json, estado: str) -> Json:
    return _ejemplos(operacion["responses"][estado]["content"]["application/json"])


def _url_de_ejemplo(operacion: Json, ruta: str) -> str:
    """La ruta con cada parámetro sustituido por el primero de sus ejemplos."""
    url = ruta
    for parametro in operacion.get("parameters", []):
        if parametro["in"] == "path":
            valor = next(iter(parametro["examples"].values()))["value"]
            url = url.replace("{" + parametro["name"] + "}", quote(str(valor), safe=""))
    return url


def _miembros(especificacion: Json, esquema: Json) -> list[Json]:
    """Las variantes de una unión, aplanando las anidadas, o el propio esquema si no lo es.

    Un campo anulable que contiene una unión discriminada se publica como
    ``anyOf: [{oneOf: [...]}, {type: null}]``.
    """
    esquema = _resolver(especificacion, esquema)
    variantes = esquema.get("oneOf") or esquema.get("anyOf")
    if variantes is None:
        return [esquema]
    return [miembro for variante in variantes for miembro in _miembros(especificacion, variante)]


def _esquemas_alcanzables(especificacion: Json, esquema: Json) -> Iterator[tuple[str, Json]]:
    """Todos los esquemas con nombre a los que se llega desde uno dado, sin repetir."""
    pendientes = [esquema]
    vistos: set[str] = set()
    while pendientes:
        actual = pendientes.pop()
        if "$ref" in actual:
            nombre = actual["$ref"].rsplit("/", 1)[-1]
            if nombre in vistos:
                continue
            vistos.add(nombre)
            actual = especificacion["components"]["schemas"][nombre]
            yield nombre, actual
        for clave in ("oneOf", "anyOf", "allOf", "prefixItems"):
            pendientes.extend(actual.get(clave, []))
        pendientes.extend(actual.get("properties", {}).values())
        for clave in ("items", "additionalProperties"):
            if isinstance(actual.get(clave), dict):
                pendientes.append(actual[clave])


def _variable(analisis: Json, nombre: str) -> Json:
    variables: list[Json] = analisis["variables"]
    (variable,) = [v for v in variables if v["nombre"] == nombre]
    return variable


def _resultados(variable: Json, tipo: str) -> dict[str, Json]:
    return {
        r["clave"] if r.get("orden") is None else f"{r['clave']}:{r['orden']:g}": r
        for r in variable["resultados"]
        if r["tipo"] == tipo
    }


def _cerca(obtenido: object, esperado: object) -> bool:
    """Igualdad hasta el sexto decimal, el criterio del Anexo B."""
    if isinstance(esperado, list):
        return isinstance(obtenido, list) and all(
            _cerca(o, e) for o, e in zip(obtenido, esperado, strict=True)
        )
    if isinstance(esperado, str):
        return obtenido == esperado
    assert isinstance(obtenido, int | float) and isinstance(esperado, int | float)
    return round(float(obtenido), 6) == round(float(esperado), 6)


def _csv_anexo_b1() -> bytes:
    lineas = ["Puntaje;Facultad", *(f"{p};{f}" for p, f in zip(PUNTAJE, FACULTAD, strict=True))]
    return "\n".join(lineas).encode("utf-8")


def _detalle(respuesta: Any) -> list[Json]:
    assert respuesta.status_code == 422, respuesta.text
    cuerpo: Json = respuesta.json()
    assert cuerpo["codigo"] == "validacion"
    detalles: list[Json] = cuerpo["detalles"]
    return detalles


# ─────────────────────────── los trece endpoints ───────────────────────────


def test_la_especificacion_describe_exactamente_los_trece_endpoints_de_la_tabla_14(
    especificacion: Json,
) -> None:
    publicadas = {
        (metodo, ruta) for ruta, metodos in especificacion["paths"].items() for metodo in metodos
    }
    assert publicadas == set(TABLA_14)
    assert len(publicadas) == 13


@pytest.mark.parametrize(("metodo", "ruta"), TABLA_14)
def test_cada_operacion_tiene_resumen_descripcion_y_etiqueta(
    especificacion: Json, metodo: str, ruta: str
) -> None:
    operacion = _operacion(especificacion, metodo, ruta)
    assert operacion["summary"]
    assert len(operacion["description"]) > 40
    assert operacion["tags"]


def test_la_tabla_14_esta_entera_y_ninguna_operacion_queda_pendiente(
    especificacion: Json,
) -> None:
    """Ninguna operación de la Tabla 14 queda pendiente: ninguna responde 501."""
    assert set(TABLA_14) == IMPLEMENTADAS
    for metodo, ruta in TABLA_14:
        assert "501" not in _operacion(especificacion, metodo, ruta)["responses"], ruta


# ─────────────────────────── validación estricta ───────────────────────────


@pytest.mark.parametrize(("metodo", "ruta"), CON_CUERPO_JSON)
def test_ningun_modelo_de_entrada_acepta_campos_no_declarados(
    cliente: TestClient, especificacion: Json, metodo: str, ruta: str
) -> None:
    operacion = _operacion(especificacion, metodo, ruta)
    cuerpo = dict(next(iter(_ejemplos_de_peticion(operacion).values())))
    cuerpo["campoNoDeclarado"] = 1
    detalles = _detalle(
        cliente.request(metodo.upper(), _url_de_ejemplo(operacion, ruta), json=cuerpo)
    )
    assert {
        "ubicacion": ["body", "campoNoDeclarado"],
        "fila": None,
        "columna": None,
        "tipo": "extra_forbidden",
        "mensaje": "Este campo no está admitido.",
    } in detalles


def test_los_modelos_anidados_tampoco_aceptan_campos_no_declarados(
    cliente: TestClient, especificacion: Json
) -> None:
    analisis = dict(
        _ejemplos_de_peticion(_operacion(especificacion, "post", "/api/v1/analyses"))["puntaje"]
    )
    analisis["opciones"] = {**analisis.get("opciones", {}), "redondeoIntermedio": True}
    detalles = _detalle(cliente.post("/api/v1/analyses", json=analisis))
    assert [d["ubicacion"] for d in detalles] == [["body", "opciones", "redondeoIntermedio"]]

    carga = json.loads(
        json.dumps(
            _ejemplos_de_peticion(_operacion(especificacion, "post", "/api/v1/datasets"))[
                "anexo_b1"
            ]
        )
    )
    carga["columnas"][1]["peso"] = 2
    detalles = _detalle(cliente.post("/api/v1/datasets", json=carga))
    assert [d["ubicacion"] for d in detalles] == [["body", "columnas", 1, "peso"]]


def test_los_esquemas_de_entrada_prohiben_campos_no_declarados_a_cualquier_profundidad(
    especificacion: Json,
) -> None:
    revisados = 0
    for metodo, ruta in TABLA_14:
        cuerpo = _operacion(especificacion, metodo, ruta).get("requestBody")
        if cuerpo is None:
            continue
        for contenido in cuerpo["content"].values():
            for nombre, esquema in _esquemas_alcanzables(especificacion, contenido["schema"]):
                if "properties" in esquema:
                    assert esquema.get("additionalProperties") is False, (ruta, nombre)
                    revisados += 1
    assert revisados >= 10


def test_la_importacion_se_publica_como_formulario_multipart_con_el_archivo_binario(
    especificacion: Json,
) -> None:
    """Un formulario codificado como URL no puede llevar un archivo."""
    cuerpo = _operacion(especificacion, "post", "/api/v1/datasets/import")["requestBody"]
    assert set(cuerpo["content"]) == {"multipart/form-data"}
    formulario = _resolver(especificacion, cuerpo["content"]["multipart/form-data"]["schema"])
    assert "archivo" in formulario["required"]
    assert formulario["properties"]["archivo"]["contentMediaType"] == "application/octet-stream"


def test_el_415_documentado_de_la_importacion_es_el_rechazo_real(
    especificacion: Json, cliente: TestClient
) -> None:
    """RF-API-03 y RF-IUS-07: lo que enseña la documentación es lo que devuelve la ruta, con el
    archivo localizado y un mensaje que dice qué hacer."""
    operacion = _operacion(especificacion, "post", "/api/v1/datasets/import")
    (ejemplo,) = _ejemplos_de_respuesta(operacion, "415").values()
    respuesta = cliente.post(
        "/api/v1/datasets/import",
        files={"archivo": ("anexo_b1.txt", _csv_anexo_b1(), "text/plain")},
    )
    assert respuesta.status_code == 415
    assert ejemplo == respuesta.json()


def test_el_formulario_de_importacion_no_acepta_campos_no_declarados(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/api/v1/datasets/import",
        files={"archivo": ("anexo_b1.csv", _csv_anexo_b1(), "text/csv")},
        data={"delimitador": "punto_y_coma", "ejecutarMacros": "true"},
    )
    assert [d["ubicacion"] for d in _detalle(respuesta)] == [["body", "ejecutarMacros"]]


# ─────────────────────────── motorVersion y explicación ───────────────────────────


@pytest.mark.parametrize(("metodo", "ruta", "estado"), RESPUESTAS_DE_CALCULO)
def test_toda_respuesta_de_calculo_incluye_motor_version(
    especificacion: Json, metodo: str, ruta: str, estado: str
) -> None:
    respuesta = _operacion(especificacion, metodo, ruta)["responses"][estado]
    for variante in _miembros(especificacion, respuesta["content"]["application/json"]["schema"]):
        assert "motorVersion" in variante["required"], variante.get("title")
    for ejemplo in _ejemplos(respuesta["content"]["application/json"]).values():
        assert ejemplo["motorVersion"] == ENGINE_VERSION


def test_el_bloque_de_explicacion_tiene_los_campos_del_e08(especificacion: Json) -> None:
    explicacion = especificacion["components"]["schemas"]["ExplanationBlock"]
    assert set(explicacion["required"]) >= CAMPOS_DE_LA_EXPLICACION
    assert "alternativa" in explicacion["properties"]
    # E-22 y RF-EXP-04: la posición de las medidas que ordenan también viaja en la explicación.
    ordenacion = explicacion["properties"]["ordenacion"]["anyOf"][0]
    assert set(ordenacion["discriminator"]["mapping"]) == {"interpolacion", "ordinal"}


def test_toda_medida_de_un_analisis_lleva_explicacion_o_el_motivo_de_su_rechazo(
    especificacion: Json,
) -> None:
    respuesta = _operacion(especificacion, "post", "/api/v1/analyses")["responses"]["201"]
    analisis = _resolver(especificacion, respuesta["content"]["application/json"]["schema"])
    variable = _resolver(especificacion, analisis["properties"]["variables"]["items"])
    resultados = variable["properties"]["resultados"]["items"]
    por_tipo = {v["properties"]["tipo"]["const"]: v for v in _miembros(especificacion, resultados)}

    assert set(por_tipo) == {
        "medida",
        "tabla_frecuencias",
        "diagrama_caja",
        "diagrama_caja_ordinal",
        "no_calculable",
        "no_admitida",
        "fallida",
    }
    for tipo in (
        "medida",
        "tabla_frecuencias",
        "diagrama_caja",
        "diagrama_caja_ordinal",
        "no_calculable",
    ):
        assert "explicacion" in por_tipo[tipo]["required"], tipo
        assert por_tipo[tipo]["properties"]["explicacion"]["$ref"].endswith("/ExplanationBlock")
    for tipo in ("no_admitida", "fallida"):
        assert "motivo" in por_tipo[tipo]["required"], tipo


def test_los_resultados_de_muestreo_y_los_datos_de_un_grafico_llevan_explicacion(
    especificacion: Json,
) -> None:
    """Los datos calculados de un gráfico llevan su explicación. Los puntos de unas líneas por filas
    o por otra variable, que desde la revisión de RNF-ACC-05 también viajan, son los valores tal
    cual: no hay cálculo que explicar."""
    muestreo = _operacion(especificacion, "post", "/api/v1/sample-size")["responses"]["200"]
    for variante in _miembros(especificacion, muestreo["content"]["application/json"]["schema"]):
        assert "explicacion" in variante["required"]
    grafico = _operacion(especificacion, "post", "/api/v1/charts")["responses"]["200"]
    datos = _resolver(especificacion, grafico["content"]["application/json"]["schema"])[
        "properties"
    ]["datos"]
    variantes = [v for v in _miembros(especificacion, datos) if v.get("type") != "null"]
    assert {v["properties"]["tipo"]["const"] for v in variantes} == {
        "tabla_frecuencias",
        "diagrama_caja",
        "diagrama_caja_ordinal",
        "serie",
    }
    for variante in variantes:
        calculados = variante["properties"]["tipo"]["const"] != "serie"
        assert ("explicacion" in variante["required"]) is calculados, variante["title"]


# ─────────────────────────── errores ───────────────────────────


def test_los_errores_documentados_usan_la_estructura_comun(especificacion: Json) -> None:
    esquemas = especificacion["components"]["schemas"]
    assert "HTTPValidationError" not in esquemas
    assert "ValidationError" not in esquemas
    assert set(esquemas["ErrorDetail"]["properties"]) == {
        "ubicacion",
        "fila",
        "columna",
        "tipo",
        "mensaje",
    }

    for metodo, ruta in TABLA_14:
        operacion = _operacion(especificacion, metodo, ruta)
        for estado, respuesta in operacion["responses"].items():
            # El 503 de /health no es un error de la petición: es el informe de estado,
            # con el de cada dependencia (E-11, RNF-FIA-02).
            if (ruta, estado) == ("/api/v1/health", "503"):
                continue
            if estado[0] in "45":
                esquema = respuesta["content"]["application/json"]["schema"]
                assert esquema["$ref"].endswith("/ErrorBody"), (metodo, ruta, estado)
        if operacion.get("parameters") or operacion.get("requestBody"):
            assert "422" in operacion["responses"], (metodo, ruta)
        assert {"429", "500"} <= set(operacion["responses"]), (metodo, ruta)


@pytest.mark.parametrize(
    ("metodo", "ruta", "ubicaciones"),
    [
        ("get", "/api/v1/datasets/{id}", [["path", "id"]]),
        ("delete", "/api/v1/datasets/{id}", [["path", "id"]]),
        ("patch", "/api/v1/datasets/{id}/variables/{nombre}", [["path", "id"], ["path", "nombre"]]),
        ("post", "/api/v1/analyses", [["body", "conjuntoId"]]),
        ("get", "/api/v1/analyses/{id}", [["path", "id"]]),
        ("post", "/api/v1/charts", [["body", "conjuntoId"]]),
        ("post", "/api/v1/exports/{formato}", [["body", "elementos", 0, "analisisId"], ["body", "elementos", 1, "grafico", "conjuntoId"]]),
    ],
)  # fmt: skip
def test_el_404_documentado_de_cada_ruta_localiza_lo_que_no_existe(
    especificacion: Json, metodo: str, ruta: str, ubicaciones: list[list[str | int]]
) -> None:
    """RF-API-03: «detalles localiza el problema en los datos de entrada», también cuando lo que
    falta es el conjunto o el análisis que se cita. El mensaje, además, dice qué hacer."""
    ejemplos = _ejemplos_de_respuesta(_operacion(especificacion, metodo, ruta), "404")
    detalles = [detalle for ejemplo in ejemplos.values() for detalle in ejemplo["detalles"]]
    assert [detalle["ubicacion"] for detalle in detalles] == ubicaciones
    for ejemplo in ejemplos.values():
        assert ejemplo["mensaje"] == ejemplo["detalles"][0]["mensaje"]
        assert ejemplo["mensaje"] != "El recurso solicitado no existe."


def test_una_fila_incompleta_se_localiza_por_su_numero(cliente: TestClient) -> None:
    filas: list[list[object]] = [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]
    filas[8] = [32]
    respuesta = cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Anexo B.1",
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
            "filas": filas,
        },
    )
    (detalle,) = _detalle(respuesta)
    assert (detalle["ubicacion"], detalle["fila"], detalle["columna"], detalle["tipo"]) == (
        ["body", "filas"],
        9,
        None,
        "fila_incompleta",
    )
    assert "fila 9" in detalle["mensaje"]


def test_una_celda_de_un_tipo_no_admitido_se_localiza_por_fila_y_columna(
    cliente: TestClient,
) -> None:
    filas: list[list[object]] = [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]
    filas[2][1] = {"texto": "Ciencia y Tecnología"}
    respuesta = cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Anexo B.1",
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}],
            "filas": filas,
        },
    )
    (detalle,) = _detalle(respuesta)
    assert (detalle["ubicacion"], detalle["fila"], detalle["columna"], detalle["tipo"]) == (
        ["body", "filas", 2, 1],
        3,
        "Facultad",
        "celda_no_admitida",
    )
    assert "Ciencia y Tecnología" not in respuesta.text


def test_dos_columnas_no_pueden_llamarse_igual(cliente: TestClient) -> None:
    """RF-DAT-03."""
    respuesta = cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Anexo B.1",
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Puntaje"}],
            "filas": [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)],
        },
    )
    (detalle,) = _detalle(respuesta)
    assert (detalle["ubicacion"], detalle["columna"], detalle["tipo"]) == (
        ["body", "columnas"],
        "Puntaje",
        "nombre_repetido",
    )


def test_una_variable_ordinal_exige_el_orden_de_sus_categorias(cliente: TestClient) -> None:
    """RF-TIP-03: el orden no se deduce de los datos; lo declara el usuario."""
    respuesta = cliente.post(
        "/api/v1/datasets",
        json={
            "nombre": "Anexo B.8",
            "columnas": [{"nombre": "Satisfacción", "escala": "ordinal"}],
            "filas": [[s] for s in SATISFACCION],
        },
    )
    (detalle,) = _detalle(respuesta)
    assert (detalle["ubicacion"], detalle["columna"], detalle["tipo"]) == (
        ["body", "columnas", 0, "categorias"],
        "Satisfacción",
        "categorias_requeridas",
    )


def test_el_margen_de_error_cero_se_rechaza_indicando_el_rango_admisible(
    cliente: TestClient,
) -> None:
    """Tabla 41: «Tamaño de muestra con margen de error igual a 0»."""
    peticion = {**TABLA_40_PETICIONES["M-1"], "margenError": 0}
    (detalle,) = _detalle(cliente.post("/api/v1/sample-size", json=peticion))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "margenError"], "fuera_de_rango")
    assert detalle["mensaje"] == "Debe estar entre 0 y 1, sin incluirlos."


def test_un_dato_que_no_corresponde_al_calculo_se_rechaza(cliente: TestClient) -> None:
    peticion = {**TABLA_40_PETICIONES["M-1"], "desviacionTipica": 15}
    (detalle,) = _detalle(cliente.post("/api/v1/sample-size", json=peticion))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "desviacionTipica"], "no_aplicable")


def test_la_media_exige_la_desviacion_tipica_estimada(cliente: TestClient) -> None:
    peticion = {k: v for k, v in TABLA_40_PETICIONES["M-3"].items() if k != "desviacionTipica"}
    (detalle,) = _detalle(cliente.post("/api/v1/sample-size", json=peticion))
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body", "desviacionTipica"], "requerido")


def test_el_grafico_de_lineas_sin_criterio_de_orden_pide_el_criterio(cliente: TestClient) -> None:
    """Tabla 41: «Gráfico de líneas sin indicar el criterio de orden»."""
    peticion = {"conjuntoId": "6650a1b2c3d4e5f6a7b8c9d0", "variable": "Puntaje", "tipo": "lineas"}
    (detalle,) = _detalle(cliente.post("/api/v1/charts", json=peticion))
    assert (detalle["ubicacion"], detalle["tipo"]) == (
        ["body", "criterioOrden"],
        "criterio_orden_requerido",
    )


def test_el_percentil_exige_indicar_su_orden(cliente: TestClient) -> None:
    peticion = {
        "conjuntoId": "6650a1b2c3d4e5f6a7b8c9d0",
        "variables": ["Puntaje"],
        "medidas": ["percentil"],
    }
    (detalle,) = _detalle(cliente.post("/api/v1/analyses", json=peticion))
    assert (detalle["ubicacion"], detalle["tipo"]) == (
        ["body", "percentiles"],
        "percentiles_requeridos",
    )


def test_un_identificador_mal_formado_se_rechaza_en_la_ruta(cliente: TestClient) -> None:
    (detalle,) = _detalle(cliente.get("/api/v1/datasets/no-es-un-identificador"))
    assert detalle["ubicacion"] == ["path", "id"]


def test_una_modificacion_de_variable_sin_cambios_se_rechaza(cliente: TestClient) -> None:
    respuesta = cliente.patch(
        "/api/v1/datasets/6650a1b2c3d4e5f6a7b8c9d0/variables/Puntaje", json={}
    )
    (detalle,) = _detalle(respuesta)
    assert (detalle["ubicacion"], detalle["tipo"]) == (["body"], "sin_cambios")


_ID = "6650a1b2c3d4e5f6a7b8c9d0"
_COLUMNA = {"nombre": "Satisfacción", "escala": "ordinal", "categorias": ORDEN_SATISFACCION}
_ANALISIS = {"conjuntoId": _ID, "variables": ["Puntaje"], "medidas": ["media"]}
_GRAFICO = {"conjuntoId": _ID, "variable": "Puntaje", "tipo": "histograma"}
_M1 = TABLA_40_PETICIONES["M-1"]
_M3 = TABLA_40_PETICIONES["M-3"]
_M5 = TABLA_40_PETICIONES["M-5"]
_VARIABLE = f"/api/v1/datasets/{_ID}/variables/Satisfacci%C3%B3n"

REGLAS_DEL_CONTRATO: list[tuple[str, str, object, list[str | int], str]] = [
    # Conjuntos de datos
    ("post", "/api/v1/datasets", {"nombre": "B.8", "columnas": [{"nombre": "  "}], "filas": []}, ["body", "columnas", 0, "nombre"], "texto_vacio"),
    ("post", "/api/v1/datasets", {"nombre": "B.8", "columnas": [{"nombre": "Satisfacción"}], "filas": [["Alta", "Baja"]]}, ["body", "filas"], "fila_con_celdas_de_mas"),
    ("post", "/api/v1/datasets", {"nombre": "B.1", "columnas": [{"nombre": "Facultad", "escala": "nominal", "categorias": ["Diseño"]}], "filas": []}, ["body", "columnas", 0, "categorias"], "categorias_sin_escala_ordinal"),
    ("post", "/api/v1/datasets", {"nombre": "B.8", "columnas": [{**_COLUMNA, "categorias": ["Baja", "Baja"]}], "filas": []}, ["body", "columnas", 0, "categorias"], "categoria_repetida"),
    ("patch", _VARIABLE, {"escala": "nominal", "categorias": ORDEN_SATISFACCION}, ["body", "categorias"], "categorias_sin_escala_ordinal"),
    ("patch", _VARIABLE, {"escala": "ordinal"}, ["body", "categorias"], "categorias_requeridas"),
    ("patch", _VARIABLE, {"nombre": None}, ["body", "nombre"], "valor_nulo"),
    # Análisis
    ("post", "/api/v1/analyses", {**_ANALISIS, "percentiles": [90]}, ["body", "percentiles"], "percentiles_sin_medida"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "variables": ["Puntaje", "Puntaje"]}, ["body", "variables"], "valor_repetido"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "medidas": ["Media"]}, ["body", "medidas", 0], "string_pattern_mismatch"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "opciones": {"reglaIntervalos": "manual"}}, ["body", "intervalos"], "intervalos_requeridos"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "intervalos": {"numeroClases": 5}}, ["body", "intervalos"], "intervalos_sin_regla_manual"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "opciones": {"reglaIntervalos": "manual"}, "intervalos": {}}, ["body", "intervalos"], "intervalos_vacios"),
    ("post", "/api/v1/analyses", {**_ANALISIS, "opciones": {"decimales": 11}}, ["body", "opciones", "decimales"], "less_than_equal"),
    # Gráficos
    ("post", "/api/v1/charts", {**_GRAFICO, "criterioOrden": "indice_fila"}, ["body", "criterioOrden"], "solo_graficos_de_lineas"),
    ("post", "/api/v1/charts", {**_GRAFICO, "tipo": "lineas", "criterioOrden": "variable"}, ["body", "variableOrden"], "variable_orden_requerida"),
    ("post", "/api/v1/charts", {**_GRAFICO, "tipo": "lineas", "criterioOrden": "indice_fila", "variableOrden": "Fecha"}, ["body", "variableOrden"], "no_aplicable"),
    ("post", "/api/v1/charts", {**_GRAFICO, "agruparEnIntervalos": True}, ["body", "agruparEnIntervalos"], "solo_barras_o_pastel"),
    ("post", "/api/v1/charts", {**_GRAFICO, "tipo": "barras", "agruparOtros": True}, ["body", "agruparOtros"], "solo_graficos_de_pastel"),
    ("post", "/api/v1/charts", {**_GRAFICO, "representaciones": ["png", "png"]}, ["body", "representaciones"], "valor_repetido"),
    ("post", "/api/v1/charts", {**_GRAFICO, "intervalos": {"amplitud": 15}}, ["body", "intervalos"], "intervalos_sin_regla_manual"),
    # Muestreo
    ("post", "/api/v1/sample-size", {**_M1, "nivelConfianza": 1.0}, ["body", "nivelConfianza"], "fuera_de_rango_cerrado"),
    ("post", "/api/v1/sample-size", {**_M1, "nivelConfianza": "0.95"}, ["body", "nivelConfianza"], "float_type"),
    ("post", "/api/v1/sample-size", {k: v for k, v in _M1.items() if k != "margenError"}, ["body", "margenError"], "requerido"),
    ("post", "/api/v1/sample-size", {**_M5, "margenError": 0.05}, ["body", "margenError"], "no_aplicable"),
    ("post", "/api/v1/sample-size", {**_M3, "margenError": -2}, ["body", "margenError"], "greater_than"),
    ("post", "/api/v1/sample-size", {**_M3, "proporcion": 0.5}, ["body", "proporcion"], "no_aplicable"),
    ("post", "/api/v1/sample-size", {**_M1, "proporcion": 1.5}, ["body", "proporcion"], "fuera_de_rango"),
    ("post", "/api/v1/sample-size", {**_M3, "desviacionTipica": 0}, ["body", "desviacionTipica"], "greater_than"),
    ("post", "/api/v1/sample-size", {**_M1, "tamanoPoblacion": 1}, ["body", "tamanoPoblacion"], "greater_than_equal"),
    ("post", "/api/v1/sample-size", {k: v for k, v in _M5.items() if k != "tamanoMuestra"}, ["body", "tamanoMuestra"], "requerido"),
    ("post", "/api/v1/sample-size", {**_M1, "tamanoMuestra": 384}, ["body", "tamanoMuestra"], "no_aplicable"),
    ("post", "/api/v1/sample-size", {**_M5, "tamanoMuestra": 0}, ["body", "tamanoMuestra"], "greater_than_equal"),
    ("post", "/api/v1/sample-size", {**_M5, "tamanoMuestra": 9000, "tamanoPoblacion": 8500}, ["body", "tamanoMuestra"], "muestra_mayor_que_poblacion"),
    # Exportación
    ("post", "/api/v1/exports/pdf", {"elementos": [{"tipo": "analisis"}]}, ["body", "elementos", 0, "analisisId"], "elemento_sin_contenido"),
    ("post", "/api/v1/exports/pdf", {"elementos": [{"tipo": "analisis", "analisisId": _ID, "grafico": _GRAFICO}]}, ["body", "elementos", 0, "grafico"], "elemento_con_contenido_ajeno"),
    ("post", "/api/v1/exports/xlsx", {"elementos": [{"tipo": "grafico", "grafico": _GRAFICO}]}, ["body", "elementos"], "hoja_de_calculo_sin_analisis"),
    ("post", "/api/v1/exports/svg", {"elementos": [{"tipo": "grafico", "grafico": _GRAFICO}], "incluirExplicaciones": True}, ["body", "incluirExplicaciones"], "explicaciones_solo_pdf"),
]  # fmt: skip


@pytest.mark.parametrize(("metodo", "url", "cuerpo", "ubicacion", "tipo"), REGLAS_DEL_CONTRATO)
def test_cada_regla_del_contrato_se_senala_en_su_campo_con_su_mensaje(
    cliente: TestClient,
    metodo: str,
    url: str,
    cuerpo: object,
    ubicacion: list[str | int],
    tipo: str,
) -> None:
    detalles = _detalle(cliente.request(metodo.upper(), url, json=cuerpo))
    (detalle,) = [d for d in detalles if (d["ubicacion"], d["tipo"]) == (ubicacion, tipo)]
    assert detalle["mensaje"]
    assert detalle["mensaje"] != "El valor no es válido.", "falta el texto del tipo en es.toml"


def test_una_imagen_exporta_exactamente_un_grafico(
    cliente: TestClient, especificacion: Json
) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/exports/{formato}")
    (pdf,) = _ejemplos_de_peticion(operacion).values()
    detalles = _detalle(cliente.post("/api/v1/exports/png", json=pdf))
    assert (["body", "elementos"], "un_grafico_por_imagen") in [
        (d["ubicacion"], d["tipo"]) for d in detalles
    ]


# ─────────────────────────── los ejemplos salen del Anexo B ───────────────────────────


def _faltan_obligatorios(
    especificacion: Json, esquema: Json, valor: object, ruta: str
) -> list[str]:
    """Campos obligatorios del esquema que faltan en un valor, recorriéndolo entero."""
    esquema = _resolver(especificacion, esquema)
    if "oneOf" in esquema and isinstance(valor, dict):
        propiedad = esquema["discriminator"]["propertyName"]
        destino = esquema["discriminator"]["mapping"][valor[propiedad]]
        return _faltan_obligatorios(especificacion, {"$ref": destino}, valor, ruta)
    if "anyOf" in esquema:
        if valor is None:
            return []
        tipo = "object" if isinstance(valor, dict) else "array" if isinstance(valor, list) else None
        for variante in esquema["anyOf"]:
            resuelta = _resolver(especificacion, variante)
            if tipo and (
                resuelta.get("type") == tipo or ("oneOf" in resuelta and tipo == "object")
            ):
                return _faltan_obligatorios(especificacion, variante, valor, ruta)
        return []
    faltan: list[str] = []
    if isinstance(valor, dict) and "properties" in esquema:
        faltan += [f"{ruta}.{campo}" for campo in esquema.get("required", []) if campo not in valor]
        for campo, subesquema in esquema["properties"].items():
            if campo in valor:
                faltan += _faltan_obligatorios(
                    especificacion, subesquema, valor[campo], f"{ruta}.{campo}"
                )
    if isinstance(valor, list) and isinstance(esquema.get("items"), dict):
        for indice, elemento in enumerate(valor):
            faltan += _faltan_obligatorios(
                especificacion, esquema["items"], elemento, f"{ruta}[{indice}]"
            )
    return faltan


def test_cada_ejemplo_de_respuesta_trae_todos_los_campos_obligatorios_de_su_esquema(
    especificacion: Json,
) -> None:
    """Incluidos los que valen null: FastAPI los quita al publicar si nadie lo impide."""
    revisados = 0
    for metodo, ruta in TABLA_14:
        for estado, respuesta in _operacion(especificacion, metodo, ruta)["responses"].items():
            contenido = respuesta.get("content", {}).get("application/json", {})
            for nombre, ejemplo in contenido.get("examples", {}).items():
                faltan = _faltan_obligatorios(
                    especificacion, contenido["schema"], ejemplo["value"], "$"
                )
                assert faltan == [], (metodo, ruta, estado, nombre, faltan[:5])
                revisados += 1
    assert revisados >= 30


def test_una_medida_sin_convenio_alternativo_lo_declara_con_null(especificacion: Json) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/analyses")
    facultad = _variable(_ejemplos_de_respuesta(operacion, "201")["facultad"], "Facultad")
    n = _resultados(facultad, "medida")["n"]
    assert n["orden"] is None
    assert n["explicacion"]["alternativa"] is None


def test_los_ejemplos_de_carga_son_los_conjuntos_del_anexo_b(especificacion: Json) -> None:
    ejemplos = _ejemplos_de_peticion(_operacion(especificacion, "post", "/api/v1/datasets"))
    assert [c["nombre"] for c in ejemplos["anexo_b1"]["columnas"]] == ["Puntaje", "Facultad"]
    assert ejemplos["anexo_b1"]["filas"] == [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]
    assert ejemplos["anexo_b8"]["columnas"] == [
        {"nombre": "Satisfacción", "escala": "ordinal", "categorias": ORDEN_SATISFACCION}
    ]
    assert ejemplos["anexo_b8"]["filas"] == [[s] for s in SATISFACCION]


def test_el_ejemplo_del_conjunto_resume_las_variables_del_anexo_b1(especificacion: Json) -> None:
    operacion = _operacion(especificacion, "get", "/api/v1/datasets/{id}")
    conjunto = _ejemplos_de_respuesta(operacion, "200")["anexo_b1"]
    assert conjunto["nFilas"] == 24
    assert conjunto["filas"] == [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]
    puntaje, facultad = conjunto["variables"]
    assert (puntaje["nombre"], puntaje["escala"], puntaje["nValido"], puntaje["nOmitido"]) == (
        "Puntaje",
        "metrica",
        24,
        0,
    )
    assert (facultad["nombre"], facultad["escala"], facultad["nCategorias"]) == (
        "Facultad",
        "nominal",
        5,
    )
    assert "media" not in facultad["medidasAdmitidas"]
    assert "moda" in facultad["medidasAdmitidas"]


def test_los_ejemplos_de_cambio_de_escala_informan_de_lo_retirado(especificacion: Json) -> None:
    """RF-TIP-04: el cambio retira lo que deja de ser aplicable, e informa del motivo."""
    operacion = _operacion(especificacion, "patch", "/api/v1/datasets/{id}/variables/{nombre}")
    respuestas = _ejemplos_de_respuesta(operacion, "200")

    ordinal = respuestas["declarar_ordinal"]
    assert (ordinal["medidasRetiradas"], ordinal["graficosRetirados"]) == ([], [])
    assert (ordinal["variable"]["escala"], ordinal["variable"]["categorias"]) == (
        "ordinal",
        ["Muy baja", "Baja", "Media", "Alta", "Muy alta"],
    )

    nominal = respuestas["de_metrica_a_nominal"]
    retiradas = [m["clave"] for m in nominal["medidasRetiradas"]]
    assert "media" in retiradas and "ric" in retiradas and "diagrama_caja" in retiradas
    assert "moda" not in retiradas and "tabla_frecuencias" not in retiradas
    # Todo lo que la escala métrica admitía y la nominal no: también el percentil y las líneas.
    assert "percentil" in retiradas
    assert [g["tipo"] for g in nominal["graficosRetirados"]] == ["histograma", "caja", "lineas"]
    for retirado in (*nominal["medidasRetiradas"], *nominal["graficosRetirados"]):
        assert "«Puntaje» es nominal" in retirado["motivo"]
    assert nominal["variable"]["medidasAdmitidas"] == [
        "n",
        "n_omitido",
        "moda",
        "tabla_frecuencias",
    ]


def test_el_ejemplo_de_analisis_de_puntaje_reproduce_las_tablas_36_37_y_38(
    especificacion: Json,
) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/analyses")
    puntaje = _variable(_ejemplos_de_respuesta(operacion, "201")["puntaje"], "Puntaje")
    medidas = _resultados(puntaje, "medida")
    assert set(medidas) == set(TABLA_36)
    for clave, esperado in TABLA_36.items():
        assert _cerca(medidas[clave]["valor"], esperado), (clave, medidas[clave]["valor"])
        assert set(medidas[clave]["explicacion"]) >= CAMPOS_DE_LA_EXPLICACION
    # Tabla 36 y RF-EXP-05: la explicación dice qué daría el convenio alternativo.
    assert "84.5" in medidas["q3"]["explicacion"]["alternativa"]
    # RF-EXP-04: y dónde cae el cuartil, entre x₍18₎ = 83 y x₍19₎ = 85 (E-22).
    assert medidas["q3"]["explicacion"]["ordenacion"] == {
        "tipo": "interpolacion",
        "orden": 0.75,
        "posicionFormula": 18.25,
        "posicion": 18.25,
        "rangoInferior": 18,
        "valorInferior": 83.0,
        "rangoSuperior": 19,
        "valorSuperior": 85.0,
        "fraccion": 0.25,
    }
    assert medidas["media"]["explicacion"]["ordenacion"] is None
    assert medidas["media"]["valorPresentado"] == "74.125"

    (caja,) = _resultados(puntaje, "diagrama_caja").values()
    for campo, valor in TABLA_37.items():
        assert _cerca(caja[campo], valor), campo

    (tabla,) = _resultados(puntaje, "tabla_frecuencias").values()
    obtenida = [
        (
            c["etiqueta"],
            c["marcaClase"],
            c["frecuenciaAbsoluta"],
            c["frecuenciaRelativaPresentada"],
            c["frecuenciaAbsolutaAcumulada"],
            c["frecuenciaRelativaAcumuladaPresentada"],
        )
        for c in tabla["clases"]
    ]
    assert obtenida == TABLA_38


def test_el_ejemplo_de_analisis_de_facultad_reproduce_la_tabla_39_y_rechaza_la_media(
    especificacion: Json,
) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/analyses")
    facultad = _variable(_ejemplos_de_respuesta(operacion, "201")["facultad"], "Facultad")
    assert _resultados(facultad, "medida")["moda"]["valor"] == ["Administración"]

    (tabla,) = _resultados(facultad, "tabla_frecuencias").values()
    obtenida = [
        (
            c["etiqueta"],
            c["frecuenciaAbsoluta"],
            c["frecuenciaRelativaPresentada"],
            c["frecuenciaAbsolutaAcumulada"],
            c["frecuenciaRelativaAcumuladaPresentada"],
        )
        for c in tabla["clases"]
    ]
    assert obtenida == TABLA_39
    # RF-FRE-07: las relativas redondeadas suman 0.9999 y el ajuste se declara.
    assert tabla["totalRelativoPresentado"] == "1.0000"
    assert "0.9999" in tabla["notaRedondeo"]

    # Tabla 41: la media de Facultad se rechaza con explicación, no con un número.
    media = _resultados(facultad, "no_admitida")["media"]
    assert media["escalasAdmitidas"] == ["metrica"]
    assert "nominal" in media["motivo"]
    assert "valor" not in media


def test_el_ejemplo_de_analisis_ordinal_reproduce_las_tablas_43_y_44(especificacion: Json) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/analyses")
    peticion = _ejemplos_de_peticion(operacion)["satisfaccion"]
    assert peticion["percentiles"] == [90]
    satisfaccion = _variable(
        _ejemplos_de_respuesta(operacion, "201")["satisfaccion"], "Satisfacción"
    )
    medidas = _resultados(satisfaccion, "medida")
    for clave, esperado in TABLA_44.items():
        assert medidas[clave]["valor"] == esperado, clave
    assert medidas["percentil:90"]["valor"] == "Muy alta"

    (tabla,) = _resultados(satisfaccion, "tabla_frecuencias").values()
    obtenida = [
        (
            c["etiqueta"],
            c["frecuenciaAbsoluta"],
            c["frecuenciaRelativaPresentada"],
            c["frecuenciaAbsolutaAcumulada"],
            c["frecuenciaRelativaAcumuladaPresentada"],
        )
        for c in tabla["clases"]
    ]
    assert obtenida == TABLA_43

    (caja,) = _resultados(satisfaccion, "diagrama_caja_ordinal").values()
    assert (
        caja["bigoteInferior"],
        caja["q1"],
        caja["mediana"],
        caja["q3"],
        caja["bigoteSuperior"],
    ) == (
        "Muy baja",
        "Baja",
        "Media",
        "Alta",
        "Muy alta",
    )
    # Tabla 41: media, rango y RIC de Satisfacción se rechazan.
    assert set(_resultados(satisfaccion, "no_admitida")) == {"media", "rango", "ric"}


def test_el_ejemplo_de_histograma_usa_los_intervalos_de_la_tabla_38(especificacion: Json) -> None:
    """RF-GRA-04: el histograma y la tabla de frecuencias no pueden discrepar."""
    operacion = _operacion(especificacion, "post", "/api/v1/charts")
    grafico = _ejemplos_de_respuesta(operacion, "200")["histograma_puntaje"]
    assert (grafico["tipo"], grafico["variable"], grafico["nCasos"]) == (
        "histograma",
        "Puntaje",
        24,
    )
    assert [c["etiqueta"] for c in grafico["datos"]["clases"]] == [fila[0] for fila in TABLA_38]
    assert [c["frecuenciaAbsoluta"] for c in grafico["datos"]["clases"]] == [
        fila[2] for fila in TABLA_38
    ]
    assert grafico["descripcionAlternativa"]


def test_el_ejemplo_de_normalidad_reproduce_el_anexo_b9(especificacion: Json) -> None:
    """Con 24 datos el acta recomienda Shapiro-Wilk, que rechaza la normalidad: p < 0.05."""
    operacion = _operacion(especificacion, "post", "/api/v1/normality")
    (variable,) = _ejemplos_de_respuesta(operacion, "200")["puntaje_tres_pruebas"]["variables"]
    resultados = {resultado["prueba"]: resultado for resultado in variable["resultados"]}
    assert set(resultados) == set(ANEXO_B9_PUNTAJE)
    for prueba, (estadistico, valor_p) in ANEXO_B9_PUNTAJE.items():
        assert resultados[prueba]["estadistico"] == pytest.approx(estadistico, rel=1e-12)
        assert resultados[prueba]["valorP"] == pytest.approx(valor_p, rel=1e-12)
        assert resultados[prueba]["explicacion"]["referencia"]
    assert variable["pruebasRecomendadas"] == ["shapiro_wilk"]
    assert resultados["shapiro_wilk"]["rechazaNormalidad"] is True
    assert resultados["anderson_darling"]["rechazaNormalidad"] is False


def test_los_ejemplos_de_muestreo_son_los_cinco_casos_de_la_tabla_40(especificacion: Json) -> None:
    operacion = _operacion(especificacion, "post", "/api/v1/sample-size")
    assert _ejemplos_de_peticion(operacion) == TABLA_40_PETICIONES
    respuestas = _ejemplos_de_respuesta(operacion, "200")
    for caso, (sin_redondear, exigido) in TABLA_40_TAMANOS.items():
        resultado = respuestas[caso]
        assert resultado["caso"] == caso
        assert _cerca(resultado["nSinRedondear"], sin_redondear), caso
        assert resultado["n"] == exigido
        assert _cerca(resultado["z"], Z_95)
        assert resultado["fcpAplicado"] is (caso in {"M-2", "M-4"})
    assert respuestas["M-5"]["caso"] == "M-5"
    assert _cerca(respuestas["M-5"]["margenError"], 0.050009)


def test_el_ejemplo_del_catalogo_declara_escalas_formula_y_referencia(especificacion: Json) -> None:
    operacion = _operacion(especificacion, "get", "/api/v1/catalog")
    catalogo = _ejemplos_de_respuesta(operacion, "200")["catalogo"]
    medidas = {m["clave"]: m for m in catalogo["medidas"]}
    assert medidas["media"]["escalasAdmitidas"] == ["metrica"]
    assert medidas["mediana"]["escalasAdmitidas"] == ["metrica", "ordinal"]
    assert medidas["moda"]["escalasAdmitidas"] == ["metrica", "ordinal", "nominal"]
    for medida in medidas.values():
        assert medida["nombre"] and medida["formulaLatex"] and medida["referencia"]
    assert {g["tipo"] for g in catalogo["graficos"]} == {
        "histograma",
        "barras",
        "caja",
        "lineas",
        "pastel",
    }


# ─────────────────────────── contrato revisado ───────────────────────────


def test_la_especificacion_publicada_coincide_con_la_version_revisada(
    especificacion: Json, raiz_repositorio: Path
) -> None:
    """El contrato no cambia sin que se vea: ``contratos/openapi-v1.json`` es la versión revisada.

    Si esta prueba falla tras un cambio deliberado, revise la diferencia y regenere el
    archivo con ``python tasks.py contrato``.
    """
    revisada = json.loads(
        (raiz_repositorio / "contratos" / "openapi-v1.json").read_text(encoding="utf-8")
    )
    assert especificacion == revisada
