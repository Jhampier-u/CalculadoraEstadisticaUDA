"""Nivel 3 de la batería: el juego propio del Anexo B de la ERS."""

from __future__ import annotations

import pytest
from bateria import resultados

pytestmark = pytest.mark.validation

TABLAS = ("Tabla 36", "Tabla 37", "Tabla 38", "Tabla 39", "Tabla 40", "Tabla 43", "Tabla 44")


@pytest.mark.parametrize("tabla", TABLAS)
def test_el_motor_reproduce_la_tabla_del_anexo_b(tabla: str) -> None:
    filas = [f for f in resultados().nivel3 if f.grupo == tabla]
    assert filas, f"la batería no comprueba nada de la {tabla}"

    fallidas = [f for f in filas if f.cumple is False]

    assert not fallidas, "\n".join(
        f"{f.medida}: se esperaba «{f.referencia}» y se obtuvo «{f.obtenido}»" for f in fallidas
    )


def test_solo_la_asimetria_y_la_curtosis_quedan_fuera_del_veredicto() -> None:
    """Las dos medidas de prioridad C no implementadas. Nada más puede quedar sin criterio."""
    informativas = [(f.grupo, f.medida) for f in resultados().nivel3 if f.cumple is None]
    assert informativas == [
        ("Tabla 36", "Coeficiente de asimetría"),
        ("Tabla 36", "Coeficiente de curtosis"),
    ]


def test_el_tercer_cuartil_distingue_los_dos_metodos() -> None:
    """Recuadro del Anexo B.2: 83.5 con el tipo 7 y 84.5 con el tipo 6."""
    filas = {f.medida: f.obtenido for f in resultados().nivel3 if f.grupo == "Tabla 36"}
    assert filas["Tercer cuartil (tipo 7)"] == "83.500000"
    assert filas["Tercer cuartil (tipo 6)"] == "84.500000"
