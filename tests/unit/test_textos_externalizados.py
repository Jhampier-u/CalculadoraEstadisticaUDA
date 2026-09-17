"""Los textos que ve el usuario no se escriben en el código (RNF-I18N-01).

«Los textos de la interfaz deberán residir en archivos de recursos, no en el código ni en las
plantillas.» Las plantillas y los scripts propios ya lo cumplían
(``tests/integration/test_pantalla.py``). Aquí se vigila lo que la revisión encontró escrito en
Python, para que no vuelva:

- **El núcleo** (``core/``) lee de ``core/es.toml``, con :mod:`core.texts`, las advertencias, los
  motivos de lo que no se calcula, los convenios, las partes con palabras de las sustituciones,
  los mensajes de error y el nombre, la definición y la referencia de cada medida del catálogo.
- **El glosario y el recorrido** se siembran desde ``app/resources/glosario.toml`` y
  ``app/resources/recorrido.toml``; sus módulos de Python solo los leen.

**Qué cuenta como texto.** Un literal de cadena, o un trozo literal de una f-string, con dos
palabras seguidas o con una letra propia del español (vocal con tilde, ü, ñ, ¿ o ¡). No cuentan
las cadenas de documentación, que son para quien lee el código, ni la notación matemática sin
palabras, como una fórmula en LaTeX o «x̄ = 1779 / 24 = 74.125», que no es de ningún idioma. Una
fórmula que escribe palabras con ``\\text{…}``, como la de la mediana, «si n impar», sí cuenta, y
está con los textos.

Además, el recurso del núcleo y su código no pueden separarse: cada texto que el núcleo pide existe,
y cada texto del recurso lo pide alguien.

Las descripciones y los ejemplos de la documentación de la API siguen en ``app/schemas`` y
``app/api``: FastAPI los publica desde el código en el contrato OpenAPI, y quedan fuera.

Escritas antes que la externalización.
"""

from __future__ import annotations

import ast
import re
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import Final

import pytest

RAIZ: Final = Path(__file__).resolve().parents[2]

MODULOS: Final = (
    *sorted(p for p in (RAIZ / "core").glob("*.py")),
    RAIZ / "app" / "resources" / "anexo_d.py",
    RAIZ / "app" / "resources" / "recorrido.py",
)
"""Todo el núcleo, y los dos módulos de recursos que escribían sus textos en Python."""

_PALABRAS: Final = re.compile(r"[^\W\d_]{2,}(?:[\s,:;]|\.\s)+[^\W\d_]{2,}")
"""Dos palabras seguidas, separadas por espacios o por signos de puntuación; un punto solo separa
si le sigue un espacio, para que el nombre de un atributo, como ``Result.key``, no cuente."""

_ESPANOL: Final = re.compile(r"[áéíóúüñÁÉÍÓÚÜÑ¿¡]")

_LATEX: Final = re.compile(r"\\[A-Za-z]+")
_LATEX_TEXTO: Final = re.compile(r"\\text\{([^}]*)\}")
_PALABRA: Final = re.compile(r"[^\W\d_]{2,}")


def _documentacion(arbol: ast.Module) -> set[int]:
    """Las cadenas de documentación: de módulo, de clase, de función y de atributo."""
    return {
        id(sentencia.value)
        for nodo in ast.walk(arbol)
        if isinstance(getattr(nodo, "body", None), list)
        for sentencia in nodo.body  # type: ignore[attr-defined]
        if isinstance(sentencia, ast.Expr)
        and isinstance(sentencia.value, ast.Constant)
        and isinstance(sentencia.value.value, str)
    }


def es_texto(literal: str) -> bool:
    """Si un literal es texto de un idioma, según el criterio de este módulo.

    Una fórmula en LaTeX, que se reconoce por sus órdenes (``\\frac``, ``\\lceil``), es notación
    aunque sus órdenes parezcan palabras; en ella solo cuenta lo que se escribe con ``\\text{…}``,
    como el «si n impar» de la mediana.
    """
    if _LATEX.search(literal):
        return any(_PALABRA.search(escrito) for escrito in _LATEX_TEXTO.findall(literal))
    return bool(_PALABRAS.search(literal) or _ESPANOL.search(literal))


def textos_incrustados(archivo: Path) -> list[tuple[int, str]]:
    """Los literales con texto de un archivo de Python, con su línea."""
    arbol = ast.parse(archivo.read_text(encoding="utf-8"), filename=str(archivo))
    documentacion = _documentacion(arbol)
    return sorted(
        (nodo.lineno, nodo.value)
        for nodo in ast.walk(arbol)
        if isinstance(nodo, ast.Constant)
        and isinstance(nodo.value, str)
        and id(nodo) not in documentacion
        and es_texto(nodo.value)
    )


@pytest.mark.parametrize(
    ("literal", "texto"),
    [
        ("Sobre valores válidos, excluyendo los ausentes.", True),
        (" valores en total]", True),
        ("métrica", True),
        ("¿", True),
        ("x̄ = ", False),
        (" ; ", False),
        ("Q₁ = ", False),
        (r"\bar{x} = \frac{\sum_{i=1}^{n} x_i}{n}", False),
        (r"s = \sqrt{\frac{\sum (x_i - \bar{x})^2}{n - 1}}", False),
        (r"Q(p) = x_{(\lceil np \rceil)} = \min\{\, c_i : H_i \ge p \,\}", False),
        (r"Me = x_{(n+1)/2} \;\text{si } n \text{ impar}", True),
        ("tabla_frecuencias", False),
        ("utf-8", False),
        ("Result.key", False),
        ("Lind, cap. 3.", True),
        ("Primera frase. Segunda", True),
    ],
)
def test_el_criterio_separa_el_texto_de_la_notacion(literal: str, texto: bool) -> None:
    assert es_texto(literal) is texto


def test_el_criterio_ve_los_textos_de_una_f_string_y_no_la_documentacion(tmp_path: Path) -> None:
    """Una prueba que no encuentra nada tiene que poder encontrar algo."""
    ejemplo = tmp_path / "ejemplo.py"
    ejemplo.write_text(
        '"""Documentación del módulo, con palabras."""\n'
        "def f(n: int) -> str:\n"
        '    """Documentación de la función."""\n'
        '    return f"x̄ = {n} ; {n} valores en total"\n',
        encoding="utf-8",
    )
    assert textos_incrustados(ejemplo) == [(4, " valores en total")]


@pytest.mark.parametrize("archivo", MODULOS, ids=[m.relative_to(RAIZ).as_posix() for m in MODULOS])
def test_ningun_modulo_escribe_textos_para_el_usuario(archivo: Path) -> None:
    """RNF-I18N-01: el texto está en su archivo de recursos, no en el código."""
    assert textos_incrustados(archivo) == []


def test_el_nucleo_lee_sus_textos_de_un_recurso_de_su_propio_paquete() -> None:
    """``core/es.toml`` viaja con el paquete del núcleo: se instala con él, sin la aplicación."""
    recurso = files("core").joinpath("es.toml")
    assert recurso.is_file()
    secciones = tomllib.loads(recurso.read_text(encoding="utf-8"))
    assert {"catalogo", "compatibilidad", "explicacion", "modelos"} <= set(secciones)


def _recurso_del_nucleo() -> dict[str, object]:
    return tomllib.loads((RAIZ / "core" / "es.toml").read_text(encoding="utf-8"))


def _llamadas_a_textos() -> list[tuple[str, int, str, str]]:
    """Las llamadas del núcleo a ``_text("sección", "clave", …)`` con las dos cadenas escritas."""
    llamadas = []
    for archivo in sorted((RAIZ / "core").glob("*.py")):
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if (
                isinstance(nodo, ast.Call)
                and isinstance(nodo.func, ast.Name)
                and nodo.func.id == "_text"
                and len(nodo.args) >= 2
                and all(isinstance(a, ast.Constant) for a in nodo.args[:2])
            ):
                seccion, clave = (a.value for a in nodo.args[:2])  # type: ignore[attr-defined]
                llamadas.append((archivo.name, nodo.lineno, seccion, clave))
    return llamadas


def test_cada_texto_que_pide_el_nucleo_esta_en_su_recurso() -> None:
    """Un texto que falta sería un error solo al llegar a esa rama: se comprueba sin ejecutarla."""
    recurso = _recurso_del_nucleo()
    llamadas = _llamadas_a_textos()
    assert len(llamadas) > 200
    faltan = [
        (archivo, linea, seccion, clave)
        for archivo, linea, seccion, clave in llamadas
        if not isinstance(recurso.get(seccion), dict) or clave not in recurso[seccion]  # type: ignore[operator]
    ]
    assert faltan == []


def test_cada_texto_del_recurso_del_nucleo_lo_pide_alguien() -> None:
    """Sin textos huérfanos: cada clave de ``core/es.toml``, a cualquier profundidad, se nombra en
    el código del núcleo, como argumento de ``_text`` o como clave de una tabla que recorre."""
    literales = {
        nodo.value
        for archivo in (RAIZ / "core").glob("*.py")
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8")))
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str)
    }

    def claves(tabla: dict[str, object], ruta: str) -> list[str]:
        encontradas = []
        for clave, valor in tabla.items():
            encontradas.append(f"{ruta}{clave}")
            if isinstance(valor, dict):
                encontradas += claves(valor, f"{ruta}{clave}.")
        return encontradas

    huerfanas = [
        ruta
        for ruta in claves(_recurso_del_nucleo(), "")
        if ruta.rsplit(".", 1)[-1] not in literales
    ]
    assert huerfanas == []


@pytest.mark.parametrize("recurso", ["glosario.toml", "recorrido.toml"])
def test_el_glosario_y_el_recorrido_se_leen_de_sus_recursos(recurso: str) -> None:
    ruta = RAIZ / "app" / "resources" / recurso
    assert ruta.is_file()
    assert tomllib.loads(ruta.read_text(encoding="utf-8"))
