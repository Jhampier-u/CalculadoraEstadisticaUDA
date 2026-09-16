"""Configuración de la aplicación: solo variables de entorno, sin valores en el código (RNF-POR-02).

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import BackupSettings, Environment, Settings

VARIABLES: dict[str, str] = {
    "CE_ENTORNO": "produccion",
    "CE_HOST": "0.0.0.0",
    "CE_PUERTO": "8000",
    "CE_URL_BASE": "https://estadistica.uazuay.edu.ec",
    "CE_MONGO_URI": "mongodb://mongo:27017",
    "CE_MONGO_BD": "ce_uda",
    "CE_MONGO_USUARIO": "ce_uda_app",
    "CE_MONGO_CLAVE": "clave-mongo-de-prueba",
    "CE_MONGO_TIMEOUT_MS": "2000",
    "CE_MAX_MB_ARCHIVO": "10",
    "CE_MAX_FILAS": "100000",
    "CE_MAX_COLUMNAS": "50",
    "CE_HORAS_CADUCIDAD_SESION": "24",
    "CE_CLAVE_SESION": "clave-de-sesion-de-prueba-de-32-bytes!",
    "CE_REGISTRO_ACTIVO": "false",
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-prueba-32!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": "120",
    "CE_NIVEL_LOG": "INFO",
}


@pytest.fixture
def entorno(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for nombre, valor in VARIABLES.items():
        monkeypatch.setenv(nombre, valor)
    return monkeypatch


def test_la_configuracion_se_lee_de_las_variables_de_entorno(entorno: pytest.MonkeyPatch) -> None:
    configuracion = Settings()
    assert configuracion.environment is Environment.PRODUCTION
    assert configuracion.port == 8000
    assert configuracion.mongo_database == "ce_uda"
    assert configuracion.mongo_password.get_secret_value() == "clave-mongo-de-prueba"
    assert configuracion.requests_per_minute == 120


def test_sin_una_variable_la_aplicacion_no_arranca_y_dice_cual_falta(
    entorno: pytest.MonkeyPatch,
) -> None:
    entorno.delenv("CE_PETICIONES_POR_MINUTO")
    with pytest.raises(ValidationError, match="CE_PETICIONES_POR_MINUTO"):
        Settings()


@pytest.mark.parametrize("modelo", [Settings, BackupSettings])
def test_ningun_valor_de_configuracion_esta_fijado_en_el_codigo(
    modelo: type[Settings] | type[BackupSettings],
) -> None:
    """Todos los campos son obligatorios: los valores por defecto viven en .env.example."""
    con_valor_por_defecto = [
        n for n, campo in modelo.model_fields.items() if not campo.is_required()
    ]
    assert con_valor_por_defecto == []


COPIAS: dict[str, str] = {
    "CE_CLAVE_COPIAS": "contrasena-de-las-copias-de-prueba",
    "CE_COPIAS_DIRECTORIO": "/copias",
    "CE_COPIAS_HORA": "3",
    "CE_COPIAS_DIAS": "7",
}


def test_las_copias_programadas_tienen_su_propia_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E-26: el proceso que hace las copias no es la aplicación y no comparte sus variables."""
    for nombre, valor in COPIAS.items():
        monkeypatch.setenv(nombre, valor)
    copias = BackupSettings()
    assert copias.hour == 3
    assert copias.days == 7
    assert copias.directory == "/copias"
    assert copias.passphrase.get_secret_value() == "contrasena-de-las-copias-de-prueba"
    assert "contrasena-de-las-copias" not in repr(copias)


@pytest.mark.parametrize(("variable", "valor"), [("CE_COPIAS_HORA", "24"), ("CE_COPIAS_DIAS", "0")])
def test_una_programacion_imposible_se_rechaza(
    monkeypatch: pytest.MonkeyPatch, variable: str, valor: str
) -> None:
    for nombre, existente in COPIAS.items():
        monkeypatch.setenv(nombre, existente)
    monkeypatch.setenv(variable, valor)
    with pytest.raises(ValidationError, match=variable):
        BackupSettings()


def test_env_example_documenta_exactamente_las_variables_del_modelo(raiz_repositorio: Path) -> None:
    """Los dos modelos: el de la aplicación y el de las copias programadas (E-26)."""
    ejemplo = (raiz_repositorio / ".env.example").read_text(encoding="utf-8")
    documentadas = set(re.findall(r"^(CE_[A-Z_]+)=", ejemplo, flags=re.MULTILINE))
    esperadas = {
        campo.validation_alias
        for modelo in (Settings, BackupSettings)
        for campo in modelo.model_fields.values()
    }
    assert documentadas == esperadas


def test_env_example_es_una_configuracion_valida(
    raiz_repositorio: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copiar .env.example tal cual tiene que dar una configuración que arranca."""
    for linea in (raiz_repositorio / ".env.example").read_text(encoding="utf-8").splitlines():
        if coincidencia := re.match(r"^(CE_[A-Z_]+)=([^#]*)", linea):
            monkeypatch.setenv(coincidencia[1], coincidencia[2].strip())
    Settings()
    BackupSettings()


def test_las_claves_no_aparecen_al_mostrar_la_configuracion(entorno: pytest.MonkeyPatch) -> None:
    texto = repr(Settings()) + str(Settings().model_dump())
    assert "clave-mongo-de-prueba" not in texto
    assert "clave-de-sesion-de-prueba" not in texto


def test_un_error_de_configuracion_no_muestra_el_valor_recibido(
    entorno: pytest.MonkeyPatch,
) -> None:
    """El error se imprime al arrancar: no debe revelar una clave que casi era válida."""
    entorno.setenv("CE_CLAVE_SESION", "clave-real-de-31-caracteres-xyz")
    with pytest.raises(ValidationError, match="CE_CLAVE_SESION") as error:
        Settings()
    assert "clave-real" not in str(error.value)


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("CE_ENTORNO", "local"),
        ("CE_PUERTO", "0"),
        ("CE_PETICIONES_POR_MINUTO", "0"),
        ("CE_NIVEL_LOG", "RUIDOSO"),
        ("CE_MONGO_URI", "http://mongo:27017"),
    ],
)
def test_un_valor_fuera_de_rango_se_rechaza(
    entorno: pytest.MonkeyPatch, variable: str, valor: str
) -> None:
    entorno.setenv(variable, valor)
    with pytest.raises(ValidationError, match=variable):
        Settings()
