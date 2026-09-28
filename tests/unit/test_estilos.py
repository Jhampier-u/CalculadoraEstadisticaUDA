"""Hoja de estilos de la pantalla de trabajo: contraste, foco y anchura (E-17, RNF-ACC-02).

Los colores se declaran una sola vez, como variables de ``:root``, y el resto de la hoja solo
las usa. Desde el rediseño cada variable lleva sus dos temas, ``light-dark(claro, oscuro)``, y el
tema lo decide ``color-scheme``: el del sistema, o el que se elige con el botón de tema. Así el
contraste se comprueba, en los dos temas, sobre los pares que de verdad se combinan:

- texto normal, al menos 4.5:1 sobre cada fondo en que aparece;
- elementos de interfaz y el indicador de foco, al menos 3:1 (WCAG 2.2, criterio 1.4.11).

Además, el foco siempre se ve (2.4.7) y no queda tapado por la cabecera fija (2.4.11), se
respeta la preferencia de movimiento reducido y nada fuerza una anchura mayor de 360 px
(RF-IUS-06, RNF-USA-02).

La fórmula del contraste es la de WCAG 2.2, con la luminancia relativa de sRGB.

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

HOJA = Path(__file__).resolve().parents[2] / "app" / "static" / "css" / "estilos.css"

PARES_DE_TEXTO = [
    ("--color-tinta", "--color-fondo"),
    ("--color-tinta", "--color-superficie"),
    ("--color-tinta", "--color-superficie-alterna"),
    ("--color-tinta", "--color-seleccion"),
    ("--color-tinta-suave", "--color-fondo"),
    ("--color-tinta-suave", "--color-superficie"),
    ("--color-tinta-suave", "--color-superficie-alterna"),
    ("--color-acento", "--color-fondo"),
    ("--color-acento", "--color-superficie"),
    ("--color-sobre-acento", "--color-acento"),
    ("--color-sobre-acento", "--color-acento-hundido"),
    ("--color-tinta", "--color-aviso-fondo"),
    ("--color-aviso", "--color-superficie"),
    ("--color-aviso", "--color-fondo"),
    ("--color-aviso", "--color-aviso-fondo"),
    ("--color-sobre-acento", "--color-aviso"),
    ("--color-aviso", "--color-superficie-alterna"),
    ("--color-acento-hundido", "--color-superficie"),
    ("--color-acento", "--color-seleccion"),
    ("--color-tinta-suave", "--color-seleccion"),
    ("--color-tinta", "--color-calido-fondo"),
    ("--color-calido-tinta", "--color-calido-fondo"),
    ("--color-calido-tinta", "--color-superficie"),
    ("--color-sobre-calido", "--color-calido"),
    ("--color-tinta-suave", "--color-calido-fondo"),
    ("--color-calido-tinta", "--color-fondo"),
    ("--color-tinta-suave", "--color-aviso-fondo"),
]
"""Texto sobre fondo, tal como se combinan en la hoja: 4.5:1 como mínimo.

Desde el E-18, el aviso de la rejilla: celdas incompatibles, errores y acciones destructivas.
Desde el E-19, los avisos de los intervalos manuales y las consultas de lo no disponible.
Desde el rediseño, lo didáctico en ámbar (reglas de cálculo, explicaciones y paso actual), y los
textos y enlaces sobre lo elegido.
Desde WP-B, el indicador de progreso de eliminar algo guardado, en el recuadro de aviso de su
confirmación (RF-IUS-05).
"""

PARES_DE_INTERFAZ = [
    ("--color-borde-control", "--color-superficie"),
    ("--color-borde-control", "--color-superficie-alterna"),
    ("--color-borde-control", "--color-fondo"),
    ("--color-acento", "--color-seleccion"),
    ("--color-foco", "--color-fondo"),
    ("--color-foco", "--color-superficie"),
    ("--color-foco", "--color-superficie-alterna"),
    ("--color-aviso", "--color-superficie-alterna"),
    ("--color-foco", "--color-seleccion"),
    ("--color-foco", "--color-aviso-fondo"),
    ("--color-foco", "--color-calido-fondo"),
]
"""Bordes de controles, selección e indicador de foco: 3:1 como mínimo."""

TEMAS = ("claro", "oscuro")
"""Los dos temas: el primer color de ``light-dark()`` es el del claro y el segundo, el del oscuro."""

FUENTES = HOJA.parents[1] / "fuentes"


def _hoja() -> str:
    return re.sub(r"/\*.*?\*/", "", HOJA.read_text(encoding="utf-8"), flags=re.DOTALL)


def _raiz() -> str:
    bloques: list[str] = re.findall(r":root\s*\{([^}]*)\}", _hoja())
    (bloque,) = bloques
    return bloque


def _declaraciones() -> dict[str, str]:
    return {
        nombre: valor.strip() for nombre, valor in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", _raiz())
    }


def _variables(tema: str) -> dict[str, str]:
    """Los colores de un tema, de las variables declaradas como ``light-dark(claro, oscuro)``."""
    colores = {}
    for nombre, valor in _declaraciones().items():
        par = re.fullmatch(r"light-dark\(\s*(#[0-9a-fA-F]{6})\s*,\s*(#[0-9a-fA-F]{6})\s*\)", valor)
        if par:
            colores[nombre] = par.group(TEMAS.index(tema) + 1)
    return colores


def _luminancia(color: str) -> float:
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", color), color
    canales = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lineales = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def _contraste(primero: str, segundo: str) -> float:
    claro, oscuro = sorted((_luminancia(primero), _luminancia(segundo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def test_los_colores_se_declaran_una_sola_vez_como_variables() -> None:
    """Fuera de ``:root`` ningún color literal: los pares que se comprueban son los que se usan."""
    colores = {nombre for nombre in _declaraciones() if nombre.startswith("--color-")}
    assert colores == set(_variables("claro")) == set(_variables("oscuro")), (
        "cada color, con sus dos temas: light-dark(#claro, #oscuro)"
    )
    assert {nombre for par in PARES_DE_TEXTO + PARES_DE_INTERFAZ for nombre in par} <= colores
    resto = _hoja().replace(_raiz(), "")
    literales = re.findall(
        r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|light-dark)\(", resto
    )
    assert literales == []


@pytest.mark.parametrize("tema", TEMAS)
@pytest.mark.parametrize(("texto", "fondo"), PARES_DE_TEXTO)
def test_el_texto_alcanza_4_5_a_1_sobre_su_fondo(tema: str, texto: str, fondo: str) -> None:
    variables = _variables(tema)
    assert _contraste(variables[texto], variables[fondo]) >= 4.5, (tema, texto, fondo)


@pytest.mark.parametrize("tema", TEMAS)
@pytest.mark.parametrize(("elemento", "fondo"), PARES_DE_INTERFAZ)
def test_controles_seleccion_y_foco_alcanzan_3_a_1(tema: str, elemento: str, fondo: str) -> None:
    variables = _variables(tema)
    assert _contraste(variables[elemento], variables[fondo]) >= 3, (tema, elemento, fondo)


def test_el_tema_sigue_al_sistema_salvo_que_se_elija_con_el_boton() -> None:
    """Sin elección, ``color-scheme: light dark`` deja que decida el sistema; el botón de tema pone
    ``data-tema`` en ``<html>`` y fija uno de los dos."""
    hoja = _hoja()
    assert re.search(r"(?<![\w-])color-scheme\s*:\s*light dark\s*;", _raiz())
    (claro,) = re.findall(r':root\[data-tema="claro"\]\s*\{([^}]*)\}', hoja)
    assert re.search(r"(?<![\w-])color-scheme\s*:\s*light\s*;", claro)
    (oscuro,) = re.findall(r':root\[data-tema="oscuro"\]\s*\{([^}]*)\}', hoja)
    assert re.search(r"(?<![\w-])color-scheme\s*:\s*dark\s*;", oscuro)


def test_la_letra_la_sirve_la_propia_aplicacion_con_la_del_sistema_de_respaldo() -> None:
    """RNF-PRI-05: ningún recurso de terceros. Atkinson Hyperlegible Next para el texto y su versión
    monoespaciada para las cifras, desde ``/static/fuentes``; mientras no llegan, la del sistema."""
    hoja = _hoja()
    caras = re.findall(r"@font-face\s*\{([^}]*)\}", hoja)
    familias = set()
    for cara in caras:
        familia = re.search(r'font-family\s*:\s*"([^"]+)"\s*;', cara)
        assert familia, cara
        familias.add(familia.group(1))
        (origen,) = re.findall(r'url\("?([^")]+)"?\)', cara)
        assert origen.startswith("/static/fuentes/"), origen
        assert (FUENTES / origen.removeprefix("/static/fuentes/")).is_file(), origen
        assert re.search(r"font-display\s*:\s*swap\s*;", cara)
    assert familias == {"Atkinson Hyperlegible Next", "Atkinson Hyperlegible Mono"}
    declaraciones = _declaraciones()
    assert declaraciones["--fuente"].startswith('"Atkinson Hyperlegible Next"')
    assert declaraciones["--fuente"].endswith("sans-serif")
    assert declaraciones["--fuente-cifras"].startswith('"Atkinson Hyperlegible Mono"')
    assert declaraciones["--fuente-cifras"].endswith("monospace")
    for licencia in ("OFL-atkinson-hyperlegible-next.txt", "OFL-atkinson-hyperlegible-mono.txt"):
        assert "SIL Open Font License" in (FUENTES / licencia).read_text(encoding="utf-8")


def test_el_foco_siempre_se_ve() -> None:
    """WCAG 2.4.7: un contorno de al menos 2 px con el color de foco, y nunca se quita."""
    hoja = _hoja()
    reglas = re.findall(r":focus-visible[^{]*\{([^}]*)\}", hoja)
    assert reglas
    assert any(
        re.search(r"outline\s*:\s*(\d+)px\s+solid\s+var\(--color-foco\)", regla)
        and int(re.search(r"outline\s*:\s*(\d+)px", regla).group(1)) >= 2  # type: ignore[union-attr]
        for regla in reglas
    )
    assert not re.search(r"outline\s*:\s*(none|0)\b", hoja)


def test_la_cabecera_fija_no_tapa_el_elemento_enfocado() -> None:
    """WCAG 2.4.11: el desplazamiento deja siempre visible lo enfocado bajo la cabecera."""
    hoja = _hoja()
    assert re.search(r"scroll-padding-top\s*:", hoja)
    assert re.search(r"position\s*:\s*sticky", hoja)


def test_se_respeta_el_movimiento_reducido() -> None:
    assert "@media (prefers-reduced-motion: reduce)" in _hoja()


def test_el_indicador_de_progreso_solo_aparece_si_la_operacion_pasa_de_un_segundo() -> None:
    """RF-IUS-05 (E-20). HTMX marca el indicador con ``htmx-request`` mientras dura la petición:
    se hace visible con un segundo de retraso, así que lo que tarda menos no lo enseña."""
    hoja = _hoja()
    (oculto,) = re.findall(r"(?<![\w.-])\.progreso\s*\{([^}]*)\}", hoja)
    assert re.search(r"visibility\s*:\s*hidden", oculto)
    (visible,) = re.findall(r"\.progreso\.htmx-request\s*\{([^}]*)\}", hoja)
    assert re.search(r"visibility\s*:\s*visible", visible)
    assert re.search(r"transition\s*:\s*visibility\s+0s\s+linear\s+1s\s*;", visible)
    # El movimiento reducido acorta las transiciones, no su retraso, y para la barra animada.
    reducido = hoja[hoja.index("@media (prefers-reduced-motion: reduce)") :]
    assert "transition-delay" not in reducido
    assert re.search(r"\.progreso__barra[^{]*\{[^}]*animation\s*:\s*none", reducido)


def test_guardar_datos_solo_se_ofrece_con_un_conjunto_en_la_rejilla() -> None:
    """RF-SES-05 (WP-B), con la corrección por construcción: sin conjunto en la rejilla no hay nada que
    guardar, así que «Guardar datos» no se ve. Aparece en cuanto la rejilla tiene su conjunto, sin
    recargar: la versión que la rejilla vuelve a pintar con cada cambio lo dice (``data-conjunto``)."""
    reglas = re.findall(
        r'\.zona--datos:has\(#rejilla-estado\[data-conjunto=""\]\)\s+\.datos__guardar\s*\{([^}]*)\}',
        _hoja(),
    )
    assert any(re.search(r"(?<![\w-])display\s*:\s*none\s*;", regla) for regla in reglas)


def test_el_indicador_de_la_exportacion_flota_a_la_vista_con_las_reglas_del_progreso() -> None:
    """RF-IUS-05. Se exporta desde la zona G, desde cada tarjeta y desde cada gráfico, así que su
    indicador flota abajo, sobre lo demás y con la sombra de lo que flota. No cambia cuándo se ve:
    no toca la visibilidad ni su transición, que son las de ``.progreso`` (solo pasado un segundo)."""
    (flotante,) = re.findall(r"(?m)^\.progreso--flotante\s*\{([^}]*)\}", _hoja())
    assert re.search(r"(?<![\w-])position\s*:\s*fixed\s*;", flotante)
    assert re.search(r"(?<![\w-])bottom\s*:", flotante)
    assert re.search(r"z-index\s*:\s*var\(--capa-[\w-]+\)\s*;", flotante)
    assert re.search(r"background\s*:\s*var\(--color-superficie\)\s*;", flotante)
    assert re.search(r"box-shadow\s*:\s*var\(--sombra-flotante\)\s*;", flotante)
    assert not re.search(r"visibility|transition", flotante)


def test_el_asa_del_orden_se_arrastra_con_el_dedo_y_el_hueco_se_ve_sin_color() -> None:
    """RF-TIP-05. Arrastrar el asa con el dedo no desplaza la página (``touch-action: none``), y el
    puntero enseña que se agarra y, mientras se arrastra, que está agarrada. La categoría arrastrada
    marca el hueco donde caerá con un contorno discontinuo del acento, que la distingue también sin
    color (RNF-ACC-03), y no ocupa más sitio que las demás."""
    hoja = _hoja()
    (asa,) = re.findall(r"(?m)^\.orden__asa\s*\{([^}]*)\}", hoja)
    assert re.search(r"touch-action\s*:\s*none\s*;", asa)
    assert re.search(r"cursor\s*:\s*grab\s*;", asa)
    assert re.search(r"\.orden__lista--arrastrando[^{]*\{[^}]*cursor\s*:\s*grabbing\s*;", hoja)
    (hueco,) = re.findall(r"(?<![\w-])\.orden__elemento--arrastrado\s*\{([^}]*)\}", hoja)
    assert re.search(r"outline\s*:\s*2px\s+dashed\s+var\(--color-acento\)\s*;", hueco)
    assert re.search(r"background\s*:\s*var\(--color-seleccion\)\s*;", hueco)
    assert not re.search(r"(?<![\w-])(border|padding|margin)[\w-]*\s*:", hueco)


def test_un_grafico_no_ensancha_su_tarjeta() -> None:
    """E-21: Plotly fija en píxeles el ancho de lo que dibuja. En una pista automática de la
    rejilla ese ancho mandaría sobre el de la tarjeta, y al estrechar la pantalla la figura no
    encogería y la página se desplazaría en horizontal (visto a 360 px). La pista no pasa del
    ancho de la sección, y el lienzo recorta lo que sobre mientras Plotly se redimensiona."""
    hoja = _hoja()
    (grafico,) = re.findall(r"(?<![\w-])\.grafico\s*\{([^}]*)\}", hoja)
    assert re.search(r"grid-template-columns\s*:\s*minmax\(\s*0\s*,\s*1fr\s*\)", grafico)
    (lienzo,) = re.findall(r"(?<![\w-])\.grafico__lienzo\s*\{([^}]*)\}", hoja)
    assert re.search(r"(?<![\w-])min-width\s*:\s*0\s*;", lienzo)
    assert re.search(r"(?<![\w-])overflow\s*:\s*hidden\s*;", lienzo)


def test_una_formula_larga_no_ensancha_el_panel_de_explicacion() -> None:
    """E-22: una fórmula en notación matemática no se parte en varias líneas, así que en una pista
    automática de la rejilla mandaría su ancho sobre el del panel y el texto se saldría (visto a
    360 px). La pista no pasa del ancho del panel, y la fórmula se desplaza dentro de su marco."""
    hoja = _hoja()
    (lista,) = re.findall(r"(?<![\w-])\.explicacion__lista\s*\{([^}]*)\}", hoja)
    assert re.search(r"grid-template-columns\s*:\s*minmax\(\s*0\s*,\s*1fr\s*\)", lista)
    (formula,) = re.findall(r"(?<![\w-])\.explicacion__formula\s*\{([^}]*)\}", hoja)
    assert re.search(r"(?<![\w-])min-width\s*:\s*0\s*;", formula)
    assert re.search(r"overflow-x\s*:\s*auto\s*;", formula)


def test_nada_fuerza_una_anchura_mayor_de_360_px() -> None:
    """RF-IUS-06 y RNF-USA-02: ni anchuras ni anchuras mínimas fijas por encima de 360 px.

    Las condiciones de las consultas de medios (``@media (min-width: 64rem)``) no cuentan: no
    fijan ninguna anchura, eligen la disposición.
    """
    declaraciones = re.sub(r"@media[^{]*\{", "{", _hoja())
    for propiedad, valor, unidad in re.findall(
        r"(?<![\w-])(width|min-width|flex-basis)\s*:\s*([\d.]+)(px|rem|em)\b", declaraciones
    ):
        pixeles = float(valor) * (16 if unidad in {"rem", "em"} else 1)
        assert pixeles <= 360, (propiedad, valor, unidad)


def test_volver_a_pintar_la_zona_d_no_desplaza_la_pagina() -> None:
    """Visto en el navegador con el formulario del tamaño de muestra (CU-07), y también en
    Descriptivos con muchas medidas: cada cambio vuelve a pintar la zona D, y HTMX inserta el
    contenido nuevo antes de quitar el viejo. Si la parte alta de la ventana caía dentro de la zona,
    el navegador tomaba de ancla un elemento del contenido viejo y «compensaba» la altura insertada:
    la página saltaba unos 1000 px, lejos del campo que se estaba rellenando. La zona D no sirve de
    ancla del desplazamiento."""
    reglas = re.findall(r"(?<![\w-])\.variables\s*\{([^}]*)\}", _hoja())
    assert any(re.search(r"overflow-anchor\s*:\s*none\s*;", regla) for regla in reglas)


def test_el_titulo_de_los_tipos_de_calculo_mide_lo_mismo_que_el_de_los_parametros() -> None:
    """Petición del cliente (bitácora del 23-sep-2026): «Módulo → Tipos de cálculo, con el mismo
    tamaño de letra de Variables o Parámetros». La zona C lo escribe en la leyenda de su grupo de
    opciones, que hasta ahora usaba el tamaño pequeño, y la zona D en su título de zona."""

    def tamano(selector: str) -> str:
        reglas = re.findall(rf"(?<![\w-]){re.escape(selector)}\s*\{{([^}}]*)\}}", _hoja())
        tamanos = [
            m.group(1)
            for regla in reglas
            if (m := re.search(r"font-size\s*:\s*([^;]+);", regla)) is not None
        ]
        assert tamanos, selector
        return tamanos[-1].strip()

    assert tamano(".zona--modulos .grupo__leyenda") == tamano(".zona__titulo")
