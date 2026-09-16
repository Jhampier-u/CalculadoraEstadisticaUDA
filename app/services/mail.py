"""Envío del enlace de verificación de una cuenta (E-25, RF-SES-04, SUP-2).

El único correo que envía la aplicación es el enlace de un solo uso con el que se entra. No hay
boletines, ni avisos, ni nada que requiera guardar una preferencia de contacto (RF-SES-09).

- **Sin correo no hay registro.** SUP-2 lo dice y el prompt del E-25 lo repite: si no hay
  mecanismo de envío, el registro se desactiva por configuración y el sistema funciona solo en
  modo anónimo, que cubre todos los requisitos de prioridad A (PR-4).
- **Sin dependencias nuevas.** Se usa ``smtplib`` de la biblioteca estándar, que es bloqueante,
  así que la ruta lo llama fuera del bucle de eventos.
- **El servidor se describe con una sola variable**, ``CE_SMTP_URL``, con el esquema diciendo
  cómo se cifra: ``smtp+starttls://usuario:clave@servidor:587`` (también ``smtps://`` para TLS
  directo y ``smtp://`` sin cifrar, que solo tiene sentido en un servidor local).
- **Nunca se registra el destinatario**: un correo institucional identifica a una persona
  (RNF-PRI-01). Del envío queda si salió bien y, si no, el tipo del fallo.
"""

from __future__ import annotations

import ssl
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from smtplib import SMTP, SMTP_SSL, SMTPException
from typing import Final
from urllib.parse import unquote, urlsplit

from app.config import Settings
from app.logging_config import exception_summary, get_logger

__all__ = ["MailError", "MailServer", "registration_enabled", "send_message", "smtp_server"]

_logger = get_logger(__name__)

_TIMEOUT: Final = 15
_SCHEMES: Final = {"smtp", "smtp+starttls", "smtps"}


class MailError(RuntimeError):
    """No se ha podido entregar el mensaje al servidor de correo."""


@dataclass(frozen=True, slots=True)
class MailServer:
    """Dónde y cómo se entrega el correo."""

    host: str
    port: int
    user: str
    password: str
    tls: bool
    """Cifrado desde el principio (``smtps://``)."""

    starttls: bool
    """Cifrado negociado sobre una conexión en claro (``smtp+starttls://``)."""


def smtp_server(url: str) -> MailServer | None:
    """El servidor descrito por ``CE_SMTP_URL``; nada si no hay ninguno o no se entiende."""
    if not url.strip():
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in _SCHEMES or not parts.hostname:
        return None
    tls = parts.scheme == "smtps"
    return MailServer(
        host=parts.hostname,
        port=parts.port or (465 if tls else 587),
        user=unquote(parts.username or ""),
        password=unquote(parts.password or ""),
        tls=tls,
        starttls=parts.scheme == "smtp+starttls",
    )


def registration_enabled(settings: Settings) -> bool:
    """Si se puede registrar una cuenta: hace falta quererlo y tener por dónde enviar (SUP-2)."""
    return settings.registration_enabled and smtp_server(settings.smtp_url) is not None


def _message(sender: str, recipient: str, subject: str, body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = Address(addr_spec=sender)
    message["To"] = Address(addr_spec=recipient)
    message["Subject"] = subject
    message.set_content(body)
    return message


def send_message(settings: Settings, *, to: str, subject: str, body: str) -> None:
    """Entrega un mensaje al servidor de correo. Bloqueante: llámese fuera del bucle.

    Raises:
        MailError: si no hay servidor configurado o no acepta el mensaje.
    """
    server = smtp_server(settings.smtp_url)
    if server is None:
        raise MailError("no hay servidor de correo configurado")
    message = _message(settings.mail_sender, to, subject, body)
    context = ssl.create_default_context()
    try:
        if server.tls:
            with SMTP_SSL(server.host, server.port, timeout=_TIMEOUT, context=context) as client:
                _deliver(client, server, message)
        else:
            with SMTP(server.host, server.port, timeout=_TIMEOUT) as client:
                if server.starttls:
                    client.starttls(context=context)
                _deliver(client, server, message)
    except (OSError, SMTPException) as error:
        # Sin el destinatario: un correo institucional identifica a una persona.
        _logger.error("correo_no_enviado", **exception_summary(error))
        raise MailError("el servidor de correo no ha aceptado el mensaje") from None
    _logger.info("correo_enviado")


def _deliver(client: SMTP, server: MailServer, message: EmailMessage) -> None:
    if server.user:
        client.login(server.user, server.password)
    client.send_message(message)
