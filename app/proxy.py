"""Lo que el proxy le pide a la aplicación que responda por él (Tabla 24, RNF-REN-04).

El límite de tamaño de la subida está en el proxy, en un punto único (Tabla 24): Nginx
rechaza el envío que no cabe sin llegar a pasárselo a la aplicación. Pero no sabe escribir el
mensaje que exige RNF-REN-04, con el límite y el tamaño recibido, ni con los textos de la
aplicación ni con el formato de error de la interfaz. Así que, al rechazarlo, le pide ese
mensaje a esta ruta: sin el cuerpo, y con el tamaño que declaraba la petición en la cabecera
``X-Original-Content-Length`` (``nginx/plantillas/calculadora.conf.template``).

La ruta no forma parte de la interfaz de programación de la Tabla 14, y el proxy no la deja
alcanzar desde fuera. Tampoco haría nada si se alcanzara: solo escribe una negativa.
"""

from __future__ import annotations

import re
from typing import Final

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import settings_of
from app.middleware import upload_too_large

__all__ = ["DECLARED_LENGTH_HEADER", "REJECTED_UPLOAD_PATH", "router"]

REJECTED_UPLOAD_PATH: Final = "/interno/subida-demasiado-grande"
DECLARED_LENGTH_HEADER: Final = "X-Original-Content-Length"

_SIZE = re.compile(r"[0-9]{1,18}")
"""Un tamaño que cabe en el ``off_t`` con el que lo mide Nginx; lo demás no es un tamaño."""

router = APIRouter(include_in_schema=False)


@router.get(REJECTED_UPLOAD_PATH)
async def rejected_upload(request: Request) -> JSONResponse:
    declared = request.headers.get(DECLARED_LENGTH_HEADER, "")
    size = int(declared) if _SIZE.fullmatch(declared) else None
    return upload_too_large(settings_of(request).max_file_mb, size)
