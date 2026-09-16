"""Un árbol HTML mínimo para comprobar en las pruebas lo que sirve la pantalla de trabajo.

Sin dependencias: ``html.parser`` de la biblioteca estándar. Basta para buscar elementos por
sus atributos, leer su texto y calcular el nombre accesible de un control como lo haría un
lector de pantalla en los casos que usan las plantillas (E-17, E-18).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from html.parser import HTMLParser

__all__ = ["Nodo", "analizar", "nombre_accesible", "por_id"]


class Nodo:
    """Un elemento del documento, con sus atributos y su contenido."""

    def __init__(self, etiqueta: str, atributos: dict[str, str | None], padre: Nodo | None) -> None:
        self.etiqueta = etiqueta
        self.atributos = atributos
        self.padre = padre
        self.hijos: list[Nodo | str] = []

    def get(self, atributo: str) -> str | None:
        return self.atributos.get(atributo)

    def texto(self) -> str:
        partes: list[str] = []
        for hijo in self.hijos:
            partes.append(hijo if isinstance(hijo, str) else hijo.texto())
        return re.sub(r"\s+", " ", " ".join(partes)).strip()

    def elementos(self) -> Iterator[Nodo]:
        for hijo in self.hijos:
            if isinstance(hijo, Nodo):
                yield hijo
                yield from hijo.elementos()

    def buscar(self, predicado: Callable[[Nodo], bool]) -> list[Nodo]:
        return [nodo for nodo in self.elementos() if predicado(nodo)]

    def ancestros(self) -> Iterator[Nodo]:
        nodo = self.padre
        while nodo is not None:
            yield nodo
            nodo = nodo.padre


_VACIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}  # fmt: skip


class _Constructor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.raiz = Nodo("#documento", {}, None)
        self.actual = self.raiz

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        nodo = Nodo(tag, dict(attrs), self.actual)
        self.actual.hijos.append(nodo)
        if tag not in _VACIOS:
            self.actual = nodo

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.actual.hijos.append(Nodo(tag, dict(attrs), self.actual))

    def handle_endtag(self, tag: str) -> None:
        nodo: Nodo | None = self.actual
        while nodo is not None and nodo.etiqueta != tag:
            nodo = nodo.padre
        if nodo is not None and nodo.padre is not None:
            self.actual = nodo.padre

    def handle_data(self, data: str) -> None:
        self.actual.hijos.append(data)


def analizar(html: str) -> Nodo:
    constructor = _Constructor()
    constructor.feed(html)
    constructor.close()
    return constructor.raiz


def por_id(raiz: Nodo, identificador: str) -> Nodo:
    (nodo,) = raiz.buscar(lambda n: n.get("id") == identificador)
    return nodo


def nombre_accesible(raiz: Nodo, nodo: Nodo) -> str:
    """El nombre de un elemento: aria-labelledby, aria-label, su etiqueta o su texto."""
    if nodo.get("aria-labelledby"):
        return " ".join(por_id(raiz, i).texto() for i in str(nodo.get("aria-labelledby")).split())
    if nodo.get("aria-label"):
        return str(nodo.get("aria-label"))
    if nodo.get("id"):
        etiquetas = raiz.buscar(lambda n: n.etiqueta == "label" and n.get("for") == nodo.get("id"))
        if etiquetas:
            return etiquetas[0].texto()
    etiqueta_padre = next((a for a in nodo.ancestros() if a.etiqueta == "label"), None)
    if etiqueta_padre is not None:
        return etiqueta_padre.texto()
    return nodo.texto() if nodo.etiqueta in {"button", "a", "summary"} else ""
