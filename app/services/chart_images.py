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
- **Sin acumular memoria.** Tras cada dibujo, el navegador recoge su basura: si no, retiene el
  lienzo de cada imagen. Por si retuviera algo más, cada :data:`RENDERS_PER_BROWSER` imágenes se
  cierra y la siguiente abre otro (medida de rendimiento).
- **Nada espera para siempre.** Abrir y cerrar el navegador tienen plazo; uno que no responde se
  mata, con todos sus procesos.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import heapq
import itertools
import re
import struct
import zlib
from collections.abc import Mapping, Sequence
from enum import IntEnum
from pathlib import Path
from typing import Any, Final, NoReturn
from xml.sax.saxutils import escape, quoteattr

from choreographer.errors import ChromeNotFoundError
from choreographer.utils._kill import kill as kill_browser_process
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
    "RenderPriority",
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
_OPEN_SECONDS: Final = 30
"""Lo que puede tardar en abrirse el navegador. Medido: 1,5 s, también con 20 usuarios en sesión.

Sin plazo, un Chrome que se quedó cargando la página de Kaleido dejó sin imágenes a todos durante
tres minutos (medida de rendimiento). Eran 10 s hasta el 18 de septiembre de 2026: la primera
apertura en una máquina fría y compartida —el ejecutor de la integración continua— no llegó, y las
veintisiete imágenes de las pruebas siguientes se dibujaron sin problema con ese mismo Chromium. 30 s
es lo que ya espera su turno una imagen (``_QUEUE_SECONDS``), así que nadie espera más que antes.
"""
_CLOSE_SECONDS: Final = 15
"""Lo que puede tardar en cerrarse. Chromium espera 3 s a salir y 6 s a que lo maten."""
_QUEUE_SECONDS: Final = 30
"""Lo que una imagen espera turno. Más allá, quien la pidió ya no la está esperando."""
_TABS: Final = 1
"""Pestañas del navegador: dibujos a la vez. Cada una es un proceso de Chrome con su memoria."""
_COLLECT_SECONDS: Final = 5
"""Lo que puede tardar el navegador en recoger su basura. Medido: 15 ms."""
_COLLECT_GARBAGE: Final = 'typeof gc === "function" && gc()'
"""La recogida ordinaria de basura de la página, que el lanzador de Chromium de la imagen ofrece
(``--js-flags=--expose-gc``, en ``scripts/chromium``). Sin la bandera, no hace nada.

No la de las herramientas de desarrollo (``HeapProfiler.collectGarbage``): esa además tira el código
compilado, y cada dibujo volvía a compilar plotly.js: 740 ms en lugar de 200 (medida de rendimiento).
"""
RENDERS_PER_BROWSER: Final = 500
"""Dibujos que hace un navegador antes de renovarse: una red de seguridad.

Medido en el contenedor: sin recoger la basura, el proceso que dibuja crecía 21 MB por imagen, el
lienzo de 3000 × 1875 píxeles, y había que renovarlo cada 10 dibujos; con 20 usuarios eran 82
reaperturas de 1,5 s en diez minutos. Recogiéndola tras cada dibujo, 100 seguidos se quedaron en
unos 440 MB de contenedor, 330 de ellos de Chromium. El navegador nuevo se abre al cerrar el
anterior, así que la imagen siguiente no espera a que arranque.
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


def _text_chunk(key: str, value: str) -> bytes | None:
    """Un dato de texto del PNG: ``tEXt`` si cabe en Latin-1 y, si no, ``iTXt``, en UTF-8.

    La clave va siempre en Latin-1, como manda el formato en los dos bloques; una que no quepa no
    se escribe, antes que corromper la imagen. El ``iTXt`` va sin comprimir y en español.
    """
    try:
        keyword = key.encode("latin-1")[:79]
    except UnicodeEncodeError:
        return None
    try:
        return _chunk(b"tEXt", keyword + b"\x00" + value.encode("latin-1"))
    except UnicodeEncodeError:
        translated = key.encode("utf-8")
        return _chunk(
            b"iTXt", keyword + b"\x00\x00\x00es\x00" + translated + b"\x00" + value.encode("utf-8")
        )


def png_with_text(png: bytes, entries: Sequence[tuple[str, str]]) -> bytes:
    """El PNG con su procedencia escrita en bloques de texto, tras la cabecera (RF-OUT-04).

    Las fechas, las versiones y los identificadores caben en un ``tEXt``, que solo admite Latin-1.
    El convenio aplicado (RF-CAL-05) lleva «n − 1», con el signo menos tipográfico, que no cabe: va
    en un ``iTXt``, el bloque de texto UTF-8 del formato. Antes se omitía.
    """
    if not png.startswith(_PNG_SIGNATURE):
        raise ValueError("no es un PNG")
    written = [chunk for key, value in entries if (chunk := _text_chunk(key, value)) is not None]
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


class RenderPriority(IntEnum):
    """Quién dibuja antes cuando varios esperan turno: el número menor."""

    SINGLE = 0
    """Una imagen suelta, un PNG o un SVG: quien la pide espera esa sola imagen."""

    DOCUMENT_NEXT = 1
    """La siguiente imagen de un documento que ya ha empezado a dibujarse."""

    DOCUMENT_START = 2
    """La primera imagen de un documento."""


class _Turns:
    """Los turnos del navegador: por prioridad; dentro de cada una, por el orden en que empezó su
    documento, y si no, por orden de llegada."""

    def __init__(self, slots: int) -> None:
        self._free = slots
        self._waiting: list[tuple[int, int, int, asyncio.Future[None]]] = []
        self._arrivals = itertools.count()

    async def acquire(self, priority: RenderPriority, order: int | None = None) -> None:
        if self._free and not self._waiting:
            self._free -= 1
            return
        granted: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        arrival = next(self._arrivals)
        heapq.heappush(
            self._waiting, (priority, arrival if order is None else order, arrival, granted)
        )
        try:
            await granted
        except BaseException:
            if granted.done() and not granted.cancelled():
                # El turno llegó a la vez que la cancelación: se devuelve.
                self.release()
            else:
                granted.cancel()  # queda en la cola, y release() lo salta
            raise

    def release(self) -> None:
        while self._waiting:
            *_, granted = heapq.heappop(self._waiting)
            if not granted.done():
                granted.set_result(None)
                return
        self._free += 1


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

    **Por prioridades** (:class:`RenderPriority`). Medido con 20 usuarios en sesión: por orden de
    llegada, las imágenes de los PDF que coincidían se intercalaban, y cada uno esperaba turno
    cuatro veces. Primero las imágenes sueltas, después la siguiente de un documento ya empezado,
    y al final las que empiezan uno.
    """

    def __init__(self, *, queue_seconds: float = _QUEUE_SECONDS) -> None:
        self._kaleido: Any = None
        self._lock = asyncio.Lock()
        self._turn = _Turns(_TABS)
        self._documents = itertools.count()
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
                except (ChromeNotFoundError, OSError) as error:
                    _logger.error("dibujante_no_disponible", **exception_summary(error))
                    raise ChartImageError("no se ha podido abrir el navegador") from None
                await self._open(browser)
                self._kaleido = browser
                self._renders = 0
            return self._kaleido

    async def _open(self, browser: Any) -> None:
        """Abre el navegador en su plazo; si no lo cumple o falla, lo cierra y lo dice."""
        try:
            async with asyncio.timeout(_OPEN_SECONDS) as plazo:
                await browser.open()
        except TimeoutError:
            _logger.error("dibujante_no_abierto", espera_s=_OPEN_SECONDS)
        except Exception as error:
            # choreographer atrapa la cancelación con la que vence el plazo y la vuelve a lanzar
            # como error suyo, así que hay que preguntarle al plazo: si no, una apertura lenta se
            # registra como un navegador roto y se busca el fallo donde no está.
            if plazo.expired():
                _logger.error("dibujante_no_abierto", espera_s=_OPEN_SECONDS)
            else:
                _logger.error("dibujante_no_disponible", **exception_summary(error))
        else:
            return
        await self._shut(browser)
        raise ChartImageError("no se ha podido abrir el navegador")

    async def _shut(self, browser: Any) -> None:
        """Cierra un navegador en su plazo; si no responde, mata sus procesos."""
        try:
            async with asyncio.timeout(_CLOSE_SECONDS):
                await browser.close()
        except Exception as error:
            _logger.warning("dibujante_no_cerrado", **exception_summary(error))
            process = getattr(browser, "subprocess", None)
            if process is not None and process.poll() is None:
                # Espera a que muera hasta 6 s: fuera del bucle de eventos.
                await asyncio.to_thread(kill_browser_process, process)

    def new_document(self) -> int:
        """Un documento que va a pedir varias imágenes: sus turnos se ordenan por cuándo empezó."""
        return next(self._documents)

    async def render(
        self,
        specification: Mapping[str, Any],
        image_format: ImageFormat,
        *,
        priority: RenderPriority = RenderPriority.SINGLE,
        document: int | None = None,
        scale: float | None = None,
    ) -> bytes:
        """La imagen de la figura, en PNG a 300 ppp o en SVG.

        Args:
            priority: quién dibuja antes cuando varios esperan turno.
            document: el de :meth:`new_document`, si la imagen es de un documento.
            scale: píxeles del PNG por píxel CSS de la figura, si no son los de 300 ppp; el PDF
                los pide a 300 ppp del ancho al que imprime sus gráficos.

        Raises:
            ChartImageError: si no hay navegador, si no le llega el turno a tiempo o si no ha
                dibujado a tiempo.
        """
        try:
            async with asyncio.timeout(self._queue_seconds):
                await self._turn.acquire(priority, document)
        except TimeoutError:
            _logger.warning(
                "imagen_sin_turno", formato=image_format.value, espera_s=self._queue_seconds
            )
            raise ChartImageError("no le ha llegado el turno a la imagen") from None
        try:
            return await self._draw(specification, image_format, scale)
        finally:
            self._turn.release()

    async def _draw(
        self, specification: Mapping[str, Any], image_format: ImageFormat, scale: float | None
    ) -> bytes:
        browser = await self._browser()
        if image_format is not ImageFormat.PNG:
            scale = 1
        elif scale is None:
            scale = PNG_DPI / _CSS_DPI
        options = {
            "format": image_format.value,
            "width": IMAGE_WIDTH,
            "height": IMAGE_HEIGHT,
            "scale": scale,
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
        collected = await self._collect_garbage(browser)
        if not collected or self._renders >= RENDERS_PER_BROWSER:
            # Con el turno tomado: dentro del navegador no hay ningún otro dibujo que cancelar.
            await self._discard(browser)
            # El siguiente se abre ya, y la próxima imagen lo encuentra abierto.
            self._opening = asyncio.ensure_future(self._preopen())
        if image_format is ImageFormat.PNG:
            return png_with_resolution(image, round(scale * _CSS_DPI))
        return deterministic_svg(image)

    async def _collect_garbage(self, browser: Any) -> bool:
        """Pide a sus pestañas que liberen lo que ya no usan; ``False`` si no lo han hecho."""
        try:
            async with asyncio.timeout(_COLLECT_SECONDS):
                for tab in list(getattr(browser, "tabs", {}).values()):
                    await tab.send_command(
                        "Runtime.evaluate", params={"expression": _COLLECT_GARBAGE}
                    )
        except Exception as error:
            _logger.warning("memoria_del_dibujante_no_recogida", **exception_summary(error))
            return False
        return True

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
        await self._shut(browser)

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
                await self._shut(browser)
