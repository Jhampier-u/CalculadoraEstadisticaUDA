"""Vigilante de los contenedores que tienen Python: la aplicación y las copias (RNF-FIA-02).

RNF-FIA-02: «Cada servicio deberá exponer una comprobación de estado que verifique también sus
dependencias, y reiniciarse automáticamente ante un fallo persistente.»

Con docker compose, la política ``restart`` solo actúa cuando el proceso principal del contenedor
termina. Un contenedor cuya comprobación de estado falla pasa a ``unhealthy`` y **sigue en marcha**
indefinidamente: nadie lo reinicia. Este guion es la comprobación de estado del contenedor, y
además hace de vigilante:

1. comprueba el servicio y sus dependencias: la aplicación, con su ``/api/v1/health``, que mira el
   motor de cálculo y MongoDB; las copias, con el latido que deja su programador, que dice si sigue
   vivo y si MongoDB le responde;
2. cuenta los fallos seguidos, sin contar los del periodo de arranque, como hace Docker;
3. al llegar a ``--reiniciar-tras`` fallos, termina el proceso principal con SIGTERM, y la política
   ``restart`` vuelve a arrancar el contenedor; si en la comprobación siguiente sigue en pie
   —uvicorn espera sin plazo a las peticiones en curso, y la que lo tiene enfermo puede estar
   colgada—, mata con SIGKILL a todos los procesos del contenedor salvo el init, que termina con
   ellos.

Docker marca el contenedor ``unhealthy`` tras ``retries`` fallos; el vigilante se configura con uno
más, así que el estado enfermo se ve en ``docker compose ps`` antes del reinicio.

Solo termina procesos en producción (``CE_ENTORNO=produccion``): el reinicio automático es una
particularidad de ese entorno en la Tabla 26. En desarrollo, reiniciar la aplicación cada dos
minutos por un error a medio escribir solo taparía el error.

Uso, desde la comprobación de estado del contenedor::

    python /aplicacion/scripts/vigilante.py aplicacion --reiniciar-tras 4 --gracia 45 --limite 8
    python /aplicacion/scripts/vigilante.py copias --reiniciar-tras 4 --gracia 60 --limite 8

Sale con 0 si el servicio está bien y con 1 si no, que es lo que lee Docker.

Solo usa la biblioteca estándar: se ejecuta cada 30 segundos, y cargar la aplicación para eso
costaría memoria y tiempo que le faltan a ella. Las imágenes sin Python, MongoDB y Nginx, tienen
su versión en shell (``scripts/vigilante.sh``), con la misma lógica.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from enum import Enum, StrEnum
from pathlib import Path
from typing import Final, TextIO

__all__ = [
    "BACKUP_MAX_SECONDS",
    "HEALTH_PATH",
    "HEARTBEAT_MAX_AGE_SECONDS",
    "HEARTBEAT_PATH",
    "HEARTBEAT_SECONDS",
    "Action",
    "CheckResult",
    "Heartbeat",
    "Policy",
    "SchedulerState",
    "WatchState",
    "application_url",
    "check_application",
    "check_backups",
    "decide",
    "load_state",
    "main",
    "policy_from",
    "process_start",
    "process_uptime",
    "read_heartbeat",
    "save_state",
    "watch",
    "write_heartbeat",
]

HEALTH_PATH: Final = "/api/v1/health"
"""La comprobación de estado de la aplicación (Tabla 14)."""

HEARTBEAT_SECONDS: Final = 30
"""Cada cuánto late el programador de copias mientras espera la hora de la copia."""

HEARTBEAT_MAX_AGE_SECONDS: Final = 3 * HEARTBEAT_SECONDS
"""Un latido más viejo que esto es un programador que no da señales de vida."""

BACKUP_MAX_SECONDS: Final = 3600
"""Lo que puede durar una copia. Las de esta base tardan segundos; una hora es un cuelgue."""

HEARTBEAT_PATH: Final = Path(tempfile.gettempdir()) / "ce-copias-latido.json"
"""Donde deja su latido el programador de copias, dentro de su propio contenedor."""

_SIGKILL: Final = 9
"""SIGKILL de POSIX. ``signal.SIGKILL`` no existe en Windows, donde también se comprueban los tipos."""

_PROC: Final = Path("/proc")


class Action(Enum):
    """Lo que hace el vigilante tras una comprobación."""

    NONE = "ninguna"
    TERMINATE = "SIGTERM"
    KILL = "SIGKILL"


@dataclass(frozen=True)
class Policy:
    """Cuándo se considera persistente un fallo, y si se actúa."""

    restart_after: int
    """Fallos seguidos, fuera del periodo de arranque, que terminan el proceso principal."""

    grace_seconds: float
    """El periodo de arranque: sus fallos no cuentan, hasta la primera comprobación correcta."""

    enforce: bool
    """Si se termina el proceso. Solo en producción (Tabla 26)."""


@dataclass(frozen=True)
class WatchState:
    """Lo que el vigilante recuerda entre una comprobación y la siguiente."""

    start: int = -1
    """El arranque del proceso 1 al que pertenece la cuenta: cambia en cada reinicio."""

    failures: int = 0
    healthy_once: bool = False
    terminated: bool = False


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    reason: str
    """Por qué, en una frase y sin datos del usuario: se ve en ``docker inspect``."""


def decide(
    state: WatchState, *, ok: bool, start: int, uptime: float, policy: Policy
) -> tuple[WatchState, Action]:
    """El estado tras una comprobación y lo que hay que hacer.

    Como Docker, los fallos del periodo de arranque no cuentan mientras no haya habido ninguna
    comprobación correcta. La cuenta pertenece al proceso 1 que la empezó: el sistema de archivos
    del contenedor sobrevive a un reinicio, y la de antes no debe contar después.
    """
    if state.start != start:
        state = WatchState(start=start)
    if ok:
        return WatchState(start=start, healthy_once=True), Action.NONE
    counts = state.healthy_once or uptime >= policy.grace_seconds
    state = replace(state, failures=state.failures + 1 if counts else state.failures)
    if not policy.enforce or state.failures < policy.restart_after:
        return state, Action.NONE
    if state.terminated:
        return state, Action.KILL
    return replace(state, terminated=True), Action.TERMINATE


def policy_from(environ: Mapping[str, str], *, restart_after: int, grace_seconds: float) -> Policy:
    """La política del entorno: solo producción termina procesos (Tabla 26)."""
    return Policy(
        restart_after=restart_after,
        grace_seconds=grace_seconds,
        enforce=environ.get("CE_ENTORNO") == "produccion",
    )


# ─────────────────────────────── estado guardado ───────────────────────────────


def _write_atomically(path: Path, content: str) -> None:
    """Escribe en un temporal y lo pone en su sitio: nadie lee nunca un archivo a medias."""
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
        Path(temporary).replace(path)
    except BaseException:
        with contextlib.suppress(OSError):
            Path(temporary).unlink()
        raise


def save_state(path: Path, state: WatchState) -> None:
    _write_atomically(path, json.dumps(asdict(state)))


def load_state(path: Path) -> WatchState:
    """El estado guardado, o uno nuevo si no hay ninguno legible."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return WatchState(
            start=int(data["start"]),
            failures=int(data["failures"]),
            healthy_once=bool(data["healthy_once"]),
            terminated=bool(data["terminated"]),
        )
    except (OSError, ValueError, TypeError, KeyError):
        return WatchState()


# ─────────────────────────────── el proceso 1 ───────────────────────────────


def process_start(proc: Path = _PROC) -> int:
    """Cuándo arrancó el proceso 1 del contenedor, en tics de reloj desde el arranque del sistema.

    Es el campo 22 de /proc/1/stat. El segundo es el nombre del programa entre paréntesis, que puede
    llevar espacios y paréntesis, así que los campos se cuentan desde el último paréntesis.
    """
    stat = (proc / "1" / "stat").read_text(encoding="ascii")
    return int(stat[stat.rindex(")") + 2 :].split()[19])


if sys.platform != "win32":

    def _ticks_per_second() -> int:
        return os.sysconf("SC_CLK_TCK")

else:  # pragma: no cover - el vigilante solo se ejecuta en los contenedores, con Linux

    def _ticks_per_second() -> int:
        return 100


def process_uptime(proc: Path = _PROC, *, ticks_per_second: int | None = None) -> float:
    """Los segundos que lleva en marcha el proceso 1: los del contenedor desde su último arranque."""
    ticks = ticks_per_second if ticks_per_second is not None else _ticks_per_second()
    system = float((proc / "uptime").read_text(encoding="ascii").split()[0])
    return system - process_start(proc) / ticks


def _signal_processes(action: Action) -> None:
    if action is Action.TERMINATE:
        # Con init, el proceso 1 es el init de Docker, que reenvía la señal al proceso principal.
        os.kill(1, signal.SIGTERM)
    elif action is Action.KILL:
        # Todos los procesos que este puede señalar, salvo el 1 y él mismo: el init termina con ellos.
        os.kill(-1, _SIGKILL)


def _container_log(line: str) -> None:
    """Escribe en el registro del contenedor, que es la salida del proceso 1.

    Lo que escribe una comprobación de estado solo se ve con ``docker inspect``; un reinicio tiene
    que verse en ``docker compose logs``.
    """
    try:
        with (_PROC / "1" / "fd" / "1").open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        print(line, file=sys.stderr)


# ─────────────────────────────── la aplicación ───────────────────────────────


def application_url(environ: Mapping[str, str]) -> str:
    """La comprobación de estado de la aplicación, donde dicen CE_HOST y CE_PUERTO (RNF-POR-02).

    Una aplicación que escucha en todas las direcciones se comprueba por la de bucle local.
    """
    host = environ["CE_HOST"].strip()
    port = int(environ["CE_PUERTO"])
    if host in {"", "0.0.0.0"}:
        host = "127.0.0.1"
    elif host == "::":
        host = "::1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}{HEALTH_PATH}"


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
"""Sin los proxies de las variables de entorno: la aplicación está en este mismo contenedor."""


def check_application(url: str, *, timeout: float) -> CheckResult:
    """La aplicación está bien si su comprobación de estado responde 200.

    Responde 503 cuando alguna de sus dependencias, el motor de cálculo o MongoDB, no lo está
    (``app/services/health.py``): eso es un fallo de la comprobación, como pide RNF-FIA-02.
    """
    try:
        with _DIRECT.open(url, timeout=timeout) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        error.close()
        return CheckResult(False, f"la comprobación de estado responde {error.code}")
    except (OSError, ValueError, http.client.HTTPException) as error:
        # Una respuesta que no es HTTP también es un fallo que contar, no una excepción que deje
        # la cuenta sin anotar.
        return CheckResult(False, f"la aplicación no responde ({type(error).__name__})")
    if status != 200:
        return CheckResult(False, f"la comprobación de estado responde {status}")
    return CheckResult(True, "la aplicación y sus dependencias están operativas")


# ─────────────────────────────── las copias ───────────────────────────────


class SchedulerState(StrEnum):
    WAITING = "esperando"
    COPYING = "copiando"


@dataclass(frozen=True)
class Heartbeat:
    """Lo que deja el programador de copias en cada latido."""

    moment: float
    """Cuándo latió, en segundos de la época."""

    state: SchedulerState
    since: float
    """Desde cuándo está en ese estado."""

    mongodb: bool
    """Si MongoDB le respondió, con sus credenciales, en ese latido."""


def write_heartbeat(path: Path, heartbeat: Heartbeat) -> None:
    _write_atomically(path, json.dumps(asdict(heartbeat)))


def read_heartbeat(path: Path) -> Heartbeat | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Heartbeat(
            moment=float(data["moment"]),
            state=SchedulerState(data["state"]),
            since=float(data["since"]),
            mongodb=bool(data["mongodb"]),
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None


def check_backups(path: Path, *, now: float) -> CheckResult:
    """Las copias están bien si su programador late y MongoDB le responde.

    Mientras copia no late: la copia puede durar más que un latido, pero no más de una hora.
    """
    heartbeat = read_heartbeat(path)
    if heartbeat is None:
        return CheckResult(False, "el programador de copias no ha dado señales de vida")
    if heartbeat.state is SchedulerState.COPYING:
        if now - heartbeat.since > BACKUP_MAX_SECONDS:
            return CheckResult(False, "la copia en curso dura más de lo que puede durar una copia")
        return CheckResult(True, "el programador está haciendo una copia")
    age = now - heartbeat.moment
    if age > HEARTBEAT_MAX_AGE_SECONDS:
        return CheckResult(
            False, f"el programador de copias no da señales de vida desde hace {age:.0f} s"
        )
    if not heartbeat.mongodb:
        return CheckResult(False, "MongoDB no responde al programador de copias")
    return CheckResult(True, "el programador de copias espera la siguiente y MongoDB le responde")


# ─────────────────────────────── el vigilante ───────────────────────────────


def watch(
    service: str,
    check: Callable[[], CheckResult],
    *,
    policy: Policy,
    state_path: Path,
    start: Callable[[], int],
    uptime: Callable[[], float],
    signal_processes: Callable[[Action], None],
    log: Callable[[str], None],
    out: TextIO,
) -> int:
    """Una comprobación: decide, recuerda, actúa y devuelve el código de salida para Docker."""
    result = check()
    state, action = decide(
        load_state(state_path), ok=result.ok, start=start(), uptime=uptime(), policy=policy
    )
    save_state(state_path, state)
    print(result.reason, file=out)
    if action is not Action.NONE:
        log(
            json.dumps(
                {
                    "event": "vigilante_termina_el_proceso",
                    "level": "warning",
                    "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "servicio": service,
                    "fallos": state.failures,
                    "senal": action.value,
                    "motivo": result.reason,
                },
                ensure_ascii=False,
            )
        )
        signal_processes(action)
    return 0 if result.ok else 1


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    out: TextIO | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="vigilante.py",
        description="Comprobación de estado y vigilante de un contenedor (RNF-FIA-02).",
    )
    parser.add_argument("servicio", choices=["aplicacion", "copias"])
    parser.add_argument("--reiniciar-tras", type=int, required=True, metavar="FALLOS")
    parser.add_argument("--gracia", type=float, required=True, metavar="SEGUNDOS")
    parser.add_argument("--limite", type=float, required=True, metavar="SEGUNDOS")
    arguments = parser.parse_args(argv)
    environ = os.environ if environ is None else environ

    if arguments.servicio == "aplicacion":
        url = application_url(environ)

        def check() -> CheckResult:
            return check_application(url, timeout=arguments.limite)

    else:

        def check() -> CheckResult:
            return check_backups(HEARTBEAT_PATH, now=time.time())

    return watch(
        arguments.servicio,
        check,
        policy=policy_from(
            environ, restart_after=arguments.reiniciar_tras, grace_seconds=arguments.gracia
        ),
        state_path=Path(tempfile.gettempdir()) / f"ce-vigilante-{arguments.servicio}.json",
        start=process_start,
        uptime=process_uptime,
        signal_processes=_signal_processes,
        log=_container_log,
        out=out or sys.stdout,
    )


if __name__ == "__main__":
    sys.exit(main())
