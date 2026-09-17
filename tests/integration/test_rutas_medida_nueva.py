"""Una medida registrada solo en el núcleo recorre la aplicación en marcha (RNF-MAN-06).

Es la prueba de ``tests/unit/test_medida_nueva.py`` con MongoDB y por HTTP. El rango medio se
registra en el catálogo, en el registro de funciones y en la matriz de compatibilidad del núcleo
(``tests/medida_nueva.py``) antes de arrancar la aplicación, y sin tocar nada de ``app/``:

- el volcado del catálogo a ``catalogo_estadisticos`` y la siembra del glosario la incluyen;
- la zona D la ofrece en su familia, con el nombre del catálogo de la base de datos;
- ``POST /api/v1/analyses`` la calcula y ``GET /api/v1/catalog`` la publica;
- ``/glosario`` la explica, con su ejemplo calculado sobre el Anexo B.1.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from test_rutas_seleccion import AJUSTES, ANEXO_B1_CON_NOMBRES, HX

from app.config import Settings
from app.main import create_app
from arbol_html import analizar
from medida_nueva import CLAVE, NOMBRE, RANGO_MEDIO_DE_PUNTAJE, registrar_rango_medio

pytestmark = pytest.mark.integration


@pytest.fixture
def aplicacion(
    mongo_uri: str, nombre_base: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, str]]:
    """La aplicación, arrancada con la medida ya registrada en el núcleo, y el Anexo B.1 cargado."""
    registrar_rango_medio(monkeypatch)
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base}
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        creado = cliente.post("/api/v1/datasets", json=ANEXO_B1_CON_NOMBRES)
        assert creado.status_code == 201, creado.text
        yield cliente, str(creado.json()["id"])


def test_la_zona_d_la_ofrece_en_su_familia(aplicacion: tuple[TestClient, str]) -> None:
    cliente, _ = aplicacion
    respuesta = cliente.post(
        "/fragmentos/variables",
        data={"modulo": "descriptivos", "variables": "Puntaje", "medidas": CLAVE},
        headers=HX,
    )
    assert respuesta.status_code == 200, respuesta.text
    raiz = analizar(respuesta.text)
    (casilla,) = raiz.buscar(
        lambda n: n.etiqueta == "input" and n.get("name") == "medidas" and n.get("value") == CLAVE
    )
    assert "checked" in casilla.atributos
    assert NOMBRE in raiz.texto()


def test_la_interfaz_de_programacion_la_calcula_y_la_publica(
    aplicacion: tuple[TestClient, str],
) -> None:
    cliente, conjunto = aplicacion
    respuesta = cliente.post(
        "/api/v1/analyses",
        json={"conjuntoId": conjunto, "variables": ["Puntaje", "Facultad"], "medidas": [CLAVE]},
    )
    assert respuesta.status_code == 201, respuesta.text
    puntaje, facultad = respuesta.json()["variables"]
    (resultado,) = puntaje["resultados"]
    assert (resultado["tipo"], resultado["clave"], resultado["valor"]) == (
        "medida",
        CLAVE,
        RANGO_MEDIO_DE_PUNTAJE,
    )
    assert facultad["resultados"][0]["tipo"] == "no_admitida"

    catalogo = cliente.get("/api/v1/catalog")
    assert catalogo.status_code == 200, catalogo.text
    (publicada,) = [m for m in catalogo.json()["medidas"] if m["clave"] == CLAVE]
    assert (publicada["nombre"], publicada["escalasAdmitidas"]) == (NOMBRE, ["metrica"])


def test_el_glosario_la_explica(aplicacion: tuple[TestClient, str]) -> None:
    cliente, _ = aplicacion
    respuesta = cliente.get("/glosario", params={"buscar": "rango medio"})
    assert respuesta.status_code == 200, respuesta.text
    texto = analizar(respuesta.text).texto()
    assert NOMBRE in texto and "63.5" in texto
