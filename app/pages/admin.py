"""Administración de contenidos: catálogo y tutorial (E-24, RF-SES-11, RF-TUT-05, RF-EXP-06).

El administrador de contenidos edita aquí lo que el programa dice, no lo que calcula: el
nombre, la definición y la referencia de cada medida, los pasos del recorrido y las entradas del
glosario. Cada cambio queda en el registro de auditoría con quién, qué y cuándo (Tabla 22).

**Lo que no puede hacer.** RF-SES-10 dice que los conjuntos de datos y los análisis son privados
de su propietario y que el administrador de contenidos no tiene acceso: este módulo no conoce
sus repositorios, y no hay ninguna ruta por la que pudiera verlos.

**La puerta es provisional.** Mientras el E-25 no traiga las cuentas institucionales y su rol
(RF-SES-04, RF-SES-11), se entra con una clave de la configuración (``CE_CLAVE_ADMIN``) y la
sesión se firma con la clave de sesión. Lo que ya es definitivo es todo lo demás: la cuenta de
administrador a la que se atribuyen los cambios existe en ``usuarios`` desde el primer acceso, y
la auditoría apunta a ella.
"""

from __future__ import annotations

import hmac
import time
from typing import Annotated, Any, Final

from fastapi import APIRouter, Form, Path, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConnectionFailure

from app.api.dependencies import database_of, now, settings_of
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
from app.repositories.users import admin_user, revoke_sessions, session_generation, user_email
from app.sessions import ADMIN_COOKIE, ADMIN_HOURS, admin_cookie, admin_of

__all__ = ["router"]

_logger = get_logger(__name__)

router = APIRouter(include_in_schema=False)

Database = AsyncDatabase[dict[str, Any]]

_KINDS: Final[tuple[ContentKind, ...]] = ("paso", "glosario")
"""Lo que se edita del tutorial: los pasos del recorrido y las entradas del glosario."""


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


# ─────────────────────────────── la puerta ───────────────────────────────


def _session(request: Request) -> str | None:
    """El administrador que abrió la sesión, si la cookie es auténtica y está vigente."""
    settings = settings_of(request)
    return admin_of(
        request.cookies.get(ADMIN_COOKIE), settings.session_secret, now=int(time.time())
    )


def _login(request: Request, message: str = "", status: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "admin_entrar.html",
        {"mensaje": message, "htmx_config": htmx_config()},
        status_code=status,
    )


def _page(request: Request, template: str, context: dict[str, Any], status: int = 200) -> HTMLResponse:  # fmt: skip
    return templates.TemplateResponse(
        request, template, {**context, "htmx_config": htmx_config()}, status_code=status
    )


@router.post("/admin/entrar", response_class=HTMLResponse)
async def enter(request: Request, clave: Annotated[str, Form(max_length=200)] = "") -> Response:
    """Abre la sesión de administración si la clave es la de la configuración."""
    settings = settings_of(request)
    if not hmac.compare_digest(clave, settings.admin_secret.get_secret_value()):
        _logger.warning("admin_clave_incorrecta")
        return _login(request, t("admin_clave_incorrecta"), status=401)
    try:
        database = await database_of(request)
        user = await admin_user(database, settings.admin_email, now=now())
        generation = await session_generation(database, user) or 0
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
    response = await _panel(request)
    response.set_cookie(
        ADMIN_COOKIE,
        admin_cookie(user, generation, settings.session_secret, now=int(time.time())),
        max_age=ADMIN_HOURS * 3600,
        httponly=True,
        samesite="strict",
        # Siempre, también sin TLS en desarrollo: los navegadores la aceptan en localhost, y
        # la clave de administración no viaja en claro en ningún entorno (RNF-SEG-05, E-27).
        secure=True,
        path="/admin",
    )
    _logger.info("admin_sesion_abierta")
    return response


@router.post("/admin/salir", response_class=HTMLResponse)
async def leave(request: Request) -> Response:
    """Cierra la sesión de administración, también en el servidor (E-27, ASVS 4.0 V3.3.1)."""
    user = _session(request)
    if user is not None:
        try:
            await revoke_sessions(await database_of(request), user)
        except ConnectionFailure as error:
            _logger.error("admin_sin_base_de_datos", **exception_summary(error))
    response = _login(request, t("admin_sesion_cerrada"))
    response.delete_cookie(ADMIN_COOKIE, path="/admin")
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
        return _login(request, t("admin_sin_base_de_datos"), status=503)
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
    """El panel de administración, o la puerta si no hay sesión."""
    if _session(request) is None:
        return _login(request)
    return await _panel(request)


@router.get("/admin/auditoria", response_class=HTMLResponse)
async def audit(request: Request) -> Response:
    """Los últimos cambios de contenido: quién, qué y cuándo (Tabla 22)."""
    if _session(request) is None:
        return _login(request)
    try:
        database = await database_of(request)
        entries = await recent_changes(database)
        names = {
            entry.actor: await user_email(database, entry.actor.removeprefix("usuario:"))
            for entry in entries
        }
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
    return _page(
        request,
        "admin_auditoria.html",
        {
            "cambios": [
                {
                    "quien": names.get(entry.actor) or entry.actor,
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
    if _session(request) is None:
        return _login(request)
    try:
        database = await database_of(request)
        entry = (await load_catalog(database)).get(clave)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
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
    user = _session(request)
    if user is None:
        return _login(request)
    if not (form.name.strip() and form.definition.strip()):
        return await _measure_error(request, clave, t("admin_texto_obligatorio"))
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
            actor=user,
            action="modificar",
            collection=_collection(CATALOG),
            key=clave,
            now=now(),
        )
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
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
    if _session(request) is None:
        return _login(request)
    kind = _kind(tipo)
    if kind is None:
        return _page(request, "admin_no_encontrado.html", {}, status=404)
    try:
        database = await database_of(request)
        entry = await tutorial_entry(database, kind, clave)
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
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
    user = _session(request)
    if user is None:
        return _login(request)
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
            actor=user,
            action="modificar",
            collection=_collection(TUTORIAL),
            key=clave,
            now=now(),
        )
    except ConnectionFailure as error:
        _logger.error("admin_sin_base_de_datos", **exception_summary(error))
        return _login(request, t("admin_sin_base_de_datos"), status=503)
    _logger.info("contenido_editado", coleccion=TUTORIAL, clave=clave)
    return _page(
        request,
        "admin_contenido.html",
        {"contenido": saved, "tipo": kind, "mensaje": t("admin_guardado")},
    )
