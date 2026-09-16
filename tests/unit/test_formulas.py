"""Fórmulas en notación matemática: el LaTeX del núcleo, como MathML (E-22, RF-EXP-02).

El núcleo escribe cada fórmula en LaTeX (Anexo A), y el panel de explicación la presenta en
notación matemática. La conversión la hace el servidor con latex2mathml, y el navegador dibuja
el MathML sin JavaScript. Aquí se comprueba que:

- toda fórmula que puede dar el núcleo, en todos los escenarios del registro de explicabilidad,
  se convierte;
- lo que sale es MathML y nada más: latex2mathml deja pasar etiquetas en ``\\text{…}`` y convierte
  ``\\href`` y ``\\style`` en atributos, así que lo que no está en la lista de elementos y
  atributos permitidos no se presenta, se muestra el LaTeX como texto;
- la misma fórmula da siempre el mismo marcado.

Escritas antes que la implementación.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from test_explicabilidad import ESCENARIOS

from app.services.formulas import MATHML_ATTRIBUTES, MATHML_ELEMENTS, formula_mathml

FORMULAS = sorted({fabrica().explanation.formula_latex for fabricas in ESCENARIOS.values() for fabrica in fabricas})  # fmt: skip


def _arbol(marcado: str) -> ET.Element:
    return ET.fromstring(marcado)


@pytest.mark.parametrize("latex", FORMULAS)
def test_toda_formula_del_nucleo_se_presenta_en_mathml(latex: str) -> None:
    marcado = formula_mathml(latex)
    assert marcado is not None, latex
    raiz = _arbol(marcado)
    assert (raiz.tag, raiz.get("display")) == ("math", "block")
    for nodo in raiz.iter():
        assert nodo.tag in MATHML_ELEMENTS, (latex, nodo.tag)
        assert set(nodo.attrib) <= MATHML_ATTRIBUTES, (latex, nodo.attrib)


def test_hay_formulas_de_todas_las_medidas_del_registro() -> None:
    assert len(FORMULAS) >= 25


def test_el_tercer_cuartil_se_escribe_con_sus_corchetes_de_parte_entera() -> None:
    """La fórmula del tipo 7 del Anexo A.3: h = (n − 1)p + 1 y x₍⌊h⌋₎."""
    (latex,) = [f for f in FORMULAS if f.startswith("h = (n - 1)")]
    marcado = formula_mathml(latex)
    assert marcado is not None
    raiz = _arbol(marcado)
    assert "⌊" in "".join(raiz.itertext())
    assert raiz.find(".//msub") is not None


def test_sale_sin_espacios_de_nombres_ni_prefijos_para_incrustarse_en_html() -> None:
    marcado = formula_mathml(r"\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i")
    assert marcado is not None
    assert marcado.startswith('<math display="block">') and "ns0:" not in marcado
    assert "xmlns" not in marcado


@pytest.mark.parametrize(
    "latex",
    [
        r"\text{<script>alert(1)</script>}",
        r"x \href{javascript:alert(1)}{y}",
        r"\style{color:red}{x}",
        r"\color{red}{x}",
        r"\text{<!--><img src=x onerror=alert(1)>-->}",
        r"\text{<img src=x onerror=alert(1)>}",
    ],
    ids=["script", "href", "style", "color", "comentario", "imagen"],
)
def test_lo_que_no_es_mathml_permitido_no_se_presenta(latex: str) -> None:
    """Defensa en profundidad: el LaTeX sale del núcleo, pero se lee de un análisis guardado."""
    assert formula_mathml(latex) is None


@pytest.mark.parametrize("latex", ["", r"\frac", r"x^", r"\begin{array}{c}"], ids=["vacia", "sin_argumentos", "sin_exponente", "sin_fin"])  # fmt: skip
def test_un_latex_que_la_biblioteca_no_entiende_no_tumba_el_panel(latex: str) -> None:
    """Cada uno falla de una manera distinta en latex2mathml; ninguno debe salir de aquí."""
    assert formula_mathml(latex) is None


def test_un_texto_con_signos_de_html_se_escapa() -> None:
    marcado = formula_mathml(r"\text{a &lt; b}")
    assert marcado is not None
    assert "<script" not in marcado
    assert _arbol(marcado).find(".//mtext") is not None


def test_la_misma_formula_da_el_mismo_marcado() -> None:
    latex = FORMULAS[0]
    assert formula_mathml(latex) == formula_mathml(latex)
