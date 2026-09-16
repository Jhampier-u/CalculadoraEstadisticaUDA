"""Copias de seguridad cifradas y programadas (E-26, RNF-PRI-07, Tabla 26).

RNF-PRI-07 pide dos cosas de una copia de seguridad: que se almacene **cifrada** y que se
sujete a **la misma política de conservación** que los datos vivos. Aquí se comprueban las
dos, con el cifrador de verdad y sin sustitutos:

- cifrar y descifrar devuelve el archivo byte a byte;
- el archivo cifrado no deja ver nada del original, ni siquiera la cabecera de su ZIP;
- una contraseña equivocada o un archivo manipulado se rechazan **siempre**, no casi
  siempre, y sin dejar un archivo a medias;
- la conservación borra lo caducado **y solo lo caducado**: un archivo que no haya escrito
  este programa no se borra jamás, aunque comparta directorio.

El cifrado lo hace ``openssl``, que ya está en la imagen —la usa el propio arranque para
generar sus secretos y su certificado— y en cualquier máquina de desarrollo con Git. La
autenticación la hace ``hmac`` de la biblioteca estándar. No se añade ninguna dependencia.

Escritas antes que la implementación.
"""

from __future__ import annotations

import os
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services.backups import (
    ENCRYPTED_SUFFIX,
    CipherError,
    copy_moment,
    copy_name,
    decrypt,
    encrypt,
    is_encrypted,
    next_run,
    openssl_available,
    outdated,
)

CLAVE = "una-contrasena-larga-de-copias-2026"

pytestmark = pytest.mark.skipif(
    not openssl_available(), reason="el cifrado de las copias necesita openssl en el PATH"
)


@pytest.fixture
def copia(tmp_path: Path) -> Path:
    """Un archivo con la forma de una copia: un ZIP con su manifiesto y una colección."""
    archivo = tmp_path / "ce_uda-20260916-0300.zip"
    with zipfile.ZipFile(archivo, "w") as zip_archivo:
        zip_archivo.writestr("manifiesto.json", '{"base": "ce_uda", "formato": "ce-uda-copia/1"}')
        zip_archivo.writestr("colecciones/conjuntos.bson", b"\x16\x00\x00\x00datos de usuario")
    return archivo


# ─────────────────────────────── cifrado (RNF-PRI-07) ───────────────────────────────


def test_cifrar_y_descifrar_devuelve_el_archivo_intacto(copia: Path, tmp_path: Path) -> None:
    original = copia.read_bytes()
    cifrada = tmp_path / (copia.name + ENCRYPTED_SUFFIX)
    devuelta = tmp_path / "devuelta.zip"

    encrypt(copia, cifrada, CLAVE)
    decrypt(cifrada, devuelta, CLAVE)

    assert devuelta.read_bytes() == original


def test_el_archivo_cifrado_no_deja_ver_nada_del_original(copia: Path, tmp_path: Path) -> None:
    """Una copia guardada fuera del servidor no debe revelar ni un dato ni su estructura."""
    cifrada = tmp_path / (copia.name + ENCRYPTED_SUFFIX)
    encrypt(copia, cifrada, CLAVE)

    contenido = cifrada.read_bytes()
    assert b"PK\x03\x04" not in contenido  # ni la cabecera del ZIP
    assert b"manifiesto.json" not in contenido
    assert b"datos de usuario" not in contenido
    assert CLAVE.encode() not in contenido


def test_una_copia_cifrada_se_reconoce_por_dentro(copia: Path, tmp_path: Path) -> None:
    """Por su contenido, no por su nombre: renombrarla no la convierte en otra cosa."""
    cifrada = tmp_path / "sin-sufijo-ninguno"
    encrypt(copia, cifrada, CLAVE)

    assert is_encrypted(cifrada)
    assert not is_encrypted(copia)
    assert not is_encrypted(tmp_path / "no-existe")


def test_dos_cifrados_del_mismo_archivo_no_son_iguales(copia: Path, tmp_path: Path) -> None:
    """Cada copia lleva su propia sal: dos copias iguales no se delatan comparándolas."""
    primera = tmp_path / "primera.cifrada"
    segunda = tmp_path / "segunda.cifrada"
    encrypt(copia, primera, CLAVE)
    encrypt(copia, segunda, CLAVE)
    assert primera.read_bytes() != segunda.read_bytes()


def test_una_contrasena_equivocada_no_descifra_ni_deja_restos(copia: Path, tmp_path: Path) -> None:
    cifrada = tmp_path / (copia.name + ENCRYPTED_SUFFIX)
    encrypt(copia, cifrada, CLAVE)
    devuelta = tmp_path / "devuelta.zip"

    with pytest.raises(CipherError):
        decrypt(cifrada, devuelta, "otra-contrasena-completamente-distinta")

    assert not devuelta.exists()


@pytest.mark.parametrize("posicion", [0, 20, 40, 80, -1])
def test_un_archivo_manipulado_se_rechaza_siempre(
    copia: Path, tmp_path: Path, posicion: int
) -> None:
    """Se autentica antes de descifrar: la manipulación se detecta con certeza, no casi."""
    cifrada = tmp_path / (copia.name + ENCRYPTED_SUFFIX)
    encrypt(copia, cifrada, CLAVE)
    contenido = bytearray(cifrada.read_bytes())
    contenido[posicion] ^= 0xFF
    cifrada.write_bytes(bytes(contenido))

    with pytest.raises(CipherError):
        decrypt(cifrada, tmp_path / "devuelta.zip", CLAVE)


def test_un_archivo_que_no_es_una_copia_cifrada_se_rechaza(copia: Path, tmp_path: Path) -> None:
    with pytest.raises(CipherError):
        decrypt(copia, tmp_path / "devuelta.zip", CLAVE)


def test_sin_contrasena_no_se_cifra(copia: Path, tmp_path: Path) -> None:
    """Una contraseña vacía cifraría con una clave conocida: es peor que no cifrar."""
    with pytest.raises(CipherError):
        encrypt(copia, tmp_path / "vacia.cifrada", "")


def test_la_contrasena_no_viaja_en_la_linea_de_ordenes(
    copia: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Quien pueda listar los procesos del servidor no debe poder leer la contraseña."""
    import subprocess

    ordenes: list[list[str]] = []
    original = subprocess.run

    def espia(orden: list[str], **opciones: object) -> object:
        ordenes.append(list(orden))
        return original(orden, **opciones)  # type: ignore[call-overload]

    monkeypatch.setattr("app.services.backups.subprocess.run", espia)
    encrypt(copia, tmp_path / "cifrada", CLAVE)

    assert ordenes, "no se ha llamado a ningún proceso"
    assert all(CLAVE not in argumento for orden in ordenes for argumento in orden)


# ────────────────────── conservación: ni más ni menos (RNF-PRI-07) ──────────────────────


def test_el_nombre_de_una_copia_lleva_su_momento() -> None:
    momento = datetime(2026, 9, 16, 3, 0, tzinfo=UTC)
    assert copy_name(momento, encrypted=False) == "ce_uda-20260916-0300.zip"
    assert copy_name(momento, encrypted=True) == "ce_uda-20260916-0300.zip.cifrada"
    assert copy_moment(Path(copy_name(momento, encrypted=True))) == momento


@pytest.mark.parametrize(
    "nombre",
    ["conjuntos.zip", "ce_uda.zip", "ce_uda-20260916.zip", "ce_uda-20261316-0300.zip", "notas.txt"],
)
def test_lo_que_no_ha_escrito_este_programa_no_tiene_momento(nombre: str) -> None:
    assert copy_moment(Path(nombre)) is None


def _copia(directorio: Path, momento: datetime) -> Path:
    archivo = directorio / copy_name(momento, encrypted=True)
    archivo.write_bytes(b"contenido cifrado")
    return archivo


def test_se_borra_lo_caducado_y_nada_mas(tmp_path: Path) -> None:
    ahora = datetime(2026, 9, 16, 3, 0, tzinfo=UTC)
    reciente = _copia(tmp_path, ahora - timedelta(days=6))
    justo = _copia(tmp_path, ahora - timedelta(days=7))
    vieja = _copia(tmp_path, ahora - timedelta(days=8))
    antigua = _copia(tmp_path, ahora - timedelta(days=90))

    caducadas = outdated(tmp_path, now=ahora, days=7)

    assert set(caducadas) == {vieja, antigua}
    assert reciente.exists() and justo.exists()


def test_la_conservacion_no_toca_un_archivo_ajeno(tmp_path: Path) -> None:
    """Un directorio de copias puede contener otras cosas. No son nuestras."""
    ahora = datetime(2026, 9, 16, 3, 0, tzinfo=UTC)
    _copia(tmp_path, ahora - timedelta(days=90))
    ajenos = [tmp_path / "tesis.zip", tmp_path / "ce_uda.zip", tmp_path / "LEEME.txt"]
    for ajeno in ajenos:
        ajeno.write_text("de otro", encoding="utf-8")
    (tmp_path / "subdirectorio").mkdir()

    caducadas = outdated(tmp_path, now=ahora, days=7)

    assert all(ajeno not in caducadas for ajeno in ajenos)
    assert len(caducadas) == 1


def test_un_directorio_que_no_existe_no_tiene_nada_caducado(tmp_path: Path) -> None:
    assert outdated(tmp_path / "todavia-no", now=datetime.now(UTC), days=7) == ()


# ─────────────────────────────── programación (Tabla 26) ───────────────────────────────

Momento = tuple[int, int, int, int, int]


@pytest.mark.parametrize(
    ("ahora", "esperado"),
    [
        ((2026, 9, 16, 2, 30), (2026, 9, 16, 3, 0)),
        ((2026, 9, 16, 3, 0), (2026, 9, 17, 3, 0)),
        ((2026, 9, 16, 4, 0), (2026, 9, 17, 3, 0)),
        ((2026, 9, 16, 23, 59), (2026, 9, 17, 3, 0)),
        ((2026, 12, 31, 23, 0), (2027, 1, 1, 3, 0)),
    ],
)
def test_la_siguiente_copia_es_siempre_la_proxima_hora_en_punto(
    ahora: Momento, esperado: Momento
) -> None:
    """A la hora exacta se programa la del día siguiente: si no, la copia se repetiría."""
    assert next_run(datetime(*ahora, tzinfo=UTC), hour=3) == datetime(*esperado, tzinfo=UTC)


def test_la_hora_de_la_copia_se_configura() -> None:
    ahora = datetime(2026, 9, 16, 12, 0, tzinfo=UTC)
    assert next_run(ahora, hour=23) == datetime(2026, 9, 16, 23, 0, tzinfo=UTC)
    assert next_run(ahora, hour=0) == datetime(2026, 9, 17, 0, 0, tzinfo=UTC)


def test_las_copias_se_programan_en_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """El servidor puede estar en cualquier huso; la programación no depende de ello."""
    monkeypatch.setenv("TZ", "America/Guayaquil")
    if hasattr(os, "tzset"):  # no existe en Windows
        os.tzset()
    siguiente = next_run(datetime(2026, 9, 16, 2, 30, tzinfo=UTC), hour=3)
    assert siguiente.tzinfo is UTC
    assert siguiente.hour == 3
