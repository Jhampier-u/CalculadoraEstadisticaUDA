"""Cuentas institucionales: entrar, guardar, recuperar y borrarlo todo (E-25, RF-SES-04 a RF-SES-10).

El principio rector es PR-4: **el uso completo funciona sin registro**. Todo lo de aquí es una
comodidad para conservar el trabajo, nunca una barrera, y sin servicio de correo no existe
siquiera (SUP-2): la aplicación sigue funcionando en modo anónimo.

- **Entrar es pedir un enlace.** Sin contraseña que robar y sin más datos personales que el
  correo institucional y la fecha de alta (RF-SES-04, RF-SES-09).
- **Entrar no pierde lo que se estaba haciendo**: el trabajo de la sesión anónima pasa a la
  cuenta, con su caducidad. Guardarlo con un nombre es lo que se la quita, a él y a su conjunto
  (RF-SES-05); lo demás de la cuenta caduca como sin ella (decisión 16 del E-28).
- **Recuperar no recalcula** (RF-SES-06): se presenta la instantánea guardada, con los convenios
  de entonces. Si la versión del motor ha cambiado, se advierte y se ofrece recalcular; si las
  dos difieren, se enseñan las dos (RF-SES-07, CU-11 5b). Si el conjunto ya no está, se dice y
  no se ofrece recálculo (CU-11 E1).
- **Los datos se guardan también por sí mismos** (RF-SES-05, WP-B): «Guardar datos», en la zona B,
  guarda con nombre propio lo que muestra la rejilla; «Mi cuenta» los lista, los abre en la pantalla
  y los elimina con confirmación (RNF-USA-03).
- **Borrar la cuenta borra todo**, en tres acciones desde la pantalla principal y sin pedir
  explicaciones (RF-SES-08).
"""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Annotated, Any, Final
from urllib.parse import urlencode

from bson import ObjectId
from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConnectionFailure
from starlette.concurrency import run_in_threadpool

from app.api.analyses import register_analysis
from app.api.dependencies import account_owner, database_of, now, session_unverified, settings_of
from app.logging_config import exception_summary, get_logger
from app.pages.canvas import cards_response
from app.pages.identity import account_context, current_account
from app.pages.templating import htmx_config, t, templates
from app.repositories.analyses import AnalysisRepository
from app.repositories.catalog import load_catalog
from app.repositories.datasets import DatasetRepository
from app.repositories.users import (
    ADMINISTRATOR,
    Account,
    Role,
    assign_role,
    claim,
    delete_account,
    pending_verification,
    revoke_sessions,
    start_verification,
    verify,
)
from app.schemas.analyses import AnalysisRequest
from app.services.accounts import (
    LINK_RESEND_SECONDS,
    VERIFICATION_MINUTES,
    SavedDatasetView,
    SavedView,
    addressable,
    new_verification,
    saved_dataset_views,
    saved_views,
    send_message,
    verification_expiry,
    verification_hash,
    verification_message,
)
from app.services.analyses import stored_analysis
from app.services.canvas import CanvasError, Recipe, card_from_analysis, parse_recipe
from app.services.catalog import stored_editorial
from app.services.datasets import expiry
from app.services.mail import MailError, registration_enabled
from app.sessions import (
    ACCOUNT_COOKIE,
    ADMIN_COOKIE,
    LINK_COOKIE,
    SESSION_COOKIE,
    account_cookie,
    account_options,
    admin_options,
    cookie_options,
    deletion_options,
    is_valid_token,
    link_mark,
    link_matches,
    link_options,
    new_token,
    owner_id,
)
from core.version import ENGINE_VERSION

__all__ = ["router"]

_logger = get_logger(__name__)

router = APIRouter(include_in_schema=False)

Database = AsyncDatabase[dict[str, Any]]


class EmailForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str = Field(alias="correo", max_length=254)


class SaveForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe: str = Field(alias="receta")
    name: str = Field(alias="nombre", max_length=120)


class AnalysisForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    analysis: str = Field(alias="analisis", max_length=24)


class RemoveForm(AnalysisForm):
    """Eliminar un análisis guardado: sin la confirmación explícita no se borra (RNF-USA-03)."""

    confirmed: bool = Field(default=False, alias="confirmado")


class OpenForm(AnalysisForm):
    """Abrir un análisis guardado desde «Mi cuenta», o recalcularlo (RF-SES-05, RF-SES-07)."""

    recalculate: str = Field(default="", alias="recalcular", max_length=10)


class DeleteForm(BaseModel):
    model_config = ConfigDict(extra="ignore")

    confirmed: bool = Field(default=False, alias="confirmado")


class TokenForm(BaseModel):
    """El testigo del enlace de acceso, en el cuerpo: nunca en la dirección (ASVS 4.0.3 V8.3.1)."""

    model_config = ConfigDict(extra="ignore")

    token: str = Field(default="", alias="testigo", max_length=100)


_GRID_VERSION: Final = r"^([0-9a-f]{24}([0-9a-f]{24})?)?$"
"""La versión del contenido que muestra la rejilla: su conjunto y, si se ha sustituido alguna vez,
su generación (E-18, :mod:`app.pages.grid`). Vacía, la rejilla no tiene conjunto."""


class DatasetSaveForm(BaseModel):
    """«Guardar datos» (RF-SES-05): el nombre y la versión de lo que muestra la rejilla, que el
    formulario envía con ``#rejilla-estado``."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="", alias="nombre", max_length=120)
    version: str = Field(default="", pattern=_GRID_VERSION)


class DatasetForm(BaseModel):
    """Un conjunto guardado de «Mi cuenta», por su identificador (RF-SES-05)."""

    model_config = ConfigDict(extra="ignore")

    dataset: str = Field(alias="conjunto", max_length=24)


class DatasetRemoveForm(DatasetForm):
    """Eliminar un conjunto guardado: sin la confirmación explícita no se elimina (RNF-USA-03)."""

    confirmed: bool = Field(default=False, alias="confirmado")


# ─────────────────────────────── lo que muestra la cabecera ───────────────────────────────


def _panel(request: Request, context: dict[str, Any], status: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "fragmentos/cuenta.html", context, status_code=status
    )


async def _account_panel(request: Request, message: str = "", status: int = 200) -> HTMLResponse:
    context = {**await account_context(request), "mensaje": message}
    return _panel(request, context, status)


# ─────────────────────────────── entrar y salir ───────────────────────────────


@router.post("/fragmentos/cuenta/entrar", response_class=HTMLResponse)
async def request_link(request: Request, form: Annotated[EmailForm, Form()]) -> Response:
    """Pide el enlace de un solo uso al correo que se escriba (RF-SES-04, errata E-22)."""
    settings = settings_of(request)
    if not registration_enabled(settings):
        # Sin servicio de correo no hay registro: ni siquiera existe la ruta (SUP-2).
        return templates.TemplateResponse(
            request,
            "fragmentos/cuenta_mensaje.html",
            {"mensaje": t("cuenta_sin_registro")},
            status_code=404,
        )
    email = form.email.strip().lower()
    if not addressable(email):
        return await _account_panel(request, t("cuenta_correo_no_valido"), status=422)
    token, digest = new_verification()
    try:
        database = await database_of(request)
        moment = now()
        started = await start_verification(
            database,
            email,
            token_hash=digest,
            expires_at=verification_expiry(moment),
            now=moment,
            resend_after=timedelta(seconds=LINK_RESEND_SECONDS),
        )
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return await _account_panel(request, t("cuenta_sin_base_de_datos"), status=503)
    if started is None:
        # Ya se pidió uno hace menos de un minuto: ni se envía otro ni se anula el que hay.
        _logger.info("cuenta_enlace_reciente")
        return await _account_panel(
            request, t("cuenta_enlace_reciente", segundos=LINK_RESEND_SECONDS), status=429
        )
    # En el fragmento: el navegador no lo envía al servidor ni lo deja en ningún registro, y la
    # página lo manda en el cuerpo (ASVS 4.0.3 V8.3.1, salvedad S-2 del E-28).
    link = f"{str(settings.base_url).rstrip('/')}/cuenta/verificar#testigo={token}"
    subject, body = verification_message(link)
    try:
        await run_in_threadpool(send_message, settings, to=email, subject=subject, body=body)
    except MailError:
        return await _account_panel(request, t("cuenta_correo_no_enviado"), status=503)
    _logger.info("cuenta_enlace_enviado")
    response = templates.TemplateResponse(
        request, "fragmentos/cuenta_mensaje.html", {"mensaje": t("cuenta_revise_su_correo")}
    )
    # El enlace solo abrirá la sesión en este navegador (E-27, ASVS 4.0 V4.2.2).
    response.set_cookie(
        LINK_COOKIE,
        link_mark(digest, settings.session_secret),
        **link_options(VERIFICATION_MINUTES),
    )
    return response


@router.get("/cuenta/verificar", response_class=HTMLResponse)
async def link_page(request: Request) -> Response:
    """La página a la que lleva el enlace del correo: envía su testigo en el cuerpo de un POST.

    El testigo va en el fragmento del enlace (``#testigo=…``), que el navegador no manda al
    servidor: lo lee el script de la página, lo borra de la dirección y lo envía con el formulario
    (ASVS 4.0.3 V8.3.1, salvedad S-2 del E-28). Hasta el E-28 iba en la consulta, y esta misma
    petición lo usaba; un testigo en la consulta ya no abre nada, ni se gasta.
    """
    return templates.TemplateResponse(
        request, "cuenta_verificar.html", {"htmx_config": htmx_config()}
    )


@router.post("/cuenta/verificar", response_class=HTMLResponse)
async def use_link(request: Request, form: Annotated[TokenForm, Form()]) -> Response:
    """Usa el enlace: abre la sesión de la cuenta y se lleva consigo el trabajo en curso."""
    settings = settings_of(request)
    digest = verification_hash(form.token)
    message = t("cuenta_enlace_no_valido")
    try:
        database = await database_of(request)
        if link_matches(request.cookies.get(LINK_COOKIE), digest, settings.session_secret):
            account = await verify(database, digest, now=now())
            if account is not None:
                await _sync_role(database, account, settings.admin_emails)
                await _claim_session(request, database, account)
        else:
            # Abierto en otro navegador: ni se entra ni se gasta. Quien lo pidió puede
            # seguir usándolo, y a quien lo ha recibido de otro no se le mete en su cuenta
            # ni se le quita el trabajo que tenga abierto (E-27, ASVS 4.0 V4.2.2).
            account = None
            if await pending_verification(database, digest, now=now()):
                _logger.warning("cuenta_enlace_de_otro_navegador")
                message = t("cuenta_enlace_otro_navegador")
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        account = None
    if account is None:
        return templates.TemplateResponse(
            request,
            "cuenta_enlace.html",
            {"mensaje": message, "htmx_config": htmx_config()},
            status_code=400,
        )
    _logger.info("cuenta_sesion_abierta")
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        ACCOUNT_COOKIE,
        account_cookie(
            account.id, account.session_generation, settings.session_secret, now=int(time.time())
        ),
        **account_options(),
    )
    # El testigo anónimo ya ha entregado su trabajo a la cuenta y no identifica nada: se
    # cambia por uno nuevo, como pide ASVS 4.0 V3.2.1, para que no valga después de entrar
    # ninguno que alguien hubiera podido fijar antes (E-27).
    response.set_cookie(SESSION_COOKIE, new_token(), **cookie_options(settings))
    response.delete_cookie(LINK_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


async def _sync_role(database: Database, account: Account, administrators: frozenset[str]) -> None:
    """Al entrar, la cuenta recibe el rol de administrador si su correo está en ``CE_ADMIN_CORREO``,
    y lo pierde si ha dejado de estar (RF-SES-11, decisión 12 del E-28)."""
    role: Role = ADMINISTRATOR if account.email in administrators else "usuario"
    if account.role != role:
        await assign_role(database, account.id, role)


async def _claim_session(request: Request, database: Database, account: Account) -> None:
    """Pasa a la cuenta lo que tenía la sesión anónima, para no perder el trabajo en curso."""
    token = request.cookies.get(SESSION_COOKIE)
    if not is_valid_token(token):
        return
    assert token is not None
    session = owner_id(token, settings_of(request).session_secret)
    claimed = await claim(database, session=session, account=f"usuario:{account.id}")
    if claimed:
        _logger.info("trabajo_reclamado", documentos=claimed)


@router.post("/fragmentos/cuenta/salir", response_class=HTMLResponse)
async def leave(request: Request) -> Response:
    """Cierra la sesión de la cuenta y devuelve a la sesión anónima que hubiera.

    La cierra en el servidor, no solo en este navegador: sube la generación de sesión de la
    cuenta, y ninguna copia de la cookie vuelve a valer (E-27, ASVS 4.0 V3.3.1). Con ella cae la
    sesión de administración de la misma persona, si la tenía (decisión 12 del E-28).

    Desde el E-28 (ASVS 4.0.3 V3.3.1 y V8.2.3):

    - si la base de datos no responde, la sesión sigue abierta en el servidor, y no se finge lo
      contrario: se dice, con 503, y la cookie se queda para volver a pulsar «Salir»;
    - la cookie se borra con los mismos atributos con que se puso: el navegador no borra una
      cookie ``__Host-`` sin ``Secure``;
    - la pantalla entera se vuelve a cargar como anónima (``HX-Redirect``): la rejilla y el
      lienzo de la cuenta no se quedan a la vista de quien se siente después.
    """
    settings = settings_of(request)
    owner = account_owner(request)
    if owner is None and session_unverified(request, ACCOUNT_COOKIE):
        return _session_still_open(request)
    if owner is not None:
        try:
            await revoke_sessions(await database_of(request), owner.removeprefix("usuario:"))
        except ConnectionFailure as error:
            _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
            return _session_still_open(request)
    response = _panel(
        request,
        {
            "cuenta": None,
            "registro_activo": registration_enabled(settings),
            "aviso_caducidad": True,
            "horas_caducidad": settings.session_hours,
            "mensaje": t("cuenta_sesion_cerrada"),
        },
    )
    _forget_sessions(response)
    response.headers["HX-Redirect"] = "/"
    return response


def _session_still_open(request: Request) -> HTMLResponse:
    """El panel de una sesión que no se ha podido cerrar: lo dice y deja «Salir» a mano."""
    settings = settings_of(request)
    context = {
        "cuenta": None,
        "sesion_abierta": True,
        "registro_activo": registration_enabled(settings),
        "aviso_caducidad": False,
        "horas_caducidad": settings.session_hours,
        "mensaje": t("cuenta_salida_fallida"),
    }
    return _panel(request, context, status=503)


def _forget_sessions(response: Response) -> None:
    """Borra del navegador la sesión de la cuenta y la de administración, con sus atributos."""
    response.delete_cookie(ACCOUNT_COOKIE, **deletion_options(account_options()))
    response.delete_cookie(ADMIN_COOKIE, **deletion_options(admin_options()))


# ─────────────────────────────── guardar y recuperar (CU-11) ───────────────────────────────


def _recipe(written: str) -> Recipe | None:
    try:
        return parse_recipe(written)
    except CanvasError:
        return None


@router.post("/fragmentos/cuenta/guardar", response_class=HTMLResponse)
async def keep(request: Request, form: Annotated[SaveForm, Form()]) -> Response:
    """Guarda un análisis del lienzo con un nombre, y con él una copia de sus datos (CU-11).

    CU-11 pide almacenar el conjunto de datos y restaurarlo «tal como se guardaron». El de la
    rejilla se sigue editando, vaciando y sustituyendo, así que se conserva una copia de los datos
    con los que se calculó, que la rejilla no toca (E-28). Si esos datos ya han cambiado, porque
    el lienzo aún no ha recalculado la tarjeta, ya no existen: se dice y no se guarda.

    Primero la copia, que caduca; después el análisis, sobre ella; y por último la copia pierde
    la caducidad. Un guardado interrumpido no deja nada para siempre, y repetirlo lo completa.
    """
    owner = account_owner(request)
    name = form.name.strip()
    recipe = _recipe(form.recipe)
    if owner is None:
        return _message(request, t("cuenta_guardar_sin_cuenta"), status=403)
    if not name or recipe is None or recipe.analysis_id is None:
        return _message(request, t("cuenta_guardar_sin_nombre"), status=422)
    try:
        database = await database_of(request)
        analyses = AnalysisRepository(database)
        datasets = DatasetRepository(database)
        moment = now()
        analysis = await analyses.metadata(recipe.analysis_id, owner, now=moment)
        if analysis is None:
            return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
        copy = await datasets.save_copy(
            analysis.dataset_id,
            owner,
            modified_at=analysis.dataset_modified_at,
            name=name,
            now=moment,
            expires_at=expiry(moment, settings_of(request)),
        )
        if copy is None:
            return _message(request, t("cuenta_guardar_datos_cambiados"), status=409)
        saved = await analyses.keep(
            recipe.analysis_id, owner, name=name, dataset_id=copy, now=moment
        )
        if saved is None:
            return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
        await datasets.keep_saved(copy, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    _logger.info("analisis_guardado")
    return _message(request, t("cuenta_guardado", nombre=name))


def _results(analysis: Any) -> Any:
    """Los resultados de un análisis, para compararlos con los de otro (CU-11 5b)."""
    return [variable.model_dump(mode="json", by_alias=True) for variable in analysis.variables]


def _message(request: Request, message: str, status: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "fragmentos/cuenta_mensaje.html", {"mensaje": message}, status_code=status
    )


def _page_message(request: Request, message: str, status: int) -> HTMLResponse:
    """Una página de cuenta que solo dice algo y lleva de vuelta a la calculadora."""
    return templates.TemplateResponse(
        request,
        "cuenta_enlace.html",
        {"mensaje": message, "htmx_config": htmx_config()},
        status_code=status,
    )


def _saved_list(request: Request, context: dict[str, Any]) -> HTMLResponse:
    """La lista de análisis guardados de «Mi cuenta», con lo que haya que decir sobre ella."""
    return templates.TemplateResponse(
        request,
        "fragmentos/cuenta_guardados.html",
        {"motor_vigente": ENGINE_VERSION, "mensaje": "", **context},
    )


async def _saved(request: Request, owner: str) -> tuple[SavedView, ...]:
    """Los análisis guardados de «Mi cuenta». Los datos de uno que también están guardados como
    conjunto no se borran con él, y su confirmación no lo anuncia (RF-SES-05)."""
    database = await database_of(request)
    kept = await DatasetRepository(database).saved_datasets(owner, now=now())
    return saved_views(
        await AnalysisRepository(database).saved(owner),
        engine_version=ENGINE_VERSION,
        kept_datasets={saved.id for saved in kept},
    )


async def _saved_datasets(request: Request, owner: str) -> tuple[SavedDatasetView, ...]:
    """Los conjuntos guardados de «Mi cuenta», con los análisis guardados que usan sus datos."""
    database = await database_of(request)
    datasets = await DatasetRepository(database).saved_datasets(owner, now=now())
    return saved_dataset_views(datasets, await AnalysisRepository(database).saved(owner))


@router.get("/cuenta", response_class=HTMLResponse)
async def account_page(request: Request) -> Response:
    """El espacio privado: lo guardado y el borrado de la cuenta (RF-SES-05, RF-SES-08)."""
    account = await current_account(request)
    if account is None:
        return templates.TemplateResponse(
            request,
            "cuenta_enlace.html",
            {"mensaje": t("cuenta_sin_sesion"), "htmx_config": htmx_config()},
            status_code=403,
        )
    owner = f"usuario:{account.id}"
    guardados: tuple[SavedView, ...] = ()
    conjuntos: tuple[SavedDatasetView, ...] = ()
    try:
        guardados = await _saved(request, owner)
        conjuntos = await _saved_datasets(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
    return templates.TemplateResponse(
        request,
        "cuenta.html",
        {
            "cuenta": account,
            "guardados": guardados,
            "conjuntos": conjuntos,
            "motor_vigente": ENGINE_VERSION,
            "htmx_config": htmx_config(),
        },
    )


@router.post("/cuenta/abrir", response_class=HTMLResponse)
async def open_on_screen(request: Request, form: Annotated[OpenForm, Form()]) -> Response:
    """Lleva un análisis guardado de «Mi cuenta» a la pantalla de trabajo (RF-SES-05, RF-SES-07).

    «Mi cuenta» no tiene lienzo, así que abrir o recalcular no puede pintar tarjetas en ella: sus
    botones apuntaban a un lienzo que la página no tiene (E-28). Esto abre en la rejilla los
    datos del análisis tal como se guardaron (CU-11, paso 4), en un conjunto de trabajo nuevo que
    se edita sin tocar lo guardado, y lleva a la pantalla, cuyo lienzo lo carga con las mismas
    rutas que lo recuperan (:func:`open_saved`) y lo recalculan (:func:`recalculate_saved`). Sin
    datos no se ofrece el recálculo: se abre la instantánea, que lo explica (CU-11 E1).
    """
    owner = account_owner(request)
    if owner is None:
        return _page_message(request, t("cuenta_sin_sesion"), status=403)
    try:
        database = await database_of(request)
        moment = now()
        stored = await AnalysisRepository(database).get(form.analysis, owner, now=moment)
        if stored is None:
            return _page_message(request, t("cuenta_analisis_no_encontrado"), status=404)
        opened = await DatasetRepository(database).open_saved(
            stored.document.dataset_id,
            owner,
            now=moment,
            expires_at=expiry(moment, settings_of(request)),
        )
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _page_message(request, t("cuenta_sin_base_de_datos"), status=503)
    query = {"analisis": form.analysis}
    if form.recalculate == "true" and opened is not None:
        query["recalcular"] = "true"
    return RedirectResponse(f"/?{urlencode(query)}", status_code=303)


@router.post("/fragmentos/cuenta/abrir", response_class=HTMLResponse)
async def open_saved(request: Request, form: Annotated[AnalysisForm, Form()]) -> Response:
    """Recupera un análisis guardado tal como se guardó (RF-SES-06, CU-11 pasos 3 a 5).

    Sus datos ya los ha abierto en la rejilla :func:`open_on_screen`; aquí solo se mira si la copia
    guardada sigue existiendo, para decirlo si no (CU-11 E1).
    """
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        database = await database_of(request)
        stored = await AnalysisRepository(database).get(form.analysis, owner, now=now())
        if stored is None:
            return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
        analysis = stored_analysis(stored.snapshot, created_at=stored.document.created_at)
        labels = {key: entry.name for key, entry in stored_editorial(await load_catalog(database)).items()}  # fmt: skip
        saved_data = str(stored.document.dataset_id)
        dataset = await DatasetRepository(database).get(saved_data, owner, now=now())
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    card = card_from_analysis(analysis, number=1, labels=labels)
    outdated = analysis.engine_version != ENGINE_VERSION
    message = t("cuenta_recuperado", nombre=stored.document.name or "")
    if dataset is None:
        message = t("cuenta_sin_conjunto")
    elif outdated:
        message = t("cuenta_otro_motor", guardado=analysis.engine_version, vigente=ENGINE_VERSION)
    return cards_response(request, message, cards=(card,))


@router.post("/fragmentos/cuenta/recalcular", response_class=HTMLResponse)
async def recalculate_saved(request: Request, form: Annotated[AnalysisForm, Form()]) -> Response:
    """Recalcula un análisis guardado con la versión vigente y enseña las dos (CU-11 5b)."""
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        database = await database_of(request)
        stored = await AnalysisRepository(database).get(form.analysis, owner, now=now())
        if stored is None:
            return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
        document = stored.document
        dataset = await DatasetRepository(database).get(str(document.dataset_id), owner, now=now())
        if dataset is None:
            return _message(request, t("cuenta_sin_conjunto"), status=409)
        body = AnalysisRequest.model_validate(
            {
                "conjuntoId": str(document.dataset_id),
                "variables": list(document.variables),
                "medidas": list(document.measures),
                "percentiles": list(document.percentiles),
                "opciones": document.options.model_dump(),
                "intervalos": None
                if document.intervals is None
                else document.intervals.model_dump(exclude_none=True),
            }
        )
        fresh = await register_analysis(request, database, dataset, body, owner=owner)
        labels = {key: entry.name for key, entry in stored_editorial(await load_catalog(database)).items()}  # fmt: skip
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    saved = stored_analysis(stored.snapshot, created_at=document.created_at)
    cards = (
        card_from_analysis(saved, number=1, labels=labels),
        card_from_analysis(fresh, number=2, labels=labels),
    )
    # Se comparan los resultados, que es lo que el usuario quiere saber si ha cambiado; no la
    # fecha ni el identificador, que cambian siempre.
    same = _results(saved) == _results(fresh)
    message = t("cuenta_recalculado_igual") if same else t("cuenta_recalculado_distinto")
    return cards_response(request, message, cards=cards)


@router.get("/fragmentos/cuenta/guardados", response_class=HTMLResponse)
async def saved_list(request: Request) -> Response:
    """La lista de análisis guardados tal como está: lo que deja cancelar una eliminación."""
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        guardados = await _saved(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    return _saved_list(request, {"guardados": guardados})


@router.post("/fragmentos/cuenta/eliminar-analisis", response_class=HTMLResponse)
async def remove_saved(request: Request, form: Annotated[RemoveForm, Form()]) -> Response:
    """Borra un análisis guardado, con confirmación explícita (RF-SES-05, RNF-USA-03).

    Sin ella, la lista vuelve con el panel que dice qué se pierde, como en la rejilla (E-28).
    Si era el último guardado con sus datos, la copia de los datos se borra con él: una cuenta
    solo conserva lo que guarda (decisión 16 del E-28), y el panel también lo dice.
    """
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    if not form.confirmed:
        return await _confirm_removal(request, owner, form.analysis)
    try:
        database = await database_of(request)
        removed = await AnalysisRepository(database).remove(form.analysis, owner)
        if removed is not None:
            await DatasetRepository(database).discard_saved(removed.dataset_id, owner)
        guardados = await _saved(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    if removed is None:
        return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
    _logger.info("analisis_guardado_eliminado")
    return _saved_list(request, {"guardados": guardados, "mensaje": t("cuenta_analisis_eliminado")})


async def _confirm_removal(request: Request, owner: str, analysis: str) -> Response:
    """La lista con el panel de confirmación del análisis que se quiere eliminar (RNF-USA-03)."""
    try:
        guardados = await _saved(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    if all(guardado.id != analysis for guardado in guardados):
        return _message(request, t("cuenta_analisis_no_encontrado"), status=404)
    return _saved_list(request, {"guardados": guardados, "confirmar": analysis})


# ─────────────── conjuntos de datos guardados con nombre propio (RF-SES-05, WP-B) ───────────────


def _data_message(
    request: Request, message: str, *, error: bool = False, status: int = 200
) -> HTMLResponse:
    """Lo que dice «Guardar datos» en su región de estado de la zona B."""
    return templates.TemplateResponse(
        request,
        "fragmentos/datos_guardar_mensaje.html",
        {"mensaje": message, "error": error},
        status_code=status,
    )


@router.post("/fragmentos/cuenta/guardar-conjunto", response_class=HTMLResponse)
async def keep_dataset(request: Request, form: Annotated[DatasetSaveForm, Form()]) -> Response:
    """Guarda con nombre propio los datos que muestra la rejilla (RF-SES-05).

    Se guarda la versión que la rejilla envía con su estado, en una copia que la rejilla no toca y que
    no caduca hasta que su dueño la elimine (decisión 16 del E-28). La petición va en la cola de la zona
    B, detrás de las ediciones que ya han salido, así que guarda también la última. Si otra pestaña ya
    ha cambiado los datos, los que se ven ya no existen: se dice y no se guarda nada. Unos mismos datos
    se guardan una sola vez: si ya lo estaban, se dice con qué nombre (PR-5).
    """
    owner = account_owner(request)
    if owner is None:
        return _data_message(
            request, t("cuenta_guardar_conjunto_sin_cuenta"), error=True, status=403
        )
    name = form.name.strip()
    if not name:
        return _data_message(
            request, t("cuenta_guardar_conjunto_sin_nombre"), error=True, status=422
        )
    if not form.version:
        return _data_message(request, t("cuenta_guardar_conjunto_vacio"), error=True, status=422)
    dataset_id = ObjectId(form.version[:24])
    generation = ObjectId(form.version[24:]) if form.version[24:] else None
    try:
        database = await database_of(request)
        moment = now()
        saved = await DatasetRepository(database).save_named(
            dataset_id,
            owner,
            generation=generation,
            name=name,
            now=moment,
            expires_at=expiry(moment, settings_of(request)),
        )
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _data_message(request, t("cuenta_sin_base_de_datos"), error=True, status=503)
    if saved is None:
        return _data_message(
            request, t("cuenta_guardar_conjunto_cambiados"), error=True, status=409
        )
    if saved.document.name != name:
        return _data_message(request, t("cuenta_conjunto_ya_guardado", nombre=saved.document.name))
    _logger.info("conjunto_guardado")
    return _data_message(request, t("cuenta_conjunto_guardado", nombre=name))


def _datasets_list(request: Request, context: dict[str, Any], status: int = 200) -> HTMLResponse:
    """La lista de conjuntos guardados de «Mi cuenta», con lo que haya que decir sobre ella."""
    return templates.TemplateResponse(
        request, "fragmentos/cuenta_conjuntos.html", context, status_code=status
    )


def _not_found(request: Request, conjuntos: tuple[SavedDatasetView, ...]) -> HTMLResponse:
    """La lista tal como está, con el aviso de que el conjunto pedido no existe o no es suyo."""
    context = {"conjuntos": conjuntos, "mensaje": t("cuenta_conjunto_no_encontrado")}
    return _datasets_list(request, context, status=404)


@router.get("/fragmentos/cuenta/conjuntos", response_class=HTMLResponse)
async def saved_datasets_list(request: Request) -> Response:
    """La lista de conjuntos guardados tal como está: lo que deja cancelar una eliminación."""
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        conjuntos = await _saved_datasets(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    return _datasets_list(request, {"conjuntos": conjuntos})


@router.post("/fragmentos/cuenta/abrir-conjunto", response_class=HTMLResponse)
async def open_dataset(request: Request, form: Annotated[DatasetForm, Form()]) -> Response:
    """Abre en la pantalla de trabajo un conjunto guardado (RF-SES-05, CU-11 paso 4).

    Crea con sus datos un conjunto de trabajo nuevo, que es el que muestra la rejilla y el que se edita
    sin tocar lo guardado, y lleva a la pantalla con ``HX-Redirect``. Esa navegación la hace HTMX: el
    indicador de progreso sigue a la vista mientras la pantalla se carga (RF-IUS-05). Como «Abrir» un
    análisis, no borra el conjunto que tuviera abierto la rejilla, que caduca como siempre.
    """
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        database = await database_of(request)
        repository = DatasetRepository(database)
        moment = now()
        saved = await repository.saved_dataset(form.dataset, owner, now=moment)
        opened = (
            None
            if saved is None
            else await repository.open_saved(
                saved.id, owner, now=moment, expires_at=expiry(moment, settings_of(request))
            )
        )
        if opened is None:
            return _not_found(request, await _saved_datasets(request, owner))
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    _logger.info("conjunto_guardado_abierto")
    return Response(status_code=204, headers={"HX-Redirect": "/"})


@router.post("/fragmentos/cuenta/eliminar-conjunto", response_class=HTMLResponse)
async def remove_dataset(request: Request, form: Annotated[DatasetRemoveForm, Form()]) -> Response:
    """Elimina un conjunto guardado, con confirmación explícita (RF-SES-05, RNF-USA-03).

    Sin ella, la lista vuelve con el panel que dice qué se pierde. Si sus datos los usa algún análisis
    guardado, no se borran: se quedan con él, que así se sigue abriendo y recalculando (CU-11), y el
    conjunto solo deja de estar guardado. El panel lo dice antes de confirmar, y la respuesta después.
    """
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    try:
        if not form.confirmed:
            conjuntos = await _saved_datasets(request, owner)
            if all(conjunto.id != form.dataset for conjunto in conjuntos):
                return _not_found(request, conjuntos)
            return _datasets_list(request, {"conjuntos": conjuntos, "confirmar": form.dataset})
        database = await database_of(request)
        removed = await DatasetRepository(database).forget_named(form.dataset, owner)
        conjuntos = await _saved_datasets(request, owner)
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    if removed is None:
        return _not_found(request, conjuntos)
    _logger.info("conjunto_guardado_eliminado")
    message = t("cuenta_conjunto_retirado") if removed.kept else t("cuenta_conjunto_eliminado")
    return _datasets_list(request, {"conjuntos": conjuntos, "mensaje": message})


# ─────────────────────────────── borrar la cuenta ───────────────────────────────


@router.post("/fragmentos/cuenta/borrar", response_class=HTMLResponse)
async def erase(request: Request, form: Annotated[DeleteForm, Form()]) -> Response:
    """Borra la cuenta y todo lo suyo, sin pedir explicaciones (RF-SES-08)."""
    owner = account_owner(request)
    if owner is None:
        return _message(request, t("cuenta_sin_sesion"), status=403)
    if not form.confirmed:
        return templates.TemplateResponse(request, "fragmentos/cuenta_borrar.html", {})
    try:
        database = await database_of(request)
        await delete_account(database, owner.removeprefix("usuario:"))
    except ConnectionFailure as error:
        _logger.error("cuenta_sin_base_de_datos", **exception_summary(error))
        return _message(request, t("cuenta_sin_base_de_datos"), status=503)
    _logger.info("cuenta_borrada")
    # La página «Mi cuenta» enseña el correo y los análisis de una cuenta que ya no existe: la
    # respuesta la sustituye entera, con el aviso y la vuelta a la calculadora (E-28, V8.2.3).
    response = templates.TemplateResponse(
        request,
        "fragmentos/cuenta_borrada.html",
        {},
        headers={"HX-Retarget": "body", "HX-Reswap": "innerHTML"},
    )
    _forget_sessions(response)
    return response
