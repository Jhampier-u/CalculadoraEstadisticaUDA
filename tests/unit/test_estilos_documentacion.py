"""Contraste de la documentación de la interfaz de programación, ``/api/v1/docs`` (RNF-ACC-02).

La página usa la hoja de Swagger UI 5.32.15 tal como se publica, con su huella comprobada
(``tests/integration/test_endurecimiento.py``), y esa hoja tiene textos por debajo de 4.5:1: el
«(path)» de los parámetros, «Undocumented», los métodos en blanco sobre verde o azul claros, el botón
«Execute», el «required» en rojo translúcido, «Expand all»... Una hoja propia, cargada después,
los corrige sin tocar la de Swagger: ``app/static/css/documentacion-contraste.css``.

Lo que se corrige salió de medir la página en el navegador, con la política de contenidos del proxy,
en todos sus estados: al cargar, con las operaciones abiertas, con «Try it out», con respuestas
ejecutadas (también una sin documentar y un parámetro obligatorio vacío), con las pestañas de esquema,
con la sección «Schemas» desplegada y con el diálogo «Authorize». Cada texto, con su color y el fondo
sobre el que se pinta, compuesto con las capas semitransparentes de sus antepasados. Se corrigen
también los textos de la misma familia que la página puede pintar en otros casos: avisos, extensiones
y campos obsoletos de los esquemas, y el renderizador de modelos de OpenAPI 3.0.

Aquí se comprueba, con la fórmula de WCAG 2.2 (la de ``tests/unit/test_estilos.py``, con la
composición de colores translúcidos que aquella no necesita):

- que la página carga la hoja de correcciones después de la de Swagger;
- que cada regla corregida alcanza 4.5:1 sobre cada fondo en que Swagger la pinta. Los fondos no se
  copian aquí: se componen con las capas de la propia hoja de Swagger, leídas de ella (el tinte de
  cada método de operación, la cabecera de sección, la caja del esquema, el código...). En una placa
  de texto blanco, el fondo es el que declara la regla corregida;
- que cada regla corrige una que existe en la hoja de Swagger y que, con el color de Swagger, no
  llegaba a 4.5:1: ninguna sobra.

No se corrigen, y así se dice: la hoja de utilidades de Tachyons que Swagger lleva dentro y el tema
oscuro, que la página no usa; y las operaciones obsoletas, que Swagger pinta al 60 % de opacidad y
que la interfaz no tiene.

Escritas antes que la implementación.
"""

from __future__ import annotations

import colorsys
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.health import DependencyCheck
from arbol_html import analizar

RAIZ = Path(__file__).resolve().parents[2]
SWAGGER = RAIZ / "app" / "static" / "css" / "swagger-ui-5.32.15.min.css"
CORRECCIONES = RAIZ / "app" / "static" / "css" / "documentacion-contraste.css"

Color = tuple[float, float, float, float]

# ─────────────────────────────── leer las hojas ───────────────────────────────


def _reglas(ruta: Path) -> dict[str, dict[str, str]]:
    """Las declaraciones de cada selector de una hoja, una a una y con la última ganando.

    Los selectores se normalizan: sin espacios de sobra, sin espacios alrededor de «>» y con los
    seudoelementos escritos con dos puntos, como ``::after``.
    """
    hoja = re.sub(r"/\*.*?\*/", "", ruta.read_text(encoding="utf-8"), flags=re.DOTALL)
    reglas: dict[str, dict[str, str]] = {}
    for selectores, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", hoja):
        declaraciones = {}
        for declaracion in cuerpo.split(";"):
            if ":" in declaracion:
                propiedad, valor = declaracion.split(":", 1)
                declaraciones[propiedad.strip()] = valor.strip()
        # Una coma dentro de corchetes o paréntesis, como en [style*="rgb(1, 2, 3)"], no separa.
        for selector in re.split(r",(?![^\[]*\])(?![^(]*\))", selectores):
            reglas.setdefault(_normalizado(selector), {}).update(declaraciones)
    return reglas


def _normalizado(selector: str) -> str:
    selector = re.sub(r"\s*>\s*", ">", " ".join(selector.split()))
    return re.sub(r"(?<!:):(before|after|placeholder)\b", r"::\1", selector)


NOMBRES: Final = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "green": "#008000", "grey": "#808080", "gray": "#808080"}  # fmt: skip


def _color(valor: str) -> Color:
    """Un color de CSS: nombre, #rgb, #rrggbb, rgb(a) o hsl(a); con su opacidad."""
    valor = valor.replace("!important", "").strip().lower()
    valor = NOMBRES.get(valor, valor)
    if m := re.fullmatch(r"#([0-9a-f]{3})", valor):
        return (*(int(c * 2, 16) for c in m[1]), 1.0)  # type: ignore[return-value]
    if m := re.fullmatch(r"#([0-9a-f]{6})", valor):
        return (int(m[1][0:2], 16), int(m[1][2:4], 16), int(m[1][4:6], 16), 1.0)
    if m := re.fullmatch(r"(rgba?|hsla?)\(([^)]*)\)", valor):
        partes = [p for p in re.split(r"[\s,/]+", m[2]) if p]
        alfa = float(partes[3]) if len(partes) > 3 else 1.0
        if m[1].startswith("rgb"):
            return (float(partes[0]), float(partes[1]), float(partes[2]), alfa)
        tono, saturacion, luz = float(partes[0]) / 360, float(partes[1].rstrip("%")) / 100, float(partes[2].rstrip("%")) / 100  # fmt: skip
        r, g, b = colorsys.hls_to_rgb(tono, luz, saturacion)
        return (r * 255, g * 255, b * 255, alfa)
    raise AssertionError(f"color que la prueba no sabe leer: {valor}")


def _fondo_de(declaraciones: dict[str, str]) -> Color:
    """El color de fondo de una regla, de ``background-color`` o del primer término de ``background``."""
    valor = declaraciones.get("background-color") or declaraciones["background"]
    return _color(re.split(r"\s+(?![^(]*\))", valor)[0])


# ─────────────────────────────── la fórmula de WCAG 2.2 ───────────────────────────────


def _sobre(arriba: Color, debajo: Color) -> Color:
    alfa = arriba[3]
    return (*(arriba[i] * alfa + debajo[i] * (1 - alfa) for i in range(3)), 1.0)  # type: ignore[return-value]


def _luminancia(color: Color) -> float:
    canales = [c / 255 for c in color[:3]]
    lineales = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def _contraste(texto: Color, fondo: Color) -> float:
    """El contraste de un texto, quizá translúcido, sobre un fondo opaco."""
    claro, oscuro = sorted((_luminancia(_sobre(texto, fondo)), _luminancia(fondo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def test_la_formula_da_los_contrastes_conocidos() -> None:
    """Los valores de referencia de WCAG y dos de la hoja de Swagger medidos en el navegador."""
    assert _contraste(_color("#000"), _color("#fff")) == pytest.approx(21)
    assert _contraste(_color("#777"), _color("#fff")) == pytest.approx(4.48, abs=0.01)
    assert _contraste(_color("grey"), _color("#fff")) == pytest.approx(3.95, abs=0.01)
    # «required» en rojo al 60 % sobre la cabecera de una operación POST: 2.85 en el navegador.
    cabecera = _sobre(_color("hsla(0,0%,100%,.8)"), _sobre(_color("rgba(73,204,144,.1)"), BLANCO))
    assert _contraste(_color("rgba(255,0,0,.6)"), cabecera) == pytest.approx(2.85, abs=0.01)


# ─────────────────────────────── los fondos de Swagger ───────────────────────────────

BLANCO: Final[Color] = (255.0, 255.0, 255.0, 1.0)
BOTON_DEL_NAVEGADOR: Final = "#e9e9ed"
"""El fondo que da el navegador a un botón que la hoja no pinta: #f0f0f0 en Chromium, medido en la
página, y #e9e9ed en Firefox. Se toma el más oscuro. Es el de «Expand all» en la sección «Schemas»."""

METODOS: Final = ("get", "post", "put", "delete", "patch", "head", "options", "query")
CABECERA: Final = ".swagger-ui .opblock .opblock-section-header"
CAJA: Final = ".swagger-ui .model-box"
ESQUEMA: Final = ".swagger-ui .json-schema-2020-12"
CODIGO: Final = ".swagger-ui .renderedMarkdown code"
RESALTADO: Final = ".swagger-ui .opblock-body pre.microlight"
DESHABILITADO: Final = ".swagger-ui input[disabled]"
NO_VALIDO: Final = ".swagger-ui input[type=text].invalid"


def _operaciones() -> list[list[str]]:
    return [[f".swagger-ui .opblock.opblock-{metodo}"] for metodo in METODOS]


CONTEXTOS: Final[dict[str, list[list[str]]]] = {
    "página": [[]],
    "operación": _operaciones(),
    "cabecera": [[*capas, CABECERA] for capas in _operaciones()],
    # En una operación, la caja del esquema; en «Schemas», el artículo y un nivel más, con margen.
    "esquema": [[*capas, CAJA] for capas in _operaciones()] + [[ESQUEMA, ESQUEMA]],
    "botón del navegador": [[ESQUEMA, BOTON_DEL_NAVEGADOR]],
    "código": [[*capas, CODIGO] for capas in _operaciones()]
    + [[*capas, CAJA, CODIGO] for capas in _operaciones()]
    + [[ESQUEMA, ESQUEMA, CODIGO]],
    "código resaltado": [[RESALTADO]],
    "control": [[], [DESHABILITADO], [NO_VALIDO]],
    "control deshabilitado": [[DESHABILITADO]],
}
"""Dónde pinta Swagger un texto: cada fondo, como las capas que lo componen, desde el blanco."""


def _fondos(contexto: str) -> list[Color]:
    swagger = _reglas(SWAGGER)
    fondos = []
    for capas in CONTEXTOS[contexto]:
        fondo = BLANCO
        for capa in capas:
            color = _color(capa) if capa.startswith("#") else _fondo_de(swagger[capa])
            fondo = _sobre(color, fondo)
        fondos.append(fondo)
    return fondos


def test_los_fondos_se_leen_de_la_hoja_de_swagger() -> None:
    """Si Swagger cambiara una capa, los contextos lo seguirían. Los de la auditoría en el navegador:
    una operación POST, #edfaf4; con la caja del esquema, #d5e1dc; la cabecera, #fbfefd."""
    hexas = {contexto: {_hexa(f) for f in _fondos(contexto)} for contexto in CONTEXTOS}
    assert {"#edfaf4", "#eff7ff", "#feecec"} <= hexas["operación"]
    assert "#d5e1dc" in hexas["esquema"]
    assert "#fbfefd" in hexas["cabecera"]
    assert hexas["código resaltado"] == {"#333333"}
    assert hexas["control deshabilitado"] == {"#fafafa"}


def _hexa(color: Color) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in color[:3])


# ─────────────────────────────── las correcciones ───────────────────────────────

PLACA: Final = "placa"
"""Una placa de texto blanco: el fondo es el que declara la regla corregida."""

CORREGIDAS: Final[dict[str, tuple[str, ...]]] = {
    # Grises: «(path)», «pattern», «Undocumented», descripciones y extensiones de los esquemas.
    ".swagger-ui .parameter__in": ("operación", "página"),
    ".swagger-ui .parameter__extension": ("operación", "página"),
    ".swagger-ui .response__extension": ("operación", "página"),
    ".swagger-ui .response-col_status .response-undocumented": ("operación",),
    ".swagger-ui .response-col_links .response-undocumented": ("operación",),
    ".swagger-ui table.headers .header-example": ("operación",),
    ".swagger-ui .fallback": ("operación", "página"),
    ".swagger-ui .json-schema-2020-12-expand-deep-button": ("esquema", "botón del navegador"),
    ".swagger-ui .json-schema-2020-12__attribute--muted": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword--description": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__name--secondary": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__value": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__value--secondary": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__name--extension": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__value--extension": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__name--secondary": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__value": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__value--secondary": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__name--extension": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__value--extension": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer-extension-keyword .json-schema-2020-12-json-viewer__name": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer-extension-keyword .json-schema-2020-12-json-viewer__value": ("esquema",),
    ".swagger-ui .model .property": ("esquema",),
    ".swagger-ui .model .property.primitive": ("esquema",),
    ".swagger-ui table.model tr.extension": ("esquema",),
    ".swagger-ui .model .deprecated span": ("esquema",),
    ".swagger-ui .model .deprecated td": ("esquema",),
    # Los tipos de los esquemas y el mensaje de «Accept»: justos con GET, POST, PATCH y DELETE, que
    # son los métodos de la interfaz; por debajo con HEAD, OPTIONS o QUERY.
    ".swagger-ui .json-schema-2020-12__attribute--primary": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword--patternProperties .json-schema-2020-12__title:first-of-type::before": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword--patternProperties .json-schema-2020-12__title:first-of-type::after": ("esquema",),
    ".swagger-ui .prop-type": ("esquema",),
    ".swagger-ui .response-control-media-type__accept-message": ("operación",),
    # Rojos: lo obligatorio, lo obsoleto y los avisos.
    ".swagger-ui .parameter__name.required span": ("operación", "cabecera"),
    ".swagger-ui .parameter__name.required::after": ("operación", "cabecera"),
    ".swagger-ui .parameter__deprecated": ("operación",),
    ".swagger-ui .json-schema-2020-12-property--required>.json-schema-2020-12:first-of-type>.json-schema-2020-12-head .json-schema-2020-12__title::after": ("esquema",),
    ".swagger-ui .json-schema-2020-12-keyword__value--warning": ("esquema",),
    ".swagger-ui .json-schema-2020-12__attribute--warning": ("esquema",),
    ".swagger-ui .json-schema-2020-12-json-viewer__value--warning": ("esquema",),
    ".swagger-ui table.model tr.property-row .star": ("esquema",),
    ".swagger-ui .model-deprecated-warning": ("esquema", "operación"),
    # Enlaces y botones con el texto de color.
    ".swagger-ui .info a": ("página",),
    ".swagger-ui .info a:hover": ("página",),
    ".swagger-ui .scopes h2 a": ("página",),
    ".swagger-ui .btn.authorize": ("página",),
    ".swagger-ui .btn.authorize svg": ("página",),
    ".swagger-ui .btn.cancel": ("cabecera", "página"),
    # Placas de texto blanco: los métodos, «Execute», las versiones, «Download» y las restricciones.
    ".swagger-ui .opblock.opblock-get .opblock-summary-method": (PLACA,),
    ".swagger-ui .opblock.opblock-post .opblock-summary-method": (PLACA,),
    ".swagger-ui .opblock.opblock-put .opblock-summary-method": (PLACA,),
    ".swagger-ui .opblock.opblock-delete .opblock-summary-method": (PLACA,),
    ".swagger-ui .opblock.opblock-patch .opblock-summary-method": (PLACA,),
    ".swagger-ui .btn.execute": (PLACA,),
    ".swagger-ui .info .title small": (PLACA,),
    ".swagger-ui .info .title small.version-stamp": (PLACA,),
    ".swagger-ui .download-contents": (PLACA,),
    ".swagger-ui .json-schema-2020-12__constraint--string": (PLACA,),
    # Controles: lo que se lee en ellos antes de «Try it out» y sus marcadores de posición.
    ".swagger-ui input[disabled]": ("control deshabilitado",),
    ".swagger-ui select[disabled]": ("control deshabilitado",),
    ".swagger-ui input::placeholder": ("control",),
    ".swagger-ui textarea::placeholder": ("control",),
    ".swagger-ui .parameter__empty_value_toggle.disabled": ("operación",),
    # Código: el de las descripciones y los números del JSON resaltado, que llevan su color en línea.
    ".swagger-ui .markdown code": ("código",),
    ".swagger-ui .renderedMarkdown code": ("código",),
    '.swagger-ui .microlight span[style*="rgb(211, 99, 99)"]': ("código resaltado",),
    '.swagger-ui .microlight span[style*="rgb(136, 136, 136)"]': ("código resaltado",),
}  # fmt: skip
"""Cada regla de la hoja de correcciones y dónde pinta Swagger su texto."""

TEXTO_DE_LAS_PLACAS: Final = {
    ".swagger-ui .opblock.opblock-get .opblock-summary-method": ".swagger-ui .opblock .opblock-summary-method",
    ".swagger-ui .opblock.opblock-post .opblock-summary-method": ".swagger-ui .opblock .opblock-summary-method",
    ".swagger-ui .opblock.opblock-put .opblock-summary-method": ".swagger-ui .opblock .opblock-summary-method",
    ".swagger-ui .opblock.opblock-delete .opblock-summary-method": ".swagger-ui .opblock .opblock-summary-method",
    ".swagger-ui .opblock.opblock-patch .opblock-summary-method": ".swagger-ui .opblock .opblock-summary-method",
    ".swagger-ui .btn.execute": ".swagger-ui .btn.execute",
    ".swagger-ui .info .title small": ".swagger-ui .info .title small pre",
    ".swagger-ui .info .title small.version-stamp": ".swagger-ui .info .title small pre",
    ".swagger-ui .download-contents": ".swagger-ui .download-contents",
    ".swagger-ui .json-schema-2020-12__constraint--string": ".swagger-ui .json-schema-2020-12__constraint--string",
}  # fmt: skip
"""De qué regla de Swagger sale el color del texto de cada placa, que la corrección no cambia."""

NUEVAS: Final = {
    ".swagger-ui input::placeholder": "el color del marcador lo da el navegador, no la hoja",
    ".swagger-ui textarea::placeholder": "el color del marcador lo da el navegador, no la hoja",
    '.swagger-ui .microlight span[style*="rgb(211, 99, 99)"]': "el resaltado escribe el color en línea",
    '.swagger-ui .microlight span[style*="rgb(136, 136, 136)"]': "el resaltado escribe el color en línea",
}
"""Reglas que no sustituyen una de la hoja de Swagger, con el motivo."""

SIN_FALLO_PROPIO: Final = {
    ".swagger-ui .info a:hover": "Swagger ya lo pinta de #1f69c0, que es ahora el color del enlace; se oscurece para que el enlace siga cambiando al pasar el ratón",
}
"""Reglas corregidas cuyo color de Swagger, por sí solo, sí alcanzaba 4.5:1 en la hoja, con el motivo."""

BASE: Final = ".swagger-ui"
"""La regla con el color de texto que hereda lo que no declara uno propio."""

ATENUADAS: Final = {
    ".swagger-ui select[disabled]": "Chromium pinta un desplegable deshabilitado a 0.7 de opacidad",
    ".swagger-ui .parameter__empty_value_toggle.disabled": "Swagger lo pinta a 0.7 de opacidad",
}
"""Lo que se pinta atenuado: la corrección, además del color, le devuelve la opacidad entera."""


def _corregidas() -> dict[str, dict[str, str]]:
    return _reglas(CORRECCIONES)


def _texto(selector: str, propias: dict[str, str]) -> Color:
    if selector in TEXTO_DE_LAS_PLACAS:
        swagger = _reglas(SWAGGER)[TEXTO_DE_LAS_PLACAS[selector]]
        return _color(propias.get("color", swagger["color"]))
    return _color(propias["color"])


def test_la_documentacion_carga_las_correcciones_despues_de_la_hoja_de_swagger() -> None:
    """En la cascada gana la última a igual especificidad: las correcciones van detrás."""
    ajustes = {
        "CE_ENTORNO": "pruebas", "CE_HOST": "127.0.0.1", "CE_PUERTO": 8000,
        "CE_URL_BASE": "http://localhost:8000", "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
        "CE_MONGO_BD": "ce_uda_pruebas", "CE_MONGO_USUARIO": "", "CE_MONGO_CLAVE": "",
        "CE_MONGO_TIMEOUT_MS": 200, "CE_MAX_MB_ARCHIVO": 10, "CE_MAX_FILAS": 100_000,
        "CE_MAX_COLUMNAS": 50, "CE_HORAS_CADUCIDAD_SESION": 24,
        "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!", "CE_REGISTRO_ACTIVO": False,
        "CE_SMTP_URL": "", "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
        "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
        "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec", "CE_PETICIONES_POR_MINUTO": 100_000,
        "CE_NIVEL_LOG": "WARNING",
    }  # fmt: skip

    async def responde() -> None:
        return None

    app = create_app(
        settings=Settings.model_validate(ajustes),
        checks=[DependencyCheck(name="mongodb", probe=responde)],
        prepare_database=False,
    )
    with TestClient(app, base_url="https://testserver") as cliente:
        pagina = analizar(cliente.get("/api/v1/docs").text)
        hojas = [
            str(n.get("href"))
            for n in pagina.buscar(lambda n: n.etiqueta == "link" and n.get("rel") == "stylesheet")
        ]
        assert hojas == [
            "/static/css/swagger-ui-5.32.15.min.css",
            "/static/css/documentacion-contraste.css",
        ]
        servida = cliente.get(hojas[1])
        assert (servida.status_code, servida.headers["content-type"]) == (
            200,
            "text/css; charset=utf-8",
        )


def test_cada_correccion_tiene_sus_fondos_y_cada_fondo_su_correccion() -> None:
    """Ninguna regla de la hoja se queda sin comprobar, y ninguna de las comprobadas falta."""
    assert set(_corregidas()) == set(CORREGIDAS)


def _casos() -> Iterator[tuple[str, str]]:
    for selector, contextos in CORREGIDAS.items():
        for contexto in contextos:
            yield selector, contexto


@pytest.mark.parametrize(("selector", "contexto"), list(_casos()))
def test_cada_texto_corregido_alcanza_4_5_a_1_sobre_sus_fondos(
    selector: str, contexto: str
) -> None:
    """RNF-ACC-02: 4.5:1 en texto normal. Todos estos textos lo son: ninguno pasa de 16 px."""
    propias = _corregidas()[selector]
    fondos = [_sobre(_fondo_de(propias), BLANCO)] if contexto == PLACA else _fondos(contexto)
    texto = _texto(selector, propias)
    peor = min(_contraste(texto, fondo) for fondo in fondos)
    assert peor >= 4.5, (selector, contexto, round(peor, 2))


@pytest.mark.parametrize("selector", sorted(set(CORREGIDAS) - set(NUEVAS)))
def test_cada_correccion_sustituye_una_regla_de_swagger_que_no_llegaba(selector: str) -> None:
    """Ninguna sobra: la regla existe en la hoja de Swagger y, con su color, no llegaba a 4.5:1
    sobre alguno de sus fondos, salvo las de ``SIN_FALLO_PROPIO``, con su motivo."""
    swagger = _reglas(SWAGGER)
    assert selector in swagger, selector
    if selector in SIN_FALLO_PROPIO:
        return
    originales = swagger[selector]
    peor = 21.0
    for contexto in CORREGIDAS[selector]:
        if contexto == PLACA:
            fondos = [_sobre(_fondo_de(originales), BLANCO)]
            texto = _color(swagger[TEXTO_DE_LAS_PLACAS[selector]]["color"])
        else:
            fondos = _fondos(contexto)
            color = _color(originales.get("color", swagger[BASE]["color"]))
            texto = (*color[:3], color[3] * float(originales.get("opacity", "1")))
        peor = min(peor, *(_contraste(texto, fondo) for fondo in fondos))
    assert peor < 4.5, (selector, round(peor, 2))


def test_las_correcciones_solo_cambian_colores() -> None:
    """La hoja corrige contraste, no la disposición: nada de tamaños, márgenes ni posiciones. La
    opacidad solo se sube a 1, en lo que Swagger o el navegador atenúan."""
    permitidas = {"color", "background", "background-color", "border-color", "opacity"}
    for selector, declaraciones in _corregidas().items():
        assert set(declaraciones) <= permitidas, (selector, declaraciones)
        assert declaraciones.get("opacity", "1") == "1", selector


@pytest.mark.parametrize("selector", sorted(ATENUADAS))
def test_lo_que_se_pinta_atenuado_recupera_la_opacidad_entera(selector: str) -> None:
    """El contraste de su color solo vale si no se atenúa después: 3.4:1 bajaba a 2.2:1."""
    assert _corregidas()[selector].get("opacity") == "1", ATENUADAS[selector]
