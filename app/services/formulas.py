"""Fórmulas en notación matemática: el LaTeX del núcleo, como MathML (E-22, RF-EXP-02).

El núcleo escribe cada fórmula en LaTeX, la notación del Anexo A. El panel de explicación la
presenta en notación matemática: el servidor la convierte con latex2mathml y el navegador dibuja
el MathML sin JavaScript. Los lectores de pantalla lo leen como una fórmula.

**Solo MathML.** latex2mathml no está pensado para entradas hostiles: deja pasar etiquetas dentro
de ``\\text{…}`` y convierte ``\\href`` y ``\\style`` en atributos. Las fórmulas salen del núcleo,
pero el panel las lee de un análisis guardado, así que lo que se incrusta en la página se vuelve a
escribir desde el árbol ya comprobado, con solo los elementos y atributos de presentación de la
lista. Lo demás no se presenta: el panel muestra el LaTeX como texto.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from functools import lru_cache
from typing import Final

from latex2mathml.converter import convert
from markupsafe import Markup

__all__ = ["MATHML_ATTRIBUTES", "MATHML_ELEMENTS", "formula_mathml"]

_MATHML_NS: Final = "{http://www.w3.org/1998/Math/MathML}"

MATHML_ELEMENTS: Final = frozenset(
    {
        "math",
        "mrow",
        "mi",
        "mn",
        "mo",
        "mtext",
        "mspace",
        "msub",
        "msup",
        "msubsup",
        "munder",
        "mover",
        "munderover",
        "mfrac",
        "msqrt",
        "mroot",
        "mstyle",
        "mpadded",
        "mphantom",
        "menclose",
        "mtable",
        "mtr",
        "mtd",
    }
)
"""Los elementos de presentación de MathML que se incrustan: los de las fórmulas del Anexo A."""

MATHML_ATTRIBUTES: Final = frozenset(
    {
        "display",
        "displaystyle",
        "scriptlevel",
        "stretchy",
        "fence",
        "form",
        "separator",
        "accent",
        "accentunder",
        "largeop",
        "movablelimits",
        "symmetric",
        "lspace",
        "rspace",
        "minsize",
        "maxsize",
        "width",
        "height",
        "depth",
        "linethickness",
        "mathvariant",
        "notation",
        "columnalign",
        "rowalign",
        "columnspacing",
        "rowspacing",
    }
)
"""Atributos de presentación. Ni ``style`` ni ``href``, ni colores ni manejadores de eventos."""


@lru_cache(maxsize=512)
def formula_mathml(latex: str) -> Markup | None:
    """La fórmula en MathML de bloque, o ``None`` si no es MathML de presentación permitido."""
    try:
        written = convert(latex, display="block")
    except Exception:
        return None
    # Comentarios, secciones CDATA e instrucciones: el analizador XML las descarta, pero el de
    # HTML no las lee igual, y dentro de un comentario mal cerrado podría quedar una etiqueta.
    if "<!" in written or "<?" in written:
        return None
    try:
        root = ET.fromstring(written)
    except ET.ParseError:
        return None
    for node in root.iter():
        name = node.tag.removeprefix(_MATHML_NS)
        if name not in MATHML_ELEMENTS or not set(node.attrib) <= MATHML_ATTRIBUTES:
            return None
        node.tag = name
    return Markup(ET.tostring(root, encoding="unicode"))
