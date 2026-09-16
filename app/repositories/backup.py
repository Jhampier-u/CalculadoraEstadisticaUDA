"""Copia de seguridad y restauración de la base de datos (RNF-BDD-04).

La usa ``scripts/copia_seguridad.py``, que documenta cómo ejecutarla.

**Formato.** Un archivo ZIP con un manifiesto y un archivo BSON por colección:

- ``manifiesto.json``: base de origen, fecha y, por colección, número de documentos, huella
  SHA-256 e índices, incluido el TTL con su ``expireAfterSeconds``;
- ``colecciones/<nombre>.bson``: los documentos tal como los guarda MongoDB, byte a byte y
  ordenados por ``_id``. La huella es la de ese archivo.

Se lee con PyMongo, sin herramientas de MongoDB instaladas: la imagen de la aplicación
puede hacer la copia con lo que ya lleva.

**Restauración.** Solo en una base vacía, y en este orden:

1. se comprueba el archivo entero, huella y número de documentos de cada colección, antes
   de escribir nada: una copia dañada no deja una base a medias;
2. se insertan los documentos;
3. se comprueba la base: mismos documentos, byte a byte, que la copia;
4. se crean los índices y se comprueba que son los de la copia. El TTL va al final: si se
   creara antes, podría borrar documentos caducados mientras se comprueban.

**Lo que caduca no se copia** (RNF-PRI-07, E-27): el trabajo de las sesiones anónimas vive 24
horas y no puede sobrevivir en una copia que se guarda días. La copia lleva lo que la base
guarda sin fecha.

El cifrado del archivo y la programación diaria son de :mod:`app.services.backups` (E-26):
aquí se copia y se restaura, y lo que se escriba en el disco lo cifra quien llama.
"""

from __future__ import annotations

import hashlib
import struct
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Any, Final

from bson import json_util
from bson.codec_options import CodecOptions
from bson.raw_bson import RawBSONDocument
from pymongo import IndexModel
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

__all__ = [
    "FORMAT",
    "BackupError",
    "BackupManifest",
    "CollectionBackup",
    "create_backup",
    "restore_backup",
    "verify_archive",
]

FORMAT: Final = "ce-uda-copia/1"
MANIFEST_NAME: Final = "manifiesto.json"
_BATCH: Final = 1000
_RAW: Final = CodecOptions(document_class=RawBSONDocument, tz_aware=True)
_JSON = json_util.JSONOptions(json_mode=json_util.JSONMode.CANONICAL, tz_aware=True)


class BackupError(Exception):
    """La copia no se puede hacer o restaurar, con el motivo."""


@dataclass(frozen=True, slots=True)
class CollectionBackup:
    name: str
    documents: int
    sha256: str
    indexes: tuple[dict[str, Any], ...]


@dataclass(frozen=True, slots=True)
class BackupManifest:
    database: str
    created_at: datetime
    collections: tuple[CollectionBackup, ...]


def _entry(name: str) -> str:
    return f"colecciones/{name}.bson"


def _index_specs(information: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Los índices tal como se recrean: nombre, claves y opciones, sin versión interna."""
    return [
        {"name": name, **{k: v for k, v in spec.items() if k not in {"v", "ns"}}}
        for name, spec in sorted(information.items())
    ]


def _parse_manifest(raw: str | bytes) -> BackupManifest:
    try:
        data = json_util.loads(raw, json_options=_JSON)
        if data["formato"] != FORMAT:
            raise BackupError(
                f"La copia tiene el formato {data['formato']!r}, y se esperaba {FORMAT!r}."
            )
        return BackupManifest(
            database=data["base"],
            created_at=data["creadaEn"],
            collections=tuple(
                CollectionBackup(
                    name=item["nombre"],
                    documents=item["documentos"],
                    sha256=item["sha256"],
                    indexes=tuple(
                        {**index, "key": [tuple(pair) for pair in index["key"]]}
                        for index in item["indices"]
                    ),
                )
                for item in data["colecciones"]
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise BackupError("El manifiesto de la copia no es válido.") from error


def _documents(stream: IO[bytes]) -> Iterator[bytes]:
    """Los documentos BSON de un archivo, uno a uno, cada uno con su longitud en cabeza."""
    while header := stream.read(4):
        if len(header) < 4:
            raise ValueError("documento cortado")
        (length,) = struct.unpack("<i", header)
        if length < 5:
            raise ValueError("longitud imposible")
        rest = stream.read(length - 4)
        if len(rest) != length - 4:
            raise ValueError("documento cortado")
        yield header + rest


def _raw(db: AsyncDatabase[dict[str, Any]], name: str) -> AsyncCollection[RawBSONDocument]:
    """La colección leída sin decodificar: cada documento, con los bytes que guarda MongoDB."""
    return db.with_options(codec_options=_RAW)[name]


async def _collection_digest(db: AsyncDatabase[dict[str, Any]], name: str) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    async for document in _raw(db, name).find({}, sort=[("_id", 1)]):
        digest.update(document.raw)
        count += 1
    return count, digest.hexdigest()


PERMANENT: Final = {"expiraEn": None}
"""Lo que entra en una copia: lo que no caduca (E-27, RNF-PRI-07).

Lo de una sesión anónima vive 24 horas en la base; en una copia viviría lo que la copia, siete
días por defecto. La copia se sujeta a la misma política de conservación que los datos vivos
si no lleva nada que caduque: las cuentas con sus datos, el catálogo, el tutorial y la
auditoría. En MongoDB, un campo nulo y uno que no existe se buscan igual, así que las
colecciones que no conocen la caducidad entran enteras.
"""


async def create_backup(
    db: AsyncDatabase[dict[str, Any]], destination: Path, *, now: datetime
) -> BackupManifest:
    """Copia de cada colección lo que no caduca en un archivo, y devuelve su manifiesto."""
    partial = destination.with_name(destination.name + ".parcial")
    names = sorted(
        name for name in await db.list_collection_names() if not name.startswith("system.")
    )
    summaries: list[dict[str, Any]] = []
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            digest = hashlib.sha256()
            count = 0
            with archive.open(_entry(name), "w", force_zip64=True) as entry:
                async for document in _raw(db, name).find(PERMANENT, sort=[("_id", 1)]):
                    entry.write(document.raw)
                    digest.update(document.raw)
                    count += 1
            summaries.append(
                {
                    "nombre": name,
                    "documentos": count,
                    "sha256": digest.hexdigest(),
                    "indices": _index_specs(await db[name].index_information()),
                }
            )
        manifest = json_util.dumps(
            {"formato": FORMAT, "base": db.name, "creadaEn": now, "colecciones": summaries},
            json_options=_JSON,
            indent=2,
            ensure_ascii=False,
        )
        archive.writestr(MANIFEST_NAME, manifest)
    partial.replace(destination)
    return _parse_manifest(manifest)


def verify_archive(source: Path) -> BackupManifest:
    """Comprueba la huella y el número de documentos de cada colección de una copia.

    Raises:
        BackupError: si falta algo o una colección no coincide con su manifiesto.
    """
    try:
        with zipfile.ZipFile(source) as archive:
            manifest = _parse_manifest(archive.read(MANIFEST_NAME))
            for collection in manifest.collections:
                digest = hashlib.sha256()
                count = 0
                try:
                    with archive.open(_entry(collection.name)) as entry:
                        for document in _documents(entry):
                            digest.update(document)
                            count += 1
                except (KeyError, ValueError, zipfile.BadZipFile) as error:
                    raise BackupError(f"La copia de «{collection.name}» está dañada.") from error
                if (count, digest.hexdigest()) != (collection.documents, collection.sha256):
                    raise BackupError(
                        f"La copia de «{collection.name}» está dañada: no coincide con su manifiesto."
                    )
    except (KeyError, zipfile.BadZipFile, OSError) as error:
        raise BackupError("El archivo no es una copia de seguridad legible.") from error
    return manifest


async def restore_backup(source: Path, db: AsyncDatabase[dict[str, Any]]) -> BackupManifest:
    """Restaura una copia en una base vacía y comprueba que la base queda idéntica.

    Raises:
        BackupError: si la copia está dañada, la base no está vacía o la base restaurada
            no coincide con la copia.
    """
    manifest = verify_archive(source)
    existing = [name for name in await db.list_collection_names() if not name.startswith("system.")]
    if existing:
        raise BackupError(
            f"La base «{db.name}» no está vacía: tiene {len(existing)} colecciones. "
            "Se restaura siempre en una base vacía."
        )

    with zipfile.ZipFile(source) as archive:
        for collection in manifest.collections:
            await db.create_collection(collection.name)
            target = _raw(db, collection.name)
            batch: list[RawBSONDocument] = []
            with archive.open(_entry(collection.name)) as entry:
                for document in _documents(entry):
                    batch.append(RawBSONDocument(document))
                    if len(batch) == _BATCH:
                        await target.insert_many(batch, ordered=True)
                        batch = []
            if batch:
                await target.insert_many(batch, ordered=True)

    for collection in manifest.collections:
        if await _collection_digest(db, collection.name) != (
            collection.documents,
            collection.sha256,
        ):
            raise BackupError(
                f"La colección «{collection.name}» restaurada no coincide con la copia."
            )

    for collection in manifest.collections:
        models = [
            IndexModel(
                index["key"],
                **{k: v for k, v in index.items() if k != "key"},
            )
            for index in collection.indexes
            if index["name"] != "_id_"
        ]
        # Los TTL, al final: nada caduca mientras se comprueban los documentos.
        models.sort(key=lambda model: "expireAfterSeconds" in model.document)
        if models:
            await db[collection.name].create_indexes(models)
        restored = tuple(
            {**index, "key": [tuple(pair) for pair in index["key"]]}
            for index in _index_specs(await db[collection.name].index_information())
        )
        if restored != collection.indexes:
            raise BackupError(
                f"Los índices de «{collection.name}» restaurados no son los de la copia."
            )
    return manifest
