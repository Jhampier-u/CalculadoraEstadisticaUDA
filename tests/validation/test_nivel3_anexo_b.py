"""Nivel 3 de la batería: el juego propio del Anexo B de la ERS."""

from __future__ import annotations

import pytest
from bateria import resultados

pytestmark = pytest.mark.validation

TABLAS = (
    "Tabla 36",
    "Tabla 37",
    "Tabla 38",
    "Tabla 39",
    "Tabla 40",
    "Tabla 43",
    "Tabla 44",
    "Tabla 45",
)


@pytest.mark.parametrize("tabla", TABLAS)
def test_el_motor_reproduce_la_tabla_del_anexo_b(tabla: str) -> None:
    filas = [f for f in resultados().nivel3 if f.grupo == tabla]
    assert filas, f"la batería no comprueba nada de la {tabla}"

    fallidas = [f for f in filas if f.cumple is False]

    assert not fallidas, "\n".join(
        f"{f.medida}: se esperaba «{f.referencia}» y se obtuvo «{f.obtenido}»" for f in fallidas
    )


def test_ninguna_fila_queda_fuera_del_veredicto() -> None:
    """Hasta el motor 1.1.0 quedaban fuera la asimetría y la curtosis, de prioridad C, porque no
    estaban implementadas. Ahora el Anexo B se comprueba entero: nada puede quedar sin criterio."""
    informativas = [(f.grupo, f.medida) for f in resultados().nivel3 if f.cumple is None]
    assert informativas == []


def test_la_asimetria_y_la_curtosis_reproducen_la_tabla_36() -> None:
    """−1.098989 y 2.388923, con el signo menos tipográfico con que los escribe la ERS."""
    filas = {f.medida: f for f in resultados().nivel3 if f.grupo == "Tabla 36"}
    assert filas["Coeficiente de asimetría"].obtenido == "−1.098989"
    assert filas["Coeficiente de curtosis"].obtenido == "2.388923"
    assert filas["Coeficiente de asimetría"].cumple and filas["Coeficiente de curtosis"].cumple


def test_el_tercer_cuartil_distingue_los_dos_metodos() -> None:
    """Recuadro del Anexo B.2: 83.5 con el tipo 7 y 84.5 con el tipo 6."""
    filas = {f.medida: f.obtenido for f in resultados().nivel3 if f.grupo == "Tabla 36"}
    assert filas["Tercer cuartil (tipo 7)"] == "83.500000"
    assert filas["Tercer cuartil (tipo 6)"] == "84.500000"
