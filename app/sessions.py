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
from dataclasses import dataclass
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
    "UNVERIFIED_SESSIONS",
    "CookieDeletion",
    "CookieOptions",
    "SessionClaim",
    "account_claim",
    "account_cookie",
    "account_of",
    "account_options",
    "admin_claim",
    "admin_cookie",
    "admin_of",
    "admin_options",
    "cookie_options",
    "deletion_header",
    "deletion_options",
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

ADMIN_COOKIE: Final = "__Host-ce_admin"
"""La sesión de administración de contenidos (E-24; decisión 12 del E-28, RF-SES-11).

Es el segundo factor de una cuenta institucional con el rol de administrador: lleva el mismo
usuario y la misma generación que la sesión de su cuenta, así que salir de la cuenta la cierra
también. Secure siempre, como las otras (RNF-SEG-05, E-27), y con ``__Host-`` desde el E-28
(ASVS 4.0.3 V3.4.4): hasta entonces llevaba ``__Secure-`` para limitarla a ``/admin``, pero el
prefijo que impide fijarla desde otro subdominio exige ``Path=/``."""

UNVERIFIED_SESSIONS: Final = "sesiones_sin_comprobar"
"""Dónde deja :class:`app.middleware.RevokedSessionMiddleware`, en el estado de la petición, las
cookies firmadas que no ha podido comprobar porque la base de datos no respondía (E-28).

Las rutas las ven como si no estuvieran, pero salir no puede dar por cerrada una sesión que no
se ha podido cerrar en el servidor (ASVS 4.0.3 V3.3.1)."""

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


class CookieDeletion(TypedDict):
    """Los atributos con que se borra una cookie: los mismos con que se puso, sin su duración."""

    path: str
    secure: bool
    httponly: bool
    samesite: Literal["lax", "strict", "none"]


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


def admin_options() -> CookieOptions:
    """Atributos de la cookie de administración: una jornada y ``SameSite=Strict``.

    Strict, y no Lax como la de la cuenta: a la administración no se llega nunca desde un enlace
    de otro sitio, así que la cookie no tiene por qué viajar en esa navegación.
    """
    return CookieOptions(
        max_age=ADMIN_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=True,
        path="/",
    )


def deletion_options(options: CookieOptions) -> CookieDeletion:
    """Cómo se borra una cookie puesta con ``options`` (ASVS 4.0.3 V3.3.1, E-28).

    El navegador solo borra una cookie si el borrado coincide con ella, y no acepta una cookie
    ``__Host-`` sin ``Secure``, tampoco para borrarla: salir sin repetir los atributos dejaba la
    cookie en el navegador.
    """
    return CookieDeletion(
        path=options["path"],
        secure=options["secure"],
        httponly=options["httponly"],
        samesite=options["samesite"],
    )


def deletion_header(name: str, options: CookieOptions) -> str:
    """La cabecera ``Set-Cookie`` que borra una cookie puesta con ``options``."""
    flags = "".join(
        flag for flag, on in (("; Secure", options["secure"]), ("; HttpOnly", options["httponly"])) if on
    )  # fmt: skip
    return f"{name}=; Max-Age=0; Path={options['path']}{flags}; SameSite={options['samesite']}"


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


# ─────────────────── sesiones firmadas: cuenta y administración (E-24, E-25, E-27) ───────────────────


@dataclass(frozen=True, slots=True)
class SessionClaim:
    """Lo que dice una cookie de sesión auténtica y vigente: de quién es y de qué generación.

    La generación es la del usuario cuando se emitió la cookie. Salir la incrementa en la base
    de datos, y toda cookie de una generación anterior deja de valer, esté donde esté (ASVS 4.0
    V3.3.1, E-27). La compara :class:`app.middleware.RevokedSessionMiddleware`.
    """

    user: str
    generation: int


def _signature(
    kind: str, user: str, generation: int, expires: int, nonce: str, secret: SecretStr
) -> str:
    message = f"{kind}:{user}:{generation}:{expires}:{nonce}".encode()
    return hmac.new(secret.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def _cookie(kind: str, user: str, generation: int, secret: SecretStr, expires: int) -> str:
    """Una sesión firmada: ``usuario:generación:caducidad:aleatorio:firma``.

    El aleatorio son 256 bits de :mod:`secrets`, nuevos en cada sesión que se abre: es el testigo
    que pide RNF-SEG-05, «al menos 128 bits de entropía», y la decisión 4 del E-28. Hasta
    entonces la cookie no llevaba nada que no se pudiera volver a calcular con la clave, y dos
    entradas de la misma persona en el mismo segundo daban la misma. La firma lo cubre, así que
    no se puede cambiar; la revocación sigue siendo por generación, sin guardar nada más.
    """
    nonce = new_token()
    signature = _signature(kind, user, generation, expires, nonce, secret)
    return f"{user}:{generation}:{expires}:{nonce}:{signature}"


def _claim(kind: str, value: str | None, secret: SecretStr, now: int) -> SessionClaim | None:
    """Lo que afirma una cookie firmada, si es auténtica y está vigente; nada si no lo es.

    Cualquier cosa que no sea exactamente lo que firmó la aplicación se descarta sin usarla: un
    usuario que no es un identificador, una generación o una caducidad que no son números, o un
    aleatorio que no tiene la forma de un testigo. Las firmas llevan su tipo: una cookie de
    cuenta no vale como de administración.
    """
    parts = (value or "").split(":")
    if len(parts) != 5:
        return None
    user, generation, written, nonce, signature = parts
    if not re.fullmatch(r"[0-9a-f]{24}", user) or not generation.isdigit() or not written.isdigit():
        return None
    if not is_valid_token(nonce):
        return None
    expires = int(written)
    expected = _signature(kind, user, int(generation), expires, nonce, secret)
    if not hmac.compare_digest(signature, expected):
        return None
    return None if expires <= now else SessionClaim(user=user, generation=int(generation))


def admin_cookie(user: str, generation: int, secret: SecretStr, *, now: int) -> str:
    """La sesión de administración de una cuenta: de quién es, su generación, hasta cuándo vale,
    su aleatorio y su firma (decisión 12 del E-28)."""
    return _cookie("admin", user, generation, secret, now + ADMIN_HOURS * 3600)


def admin_claim(value: str | None, secret: SecretStr, *, now: int) -> SessionClaim | None:
    return _claim("admin", value, secret, now)


def admin_of(value: str | None, secret: SecretStr, *, now: int) -> str | None:
    """El administrador de una cookie auténtica y vigente; nada si no lo es."""
    claim = admin_claim(value, secret, now=now)
    return None if claim is None else claim.user


def account_cookie(user: str, generation: int, secret: SecretStr, *, now: int) -> str:
    """La sesión de un usuario registrado: de quién es, su generación, hasta cuándo vale, su
    aleatorio y su firma.

    No guarda nada del usuario salvo su identificador, y va firmada con la clave de sesión:
    quien lea la base de datos, o una copia de seguridad, no puede fabricar una (RF-SES-09).
    """
    return _cookie("cuenta", user, generation, secret, now + ACCOUNT_DAYS * 24 * 3600)


def account_claim(value: str | None, secret: SecretStr, *, now: int) -> SessionClaim | None:
    return _claim("cuenta", value, secret, now)


def account_of(value: str | None, secret: SecretStr, *, now: int) -> str | None:
    """El usuario de una cookie auténtica y vigente; nada si no lo es."""
    claim = account_claim(value, secret, now=now)
    return None if claim is None else claim.user
