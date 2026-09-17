"""Administración de contenidos: catálogo y tutorial (E-24, RF-SES-11, RF-TUT-05, RF-EXP-06).

El administrador de contenidos edita aquí lo que el programa dice, no lo que calcula: el
nombre, la definición y la referencia de cada medida, los pasos del recorrido y las entradas del
glosario. Cada cambio queda en el registro de auditoría con quién, qué y cuándo (Tabla 22).

**Lo que no puede hacer.** RF-SES-10 dice que los conjuntos de datos y los análisis son privados
de su propietario y que el administrador de contenidos no tiene acceso: este módulo no conoce
sus repositorios, y no hay ninguna ruta por la que pudiera verlos.

**La puerta tiene dos factores** (decisión 12 del E-28, ASVS 4.0.3 V4.3.1):

1. una sesión de cuenta institucional, abierta con el enlace de un solo uso que llega al correo
   —la posesión del buzón—, cuyo correo figure en ``CE_ADMIN_CORREO`` y que por eso tenga el rol
   de administrador de la Tabla 22;
2. la clave de administración, ``CE_CLAVE_ADMIN`` —el conocimiento—.

La sesión de administración queda ligada a esa cuenta: lleva su usuario y su generación, así que
salir de la cuenta la cierra también, y la auditoría registra su correo. Sin registro de cuentas
no hay primer factor, y por tanto no hay administración; la puerta lo explica. Hasta el E-28
bastaba la clave, y todos los cambios se atribuían a una cuenta compartida creada con el correo
de la configuración.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import time
from collections import deque
from collections.abc import Callable
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Form, Path, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConnectionFailure

from app.api.dependencies import database_of, now, session_unverified, settings_of
from app.config import Settings
from app.logging_config import exception_summary, get_logger
from app.pages.templating import htmx_config, t, templates
from app.repositories.admin import AuditedCollection, recent_changes, record_change
from app.repositories.catalog import load_catalog, save_catalog_entry
from app.repositories.collections import CATALOG, TUTORIAL
from app.repositories.tutorial import (
    ContentKind,
    load_tutorial,
    save_tutorial_entry,
    tutorial_entry,
)
from app.repositories.users import (
    ADMINISTRATOR,
    Account,
    assign_role,
    revoke_sessions,
    user_account,
    user_email,
)
from app.services.mail import registration_enabled
from app.services.tutorial import glossary_order
from app.sessions import (
    ACCOUNT_COOKIE,
    ADMIN_COOKIE,
    SessionClaim,
    account_claim,
    account_options,
    admin_claim,
    admin_cookie,
    admin_options,
    deletion_options,
)

__all__ = ["KEY_ATTEMPTS_LIMIT", "KEY_ATTEMPTS_WINDOW_SECONDS", "KeyAttempts", "router"]

_logger = get_logger(__name__)

router = APIRouter(include_in_schema=False)

Database = AsyncDatabase[dict[str, Any]]

_KINDS: Final[tuple[ContentKind, ...]] = ("paso", "glosario")
"""Lo que se edita del tutorial: los pasos del recorrido y las entradas del glosario."""

Door = Literal[
    "clave", "sin_cuenta", "sin_rol", "sin_registro", "salida_pendiente", "no_disponible"
]
"""Lo que enseña la puerta: el campo de la clave, o por qué no se puede entrar todavía."""


class CatalogForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(alias="nombre", max_length=200)
    definition: str = Field(alias="definicion", max_length=2000)
    reference: str = Field(alias="referencia", max_length=400)


class ContentForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(alias="titulo", max_length=200)
    text: str = Field(alias="texto", max_length=4000)
    formula: str = Field(default="", max_length=600)
    example: str = Field(default="", alias="ejemplo", max_length=2000)
    reference: str = Field(default="", alias="referencia", max_length=400)


# ─────────────────────────────── intentos de la clave ───────────────────────────────

KEY_ATTEMPTS_LIMIT: Final = 10
"""Intentos fallidos de la clave que admite una cuenta en una hora."""

KEY_ATTEMPTS_WINDOW_SECONDS: Final = 3600


class KeyAttempts:
    """Los intentos fallidos de la clave de cada cuenta en la última hora (ASVS 4.0.3 V2.2.1).

    V2.2.1 no admite más de 100 intentos fallidos por hora sobre una cuenta; aquí se frena a los
    :data:`KEY_ATTEMPTS_LIMIT`, y mientras dura el freno tampoco vale la clave buena. Solo prueba
    la clave quien ya ha entrado con una cuenta que tiene el rol, así que la memoria que ocupa
    está acotada por las cuentas de administración. Es del proceso, como el límite de peticiones.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._failures: dict[str, deque[float]] = {}

    def _recent(self, user: str) -> deque[float]:
        failures = self._failures.get(user, deque())
        while failures and failures[0] <= self.clock() - KEY_ATTEMPTS_WINDOW_SECONDS:
            failures.popleft()
        return failures

    def wait_seconds(self, user: str) -> float:
        """Lo que le falta a la cuenta para poder volver a probar la clave; cero si puede ya."""
        failures = self._recent(user)
        if len(failures) < KEY_ATTEMPTS_LIMIT:
            return 0.0
        return failures[0] + KEY_ATTEMPTS_WINDOW_SECONDS - self.clock()

    def failed(self, user: str) -> None:
        failures = self._recent(user)
        failures.append(self.clock())
        self._failures[user] = failures

    def succeeded(self, user: str) -> None:
        self._failures.pop(user, None)


def _attempts(request: Request) -> KeyAttempts:
    attempts: KeyAttempts = request.app.state.admin_key_attempts
    return attempts


def _key_matches(written: str, secret: SecretStr) -> bool:
    """Si la clave escrita es la de administración, en tiempo constante.

    Se comparan sus huellas y no los textos: ``hmac.compare_digest`` no admite textos con
    caracteres fuera de ASCII, y la puerta respondía 500 a una clave como «contraseña».
    """
    return hmac.compare_digest(
        hashlib.sha256(written.encode()).digest(),
        hashlib.sha256(secret.get_secret_value().encode()).digest(),
    )


# ─────────────────────────────── la puerta ───────────────────────────────


def _door(request: Request, door: Door, message: str = "", status: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "admin_entrar.html",
        {"puerta": door, "mensaje": message, "htmx_config": htmx_config()},
        status_code=status,
    )


def _unavailable(request: Request) -> HTMLResponse:
    return _door(request, "no_disponible", t("admin_sin_base_de_datos"), status=503)


def _page(request: Request, template: str, context: dict[str, Any], status: int = 200) -> HTMLResponse:  # fmt: skip
    return templates.TemplateResponse(
        request, template, {**context, "htmx_config": htmx_config()}, status_code=status
    )


def _claims(request: Request, settings: Settings) -> tuple[SessionClaim | None, SessionClaim | None]:  # fmt: skip
    """Lo que dicen las cookies de administración y de cuenta, si son auténticas y vigentes.

    Su generación ya la ha comparado con la de la base :class:`app.middleware.RevokedSessionMiddleware`:
    una revocada no llega hasta aquí.
    """
    moment = int(time.time())
    secret = settings.session_secret
    return (
        admin_claim(request.cookies.get(ADMIN_COOKIE), secret, now=moment),
        account_claim(request.cookies.get(ACCOUNT_COOKIE), secret, now=moment),
    )


async def _holds_role(database: Database, account: Account, settings: Settings) -> bool:
    """Si la cuenta es de administración: tiene el rol y su correo sigue en la lista.

    El rol se asigna al entrar con la cuenta (:mod:`app.pages.accounts`). Si el correo ha dejado
    de figurar en ``CE_ADMIN_CORREO``, se le retira aquí mismo, sin esperar a que vuelva a entrar.
    """
    listed = account.email in settings.admin_emails
    if account.role == ADMINISTRATOR and not listed:
        await assign_role(database, account.id, "usuario")
        _logger.info("admin_rol_retirado")
    return listed and account.role == ADMINISTRATOR


async def _administrator(request: Request, database: Database) -> Account | None:
    """La cuenta que tiene abierta la administración; nada si le falta algo.

    Las dos sesiones, la de administración y la de la cuenta, de la misma persona, y la cuenta
    con el rol. Una cookie de administración no abre nada en la cuenta de otra persona.
    """
    settings = settings_of(request)
    administration, account = _claims(request, settings)
    if administration is None or account is None or administration.user != account.user:
        return None
    found = await user_account(database, account.user)
    if found is None or not await _holds_role(database, found, settings):
        return None
    return found


async def _door_for(request: Request, database: Database) -> Door:
    """Qué le falta a quien llega a la puerta sin sesión de administración."""
    _, claim = _claims(request, settings_of(request))
    if claim is None:
        return "sin_cuenta"
    account = await user_account(database, claim.user)
    if account is None:
        return "sin_cuenta"
    return "clave" if await _holds_role(database, account, settings_of(request)) else "sin_rol"


async def _gate(request: Request) -> Account | HTMLResponse:
    """La cuenta que administra, o la puerta con lo que le falta.

    Sin registro de cuentas no hay primer factor (SUP-2). Si la base de datos no responde, no se
    sabe si las sesiones siguen abiertas, y se dice en lugar de pedir que se entre de nuevo.
    """
    if not registration_enabled(settings_of(request)):
        return _door(request, "sin_registro")
    if session_unverified(request, ADMIN_COOKIE) or session_unverified(request, ACCOUNT_COOKIE):
        return _unavailable(request)
    try:
        database = await database_of(request)
        account = await _administrator(request, database)
        if account is not None:
            return account
        door = await _door_for(request, database)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    return _door(request, door)


@router.post("/admin/entrar", response_class=HTMLResponse)
async def enter(request: Request, clave: Annotated[str, Form(max_length=200)] = "") -> Response:
    """Abre la sesión de administración con los dos factores: la cuenta con el rol y la clave.

    La clave no se mira hasta que la cuenta tiene el rol: sin el primer factor no se puede ni
    probar. Los intentos fallidos se frenan por cuenta (V2.2.1).
    """
    settings = settings_of(request)
    if not registration_enabled(settings):
        return _door(request, "sin_registro", status=403)
    if session_unverified(request, ACCOUNT_COOKIE):
        return _unavailable(request)
    _, claim = _claims(request, settings)
    if claim is None:
        return _door(request, "sin_cuenta", status=403)
    try:
        database = await database_of(request)
        account = await user_account(database, claim.user)
        if account is None:
            return _door(request, "sin_cuenta", status=403)
        if not await _holds_role(database, account, settings):
            _logger.warning("admin_cuenta_sin_rol")
            return _door(request, "sin_rol", status=403)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)

    attempts = _attempts(request)
    wait = attempts.wait_seconds(account.id)
    if wait > 0:
        _logger.warning("admin_intentos_agotados")
        message = t("admin_clave_intentos", minutos=math.ceil(wait / 60))
        return _door(request, "clave", message, status=429)
    if not _key_matches(clave, settings.admin_secret):
        attempts.failed(account.id)
        _logger.warning("admin_clave_incorrecta")
        return _door(request, "clave", t("admin_clave_incorrecta"), status=401)
    attempts.succeeded(account.id)

    response = await _panel(request)
    if response.status_code == 200:
        response.set_cookie(
            ADMIN_COOKIE,
            admin_cookie(
                account.id,
                account.session_generation,
                settings.session_secret,
                now=int(time.time()),
            ),
            # Secure siempre, también sin TLS en desarrollo: los navegadores la aceptan en
            # localhost, y la sesión no viaja en claro en ningún entorno (RNF-SEG-05, E-27).
            **admin_options(),
        )
        _logger.info("admin_sesion_abierta")
    return response


@router.post("/admin/salir", response_class=HTMLResponse)
async def leave(request: Request) -> Response:
    """Cierra la sesión de administración, también en el servidor (E-27, ASVS 4.0 V3.3.1).

    La cierra subiendo la generación de sesión de la persona, que es la misma de su cuenta: salir
    de la administración es salir también de la cuenta, en todos sus navegadores. Si la base de
    datos no responde, no se da por cerrada una sesión que sigue abierta: se dice, y las cookies
    se quedan para volver a intentarlo (E-28). Al borrarlas, con los mismos atributos con que se
    pusieron, que el navegador no borra una cookie ``__Host-`` sin ``Secure``.
    """
    settings = settings_of(request)
    administration, account = _claims(request, settings)
    claim = administration or account
    unverified = session_unverified(request, ADMIN_COOKIE) or session_unverified(
        request, ACCOUNT_COOKIE
    )
    if claim is None and unverified:
        return _door(request, "salida_pendiente", t("admin_salida_fallida"), status=503)
    if claim is not None:
        try:
            await revoke_sessions(await database_of(request), claim.user)
        except ConnectionFailure as error:
            _logger.error("admin_sin_base_de_datos", **exception_summary(error))
            return _door(request, "salida_pendiente", t("admin_salida_fallida"), status=503)
    door: Door = "sin_cuenta" if registration_enabled(settings) else "sin_registro"
    response = _door(request, door, t("admin_sesion_cerrada"))
    response.delete_cookie(ADMIN_COOKIE, **deletion_options(admin_options()))
    response.delete_cookie(ACCOUNT_COOKIE, **deletion_options(account_options()))
    _logger.info("admin_sesion_cerrada")
    return response


# ─────────────────────────────── el panel ───────────────────────────────


async def _panel(request: Request) -> HTMLResponse:
    """Lo que hay para editar: las medidas del catálogo y el contenido del tutorial."""
    try:
        database = await database_of(request)
        catalog = await load_catalog(database)
        contents = {kind: await load_tutorial(database, kind) for kind in _KINDS}
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    # El glosario, por orden alfabético, como en su página (RF-TUT-03); el recorrido, por sus pasos.
    contents["glosario"].sort(key=lambda entry: glossary_order(entry.title))
    return _page(
        request,
        "admin.html",
        {
            "medidas": sorted(catalog.values(), key=lambda entry: entry.name),
            "contenidos": [(kind, contents[kind]) for kind in _KINDS],
        },
    )


@router.get("/admin", response_class=HTMLResponse)
async def panel(request: Request) -> Response:
    """El panel de administración, o la puerta si falta alguno de los dos factores."""
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    return await _panel(request)


@router.get("/admin/auditoria", response_class=HTMLResponse)
async def audit(request: Request) -> Response:
    """Los últimos cambios de contenido: quién, qué y cuándo (Tabla 22)."""
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    try:
        database = await database_of(request)
        entries = await recent_changes(database)
        # Las entradas anteriores al E-28 no llevan el correo: se busca el de su cuenta.
        names = {
            entry.actor: await user_email(database, entry.actor.removeprefix("usuario:"))
            for entry in entries
            if entry.email is None
        }
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    return _page(
        request,
        "admin_auditoria.html",
        {
            "cambios": [
                {
                    "quien": entry.email or names.get(entry.actor) or entry.actor,
                    "accion": t(f"admin_accion_{entry.action}"),
                    "coleccion": entry.collection,
                    "clave": entry.key,
                    "cuando": entry.at.strftime("%d/%m/%Y %H:%M"),
                }
                for entry in entries
            ]
        },
    )


# ─────────────────────────────── editar el catálogo ───────────────────────────────


@router.get("/admin/catalogo/{clave}", response_class=HTMLResponse)
async def edit_measure(request: Request, clave: Annotated[str, Path(max_length=200)]) -> Response:
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    try:
        database = await database_of(request)
        entry = (await load_catalog(database)).get(clave)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    if entry is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    return _page(request, "admin_medida.html", {"medida": entry, "mensaje": ""})


@router.post("/admin/catalogo/{clave}", response_class=HTMLResponse)
async def save_measure(
    request: Request,
    clave: Annotated[str, Path(max_length=200)],
    form: Annotated[CatalogForm, Form()],
) -> Response:
    """Guarda lo editado de una medida y lo deja en la auditoría (RF-EXP-06, RF-SES-11)."""
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    if not (form.name.strip() and form.definition.strip() and form.reference.strip()):
        return await _measure_error(request, clave, t("admin_medida_obligatoria"))
    try:
        database = await database_of(request)
        saved = await save_catalog_entry(
            database,
            clave,
            name=form.name.strip(),
            definition=form.definition.strip(),
            reference=form.reference.strip(),
            now=now(),
        )
        if saved is None:
            return _page(request, "admin_no_encontrado.html", {}, status=404)
        await record_change(
            database,
            actor=account.id,
            email=account.email,
            action="modificar",
            collection=_collection(CATALOG),
            key=clave,
            now=now(),
        )
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    _logger.info("contenido_editado", coleccion=CATALOG, clave=clave)
    return _page(request, "admin_medida.html", {"medida": saved, "mensaje": t("admin_guardado")})


async def _measure_error(request: Request, key: str, message: str) -> Response:
    database = await database_of(request)
    entry = (await load_catalog(database)).get(key)
    if entry is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    return _page(request, "admin_medida.html", {"medida": entry, "mensaje": message}, status=422)


# ─────────────────────────────── editar el tutorial ───────────────────────────────


def _collection(name: str) -> AuditedCollection:
    assert name in ("catalogo_estadisticos", "contenido_tutorial")
    return name  # type: ignore[return-value]


def _kind(written: str) -> ContentKind | None:
    return next((kind for kind in _KINDS if kind == written), None)


@router.get("/admin/tutorial/{tipo}/{clave}", response_class=HTMLResponse)
async def edit_content(
    request: Request,
    tipo: Annotated[str, Path(max_length=20)],
    clave: Annotated[str, Path(max_length=200)],
) -> Response:
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    kind = _kind(tipo)
    if kind is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    try:
        database = await database_of(request)
        entry = await tutorial_entry(database, kind, clave)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    if entry is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    return _page(
        request,
        "admin_contenido.html",
        {"contenido": entry, "tipo": kind, "mensaje": ""},
    )


@router.post("/admin/tutorial/{tipo}/{clave}", response_class=HTMLResponse)
async def save_content(
    request: Request,
    tipo: Annotated[str, Path(max_length=20)],
    clave: Annotated[str, Path(max_length=200)],
    form: Annotated[ContentForm, Form()],
) -> Response:
    """Guarda una entrada del tutorial, con una versión más y su rastro (RF-TUT-05)."""
    account = await _gate(request)
    if isinstance(account, Response):
        return account
    kind = _kind(tipo)
    if kind is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    try:
        database = await database_of(request)
        entry = await tutorial_entry(database, kind, clave)
        if entry is None:
            return _page(request, "admin_no_encontrado.html", {}, status=404)
        if not (form.title.strip() and form.text.strip()):
            return _page(
                request,
                "admin_contenido.html",
                {"contenido": entry, "tipo": kind, "mensaje": t("admin_texto_obligatorio")},
                status=422,
            )
        saved = await save_tutorial_entry(
            database,
            kind,
            clave,
            {
                "titulo": form.title.strip(),
                "texto": form.text.strip(),
                "formula": form.formula.strip() or None,
                "ejemplo": form.example.strip() or None,
                "referencia": form.reference.strip() or None,
            },
            now=now(),
        )
        assert saved is not None
        await record_change(
            database,
            actor=account.id,
            email=account.email,
            action="modificar",
            collection=_collection(TUTORIAL),
            key=clave,
            now=now(),
        )
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _unavailable(request)
    _logger.info("contenido_editado", coleccion=TUTORIAL, clave=clave)
    return _page(
        request,
        "admin_contenido.html",
        {"contenido": saved, "tipo": kind, "mensaje": t("admin_guardado")},
    )
