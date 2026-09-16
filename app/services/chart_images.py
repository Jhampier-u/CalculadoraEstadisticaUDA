"""Imágenes de los gráficos: PNG a 300 ppp y SVG, de la misma especificación (E-21).

RF-GRA-06 y RF-GRA-10. La especificación de la figura la construye :mod:`app.services.charts`, y
de ella derivan la vista interactiva del navegador y las imágenes, nunca de dos rutas distintas:

- **El mismo dibujante.** Las imágenes las dibuja Plotly con el mismo archivo plotly.js que dibuja
  la vista de la pantalla, :data:`PLOTLY_JS`, en un Chrome sin interfaz que maneja Kaleido. No se
  recalcula ni se redibuja nada por otro camino.
- **Nada de fuera** (RNF-PRI-05). Kaleido carga por defecto MathJax de una red de distribución de
  contenidos; aquí se desactiva, y plotly.js es el archivo local, que se le da como URI ``file://``.
- **300 ppp.** La figura se dibuja a 960 × 600 píxeles CSS, con una escala de 300/96: 3000 × 1875
  píxeles, 10 × 6,25 pulgadas, y el PNG declara esa resolución en su bloque pHYs.
- **La misma figura, la misma imagen** (RF-API-04). El PNG sale idéntico; el SVG lleva un
  identificador que Plotly sortea en cada dibujo, y se sustituye por uno que depende de su
  contenido.
- **Un navegador para todas.** Se abre con la primera imagen, se reutiliza y se cierra con la
  aplicación; si falla al dibujar, se descarta y la siguiente imagen abre otro. Sin Chrome, pedir
  una imagen es un error explícito, no una imagen vacía.
- **Y se renueva.** Chromium no devuelve la memoria de cada dibujo: cada
  :data:`RENDERS_PER_BROWSER` imágenes se cierra y la siguiente abre otro (medida de rendimiento).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import re
import struct
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, NoReturn
from xml.sax.saxutils import escape, quoteattr

from choreographer.errors import ChromeNotFoundError
from kaleido import Kaleido

from app.logging_config import exception_summary, get_logger
from app.schemas.charts import ImageFormat

__all__ = [
    "IMAGE_HEIGHT",
    "IMAGE_WIDTH",
    "PLOTLY_JS",
    "PNG_DPI",
    "RENDERS_PER_BROWSER",
    "ChartImageError",
    "ChartRenderer",
    "ChromeNotFoundError",
    "deterministic_svg",
    "png_with_resolution",
    "png_with_text",
    "svg_with_metadata",
]

_logger = get_logger(__name__)

PLOTLY_JS: Final = Path(__file__).resolve().parents[1] / "static" / "js" / "plotly-4.0.0.min.js"
"""El plotly.js que dibuja la vista de la pantalla y las imágenes: el que trae plotly 7.0.0."""

IMAGE_WIDTH: Final = 960
IMAGE_HEIGHT: Final = 600
"""Tamaño de la figura en píxeles CSS, de 96 por pulgada: 10 × 6,25 pulgadas."""

PNG_DPI: Final = 300

_CSS_DPI: Final = 96
_TIMEOUT_SECONDS: Final = 30
"""Lo que puede tardar un dibujo, desde que empieza: la espera de turno va aparte."""
_QUEUE_SECONDS: Final = 30
"""Lo que una imagen espera turno. Más allá, quien la pidió ya no la está esperando."""
_TABS: Final = 1
"""Pestañas del navegador: dibujos a la vez. Cada una es un proceso de Chrome con su memoria."""
RENDERS_PER_BROWSER: Final = 10
"""Dibujos que hace un navegador antes de renovarse.

Medido en el despliegue: Chromium no devuelve la memoria de cada imagen, y tras 30 PNG y 10 PDF la
memoria del contenedor que no se puede recuperar había pasado de 305 a 915 MB, de 1 GB. Renovándolo
cada 20 dibujos, los gráficos variados de un PDF aún lo llevaban a unos 540 MB; con 10 se queda
dentro de lo que el presupuesto de memoria le deja (:data:`app.capacity.RESERVED_OUTSIDE_BUDGET`).
El navegador nuevo se abre al cerrar el anterior, así que la imagen siguiente no espera a que arranque.
"""
_METERS_PER_INCH: Final = 0.0254
_PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
_SVG_UID: Final = re.compile(rb'id="defs-([0-9a-f]{6})"')
_METADATA_NAMESPACE: Final = "https://calculadora.uda.edu.ec/exportacion"


class ChartImageError(RuntimeError):
    """No se ha podido dibujar la imagen: no hay navegador o no ha respondido a tiempo."""


# ─────────────────────────────── piezas ───────────────────────────────


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_with_resolution(png: bytes, dpi: int) -> bytes:
    """El PNG con su resolución declarada en un bloque pHYs, justo tras la cabecera.

    Un pHYs que ya trajera se sustituye. El resto de bloques no se toca.
    """
    if not png.startswith(_PNG_SIGNATURE):
        raise ValueError("no es un PNG")
    pixels_per_meter = round(dpi / _METERS_PER_INCH)
    phys = _chunk(b"pHYs", struct.pack(">IIB", pixels_per_meter, pixels_per_meter, 1))
    chunks: list[bytes] = []
    position = len(_PNG_SIGNATURE)
    while position < len(png):
        (length,) = struct.unpack(">I", png[position : position + 4])
        end = position + 12 + length
        kind = png[position + 4 : position + 8]
        if kind != b"pHYs":
            chunks.append(png[position:end])
            if kind == b"IHDR":
                chunks.append(phys)
        position = end
    return _PNG_SIGNATURE + b"".join(chunks)


def png_with_text(png: bytes, entries: Sequence[tuple[str, str]]) -> bytes:
    """El PNG con su procedencia escrita en bloques ``tEXt``, tras la cabecera (RF-OUT-04).

    Los bloques ``tEXt`` del formato PNG llevan texto Latin-1; lo que se escribe aquí —fechas,
    versiones e identificadores— lo es. Lo que no quepa se omite antes que corromper la imagen.
    """
    if not png.startswith(_PNG_SIGNATURE):
        raise ValueError("no es un PNG")
    written: list[bytes] = []
    for key, value in entries:
        try:
            pair = key.encode("latin-1")[:79] + b"\x00" + value.encode("latin-1")
        except UnicodeEncodeError:
            continue
        written.append(_chunk(b"tEXt", pair))
    chunks: list[bytes] = []
    position = len(_PNG_SIGNATURE)
    while position < len(png):
        (length,) = struct.unpack(">I", png[position : position + 4])
        end = position + 12 + length
        chunks.append(png[position:end])
        if png[position + 4 : position + 8] == b"IHDR":
            chunks.extend(written)
        position = end
    return _PNG_SIGNATURE + b"".join(chunks)


def svg_with_metadata(svg: bytes, entries: Sequence[tuple[str, str]]) -> bytes:
    """El SVG con su procedencia en un elemento ``metadata`` al principio (RF-OUT-04)."""
    opening = svg.find(b">")
    if not svg.lstrip().startswith(b"<svg") or opening < 0:
        return svg
    rows = "".join(
        f"<ce:dato ce:nombre={quoteattr(key)}>{escape(value)}</ce:dato>" for key, value in entries
    )
    metadata = f'<metadata><ce:exportacion xmlns:ce="{_METADATA_NAMESPACE}">{rows}</ce:exportacion></metadata>'  # fmt: skip
    return svg[: opening + 1] + metadata.encode("utf-8") + svg[opening + 1 :]


def deterministic_svg(svg: bytes) -> bytes:
    """El SVG con el identificador que sortea Plotly cambiado por uno derivado de su contenido.

    Plotly lo usa en los ``id`` de sus definiciones y recortes y en las referencias a ellos; solo
    ahí se sustituye, nunca en los textos.
    """
    found = _SVG_UID.search(svg)
    if found is None:
        return svg
    uid = found.group(1)
    references = re.compile(rb'(id="|url\(#|href="#)([A-Za-z-]*)' + re.escape(uid))

    def with_uid(new: bytes) -> bytes:
        return references.sub(lambda match: match.group(1) + match.group(2) + new, svg)

    digest = hashlib.sha256(with_uid(b"000000")).hexdigest()[:6].encode("ascii")
    return with_uid(digest)


# ─────────────────────────────── el dibujante ───────────────────────────────


class ChartRenderer:
    """Dibuja las imágenes de las figuras con un Chrome sin interfaz que abre al necesitarlo.

    **Por turnos, fuera del navegador.** Kaleido dibuja con una pestaña y pone en cola lo que
    llega mientras está ocupada; si el navegador falla y se cierra, cancela esa cola entera.
    Medido con 20 exportaciones a la vez, un solo dibujo que agotaba su plazo dejaba sin imagen
    a todos los que esperaban, con un 500 sin mensaje. Por eso el turno se espera aquí, y dentro
    del navegador nunca hay más dibujos que pestañas: si falla, falla solo el que dibujaba, y el
    siguiente abre otro navegador.

    **Una espera con límite.** Quien pide una imagen no espera más de ``queue_seconds`` a que le
    toque; pasado ese tiempo recibe el mismo error explícito que si el navegador no respondiera,
    y puede volver a intentarlo.
    """

    def __init__(self, *, queue_seconds: float = _QUEUE_SECONDS) -> None:
        self._kaleido: Any = None
        self._lock = asyncio.Lock()
        self._turn = asyncio.Semaphore(_TABS)
        self._queue_seconds = queue_seconds
        self._renders = 0
        self._opening: asyncio.Task[None] | None = None

    async def _browser(self) -> Any:
        async with self._lock:
            if self._kaleido is None:
                try:
                    # Como URI y no como ruta: Kaleido escribe la ruta en su página con la
                    # codificación local sin declararla, y una ruta con acentos no se encontraría
                    # con Python en modo UTF-8. La URI es ASCII.
                    browser = Kaleido(
                        n=_TABS,
                        plotlyjs=PLOTLY_JS.as_uri(),
                        mathjax=False,
                        timeout=_TIMEOUT_SECONDS,
                    )
                    await browser.open()
                except (ChromeNotFoundError, OSError) as error:
                    _logger.error("dibujante_no_disponible", **exception_summary(error))
                    raise ChartImageError("no se ha podido abrir el navegador") from None
                self._kaleido = browser
                self._renders = 0
            return self._kaleido

    async def render(self, specification: Mapping[str, Any], image_format: ImageFormat) -> bytes:
        """La imagen de la figura, en PNG a 300 ppp o en SVG.

        Raises:
            ChartImageError: si no hay navegador, si no le llega el turno a tiempo o si no ha
                dibujado a tiempo.
        """
        try:
            async with asyncio.timeout(self._queue_seconds):
                await self._turn.acquire()
        except TimeoutError:
            _logger.warning(
                "imagen_sin_turno", formato=image_format.value, espera_s=self._queue_seconds
            )
            raise ChartImageError("no le ha llegado el turno a la imagen") from None
        try:
            return await self._draw(specification, image_format)
        finally:
            self._turn.release()

    async def _draw(self, specification: Mapping[str, Any], image_format: ImageFormat) -> bytes:
        browser = await self._browser()
        options = {
            "format": image_format.value,
            "width": IMAGE_WIDTH,
            "height": IMAGE_HEIGHT,
            "scale": PNG_DPI / _CSS_DPI if image_format is ImageFormat.PNG else 1,
        }
        try:
            image: bytes = await browser.calc_fig(dict(specification), opts=options)
        except asyncio.CancelledError as error:
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                raise  # la petición se ha ido: el navegador no ha fallado
            # La ha cancelado el navegador al cerrarse: para quien la pidió, es una imagen que
            # no se ha podido dibujar, no un fallo sin explicación.
            await self._failed(browser, image_format, error)
        except Exception as error:
            await self._failed(browser, image_format, error)
        self._renders += 1
        if self._renders >= RENDERS_PER_BROWSER:
            # Con el turno tomado: dentro del navegador no hay ningún otro dibujo que cancelar.
            await self._discard(browser)
            # El siguiente se abre ya, y la próxima imagen lo encuentra abierto.
            self._opening = asyncio.ensure_future(self._preopen())
        if image_format is ImageFormat.PNG:
            return png_with_resolution(image, PNG_DPI)
        return deterministic_svg(image)

    async def _failed(
        self, browser: Any, image_format: ImageFormat, error: BaseException
    ) -> NoReturn:
        _logger.error("imagen_no_dibujada", formato=image_format.value, **exception_summary(error))
        # Un navegador que ha fallado no se reutiliza: la próxima imagen abre otro.
        await self._discard(browser)
        raise ChartImageError("no se ha podido dibujar la imagen") from None

    async def _discard(self, browser: Any) -> None:
        async with self._lock:
            if self._kaleido is not browser:
                return
            self._kaleido = None
        try:
            await browser.close()
        except Exception as error:
            _logger.warning("dibujante_no_cerrado", **exception_summary(error))

    async def _preopen(self) -> None:
        # Si no se puede abrir, lo registra _browser y lo dice la próxima imagen que se pida.
        with contextlib.suppress(ChartImageError):
            await self._browser()

    async def close(self) -> None:
        if self._opening is not None:
            await asyncio.gather(self._opening, return_exceptions=True)
        async with self._lock:
            if self._kaleido is not None:
                browser, self._kaleido = self._kaleido, None
                await browser.close()
