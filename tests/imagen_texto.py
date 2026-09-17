"""Lectura de las imágenes exportadas para las pruebas: lo que declaran dentro y sus textos.

Sin dependencias: un PNG es una lista de bloques con su tipo, su longitud y su CRC, y un SVG es
XML. Lo que se usa en las pruebas:

- :func:`textos_png`, los datos de texto de un PNG, de los bloques ``tEXt`` (Latin-1) e ``iTXt``
  (UTF-8), en su orden;
- :func:`metadatos_svg`, los datos que declara un SVG en su elemento ``metadata``;
- :func:`textos_svg`, los textos que dibuja un SVG, en su orden.
"""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET
import zlib

__all__ = ["metadatos_svg", "textos_png", "textos_svg"]

_SVG = "{http://www.w3.org/2000/svg}"
_EXPORTACION = "{https://calculadora.uda.edu.ec/exportacion}"


def textos_png(png: bytes) -> list[tuple[str, str]]:
    """Los datos de texto de un PNG, en su orden: los de ``tEXt`` y los de ``iTXt``.

    Comprueba de paso el CRC de cada bloque: un bloque mal escrito corrompe la imagen.
    """
    assert png.startswith(b"\x89PNG\r\n\x1a\n"), "no es un PNG"
    leidos: list[tuple[str, str]] = []
    posicion = 8
    while posicion < len(png):
        (largo,) = struct.unpack(">I", png[posicion : posicion + 4])
        tipo, datos = png[posicion + 4 : posicion + 8], png[posicion + 8 : posicion + 8 + largo]
        (crc,) = struct.unpack(">I", png[posicion + 8 + largo : posicion + 12 + largo])
        assert crc == zlib.crc32(tipo + datos), tipo
        if tipo == b"tEXt":
            clave, valor = datos.split(b"\x00", 1)
            leidos.append((clave.decode("latin-1"), valor.decode("latin-1")))
        elif tipo == b"iTXt":
            clave, resto = datos.split(b"\x00", 1)
            assert resto[:2] == b"\x00\x00", "un iTXt comprimido no se escribe"
            _idioma, _traducida, valor = resto[2:].split(b"\x00", 2)
            leidos.append((clave.decode("latin-1"), valor.decode("utf-8")))
        posicion += 12 + largo
    return leidos


def metadatos_svg(svg: bytes) -> list[tuple[str, str]]:
    """Los datos que declara un SVG en su ``metadata``, leídos como XML, en su orden."""
    raiz = ET.fromstring(svg)
    (metadata,) = raiz.findall(f"{_SVG}metadata")
    return [
        (str(dato.get(f"{_EXPORTACION}nombre")), dato.text or "")
        for dato in metadata.iter(f"{_EXPORTACION}dato")
    ]


def textos_svg(svg: bytes) -> list[str]:
    """El texto de cada elemento ``text`` que dibuja un SVG, en su orden, sin los vacíos."""
    raiz = ET.fromstring(svg)
    return [texto for nodo in raiz.iter(f"{_SVG}text") if (texto := "".join(nodo.itertext()))]
