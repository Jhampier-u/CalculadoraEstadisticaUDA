"""Cuentas: el enlace de un solo uso y lo que se guarda con ellas (E-25, RF-SES-04 a RF-SES-07).

- **No hay contraseña.** El alta y el acceso son el mismo gesto: se pide un enlace al correo
  y se entra usándolo. Así no se almacena ningún dato personal más que el correo
  y la fecha de alta (RF-SES-09), y no hay ninguna credencial que robar.
- **El enlace es de un solo uso y caduca.** De él solo se guarda su huella, así que leer la base
  de datos no permite entrar; y consumirlo lo borra en la misma escritura.
- **Recuperar un análisis no lo recalcula** (RF-SES-06): se presenta la instantánea que se
  guardó, con los convenios de entonces. Si la versión del motor ha cambiado, se advierte y se
  ofrece recalcular, y si las dos difieren se enseñan las dos (RF-SES-07, CU-11 5b).
- **Los conjuntos de datos se guardan también por sí mismos** (RF-SES-05, WP-B), con nombre propio,
  y se listan junto a los análisis. Unos mismos datos se conservan una sola vez: lo que dice cada
  lista sobre lo que se borra con ellos tiene en cuenta lo que la otra conserva.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from bson import ObjectId

from app.repositories.analyses import SavedAnalysis
from app.repositories.datasets import SavedDataset
from app.resources import text
from app.services.mail import send_message

__all__ = [
    "EMAIL_ADDRESS",
    "LINK_RESEND_SECONDS",
    "VERIFICATION_MINUTES",
    "SavedDatasetView",
    "SavedView",
    "addressable",
    "new_verification",
    "saved_dataset_views",
    "saved_views",
    "send_message",
    "verification_expiry",
    "verification_hash",
    "verification_message",
]

_SAVED_ON: Final = "%d/%m/%Y %H:%M"
"""Cómo se escribe en las listas de «Mi cuenta» la fecha en que se guardó o se calculó algo."""

EMAIL_ADDRESS: Final = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
"""Una dirección de correo con nombre, arroba y dominio.

Desde la errata **E-22** de la ERS v1.6, RF-SES-04 ya no exige que sea de la Universidad: la
aplicación se publica en línea y quien quiera usarla puede tener su cuenta. Lo único que se
comprueba es que haya a quién escribir; quién es el dueño de la dirección lo demuestra el enlace de
un solo uso que llega a ella, que sigue siendo el único autenticador. Tampoco el administrador de
contenidos tiene que serlo: quién administra lo decide la lista ``CE_ADMIN_CORREO`` (``app.config``),
no el dominio de su dirección."""

VERIFICATION_MINUTES: Final = 10
"""Lo que vale un enlace. Suficiente para abrir el correo, poco para dejarlo olvidado.

Diez minutos desde el E-28, que es lo que ASVS 4.0.3 V2.7.2 fija para un código enviado por otro
canal; hasta entonces eran 30."""

LINK_RESEND_SECONDS: Final = 60
"""Lo que hay que esperar para pedir otro enlace a la misma dirección (E-27, ASVS 4.0 V2.2.1).

Lo justo para que un correo que tarda llegue antes de pedir otro, y lo bastante para que nadie
pueda llenar de enlaces el buzón de otra persona ni anularle cada pocos segundos el que pidió.
"""

TOKEN_BYTES: Final = 32


def addressable(email: str) -> bool:
    """Si hay a quién escribir. Lo que no lo parece no se registra ni se le escribe."""
    return EMAIL_ADDRESS.fullmatch(email.strip().lower()) is not None


def new_verification() -> tuple[str, str]:
    """Un enlace de un solo uso: el testigo que viaja y la huella que se guarda."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, verification_hash(token)


def verification_hash(token: str) -> str:
    """La huella de un testigo. La base de datos no guarda nunca el testigo."""
    return hashlib.sha256(token.encode()).hexdigest()


def verification_expiry(now: datetime) -> datetime:
    return now + timedelta(minutes=VERIFICATION_MINUTES)


def verification_message(link: str) -> tuple[str, str]:
    """El asunto y el cuerpo del único correo que envía la aplicación."""
    return (
        text("cuenta", "verificacion_asunto"),
        text("cuenta", "verificacion_cuerpo", enlace=link, minutos=VERIFICATION_MINUTES),
    )


@dataclass(frozen=True, slots=True)
class SavedView:
    """Un análisis guardado, como se lista en la cuenta (RF-SES-05)."""

    id: str
    name: str
    variables: str
    created_on: str
    engine_version: str
    outdated: bool
    """Si se calculó con otra versión del motor que la vigente (RF-SES-07)."""

    last_of_dataset: bool = False
    """Si es el único análisis guardado con sus datos y estos no están guardados también como
    conjunto: borrarlo borra también la copia de sus datos, y la confirmación lo dice (decisión 16,
    CU-11 y RNF-USA-03, E-28; RF-SES-05, WP-B)."""


def saved_views(
    analyses: list[SavedAnalysis],
    *,
    engine_version: str,
    kept_datasets: Collection[ObjectId] = (),
) -> tuple[SavedView, ...]:
    """Los análisis guardados de un usuario, listos para mostrar.

    ``kept_datasets`` son los conjuntos guardados con nombre propio: sus datos no se borran con el
    último análisis que los usa (RF-SES-05).
    """
    per_dataset = Counter(saved.document.dataset_id for saved in analyses)
    return tuple(
        SavedView(
            id=saved.id,
            name=saved.document.name or "",
            variables=", ".join(saved.document.variables),
            created_on=saved.document.created_at.strftime(_SAVED_ON),
            engine_version=saved.document.engine_version,
            outdated=saved.document.engine_version != engine_version,
            last_of_dataset=per_dataset[saved.document.dataset_id] == 1
            and saved.document.dataset_id not in kept_datasets,
        )
        for saved in analyses
    )


@dataclass(frozen=True, slots=True)
class SavedDatasetView:
    """Un conjunto de datos guardado con nombre propio, como se lista en la cuenta (RF-SES-05)."""

    id: str
    name: str
    rows: str
    """Sus filas, escritas: «24 filas»."""

    variables: str
    """Sus variables, escritas: «2 variables»."""

    saved_on: str
    analyses: str = ""
    """Lo que dice la confirmación de eliminarlo sobre los análisis guardados que usan sus datos, que
    se conservan con ellos (WP-B, RNF-USA-03). Vacío si no lo usa ninguno."""


def _count(amount: int, one: str, many: str) -> str:
    return text("pantalla", one) if amount == 1 else text("pantalla", many, n=amount)


def saved_dataset_views(
    datasets: list[SavedDataset], analyses: list[SavedAnalysis]
) -> tuple[SavedDatasetView, ...]:
    """Los conjuntos guardados de un usuario, listos para mostrar, con los análisis guardados que los
    usan."""
    views = []
    for saved in datasets:
        names = [
            text("pantalla", "cuenta_cita", nombre=analysis.document.name or "")
            for analysis in analyses
            if analysis.document.dataset_id == saved.id
        ]
        users = ""
        if len(names) == 1:
            users = text("pantalla", "cuenta_eliminar_conjunto_un_analisis", analisis=names[0])
        elif names:
            users = text("pantalla", "cuenta_eliminar_conjunto_analisis", analisis=", ".join(names))
        document = saved.document
        assert document.saved_at is not None
        views.append(
            SavedDatasetView(
                id=str(saved.id),
                name=document.name,
                rows=_count(
                    document.row_count, "cuenta_conjunto_una_fila", "cuenta_conjunto_filas"
                ),
                variables=_count(
                    len(document.columns),
                    "cuenta_conjunto_una_variable",
                    "cuenta_conjunto_variables",
                ),
                saved_on=document.saved_at.strftime(_SAVED_ON),
                analyses=users,
            )
        )
    return tuple(views)
