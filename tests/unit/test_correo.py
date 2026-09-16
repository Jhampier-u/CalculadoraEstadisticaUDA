"""El envío del enlace de verificación (E-25, RF-SES-04, SUP-2).

El único correo que envía la aplicación es el enlace de un solo uso con el que se entra. Aquí se
comprueba lo que decide si se puede enviar y cómo se entrega, sin hablar con ningún servidor: el
cliente SMTP se sustituye por uno que anota lo que se le pide.

SUP-2 manda sobre todo lo demás: **sin mecanismo de correo no hay registro**, y el sistema opera
en modo anónimo sin que se resienta ningún requisito de prioridad A.

Escritas antes que la implementación.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any

import pytest
from structlog.testing import capture_logs

from app.config import Settings
from app.services import mail
from app.services.mail import MailError, registration_enabled, send_message, smtp_server

AJUSTES: dict[str, Any] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "https://estadistica.uazuay.edu.ec",
    "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
    "CE_MONGO_BD": "ce_uda_pruebas",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 200,
    "CE_MAX_MB_ARCHIVO": 10,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "smtp+starttls://b:s@correo.uazuay.edu.ec:2525",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 120,
    "CE_NIVEL_LOG": "WARNING",
}


def _ajustes(**cambios: Any) -> Settings:
    return Settings.model_validate({**AJUSTES, **cambios})


class Cliente:
    """Un servidor SMTP de mentira: anota lo que se le pide y no habla con nadie."""

    def __init__(self, registro: dict[str, Any], **argumentos: Any) -> None:
        self.registro = registro
        registro["creado"] = argumentos
        registro["acciones"] = []

    def __enter__(self) -> Cliente:
        return self

    def __exit__(self, *_: object) -> None:
        self.registro["acciones"].append("cerrado")

    def starttls(self, context: Any = None) -> None:
        self.registro["acciones"].append("starttls")

    def login(self, user: str, password: str) -> None:
        self.registro["acciones"].append(f"login:{user}")

    def send_message(self, message: EmailMessage) -> None:
        self.registro["acciones"].append("enviado")
        self.registro["mensaje"] = message


# ─────────────────────────────── qué servidor hay ───────────────────────────────


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        (
            "smtp+starttls://b:s@correo.uazuay.edu.ec:2525",
            ("correo.uazuay.edu.ec", 2525, "b", "s", False, True),
        ),
        (
            "smtp+starttls://correo.uazuay.edu.ec",
            ("correo.uazuay.edu.ec", 587, "", "", False, True),
        ),
        (
            "smtps://buzon@correo.uazuay.edu.ec",
            ("correo.uazuay.edu.ec", 465, "buzon", "", True, False),
        ),
        ("smtp://localhost:1025", ("localhost", 1025, "", "", False, False)),
    ],
)
def test_el_servidor_se_describe_con_una_sola_variable(url: str, esperado: tuple[Any, ...]) -> None:
    servidor = smtp_server(url)
    assert servidor is not None
    assert (
        servidor.host,
        servidor.port,
        servidor.user,
        servidor.password,
        servidor.tls,
        servidor.starttls,
    ) == esperado


SIN_SERVIDOR = ["", "   ", "http://correo.uazuay.edu.ec", "smtp://", "cualquier cosa"]


@pytest.mark.parametrize("url", SIN_SERVIDOR)
def test_una_direccion_que_no_describe_un_servidor_no_vale(url: str) -> None:
    assert smtp_server(url) is None


def test_sin_servidor_o_sin_quererlo_no_hay_registro() -> None:
    """SUP-2: el registro se desactiva y la aplicación sigue en modo anónimo."""
    assert registration_enabled(_ajustes()) is True
    assert registration_enabled(_ajustes(CE_REGISTRO_ACTIVO=False)) is False
    assert registration_enabled(_ajustes(CE_SMTP_URL="")) is False


# ─────────────────────────────── cómo se entrega ───────────────────────────────


def test_el_mensaje_se_entrega_cifrando_la_conexion_y_autenticandose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registro: dict[str, Any] = {}
    monkeypatch.setattr(
        mail, "SMTP", lambda *argumentos, **opciones: Cliente(registro, args=argumentos, **opciones)
    )
    send_message(_ajustes(), to="estudiante@uazuay.edu.ec", subject="Asunto", body="Cuerpo")

    assert registro["acciones"] == ["starttls", "login:b", "enviado", "cerrado"]
    mensaje = registro["mensaje"]
    assert mensaje["To"] == "estudiante@uazuay.edu.ec"
    assert mensaje["From"] == "calculadora@uazuay.edu.ec"
    assert mensaje["Subject"] == "Asunto"
    assert mensaje.get_content().strip() == "Cuerpo"


def test_con_tls_directo_no_se_negocia_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    registro: dict[str, Any] = {}
    monkeypatch.setattr(
        mail,
        "SMTP_SSL",
        lambda *argumentos, **opciones: Cliente(registro, args=argumentos, **opciones),
    )
    send_message(
        _ajustes(CE_SMTP_URL="smtps://correo.uazuay.edu.ec"),
        to="estudiante@uazuay.edu.ec",
        subject="Asunto",
        body="Cuerpo",
    )
    assert registro["acciones"] == ["enviado", "cerrado"]


def test_sin_servidor_configurado_el_envio_falla_con_su_motivo() -> None:
    with pytest.raises(MailError):
        send_message(_ajustes(CE_SMTP_URL=""), to="a@uazuay.edu.ec", subject="a", body="b")


def test_un_servidor_que_no_responde_no_deja_escapar_su_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-SEG-06: ni trazas ni detalles del servidor en lo que ve el usuario."""

    def falla(*argumentos: Any, **opciones: Any) -> None:
        raise smtplib.SMTPAuthenticationError(535, b"credenciales del buzon rechazadas")

    monkeypatch.setattr(mail, "SMTP", falla)
    # El registro estructurado necesita capturarse: el fallo se anota con su tipo, no su mensaje.
    with capture_logs() as registros, pytest.raises(MailError) as error:
        send_message(_ajustes(), to="a@uazuay.edu.ec", subject="a", body="b")
    assert "credenciales" not in str(error.value)
    assert "credenciales" not in str(registros)
    assert "correo_no_enviado" in str(registros)


def test_el_correo_del_destinatario_no_llega_al_registro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-PRI-01: un correo institucional identifica a una persona."""
    registro: dict[str, Any] = {}
    monkeypatch.setattr(
        mail, "SMTP", lambda *argumentos, **opciones: Cliente(registro, args=argumentos, **opciones)
    )
    # Sin comprobar qué nivel está configurado, que depende del entorno: lo que no puede
    # aparecer es el destinatario, ni en un registro ni en el otro.
    with capture_logs() as registros:
        send_message(_ajustes(), to="estudiante@uazuay.edu.ec", subject="a", body="b")
    assert "estudiante@uazuay.edu.ec" not in str(registros)
    assert all("correo" not in str(anotado.get("event", "")).lower() or "estudiante" not in str(anotado) for anotado in registros)  # fmt: skip
