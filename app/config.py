"""Configuración de la aplicación, leída exclusivamente de variables de entorno (RNF-POR-02).

Cada variable lleva el prefijo ``CE_`` y está documentada en ``.env.example``,
que es también donde viven los valores por defecto recomendados, empezando por
las 120 peticiones por minuto de RF-API-05. Aquí no hay ninguno: un valor por
defecto en el código sería configuración incrustada, y una variable olvidada
pasaría inadvertida en lugar de impedir el arranque con un mensaje que la nombra.

La aplicación no lee ``.env``. En desarrollo se cargan las variables al arrancar
(``uvicorn … --env-file .env``) y en los contenedores las inyecta docker compose.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import AnyHttpUrl, Field, MongoDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["BackupSettings", "Environment", "LogLevel", "Settings"]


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

    # ── sesiones (RF-SES-02, RNF-PRI-02) ──
    session_hours: int = Field(validation_alias="CE_HORAS_CADUCIDAD_SESION", ge=1)
    session_secret: SecretStr = Field(validation_alias="CE_CLAVE_SESION", min_length=32)

    # ── cuentas institucionales (RF-SES-04, SUP-2) ──
    # Sin un mecanismo de correo no hay registro: el sistema opera solo en modo anónimo, que
    # cubre todos los requisitos de prioridad A (PR-4, SUP-2).
    registration_enabled: bool = Field(validation_alias="CE_REGISTRO_ACTIVO")
    smtp_url: str = Field(validation_alias="CE_SMTP_URL")
    mail_sender: str = Field(validation_alias="CE_CORREO_REMITENTE")

    # ── administración de contenidos (RF-SES-11, E-24) ──
    # Puerta provisional: el E-25 la sustituye por la cuenta institucional con rol de
    # administrador y su enlace de verificación de un solo uso (RF-SES-04).
    admin_secret: SecretStr = Field(validation_alias="CE_CLAVE_ADMIN", min_length=32)
    admin_email: str = Field(
        validation_alias="CE_ADMIN_CORREO",
        pattern=r"^[a-z0-9._%+-]+@([a-z0-9-]+\.)*uazuay\.edu\.ec$",
    )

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

    passphrase: SecretStr = Field(validation_alias="CE_CLAVE_COPIAS")
    """Con lo que se cifra la copia. Vacía, no se escribe ninguna copia (RNF-PRI-07)."""

    directory: str = Field(validation_alias="CE_COPIAS_DIRECTORIO", min_length=1)
    hour: int = Field(validation_alias="CE_COPIAS_HORA", ge=0, le=23)
    """Hora UTC de la copia diaria. De madrugada en Ecuador, que es UTC−5."""

    days: int = Field(validation_alias="CE_COPIAS_DIAS", ge=1)
    """Días que se conserva una copia. RNF-PRI-07: la misma política que los datos vivos."""
