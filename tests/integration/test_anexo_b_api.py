"""Anexo B entero a través de la interfaz de programación (E-16, criterio 3 del apartado 7.4).

Es el criterio de salida de la Fase 2 (apartado 8.1): «El juego de validación del Anexo B se
ejecuta íntegramente por la interfaz de programación con los valores esperados». Cada prueba
carga los datos con ``POST /api/v1/datasets``, pide lo que el anexo comprueba y compara la
respuesta con la tabla correspondiente:

- B.2, Tabla 36: las medidas de Puntaje, con el convenio por defecto y con los alternativos;
- B.3, Tabla 37: el diagrama de caja, en el análisis y en el gráfico;
- B.4, Tabla 38: la tabla de frecuencias de Puntaje, en el análisis y en el histograma;
- B.5, Tabla 39: la de Facultad, con el ajuste por redondeo de RF-FRE-07;
- B.6, Tabla 40: los cinco casos de muestreo;
- B.7, Tabla 41: los nueve casos negativos;
- B.8, Tablas 43 y 44: la variable ordinal Satisfacción;
- B.9, Tabla 45: las tres pruebas de normalidad sobre Puntaje y dos conjuntos del NIST (ERS v1.8).

El E-16 nombra las Tablas 36 a 40; el criterio 3 dice «el juego de datos del Anexo B», y el
anexo incluye desde la v1.1 los casos negativos y el conjunto ordinal. Se comprueban todos.

**Tolerancia**: el sexto decimal, la que fija el Anexo B, sin relajarla. Las frecuencias
relativas se comparan con los cuatro decimales con que las presentan las Tablas 38, 39 y 43.

**La Tabla 36 entera**: desde el motor 1.1.0 se comprueban también la asimetría (−1.098989) y
la curtosis (2.388923), de prioridad C (Anexo A.7), que antes la interfaz rechazaba pedir.

Los datos y los valores se transcriben de la ERS v1.3, sin importarlos de la aplicación.
Contra la instancia efímera de MongoDB de ``tests/conftest.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation"))

from nist import leer

pytestmark = pytest.mark.integration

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

Json = dict[str, Any]

# ─────────────────────────── Anexo B, transcrito de la ERS v1.3 ───────────────────────────

# Tabla 35.
PUNTAJE = [62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67]  # fmt: skip
FACULTAD = [
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
]  # fmt: skip

# Tabla 36, con el convenio por defecto: muestral (n − 1) y cuartiles de tipo 7.
TABLA_36: dict[str, float | list[float]] = {
    "n": 24, "n_omitido": 0, "suma": 1779, "media": 74.125000, "mediana": 73.500000,
    "moda": [68], "varianza": 175.418478, "desv_tipica": 13.244564, "minimo": 32,
    "maximo": 95, "rango": 63, "q1": 68.000000, "q2": 73.500000, "q3": 83.500000,
    "ric": 15.500000, "cv": 17.867877, "error_tipico": 2.703535,
    "asimetria": -1.098989, "curtosis": 2.388923,
}  # fmt: skip
# Tabla 36, convenios alternativos.
TABLA_36_POBLACIONAL = {"varianza": 168.109375, "desv_tipica": 12.965700}
TABLA_36_TIPO_6 = {"q1": 68.000000, "q3": 84.500000, "ric": 16.500000}
# Anexo A.7: la asimetría y la curtosis usan siempre el estimador sesgado, sea cual sea la base.
TABLA_36_FORMA = {"asimetria": -1.098989, "curtosis": 2.388923}

# Tabla 37 (tipo 7, factor 1.5).
TABLA_37 = {
    "valladoInferior": 44.750000, "valladoSuperior": 106.750000,
    "bigoteInferior": 59, "bigoteSuperior": 95, "atipicos": [32],
}  # fmt: skip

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

# Tabla 40.
M1 = {"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}  # fmt: skip
M3 = {"calculo": "tamano_muestra", "parametro": "media", "nivelConfianza": 0.95, "margenError": 2, "desviacionTipica": 15}  # fmt: skip
TABLA_40 = {
    "M-1": (M1, 384.145882, 385),
    "M-2": ({**M1, "tamanoPoblacion": 8500}, 367.576987, 368),
    "M-3": (M3, 216.082059, 217),
    "M-4": ({**M3, "tamanoPoblacion": 8500}, 210.749306, 211),
}
TABLA_40_M5 = ({"calculo": "margen_error", "parametro": "proporcion", "nivelConfianza": 0.95, "tamanoMuestra": 384, "proporcion": 0.5}, 0.050009, "5.0009 %")  # fmt: skip
Z_95 = 1.959964

# Tabla 42.
SATISFACCION = ["Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja", "Media", "Alta", "Baja", "Muy alta", "Media", "Alta"]  # fmt: skip
ORDEN = ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]

# Tabla 43.
TABLA_43 = [
    ("Muy baja", 1, "0.0833", 1, "0.0833"),
    ("Baja", 2, "0.1667", 3, "0.2500"),
    ("Media", 3, "0.2500", 6, "0.5000"),
    ("Alta", 4, "0.3333", 10, "0.8333"),
    ("Muy alta", 2, "0.1667", 12, "1.0000"),
]

# Tabla 44.
TABLA_44: dict[str, object] = {
    "n": 12, "n_omitido": 1, "moda": ["Alta"], "minimo": "Muy baja", "maximo": "Muy alta",
    "q1": "Baja", "mediana": "Media", "q3": "Alta", "percentil:90": "Muy alta",
}  # fmt: skip
TABLA_44_CAJA = {"bigoteInferior": "Muy baja", "bigoteSuperior": "Muy alta"}


# ─────────────────────────── utilidades ───────────────────────────


@pytest.fixture
def api(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base}
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        yield cliente


def _seis(valor: object) -> object:
    """El valor redondeado al sexto decimal, el criterio del Anexo B."""
    if isinstance(valor, list):
        return [_seis(v) for v in valor]
    if isinstance(valor, int | float) and not isinstance(valor, bool):
        return round(float(valor), 6)
    return valor


def _cargar(api: TestClient, nombre: str, columnas: list[Json], filas: list[list[object]]) -> str:
    respuesta = api.post(
        "/api/v1/datasets", json={"nombre": nombre, "columnas": columnas, "filas": filas}
    )
    assert respuesta.status_code == 201, respuesta.text
    identificador: str = respuesta.json()["id"]
    return identificador


def _anexo_b1(api: TestClient) -> str:
    """Tabla 35, sin declarar escalas: Puntaje se infiere métrica y Facultad nominal."""
    filas: list[list[object]] = [[p, f] for p, f in zip(PUNTAJE, FACULTAD, strict=True)]
    return _cargar(api, "Anexo B.1", [{"nombre": "Puntaje"}, {"nombre": "Facultad"}], filas)


def _anexo_b8(api: TestClient) -> str:
    """Tabla 42: la escala ordinal y su orden se declaran (RF-TIP-03)."""
    columna = {"nombre": "Satisfacción", "escala": "ordinal", "categorias": ORDEN}
    return _cargar(api, "Anexo B.8", [columna], [[s] for s in SATISFACCION])


def _analizar(
    api: TestClient, conjunto: str, variable: str, medidas: list[str], **campos: Any
) -> dict[str, Json]:
    cuerpo = {"conjuntoId": conjunto, "variables": [variable], "medidas": medidas, **campos}
    respuesta = api.post("/api/v1/analyses", json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    (resultado,) = respuesta.json()["variables"]
    return {
        r["clave"] if r.get("orden") is None else f"{r['clave']}:{r['orden']:g}": r
        for r in resultado["resultados"]
    }


def _grafico(api: TestClient, conjunto: str, **campos: Any) -> Any:
    return api.post("/api/v1/charts", json={"conjuntoId": conjunto, **campos})


def _filas(tabla: Json, *, con_marca: bool) -> list[tuple[object, ...]]:
    return [
        (
            c["etiqueta"],
            *([c["marcaClase"]] if con_marca else []),
            c["frecuenciaAbsoluta"],
            c["frecuenciaRelativaPresentada"],
            c["frecuenciaAbsolutaAcumulada"],
            c["frecuenciaRelativaAcumuladaPresentada"],
        )
        for c in tabla["clases"]
    ]


def _unico_detalle(respuesta: Any) -> Json:
    assert respuesta.status_code == 422, respuesta.text
    (detalle,) = respuesta.json()["detalles"]
    return dict(detalle)


# ─────────────────────────── B.2 a B.5 ───────────────────────────


def test_b2_medidas_descriptivas_de_puntaje_tabla_36(api: TestClient) -> None:
    conjunto = _anexo_b1(api)
    medidas = _analizar(api, conjunto, "Puntaje", list(TABLA_36))
    for clave, esperado in TABLA_36.items():
        resultado = medidas[clave]
        assert resultado["tipo"] == "medida", (clave, resultado)
        assert _seis(resultado["valor"]) == _seis(esperado), (clave, resultado["valor"])
        assert resultado["explicacion"]["formulaLatex"] and resultado["explicacion"]["sustitucion"]
    # RF-CAL-10: el 32 es atípico con 1.5 × RIC (Tabla 37), y la media lo advierte sin dejar de
    # calcularse; la mediana, que no es sensible a los extremos, no.
    assert any(
        "1 valor atípico" in aviso and "1.5 × RIC" in aviso
        for aviso in medidas["media"]["advertencias"]
    )
    assert medidas["mediana"]["advertencias"] == []

    poblacional = _analizar(
        api,
        conjunto,
        "Puntaje",
        list(TABLA_36_POBLACIONAL),
        opciones={"baseVarianza": "poblacional"},
    )
    for clave, esperado in TABLA_36_POBLACIONAL.items():
        assert _seis(poblacional[clave]["valor"]) == esperado, clave

    tipo_6 = _analizar(api, conjunto, "Puntaje", list(TABLA_36_TIPO_6), opciones={"tipoCuartil": 6})
    for clave, esperado in TABLA_36_TIPO_6.items():
        assert _seis(tipo_6[clave]["valor"]) == esperado, clave

    # Prioridad C, por la API: el mismo valor con la base poblacional, y el convenio lo dice.
    forma = _analizar(
        api, conjunto, "Puntaje", list(TABLA_36_FORMA), opciones={"baseVarianza": "poblacional"}
    )
    for clave, esperado in TABLA_36_FORMA.items():
        assert forma[clave]["tipo"] == "medida", (clave, forma[clave])
        assert _seis(forma[clave]["valor"]) == esperado, clave
        assert "sesgado" in forma[clave]["explicacion"]["convenio"], clave
    # Y a una variable nominal no se le calculan: la matriz las rechaza con su motivo.
    rechazadas = _analizar(api, conjunto, "Facultad", list(TABLA_36_FORMA))
    assert {r["tipo"] for r in rechazadas.values()} == {"no_admitida"}


def test_b3_diagrama_de_caja_de_puntaje_tabla_37(api: TestClient) -> None:
    conjunto = _anexo_b1(api)
    caja = _analizar(api, conjunto, "Puntaje", ["diagrama_caja"])["diagrama_caja"]
    assert caja["tipo"] == "diagrama_caja"
    for campo, esperado in TABLA_37.items():
        assert _seis(caja[campo]) == _seis(esperado), campo

    grafico = _grafico(api, conjunto, variable="Puntaje", tipo="caja")
    assert grafico.status_code == 200, grafico.text
    assert grafico.json()["datos"] == caja


def test_b4_tabla_de_frecuencias_de_puntaje_tabla_38(api: TestClient) -> None:
    conjunto = _anexo_b1(api)
    tabla = _analizar(api, conjunto, "Puntaje", ["tabla_frecuencias"])["tabla_frecuencias"]
    assert _filas(tabla, con_marca=True) == TABLA_38
    assert (tabla["amplitud"], tabla["limiteInferior"], tabla["totalRelativoPresentado"]) == (
        15,
        30,
        "1.0000",
    )

    histograma = _grafico(api, conjunto, variable="Puntaje", tipo="histograma")
    assert histograma.status_code == 200, histograma.text
    assert histograma.json()["datos"] == tabla  # RF-GRA-04


def test_b5_tabla_de_frecuencias_de_facultad_tabla_39(api: TestClient) -> None:
    conjunto = _anexo_b1(api)
    medidas = _analizar(api, conjunto, "Facultad", ["n", "moda", "tabla_frecuencias"])
    assert (medidas["n"]["valor"], medidas["moda"]["valor"]) == (24, ["Administración"])
    tabla = medidas["tabla_frecuencias"]
    assert _filas(tabla, con_marca=False) == TABLA_39
    # RF-FRE-07: las relativas redondeadas suman 0.9999; el total se presenta como 1.0000.
    assert tabla["totalRelativoPresentado"] == "1.0000"
    assert tabla["notaRedondeo"] is not None and "0.9999" in tabla["notaRedondeo"]

    rechazadas = _analizar(
        api, conjunto, "Facultad", ["media", "mediana", "q1", "q3", "desv_tipica"]
    )
    assert {r["tipo"] for r in rechazadas.values()} == {"no_admitida"}


# ─────────────────────────── B.6 ───────────────────────────


def test_b6_tamano_de_muestra_tabla_40(api: TestClient) -> None:
    for caso, (peticion, sin_redondear, exigido) in TABLA_40.items():
        respuesta = api.post("/api/v1/sample-size", json=peticion)
        assert respuesta.status_code == 200, respuesta.text
        cuerpo = respuesta.json()
        assert (cuerpo["caso"], cuerpo["n"]) == (caso, exigido)
        assert _seis(cuerpo["nSinRedondear"]) == sin_redondear, caso
        assert _seis(cuerpo["z"]) == Z_95, caso
        assert cuerpo["fcpAplicado"] is (caso in {"M-2", "M-4"})
    # INV-10: el tamaño corregido por población finita es menor que el no corregido.
    assert TABLA_40["M-2"][2] < TABLA_40["M-1"][2] and TABLA_40["M-4"][2] < TABLA_40["M-3"][2]

    peticion, margen, porcentaje = TABLA_40_M5
    cuerpo = api.post("/api/v1/sample-size", json=peticion).json()
    assert (cuerpo["caso"], _seis(cuerpo["margenError"])) == ("M-5", margen)
    assert f"({porcentaje})" in cuerpo["explicacion"]["sustitucion"]


# ─────────────────────────── B.7 ───────────────────────────


def test_b7_casos_negativos_tabla_41(api: TestClient) -> None:
    """Un rechazo explicado, nunca un número."""
    b1 = _anexo_b1(api)
    b8 = _anexo_b8(api)

    # 1. Media de la variable Facultad.
    media = _analizar(api, b1, "Facultad", ["media"])["media"]
    assert (media["tipo"], media["escalasAdmitidas"]) == ("no_admitida", ["metrica"])
    assert "exige escala métrica" in media["motivo"] and "«Facultad» es nominal" in media["motivo"]
    assert "valor" not in media

    # 2. Gráfico de pastel de Puntaje sin agrupar: rechazo, con oferta de agrupar.
    pastel = _unico_detalle(_grafico(api, b1, variable="Puntaje", tipo="pastel"))
    assert (pastel["ubicacion"], pastel["tipo"]) == (
        ["body", "agruparEnIntervalos"],
        "agrupacion_requerida",
    )
    assert "intervalos" in pastel["mensaje"]
    assert (
        _grafico(api, b1, variable="Puntaje", tipo="pastel", agruparEnIntervalos=True).status_code
        == 200
    )

    # 3. Histograma de Facultad.
    histograma = _unico_detalle(_grafico(api, b1, variable="Facultad", tipo="histograma"))
    assert (
        histograma["tipo"] == "grafico_no_admitido"
        and "exige escala métrica" in histograma["mensaje"]
    )

    # 4. Diagrama de caja de Facultad. La Tabla 41 dice «Exige escala métrica u ordinal» desde la
    # v1.4 (errata E-5), como la Tabla 18 desde la v1.1: el motivo nombra las dos.
    caja = _unico_detalle(_grafico(api, b1, variable="Facultad", tipo="caja"))
    assert caja["tipo"] == "grafico_no_admitido" and "«Facultad» es nominal" in caja["mensaje"]
    assert (
        _analizar(api, b1, "Facultad", ["diagrama_caja"])["diagrama_caja"]["tipo"] == "no_admitida"
    )

    # 5. Gráfico de líneas sin indicar el criterio de orden.
    lineas = _unico_detalle(_grafico(api, b1, variable="Puntaje", tipo="lineas"))
    assert (lineas["ubicacion"], lineas["tipo"]) == (
        ["body", "criterioOrden"],
        "criterio_orden_requerido",
    )

    # 6. Varianza muestral de un conjunto con una sola observación; la poblacional vale 0.
    uno = _cargar(api, "Una observación", [{"nombre": "X"}], [[7]])
    muestral = _analizar(api, uno, "X", ["varianza"])["varianza"]
    assert muestral["tipo"] == "no_calculable" and "n ≥ 2" in muestral["motivo"]
    poblacional = _analizar(api, uno, "X", ["varianza"], opciones={"baseVarianza": "poblacional"})
    assert poblacional["varianza"]["valor"] == 0

    # 7. Coeficiente de variación con media igual a cero: sin división por cero.
    cero = _cargar(api, "Media cero", [{"nombre": "X"}], [[-1], [1]])
    cv = _analizar(api, cero, "X", ["cv"])["cv"]
    assert cv["tipo"] == "no_calculable" and "valor" not in cv and "cero" in cv["motivo"]

    # 8. Tamaño de muestra con margen de error igual a 0: el rango admisible.
    margen = _unico_detalle(api.post("/api/v1/sample-size", json={**M1, "margenError": 0}))
    assert (margen["ubicacion"], margen["tipo"]) == (["body", "margenError"], "fuera_de_rango")
    assert margen["mensaje"] == "Debe estar entre 0 y 1, sin incluirlos."

    # 9. Media, rango y RIC de Satisfacción; el diagrama de caja sí se genera, sin vallados.
    ordinales = _analizar(api, b8, "Satisfacción", ["media", "rango", "ric", "diagrama_caja"])
    assert [ordinales[c]["tipo"] for c in ("media", "rango", "ric")] == ["no_admitida"] * 3
    assert ordinales["diagrama_caja"]["tipo"] == "diagrama_caja_ordinal"
    grafico = _grafico(api, b8, variable="Satisfacción", tipo="caja")
    assert grafico.status_code == 200, grafico.text
    assert "valladoInferior" not in grafico.json()["datos"]
    assert grafico.json()["advertencias"]


# ─────────────────────────── B.8 ───────────────────────────


def test_b8_variable_ordinal_tablas_43_y_44(api: TestClient) -> None:
    conjunto = _anexo_b8(api)
    claves = ["n", "n_omitido", "moda", "minimo", "maximo", "q1", "mediana", "q3", "percentil", "tabla_frecuencias", "diagrama_caja"]  # fmt: skip
    medidas = _analizar(api, conjunto, "Satisfacción", claves, percentiles=[90])

    for clave, esperado in TABLA_44.items():
        assert medidas[clave]["tipo"] == "medida", clave
        assert medidas[clave]["valor"] == esperado, clave

    assert _filas(medidas["tabla_frecuencias"], con_marca=False) == TABLA_43

    caja = medidas["diagrama_caja"]
    assert caja["tipo"] == "diagrama_caja_ordinal"
    assert (caja["q1"], caja["mediana"], caja["q3"]) == ("Baja", "Media", "Alta")
    for campo, esperado in TABLA_44_CAJA.items():
        assert caja[campo] == esperado, campo
    # «Caja: valores atípicos — No se calculan»: la caja ordinal no los tiene.
    assert "atipicos" not in caja and "valladoInferior" not in caja


# ─────────────────────────── B.9 (ERS v1.8) ───────────────────────────

# Tabla 45: estadístico, valor p y si se rechaza la normalidad con α = 0.05, de cada prueba.
TABLA_45 = {
    "Puntaje (Tabla 35)": {
        "shapiro_wilk": (0.916482, 0.048860, True),
        "anderson_darling": (0.445520, 0.259445, False),
        "kolmogorov_smirnov": (0.128637, 0.384232, False),
    },
    "Mavro (NIST)": {
        "shapiro_wilk": (0.900797, 0.000511, True),
        "anderson_darling": (1.668465, 0.000241, True),
        "kolmogorov_smirnov": (0.144601, 0.010646, True),
    },
    "Michelso (NIST)": {
        "shapiro_wilk": (0.988074, 0.513704, False),
        "anderson_darling": (0.460764, 0.254957, False),
        "kolmogorov_smirnov": (0.083424, 0.082890, False),
    },
}
TABLA_45_RECOMENDADAS = {
    "Puntaje (Tabla 35)": ["shapiro_wilk"],
    "Mavro (NIST)": ["anderson_darling"],
    "Michelso (NIST)": ["anderson_darling", "kolmogorov_smirnov"],
}


def test_b9_pruebas_de_normalidad_tabla_45(api: TestClient) -> None:
    """Los tres conjuntos se cargan por la interfaz; los del NIST, leídos de sus archivos."""
    datos: dict[str, list[float]] = {
        "Puntaje (Tabla 35)": [float(p) for p in PUNTAJE],
        "Mavro (NIST)": list(leer("Mavro").datos),
        "Michelso (NIST)": list(leer("Michelso").datos),
    }
    for nombre, valores in datos.items():
        conjunto = _cargar(api, nombre, [{"nombre": "X"}], [[v] for v in valores])
        respuesta = api.post(
            "/api/v1/normality",
            json={"conjuntoId": conjunto, "variables": ["X"], "pruebas": list(TABLA_45[nombre])},
        )
        assert respuesta.status_code == 200, respuesta.text
        (variable,) = respuesta.json()["variables"]
        assert variable["pruebasRecomendadas"] == TABLA_45_RECOMENDADAS[nombre], nombre
        for resultado in variable["resultados"]:
            estadistico, valor_p, rechaza = TABLA_45[nombre][resultado["prueba"]]
            obtenido = (_seis(resultado["estadistico"]), _seis(resultado["valorP"]))
            assert obtenido == (estadistico, valor_p), (nombre, resultado["prueba"])
            assert resultado["rechazaNormalidad"] is rechaza, (nombre, resultado["prueba"])
    # El primer cuantil teórico del gráfico Q-Q del Puntaje.
    conjunto = _anexo_b1(api)
    respuesta = api.post(
        "/api/v1/normality",
        json={"conjuntoId": conjunto, "variables": ["Puntaje"], "pruebas": ["shapiro_wilk"]},
    )
    assert _seis(respuesta.json()["variables"][0]["qq"]["teoricos"][0]) == -2.036834
