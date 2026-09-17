"""La lectura de PDF de las pruebas (``tests/pdf_texto.py``) no pierde bytes de ningún flujo.

La prueba «un lienzo con datos y muestreo se exporta entero» falló una vez en la batería de
integración con «incomplete or truncated stream» y pasó al repetirla. No era la exportación: el
generador escribe ``endstream`` justo detrás de los datos comprimidos, y la lectura buscaba el
final del flujo con una expresión que admite un salto de línea antes de ``endstream``. Cuando el
último byte comprimido era un salto de línea, lo tomaba por el final del renglón y lo quitaba. El
PDF lleva la fecha de generación, así que sus bytes cambian en cada ejecución y el fallo aparecía
más o menos una vez de cada 256 flujos.
"""

from __future__ import annotations

import zlib

import pytest

from pdf_texto import _Documento


def _contenido_que_comprimido_acaba_en(final: bytes) -> bytes:
    """Un contenido de página cuyo flujo comprimido termina en ``final``."""
    for numero in range(100_000):
        # El último byte comprimido es el de la suma de comprobación: el byte variable del final
        # la recorre entera.
        contenido = b"BT /F1 12 Tf 72 720 Td (Media %d) Tj ET " % numero + bytes([numero % 256])
        if zlib.compress(contenido).endswith(final):
            return contenido
    raise AssertionError(f"ningún contenido comprime acabando en {final!r}")


@pytest.mark.parametrize("final", [b"\n", b"\r"])
@pytest.mark.parametrize("fin_de_flujo", [b"endstream", b"\nendstream", b"\r\nendstream"])
def test_un_flujo_comprimido_se_lee_entero_acabe_en_lo_que_acabe(
    final: bytes, fin_de_flujo: bytes
) -> None:
    contenido = _contenido_que_comprimido_acaba_en(final)
    comprimido = zlib.compress(contenido)
    pdf = (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(comprimido)).encode()
        + b" /Filter /FlateDecode >>\nstream\n"
        + comprimido
        + fin_de_flujo
        + b"\nendobj\n%%EOF\n"
    )

    assert _Documento(pdf).flujo(1) == contenido
