"""Modelos de documento de las colecciones de la Tabla 22 (RNF-BDD-03).

Todo documento se valida con su modelo antes de escribirse, y se vuelve a validar al
leerse. Los campos llevan en la base de datos los nombres del modelo de dominio de la ERS,
en español, como en la interfaz de programación.

Tres reglas que los modelos imponen por construcción:

- **Sin campos no declarados.** Nada llega a la base de datos si no está en el modelo: un
  usuario no puede guardar su nombre ni su teléfono (RF-SES-09), ni un documento puede
  arrastrar campos de una petición.
- **Tipos estrictos.** Una celda es un número finito, un texto o nada; un propietario es
  una huella con forma fija. Un operador de MongoDB, como ``{"$ne": ""}``, no es ninguna
  de las dos cosas, así que no puede colarse en un documento ni en un filtro.
- **Fechas con zona horaria, al milisegundo**, que es la precisión con que MongoDB las
  guarda: un documento leído es igual al que se escribió.

Una actualización parcial, con ``$set``, ``$unset`` o ``$inc``, no escribe un documento entero,
pero lo deja: antes de escribirla se lee el documento y se valida con su modelo el que resultaría
(:meth:`DocumentModel.updated`, :meth:`BlockDocument.check_update`).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, ClassVar, Literal, Self

from bson import ObjectId
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainValidator,
    StrictBytes,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

from app.schemas.common import (
    CORE_SCALE,
    CalculationOptions,
    ManualIntervals,
    MeasurementScale,
    NonBlankText,
)
from app.schemas.datasets import DataOrigin
from app.sessions import OWNER_PATTERN
from core.models import DomainError
from core.scales import Typing

__all__ = [
    "AnalysisBlockDocument",
    "AnalysisDocument",
    "AuditEntryDocument",
    "BlockDocument",
    "CatalogEntryDocument",
    "ColumnDocument",
    "DatasetDocument",
    "DocumentModel",
    "RowBlockDocument",
    "TutorialContentDocument",
    "UserDocument",
    "to_mongo_precision",
]


def to_mongo_precision(moment: datetime) -> datetime:
    """Una fecha en UTC y al milisegundo, como la devuelve MongoDB."""
    moment = moment.astimezone(UTC)
    return moment.replace(microsecond=moment.microsecond // 1000 * 1000)


def _object_id(value: object) -> ObjectId:
    if not isinstance(value, ObjectId):
        raise ValueError("se esperaba un ObjectId")
    return value


MongoDatetime = Annotated[AwareDatetime, AfterValidator(to_mongo_precision)]
ObjectIdField = Annotated[ObjectId, PlainValidator(_object_id)]
OwnerId = Annotated[StrictStr, StringConstraints(pattern=OWNER_PATTERN)]
StoredCell = StrictInt | StrictFloat | StrictStr | None
"""Una celda guardada: número finito, texto o nada. Los tipos estrictos rechazan los lógicos."""


class DocumentModel(BaseModel):
    """Base de los documentos: estrictos, inmutables y con los nombres de la base de datos."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_by_alias=True,
        validate_by_name=True,
        allow_inf_nan=False,
        arbitrary_types_allowed=True,
    )

    def to_mongo(self) -> dict[str, Any]:
        """El documento tal como se escribe, sin ``_id``."""
        return self.model_dump(by_alias=True, mode="python")

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> Self:
        """El documento leído, validado. El ``_id`` lo conserva quien lee."""
        return cls.model_validate({key: value for key, value in document.items() if key != "_id"})

    @classmethod
    def updated(
        cls,
        current: Mapping[str, Any],
        changes: Mapping[str, Any],
        *,
        removed: Collection[str] = (),
    ) -> Self:
        """El documento que dejaría una actualización parcial, validado entero (RNF-BDD-03).

        ``current`` es el documento leído; ``changes``, los valores con que se quedan los campos que
        la actualización fija, y ``removed``, los que quita. Se llama antes de escribir: si el
        documento resultante no es válido, no se escribe nada.

        Raises:
            pydantic.ValidationError: si el documento resultante no es válido. Es un ``ValueError``.
        """
        merged = {**current, **changes}
        return cls.from_mongo({key: value for key, value in merged.items() if key not in removed})


class BlockDocument(DocumentModel):
    """Un bloque: un trozo de las filas de un conjunto o de la instantánea de un análisis.

    Lo que pesa es su contenido, ``PAYLOAD``; lo demás lo sitúa: de qué es, de quién y hasta cuándo.
    """

    PAYLOAD: ClassVar[str]
    """El campo del contenido del bloque."""

    EMPTY_PAYLOAD: ClassVar[object]
    """Un contenido vacío y válido, que ocupa su lugar al validar un bloque leído sin él."""

    @classmethod
    def check_update(cls, header: Mapping[str, Any], changes: Mapping[str, Any]) -> None:
        """Valida el bloque que dejaría una actualización parcial, leído sin su contenido.

        Las actualizaciones de los bloques cambian dónde están, de quién son o cuándo caducan, nunca
        su contenido, que se validó al escribirlo. Leerlo otra vez para validarlo costaría la memoria
        del conjunto o de la instantánea enteros (RNF-REN-04): se lee sin él (``header``) y se valida
        todo lo demás del documento resultante.

        Raises:
            pydantic.ValidationError: si el bloque resultante no es válido. Es un ``ValueError``.
        """
        cls.updated({**header, cls.PAYLOAD: cls.EMPTY_PAYLOAD}, changes)


# ─────────────────────────────── conjuntos_datos ───────────────────────────────


class ColumnDocument(DocumentModel):
    """Una variable de un conjunto: su nombre y su tipificación (RF-TIP-01 a RF-TIP-06)."""

    name: NonBlankText = Field(alias="nombre")
    scale: MeasurementScale = Field(alias="escala")
    categories: tuple[NonBlankText, ...] | None = Field(default=None, alias="categorias")
    discrete: bool = Field(default=False, alias="discreta")
    identifier: bool = Field(default=False, alias="identificador")
    inferred: bool = Field(alias="inferida")
    unit: str | None = Field(default=None, alias="unidad")

    @model_validator(mode="after")
    def _coherent_typing(self) -> Self:
        try:
            self.typing()
        except DomainError as error:
            raise ValueError(str(error)) from None
        return self

    def typing(self) -> Typing:
        """La tipificación del núcleo, con la misma coherencia que exige él."""
        return Typing(
            scale=CORE_SCALE[self.scale],
            categories=self.categories,
            discrete=self.discrete,
            identifier=self.identifier,
        )


class DatasetDocument(DocumentModel):
    """Los metadatos de un conjunto de datos. Sus filas van en bloques aparte.

    ``generacion`` dice qué bloques son los vigentes. Al sustituir el contenido (E-18), los
    bloques nuevos se escriben con otra generación antes de que los metadatos pasen a ella,
    así que un conjunto visible siempre tiene enteras las filas de su generación. Es nula en
    un conjunto cuyo contenido no se ha sustituido nunca.

    ``guardadoDe`` distingue los dos papeles de un conjunto: el de trabajo, que la rejilla abre,
    edita y vacía, y la copia de los datos de un análisis guardado (CU-11), que no cambia.

    ``guardadoEn`` dice, en una copia, si su dueño la ha guardado además por sí misma, con nombre
    propio (RF-SES-05, WP-B), y cuándo. Unos mismos datos se conservan en una sola copia, la usen el
    conjunto guardado, sus análisis guardados o los dos; y solo una copia sin caducidad puede estar
    guardada con nombre.
    """

    kind: Literal["conjunto"] = Field(default="conjunto", alias="tipo")
    name: NonBlankText = Field(alias="nombre")
    origin: DataOrigin = Field(alias="origen")
    owner: OwnerId = Field(alias="propietario")
    columns: tuple[ColumnDocument, ...] = Field(alias="columnas", min_length=1)
    row_count: int = Field(alias="nFilas", ge=0)
    block_count: int = Field(alias="nBloques", ge=0)
    generation: ObjectIdField | None = Field(default=None, alias="generacion")
    created_at: MongoDatetime = Field(alias="creadoEn")
    modified_at: MongoDatetime = Field(alias="modificadoEn")
    expires_at: MongoDatetime | None = Field(
        alias="expiraEn",
        description="24 horas después de la última modificación; nula en la copia de los datos de un análisis guardado.",
    )
    saved_from: ObjectIdField | None = Field(
        default=None,
        alias="guardadoDe",
        description="En la copia de los datos de un análisis guardado, el conjunto del que se copió; nula en un conjunto de trabajo.",
    )
    saved_at: MongoDatetime | None = Field(
        default=None,
        alias="guardadoEn",
        description="Cuándo lo guardó su dueño con nombre propio (RF-SES-05); nula si no está guardado por sí mismo.",
    )

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        names = [column.name for column in self.columns]
        if len(set(names)) != len(names):
            raise ValueError("dos columnas no pueden llamarse igual (RF-DAT-03)")
        if self.modified_at < self.created_at:
            raise ValueError("un conjunto no se modifica antes de crearse")
        if self.expires_at is not None and self.expires_at <= self.modified_at:
            raise ValueError("un conjunto caduca después de su última modificación")
        if self.saved_at is not None and (self.saved_from is None or self.expires_at is not None):
            raise ValueError(
                "un conjunto guardado con nombre es una copia que no caduca (RF-SES-05)"
            )
        return self


class RowBlockDocument(BlockDocument):
    """Un bloque de filas consecutivas de un conjunto.

    Un documento de MongoDB no puede pasar de 16 MB, y un conjunto de 100 000 filas y 50
    columnas (RNF-REN-02) ocupa bastante más. Las filas se reparten en bloques que caben,
    en la misma colección y con la misma caducidad que sus metadatos.
    """

    PAYLOAD: ClassVar[str] = "filas"
    EMPTY_PAYLOAD: ClassVar[object] = ()

    kind: Literal["bloque"] = Field(default="bloque", alias="tipo")
    dataset_id: ObjectIdField = Field(alias="conjuntoId")
    owner: OwnerId = Field(alias="propietario")
    generation: ObjectIdField | None = Field(default=None, alias="generacion")
    start: int = Field(alias="desde", ge=0)
    rows: tuple[tuple[StoredCell, ...], ...] = Field(alias="filas")
    expires_at: MongoDatetime | None = Field(alias="expiraEn")


# ─────────────────────────────── analisis ───────────────────────────────

MeasureKeyText = Annotated[StrictStr, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Sha256Hex = Annotated[StrictStr, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class AnalysisDocument(DocumentModel):
    """Un análisis registrado (CU-04): lo que se pidió, con qué convenios y con qué motor.

    Es la fila ``analisis`` de la Tabla 22. La instantánea de los resultados va aparte, en
    bloques (:class:`AnalysisBlockDocument`); ``nBloques``, ``tamano`` y ``huella`` los
    fija el repositorio al guardarla, y al leerla comprueban que está entera y sin alterar.
    """

    kind: Literal["analisis"] = Field(default="analisis", alias="tipo")
    dataset_id: ObjectIdField = Field(alias="conjuntoId")
    owner: OwnerId = Field(alias="propietario")
    name: NonBlankText | None = Field(
        default=None,
        alias="nombre",
        description="El nombre con el que lo guardó un usuario registrado (RF-SES-05); nulo mientras es trabajo en curso.",
    )
    variables: tuple[NonBlankText, ...] = Field(min_length=1)
    measures: tuple[MeasureKeyText, ...] = Field(alias="medidas", min_length=1)
    percentiles: tuple[StrictFloat, ...] = ()
    options: CalculationOptions = Field(alias="opciones")
    intervals: ManualIntervals | None = Field(default=None, alias="intervalos")
    engine_version: NonBlankText = Field(alias="motorVersion")
    created_at: MongoDatetime = Field(alias="creadoEn")
    expires_at: MongoDatetime | None = Field(
        alias="expiraEn",
        description="La del conjunto analizado: el análisis no le sobrevive (RNF-PRI-02).",
    )
    dataset_modified_at: MongoDatetime | None = Field(
        default=None,
        alias="conjuntoModificadoEn",
        description="La última modificación del conjunto con que se calculó: guardarlo comprueba que sus datos siguen siendo esos (CU-11).",
    )
    block_count: int = Field(default=0, alias="nBloques", ge=0)
    size: int = Field(default=0, alias="tamano", ge=0)
    digest: Sha256Hex | None = Field(default=None, alias="huella")


class AnalysisBlockDocument(BlockDocument):
    """Un trozo, en orden, de la instantánea de resultados de un análisis.

    Lleva el conjunto, el propietario y la caducidad de sus metadatos: el índice TTL y la
    eliminación del conjunto lo borran con ellos.
    """

    PAYLOAD: ClassVar[str] = "datos"
    EMPTY_PAYLOAD: ClassVar[object] = b""

    kind: Literal["bloque"] = Field(default="bloque", alias="tipo")
    analysis_id: ObjectIdField = Field(alias="analisisId")
    dataset_id: ObjectIdField = Field(alias="conjuntoId")
    owner: OwnerId = Field(alias="propietario")
    index: int = Field(alias="n", ge=0)
    data: StrictBytes = Field(alias="datos")
    expires_at: MongoDatetime | None = Field(alias="expiraEn")


# ─────────────────────────────── usuarios y contenidos ───────────────────────────────


class UserDocument(DocumentModel):
    """Una cuenta: el correo y nada más personal (RF-SES-04, RF-SES-09).

    El acceso es por enlace de un solo uso, así que no hay contraseña que guardar. Del enlace
    pendiente solo queda su huella y su caducidad: quien lea la base de datos no puede
    fabricar uno con ellas.

    El correo no tiene que ser de la Universidad desde la errata **E-22** de la ERS v1.6. Aquí se
    comprueba su forma al escribir (RNF-BDD-03), como la comprueba antes
    :func:`app.services.accounts.addressable` al recibirlo: son dos guardas de lo mismo, una en la
    entrada y otra en la base.
    """

    email: Annotated[
        StrictStr,
        StringConstraints(pattern=r"^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$"),
    ] = Field(alias="correo")
    verified: bool = Field(alias="verificado")
    role: Literal["usuario", "administrador"] = Field(alias="rol")
    created_at: MongoDatetime = Field(alias="altaEn")
    verification_hash: Sha256Hex | None = Field(default=None, alias="testigoVerificacion")
    verification_expires: MongoDatetime | None = Field(default=None, alias="verificacionExpira")
    session_generation: int = Field(default=0, alias="generacionSesion", ge=0)
    """Sube al salir: invalida en el servidor todas las cookies de sesión anteriores (E-27)."""


class CatalogEntryDocument(DocumentModel):
    """El contenido editorial de una medida, que el administrador puede editar (RF-EXP-06).

    ``huellaSemilla`` es la huella del contenido tal como lo volcó el núcleo: si el contenido
    actual ya no la reproduce, el administrador lo ha editado y el volcado no lo toca.
    """

    key: Annotated[StrictStr, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")] = Field(
        alias="clave"
    )
    name: NonBlankText = Field(alias="nombre")
    definition: NonBlankText = Field(alias="definicion")
    reference: NonBlankText = Field(alias="referencia")
    seed_hash: Annotated[StrictStr, StringConstraints(pattern=r"^[0-9a-f]{64}$")] = Field(
        alias="huellaSemilla"
    )
    updated_at: MongoDatetime = Field(alias="actualizadoEn")


class TutorialContentDocument(DocumentModel):
    """Un paso del recorrido, una entrada del glosario o un texto de ayuda, versionado.

    ``titulo`` y ``texto`` son el término y su definición en una entrada del glosario, y el
    título y el cuerpo en un paso del recorrido. Lo demás depende del tipo y es opcional: un
    paso señala una zona de la pantalla y lleva su orden; una entrada del glosario puede
    llevar fórmula, ejemplo numérico y referencia (RF-TUT-04). ``huellaSemilla`` es la huella
    del contenido tal como lo sembró la aplicación: si el actual ya no la reproduce, el
    administrador lo ha editado y el volcado no lo toca, como en el catálogo (RF-TUT-05).
    """

    kind: Literal["paso", "glosario", "ayuda"] = Field(alias="tipo")
    key: NonBlankText = Field(alias="clave")
    title: NonBlankText = Field(alias="titulo")
    text: NonBlankText = Field(alias="texto")
    order: int | None = Field(default=None, alias="orden", ge=1)
    zone: NonBlankText | None = Field(default=None, alias="zona")
    formula: NonBlankText | None = None
    example: NonBlankText | None = Field(default=None, alias="ejemplo")
    reference: NonBlankText | None = Field(default=None, alias="referencia")
    seed_hash: Sha256Hex | None = Field(default=None, alias="huellaSemilla")
    version: int = Field(default=1, ge=1)
    updated_at: MongoDatetime = Field(alias="actualizadoEn")


class AuditEntryDocument(DocumentModel):
    """Quién cambió qué contenido administrativo y cuándo. Nunca datos de los usuarios.

    «Quién» es una persona desde el E-28 (decisión 12): la cuenta que abrió la sesión de
    administración y su correo, que queda aunque la cuenta se borre después. Las
    entradas anteriores no llevan correo, porque la cuenta era la compartida de la configuración.
    """

    actor: Annotated[StrictStr, StringConstraints(pattern=r"^usuario:[0-9a-f]{24}$")] = Field(
        alias="quien"
    )
    email: (
        Annotated[
            StrictStr,
            StringConstraints(pattern=r"^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$"),
        ]
        | None
    ) = Field(default=None, alias="correo")
    action: Literal["crear", "modificar", "eliminar"] = Field(alias="accion")
    collection: Literal["catalogo_estadisticos", "contenido_tutorial"] = Field(alias="coleccion")
    key: NonBlankText = Field(alias="clave")
    at: MongoDatetime = Field(alias="cuando")
