"""Copias de seguridad cifradas y programadas (E-26, RNF-PRI-07).

RNF-PRI-07 pide que las copias «se almacenen cifradas y se sujeten a la misma política de
conservación». Lo que hace este módulo es exactamente eso, y nada más: quién copia qué y en
qué orden vive en :mod:`app.repositories.backup`, y quién lo ejecuta, en
``scripts/copia_seguridad.py``.

**Sin dependencias nuevas.** Python no trae cifrado en su biblioteca estándar. En lugar de
añadir una biblioteca por una sola función, cifra ``openssl``, que ya está en la imagen —lo
usa el arranque para generar sus secretos y su certificado— y en cualquier máquina de
desarrollo con Git. La autenticación la pone :mod:`hmac`, que sí es estándar.

**Cifrar y después autenticar.** El formato es::

    CE-UDA-COPIA-CIFRADA/1\\n   23 bytes, para reconocer el archivo por dentro
    sal                         16 bytes al azar, de los que sale la clave del sello
    cifrado                     lo que escribe «openssl enc -aes-256-cbc -pbkdf2»
    sello                       32 bytes: HMAC-SHA256 de todo lo anterior

El sello se comprueba **antes** de descifrar. Sin él, una contraseña equivocada se detectaría
solo por el relleno del último bloque, que es correcto por casualidad una vez de cada
doscientas cincuenta y seis: una copia restaurada a medias, no un error. Con él, una copia
manipulada o una contraseña equivocada se rechazan siempre.

**La contraseña no viaja en la línea de órdenes.** Se le pasa a ``openssl`` en una variable
de entorno del proceso hijo, que no aparece en la lista de procesos del servidor.

**Nada se borra por si acaso.** :func:`outdated` solo devuelve archivos cuyo nombre ha
escrito :func:`copy_name`. Un directorio de copias puede contener otras cosas, y no son
nuestras.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

__all__ = [
    "ENCRYPTED_SUFFIX",
    "ITERATIONS",
    "PASSPHRASE_VARIABLE",
    "CipherError",
    "copy_moment",
    "copy_name",
    "decrypt",
    "encrypt",
    "is_encrypted",
    "next_run",
    "openssl_available",
    "outdated",
]

HEADER: Final = b"CE-UDA-COPIA-CIFRADA/1\n"
SALT_BYTES: Final = 16
SEAL_BYTES: Final = 32
CIPHER: Final = "aes-256-cbc"
ITERATIONS: Final = 600_000
"""Iteraciones de PBKDF2, tanto en el cifrado como en la clave del sello (OWASP, 2023)."""

ENCRYPTED_SUFFIX: Final = ".cifrada"
PASSPHRASE_VARIABLE: Final = "CE_CLAVE_COPIAS"

_CHUNK: Final = 1 << 20
_NAME: Final = re.compile(r"ce_uda-(\d{8}-\d{4})\.zip(?:\.cifrada)?$")
_MOMENT_FORMAT: Final = "%Y%m%d-%H%M"
#: Variables que el proceso hijo necesita para arrancar, además de la contraseña. En Windows
#: un proceso sin SYSTEMROOT no encuentra sus bibliotecas del sistema.
_INHERITED: Final = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")


class CipherError(RuntimeError):
    """La copia no se ha podido cifrar o descifrar, con el motivo."""


def openssl_available() -> bool:
    """Si hay un ``openssl`` con el que cifrar. Sin él no se escribe ninguna copia."""
    return shutil.which("openssl") is not None


def _mac_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, ITERATIONS, SEAL_BYTES)


def _openssl(arguments: list[str], passphrase: str) -> None:
    """Ejecuta openssl con la contraseña en el entorno del hijo, nunca en sus argumentos."""
    program = shutil.which("openssl")
    if program is None:
        raise CipherError("no hay openssl con el que cifrar la copia")
    environment = {name: os.environ[name] for name in _INHERITED if name in os.environ}
    environment[PASSPHRASE_VARIABLE] = passphrase
    process = subprocess.run(
        [program, *arguments, "-pass", f"env:{PASSPHRASE_VARIABLE}"],
        env=environment,
        capture_output=True,
        check=False,
    )
    if process.returncode != 0:
        # El mensaje de openssl no lleva la contraseña, pero sí rutas del servidor: no sale
        # de aquí (RNF-SEG-06). Lo que distingue los casos es que haya fallado.
        raise CipherError("openssl no ha podido procesar la copia")


def _cipher_arguments(source: Path, target: Path, *, decrypting: bool) -> list[str]:
    return [
        "enc",
        "-d" if decrypting else "-e",
        f"-{CIPHER}",
        "-pbkdf2",
        "-iter",
        str(ITERATIONS),
        "-salt",
        "-in",
        str(source),
        "-out",
        str(target),
    ]


def encrypt(source: Path, target: Path, passphrase: str) -> None:
    """Cifra ``source`` en ``target``. ``target`` solo existe si la operación ha terminado.

    Raises:
        CipherError: sin contraseña, sin openssl o si el cifrado falla.
    """
    if not passphrase.strip():
        raise CipherError("la contraseña de las copias está vacía")
    with tempfile.TemporaryDirectory(prefix="ce-copia-") as workshop:
        raw = Path(workshop) / "cifrado"
        _openssl(_cipher_arguments(source, raw, decrypting=False), passphrase)
        salt = secrets.token_bytes(SALT_BYTES)
        seal = hmac.new(_mac_key(passphrase, salt), HEADER + salt, hashlib.sha256)
        partial = target.with_name(target.name + ".parcial")
        try:
            with partial.open("wb") as output, raw.open("rb") as entry:
                output.write(HEADER)
                output.write(salt)
                for block in iter(lambda: entry.read(_CHUNK), b""):
                    seal.update(block)
                    output.write(block)
                output.write(seal.digest())
        except OSError as error:
            partial.unlink(missing_ok=True)
            raise CipherError("no se ha podido escribir la copia cifrada") from error
        partial.replace(target)


def _seal_matches(source: Path, passphrase: str) -> bool:
    """Comprueba el sello leyendo el archivo una vez, sin cargarlo entero en memoria."""
    size = source.stat().st_size
    ciphered = size - len(HEADER) - SALT_BYTES - SEAL_BYTES
    with source.open("rb") as entry:
        if entry.read(len(HEADER)) != HEADER:
            return False
        salt = entry.read(SALT_BYTES)
        seal = hmac.new(_mac_key(passphrase, salt), HEADER + salt, hashlib.sha256)
        remaining = ciphered
        while remaining > 0:
            block = entry.read(min(_CHUNK, remaining))
            if not block:
                return False
            seal.update(block)
            remaining -= len(block)
        return hmac.compare_digest(seal.digest(), entry.read(SEAL_BYTES))


def decrypt(source: Path, target: Path, passphrase: str) -> None:
    """Descifra ``source`` en ``target``, comprobando antes que nadie la ha tocado.

    Raises:
        CipherError: si no es una copia cifrada, si la contraseña no es la suya o si el
            archivo se ha manipulado. ``target`` no llega a existir en ninguno de los casos.
    """
    if not passphrase.strip():
        raise CipherError("la contraseña de las copias está vacía")
    if not is_encrypted(source):
        raise CipherError(f"{source.name} no es una copia cifrada de la calculadora")
    if not _seal_matches(source, passphrase):
        raise CipherError(f"{source.name} se ha manipulado o la contraseña no es la suya")
    with tempfile.TemporaryDirectory(prefix="ce-copia-") as workshop:
        raw = Path(workshop) / "cifrado"
        body = source.read_bytes()[len(HEADER) + SALT_BYTES : -SEAL_BYTES]
        raw.write_bytes(body)
        plain = Path(workshop) / "copia.zip"
        _openssl(_cipher_arguments(raw, plain, decrypting=True), passphrase)
        shutil.move(str(plain), str(target))


def is_encrypted(path: Path) -> bool:
    """Si el archivo es una copia cifrada, por lo que lleva dentro y no por su nombre."""
    try:
        with path.open("rb") as entry:
            return entry.read(len(HEADER)) == HEADER
    except OSError:
        return False


# ───────────────────────── nombres, conservación y programación ─────────────────────────


def copy_name(moment: datetime, *, encrypted: bool) -> str:
    """El nombre de la copia de un momento. Lleva la fecha porque de ella depende borrarla."""
    stem = f"ce_uda-{moment.astimezone(UTC):{_MOMENT_FORMAT}}.zip"
    return stem + ENCRYPTED_SUFFIX if encrypted else stem


def copy_moment(path: Path) -> datetime | None:
    """El momento de una copia nuestra; nada si el archivo no lo ha escrito :func:`copy_name`."""
    found = _NAME.fullmatch(path.name)
    if found is None:
        return None
    try:
        return datetime.strptime(found[1], _MOMENT_FORMAT).replace(tzinfo=UTC)
    except ValueError:  # una fecha imposible en un nombre con la forma correcta
        return None


def outdated(directory: Path, *, now: datetime, days: int) -> tuple[Path, ...]:
    """Las copias del directorio más antiguas que la política de conservación.

    RNF-PRI-07: la copia se sujeta a la misma política que los datos vivos, así que una
    copia no puede guardar indefinidamente lo que la sesión anónima borró a las 24 horas.
    No borra nada: devuelve qué sobra, y quien llama decide.
    """
    if not directory.is_dir():
        return ()
    limit = now - timedelta(days=days)
    caducadas = [
        archivo
        for archivo in directory.iterdir()
        if archivo.is_file() and (momento := copy_moment(archivo)) is not None and momento < limit
    ]
    return tuple(sorted(caducadas))


def next_run(now: datetime, *, hour: int) -> datetime:
    """El próximo momento de copia: la siguiente vez que den las ``hour`` en punto, en UTC.

    Estrictamente posterior a ``now``: a la hora exacta se programa la del día siguiente, o
    la copia recién hecha volvería a programarse para el mismo instante.
    """
    moment = now.astimezone(UTC)
    candidate = moment.replace(hour=hour, minute=0, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)
