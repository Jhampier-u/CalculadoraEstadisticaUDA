"""La importación en la zona B: lo que se declara desde el formulario y el orden de las categorías.

Las rutas, con archivos y MongoDB, están en ``tests/integration/test_rutas_importacion.py``.

Escritas antes que la implementación.
"""

from __future__ import annotations

import json

from app.schemas.common import MeasurementScale
from app.schemas.datasets import DecimalSeparator
from app.services.import_view import decimal_answers, declarations, moved_focus, order_view
from app.services.importing import ScaleDeclaration
from core.models import Scale

METRICA, ORDINAL, NOMINAL = (
    MeasurementScale.METRIC,
    MeasurementScale.ORDINAL,
    MeasurementScale.NOMINAL,
)


def _orden(columna: str, *categorias: str) -> str:
    return json.dumps({"columna": columna, "categorias": list(categorias)})


def test_una_escala_igual_a_la_inferida_no_se_declara() -> None:
    """Como en la rejilla: si el usuario no la cambia, la escala sigue siendo inferida."""
    assert declarations(["Puntaje", "Facultad"], [METRICA, NOMINAL], [METRICA, NOMINAL], []) == ()


def test_una_escala_cambiada_se_declara() -> None:
    assert declarations(["Puntaje", "Facultad"], [NOMINAL, METRICA], [METRICA, NOMINAL], []) == (
        ScaleDeclaration("Puntaje", Scale.NOMINAL),
        ScaleDeclaration("Facultad", Scale.METRIC),
    )


def test_una_ordinal_se_declara_con_su_orden_y_la_pantalla_lo_completa() -> None:
    (declarada,) = declarations(
        ["Satisfacción"], [ORDINAL], [NOMINAL], [_orden("Satisfacción", "Baja", "Media", "Alta")]
    )
    assert declarada == ScaleDeclaration(
        "Satisfacción", Scale.ORDINAL, ("Baja", "Media", "Alta"), complete=True
    )


def test_una_ordinal_sin_orden_o_con_uno_mal_formado_recibe_el_de_aparicion() -> None:
    for ordenes in (
        [],
        ["no es JSON"],
        [_orden("Satisfacción", "Baja", "Baja")],
        [_orden("Otra", "A")],
    ):
        (declarada,) = declarations(["Satisfacción"], [ORDINAL], [NOMINAL], ordenes)
        assert declarada.categories is None, ordenes


def test_lo_elegido_en_el_desplegable_de_cada_columna_es_su_respuesta() -> None:
    """RF-IMP-05 y decisión 1: cada desplegable de columna envía su nombre y lo elegido. Sin elegir
    no responde nada, y lo que la pantalla nunca ofrece no se toma por una respuesta."""
    columnas = ["Ponderado", "Bonificado", "Nota", "Otra"]
    assert decimal_answers(columnas, ["coma", "", "punto", "auto"]) == {
        "Ponderado": DecimalSeparator.COMMA,
        "Nota": DecimalSeparator.POINT,
    }


def test_cada_boton_del_orden_anade_solo_su_movimiento() -> None:
    """El orden va en el formulario de la columna: cada botón no lo repite, solo dice qué mueve."""
    vista = order_view(2, "Satisfacción", ["Alta", "Media", "Baja"])
    assert json.loads(vista.value) == {
        "columna": "Satisfacción",
        "categorias": ["Alta", "Media", "Baja"],
    }
    assert vista.categories == ("Alta", "Media", "Baja")
    primera, segunda, ultima = vista.items
    assert (primera.up, ultima.down) == (None, None)
    assert json.loads(str(segunda.up)) == {"mover": 1, "desplazamiento": -1}
    assert json.loads(str(segunda.down)) == {"mover": 1, "desplazamiento": 1}


def test_el_foco_sigue_a_la_categoria_movida_y_no_cae_en_un_boton_desactivado() -> None:
    antes = ["Alta", "Media", "Baja"]
    assert moved_focus(antes, ["Media", "Alta", "Baja"], 1, -1) == (0, "bajar")
    assert moved_focus(antes, ["Alta", "Baja", "Media"], 1, 1) == (2, "subir")
    assert moved_focus(antes, ["Media", "Alta", "Baja"], 0, 1) == (1, "bajar")
