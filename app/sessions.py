"""Sesión anónima mínima: el testigo que identifica al propietario de los datos (RF-SES-10).

Es el adelanto del E-25 que necesitan las rutas de conjuntos de datos: sin él, cualquiera
que conociera el identificador de un conjunto podría verlo o borrarlo. El E-25 añade las
cuentas institucionales, el aviso de caducidad y lo demás de RF-SES-01 a RF-SES-11.

- **Testigo.** 32 bytes aleatorios de :mod:`secrets` (256 bits, por encima de los 128 que
  exige el E-25), en base64 para URL.
- **Cookie.** HttpOnly, para que ningún script la lea; SameSite=Lax, para que no viaje en
  las peticiones de otros sitios que modifican datos; **Secure siempre** (RNF-SEG-05), que
  los navegadores admiten también en ``localhost``, y con el prefijo ``__Host-``: así el
  navegador solo la acepta con Secure, con ``Path=/`` y **sin dominio**, de modo que otro
  subdominio de la universidad no puede fijar la sesión de nadie. Dura lo que la caducidad
  de la sesión (``CE_HORAS_CADUCIDAD_SESION``) y se renueva en cada respuesta correcta, así
  que una sesión en uso no caduca.
- **Propietario.** La base de datos no guarda el testigo, sino su HMAC-SHA256 con la
  clave de sesión (``CE_CLAVE_SESION``): quien lea la base, o una copia de seguridad, no
  puede suplantar a nadie.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Final, Literal, TypedDict

from pydantic import SecretStr

from app.config import Settings

__all__ = [
    "ACCOUNT_COOKIE",
    "ACCOUNT_DAYS",
    "ADMIN_COOKIE",
    "ADMIN_HOURS",
    "LINK_COOKIE",
    "OWNER_PATTERN",
    "SESSION_COOKIE",
    "CookieOptions",
    "account_cookie",
    "account_of",
    "account_options",
    "admin_cookie",
    "admin_of",
    "cookie_options",
    "is_valid_token",
    "link_mark",
    "link_matches",
    "link_options",
    "new_token",
    "owner_id",
]

SESSION_COOKIE: Final = "__Host-ce_sesion"
ACCOUNT_COOKIE: Final = "__Host-ce_cuenta"
"""La sesión de un usuario registrado (E-25, RF-SES-04). Convive con la anónima: al salir de
la cuenta, el trabajo sin guardar de la sesión anónima sigue donde estaba."""

ACCOUNT_DAYS: Final = 30
"""Lo que dura la sesión de una cuenta antes de volver a pedir el enlace."""

ADMIN_COOKIE: Final = "__Secure-ce_admin"
"""La sesión del administrador de contenidos (E-24). Es una puerta provisional: el E-25 la
sustituye por la cuenta institucional con rol de administrador (RF-SES-04, RF-SES-11).

Secure siempre, como las otras dos (RNF-SEG-05, E-27). Lleva ``__Secure-`` y no ``__Host-``
porque vale solo para ``/admin``, y ``__Host-`` exige ``Path=/``."""

LINK_COOKIE: Final = "__Host-ce_enlace"
"""La marca del navegador que pidió un enlace de acceso (E-27, ASVS 4.0 V4.2.2).

Sin ella, quien pidiera un enlace para su cuenta y se lo mandase a otra persona la metería en
su cuenta al abrirlo y, peor, se llevaría el trabajo anónimo que esa persona tuviera abierto.
Con ella, el enlace solo abre la sesión en el navegador desde el que se pidió."""

ADMIN_HOURS: Final = 8
"""Lo que dura esa sesión: una jornada, y se vuelve a pedir la clave."""
TOKEN_BYTES: Final = 32
_TOKEN: Final = re.compile(r"[A-Za-z0-9_-]{43}")

OWNER_PATTERN: Final = r"^(sesion:[0-9a-f]{64}|usuario:[0-9a-f]{24})$"
"""Propietario de un documento: la huella de una sesión anónima o, desde el E-25, un usuario."""


class CookieOptions(TypedDict):
    max_age: int
    httponly: bool
    samesite: Literal["lax", "strict", "none"]
    secure: bool
    path: str


def new_token() -> str:
    """Un testigo de sesión nuevo."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def is_valid_token(value: str | None) -> bool:
    """Si un valor tiene la forma de un testigo. Cualquier otra cosa se descarta sin usarla."""
    return value is not None and _TOKEN.fullmatch(value) is not None


def owner_id(token: str, secret: SecretStr) -> str:
    """El propietario que corresponde a un testigo: su HMAC-SHA256 con la clave de sesión."""
    digest = hmac.new(secret.get_secret_value().encode(), token.encode(), hashlib.sha256)
    return f"sesion:{digest.hexdigest()}"


def cookie_options(settings: Settings) -> CookieOptions:
    """Atributos de la cookie de sesión anónima."""
    return CookieOptions(
        max_age=settings.session_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=True,
        path="/",
    )


def account_options() -> CookieOptions:
    """Atributos de la cookie de una cuenta: los mismos, con su propia duración."""
    return CookieOptions(
        max_age=ACCOUNT_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=True,
        path="/",
    )


# ─────────────────────── el navegador que pidió el enlace (E-27) ───────────────────────


def link_mark(token_hash: str, secret: SecretStr) -> str:
    """La marca de un enlace pendiente. No es el testigo ni su huella: con ella no se entra."""
    message = f"enlace:{token_hash}".encode()
    return hmac.new(secret.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def link_matches(mark: str | None, token_hash: str, secret: SecretStr) -> bool:
    """Si el enlace se abre en el mismo navegador que lo pidió."""
    return mark is not None and hmac.compare_digest(mark, link_mark(token_hash, secret))


def link_options(minutes: int) -> CookieOptions:
    """Atributos de la marca: Lax, porque el enlace llega desde el correo, que es otro sitio."""
    return CookieOptions(
        max_age=minutes * 60,
        httponly=True,
        samesite="lax",
        secure=True,
        path="/",
    )


# ─────────────────────────── administración de contenidos ───────────────────────────


def _admin_signature(user: str, expires: int, secret: SecretStr) -> str:
    message = f"admin:{user}:{expires}".encode()
    return hmac.new(secret.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def admin_cookie(user: str, secret: SecretStr, *, now: int) -> str:
    """La sesión de administrador: a quién pertenece, hasta cuándo vale y su firma."""
    expires = now + ADMIN_HOURS * 3600
    return f"{user}:{expires}:{_admin_signature(user, expires, secret)}"


def admin_of(value: str | None, secret: SecretStr, *, now: int) -> str | None:
    """El administrador de una cookie auténtica y vigente; nada si no lo es.

    Cualquier cosa que no sea exactamente lo que firmó la aplicación se descarta sin usarla.
    """
    parts = (value or "").split(":")
    if len(parts) != 3:
        return None
    user, written, signature = parts
    if not re.fullmatch(r"[0-9a-f]{24}", user) or not written.isdigit():
        return None
    expires = int(written)
    if not hmac.compare_digest(signature, _admin_signature(user, expires, secret)):
        return None
    return None if expires <= now else user


# ─────────────────────────── sesión de una cuenta (E-25) ───────────────────────────


def _account_signature(user: str, expires: int, secret: SecretStr) -> str:
    message = f"cuenta:{user}:{expires}".encode()
    return hmac.new(secret.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def account_cookie(user: str, secret: SecretStr, *, now: int) -> str:
    """La sesión de un usuario registrado: de quién es, hasta cuándo vale y su firma.

    No guarda nada del usuario salvo su identificador, y va firmada con la clave de sesión:
    quien lea la base de datos, o una copia de seguridad, no puede fabricar una (RF-SES-09).
    """
    expires = now + ACCOUNT_DAYS * 24 * 3600
    return f"{user}:{expires}:{_account_signature(user, expires, secret)}"


def account_of(value: str | None, secret: SecretStr, *, now: int) -> str | None:
    """El usuario de una cookie auténtica y vigente; nada si no lo es."""
    parts = (value or "").split(":")
    if len(parts) != 3:
        return None
    user, written, signature = parts
    if not re.fullmatch(r"[0-9a-f]{24}", user) or not written.isdigit():
        return None
    expires = int(written)
    if not hmac.compare_digest(signature, _account_signature(user, expires, secret)):
        return None
    return None if expires <= now else user
