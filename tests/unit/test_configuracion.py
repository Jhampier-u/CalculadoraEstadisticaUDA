"""Configuración de la aplicación: solo variables de entorno, sin valores en el código (RNF-POR-02).

Escritas antes que la implementación.
"""

from __future__ import annotations

import base64
import random
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import BackupSettings, Environment, Settings, weak_secret_reason
from app.resources import text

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


CLAVES_PROPIAS: dict[str, str] = {
    "CE_CLAVE_SESION": "Jx3k9QwLr2Vn7PzT5bYh8MfC4sDg6RaE1uKo0tWiNe_",
    "CE_CLAVE_ADMIN": "q7Hn2LmX9vB4cR8tK1wZ6pF3sJ5dG0yA-eUoTiMhVbQ",
    "CE_CLAVE_COPIAS": "Wf4Pz8Nq1Ks6Xv3Br9Tm2Hc7Lj5Dy0Ga_uEoRiSnYkM",
}
"""Tres claves como las que da ``secrets.token_urlsafe(32)``, fijadas para que la prueba no
dependa del azar."""


def _cargar_env_example(raiz: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for linea in (raiz / ".env.example").read_text(encoding="utf-8").splitlines():
        if coincidencia := re.match(r"^(CE_[A-Z_]+)=([^#]*)", linea):
            monkeypatch.setenv(coincidencia[1], coincidencia[2].strip())


def test_env_example_con_claves_propias_es_una_configuracion_valida(
    raiz_repositorio: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copiar .env.example y cambiar sus tres claves da una configuración que arranca.

    Hasta el E-28 bastaba con copiarlo tal cual. Ya no: sus claves de ejemplo están publicadas
    en el repositorio, y una sesión firmada con una clave que conoce cualquiera no es un testigo
    secreto (RNF-SEG-05, decisión 4 del E-28). La prueba siguiente comprueba que se rechazan.
    """
    _cargar_env_example(raiz_repositorio, monkeypatch)
    for nombre, valor in CLAVES_PROPIAS.items():
        monkeypatch.setenv(nombre, valor)
    Settings()
    BackupSettings()


def test_env_example_tal_cual_no_arranca_por_sus_claves_de_ejemplo(
    raiz_repositorio: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-SEG-05: la aplicación no arranca con las claves de ejemplo, y dice cuáles son."""
    _cargar_env_example(raiz_repositorio, monkeypatch)
    with pytest.raises(ValidationError) as aplicacion:
        Settings()
    variables = {str(error["loc"][0]) for error in aplicacion.value.errors()}
    assert variables == {"CE_CLAVE_SESION", "CE_CLAVE_ADMIN"}
    with pytest.raises(ValidationError, match="CE_CLAVE_COPIAS"):
        BackupSettings()


# ─────────────── claves débiles o de ejemplo (RNF-SEG-05, decisión 4 del E-28) ───────────────


def _con_clave(
    monkeypatch: pytest.MonkeyPatch, variable: str, valor: str
) -> type[Settings] | type[BackupSettings]:
    """El modelo que lee la clave, con todas sus variables puestas y esa clave cambiada."""
    for nombre, existente in {**VARIABLES, **COPIAS}.items():
        monkeypatch.setenv(nombre, existente)
    monkeypatch.setenv(variable, valor)
    return BackupSettings if variable == "CE_CLAVE_COPIAS" else Settings


CLAVES = ["CE_CLAVE_SESION", "CE_CLAVE_ADMIN", "CE_CLAVE_COPIAS"]


@pytest.mark.parametrize("variable", CLAVES)
def test_una_clave_de_ejemplo_se_rechaza_al_arrancar(
    monkeypatch: pytest.MonkeyPatch, raiz_repositorio: Path, variable: str
) -> None:
    """Las de .env.example, reconocibles por «cambiar-esto», aunque cumplan la longitud."""
    ejemplo = (raiz_repositorio / ".env.example").read_text(encoding="utf-8")
    (valor,) = re.findall(rf"^{variable}=([^#\n]*)", ejemplo, flags=re.MULTILINE)
    assert "cambiar-esto" in valor and len(valor.strip()) >= 32
    modelo = _con_clave(monkeypatch, variable, valor.strip())
    with pytest.raises(ValidationError, match=variable) as error:
        modelo()
    assert text("errores", "clave_de_ejemplo") in str(error.value)
    assert "cambiar-esto" not in str(error.value)


@pytest.mark.parametrize("variable", CLAVES)
def test_una_clave_de_menos_de_32_caracteres_se_rechaza(
    monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    modelo = _con_clave(monkeypatch, variable, "Jx3k9QwLr2Vn7PzT5bYh8MfC4sDg6Ra")
    with pytest.raises(ValidationError, match=variable) as error:
        modelo()
    assert text("errores", "clave_corta", minimo=32) in str(error.value)


@pytest.mark.parametrize("variable", CLAVES)
@pytest.mark.parametrize(
    "valor",
    [
        "a" * 40,
        "ab" * 20,
        "abcdefg" * 6,
        "a" * 30 + "bcdefghij",
    ],
    ids=["un-caracter", "dos-caracteres", "siete-caracteres", "casi-siempre-el-mismo"],
)
def test_una_clave_poco_variada_se_rechaza(
    monkeypatch: pytest.MonkeyPatch, variable: str, valor: str
) -> None:
    """«Las que repiten casi siempre el mismo carácter»: pocos distintos, o uno que domina."""
    modelo = _con_clave(monkeypatch, variable, valor)
    with pytest.raises(ValidationError, match=variable) as error:
        modelo()
    assert text("errores", "clave_poco_variada", minimo=8) in str(error.value)
    assert valor not in str(error.value)


def test_la_clave_de_las_copias_puede_quedar_vacia(monkeypatch: pytest.MonkeyPatch) -> None:
    """Vacía no es débil: es no hacer copias, y el script se niega a escribir ninguna (RNF-PRI-07)."""
    _con_clave(monkeypatch, "CE_CLAVE_COPIAS", "")
    assert BackupSettings().passphrase.get_secret_value() == ""


@pytest.mark.parametrize("variable", ["CE_CLAVE_SESION", "CE_CLAVE_ADMIN"])
def test_las_claves_de_la_aplicacion_no_pueden_quedar_vacias(
    monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    modelo = _con_clave(monkeypatch, variable, "")
    with pytest.raises(ValidationError, match=variable):
        modelo()


def test_las_claves_de_las_pruebas_son_fuertes(raiz_repositorio: Path) -> None:
    """Las pruebas arrancan la aplicación con sus propias claves, que pasan la misma comprobación."""
    encontradas = {
        valor
        for archivo in (raiz_repositorio / "tests").rglob("*.py")
        for valor in re.findall(
            r'"CE_CLAVE_(?:SESION|ADMIN|COPIAS)":\s*"([^"]+)"', archivo.read_text(encoding="utf-8")
        )
    }
    assert len(encontradas) >= 4, encontradas
    debiles = {valor: weak_secret_reason(valor) for valor in encontradas}
    assert {valor: motivo for valor, motivo in debiles.items() if motivo} == {}


def test_las_claves_que_genera_el_arranque_son_fuertes(raiz_repositorio: Path) -> None:
    """``scripts/entrada.sh`` genera las que falten: 48 bytes en base64 sin «=», «+» ni «/»."""
    entrada = (raiz_repositorio / "scripts" / "entrada.sh").read_text(encoding="utf-8")
    assert "openssl rand -base64 48 | tr -d '\\n=+/'" in entrada
    for semilla in range(1000):
        aleatorio = random.Random(semilla).randbytes(48)
        clave = re.sub(r"[=+/]", "", base64.b64encode(aleatorio).decode("ascii"))
        assert weak_secret_reason(clave) is None, clave


# ─────────────── administradores de contenidos (decisión 12 del E-28) ───────────────


def test_la_lista_de_administradores_admite_varias_direcciones(
    entorno: pytest.MonkeyPatch,
) -> None:
    entorno.setenv("CE_ADMIN_CORREO", " contenidos@uazuay.edu.ec,Docente@uazuay.edu.ec , ")
    assert Settings().admin_emails == frozenset(
        {"contenidos@uazuay.edu.ec", "docente@uazuay.edu.ec"}
    )


def test_una_sola_direccion_sigue_valiendo(entorno: pytest.MonkeyPatch) -> None:
    assert Settings().admin_emails == frozenset({"contenidos@uazuay.edu.ec"})


def test_un_administrador_puede_tener_cualquier_correo(entorno: pytest.MonkeyPatch) -> None:
    """Errata E-22 de la ERS v1.6: ni las cuentas ni el rol de administrador de contenidos exigen
    ya un correo de la Universidad. Quien administra lo decide esta lista, no el dominio."""
    entorno.setenv("CE_ADMIN_CORREO", "contenidos@uazuay.edu.ec, alguien@gmail.com")
    assert Settings().admin_emails == frozenset({"contenidos@uazuay.edu.ec", "alguien@gmail.com"})


@pytest.mark.parametrize("valor", ["", " , ", "no es un correo", "contenidos@uazuay.edu.ec,suelto"])
def test_una_lista_con_algo_que_no_es_un_correo_se_rechaza(
    entorno: pytest.MonkeyPatch, valor: str
) -> None:
    """Abrirla no es admitir cualquier cosa: sin dirección no hay a quién dar el rol."""
    entorno.setenv("CE_ADMIN_CORREO", valor)
    with pytest.raises(ValidationError, match="CE_ADMIN_CORREO"):
        Settings()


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
