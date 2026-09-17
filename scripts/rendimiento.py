"""Prueba de rendimiento del despliegue: la Tabla 21 con usuarios concurrentes (RNF-REN-01).

Es la evidencia del criterio de aceptación 6 del apartado 7.4: «Los objetivos de rendimiento de
la Tabla 21 se cumplen con 20 usuarios concurrentes sobre el dimensionamiento de la Tabla 25».
Se ejecuta contra un despliegue levantado con ``docker compose``, que ya fija los recursos de
la Tabla 25, desde la misma máquina::

    python tasks.py rendimiento     # criterio 6: sesiones con pausas
    python tasks.py robustez        # peor caso
    python scripts/rendimiento.py --base https://127.0.0.1:8443 --sesiones 10

**Dos modelos de carga.** La ERS no dice qué hacen los 20 usuarios concurrentes; lo decidió el
usuario el 16 de septiembre de 2026:

- *Sesiones con pausas* (``--sesiones``), el que juzga el criterio 6. Los 20 usuarios trabajan a
  la vez, cada uno con su propia sesión y sus propios datos: recorren en bucle las ocho
  operaciones de la Tabla 21, empezando cada uno por una distinta, con una pausa al azar de 5 a
  15 s entre una y otra.
- *Peor caso*, la prueba de robustez. Cada operación la lanzan a la vez todos los usuarios,
  varias rondas seguidas y sin pausas. No se le piden los tiempos de la Tabla 21, sino que la
  aplicación no muera, no agote la memoria y rechace con una negativa explicada lo que no puede
  atender.

Antes de medir, un usuario ejecuta cada operación una vez, para que el navegador que dibuja las
imágenes ya esté abierto.

**Qué tiempo cuenta.** El apartado 4.4 dice que los tiempos «se miden en el servidor, desde la
recepción de la petición hasta el envío de la respuesta». Es el que anota el proxy
(``$request_time``), que recibe la petición: el de la aplicación empieza cuando su bucle de
eventos la lee, y con el cálculo acaparando el proceso esa espera no la ve (medido: 13 ms en la
aplicación y 711 ms en el proxy para el mismo cálculo). Cada tiempo se atribuye a su petición
por el identificador de correlación, que el cliente lee de la cabecera ``X-Request-ID``. Se
anotan también el de la aplicación y el del cliente.

**Memoria (RNF-REN-05).** El pico del proceso de la aplicación (``VmHWM``, que se pone a cero
antes de cada operación) y el del contenedor, muestreado, más las muertes por falta de memoria
que anota el propio contenedor y sus reinicios.

**Límites (RNF-REN-02, RNF-REN-04) y bloqueo (RNF-REN-06).** Con ``--limites`` y
``--bloqueo`` se comprueban además los límites de tamaño y que un cálculo largo no deja sin
atender a los demás.

El límite de peticiones por dirección de origen (RF-API-05) cuenta a todos estos usuarios como
uno solo, porque salen de la misma máquina: el despliegue que se mide ha de levantarse con
``CE_PETICIONES_POR_MINUTO`` alto. Si la aplicación responde 429, la prueba se detiene.

Solo la biblioteca estándar. Códigos de salida: 0, todo se cumple; 1, algo no se cumple; 2, no
se ha podido medir.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import http.client
import io
import json
import math
import random
import re
import ssl
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

__all__ = [
    "TABLE_21",
    "Target",
    "app_durations",
    "error_kind",
    "percentile",
    "proxy_durations",
    "robustness",
    "survey_file",
    "verdict",
]

MIB: Final = 1024 * 1024


# ─────────────────────────────── la Tabla 21 ───────────────────────────────


@dataclass(frozen=True, slots=True)
class Target:
    """Una fila de la Tabla 21: la operación, su volumen y sus dos umbrales, en milisegundos."""

    key: str
    operation: str
    volume: str
    p95_ms: float
    max_ms: float


TABLE_21: Final = (
    Target("medidas_10k", "Conjunto completo de medidas de una variable", "10 000 filas", 300, 1000),
    Target("medidas_100k", "Conjunto completo de medidas de una variable", "100 000 filas", 1500, 4000),
    Target("grafico_10k", "Especificación de un gráfico", "10 000 filas", 500, 2000),
    Target("png_300ppp", "Gráfico en PNG a 300 ppp", "cualquiera", 1500, 4000),
    Target("importacion_10mb", "Importación y validación de un archivo", "10 MB", 5000, 15000),
    Target("pdf", "Exportación a PDF", "10 resultados y 5 gráficos", 3000, 8000),
    Target("muestra", "Cálculo del tamaño de muestra", "-", 50, 200),
    Target("pantalla", "Carga inicial de la pantalla de trabajo", "-", 2000, 4000),
)  # fmt: skip


def percentile(values: Sequence[float], p: int) -> float:
    """Percentil ``p`` por rango más cercano: el menor valor medido que deja a su altura o por
    debajo al menos el ``p`` % de las medidas. Sin interpolar: siempre es un tiempo que ocurrió.
    """
    if not values:
        raise ValueError("sin medidas no hay percentil")
    ordered = sorted(values)
    rank = max(1, (p * len(ordered) + 99) // 100)
    return ordered[rank - 1]


def verdict(target: Target, p95_ms: float, max_ms: float) -> str:
    """Se cumple una fila si el p95 no pasa del objetivo y ninguna medida pasa del máximo."""
    failures = []
    if p95_ms > target.p95_ms:
        failures.append("no cumple el p95")
    if max_ms > target.max_ms:
        failures.append("supera el máximo")
    return " y ".join(failures) if failures else "cumple"


def error_kind(status: int | None, body: bytes) -> str:
    """Cómo se clasifica un error: su estado y su código de la interfaz, si lo explica."""
    if status is None:
        return "sin respuesta"
    try:
        code = json.loads(body).get("codigo")
    except (ValueError, AttributeError):
        code = None
    return f"{status} {code}" if isinstance(code, str) and code else f"{status} sin mensaje"


def robustness(errors: Mapping[str, int], *, restarts: int, oom_kills: int) -> str:
    """El veredicto del peor caso: nada muere y todo lo que no se atiende se explica.

    Es la prueba de robustez que decidió el usuario el 16 de septiembre de 2026, junto al modelo
    de sesiones con pausas para los objetivos de la Tabla 21.
    """
    failures = []
    if restarts:
        failures.append(f"{restarts} reinicios")
    if oom_kills:
        failures.append(f"{oom_kills} muertes por memoria")
    unexplained = sum(
        count
        for kind, count in errors.items()
        if kind == "sin respuesta" or kind.endswith(" sin mensaje")
    )
    if unexplained:
        failures.append(f"{unexplained} errores sin mensaje")
    return "no resiste: " + ", ".join(failures) if failures else "resiste"


# ─────────────────────────────── los registros ───────────────────────────────


def _records(lines: Iterable[str]) -> Iterable[dict[str, Any]]:
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            yield record


def app_durations(lines: Iterable[str]) -> dict[str, float]:
    """Milisegundos de cada petición según la aplicación, por identificador de correlación."""
    return {
        record["request_id"]: float(record["duration_ms"])
        for record in _records(lines)
        if record.get("event") == "peticion"
        and isinstance(record.get("request_id"), str)
        and isinstance(record.get("duration_ms"), int | float)
    }


def proxy_durations(lines: Iterable[str]) -> dict[str, float]:
    """Milisegundos de cada petición según el proxy (``$request_time``), por identificador."""
    return {
        record["request_id"]: round(float(record["duration_s"]) * 1000, 3)
        for record in _records(lines)
        if record.get("event") == "proxy"
        and isinstance(record.get("request_id"), str)
        and isinstance(record.get("duration_s"), int | float)
    }


# ─────────────────────────────── los datos ───────────────────────────────

FACULTIES: Final = (
    "Administración", "Ciencia y Tecnología", "Derecho", "Diseño", "Filosofía", "Medicina",
)  # fmt: skip
QUESTIONS: Final = 40
SURVEY_COLUMNS: Final = (
    "Puntaje", "Edad", "Facultad", "Horas", *[f"P{i:02d}" for i in range(1, QUESTIONS + 1)], "Ingreso",
)  # fmt: skip
_HOURS: Final = SURVEY_COLUMNS.index("Horas")
_LONGEST_ROW: Final = 200
"""Cota de lo que ocupa una fila de la encuesta: ninguna llega a la mitad."""


def _survey_row(rng: random.Random) -> list[str]:
    return [
        f"{min(100.0, max(0.0, rng.gauss(70, 12))):.1f}",
        str(rng.randint(17, 65)),
        rng.choice(FACULTIES),
        f"{rng.uniform(0, 40):.2f}",
        *[str(rng.randint(1, 5)) for _ in range(QUESTIONS)],
        f"{rng.uniform(400, 4000):.2f}",
    ]


def _line(cells: Sequence[str]) -> bytes:
    return (",".join(cells) + "\n").encode()


def survey_file(size: int, *, seed: int) -> bytes:
    """Un CSV de encuesta de exactamente ``size`` bytes, con 45 columnas de tipos mezclados.

    Con 10 MB salen unas 90 000 filas, por debajo de las 100 000 de RNF-REN-02. La última fila
    completa el tamaño con ceros tras los decimales de sus horas, que no cambian el valor.
    """
    rng = random.Random(seed)
    parts = [_line(SURVEY_COLUMNS)]
    used = len(parts[0])
    while True:
        row = _line(_survey_row(rng))
        if used + len(row) + _LONGEST_ROW > size:
            break
        parts.append(row)
        used += len(row)
    last = _survey_row(rng)
    last[_HOURS] += "0" * (size - used - len(_line(last)))
    parts.append(_line(last))
    content = b"".join(parts)
    if len(content) != size:
        raise ValueError(f"el archivo ocupa {len(content)} bytes y no {size}")
    return content


DATASET_COLUMNS: Final = ("Puntaje", "Edad", "Facultad", "Horas")


def dataset_rows(n: int, seed: int) -> list[list[float | int | str]]:
    """Filas de un conjunto de cuatro variables: dos métricas, una discreta y una nominal."""
    rng = random.Random(seed)
    return [
        [
            round(min(100.0, max(0.0, rng.gauss(70, 12))), 1),
            rng.randint(17, 65),
            rng.choice(FACULTIES),
            round(rng.uniform(0, 40), 2),
        ]
        for _ in range(n)
    ]


def likert_file(rows: int, columns: int, *, seed: int) -> bytes:
    """Respuestas de 1 a 5: con 100 000 × 50, el conjunto más grande que cabe en 10 MB."""
    rng = random.Random(seed)
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([f"P{i:02d}" for i in range(1, columns + 1)])
    for _ in range(rows):
        writer.writerow([rng.randint(1, 5) for _ in range(columns)])
    return output.getvalue().encode()


# ─────────────────────────────── el cliente ───────────────────────────────


class RateLimitedError(RuntimeError):
    """La aplicación ha aplicado RF-API-05: la medida no vale."""


class OperationError(RuntimeError):
    """Una operación no ha dado la respuesta que se esperaba de ella."""

    def __init__(self, message: str, *, status: int, body: bytes = b"") -> None:
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass(slots=True)
class Reply:
    status: int
    request_id: str
    seconds: float
    body: bytes
    content_type: str

    def json(self) -> Any:
        return json.loads(self.body)


class User:
    """Un usuario con su conexión persistente, como un navegador, y su cookie de sesión."""

    def __init__(self, number: int, base: str, context: ssl.SSLContext | None) -> None:
        parts = urlsplit(base)
        self.number = number
        self._https = parts.scheme == "https"
        self._host = parts.hostname or "127.0.0.1"
        self._port = parts.port
        self._context = context
        self._connection: http.client.HTTPConnection | None = None
        self._cookies: dict[str, str] = {}
        self.data: dict[str, Any] = {}

    def _connect(self) -> http.client.HTTPConnection:
        if self._https:
            return http.client.HTTPSConnection(
                self._host, self._port, timeout=300, context=self._context
            )
        return http.client.HTTPConnection(self._host, self._port, timeout=300)

    def request(
        self, method: str, path: str, body: bytes | None = None, content_type: str | None = None
    ) -> Reply:
        headers = {"Accept": "*/*"}
        if content_type is not None:
            headers["Content-Type"] = content_type
        if self._cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
        for attempt in (1, 2):
            connection = self._connection or self._connect()
            self._connection = connection
            start = time.perf_counter()
            try:
                connection.request(method, path, body=body, headers=headers)
                response = connection.getresponse()
                content = response.read()
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                # Una conexión persistente que el proxy ya había cerrado: se abre otra.
                connection.close()
                self._connection = None
                if attempt == 2:
                    raise
                continue
            seconds = time.perf_counter() - start
            break
        for cookie in response.headers.get_all("Set-Cookie") or []:
            name, _, rest = cookie.partition("=")
            if "max-age=0" in cookie.lower():
                self._cookies.pop(name, None)
            else:
                self._cookies[name] = rest.split(";", 1)[0]
        if response.status == 429:
            raise RateLimitedError(f"429 con Retry-After {response.headers.get('Retry-After')}")
        return Reply(
            status=response.status,
            request_id=response.headers.get("X-Request-ID", ""),
            seconds=seconds,
            body=content,
            content_type=response.headers.get("Content-Type", ""),
        )

    def post_json(self, path: str, body: object) -> Reply:
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        return self.request("POST", path, data, "application/json")

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None


BOUNDARY: Final = "calculadora-rendimiento-9f3c1a"


def multipart(file: bytes, filename: str, **fields: str) -> tuple[bytes, str]:
    """Un cuerpo multipart/form-data con el archivo y los campos, como el de un navegador."""
    parts = [
        (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        ).encode()
        for name, value in fields.items()
    ]
    header = (
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="archivo"; filename="{filename}"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    )
    parts.append(header.encode() + file + b"\r\n")
    parts.append(f"--{BOUNDARY}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={BOUNDARY}"


# ─────────────────────────────── las operaciones ───────────────────────────────

TEN_RESULTS: Final = (
    "media", "mediana", "moda", "varianza", "desv_tipica", "minimo", "maximo", "rango", "q1", "q3",
)  # fmt: skip
FIVE_CHARTS: Final[tuple[dict[str, Any], ...]] = (
    {"tipo": "histograma"},
    {"tipo": "caja"},
    {"tipo": "barras", "agruparEnIntervalos": True},
    {"tipo": "pastel", "agruparEnIntervalos": True},
    {"tipo": "lineas", "criterioOrden": "indice_fila"},
)
SAMPLE_SIZE: Final = {
    "calculo": "tamano_muestra",
    "parametro": "proporcion",
    "nivelConfianza": 0.95,
    "margenError": 0.05,
    "proporcion": 0.5,
    "tamanoPoblacion": 8500,
}


def _expect(reply: Reply, *statuses: int) -> Reply:
    if reply.status not in statuses:
        raise OperationError(
            f"{reply.status}: {reply.body[:300]!r}", status=reply.status, body=reply.body
        )
    return reply


def prepare(user: User, *, seed: int, survey: bytes) -> None:
    """Los datos propios de cada usuario, que no se miden: dos conjuntos y un análisis."""
    for key, rows in (("dataset_10k", 10_000), ("dataset_100k", 100_000)):
        created = _expect(
            user.post_json(
                "/api/v1/datasets",
                {
                    "nombre": f"Rendimiento {rows}",
                    "columnas": [{"nombre": name} for name in DATASET_COLUMNS],
                    "filas": dataset_rows(rows, seed + rows),
                },
            ),
            201,
        ).json()
        user.data[key] = created["id"]
        score = next(v for v in created["variables"] if v["nombre"] == "Puntaje")
        # El conjunto completo: lo que la escala admite (Tabla 16, RF-CAL-01), con la tabla de
        # frecuencias y el diagrama de caja que también calcula el análisis.
        user.data["measures"] = sorted(
            {*score["medidasAdmitidas"], "tabla_frecuencias", "diagrama_caja"}
        )
    analysis = _expect(
        user.post_json(
            "/api/v1/analyses",
            {
                "conjuntoId": user.data["dataset_10k"],
                "variables": ["Puntaje"],
                "medidas": list(TEN_RESULTS),
            },
        ),
        201,
    ).json()
    user.data["analysis_10"] = analysis["id"]
    user.data["import"] = multipart(survey, "encuesta.csv")


PERCENTILE_ORDERS: Final = (5.0, 10.0, 90.0, 95.0)
"""La pantalla no propone órdenes para el percentil: se piden cuatro, los más habituales."""


def _measures(key: str) -> Callable[[User], Reply]:
    def operation(user: User) -> Reply:
        body = {
            "conjuntoId": user.data[key],
            "variables": ["Puntaje"],
            "medidas": user.data["measures"],
            "percentiles": list(PERCENTILE_ORDERS) if "percentil" in user.data["measures"] else [],
        }
        return _expect(user.post_json("/api/v1/analyses", body), 201)

    return operation


def _chart(user: User) -> Reply:
    body = {"conjuntoId": user.data["dataset_10k"], "variable": "Puntaje", "tipo": "histograma"}
    return _expect(user.post_json("/api/v1/charts", body), 200)


def _png(user: User) -> Reply:
    body = {
        "conjuntoId": user.data["dataset_10k"],
        "variable": "Puntaje",
        "tipo": "histograma",
        "representaciones": ["png"],
    }
    reply = _expect(user.post_json("/api/v1/charts", body), 200)
    if not reply.json().get("png"):
        raise OperationError("el gráfico no trae la imagen PNG", status=reply.status)
    return reply


def _import(user: User) -> Reply:
    body, content_type = user.data["import"]
    reply = _expect(user.request("POST", "/api/v1/datasets/import", body, content_type), 200)
    if reply.json().get("nFilas", 0) < 1:
        raise OperationError("la vista previa no trae filas", status=reply.status)
    return reply


def _pdf(user: User) -> Reply:
    charts = [
        {
            "tipo": "grafico",
            "grafico": {"conjuntoId": user.data["dataset_10k"], "variable": "Puntaje", **chart},
        }
        for chart in FIVE_CHARTS
    ]
    body = {
        "elementos": [{"tipo": "analisis", "analisisId": user.data["analysis_10"]}, *charts],
        "incluirExplicaciones": True,
    }
    reply = _expect(user.post_json("/api/v1/exports/pdf", body), 200)
    if not reply.body.startswith(b"%PDF-"):
        raise OperationError("la exportación no es un PDF", status=reply.status)
    return reply


def _sample_size(user: User) -> Reply:
    return _expect(user.post_json("/api/v1/sample-size", SAMPLE_SIZE), 200)


def _screen(user: User) -> Reply:
    reply = _expect(user.request("GET", "/"), 200)
    if not reply.content_type.startswith("text/html"):
        raise OperationError("la pantalla no es HTML", status=reply.status)
    return reply


OPERATIONS: Final[Mapping[str, Callable[[User], Reply]]] = {
    "medidas_10k": _measures("dataset_10k"),
    "medidas_100k": _measures("dataset_100k"),
    "grafico_10k": _chart,
    "png_300ppp": _png,
    "importacion_10mb": _import,
    "pdf": _pdf,
    "muestra": _sample_size,
    "pantalla": _screen,
}


# ─────────────────────────────── el despliegue ───────────────────────────────


def _docker(*arguments: str, timeout: float = 120) -> str:
    process = subprocess.run(
        ["docker", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(f"docker {' '.join(arguments[:2])}: {process.stderr.strip()}")
    return process.stdout + process.stderr


def container_log(container: str, since: datetime) -> list[str]:
    """Las líneas que ha escrito un contenedor desde un instante."""
    return _docker("logs", "--since", since.isoformat(), container).splitlines()


def _wait_until_healthy(container: str, seconds: float = 180) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        with contextlib.suppress(RuntimeError):
            status = _docker("inspect", "-f", "{{.State.Health.Status}}", container).strip()
            if status == "healthy":
                return
        time.sleep(2)
    raise RuntimeError(f"{container} no ha vuelto a estar operativo en {seconds:.0f} s")


_MEMORY_READING: Final = (
    "cat /sys/fs/cgroup/memory.current && grep -E '^(anon|shmem) ' /sys/fs/cgroup/memory.stat"
    " && echo swap $(cat /sys/fs/cgroup/memory.swap.current 2>/dev/null || echo 0)"
)
"""Lo que ocupa el contenedor, y de eso lo que no se puede devolver sin matar un proceso: la
memoria anónima y la compartida. El resto es caché de archivos, que el núcleo recupera. Y lo que
ha salido al área de intercambio: con el límite alcanzado, el contenedor no muere, intercambia."""


@dataclass(slots=True)
class MemoryWatch:
    """El pico de memoria de la aplicación mientras dura una operación (RNF-REN-05)."""

    container: str
    interval: float = 0.2
    container_peak_mb: float = 0.0
    unreclaimable_peak_mb: float = 0.0
    swap_peak_mb: float = 0.0
    process_peak_mb: float = math.nan
    oom_kills: int = 0
    restarts: int = 0
    _sampler: subprocess.Popen[str] | None = None
    _reader: threading.Thread | None = None
    _before: tuple[int, int] = (0, 0)
    _anon: int = 0
    _stop_file: str = field(default_factory=lambda: f"/tmp/ce-rendimiento-{uuid.uuid4().hex}")
    _pid: str = "1"

    def __enter__(self) -> MemoryWatch:
        # El proceso de la aplicación. No es el 1: ese es el init que recoge los procesos
        # huérfanos de Chromium, y su línea de órdenes también dice «uvicorn».
        found = _docker("exec", self.container, "sh", "-c", "pgrep -x uvicorn || true").split()
        self._pid = found[0] if found else "1"
        # «5» pone a cero el pico de memoria residente del proceso (proc(5), clear_refs).
        _docker("exec", self.container, "sh", "-c", f"echo 5 > /proc/{self._pid}/clear_refs")
        self._before = (self._oom_kills(), self._restarts())
        self._snapshot()
        # El bucle no termina porque se cierre el cliente: Docker mantiene su salida abierta y
        # seguiría leyendo la memoria, y gastando CPU, durante la medida siguiente. Termina
        # cuando aparece su archivo de parada, y como mucho en dos horas.
        loop = (
            f"i=0; while [ ! -e {self._stop_file} ] && [ $i -lt 36000 ] && "
            f"{{ {_MEMORY_READING}; }}; do sleep {self.interval}; i=$((i+1)); done; "
            f"rm -f {self._stop_file}"
        )
        self._sampler = subprocess.Popen(
            ["docker", "exec", self.container, "sh", "-c", loop],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        return self

    def _consume(self, line: str) -> None:
        name, _, value = line.strip().rpartition(" ")
        if not value.isdigit():
            return
        if not name:
            self.container_peak_mb = max(self.container_peak_mb, int(value) / MIB)
        elif name == "anon":
            self._anon = int(value)
        elif name == "shmem":
            self.unreclaimable_peak_mb = max(
                self.unreclaimable_peak_mb, (self._anon + int(value)) / MIB
            )
        elif name == "swap":
            self.swap_peak_mb = max(self.swap_peak_mb, int(value) / MIB)

    def _read(self) -> None:
        assert self._sampler is not None and self._sampler.stdout is not None
        for line in self._sampler.stdout:
            self._consume(line)

    def __exit__(self, *_: object) -> None:
        assert self._sampler is not None and self._reader is not None
        with contextlib.suppress(RuntimeError):  # si el contenedor se ha reiniciado
            self._snapshot()
            _docker("exec", self.container, "touch", self._stop_file)
        try:
            self._sampler.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._sampler.terminate()
            self._sampler.wait(timeout=30)
        self._reader.join(timeout=30)
        self.restarts = self._restarts() - self._before[1]
        if self.restarts:
            # La aplicación ha muerto durante la operación. El contenedor nuevo tiene otro grupo
            # de control, con sus contadores a cero, y su proceso no vivió la operación entera.
            _wait_until_healthy(self.container)
            self.oom_kills = self._oom_kills()
            return
        self.oom_kills = self._oom_kills() - self._before[0]
        status = _docker("exec", self.container, "cat", f"/proc/{self._pid}/status")
        peak = re.search(r"^VmHWM:\s+(\d+) kB", status, flags=re.MULTILINE)
        if peak:
            self.process_peak_mb = int(peak[1]) / 1024

    def _snapshot(self) -> None:
        """Una lectura suelta: la operación puede durar menos que el arranque del muestreo."""
        for line in _docker("exec", self.container, "sh", "-c", _MEMORY_READING).splitlines():
            self._consume(line)

    def _oom_kills(self) -> int:
        events = _docker("exec", self.container, "cat", "/sys/fs/cgroup/memory.events")
        kills = re.search(r"^oom_kill (\d+)$", events, flags=re.MULTILINE)
        return int(kills[1]) if kills else 0

    def _restarts(self) -> int:
        return int(_docker("inspect", "-f", "{{.RestartCount}}", self.container).strip())


# ─────────────────────────────── la medida ───────────────────────────────


@dataclass(slots=True)
class Sample:
    request_id: str
    client_ms: float
    error: str = ""
    kind: str = ""


@dataclass(slots=True)
class Outcome:
    key: str
    users: int
    samples: int
    errors: list[str]
    server_ms: dict[str, float]
    proxy_ms: dict[str, float]
    client_ms: dict[str, float]
    unlogged: int
    memory: dict[str, float]
    verdict: str
    error_kinds: dict[str, int] = field(default_factory=dict)
    robustness: str = ""
    app_ms: dict[str, float] = field(default_factory=dict)
    target: dict[str, Any] = field(default_factory=dict)


def _summary(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {}
    return {
        "p50": round(percentile(values, 50), 1),
        "p95": round(percentile(values, 95), 1),
        "max": round(max(values), 1),
    }


def _sample(operation: Callable[[User], Reply], user: User) -> Sample:
    try:
        reply = operation(user)
    except OperationError as failure:
        kind = error_kind(failure.status, failure.body)
        return Sample("", math.nan, f"{type(failure).__name__}: {failure}", kind)
    except (OSError, http.client.HTTPException) as failure:
        return Sample("", math.nan, f"{type(failure).__name__}: {failure}", error_kind(None, b""))
    return Sample(reply.request_id, reply.seconds * 1000)


def measure(key: str, users: Sequence[User], rounds: int, *, app: str, proxy: str) -> Outcome:
    """Todos los usuarios a la vez, ``rounds`` veces seguidas cada uno, con la memoria vigilada."""
    operation = OPERATIONS[key]
    operation(users[0])  # calienta: no se mide
    barrier = threading.Barrier(len(users))

    def work(user: User) -> list[Sample]:
        barrier.wait()
        return [_sample(operation, user) for _ in range(rounds)]

    since = datetime.now(UTC) - timedelta(seconds=2)
    with MemoryWatch(app) as memory, ThreadPoolExecutor(len(users)) as pool:
        samples = [sample for batch in pool.map(work, users) for sample in batch]
    time.sleep(1)  # que las últimas líneas lleguen al registro
    by_app = app_durations(container_log(app, since))
    by_proxy = proxy_durations(container_log(proxy, since))
    return _outcome(key, samples, len(users), memory, by_app, by_proxy)


SESSION_STEPS: Final = (
    "pantalla",
    "importacion_10mb",
    "medidas_10k",
    "medidas_100k",
    "grafico_10k",
    "png_300ppp",
    "pdf",
    "muestra",
)
"""Una sesión de trabajo: abrir la pantalla, importar, calcular, dibujar, exportar y muestrear."""


def sessions(
    users: Sequence[User],
    *,
    minutes: float,
    think: tuple[float, float],
    app: str,
    proxy: str,
    seed: int = 21,
) -> list[Outcome]:
    """Todos los usuarios trabajando a la vez durante ``minutes``, con pausas entre operaciones.

    Cada usuario recorre la sesión en bucle, empezando por un paso distinto, y entre una operación
    y la siguiente se detiene un tiempo al azar dentro de ``think``, con semilla fija: lo que
    tarda en leer un resultado o en decidir el siguiente paso.
    """
    for key in SESSION_STEPS:
        OPERATIONS[key](users[0])  # calienta: no se mide
    deadline = time.monotonic() + minutes * 60
    samples: dict[str, list[Sample]] = {key: [] for key in SESSION_STEPS}
    lock = threading.Lock()

    def session(user: User) -> None:
        rng = random.Random(seed * 1000 + user.number)
        time.sleep(rng.uniform(0, think[1]))
        step = user.number % len(SESSION_STEPS)
        while time.monotonic() < deadline:
            key = SESSION_STEPS[step % len(SESSION_STEPS)]
            sample = _sample(OPERATIONS[key], user)
            with lock:
                samples[key].append(sample)
            step += 1
            time.sleep(rng.uniform(*think))

    since = datetime.now(UTC) - timedelta(seconds=2)
    with MemoryWatch(app) as memory, ThreadPoolExecutor(len(users)) as pool:
        list(pool.map(session, users))
    time.sleep(1)
    by_app = app_durations(container_log(app, since))
    by_proxy = proxy_durations(container_log(proxy, since))
    return [
        _outcome(key, samples[key], len(users), memory, by_app, by_proxy) for key in SESSION_STEPS
    ]


def _outcome(
    key: str,
    samples: Sequence[Sample],
    users: int,
    memory: MemoryWatch,
    by_app: Mapping[str, float],
    by_proxy: Mapping[str, float],
) -> Outcome:
    good = [s for s in samples if not s.error]
    # El tiempo del servidor es el del proxy: desde que recibe la petición hasta que envía la
    # respuesta (apartado 4.4). El de la aplicación empieza cuando su bucle de eventos lee la
    # petición, y con el cálculo acaparando el proceso esa espera no la ve: medido, 13 ms en
    # la aplicación y 711 ms en el proxy para el mismo cálculo del tamaño de muestra.
    server = [by_proxy[s.request_id] for s in good if s.request_id in by_proxy]
    target = next(t for t in TABLE_21 if t.key == key)
    summary = _summary(server)
    errors = [s.error for s in samples if s.error]
    kinds: dict[str, int] = {}
    for sample in samples:
        if sample.kind:
            kinds[sample.kind] = kinds.get(sample.kind, 0) + 1
    judged = verdict(target, summary["p95"], summary["max"]) if summary else "sin medidas"
    if errors:
        judged = f"{judged}, con {len(errors)} errores"
    return Outcome(
        key=key,
        users=users,
        samples=len(samples),
        errors=errors[:5],
        server_ms=summary,
        proxy_ms=summary,
        client_ms=_summary([s.client_ms for s in good]),
        unlogged=len(good) - len(server),
        error_kinds=kinds,
        robustness=robustness(kinds, restarts=memory.restarts, oom_kills=memory.oom_kills),
        app_ms=_summary([by_app[s.request_id] for s in good if s.request_id in by_app]),
        memory={
            "process_peak_mb": round(memory.process_peak_mb, 1),
            "unreclaimable_peak_mb": round(memory.unreclaimable_peak_mb, 1),
            "container_peak_mb": round(memory.container_peak_mb, 1),
            "swap_peak_mb": round(memory.swap_peak_mb, 1),
            "oom_kills": memory.oom_kills,
            "restarts": memory.restarts,
        },
        verdict=judged,
        target=asdict(target),
    )


def non_blocking(
    users: Sequence[User], *, proxy: str, probes: int = 40, loaders: int = 4
) -> dict[str, Any]:
    """RNF-REN-06: lo que tarda una petición ligera sola y mientras hay cálculos largos en curso.

    La sonda es el cálculo del tamaño de muestra, cada 100 ms. La carga, ``loaders`` usuarios
    calculando sin parar el conjunto completo de medidas sobre 100 000 filas. Los tiempos son los
    del proxy, como en la Tabla 21: una petición que espera a que el bucle de eventos la lea no
    ha empezado para la aplicación, pero para quien la hace, sí.
    """
    prober, workers = users[0], users[1 : 1 + loaders]

    def probe() -> list[str]:
        identifiers = []
        for _ in range(probes):
            identifiers.append(_sample_size(prober).request_id)
            time.sleep(0.1)
        return identifiers

    since = datetime.now(UTC) - timedelta(seconds=2)
    alone = probe()
    stop = threading.Event()
    heavy: list[str] = []

    def load(user: User) -> None:
        while not stop.is_set():
            try:
                heavy.append(OPERATIONS["medidas_100k"](user).request_id)
            except OperationError:
                continue

    threads = [threading.Thread(target=load, args=(worker,)) for worker in workers]
    for thread in threads:
        thread.start()
    time.sleep(2)
    loaded = probe()
    stop.set()
    for thread in threads:
        thread.join()
    time.sleep(1)
    durations = proxy_durations(container_log(proxy, since))
    return {
        "sonda_sola_ms": _summary([durations[i] for i in alone if i in durations]),
        "sonda_con_carga_ms": _summary([durations[i] for i in loaded if i in durations]),
        "calculos_largos_ms": _summary([durations[i] for i in heavy if i in durations]),
        "calculos_largos_a_la_vez": len(workers),
    }


def limits(user: User) -> list[dict[str, Any]]:
    """RNF-REN-02 y RNF-REN-04, con un solo usuario: qué se admite y qué dice lo que no."""
    cases: list[dict[str, Any]] = []

    def record(case: str, reply: Reply, **extra: Any) -> dict[str, Any]:
        detail: dict[str, Any] = {
            "caso": case,
            "estado": reply.status,
            "tipo": reply.content_type.split(";")[0],
            "cliente_ms": round(reply.seconds * 1000, 1),
            "request_id": reply.request_id,
            **extra,
        }
        if reply.content_type.startswith("application/json") and reply.status >= 400:
            error = reply.json()
            detail["mensaje"] = error.get("mensaje")
            detail["detalles"] = [d.get("mensaje") for d in error.get("detalles", [])][:3]
        cases.append(detail)
        return detail

    likert = likert_file(100_000, 50, seed=11)
    body, content_type = multipart(likert, "likert-100000x50.csv")
    preview = record(
        "100 000 × 50 por importación: vista previa",
        user.request("POST", "/api/v1/datasets/import", body, content_type),
        bytes=len(likert),
    )
    body, content_type = multipart(likert, "likert-100000x50.csv", confirmar="true")
    created = user.request("POST", "/api/v1/datasets/import", body, content_type)
    record("100 000 × 50 por importación: confirmar", created)
    if created.status == 201 and preview["estado"] == 200:
        record(
            "100 000 × 50: seis medidas de las 50 variables",
            user.post_json(
                "/api/v1/analyses",
                {
                    "conjuntoId": created.json()["id"],
                    "variables": [f"P{i:02d}" for i in range(1, 51)],
                    "medidas": ["n", "media", "mediana", "desv_tipica", "q1", "q3"],
                },
            ),
        )
    rng = random.Random(5)
    wide = {
        "nombre": "100 000 × 50 en JSON",
        "columnas": [{"nombre": f"V{i:02d}"} for i in range(1, 51)],
        "filas": [[round(rng.gauss(50, 15), 1) for _ in range(50)] for _ in range(100_000)],
    }
    record(
        "100 000 × 50 decimales por la interfaz, en JSON", user.post_json("/api/v1/datasets", wide)
    )
    del wide
    too_many = likert_file(100_001, 2, seed=12)
    body, content_type = multipart(too_many, "100001-filas.csv")
    record("100 001 filas", user.request("POST", "/api/v1/datasets/import", body, content_type))
    too_wide = likert_file(10, 51, seed=13)
    body, content_type = multipart(too_wide, "51-columnas.csv")
    record("51 columnas", user.request("POST", "/api/v1/datasets/import", body, content_type))
    too_big = survey_file(10 * MIB + 100 * 1024, seed=14)
    body, content_type = multipart(too_big, "10MB-y-100KB.csv")
    record("10 MB y 100 KB", user.request("POST", "/api/v1/datasets/import", body, content_type))
    return cases


# ─────────────────────────────── la orden ───────────────────────────────


def markdown_table(outcomes: Sequence[Outcome]) -> str:
    lines = [
        "| Operación | Volumen | Medidas | Servidor p95 / máx. (ms) | Objetivo p95 / máx. (ms) | "
        "Aplicación p95 (ms) | Cliente p95 (ms) | Pico proceso / contenedor sin caché / con caché "
        "/ intercambio (MB) | Errores | Veredicto | Robustez |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for o in outcomes:
        t = o.target
        m = o.memory
        errors = ", ".join(f"{kind}: {count}" for kind, count in o.error_kinds.items()) or "-"
        lines.append(
            f"| {t['operation']} | {t['volume']} | {o.samples} | "
            f"{o.server_ms.get('p95', '-')} / {o.server_ms.get('max', '-')} | "
            f"{t['p95_ms']:.0f} / {t['max_ms']:.0f} | {o.app_ms.get('p95', '-')} | "
            f"{o.client_ms.get('p95', '-')} | "
            f"{m['process_peak_mb']:.0f} / {m['unreclaimable_peak_mb']:.0f} / "
            f"{m['container_peak_mb']:.0f} / {m.get('swap_peak_mb', 0):.0f} | {errors} | "
            f"{o.verdict} | {o.robustness} |"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prueba de rendimiento de la Tabla 21.")
    parser.add_argument("--base", default="https://127.0.0.1")
    parser.add_argument("--usuarios", type=int, default=20)
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--operaciones", default=",".join(OPERATIONS))
    parser.add_argument(
        "--sesiones",
        type=float,
        default=0,
        metavar="MINUTOS",
        help="en lugar de cada operación por separado, sesiones de trabajo con pausas",
    )
    parser.add_argument(
        "--pausa",
        type=float,
        nargs=2,
        default=(5.0, 15.0),
        metavar=("MIN", "MAX"),
        help="segundos de pausa entre operaciones en las sesiones",
    )
    parser.add_argument("--aplicacion", default="calculadora-estadistica-uda-app-1")
    parser.add_argument("--proxy", default="calculadora-estadistica-uda-proxy-1")
    parser.add_argument("--limites", action="store_true", help="RNF-REN-02 y RNF-REN-04")
    parser.add_argument("--bloqueo", action="store_true", help="RNF-REN-06")
    parser.add_argument("--salida", type=Path, default=None, help="resultados en JSON")
    parser.add_argument(
        "--verificar-certificado",
        action="store_true",
        help="exige un certificado válido; sin esto se acepta el propio que genera el despliegue",
    )
    options = parser.parse_args(argv)

    context = ssl.create_default_context()
    if not options.verificar_certificado:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    keys = [k for k in options.operaciones.split(",") if k]
    unknown = sorted(set(keys) - set(OPERATIONS))
    if unknown:
        parser.error(f"operaciones desconocidas: {', '.join(unknown)}")

    users = [User(n, options.base, context) for n in range(max(options.usuarios, 5))]
    report: dict[str, Any] = {
        "fecha": datetime.now(UTC).isoformat(timespec="seconds"),
        "base": options.base,
        "usuarios": options.usuarios,
        "rondas": options.rondas,
    }
    outcomes: list[Outcome] = []
    report["tabla_21"] = []
    try:
        print(f"Preparando {len(users)} usuarios…", flush=True)
        survey = survey_file(10 * MIB, seed=2026)
        # De dos en dos: crear conjuntos de 100 000 filas a la vez también ocupa memoria.
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda u: prepare(u, seed=1000 * (u.number + 1), survey=survey), users))
        measured = users[: options.usuarios]
        if options.sesiones:
            print(f"Sesiones de trabajo durante {options.sesiones:g} minutos…", flush=True)
            report["modelo"] = {"sesiones_minutos": options.sesiones, "pausa_s": options.pausa}
            outcomes = sessions(
                measured,
                minutes=options.sesiones,
                think=tuple(options.pausa),
                app=options.aplicacion,
                proxy=options.proxy,
            )
            report["tabla_21"] = [asdict(o) for o in outcomes]
            keys = []
        for key in keys:
            print(f"Midiendo {key}…", flush=True)
            outcome = measure(
                key, measured, options.rondas, app=options.aplicacion, proxy=options.proxy
            )
            print(
                f"  servidor {outcome.server_ms} · {outcome.memory} · {outcome.error_kinds} → "
                f"{outcome.verdict} · {outcome.robustness}",
                flush=True,
            )
            outcomes.append(outcome)
            report["tabla_21"].append(asdict(outcome))
        if options.bloqueo:
            print("Comprobando RNF-REN-06…", flush=True)
            report["sin_bloqueo"] = non_blocking(users, proxy=options.proxy)
            print(f"  {report['sin_bloqueo']}", flush=True)
        if options.limites:
            print("Comprobando los límites…", flush=True)
            report["limites"] = limits(users[-1])
            for case in report["limites"]:
                print(f"  {case}", flush=True)
    except (RateLimitedError, OperationError, RuntimeError, OSError) as failure:
        print(f"No se ha podido medir: {type(failure).__name__}: {failure}", file=sys.stderr)
        return 2
    finally:
        for user in users:
            user.close()
        if options.salida is not None:
            options.salida.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    print()
    print(markdown_table(outcomes))
    if options.salida is not None:
        print(f"\nResultados en {options.salida}")
    if options.sesiones:
        return 0 if all(o.verdict == "cumple" for o in outcomes) else 1
    # El peor caso es la prueba de robustez: cuenta que nada muera ni falle sin explicarse.
    return 0 if all(o.robustness == "resiste" for o in outcomes) else 1


if __name__ == "__main__":
    # Windows abre la salida en cp1252 cuando no es una consola: sin esto, el informe del peor caso
    # muere al escribir «→» y se pierde la medida entera.
    for _stream in (sys.stdout, sys.stderr):
        if isinstance(_stream, io.TextIOWrapper):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
