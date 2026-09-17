"""Las piezas de la prueba de rendimiento que no necesitan un despliegue (scripts/rendimiento.py).

La prueba de rendimiento es la evidencia del criterio de aceptación 6 (apartado 7.4): si su
percentil estuviera mal calculado, o si atribuyera a una petición el tiempo de otra, el informe
diría que se cumple la Tabla 21 sin saberlo. Esto es lo que se comprueba aquí; la medida en sí
necesita el despliegue y no es una prueba automática.

Escritas antes que la implementación.
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from rendimiento import (
    MIB,
    TABLE_21,
    MemoryWatch,
    Target,
    app_durations,
    error_kind,
    percentile,
    proxy_durations,
    robustness,
    survey_file,
    verdict,
)

# ─────────────────────────────── el percentil ───────────────────────────────


def test_el_percentil_95_de_veinte_medidas_es_la_decimonovena() -> None:
    """Por rango más cercano: el menor valor que deja al menos el 95 % de las medidas a su
    altura o por debajo. Siempre es un valor medido, sin interpolar."""
    medidas = [float(v) for v in range(20, 0, -1)]
    assert percentile(medidas, 95) == 19.0


@pytest.mark.parametrize(
    ("n", "esperado"), [(1, 1.0), (10, 10.0), (100, 95.0), (200, 190.0), (400, 380.0)]
)
def test_el_percentil_95_por_rango_mas_cercano(n: int, esperado: float) -> None:
    assert percentile([float(v) for v in range(1, n + 1)], 95) == esperado


def test_el_percentil_100_es_el_maximo() -> None:
    assert percentile([3.0, 9.0, 1.0], 100) == 9.0


def test_sin_medidas_no_hay_percentil() -> None:
    with pytest.raises(ValueError, match="sin medidas"):
        percentile([], 95)


# ─────────────────────────────── los registros ───────────────────────────────


def test_los_tiempos_de_la_aplicacion_salen_de_su_linea_de_acceso() -> None:
    """Solo las líneas «peticion», con su identificador de correlación y su duración."""
    lineas = [
        "INFO:     Started server process [1]",
        '{"request_id": "a1", "method": "POST", "route": "/api/v1/analyses", "status": 201, '
        '"duration_ms": 212.5, "event": "peticion", "level": "info"}',
        '{"request_id": "a1", "event": "analisis_registrado", "variables": 1}',
        '{"request_id": "b2", "status": 200, "duration_ms": 3, "event": "peticion"}',
        '{"event": "peticion", "duration_ms": 9}',
        "[1, 2, 3]",
        "",
    ]
    assert app_durations(lineas) == {"a1": 212.5, "b2": 3.0}


def test_los_tiempos_del_proxy_salen_de_su_registro_en_milisegundos() -> None:
    lineas = [
        '{"event":"proxy","request_id":"a1","status":201,"duration_s":0.215,"upstream_s":"0.212"}',
        '{"event":"proxy","request_id":"b2","status":413,"duration_s":0.001,"upstream_s":""}',
        "/docker-entrypoint.sh: Launching /docker-entrypoint.d/20-envsubst-on-templates.sh",
    ]
    assert proxy_durations(lineas) == {"a1": 215.0, "b2": 1.0}


# ─────────────────────────────── el archivo de 10 MB ───────────────────────────────


def test_el_archivo_de_la_encuesta_ocupa_exactamente_lo_pedido() -> None:
    """La Tabla 21 pide importar un archivo de 10 MB: el de la prueba ocupa justo el límite."""
    contenido = survey_file(300_000, seed=7)
    assert len(contenido) == 300_000


def test_el_archivo_de_la_encuesta_es_un_csv_valido_y_rectangular() -> None:
    contenido = survey_file(300_000, seed=7)
    filas = list(csv.reader(io.StringIO(contenido.decode("utf-8"))))
    encabezado, datos = filas[0], filas[1:]
    assert len(encabezado) == len(set(encabezado)) <= 50
    assert all(len(fila) == len(encabezado) for fila in datos)
    columna = encabezado.index("Puntaje")
    assert all(0.0 <= float(fila[columna]) <= 100.0 for fila in datos)


def test_el_archivo_de_10_mb_cabe_en_los_limites_de_filas_y_columnas() -> None:
    """RNF-REN-02: si tuviera más de 100 000 filas, la importación lo rechazaría y lo medido
    sería un rechazo, no una importación."""
    contenido = survey_file(10 * 1024 * 1024, seed=2026)
    lineas = contenido.splitlines()
    filas = len(lineas) - 1
    columnas = lineas[0].count(b",") + 1
    assert filas <= 100_000
    assert columnas <= 50


def test_el_archivo_de_la_encuesta_se_repite_con_la_misma_semilla() -> None:
    assert survey_file(50_000, seed=3) == survey_file(50_000, seed=3)


# ─────────────────────────────── el veredicto ───────────────────────────────


OBJETIVO = Target("medidas_10k", "Cálculo de medidas", "10 000 filas", 300.0, 1000.0)


@pytest.mark.parametrize(
    ("p95", "maximo", "esperado"),
    [
        (300.0, 1000.0, "cumple"),
        (120.0, 400.0, "cumple"),
        (301.0, 900.0, "no cumple el p95"),
        (250.0, 1000.5, "supera el máximo"),
        (400.0, 2000.0, "no cumple el p95 y supera el máximo"),
    ],
)
def test_el_veredicto_exige_el_p95_y_el_maximo(p95: float, maximo: float, esperado: str) -> None:
    assert verdict(OBJETIVO, p95, maximo) == esperado


def test_estan_las_ocho_filas_de_la_tabla_21() -> None:
    assert [(o.p95_ms, o.max_ms) for o in TABLE_21] == [
        (300, 1000),
        (1500, 4000),
        (500, 2000),
        (1500, 4000),
        (5000, 15000),
        (3000, 8000),
        (50, 200),
        (2000, 4000),
    ]
    assert len({o.key for o in TABLE_21}) == 8


# ─────────────────────────────── la robustez en el peor caso ───────────────────────────────


@pytest.mark.parametrize(
    ("estado", "cuerpo", "esperado"),
    [
        (503, '{"codigo":"servidor_ocupado","mensaje":"…","detalles":[]}', "503 servidor_ocupado"),
        (503, '{"codigo":"imagenes_no_disponibles","mensaje":"…"}', "503 imagenes_no_disponibles"),
        (500, "Internal Server Error", "500 sin mensaje"),
        (502, "<html><head><title>502 Bad Gateway</title></head></html>", "502 sin mensaje"),
        (503, '{"mensaje": "sin código"}', "503 sin mensaje"),
    ],
)
def test_cada_error_se_clasifica_por_su_codigo(estado: int, cuerpo: str, esperado: str) -> None:
    assert error_kind(estado, cuerpo.encode()) == esperado


def test_sin_respuesta_tambien_es_un_error() -> None:
    assert error_kind(None, b"") == "sin respuesta"


def test_resiste_si_no_muere_nada_y_todo_error_lleva_su_mensaje() -> None:
    """La prueba de robustez del peor caso (decisión del 16 de septiembre de 2026): la
    aplicación no se reinicia, no muere ningún proceso por memoria y lo que no puede atender lo
    rechaza con una negativa explicada."""
    errores = {"503 servidor_ocupado": 12, "503 imagenes_no_disponibles": 2}
    assert robustness(errores, restarts=0, oom_kills=0) == "resiste"


@pytest.mark.parametrize(
    ("errores", "reinicios", "muertes", "esperado"),
    [
        ({}, 1, 0, "no resiste: 1 reinicios"),
        ({}, 0, 3, "no resiste: 3 muertes por memoria"),
        ({"500 sin mensaje": 4}, 0, 0, "no resiste: 4 errores sin mensaje"),
        ({"sin respuesta": 2, "502 sin mensaje": 1}, 0, 0, "no resiste: 3 errores sin mensaje"),
        (
            {"500 sin mensaje": 1},
            2,
            1,
            "no resiste: 2 reinicios, 1 muertes por memoria, 1 errores sin mensaje",
        ),
    ],
)
def test_no_resiste_si_algo_muere_o_falla_sin_explicarse(
    errores: dict[str, int], reinicios: int, muertes: int, esperado: str
) -> None:
    assert robustness(errores, restarts=reinicios, oom_kills=muertes) == esperado


# ─────────────────────────────── la memoria ───────────────────────────────


def test_la_vigilancia_de_memoria_apunta_tambien_el_intercambio() -> None:
    """Medido en el despliegue: al llegar al límite de 1 GB, el contenedor no muere, intercambia,
    y llegó a tener 466 MB fuera de la memoria. Una medida que no lo viera daría por buena una
    memoria que ya no cabe en el límite, y unos tiempos que el intercambio empeora."""
    vigilancia = MemoryWatch("app")
    for linea in ("1048576000", "anon 524288000", "shmem 10485760", "swap 209715200"):
        vigilancia._consume(linea)
    vigilancia._consume("swap 104857600")
    assert vigilancia.container_peak_mb == 1048576000 / MIB
    assert vigilancia.unreclaimable_peak_mb == 510
    assert vigilancia.swap_peak_mb == 200


# ────────────────────────── la salida en Windows ──────────────────────────


def test_el_guion_escribe_su_informe_en_utf8_aunque_la_salida_no_lo_sea() -> None:
    """El informe del peor caso lleva «→» y «·», que no existen en cp1252, la codificación con la
    que Windows abre la salida cuando no es una consola. Sin reconfigurarla, el guion muere con
    UnicodeEncodeError después de medir, y se pierde la medida entera: pasó al medir la robustez de
    la imagen 1.1.0. `comprobar_despliegue.py`, `vulnerabilidades.py` y `tasks.py` ya lo hacían."""
    fuente = (Path(__file__).resolve().parents[2] / "scripts" / "rendimiento.py").read_text(
        encoding="utf-8"
    )
    guardia = fuente[fuente.index('if __name__ == "__main__":') :]
    assert 'reconfigure(encoding="utf-8", errors="replace")' in guardia
    assert "sys.stdout" in guardia and "sys.stderr" in guardia
