"""Lo que el proxy le pide a la aplicación que responda por él (Tabla 24, RNF-REN-04).

El límite de tamaño de la subida está en el proxy, en un punto único (Tabla 24): Nginx
rechaza el envío que no cabe sin llegar a pasárselo a la aplicación. Pero no sabe escribir el
mensaje que exige RNF-REN-04, con el límite y el tamaño recibido, ni con los textos de la
aplicación ni con el formato de error de la interfaz. Así que, al rechazarlo, le pide ese
mensaje a esta ruta: sin el cuerpo, y con el tamaño que declaraba la petición en la cabecera
``X-Original-Content-Length`` (``nginx/plantillas/calculadora.conf.template``).

La ruta no forma parte de la interfaz de programación de la Tabla 14, y el proxy no la deja
alcanzar desde fuera. Tampoco haría nada si se alcanzara: solo escribe una negativa.

A esta ruta solo llega su propia ruta interna, así que la aplicación no sabe si el envío rechazado
iba a la interfaz de programación o a la pantalla, que no leen el mismo mensaje (RNF-USA-07). Se lo
dice el proxy en ``X-Rejected-Audience``: ``screen`` cuando no iba a ``/api`` (E-28).
"""

from __future__ import annotations

import re
from typing import Final

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import settings_of
from app.middleware import body_too_large, upload_too_large

__all__ = [
    "AUDIENCE_HEADER",
    "DECLARED_LENGTH_HEADER",
    "REJECTED_BODY_PATH",
    "REJECTED_UPLOAD_PATH",
    "router",
]

REJECTED_UPLOAD_PATH: Final = "/interno/subida-demasiado-grande"
REJECTED_BODY_PATH: Final = "/interno/envio-demasiado-grande"
"""La de cualquier otro envío que no cabe por el límite general: un conjunto en JSON, un pegado."""
DECLARED_LENGTH_HEADER: Final = "X-Original-Content-Length"
AUDIENCE_HEADER: Final = "X-Rejected-Audience"
"""Quién lee la negativa: ``screen`` si el envío iba a la pantalla. Cualquier otro valor, la interfaz."""
_SCREEN: Final = "screen"

_SIZE = re.compile(r"[0-9]{1,18}")
"""Un tamaño que cabe en el ``off_t`` con el que lo mide Nginx; lo demás no es un tamaño."""

router = APIRouter(include_in_schema=False)


def _declared(request: Request) -> int | None:
    declared = request.headers.get(DECLARED_LENGTH_HEADER, "")
    return int(declared) if _SIZE.fullmatch(declared) else None


@router.get(REJECTED_UPLOAD_PATH)
async def rejected_upload(request: Request) -> JSONResponse:
    return upload_too_large(settings_of(request).max_file_mb, _declared(request))


@router.get(REJECTED_BODY_PATH)
async def rejected_body(request: Request) -> JSONResponse:
    screen = request.headers.get(AUDIENCE_HEADER, "") == _SCREEN
    return body_too_large(settings_of(request).max_file_mb, _declared(request), screen=screen)
