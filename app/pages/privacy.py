"""Aviso de privacidad y derechos del titular (E-27, RNF-PRI-03, RNF-PRI-04).

La Ley Orgánica de Protección de Datos Personales del Ecuador pide dos cosas que hasta ahora
la aplicación cumplía por dentro pero no enseñaba:

- **Un aviso accesible desde la pantalla principal** que diga qué se conserva, cuánto tiempo
  y con qué finalidad (RNF-PRI-03). Está en ``/privacidad``, enlazado desde la cabecera, y
  no dice nada que el código no haga: los plazos salen de la configuración vigente.
- **Los derechos ejercitables desde la propia aplicación** (RNF-PRI-04). El de acceso y el de
  eliminación ya existían —la pantalla enseña los datos y ``/cuenta`` los borra—, pero el de
  portabilidad no: ``/cuenta/datos`` entrega en un JSON todo lo que el sistema guarda de
  quien lo pide, con sus filas tal como las escribió y sus análisis tal como se calcularon.
  Todo lo que se conserva en ese momento: cada conjunto y cada análisis, guardados con nombre o
  no, que también se conservan hasta que caducan (decisión 16 del E-28). Desde WP-B, cada conjunto
  dice además cuándo se guardó con nombre propio, si lo está (``guardadoEn``, RF-SES-05).

La descarga **no admite decir de quién son los datos**: son los de quien pide, y de nadie
más. El propietario sale de la cookie, igual que en el resto de la aplicación.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from app.api.dependencies import database_of, now, settings_of
from app.logging_config import get_logger
from app.pages.grid import existing_owner
from app.pages.identity import account_context
from app.pages.templating import htmx_config, templates
from app.repositories.analyses import AnalysisRepository
from app.repositories.datasets import DatasetRepository, StoredDataset
from app.repositories.users import user_account

__all__ = ["PORTABILITY_FORMAT", "router"]

_logger = get_logger(__name__)

router = APIRouter(include_in_schema=False)

PORTABILITY_FORMAT = "ce-uda-datos-personales/1"
"""Formato del archivo de portabilidad. Lleva versión porque alguien lo va a leer con otra cosa."""


@router.get("/privacidad", response_class=HTMLResponse)
async def privacy_notice(request: Request) -> HTMLResponse:
    """El aviso de RNF-PRI-03, con los plazos que de verdad aplica esta instalación."""
    settings = settings_of(request)
    return templates.TemplateResponse(
        request,
        "privacidad.html",
        {
            "horas_caducidad": settings.session_hours,
            "htmx_config": htmx_config(),
            **await account_context(request),
        },
    )


def _dataset(stored: StoredDataset) -> dict[str, Any]:
    document = stored.document
    return {
        "id": str(stored.id),
        "nombre": document.name,
        "origen": str(document.origin),
        "creadoEn": _moment(document.created_at),
        "modificadoEn": _moment(document.modified_at),
        "expiraEn": _moment(document.expires_at),
        "guardadoEn": _moment(document.saved_at),
        "columnas": [
            {"nombre": columna.name, "escala": str(columna.scale)} for columna in document.columns
        ],
        "filas": [list(fila) for fila in stored.rows],
    }


def _moment(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat().replace("+00:00", "Z")


@router.get("/cuenta/datos")
async def personal_data(request: Request) -> Response:
    """Todo lo que el sistema guarda de quien lo pide, para llevárselo (RNF-PRI-04).

    Sin cuenta también: una sesión anónima es tan titular de sus datos como una cuenta. Si
    no hay nada guardado, el archivo lo dice con sus listas vacías, que también es una
    respuesta al derecho de acceso.
    """
    owner = existing_owner(request)
    moment = now()
    data: dict[str, Any] = {
        "formato": PORTABILITY_FORMAT,
        "generadoEn": _moment(moment),
        "cuenta": None,
        "conjuntos": [],
        "analisis": [],
    }
    if owner is not None:
        database = await database_of(request)
        if owner.startswith("usuario:"):
            account = await user_account(database, owner.removeprefix("usuario:"))
            if account is not None:
                data["cuenta"] = {
                    "correo": account.email,
                    "altaEn": _moment(account.created_at),
                }
        datasets = await DatasetRepository(database).owned(owner, now=moment)
        data["conjuntos"] = [_dataset(stored) for stored in datasets]
        analyses = AnalysisRepository(database)
        for owned in await analyses.owned(owner, now=moment):
            snapshot = await analyses.get(owned.id, owner, now=moment)
            if snapshot is None:
                continue
            data["analisis"].append(
                {
                    "id": owned.id,
                    "nombre": owned.document.name,
                    "variables": list(owned.document.variables),
                    "medidas": list(owned.document.measures),
                    "creadoEn": _moment(owned.document.created_at),
                    "expiraEn": _moment(owned.document.expires_at),
                    "resultados": json.loads(snapshot.snapshot),
                }
            )
    _logger.info("datos_personales_descargados", conjuntos=len(data["conjuntos"]))
    cuerpo = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=cuerpo,
        media_type="application/json",
        headers={
            "Content-Disposition": (
                f'attachment; filename="calculadora-uda-mis-datos-{moment:%Y%m%d}.json"'
            )
        },
    )
