"""Selector de variables de la zona D sobre MongoDB (E-19, RF-IUS-04, RF-CAL-02, PR-3).

Cada prueba es un navegador que habla con la pantalla como lo hace HTMX: pide la zona D con lo
que tiene elegido y lee el HTML que vuelve. Lo que se ofrece y lo que se explica sale de la
matriz de compatibilidad del núcleo, así que la explicación que da la pantalla es la misma que
da la interfaz de programación al pedir la medida.

El criterio de cierre del E-19 está aquí: con Facultad elegida, la media no aparece como opción
activa y su consulta devuelve la explicación del motivo.

Escritas antes que la implementación.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.services.datasets as servicio_conjuntos
from app.config import Settings
from app.main import create_app
from app.resources import anexo_b, text
from arbol_html import Nodo, analizar, nombre_accesible, por_id
from core.compatibility import check_measure
from core.scales import type_variable

pytestmark = pytest.mark.integration

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 5000,
    "CE_MAX_MB_ARCHIVO": 10,
    "CE_MAX_FILAS": 100_000,
    "CE_MAX_COLUMNAS": 50,
    "CE_HORAS_CADUCIDAD_SESION": 24,
    "CE_CLAVE_SESION": "clave-de-pruebas-de-32-caracteres!",
    "CE_REGISTRO_ACTIVO": True,
    "CE_SMTP_URL": "",
    "CE_CORREO_REMITENTE": "calculadora@uazuay.edu.ec",
    "CE_CLAVE_ADMIN": "clave-de-administracion-de-32-caracteres!",
    "CE_ADMIN_CORREO": "contenidos@uazuay.edu.ec",
    "CE_PETICIONES_POR_MINUTO": 100_000,
    "CE_NIVEL_LOG": "WARNING",
}

HX = {"HX-Request": "true"}
Json = dict[str, Any]
NOMBRES = [f"Estudiante {i}" for i in range(24)]
ANEXO_B1_CON_NOMBRES = {
    "nombre": "Anexo B.1",
    "columnas": [{"nombre": "Puntaje"}, {"nombre": "Facultad"}, {"nombre": "Nombre"}],
    "filas": [
        [p, f, n] for p, f, n in zip(anexo_b.B1_PUNTAJE, anexo_b.B1_FACULTAD, NOMBRES, strict=True)
    ],
}


@pytest.fixture
def navegador(mongo_uri: str, nombre_base: str) -> Iterator[TestClient]:
    ajustes = Settings.model_validate(
        {**AJUSTES, "CE_MONGO_URI": mongo_uri, "CE_MONGO_BD": nombre_base}
    )
    with TestClient(
        create_app(ajustes), base_url="https://testserver", raise_server_exceptions=False
    ) as cliente:
        creado = cliente.post("/api/v1/datasets", json=ANEXO_B1_CON_NOMBRES)
        assert creado.status_code == 201, creado.text
        yield cliente


def _zona_d(cliente: TestClient, **seleccion: Any) -> tuple[Any, Nodo]:
    respuesta = cliente.post("/fragmentos/variables", data=seleccion, headers=HX)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta, analizar(respuesta.text)


def _casillas(raiz: Nodo, nombre: str) -> dict[str, bool]:
    """Las casillas activas de un campo, con si están marcadas."""
    return {
        str(n.get("value")): "checked" in n.atributos
        for n in raiz.buscar(
            lambda n: (
                n.etiqueta == "input" and n.get("type") == "checkbox" and n.get("name") == nombre
            )
        )
    }


def _consultables(raiz: Nodo, campo: str) -> list[str]:
    """Lo que no se ofrece pero se puede consultar: los botones de la lista aparte."""
    return [
        str(n.get("hx-vals")).split('"')[3]
        for n in raiz.buscar(
            lambda n: (
                n.etiqueta == "button"
                and n.get("hx-post") == "/fragmentos/variables/motivo"
                and f'"{campo}"' in str(n.get("hx-vals"))
            )
        )
    ]


def _t(clave: str, **valores: object) -> str:
    return text("pantalla", clave, **valores)


# ─────────────────────────────── criterio de cierre ───────────────────────────────


def test_criterio_de_cierre_con_facultad_la_media_no_se_ofrece_y_su_consulta_explica_el_motivo(
    navegador: TestClient,
) -> None:
    """El criterio de cierre del E-19, sobre HTTP, con la misma explicación que la interfaz."""
    _, raiz = _zona_d(navegador, modulo="descriptivos", variables="Facultad")
    medidas = _casillas(raiz, "medidas")
    assert "media" not in medidas
    assert set(medidas) == {"n", "n_omitido", "moda", "tabla_frecuencias"}
    assert raiz.buscar(lambda n: n.get("disabled") is not None and n.etiqueta == "input") == []
    assert "media" in _consultables(raiz, "medida")

    consulta = navegador.post(
        "/fragmentos/variables/motivo",
        data={"modulo": "descriptivos", "variables": "Facultad", "medida": "media"},
        headers=HX,
    )
    assert consulta.status_code == 200, consulta.text
    facultad = type_variable("Facultad", anexo_b.B1_FACULTAD)
    rechazo = check_measure("media", facultad.variable)
    assert rechazo is not None
    assert rechazo.reason in analizar(consulta.text).texto()

    conjunto_id = navegador.get("/").text.split('data-conjunto="')[1].split('"')[0]
    analisis = navegador.post(
        "/api/v1/analyses",
        json={"conjuntoId": conjunto_id, "variables": ["Facultad"], "medidas": ["media"]},
    )
    assert analisis.status_code == 201, analisis.text
    (resultado,) = analisis.json()["variables"][0]["resultados"]
    assert resultado["motivo"] == rechazo.reason


def test_una_marca_nueva_en_la_zona_d_sustituye_la_peticion_en_curso(
    navegador: TestClient,
) -> None:
    """Visto en el piloto de la prueba con usuarios (criterio 7, RNF-USA-01): cada casilla pide
    la zona D de nuevo y la pinta entera. Si llegaba otra marca antes de esa respuesta, la
    respuesta de la primera la borraba: con tres marcas a 5 ms de distancia solo quedaba la
    primera. Ahora toda petición de la zona D sustituye a la que esté en curso, que ya no pinta
    nada, y la última lleva todo lo marcado."""
    pagina = analizar(navegador.get("/").text)
    assert por_id(pagina, "variables-contenido").get("hx-sync") == "this:replace"
    assert por_id(pagina, "seleccion").get("hx-sync") == "#variables-contenido:replace"
    (modulos,) = pagina.buscar(
        lambda n: n.etiqueta == "form" and "modulos" in str(n.get("class")).split()
    )
    assert modulos.get("hx-sync") == "#variables-contenido:replace"


def test_la_pantalla_lee_cada_columna_del_conjunto_una_sola_vez(
    navegador: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La rejilla y la zona D comparten la lectura del conjunto (Tabla 21, carga inicial).

    Medido con 100 000 filas y 50 columnas: la pantalla tipificaba el conjunto entero dos veces,
    una para la rejilla y otra para la zona D.
    """
    leidas: list[str] = []
    original = type_variable

    def contar(nombre: str, *args: Any, **kwargs: Any) -> Any:
        leidas.append(nombre)
        return original(nombre, *args, **kwargs)

    monkeypatch.setattr(servicio_conjuntos, "type_variable", contar)
    respuesta = navegador.get("/")
    assert respuesta.status_code == 200, respuesta.text
    assert sorted(leidas) == ["Facultad", "Nombre", "Puntaje"]


def test_con_puntaje_la_media_es_una_opcion_activa_y_lo_elegido_se_conserva(
    navegador: TestClient,
) -> None:
    _, raiz = _zona_d(
        navegador, modulo="descriptivos", variables="Puntaje", medidas=["media", "moda"]
    )
    medidas = _casillas(raiz, "medidas")
    assert (medidas["media"], medidas["moda"], medidas["mediana"]) == (True, True, False)
    assert _consultables(raiz, "medida") == []
    assert _casillas(raiz, "variables") == {"Puntaje": True, "Facultad": False}


def test_con_puntaje_y_facultad_solo_se_ofrece_lo_que_admiten_las_dos(
    navegador: TestClient,
) -> None:
    _, raiz = _zona_d(navegador, modulo="descriptivos", variables=["Puntaje", "Facultad"])
    assert set(_casillas(raiz, "medidas")) == {"n", "n_omitido", "moda", "tabla_frecuencias"}
    consulta = navegador.post(
        "/fragmentos/variables/motivo",
        data={"modulo": "descriptivos", "variables": ["Puntaje", "Facultad"], "medida": "media"},
        headers=HX,
    )
    texto = analizar(consulta.text).texto()
    assert "«Facultad» es nominal" in texto and "«Puntaje»" not in texto


# ─────────────────────────────── variables ───────────────────────────────


def test_las_variables_se_agrupan_por_escala_con_sus_recuentos(navegador: TestClient) -> None:
    """Tabla 13, zona D, y RF-TIP-07."""
    _, raiz = _zona_d(navegador, modulo="descriptivos")
    (formulario,) = raiz.buscar(lambda n: n.etiqueta == "form" and n.get("id") == "seleccion")
    leyendas = [n.texto() for n in formulario.buscar(lambda n: n.etiqueta == "legend")]
    assert leyendas == [_t("variables_metricas"), _t("variables_nominales")]
    assert _t("variable_recuentos", validos=24, omitidos=0) in formulario.texto()
    assert _t("variable_categorias", categorias=5) in formulario.texto()
    assert _casillas(raiz, "medidas") == {}
    assert _t("seleccion_elija_variables") in raiz.texto()


def test_un_identificador_dice_sus_validos_ausentes_y_categorias_como_las_demas(
    navegador: TestClient,
) -> None:
    """RF-TIP-07: «para cada variable», también para la que queda fuera del análisis, y con valores
    ausentes. Nombre tiene 20 nombres distintos y 4 celdas vacías; Puntaje, una."""
    nombres = [*NOMBRES[:20], None, None, None, None]
    puntajes = [*anexo_b.B1_PUNTAJE[:23], None]
    creado = navegador.post(
        "/api/v1/datasets",
        json={
            "nombre": "Con ausentes",
            "columnas": [{"nombre": "Puntaje"}, {"nombre": "Nombre"}],
            "filas": [[p, n] for p, n in zip(puntajes, nombres, strict=True)],
        },
    )
    assert creado.status_code == 201, creado.text
    _, raiz = _zona_d(navegador, modulo="descriptivos")
    (atenuada,) = raiz.buscar(lambda n: "opcion--atenuada" in str(n.get("class")))
    assert "«Nombre» está marcada como identificador" in atenuada.texto()
    (recuentos,) = atenuada.buscar(lambda n: "opcion__detalle" in str(n.get("class")))
    assert recuentos.texto() == (
        f"{_t('variable_recuentos', validos=20, omitidos=4)} · "
        f"{_t('variable_categorias', categorias=20)}"
    )
    casilla = por_id(raiz, "variable-1")
    assert por_id(raiz, str(casilla.get("aria-describedby"))).texto() == _t(
        "variable_recuentos", validos=23, omitidos=1
    )


def test_un_identificador_se_ve_atenuado_con_su_motivo_y_se_puede_incluir(
    navegador: TestClient,
) -> None:
    """RF-TIP-02: fuera del análisis salvo indicación contraria; la indicación está a mano."""
    _, raiz = _zona_d(navegador, modulo="descriptivos", variables="Nombre")
    assert "Nombre" not in _casillas(raiz, "variables")
    (atenuada,) = raiz.buscar(lambda n: "opcion--atenuada" in str(n.get("class")))
    assert "«Nombre» está marcada como identificador" in atenuada.texto()
    (incluir,) = atenuada.buscar(lambda n: n.etiqueta == "button")
    assert incluir.get("hx-post") == "/fragmentos/rejilla/identificador"
    assert '"columna": 3' in str(incluir.get("hx-vals"))

    pantalla = analizar(navegador.get("/").text)
    estado = {
        str(n.get("name")): str(n.get("value") or "")
        for n in por_id(pantalla, "rejilla-estado").buscar(lambda n: n.etiqueta == "input")
    }
    respuesta = navegador.post(
        "/fragmentos/rejilla/identificador", data={**estado, "columna": "3"}, headers=HX
    )
    assert respuesta.status_code == 200, respuesta.text
    assert "datos-cambiados" in respuesta.headers["hx-trigger"]

    _, raiz = _zona_d(navegador, modulo="descriptivos", variables="Nombre")
    assert _casillas(raiz, "variables")["Nombre"] is True
    assert raiz.buscar(lambda n: "opcion--atenuada" in str(n.get("class"))) == []


def test_lo_elegido_que_deja_de_admitirse_se_retira_y_se_dice_por_que(
    navegador: TestClient,
) -> None:
    """RF-TIP-04: si Puntaje pasa a nominal, la media elegida se retira con su motivo."""
    pantalla = analizar(navegador.get("/").text)
    estado = {
        str(n.get("name")): str(n.get("value") or "")
        for n in por_id(pantalla, "rejilla-estado").buscar(lambda n: n.etiqueta == "input")
    }
    cambio = navegador.post(
        "/fragmentos/rejilla/escala",
        data={**estado, "columna": "1", "escala": "nominal"},
        headers=HX,
    )
    assert cambio.status_code == 200, cambio.text
    assert "datos-cambiados" in cambio.headers["hx-trigger"]

    _, raiz = _zona_d(
        navegador, modulo="descriptivos", variables="Puntaje", medidas=["media", "moda"]
    )
    assert _casillas(raiz, "medidas") == {
        "n": False,
        "n_omitido": False,
        "moda": True,
        "tabla_frecuencias": False,
    }
    estado_seleccion = por_id(raiz, "seleccion-estado")
    assert estado_seleccion.get("hx-swap-oob") == "innerHTML"
    assert "Media aritmética" in estado_seleccion.texto()
    assert "«Puntaje» es nominal" in estado_seleccion.texto()


def test_elegir_el_percentil_sin_ordenes_lo_dice_junto_a_la_casilla(navegador: TestClient) -> None:
    _, raiz = _zona_d(navegador, modulo="descriptivos", variables="Puntaje", medidas="percentil")
    (ordenes,) = raiz.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "percentiles")
    assert ordenes.get("aria-invalid") == "true"
    assert (
        text("validacion", "percentiles_requeridos")
        in por_id(raiz, str(ordenes.get("aria-describedby"))).texto()
    )
    _, raiz = _zona_d(
        navegador,
        modulo="descriptivos",
        variables="Puntaje",
        medidas="percentil",
        percentiles="25; 90",
    )
    (ordenes,) = raiz.buscar(lambda n: n.etiqueta == "input" and n.get("name") == "percentiles")
    assert (ordenes.get("value"), ordenes.get("aria-invalid")) == ("25; 90", None)


# ─────────────────────────────── gráficos y frecuencias ───────────────────────────────


def test_en_graficos_facultad_no_ofrece_el_histograma_y_su_consulta_lo_explica(
    navegador: TestClient,
) -> None:
    """RF-GRA-02 y Tabla 18."""
    _, raiz = _zona_d(navegador, modulo="graficos", variables="Facultad")
    assert set(_casillas(raiz, "graficos")) == {"barras", "pastel"}
    assert _consultables(raiz, "grafico") == ["histograma", "caja", "lineas"]
    consulta = navegador.post(
        "/fragmentos/variables/motivo",
        data={"modulo": "graficos", "variables": "Facultad", "grafico": "histograma"},
        headers=HX,
    )
    assert "El histograma exige escala métrica" in analizar(consulta.text).texto()


def test_en_frecuencias_se_eligen_variables_y_en_muestra_no_hacen_falta(
    navegador: TestClient,
) -> None:
    """En el tamaño de muestra, con datos cargados, la zona D no ofrece variables sino el
    formulario del muestreo (CU-07, RF-MUE-09), que calcula en cuanto tiene su margen de error."""
    _, raiz = _zona_d(navegador, modulo="frecuencias", variables="Puntaje")
    assert _casillas(raiz, "variables")["Puntaje"] is True
    assert (_casillas(raiz, "medidas"), _casillas(raiz, "graficos")) == ({}, {})
    _, raiz = _zona_d(navegador, modulo="muestra", variables="Puntaje")
    assert _casillas(raiz, "variables") == {}
    assert _t("variables_muestra") in raiz.texto()
    (margen,) = _control(raiz, "margenError")
    assert nombre_accesible(raiz, margen) == _t("muestra_campo_margen")
    assert _calcular(raiz) == []
    _, raiz = _zona_d(navegador, modulo="muestra", variables="Puntaje", margenError="0.05")
    assert len(_calcular(raiz)) == 1
    # La variable elegida en otro módulo viaja oculta, para no perderla al volver a él.
    (oculta,) = raiz.buscar(lambda n: n.get("name") == "variables")
    assert (oculta.get("type"), oculta.get("value")) == ("hidden", "Puntaje")


def _calcular(raiz: Nodo) -> list[Nodo]:
    return raiz.buscar(
        lambda n: n.etiqueta == "button" and n.get("hx-post") == "/fragmentos/tarjetas"
    )


def _control(raiz: Nodo, nombre: str) -> list[Nodo]:
    return raiz.buscar(lambda n: n.etiqueta in {"input", "select"} and n.get("name") == nombre)


def test_barras_de_una_metrica_piden_aceptar_que_se_agrupe_antes_de_dibujarlas(
    navegador: TestClient,
) -> None:
    """CU-06 2a y Tabla 18 (E-21): la zona D lo pregunta y, hasta aceptarlo, no ofrece calcular."""
    _, raiz = _zona_d(navegador, modulo="graficos", variables="Puntaje", graficos="barras")
    (casilla,) = _control(raiz, "agruparEnIntervalos")
    assert (casilla.get("type"), casilla.get("value"), "checked" in casilla.atributos) == (
        "checkbox",
        "true",
        False,
    )
    assert nombre_accesible(raiz, casilla) == _t("grafico_agrupar")
    ayuda = por_id(raiz, str(casilla.get("aria-describedby")))
    assert ayuda.texto() == _t("grafico_agrupar_ayuda")
    assert _t("grafico_falta_agrupar") in raiz.texto()
    assert _calcular(raiz) == []

    _, raiz = _zona_d(
        navegador,
        modulo="graficos",
        variables="Puntaje",
        graficos="barras",
        agruparEnIntervalos="true",
    )
    (casilla,) = _control(raiz, "agruparEnIntervalos")
    assert "checked" in casilla.atributos
    assert _t("grafico_falta_agrupar") not in raiz.texto()
    assert len(_calcular(raiz)) == 1

    # Con una variable categórica no hay nada que agrupar, y no se pregunta.
    _, raiz = _zona_d(navegador, modulo="graficos", variables="Facultad", graficos="barras")
    assert _control(raiz, "agruparEnIntervalos") == []
    assert len(_calcular(raiz)) == 1


def test_las_lineas_piden_que_ordena_su_eje_y_por_que_variable(navegador: TestClient) -> None:
    """CU-06 3a (E-21): el sistema no elige el orden; ofrece los que admiten todas las variables."""
    _, raiz = _zona_d(navegador, modulo="graficos", variables="Puntaje", graficos="lineas")
    criterios = _control(raiz, "criterioOrden")
    assert [(n.get("type"), n.get("value")) for n in criterios] == [
        ("radio", "indice_fila"),
        ("radio", "variable"),
    ]
    assert [nombre_accesible(raiz, n) for n in criterios] == [
        _t("orden_indice_fila"),
        _t("orden_variable"),
    ]
    (grupo,) = [n for n in criterios[0].ancestros() if n.etiqueta == "fieldset"]
    (leyenda,) = grupo.buscar(lambda n: n.etiqueta == "legend")
    assert leyenda.texto() == _t("grafico_orden_eje")
    assert _t("grafico_falta_orden") in raiz.texto()
    assert (_calcular(raiz), _control(raiz, "variableOrden")) == ([], [])

    _, raiz = _zona_d(
        navegador,
        modulo="graficos",
        variables="Puntaje",
        graficos="lineas",
        criterioOrden="variable",
    )
    (elegido,) = [n for n in _control(raiz, "criterioOrden") if "checked" in n.atributos]
    assert elegido.get("value") == "variable"
    (desplegable,) = _control(raiz, "variableOrden")
    assert nombre_accesible(raiz, desplegable) == _t("grafico_variable_orden")
    # Solo las que tienen un orden con significado: ni Facultad, nominal, ni el identificador.
    assert [
        (n.get("value"), n.texto()) for n in desplegable.buscar(lambda n: n.etiqueta == "option")
    ] == [("", _t("grafico_variable_orden_elija")), ("Puntaje", "Puntaje")]
    assert _t("grafico_falta_variable_orden") in raiz.texto()
    assert _calcular(raiz) == []

    _, raiz = _zona_d(
        navegador,
        modulo="graficos",
        variables="Puntaje",
        graficos="lineas",
        criterioOrden="variable",
        variableOrden="Puntaje",
    )
    (opcion,) = raiz.buscar(lambda n: n.etiqueta == "option" and n.get("value") == "Puntaje")
    assert "selected" in opcion.atributos
    assert len(_calcular(raiz)) == 1


def test_una_consulta_de_algo_que_no_existe_se_rechaza(navegador: TestClient) -> None:
    for parametros in ({"medida": "coeficiente_gini"}, {"grafico": "radar"}, {}):
        respuesta = navegador.post(
            "/fragmentos/variables/motivo",
            data={"modulo": "descriptivos", "variables": "Facultad", **parametros},
            headers=HX,
        )
        assert respuesta.status_code == 422, parametros


# ─────────────────────────────── la zona D sigue a los datos ───────────────────────────────


def test_la_rejilla_avisa_al_selector_cuando_cambian_los_datos_y_solo_entonces(
    navegador: TestClient,
) -> None:
    pantalla = analizar(navegador.get("/").text)
    estado = {
        str(n.get("name")): str(n.get("value") or "")
        for n in por_id(pantalla, "rejilla-estado").buscar(lambda n: n.etiqueta == "input")
    }
    edicion = navegador.post(
        "/fragmentos/rejilla/celda",
        data={**estado, "fila": "1", "columna": "1", "valor": "63"},
        headers=HX,
    )
    assert "datos-cambiados" in edicion.headers["hx-trigger"]
    estado = {
        str(n.get("name")): str(n.get("value") or "")
        for n in por_id(analizar(edicion.text), "rejilla-estado").buscar(
            lambda n: n.etiqueta == "input"
        )
    }
    nada = navegador.post(
        "/fragmentos/rejilla/celda",
        data={**estado, "fila": "1", "columna": "1", "valor": "63"},
        headers=HX,
    )
    assert nada.status_code == 200
    assert "hx-trigger" not in nada.headers


def test_la_pantalla_pinta_la_zona_d_con_las_variables_de_la_sesion(navegador: TestClient) -> None:
    raiz = analizar(navegador.get("/").text)
    contenido = por_id(raiz, "variables-contenido")
    assert contenido.get("hx-trigger") == "datos-cambiados from:body delay:600ms"
    assert _casillas(contenido, "variables") == {"Puntaje": False, "Facultad": False}


# ─────────────────────────────── prueba de normalidad (ERS v1.8) ───────────────────────────────


def test_en_normalidad_una_metrica_ofrece_las_tres_pruebas_con_su_recomendacion(
    navegador: TestClient,
) -> None:
    """Recomendar, no impedir: las tres se ofrecen, cada una dice si el acta la recomienda."""
    _, raiz = _zona_d(navegador, modulo="normalidad", variables="Puntaje")
    assert _casillas(raiz, "pruebas") == {
        "anderson_darling": False,
        "kolmogorov_smirnov": False,
        "shapiro_wilk": False,
    }
    (casilla,) = raiz.buscar(lambda n: n.get("id") == "prueba-shapiro_wilk")
    nota = por_id(raiz, str(casilla.get("aria-describedby")))
    assert nota.texto() == _t("prueba_recomendada_una", n=24)
    assert (_casillas(raiz, "medidas"), _casillas(raiz, "graficos")) == ({}, {})
    assert _calcular(raiz) == []
    _, raiz = _zona_d(navegador, modulo="normalidad", variables="Puntaje", pruebas="shapiro_wilk")
    assert _casillas(raiz, "pruebas")["shapiro_wilk"] is True
    assert len(_calcular(raiz)) == 1


def test_en_normalidad_una_nominal_no_ofrece_pruebas_y_su_consulta_explica_el_motivo(
    navegador: TestClient,
) -> None:
    _, raiz = _zona_d(navegador, modulo="normalidad", variables=["Puntaje", "Facultad"])
    assert _casillas(raiz, "pruebas") == {}
    assert _consultables(raiz, "prueba") == [
        "anderson_darling",
        "kolmogorov_smirnov",
        "shapiro_wilk",
    ]
    consulta = navegador.post(
        "/fragmentos/variables/motivo",
        data={
            "modulo": "normalidad",
            "variables": ["Puntaje", "Facultad"],
            "prueba": "shapiro_wilk",
        },
        headers=HX,
    )
    assert consulta.status_code == 200, consulta.text
    assert "«Facultad» es nominal" in analizar(consulta.text).texto()
