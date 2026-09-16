"""El informe de la batería queda guardado como artefacto del proyecto (prompt E-09)."""

from __future__ import annotations

import pytest
from bateria import VERSION_ERS, resultados
from informe import RUTA_INFORME, componer_informe

pytestmark = pytest.mark.validation


def test_el_informe_se_guarda_con_los_resultados_de_esta_ejecucion() -> None:
    r = resultados()

    assert RUTA_INFORME.exists()
    assert RUTA_INFORME.read_text(encoding="utf-8") == componer_informe(r)


def test_el_informe_recoge_los_tres_niveles_y_el_veredicto() -> None:
    texto = componer_informe(resultados())

    for encabezado in (
        "## Veredicto",
        "## Nivel 1 · Valores certificados del NIST StRD",
        "## Nivel 2 · Referencia independiente: SciPy y R",
        f"## Nivel 3 · Anexo B de la ERS v{VERSION_ERS}",
        "## Sensibilidad de la batería",
    ):
        assert encabezado in texto
    assert "**Los tres niveles pasan.**" in texto
    assert "NO CUMPLE" not in texto
    assert "la batería no lo detecta" not in texto
