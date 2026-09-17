"""Cuentas: el enlace de un solo uso y lo que se guarda con ellas (E-25, RF-SES-04 a RF-SES-07).

- **No hay contraseña.** El alta y el acceso son el mismo gesto: se pide un enlace al correo
  institucional y se entra usándolo. Así no se almacena ningún dato personal más que el correo
  y la fecha de alta (RF-SES-09), y no hay ninguna credencial que robar.
- **El enlace es de un solo uso y caduca.** De él solo se guarda su huella, así que leer la base
  de datos no permite entrar; y consumirlo lo borra en la misma escritura.
- **Recuperar un análisis no lo recalcula** (RF-SES-06): se presenta la instantánea que se
  guardó, con los convenios de entonces. Si la versión del motor ha cambiado, se advierte y se
  ofrece recalcular, y si las dos difieren se enseñan las dos (RF-SES-07, CU-11 5b).
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from app.repositories.analyses import SavedAnalysis
from app.resources import text
from app.services.mail import send_message

__all__ = [
    "INSTITUTIONAL_EMAIL",
    "LINK_RESEND_SECONDS",
    "VERIFICATION_MINUTES",
    "SavedView",
    "institutional",
    "new_verification",
    "saved_views",
    "send_message",
    "verification_expiry",
    "verification_hash",
    "verification_message",
]

INSTITUTIONAL_EMAIL: Final = re.compile(r"[a-z0-9._%+-]+@([a-z0-9-]+\.)*uazuay\.edu\.ec")
"""El correo institucional de la Universidad del Azuay (RF-SES-04), como en el documento."""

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


def institutional(email: str) -> bool:
    """Si es un correo institucional. Lo demás no se registra ni se le escribe."""
    return INSTITUTIONAL_EMAIL.fullmatch(email.strip().lower()) is not None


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
    """Si es el único análisis guardado con sus datos: borrarlo borra también la copia de sus
    datos, y la confirmación lo dice (decisión 16, CU-11 y RNF-USA-03, E-28)."""


def saved_views(analyses: list[SavedAnalysis], *, engine_version: str) -> tuple[SavedView, ...]:
    """Los análisis guardados de un usuario, listos para mostrar."""
    per_dataset = Counter(saved.document.dataset_id for saved in analyses)
    return tuple(
        SavedView(
            id=saved.id,
            name=saved.document.name or "",
            variables=", ".join(saved.document.variables),
            created_on=saved.document.created_at.strftime("%d/%m/%Y %H:%M"),
            engine_version=saved.document.engine_version,
            outdated=saved.document.engine_version != engine_version,
            last_of_dataset=per_dataset[saved.document.dataset_id] == 1,
        )
        for saved in analyses
    )
