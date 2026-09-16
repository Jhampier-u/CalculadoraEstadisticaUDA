"""Nivel 1 de la batería: valores certificados del NIST StRD (apartado 7.3.1, Tabla 29)."""

from __future__ import annotations

import pytest
from bateria import CIFRAS_EXIGIDAS, Fila, resultados
from nist import NOMBRES

pytestmark = pytest.mark.validation


def _describe(filas: list[Fila]) -> str:
    return "\n".join(
        f"{f.grupo} · {f.medida}: obtenido {f.obtenido}, certificado {f.referencia} "
        f"({f.medicion}); criterio: {f.criterio}"
        for f in filas
    )


@pytest.mark.parametrize("nombre", NOMBRES)
def test_el_conjunto_cumple_el_criterio_de_la_tabla_29(nombre: str) -> None:
    filas = [f for f in resultados().nivel1 if f.grupo == nombre]
    assert [f.medida for f in filas] == ["media", "desviación típica"]
    assert any(f.cumple is not None for f in filas), "el conjunto no tiene ningún criterio"

    fallidas = [f for f in filas if f.cumple is False]
    assert not fallidas, _describe(fallidas)


def test_numacc3_y_numacc4_llevan_el_criterio_de_cifras_de_la_tabla_29() -> None:
    """9 cifras en NumAcc3 y 8 en NumAcc4, en la desviación típica (ERS v1.1, enmienda 6)."""
    assert CIFRAS_EXIGIDAS == {"NumAcc3": 9, "NumAcc4": 8}
    filas = {(f.grupo, f.medida): f for f in resultados().nivel1}
    assert filas["NumAcc3", "desviación típica"].criterio == "≥ 9 cifras correctas"
    assert filas["NumAcc4", "desviación típica"].criterio == "≥ 8 cifras correctas"


def test_la_bateria_rechaza_la_formula_por_suma_de_cuadrados() -> None:
    """Con la fórmula prohibida, la batería tiene que fallar.

    Es lo que recoge la nota de la Tabla 29 desde la ERS v1.3. NumAcc4 la
    rechaza siempre: la cancelación deja una suma de cuadrados negativa. Mavro y
    Michelso tampoco le dan las 12 cifras. NumAcc3, en cambio, depende de cómo se
    sume: con la suma por pares de NumPy da 2.2 cifras, pero con una suma
    secuencial o exactamente redondeada los errores de redondeo se compensan y
    devuelve 0.1 exacto. Por sí solo, NumAcc3 no basta para detectar la fórmula.
    """
    assert resultados().sensibilidad.formula_prohibida == {
        "suma secuencial (sum)": ("Mavro", "Michelso", "NumAcc4"),
        "suma exactamente redondeada (math.fsum)": ("Mavro", "Michelso", "NumAcc4"),
        "suma por pares (numpy.sum)": ("Mavro", "Michelso", "NumAcc3", "NumAcc4"),
    }
