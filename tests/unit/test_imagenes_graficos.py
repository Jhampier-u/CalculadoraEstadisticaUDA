"""Imágenes de los gráficos: PNG a 300 ppp y SVG, de la misma especificación (E-21).

RF-GRA-06 y RF-GRA-10, con la regla de arquitectura del E-21: la especificación de la figura se
construye en el servidor, y la vista del navegador y la imagen exportada derivan de ella, nunca
de dos rutas de generación distintas. Aquí se comprueba el camino de la imagen:

- la dibuja Plotly, con el mismo archivo plotly.js que sirve la pantalla, sobre la especificación
  que construye ``app/services/charts.py``, sin pedir nada a una red de distribución (RNF-PRI-05);
- el histograma de Puntaje dibujado usa exactamente los cinco intervalos de la Tabla 38: si
  difirieran, habría dos rutas de cálculo;
- el PNG mide 10 × 6,25 pulgadas a 300 ppp y lo declara, y la misma figura da la misma imagen.

Las que dibujan necesitan Chrome, como Kaleido: sin él fallan, no se omiten.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path
from typing import Any, ClassVar

import plotly
import pytest
from structlog.testing import capture_logs

from app.schemas.charts import ChartRequest, ImageFormat
from app.services import chart_images
from app.services.chart_images import (
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    PLOTLY_JS,
    PNG_DPI,
    RENDERS_PER_BROWSER,
    ChartImageError,
    ChartRenderer,
    deterministic_svg,
    png_with_resolution,
)
from app.services.charts import chart_response
from core.scales import type_variable

RAIZ = Path(__file__).resolve().parents[2]
SVG = "{http://www.w3.org/2000/svg}"

PUNTAJE = type_variable(
    "Puntaje",
    (62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68, 90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67),
)  # fmt: skip

# Tabla 38: límites de las cinco clases y sus frecuencias absolutas.
TABLA_38_LIMITES = ["30", "45", "60", "75", "90", "105"]
TABLA_38_FRECUENCIAS = [1, 1, 11, 8, 3]

PLOTLY_JS_SHA256 = "14461f3b4c91c8bb590a99d6d03c3fd031ca40eec07ebab79a5e3eac107cd7ca"
"""Huella del plotly.js 4.0.0 que trae plotly 7.0.0 (plotly/package_data/plotly.min.js)."""


def _histograma() -> dict[str, Any]:
    grafico = chart_response(
        ChartRequest.model_validate(
            {"conjuntoId": "6650a1b2c3d4e5f6a7b8c9d0", "variable": "Puntaje", "tipo": "histograma"}
        ),
        {"Puntaje": PUNTAJE},
    )
    return grafico.specification


@pytest.fixture(scope="module")
def dibujadas() -> Iterator[dict[str, list[bytes]]]:
    """El histograma de Puntaje, dibujado dos veces en cada formato con un mismo navegador."""

    async def dibujar() -> dict[str, list[bytes]]:
        dibujante = ChartRenderer()
        try:
            figura = _histograma()
            return {
                formato.value: [await dibujante.render(figura, formato) for _ in range(2)]
                for formato in ImageFormat
            }
        finally:
            await dibujante.close()

    yield asyncio.run(dibujar())


# ─────────────────────────────── una sola ruta ───────────────────────────────


def test_la_pantalla_y_las_imagenes_usan_el_mismo_plotly_js_el_de_plotly_py() -> None:
    """RF-GRA-06: la vista interactiva y la imagen las dibuja el mismo archivo."""
    assert PLOTLY_JS == RAIZ / "app" / "static" / "js" / "plotly-4.0.0.min.js"
    servido = PLOTLY_JS.read_bytes()
    assert hashlib.sha256(servido).hexdigest() == PLOTLY_JS_SHA256
    del_paquete = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
    assert servido == del_paquete.read_bytes(), (
        "plotly cambió de versión: vuelva a copiar su plotly.js"
    )
    assert version("plotly") == "7.0.0"
    assert servido[:200].decode("utf-8").count("plotly.js v4.0.0") == 1
    licencia = PLOTLY_JS.with_name("plotly-4.0.0.LICENSE.txt").read_text(encoding="utf-8")
    assert "MIT License" in licencia and "Plotly" in licencia


def test_kaleido_dibuja_con_ese_plotly_js_y_sin_pedir_nada_a_una_red(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kaleido carga por defecto MathJax de una CDN: no se le deja (RNF-PRI-05)."""
    creados: list[dict[str, Any]] = []

    class Espia:
        def __init__(self, **opciones: Any) -> None:
            creados.append(opciones)

        async def open(self) -> None:
            return None

        async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
            creados.append({"figura": figura, "opts": opts})
            return _png_minimo() if opts["format"] == "png" else b"<svg></svg>"

        async def close(self) -> None:
            return None

    monkeypatch.setattr(chart_images, "Kaleido", Espia)

    async def dibujar() -> None:
        dibujante = ChartRenderer()
        await dibujante.render({"data": [], "layout": {}}, ImageFormat.SVG)
        await dibujante.render({"data": [], "layout": {}}, ImageFormat.PNG)
        await dibujante.close()

    asyncio.run(dibujar())
    abierto, svg, png = creados
    assert (abierto["plotlyjs"], abierto["mathjax"]) == (PLOTLY_JS.as_uri(), False)
    # Kaleido escribe esa ruta en su página, con la codificación local y sin declararla, y Chrome la
    # lee como Windows-1252: con acentos en la ruta («Especificación») y Python en modo UTF-8, que
    # es como corre tasks.py, no encontraba plotly.js («Plotly is not defined»). Como URI, es ASCII.
    assert abierto["plotlyjs"].isascii()
    assert svg["opts"] == {
        "format": "svg",
        "width": IMAGE_WIDTH,
        "height": IMAGE_HEIGHT,
        "scale": 1,
    }
    assert png["opts"] == {
        "format": "png",
        "width": IMAGE_WIDTH,
        "height": IMAGE_HEIGHT,
        "scale": PNG_DPI / 96,
    }
    assert svg["figura"] == {"data": [], "layout": {}}


def test_sin_navegador_no_hay_imagen_y_se_dice(monkeypatch: pytest.MonkeyPatch) -> None:
    class SinChrome:
        def __init__(self, **opciones: Any) -> None:
            raise chart_images.ChromeNotFoundError("sin Chrome")

    monkeypatch.setattr(chart_images, "Kaleido", SinChrome)

    async def dibujar() -> None:
        await ChartRenderer().render({"data": [], "layout": {}}, ImageFormat.PNG)

    with capture_logs() as registros, pytest.raises(ChartImageError):
        asyncio.run(dibujar())
    assert [r["event"] for r in registros] == ["dibujante_no_disponible"]


def test_un_navegador_que_falla_no_se_reutiliza(monkeypatch: pytest.MonkeyPatch) -> None:
    """Si el navegador falla al dibujar, la imagen es un error y la siguiente abre otro: uno roto
    no deja la aplicación sin imágenes hasta reiniciarla."""
    abiertos: list[dict[str, bool]] = []

    class Fragil:
        def __init__(self, **opciones: Any) -> None:
            self.estado = {"cerrado": False}
            abiertos.append(self.estado)

        async def open(self) -> None:
            return None

        async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
            if len(abiertos) == 1:
                raise RuntimeError("el navegador se ha caído")
            return _png_minimo()

        async def close(self) -> None:
            self.estado["cerrado"] = True
            if len(abiertos) == 1:
                raise RuntimeError("tampoco se deja cerrar")

    monkeypatch.setattr(chart_images, "Kaleido", Fragil)

    async def dibujar() -> bytes:
        dibujante = ChartRenderer()
        with pytest.raises(ChartImageError):
            await dibujante.render({"data": [], "layout": {}}, ImageFormat.PNG)
        imagen = await dibujante.render({"data": [], "layout": {}}, ImageFormat.PNG)
        await dibujante.close()
        return imagen

    with capture_logs() as registros:
        imagen = asyncio.run(dibujar())
    assert imagen.startswith(b"\x89PNG")
    assert abiertos == [{"cerrado": True}, {"cerrado": True}]
    assert [r["event"] for r in registros] == ["imagen_no_dibujada", "dibujante_no_cerrado"]


# ─────────────────────────────── bajo carga (medida de rendimiento) ───────────────────────────────


class _Kaleido:
    """Un Kaleido de una pestaña que hace lo que hace el de verdad al cerrarse: cancelar los
    dibujos que tiene en curso. ``fallos`` dice cuántos de sus primeros dibujos fallan."""

    abiertos: ClassVar[list[_Kaleido]]
    fallos = 0

    def __init__(self, **opciones: Any) -> None:
        self.en_curso: list[asyncio.Task[bytes]] = []
        self.dibujos = 0
        self.pestana = asyncio.Lock()
        type(self).abiertos.append(self)

    async def open(self) -> None:
        return None

    async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
        self.dibujos += 1
        falla = len(type(self).abiertos) == 1 and self.dibujos <= type(self).fallos

        async def dibujo() -> bytes:
            async with self.pestana:  # una sola pestaña: los dibujos van de uno en uno
                await asyncio.sleep(0.01)
                if falla:
                    raise TimeoutError("el dibujo no ha terminado a tiempo")
                return _png_minimo()

        tarea = asyncio.ensure_future(dibujo())
        self.en_curso.append(tarea)
        return await tarea

    async def close(self) -> None:
        for tarea in self.en_curso:
            tarea.cancel()


def test_un_dibujo_que_falla_no_arrastra_a_los_que_esperan_turno(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Medido con 20 exportaciones a la vez: un dibujo que agotaba su plazo cerraba el navegador,
    y los que esperaban turno en él se cancelaban y respondían un 500 sin mensaje. Ahora esperan
    turno fuera del navegador, y el siguiente abre otro."""

    class UnFallo(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []
        fallos = 1

    monkeypatch.setattr(chart_images, "Kaleido", UnFallo)

    async def dibujar() -> list[bytes | BaseException]:
        dibujante = ChartRenderer()
        figura: dict[str, Any] = {"data": [], "layout": {}}
        resultados = await asyncio.gather(
            *(dibujante.render(figura, ImageFormat.PNG) for _ in range(4)),
            return_exceptions=True,
        )
        await dibujante.close()
        return resultados

    with capture_logs():
        primero, *demas = asyncio.run(dibujar())
    assert isinstance(primero, ChartImageError)
    assert all(isinstance(imagen, bytes) and imagen.startswith(b"\x89PNG") for imagen in demas)
    assert len(UnFallo.abiertos) == 2


def test_una_imagen_no_espera_turno_para_siempre(monkeypatch: pytest.MonkeyPatch) -> None:
    """Con el navegador ocupado más de lo que alguien espera una imagen, se responde que ahora no
    se puede dibujar, con el mismo error explícito, en lugar de quedarse en la cola."""
    liberar = asyncio.Event()

    class Ocupado(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []

        async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
            await liberar.wait()
            return _png_minimo()

    monkeypatch.setattr(chart_images, "Kaleido", Ocupado)

    async def dibujar() -> tuple[bytes | BaseException, ...]:
        dibujante = ChartRenderer(queue_seconds=0.05)
        figura: dict[str, Any] = {"data": [], "layout": {}}
        primera = asyncio.ensure_future(dibujante.render(figura, ImageFormat.PNG))
        await asyncio.sleep(0)
        segunda = await asyncio.gather(
            dibujante.render(figura, ImageFormat.PNG), return_exceptions=True
        )
        liberar.set()
        resultado = (await primera, *segunda)
        await dibujante.close()
        return resultado

    with capture_logs() as registros:
        primera, segunda = asyncio.run(dibujar())
    assert isinstance(primera, bytes)
    assert isinstance(segunda, ChartImageError)
    assert [r["event"] for r in registros] == ["imagen_sin_turno"]


def test_un_dibujo_cancelado_por_el_navegador_es_un_error_de_imagen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un navegador que se cierra cancela lo que dibuja. Esa cancelación no es de la petición:
    se responde con el error explícito de imágenes, no con un 500 sin mensaje."""

    class Cancelado(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []

        async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
            raise asyncio.CancelledError

    monkeypatch.setattr(chart_images, "Kaleido", Cancelado)

    async def dibujar() -> None:
        dibujante = ChartRenderer()
        try:
            await dibujante.render({"data": [], "layout": {}}, ImageFormat.PNG)
        finally:
            await dibujante.close()

    with capture_logs() as registros, pytest.raises(ChartImageError):
        asyncio.run(dibujar())
    assert [r["event"] for r in registros] == ["imagen_no_dibujada"]


def test_si_se_cancela_la_peticion_la_cancelacion_sigue_su_curso(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quien pidió la imagen se ha ido: eso no es un fallo del navegador, que sigue sirviendo."""
    empezado = asyncio.Event()

    class Lento(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []

        async def calc_fig(self, figura: Any, opts: dict[str, Any]) -> bytes:
            empezado.set()
            await asyncio.sleep(3600)
            return _png_minimo()

    monkeypatch.setattr(chart_images, "Kaleido", Lento)

    async def dibujar() -> None:
        dibujante = ChartRenderer()
        tarea = asyncio.ensure_future(dibujante.render({"data": [], "layout": {}}, ImageFormat.PNG))
        await empezado.wait()
        tarea.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tarea
        assert dibujante._kaleido is not None, "el navegador se descartó por una cancelación ajena"
        await dibujante.close()

    with capture_logs() as registros:
        asyncio.run(dibujar())
    assert registros == []


def test_el_navegador_se_renueva_cada_cierto_numero_de_dibujos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Medido en el despliegue: Chromium no devuelve la memoria de cada imagen, unos 7 MB por
    dibujo, y tras 30 PNG y 10 PDF la memoria del contenedor que no se puede recuperar había
    pasado de 305 a 915 MB, de 1 GB. Con el uso de un día, el núcleo lo acababa matando. Cada
    ``RENDERS_PER_BROWSER`` dibujos se cierra, con el turno tomado, y el siguiente abre otro."""

    class Contado(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []
        cerrados = 0

        async def close(self) -> None:
            type(self).cerrados += 1

    monkeypatch.setattr(chart_images, "Kaleido", Contado)
    total = 2 * RENDERS_PER_BROWSER + 1

    async def dibujar() -> None:
        dibujante = ChartRenderer()
        figura: dict[str, Any] = {"data": [], "layout": {}}
        for _ in range(total):
            await dibujante.render(figura, ImageFormat.PNG)
        await dibujante.close()

    asyncio.run(dibujar())
    assert [abierto.dibujos for abierto in Contado.abiertos] == [
        RENDERS_PER_BROWSER,
        RENDERS_PER_BROWSER,
        1,
    ]
    assert Contado.cerrados == 3


def test_el_navegador_nuevo_se_abre_sin_esperar_a_la_siguiente_imagen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Abrir un navegador cuesta más de un segundo. Si lo pagara la imagen que llega después de
    renovarlo, una de cada ``RENDERS_PER_BROWSER`` tardaría eso de más: se abre al cerrar el
    anterior, y la siguiente imagen lo encuentra abierto."""

    class Contado(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []

    monkeypatch.setattr(chart_images, "Kaleido", Contado)

    async def dibujar() -> int:
        dibujante = ChartRenderer()
        figura: dict[str, Any] = {"data": [], "layout": {}}
        for _ in range(RENDERS_PER_BROWSER):
            await dibujante.render(figura, ImageFormat.PNG)
        await asyncio.sleep(0.01)
        abiertos = len(Contado.abiertos)
        await dibujante.close()
        return abiertos

    assert asyncio.run(dibujar()) == 2


def test_cerrar_el_dibujante_espera_al_navegador_que_se_estaba_abriendo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Al apagar la aplicación no puede quedar un navegador a medio abrir y sin cerrar."""
    cerrados: list[int] = []

    class Lento(_Kaleido):
        abiertos: ClassVar[list[_Kaleido]] = []

        async def open(self) -> None:
            await asyncio.sleep(0.05)

        async def close(self) -> None:
            cerrados.append(len(type(self).abiertos))

    monkeypatch.setattr(chart_images, "Kaleido", Lento)

    async def dibujar() -> None:
        dibujante = ChartRenderer()
        figura: dict[str, Any] = {"data": [], "layout": {}}
        for _ in range(RENDERS_PER_BROWSER):
            await dibujante.render(figura, ImageFormat.PNG)
        await dibujante.close()

    asyncio.run(dibujar())
    assert len(Lento.abiertos) == 2
    assert len(cerrados) == 2, "el navegador que se estaba abriendo se ha quedado abierto"


# ─────────────────────────────── la prueba obligatoria del E-21 ───────────────────────────────


def test_el_histograma_dibujado_usa_los_cinco_intervalos_de_la_tabla_38(
    dibujadas: dict[str, list[bytes]],
) -> None:
    """Si el dibujo usara otras clases que la tabla de frecuencias, habría dos rutas de cálculo."""
    raiz = ET.fromstring(dibujadas["svg"][0])
    marcas = [
        texto.text
        for grupo in raiz.iter(f"{SVG}g")
        if grupo.get("class") == "xtick"
        for texto in grupo.iter(f"{SVG}text")
    ]
    assert marcas == TABLA_38_LIMITES

    (barras,) = [g for g in raiz.iter(f"{SVG}g") if g.get("class") == "trace bars"]
    rectangulos = []
    for camino in barras.iter(f"{SVG}path"):
        # «M0,420V383.73H160V420Z»: de x0 a x1, desde la base hasta la altura de la barra.
        x0, base, arriba, x1 = map(float, re.findall(r"-?\d+(?:\.\d+)?", str(camino.get("d")))[:4])
        rectangulos.append((x0, x1, base - arriba))
    assert len(rectangulos) == 5
    # Contiguas, sin separación (Tabla 18), y de alturas proporcionales a las frecuencias. Plotly
    # escribe las coordenadas con dos decimales: cada altura es un número entero de veces la de
    # una observación, a menos de un píxel.
    assert all(rectangulos[i][1] == rectangulos[i + 1][0] for i in range(4))
    alto_de_una = rectangulos[0][2] / TABLA_38_FRECUENCIAS[0]
    assert [round(alto / alto_de_una) for _, _, alto in rectangulos] == TABLA_38_FRECUENCIAS
    assert all(
        abs(alto - frecuencia * alto_de_una) < 1
        for (_, _, alto), frecuencia in zip(rectangulos, TABLA_38_FRECUENCIAS, strict=True)
    )

    titulos = [t.text for t in raiz.iter(f"{SVG}text") if "gtitle" in str(t.get("class"))]
    assert titulos[0] == "Histograma de Puntaje"
    assert any(t.text == "n = 24" for t in raiz.iter(f"{SVG}text"))


def test_el_png_mide_10_por_6_25_pulgadas_a_300_ppp_y_lo_declara(
    dibujadas: dict[str, list[bytes]],
) -> None:
    """RF-GRA-10: 960 × 600 píxeles de la figura, a 300/96, son 3000 × 1875 píxeles."""
    png = dibujadas["png"][0]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    ancho, alto = struct.unpack(">II", png[16:24])
    assert (ancho, alto) == (3000, 1875)
    assert _phys(png) == (11811, 11811, 1)


def test_la_misma_figura_da_la_misma_imagen(dibujadas: dict[str, list[bytes]]) -> None:
    """RF-API-04: el SVG se libra del identificador que Plotly sortea en cada dibujo."""
    for formato, (primera, segunda) in dibujadas.items():
        assert primera == segunda, formato


# ─────────────────────────────── piezas ───────────────────────────────


def _chunk(tipo: bytes, datos: bytes) -> bytes:
    return (
        struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))
    )


def _png_minimo(*extra: bytes) -> bytes:
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    idat = _chunk(b"IDAT", zlib.compress(b"\x00\x00"))
    return b"\x89PNG\r\n\x1a\n" + ihdr + b"".join(extra) + idat + _chunk(b"IEND", b"")


def _bloques(png: bytes) -> list[tuple[bytes, bytes]]:
    bloques, posicion = [], 8
    while posicion < len(png):
        (largo,) = struct.unpack(">I", png[posicion : posicion + 4])
        tipo, datos = png[posicion + 4 : posicion + 8], png[posicion + 8 : posicion + 8 + largo]
        (crc,) = struct.unpack(">I", png[posicion + 8 + largo : posicion + 12 + largo])
        assert crc == zlib.crc32(tipo + datos), tipo
        bloques.append((tipo, datos))
        posicion += 12 + largo
    return bloques


def _phys(png: bytes) -> tuple[int, int, int]:
    (datos,) = [datos for tipo, datos in _bloques(png) if tipo == b"pHYs"]
    x, y, unidad = struct.unpack(">IIB", datos)
    return x, y, unidad


def test_la_resolucion_del_png_va_en_su_bloque_phys_tras_la_cabecera() -> None:
    resultado = png_with_resolution(_png_minimo(), 300)
    assert [tipo for tipo, _ in _bloques(resultado)] == [b"IHDR", b"pHYs", b"IDAT", b"IEND"]
    assert _phys(resultado) == (11811, 11811, 1)
    # Una resolución que ya traía se sustituye, no se duplica.
    otra = png_with_resolution(
        _png_minimo(_chunk(b"pHYs", struct.pack(">IIB", 3780, 3780, 1))), 300
    )
    assert [tipo for tipo, _ in _bloques(otra)].count(b"pHYs") == 1
    assert _phys(otra) == (11811, 11811, 1)


def test_el_svg_cambia_el_identificador_sorteado_por_uno_que_depende_de_su_contenido() -> None:
    def svg(uid: str, texto: str = "Puntaje") -> bytes:
        return (
            f'<svg><defs id="defs-{uid}"><clipPath id="clip{uid}xyplot"/></defs>'
            f'<g clip-path="url(#clip{uid}xyplot)"><text>{texto}</text></g>'
            f'<defs id="topdefs-{uid}"/></svg>'
        ).encode()

    uno, otro = deterministic_svg(svg("4d2d13")), deterministic_svg(svg("c030ff"))
    assert uno == otro
    assert b"4d2d13" not in uno
    assert deterministic_svg(svg("4d2d13", "Facultad")) != uno
    # Solo en los identificadores y en las referencias a ellos: los textos no se tocan.
    con_la_secuencia = deterministic_svg(svg("4d2d13", "Caso 4d2d13"))
    assert b"<text>Caso 4d2d13</text>" in con_la_secuencia
    assert con_la_secuencia.count(b"4d2d13") == 1
