"""Registro estructurado en JSON, con identificador de correlación (RNF-FIA-04).

Cada línea es un objeto JSON con marca de tiempo UTC, nivel, evento y, dentro de
una petición, su ``request_id``. Los registros de otras bibliotecas, Uvicorn
incluido, pasan por el mismo formato.

**Nada de datos del usuario.** Solo se registran metadatos: método, plantilla de
la ruta, estado, duración y tipos de error. Nunca cuerpos, parámetros, valores,
nombres de variables ni direcciones IP de origen. De ahí cuatro decisiones:

- De una excepción se registra el tipo y dónde ocurrió, nunca el mensaje, que
  puede arrastrar valores de los datos («could not convert string to float:
  'Juan'»). Vale también para las que registran las bibliotecas: Starlette
  relanza la excepción tras responder 500 y Uvicorn la registra con su traza.
  La única excepción es la comprobación de estado, que anota a propósito el
  error de la dependencia: no maneja datos del usuario y sin él no hay
  diagnóstico (``app/services/health.py``).
- El registro de acceso de Uvicorn se desactiva: anota la dirección de origen y
  la consulta completa. La línea de acceso la escribe el middleware de la
  aplicación, con la plantilla de la ruta.
- El registro de órdenes de PyMongo, que anota documentos, no baja de WARNING.
- Los avisos de openpyxl se ignoran: alguno lleva el valor de una celda, y Python
  los escribiría en la salida de errores, fuera de este formato.
"""

from __future__ import annotations

import logging
import sys
import traceback
import warnings

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

__all__ = ["configure_logging", "exception_summary", "get_logger"]


def exception_summary(error: BaseException) -> dict[str, object]:
    """Tipo de la excepción y marcos de su traza, sin el mensaje."""
    return {
        "error_type": type(error).__name__,
        "stack": [
            f"{frame.filename}:{frame.lineno} {frame.name}"
            for frame in traceback.extract_tb(error.__traceback__)
        ],
    }


def _summarize_exception(
    logger: WrappedLogger, method_name: str, event_dict: EventDict
) -> EventDict:
    """Sustituye ``exc_info`` por el resumen de la excepción, antes de que nadie la formatee."""
    exc_info = event_dict.pop("exc_info", None)
    if exc_info is True:
        exc_info = sys.exc_info()
    if isinstance(exc_info, tuple):
        exc_info = exc_info[1]
    if isinstance(exc_info, BaseException):
        event_dict.update(exception_summary(exc_info))
    return event_dict


_SHARED_PROCESSORS: list[Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.processors.add_log_level,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    _summarize_exception,
]


class _StdoutHandler(logging.Handler):
    """Escribe en el ``sys.stdout`` vigente al emitir, como hace structlog.

    ``logging.StreamHandler`` se queda con el flujo que había al configurarse, y
    las pruebas que capturan la salida lo sustituyen después.
    """

    def emit(self, record: logging.LogRecord) -> None:
        # Como logging.StreamHandler: un fallo al registrar no tumba la aplicación.
        try:
            print(self.format(record), file=sys.stdout, flush=True)
        except Exception:
            self.handleError(record)


def configure_logging(level: str) -> None:
    """Configura structlog y el registro estándar para emitir JSON por líneas."""
    numeric_level = logging.getLevelNamesMapping()[level]
    structlog.configure(
        processors=[*_SHARED_PROCESSORS, structlog.processors.JSONRenderer(ensure_ascii=False)],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )

    handler = _StdoutHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=_SHARED_PROCESSORS,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(ensure_ascii=False),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(numeric_level)

    # Uvicorn instala sus propios manejadores de texto; sus registros pasan a la raíz.
    for name in ("uvicorn", "uvicorn.error"):
        server = logging.getLogger(name)
        server.handlers = []
        server.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    access.disabled = True
    logging.getLogger("pymongo").setLevel(max(numeric_level, logging.WARNING))

    # openpyxl avisa con warnings de lo que no admite de un libro, y alguno lleva el
    # valor de una celda. La importación solo lee valores: nada de eso debe salir.
    warnings.filterwarnings("ignore", category=UserWarning, module=r"openpyxl\.")


def get_logger(name: str) -> structlog.typing.FilteringBoundLogger:
    """Registrador con nombre, que hereda el identificador de la petición en curso."""
    logger: structlog.typing.FilteringBoundLogger = structlog.get_logger(name)
    return logger
