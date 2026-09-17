"""Lectura de un PDF para las pruebas: su texto, sus imágenes y sus fuentes incrustadas.

Sin dependencias: basta con ``zlib`` y expresiones regulares, porque un PDF es una lista de
objetos numerados y sus flujos van comprimidos con ``deflate`` o en claro.

El texto no se lee de los operadores tal cual: en un PDF con una fuente incrustada, cada
carácter se dibuja con el código que le tocó en el subconjunto de esa fuente, no con su punto
de código Unicode. La correspondencia está en el propio documento, en el ``ToUnicode`` de cada
fuente, y es la que se aplica aquí. Así, lo que devuelve :func:`texto` es lo que lee una
persona, y una prueba puede comparar cifra a cifra lo exportado con lo que muestra la pantalla
(RF-OUT-05).

Lo que se usa en las pruebas:

- :func:`texto`, todo el texto del documento, un renglón por cada cadena dibujada;
- :func:`caracteres_sin_glifo`, los caracteres que el documento escribe y sus fuentes no saben
  dibujar, que saldrían como un hueco;
- :func:`imagenes`, el tamaño en píxeles de cada imagen incrustada;
- :func:`imagenes_incrustadas`, además sus filtros, su máscara y sus píxeles;
- :func:`fuentes`, el nombre de las fuentes incrustadas.
"""

from __future__ import annotations

import base64
import re
import zlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass

__all__ = [
    "ImagenIncrustada",
    "caracteres_sin_glifo",
    "fuentes",
    "imagenes",
    "imagenes_incrustadas",
    "texto",
    "textos",
]

_OBJETO = re.compile(rb"(\d+)\s+0\s+obj\b(.*?)\bendobj", re.DOTALL)
_FLUJO = re.compile(rb"stream\r?\n(.*?)(?:\r?\n)?endstream", re.DOTALL)
_INICIO_DE_FLUJO = re.compile(rb">>\s*stream\r?\n")
_REFERENCIA = re.compile(rb"/%s\s+(\d+)\s+0\s+R")
_BFCHAR = re.compile(rb"beginbfchar(.*?)endbfchar", re.DOTALL)
_BFRANGE = re.compile(rb"beginbfrange(.*?)endbfrange", re.DOTALL)
_PAREJA = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_TRIO = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_FUENTE_EN_USO = re.compile(rb"/([A-Za-z0-9#+]+)\s+[\d.]+\s+Tf")
_RECURSO = re.compile(rb"/([A-Za-z0-9#+]+)\s+(\d+)\s+0\s+R")
_BASE = re.compile(rb"/BaseFont\s*/([A-Za-z0-9+\-]+)")
_ENTERO = re.compile(rb"/%s\s+(\d+)\b")

_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
_FILTRO = re.compile(rb"/Filter\s*(\[[^\]]*\]|/\w+)")
_MASCARA = re.compile(rb"/SMask\s+(\d+)\s+0\s+R")


def _ascii85(datos: bytes) -> bytes:
    limpio = b"".join(datos.split()).removeprefix(b"<~").removesuffix(b"~>")
    return base64.a85decode(limpio)


_FILTROS: dict[bytes, Callable[[bytes], bytes]] = {
    b"ASCII85Decode": _ascii85,
    b"FlateDecode": zlib.decompress,
}
"""Los filtros que usa el generador de PDF; cualquier otro deja el flujo sin leer."""


class _Documento:
    """Los objetos del PDF, con sus flujos ya descomprimidos."""

    def __init__(self, pdf: bytes) -> None:
        self.objetos: dict[int, bytes] = {
            int(numero): cuerpo for numero, cuerpo in _OBJETO.findall(pdf)
        }

    def flujo(self, numero: int) -> bytes:
        """El contenido de un flujo, con sus filtros deshechos en el orden en que se aplicaron.

        Los datos se toman por su longitud, ``/Length``, y no buscando dónde acaban: los datos
        comprimidos pueden terminar en un salto de línea, y el generador escribe ``endstream``
        justo detrás de ellos, así que ese último byte se confundía con el final del renglón.
        """
        cuerpo = self.objetos[numero]
        inicio = _INICIO_DE_FLUJO.search(cuerpo)
        if inicio is None:
            return b""
        longitud = self._longitud(cuerpo[: inicio.start()])
        if longitud is None:
            encontrado = _FLUJO.search(cuerpo)
            datos = b"" if encontrado is None else encontrado.group(1)
        else:
            datos = cuerpo[inicio.end() : inicio.end() + longitud]
        filtros = _FILTRO.search(cuerpo)
        for nombre in [] if filtros is None else re.findall(rb"/(\w+)", filtros.group(1)):
            deshacer = _FILTROS.get(nombre)
            if deshacer is None:
                return b""
            datos = deshacer(datos)
        return datos

    def _longitud(self, diccionario: bytes) -> int | None:
        """El ``/Length`` del diccionario de un flujo, directo o en otro objeto."""
        referencia = self.referencia(diccionario, b"Length")
        if referencia is not None:
            valor = self.objetos.get(referencia, b"").strip()
            return int(valor) if valor.isdigit() else None
        return self.entero(diccionario, b"Length")

    def referencia(self, cuerpo: bytes, clave: bytes) -> int | None:
        encontrado = re.search(_REFERENCIA.pattern % clave, cuerpo)
        return None if encontrado is None else int(encontrado.group(1))

    def entero(self, cuerpo: bytes, clave: bytes) -> int | None:
        encontrado = re.search(_ENTERO.pattern % clave, cuerpo)
        return None if encontrado is None else int(encontrado.group(1))

    def de_tipo(self, subtipo: bytes) -> Iterator[tuple[int, bytes]]:
        for numero, cuerpo in self.objetos.items():
            if re.search(rb"/Subtype\s*/%s\b" % subtipo, cuerpo):
                yield numero, cuerpo


def _unicode(codificado: bytes) -> str:
    """Un valor del ``ToUnicode``: uno o varios caracteres en UTF-16BE."""
    return bytes.fromhex(codificado.decode("ascii")).decode("utf-16-be")


def _correspondencia(cmap: bytes) -> dict[int, str]:
    """Del código con que se dibuja cada carácter al carácter que lee una persona."""
    tabla: dict[int, str] = {}
    for bloque in _BFCHAR.findall(cmap):
        for codigo, valor in _PAREJA.findall(bloque):
            tabla[int(codigo, 16)] = _unicode(valor)
    for bloque in _BFRANGE.findall(cmap):
        for desde, hasta, valor in _TRIO.findall(bloque):
            primero = _unicode(valor)
            for salto, codigo in enumerate(range(int(desde, 16), int(hasta, 16) + 1)):
                tabla[codigo] = chr(ord(primero) + salto)
    return tabla


def _literal(contenido: bytes, desde: int) -> tuple[bytes, int]:
    """La cadena literal que empieza en ``desde``, con sus escapes resueltos, y dónde acaba."""
    partes: list[bytes] = []
    profundidad = 0
    posicion = desde
    while posicion < len(contenido):
        caracter = contenido[posicion : posicion + 1]
        if caracter == b"\\":
            siguiente = contenido[posicion + 1 : posicion + 2]
            if siguiente.isdigit():
                octal = contenido[posicion + 1 : posicion + 4]
                partes.append(bytes([int(octal, 8)]))
                posicion += 1 + len(octal)
                continue
            partes.append(_ESCAPES.get(siguiente, siguiente))
            posicion += 2
            continue
        if caracter == b"(":
            profundidad += 1
            if profundidad > 1:
                partes.append(caracter)
        elif caracter == b")":
            profundidad -= 1
            if profundidad == 0:
                return b"".join(partes), posicion + 1
            partes.append(caracter)
        else:
            partes.append(caracter)
        posicion += 1
    return b"".join(partes), posicion


def _dibujado(contenido: bytes) -> Iterator[tuple[str, bytes]]:
    """Cada cadena que dibuja el flujo, con el nombre de la fuente con la que la dibuja."""
    fuente = ""
    posicion = 0
    while posicion < len(contenido):
        if contenido[posicion : posicion + 1] == b"(":
            cadena, posicion = _literal(contenido, posicion)
            yield fuente, cadena
            continue
        if contenido[posicion : posicion + 1] == b"/":
            encontrado = _FUENTE_EN_USO.match(contenido, posicion)
            if encontrado is not None:
                fuente = encontrado.group(1).decode("ascii")
                posicion = encontrado.end()
                continue
        posicion += 1


def _tablas(documento: _Documento, recursos: bytes) -> dict[str, dict[int, str]]:
    """El ``ToUnicode`` de cada fuente de una página, por el nombre con que la página la usa."""
    tablas: dict[str, dict[int, str]] = {}
    for nombre, numero in _RECURSO.findall(recursos):
        cuerpo = documento.objetos.get(int(numero), b"")
        cmap = documento.referencia(cuerpo, b"ToUnicode")
        if cmap is not None:
            tablas[nombre.decode("ascii")] = _correspondencia(documento.flujo(cmap))
    return tablas


def _fuentes_de(documento: _Documento, pagina: bytes) -> bytes:
    """El diccionario de fuentes de una página, esté escrito en ella o en otro objeto."""
    inmediato = re.search(rb"/Font\s*<<(.*?)>>", pagina, re.DOTALL)
    if inmediato is not None:
        return inmediato.group(1)
    referencia = documento.referencia(pagina, b"Font")
    if referencia is None:
        recursos = documento.referencia(pagina, b"Resources")
        if recursos is None:
            return b""
        return _fuentes_de(documento, documento.objetos.get(recursos, b""))
    return documento.objetos.get(referencia, b"")


def _paginas(documento: _Documento) -> Iterator[tuple[bytes, bytes]]:
    """Cada página: el objeto de sus recursos de fuentes y su contenido."""
    for cuerpo in documento.objetos.values():
        if not re.search(rb"/Type\s*/Page\b(?!s)", cuerpo):
            continue
        contenido = documento.referencia(cuerpo, b"Contents")
        if contenido is None:
            continue
        yield _fuentes_de(documento, cuerpo), documento.flujo(contenido)


def textos(pdf: bytes) -> list[str]:
    """Cada cadena que dibuja el documento, en el orden en que la dibuja."""
    documento = _Documento(pdf)
    renglones: list[str] = []
    for recursos, contenido in _paginas(documento):
        tablas = _tablas(documento, recursos)
        for fuente, cadena in _dibujado(contenido):
            tabla = tablas.get(fuente, {})
            renglones.append("".join(tabla.get(codigo, chr(codigo)) for codigo in cadena))
    return renglones


def texto(pdf: bytes) -> str:
    """Todo el texto del documento, un renglón por cada cadena dibujada."""
    return "\n".join(textos(pdf))


def caracteres_sin_glifo(pdf: bytes, cobertura: Mapping[str, frozenset[str]]) -> set[str]:
    """Los caracteres que el documento escribe y la fuente con que los escribe no sabe dibujar.

    Args:
        cobertura: los caracteres que sabe dibujar cada fuente incrustada, por su nombre base.
    """
    documento = _Documento(pdf)
    sin_glifo: set[str] = set()
    for recursos, contenido in _paginas(documento):
        tablas = _tablas(documento, recursos)
        bases = {
            nombre.decode("ascii"): _BASE.search(documento.objetos.get(int(numero), b""))
            for nombre, numero in _RECURSO.findall(recursos)
        }
        for fuente, cadena in _dibujado(contenido):
            base = bases.get(fuente)
            if base is None:
                continue
            # El nombre lleva delante la etiqueta del subconjunto: «AAAAAA+DejaVuSans».
            familia = base.group(1).decode("ascii").split("+")[-1]
            escritos = {tablas.get(fuente, {}).get(codigo, chr(codigo)) for codigo in cadena}
            sin_glifo |= {c for c in escritos if c not in cobertura.get(familia, frozenset())}
    return sin_glifo


def imagenes(pdf: bytes) -> list[tuple[int, int]]:
    """El ancho y el alto en píxeles de cada imagen incrustada.

    La máscara de transparencia de una imagen es a su vez una imagen del archivo, pero no una
    imagen del documento: no se cuenta.
    """
    documento = _Documento(pdf)
    mascaras = {
        int(numero) for cuerpo in documento.objetos.values() for numero in _MASCARA.findall(cuerpo)
    }
    medidas: list[tuple[int, int]] = []
    for numero, cuerpo in documento.de_tipo(b"Image"):
        ancho = documento.entero(cuerpo, b"Width")
        alto = documento.entero(cuerpo, b"Height")
        if numero not in mascaras and ancho is not None and alto is not None:
            medidas.append((ancho, alto))
    return medidas


@dataclass(frozen=True)
class ImagenIncrustada:
    """Una imagen del documento tal como la guarda el archivo."""

    ancho: int
    alto: int
    filtros: tuple[str, ...]
    """Los filtros de su flujo, en el orden en que se deshacen."""
    con_mascara: bool
    """Si lleva una máscara de transparencia, que es otra imagen del archivo."""
    pixeles: bytes
    """Sus píxeles, con los filtros ya deshechos."""


def imagenes_incrustadas(pdf: bytes) -> list[ImagenIncrustada]:
    """Cada imagen del documento con sus filtros y sus píxeles; las máscaras no se cuentan."""
    documento = _Documento(pdf)
    mascaras = {
        int(numero) for cuerpo in documento.objetos.values() for numero in _MASCARA.findall(cuerpo)
    }
    encontradas: list[ImagenIncrustada] = []
    for numero, cuerpo in documento.de_tipo(b"Image"):
        if numero in mascaras:
            continue
        filtros = _FILTRO.search(cuerpo)
        encontradas.append(
            ImagenIncrustada(
                ancho=documento.entero(cuerpo, b"Width") or 0,
                alto=documento.entero(cuerpo, b"Height") or 0,
                filtros=tuple(
                    nombre.decode("ascii")
                    for nombre in (
                        [] if filtros is None else re.findall(rb"/(\w+)", filtros.group(1))
                    )
                ),
                con_mascara=_MASCARA.search(cuerpo) is not None,
                pixeles=documento.flujo(numero),
            )
        )
    return encontradas


def fuentes(pdf: bytes) -> set[str]:
    """Las fuentes incrustadas, sin la etiqueta del subconjunto."""
    documento = _Documento(pdf)
    return {
        encontrado.group(1).decode("ascii").split("+")[-1]
        for cuerpo in documento.objetos.values()
        if (encontrado := _BASE.search(cuerpo)) is not None
    }
