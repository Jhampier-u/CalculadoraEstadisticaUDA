"""Copia de seguridad y restauración de la base de datos (RNF-BDD-04, RNF-PRI-07).

Se ejecuta con las mismas variables de entorno que la aplicación (``.env.example``): la
conexión y las credenciales salen de ``CE_MONGO_URI``, ``CE_MONGO_BD``, ``CE_MONGO_USUARIO``
y ``CE_MONGO_CLAVE``, nunca de la línea de órdenes (RNF-BDD-05). El cifrado y la
programación salen de ``CE_CLAVE_COPIAS``, ``CE_COPIAS_DIRECTORIO``, ``CE_COPIAS_HORA`` y
``CE_COPIAS_DIAS``.

Hacer una copia de la base configurada::

    python scripts/copia_seguridad.py respaldar --archivo copias/ce_uda-20260916-0300.zip

Comprobar que una copia está íntegra, sin tocar ninguna base::

    python scripts/copia_seguridad.py verificar --archivo copias/ce_uda-20260916-0300.zip.cifrada

Restaurarla en una base vacía, que se nombra siempre de forma explícita::

    python scripts/copia_seguridad.py restaurar --archivo copias/... --base ce_uda_restaurada

Hacer una copia cada día a la hora configurada y borrar las caducadas, que es lo que hace el
servicio ``copias`` del despliegue (Tabla 26, fila de producción)::

    python scripts/copia_seguridad.py programar

**Las copias se guardan cifradas** (RNF-PRI-07). Con ``CE_CLAVE_COPIAS`` puesta, ``respaldar``
escribe el archivo cifrado y no deja en ningún momento la copia en claro en el destino; sin
ella, se niega a escribir. ``verificar`` y ``restaurar`` reconocen una copia cifrada por lo
que lleva dentro, no por su nombre, y la descifran en un directorio temporal que borran al
terminar. Los detalles del formato están en :mod:`app.services.backups`.

La restauración nunca escribe en una base con datos: para recuperar la base de producción se
restaura en una base nueva, se comprueba y se apunta ``CE_MONGO_BD`` a ella. Comprueba la
copia antes de escribir nada y la base restaurada al terminar: mismos documentos, byte a
byte, y mismos índices, incluido el TTL de la caducidad.

Códigos de salida: 0, correcto; 1, la copia o la restauración no se ha podido hacer, con el
motivo en la salida de errores; 2, órdenes mal escritas.

**El programador da señales de vida** (RNF-FIA-02). Mientras espera la hora de la copia, duerme a
tramos de 30 segundos y en cada uno comprueba que MongoDB le responde, con sus credenciales, y
deja un latido; al empezar una copia lo anota. La comprobación de estado del servicio ``copias``
lee ese latido (``scripts/vigilante.py``): un programador que no late, o al que MongoDB no
responde, es un servicio enfermo, y persistiendo, se reinicia.

Detalles del formato y del orden de la restauración: ``app/repositories/backup.py``.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vigilante import (
    HEARTBEAT_PATH,
    HEARTBEAT_SECONDS,
    Heartbeat,
    SchedulerState,
    write_heartbeat,
)

from app.config import BackupSettings, Settings
from app.repositories.backup import (
    BackupError,
    BackupManifest,
    create_backup,
    restore_backup,
    verify_archive,
)
from app.repositories.database import create_client, ping
from app.repositories.documents import to_mongo_precision
from app.services.backups import (
    CipherError,
    copy_name,
    decrypt,
    encrypt,
    is_encrypted,
    next_run,
    openssl_available,
    outdated,
)


def _summary(manifest: BackupManifest) -> str:
    documents = sum(collection.documents for collection in manifest.collections)
    return f"{len(manifest.collections)} colecciones, {documents} documentos"


@contextlib.contextmanager
def _readable(archive: Path, passphrase: str) -> Iterator[Path]:
    """La copia en claro: la propia si no está cifrada, o una temporal que luego se borra.

    Una copia descifrada no sobrevive a la orden que la necesitó: existe en un directorio
    temporal mientras se lee y desaparece al salir (RNF-PRI-07, RNF-SEG-03).
    """
    if not is_encrypted(archive):
        yield archive
        return
    if not passphrase:
        raise BackupError("la copia está cifrada y CE_CLAVE_COPIAS está vacía")
    with tempfile.TemporaryDirectory(prefix="ce-copia-") as workshop:
        plain = Path(workshop) / "copia.zip"
        try:
            decrypt(archive, plain, passphrase)
        except CipherError as error:
            raise BackupError(str(error)) from None
        yield plain


async def _backup(settings: Settings, archive: Path, passphrase: str) -> BackupManifest:
    """Hace la copia y la deja cifrada en ``archive``. En claro no llega a tocar el destino."""
    client = create_client(settings)
    try:
        now = to_mongo_precision(datetime.now(UTC))
        with tempfile.TemporaryDirectory(prefix="ce-copia-") as workshop:
            plain = Path(workshop) / "copia.zip"
            manifest = await create_backup(client[settings.mongo_database], plain, now=now)
            try:
                encrypt(plain, archive, passphrase)
            except CipherError as error:
                raise BackupError(str(error)) from None
        return manifest
    finally:
        await client.close()


async def _restore(
    settings: Settings, archive: Path, database: str, passphrase: str
) -> BackupManifest:
    client = create_client(settings)
    try:
        with _readable(archive, passphrase) as readable:
            return await restore_backup(readable, client[database])
    finally:
        await client.close()


def _passphrase() -> str:
    """La contraseña de las copias, o vacía si no hay ninguna configurada."""
    copies = BackupSettings()  # type: ignore[call-arg]
    return copies.passphrase.get_secret_value().strip()


def _now() -> datetime:
    return datetime.now(UTC)


def wait_until(
    moment: datetime,
    beat: Callable[[], None],
    *,
    now: Callable[[], datetime] = _now,
    sleep: Callable[[float], None] = time.sleep,
    step: float = HEARTBEAT_SECONDS,
) -> None:
    """Espera hasta ``moment`` a tramos de ``step`` segundos, latiendo al empezar cada uno (RNF-FIA-02).

    Un solo sueño de horas no se distingue de un programador colgado. Late también al llegar la
    hora, justo antes de copiar.
    """
    while True:
        beat()
        remaining = (moment - now()).total_seconds()
        if remaining <= 0:
            return
        sleep(min(step, remaining))


def beat_waiting(
    path: Path,
    *,
    since: float,
    responds: Callable[[], bool],
    clock: Callable[[], float] = time.time,
) -> None:
    """El latido de la espera: sigue vivo, y si MongoDB le responde."""
    write_heartbeat(
        path,
        Heartbeat(moment=clock(), state=SchedulerState.WAITING, since=since, mongodb=responds()),
    )


def beat_copying(path: Path, *, clock: Callable[[], float] = time.time) -> None:
    """Empieza una copia: mientras dure no late, y su comprobación lo sabe."""
    moment = clock()
    write_heartbeat(
        path, Heartbeat(moment=moment, state=SchedulerState.COPYING, since=moment, mongodb=True)
    )


async def _ping(settings: Settings) -> None:
    client = create_client(settings)
    try:
        await ping(client, settings.mongo_database)
    finally:
        await client.close()


def _responds(settings: Settings) -> bool:
    """Si MongoDB responde a este servicio con sus credenciales, la misma sonda que la aplicación."""
    try:
        asyncio.run(_ping(settings))
    except Exception:  # cualquier fallo de la sonda, plazo incluido, es una base que no responde
        return False
    return True


def _waiting_beat(settings: Settings, *, since: float) -> Callable[[], None]:
    def beat() -> None:
        beat_waiting(HEARTBEAT_PATH, since=since, responds=lambda: _responds(settings))

    return beat


def _scheduled(settings: Settings, copies: BackupSettings, passphrase: str) -> int:
    """Una copia cada día a la hora configurada, y fuera las caducadas. No termina nunca.

    Es el servicio ``copias`` de la Tabla 26. La espera es hasta el próximo momento y no una cuenta
    de horas: si el contenedor se reinicia, la programación no se descoloca. Se hace a tramos, con
    un latido en cada uno, que es lo que mira su comprobación de estado (RNF-FIA-02).
    """
    directory = Path(copies.directory)
    directory.mkdir(parents=True, exist_ok=True)
    print(
        f"Copias programadas: cada día a las {copies.hour:02d}:00 UTC en {directory}, "
        f"cifradas y conservadas {copies.days} días.",
        flush=True,
    )
    while True:
        moment = next_run(datetime.now(UTC), hour=copies.hour)
        print(f"Siguiente copia: {moment:%Y-%m-%d %H:%M} UTC.", flush=True)
        wait_until(moment, _waiting_beat(settings, since=time.time()))
        beat_copying(HEARTBEAT_PATH)
        archive = directory / copy_name(datetime.now(UTC), encrypted=True)
        try:
            manifest = asyncio.run(_backup(settings, archive, passphrase))
        except BackupError as error:
            # Un fallo no detiene la programación: mañana se vuelve a intentar, y mientras
            # tanto las copias anteriores siguen ahí (RNF-FIA-02).
            print(
                f"Error: la copia de {archive.name} no se ha hecho: {error}",
                file=sys.stderr,
                flush=True,
            )
            continue
        print(f"Copia hecha en {archive}: {_summary(manifest)}.", flush=True)
        for expired in outdated(directory, now=datetime.now(UTC), days=copies.days):
            expired.unlink()
            print(f"Copia caducada borrada: {expired.name}.", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="copia_seguridad.py",
        description="Copia de seguridad y restauración de la base de datos de la Calculadora Estadística UDA.",
    )
    orders = parser.add_subparsers(dest="orden", required=True)
    backup = orders.add_parser("respaldar", help="copia la base configurada en CE_MONGO_BD")
    backup.add_argument("--archivo", type=Path, required=True)
    verify = orders.add_parser("verificar", help="comprueba la integridad de una copia")
    verify.add_argument("--archivo", type=Path, required=True)
    restore = orders.add_parser("restaurar", help="restaura una copia en una base vacía")
    restore.add_argument("--archivo", type=Path, required=True)
    restore.add_argument("--base", required=True, help="base de destino, que debe estar vacía")
    orders.add_parser("programar", help="una copia cifrada cada día, borrando las caducadas")
    arguments = parser.parse_args(argv)

    try:
        passphrase = _passphrase()
        if arguments.orden == "verificar":
            with _readable(arguments.archivo, passphrase) as readable:
                manifest = verify_archive(readable)
            cifrada = " cifrada" if is_encrypted(arguments.archivo) else ""
            print(f"Copia{cifrada} íntegra: {_summary(manifest)} de la base «{manifest.database}».")
            return 0

        settings = Settings()  # type: ignore[call-arg]
        if arguments.orden in {"respaldar", "programar"}:
            if not passphrase:
                raise BackupError(
                    "sin CE_CLAVE_COPIAS no se escribe ninguna copia: RNF-PRI-07 exige "
                    "que se almacenen cifradas"
                )
            if not openssl_available():
                raise BackupError("no hay openssl con el que cifrar la copia")
        if arguments.orden == "programar":
            return _scheduled(settings, BackupSettings(), passphrase)  # type: ignore[call-arg]
        if arguments.orden == "respaldar":
            manifest = asyncio.run(_backup(settings, arguments.archivo, passphrase))
            print(f"Copia cifrada hecha en {arguments.archivo}: {_summary(manifest)}.")
            return 0

        manifest = asyncio.run(_restore(settings, arguments.archivo, arguments.base, passphrase))
        print(
            f"Restaurada en «{arguments.base}», con la integridad comprobada: {_summary(manifest)}."
        )
        return 0
    except BackupError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
