"""Configuración de la aplicación, leída exclusivamente de variables de entorno (RNF-POR-02).

Cada variable lleva el prefijo ``CE_`` y está documentada en ``.env.example``,
que es también donde viven los valores por defecto recomendados, empezando por
las 120 peticiones por minuto de RF-API-05. Aquí no hay ninguno: un valor por
defecto en el código sería configuración incrustada, y una variable olvidada
pasaría inadvertida en lugar de impedir el arranque con un mensaje que la nombra.

La aplicación no lee ``.env``. En desarrollo se cargan las variables al arrancar
(``uvicorn … --env-file .env``) y en los contenedores las inyecta docker compose.

**Las claves se comprueban al arrancar** (RNF-SEG-05, decisión 4 del E-28). Una sesión firmada
es tan secreta como la clave que la firma: con la de ``.env.example``, que está publicada en el
repositorio, cualquiera fabricaría la cookie de cualquier cuenta. La aplicación no arranca con
una clave de ejemplo, corta o poco variada, y el error dice cuál es y por qué, sin repetirla.
"""

from __future__ import annotations

import re
from collections import Counter
from enum import StrEnum
from typing import Annotated, Final

from pydantic import AfterValidator, AnyHttpUrl, BeforeValidator, Field, MongoDsn, SecretStr
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.resources import text

__all__ = [
    "EXAMPLE_SECRET_MARK",
    "SECRET_MIN_DISTINCT",
    "SECRET_MIN_LENGTH",
    "BackupSettings",
    "Environment",
    "LogLevel",
    "Settings",
    "weak_secret_reason",
]


class Environment(StrEnum):
    """Entornos de la Tabla 26 de la ERS."""

    DEVELOPMENT = "desarrollo"
    TESTING = "pruebas"
    PRODUCTION = "produccion"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


_CONFIGURACION = SettingsConfigDict(
    case_sensitive=True,
    extra="ignore",
    frozen=True,
    # El error de arranque nombra la variable, pero no repite su valor: podría
    # ser una clave casi válida.
    hide_input_in_errors=True,
    validate_by_alias=True,
    validate_by_name=True,
)


# ─────────────────── claves fuertes (RNF-SEG-05, decisión 4 del E-28) ───────────────────

SECRET_MIN_LENGTH: Final = 32
"""Lo mínimo que se acepta. Las que se generan con ``secrets.token_urlsafe(32)`` tienen 43."""

SECRET_MIN_DISTINCT: Final = 8
"""Caracteres distintos que debe tener una clave, como mínimo."""

EXAMPLE_SECRET_MARK: Final = "cambiar-esto"
"""Lo que llevan las tres claves de ``.env.example``, que son públicas."""


def weak_secret_reason(value: str) -> str | None:
    """Por qué una clave no sirve, o nada si sirve.

    Tres reglas, en este orden: que no sea una de ejemplo, que tenga al menos
    :data:`SECRET_MIN_LENGTH` caracteres y que no repita casi siempre los mismos: al menos
    :data:`SECRET_MIN_DISTINCT` distintos, y ninguno en más de la mitad de la clave. No miden la
    entropía, que no se puede medir en un valor suelto: rechazan los errores de configuración
    que se ven, como copiar el ejemplo o escribir «aaaa…» para salir del paso.
    """
    if EXAMPLE_SECRET_MARK in value.lower():
        return text("errores", "clave_de_ejemplo")
    if len(value) < SECRET_MIN_LENGTH:
        return text("errores", "clave_corta", minimo=SECRET_MIN_LENGTH)
    most_repeated = Counter(value).most_common(1)[0][1]
    if len(set(value)) < SECRET_MIN_DISTINCT or most_repeated * 2 > len(value):
        return text("errores", "clave_poco_variada", minimo=SECRET_MIN_DISTINCT)
    return None


def _strong_secret(secret: SecretStr) -> SecretStr:
    reason = weak_secret_reason(secret.get_secret_value())
    if reason is not None:
        raise ValueError(reason)
    return secret


def _strong_or_empty_secret(secret: SecretStr) -> SecretStr:
    """Vacía es una decisión, no una clave débil: sin clave de copias no se hace ninguna copia."""
    return secret if not secret.get_secret_value() else _strong_secret(secret)


StrongSecret = Annotated[SecretStr, AfterValidator(_strong_secret)]
StrongOrEmptySecret = Annotated[SecretStr, AfterValidator(_strong_or_empty_secret)]


# ─────────────── administradores de contenidos (RF-SES-11, decisión 12 del E-28) ───────────────

_EMAIL_ADDRESS: Final = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
"""Una dirección de correo. Desde la errata **E-22** de la ERS v1.6 tampoco el administrador de
contenidos tiene que ser de la Universidad: quién administra lo decide esta lista, no el dominio."""


def _email_list(value: object) -> object:
    """``CE_ADMIN_CORREO`` es una lista separada por comas: «a@uazuay.edu.ec, b@gmail.com».

    Un solo correo, como hasta el E-28, es una lista de uno. Los espacios y las mayúsculas no
    cuentan, porque el correo con el que se entra se escribe en minúsculas.
    """
    if not isinstance(value, str):
        return value
    emails = [email.strip().lower() for email in value.split(",") if email.strip()]
    if not emails:
        raise ValueError(text("errores", "administradores_sin_correo"))
    if not all(_EMAIL_ADDRESS.fullmatch(email) for email in emails):
        raise ValueError(text("errores", "administradores_no_son_correos"))
    return frozenset(emails)


AdminEmails = Annotated[frozenset[str], NoDecode, BeforeValidator(_email_list)]


class Settings(BaseSettings):
    """Configuración tipada. Cada campo se lee de la variable indicada en su alias."""

    model_config = _CONFIGURACION

    # ── aplicación ──
    environment: Environment = Field(validation_alias="CE_ENTORNO")
    host: str = Field(validation_alias="CE_HOST", min_length=1)
    port: int = Field(validation_alias="CE_PUERTO", ge=1, le=65535)
    base_url: AnyHttpUrl = Field(validation_alias="CE_URL_BASE")

    # ── base de datos (RNF-BDD-05: credenciales solo desde el entorno) ──
    mongo_uri: MongoDsn = Field(validation_alias="CE_MONGO_URI")
    mongo_database: str = Field(validation_alias="CE_MONGO_BD", min_length=1)
    mongo_user: str = Field(validation_alias="CE_MONGO_USUARIO")
    mongo_password: SecretStr = Field(validation_alias="CE_MONGO_CLAVE")
    mongo_timeout_ms: int = Field(validation_alias="CE_MONGO_TIMEOUT_MS", ge=1)

    # ── límites de entrada (RNF-REN-02, RNF-REN-03) ──
    max_file_mb: int = Field(validation_alias="CE_MAX_MB_ARCHIVO", ge=1)
    max_rows: int = Field(validation_alias="CE_MAX_FILAS", ge=1)
    max_columns: int = Field(validation_alias="CE_MAX_COLUMNAS", ge=1)

    # ── sesiones (RF-SES-02, RNF-PRI-02, RNF-SEG-05) ──
    session_hours: int = Field(validation_alias="CE_HORAS_CADUCIDAD_SESION", ge=1)
    session_secret: StrongSecret = Field(validation_alias="CE_CLAVE_SESION")

    # ── cuentas institucionales (RF-SES-04, SUP-2) ──
    # Sin un mecanismo de correo no hay registro: el sistema opera solo en modo anónimo, que
    # cubre todos los requisitos de prioridad A (PR-4, SUP-2).
    registration_enabled: bool = Field(validation_alias="CE_REGISTRO_ACTIVO")
    smtp_url: str = Field(validation_alias="CE_SMTP_URL")
    mail_sender: str = Field(validation_alias="CE_CORREO_REMITENTE")

    # ── administración de contenidos (RF-SES-11, decisión 12 del E-28) ──
    # Dos factores: la cuenta institucional de un correo de la lista, que recibe el rol de
    # administrador al entrar, y la clave de administración.
    admin_secret: StrongSecret = Field(validation_alias="CE_CLAVE_ADMIN")
    admin_emails: AdminEmails = Field(validation_alias="CE_ADMIN_CORREO")

    # ── límite de frecuencia de peticiones (RF-API-05) ──
    requests_per_minute: int = Field(validation_alias="CE_PETICIONES_POR_MINUTO", ge=1)

    # ── registro (RNF-FIA-04) ──
    log_level: LogLevel = Field(validation_alias="CE_NIVEL_LOG")


class BackupSettings(BaseSettings):
    """Configuración de las copias de seguridad programadas (E-26, RNF-PRI-07).

    La usa ``scripts/copia_seguridad.py``, que es otro proceso con otras necesidades: la
    aplicación web no hace copias ni sabe dónde se guardan. Lo que comparten —la conexión
    a MongoDB— sale de :class:`Settings`, que ese proceso también lee.
    """

    model_config = _CONFIGURACION

    passphrase: StrongOrEmptySecret = Field(validation_alias="CE_CLAVE_COPIAS")
    """Con lo que se cifra la copia. Vacía, no se escribe ninguna copia (RNF-PRI-07); puesta, tiene
    que ser tan fuerte como las demás claves (decisión 4 del E-28)."""

    directory: str = Field(validation_alias="CE_COPIAS_DIRECTORIO", min_length=1)
    hour: int = Field(validation_alias="CE_COPIAS_HORA", ge=0, le=23)
    """Hora UTC de la copia diaria. De madrugada en Ecuador, que es UTC−5."""

    days: int = Field(validation_alias="CE_COPIAS_DIAS", ge=1)
    """Días que se conserva una copia. RNF-PRI-07: la misma política que los datos vivos."""
