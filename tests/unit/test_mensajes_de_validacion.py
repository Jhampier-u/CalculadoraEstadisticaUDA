"""Ningún error de validación que pueda dar una petición cae en el mensaje por defecto.

RF-IUS-07 y RNF-USA-07: cada problema dice su causa y qué hacer. Los mensajes se eligen por el tipo
del problema, en la sección ``[validacion]`` de ``es.toml``, y un tipo sin mensaje propio recibe el
de por defecto, que dice qué hacer pero no la causa concreta. La revisión E-28 encontró uno
alcanzable: un archivo enviado como texto en la importación respondía «El valor no es válido».

Qué tipos puede dar una petición no se adivina: se leen de los esquemas de pydantic de todas las
entradas de todas las rutas —cuerpo, formulario, consulta, ruta, cabeceras y cookies— y de los
campos en JSON que se validan dentro de una ruta, nodo a nodo y con las restricciones que declara
cada nodo. Los validadores escritos a mano solo dan el tipo que les pone ``contract_error``, que
por construcción tiene su mensaje: se comprueba leyendo su código.

Escritas antes que la implementación.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.datastructures import UploadFile
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from app.api import datasets as datasets_api
from app.config import Settings
from app.errors import validation_message
from app.main import create_app
from app.resources import texts
from app.schemas.datasets import uploaded_file

AJUSTES: dict[str, object] = {
    "CE_ENTORNO": "pruebas",
    "CE_HOST": "127.0.0.1",
    "CE_PUERTO": 8000,
    "CE_URL_BASE": "http://localhost:8000",
    "CE_MONGO_URI": "mongodb://mongo.invalid:27017",
    "CE_MONGO_BD": "ce_uda_pruebas",
    "CE_MONGO_USUARIO": "",
    "CE_MONGO_CLAVE": "",
    "CE_MONGO_TIMEOUT_MS": 200,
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

POR_NODO: dict[str, frozenset[str]] = {
    "model": frozenset({"model_type", "model_attributes_type"}),
    "model-fields": frozenset({"missing", "extra_forbidden", "model_attributes_type"}),
    "model-field": frozenset(),
    "default": frozenset(),
    "nullable": frozenset(),
    "definitions": frozenset(),
    "definition-ref": frozenset(),
    # Los errores de una unión son los de sus miembros, que se recorren.
    "union": frozenset(),
    "str": frozenset({"string_type", "string_unicode"}),
    "int": frozenset({"int_type", "int_parsing", "int_parsing_size", "int_from_float", "finite_number"}),
    "float": frozenset({"float_type", "float_parsing", "finite_number"}),
    "bool": frozenset({"bool_type", "bool_parsing"}),
    "enum": frozenset({"enum"}),
    "literal": frozenset({"literal_error"}),
    "list": frozenset({"list_type"}),
    "dict": frozenset({"dict_type"}),
    # Los de los validadores escritos a mano se comprueban en su código.
    "function-after": frozenset(),
    "function-before": frozenset(),
    "function-plain": frozenset(),
    "function-wrap": frozenset(),
}  # fmt: skip
"""Los tipos de error que puede dar cada clase de nodo de pydantic-core, sin sus restricciones."""

POR_RESTRICCION: dict[str, dict[str, str]] = {
    "min_length": {"str": "string_too_short", "list": "too_short", "dict": "too_short"},
    "max_length": {"str": "string_too_long", "list": "too_long", "dict": "too_long"},
    "pattern": {"str": "string_pattern_mismatch"},
    "gt": {"int": "greater_than", "float": "greater_than"},
    "ge": {"int": "greater_than_equal", "float": "greater_than_equal"},
    "lt": {"int": "less_than", "float": "less_than"},
    "le": {"int": "less_than_equal", "float": "less_than_equal"},
    "multiple_of": {"int": "multiple_of", "float": "multiple_of"},
}
"""Los que añade cada restricción declarada, según la clase de nodo que la declara."""

SIEMPRE: frozenset[str] = frozenset({"missing", "json_invalid"})
"""Los que da FastAPI por su cuenta: una entrada obligatoria que falta y un JSON que no se lee."""

CONTEXTO: dict[str, dict[str, object]] = {
    "greater_than": {"gt": 0},
    "greater_than_equal": {"ge": 1},
    "less_than": {"lt": 1},
    "less_than_equal": {"le": 10},
    "multiple_of": {"multiple_of": 2},
    "string_too_short": {"min_length": 1},
    "string_too_long": {"max_length": 200},
    "too_short": {"field_type": "List", "min_length": 1, "actual_length": 0},
    "too_long": {"field_type": "List", "max_length": 10, "actual_length": 11},
    "string_pattern_mismatch": {"pattern": "^[0-9a-f]{24}$"},
    "enum": {"expected": "'metrica', 'ordinal' or 'nominal'"},
    "literal_error": {"expected": "'punto' or 'coma'"},
}
"""El contexto con el que pydantic acompaña a cada tipo que lo lleva: el mensaje lo usa."""

_VALIDADOR_DE_FASTAPI: object = getattr(UploadFile._validate, "__func__", UploadFile._validate)
"""El que valida un ``UploadFile``: responde «value_error» a un texto."""

CAMPOS_EN_JSON: dict[str, TypeAdapter[Any]] = {
    "escalas": datasets_api._IMPORT_SCALES,
    "separadoresDecimales": datasets_api._DECIMAL_SEPARATORS,
}
"""Los campos de un formulario que llevan JSON y se validan dentro de su ruta."""


# ─────────────────────────────── el recorrido ───────────────────────────────


def _aplicacion() -> FastAPI:
    return create_app(Settings.model_validate(AJUSTES), checks=[], prepare_database=False)


def _rutas(rutas: list[Any]) -> Iterator[APIRoute]:
    """Las rutas de la aplicación, también las de los routers incluidos."""
    for ruta in rutas:
        if isinstance(ruta, APIRoute):
            yield ruta
        elif hasattr(ruta, "original_router"):
            yield from _rutas(ruta.original_router.routes)


def _esquemas_de_las_entradas() -> Iterator[tuple[str, Any]]:
    for ruta in _rutas(_aplicacion().routes):
        pendientes = [ruta.dependant]
        while pendientes:
            dependencia = pendientes.pop()
            pendientes.extend(dependencia.dependencies)
            for campo in (
                *dependencia.body_params,
                *dependencia.query_params,
                *dependencia.path_params,
                *dependencia.header_params,
                *dependencia.cookie_params,
            ):
                yield (
                    f"{sorted(ruta.methods or ())} {ruta.path} {campo.alias}",
                    campo._type_adapter.core_schema,
                )
    for nombre, adaptador in CAMPOS_EN_JSON.items():
        yield f"campo en JSON «{nombre}»", adaptador.core_schema


class Recorrido:
    """Lo que dicen los nodos de un esquema: los tipos de error y los validadores escritos a mano."""

    def __init__(self) -> None:
        self.tipos: dict[str, set[str]] = {}
        self.desconocidos: set[str] = set()
        self.validadores: dict[Callable[..., Any], set[str]] = {}
        self.archivos_sin_guarda: set[str] = set()

    def recorrer(self, origen: str, nodo: Any) -> None:
        self._nodo(origen, nodo, {}, set(), None)

    def _anotar(self, tipo: str, origen: str) -> None:
        self.tipos.setdefault(tipo, set()).add(origen)

    def _nodo(
        self, origen: str, nodo: Any, definiciones: dict[str, Any], vistos: set[str], padre: Any
    ) -> None:
        if isinstance(nodo, list):
            for elemento in nodo:
                self._nodo(origen, elemento, definiciones, vistos, padre)
            return
        if not isinstance(nodo, dict):
            return
        if not isinstance(nodo.get("type"), str):
            # Un contenedor de nodos, como los campos de un modelo por su nombre.
            for valor in nodo.values():
                self._nodo(origen, valor, definiciones, vistos, padre)
            return
        clase = nodo["type"]
        if clase not in POR_NODO:
            self.desconocidos.add(f"{clase} en {origen}")
            return
        for tipo in POR_NODO[clase]:
            self._anotar(tipo, origen)
        for restriccion, por_clase in POR_RESTRICCION.items():
            if nodo.get(restriccion) is not None and clase in por_clase:
                self._anotar(por_clase[clase], origen)
        if clase == "definitions":
            for definicion in nodo["definitions"]:
                definiciones[definicion["ref"]] = definicion
        if clase == "definition-ref":
            referencia = nodo["schema_ref"]
            if referencia not in vistos:
                vistos.add(referencia)
                self._nodo(origen, definiciones[referencia], definiciones, vistos, nodo)
            return
        if clase.startswith("function-"):
            funcion = nodo["function"]["function"]
            if getattr(funcion, "__func__", funcion) is _VALIDADOR_DE_FASTAPI:
                # FastAPI responde «value_error» a un archivo que llega como texto: tiene que
                # haberlo rechazado antes el validador propio, con su mensaje.
                guarda = None if padre is None else padre.get("function", {}).get("function")
                if guarda is not uploaded_file:
                    self.archivos_sin_guarda.add(origen)
            else:
                self.validadores.setdefault(funcion, set()).add(origen)
        for clave, valor in nodo.items():
            if clave not in {"metadata", "serialization", "function", "ref", "type"}:
                self._nodo(origen, valor, definiciones, vistos, nodo)


@pytest.fixture(scope="module")
def recorrido() -> Recorrido:
    resultado = Recorrido()
    for origen, esquema in _esquemas_de_las_entradas():
        resultado.recorrer(origen, esquema)
    for tipo in SIEMPRE:
        resultado._anotar(tipo, "FastAPI")
    return resultado


# ─────────────────────────────── las pruebas ───────────────────────────────


def test_el_recorrido_conoce_todos_los_nodos_de_los_esquemas(recorrido: Recorrido) -> None:
    """Un nodo nuevo, sin clasificar, podría dar un tipo sin mensaje: hay que decir cuáles da."""
    assert recorrido.desconocidos == set()
    # Que la prueba recorre de verdad: estos tipos salen de los esquemas de la Tabla 14.
    assert {"string_pattern_mismatch", "less_than_equal", "enum", "too_short"} <= set(
        recorrido.tipos
    )


def test_cada_tipo_de_error_alcanzable_tiene_su_mensaje(recorrido: Recorrido) -> None:
    mensajes = texts()["validacion"]
    sin_mensaje = {
        tipo: sorted(origenes)[:3]
        for tipo, origenes in recorrido.tipos.items()
        if tipo not in mensajes
    }
    assert sin_mensaje == {}
    por_defecto = mensajes["por_defecto"]
    genericos = [
        tipo
        for tipo in recorrido.tipos
        if validation_message({"type": tipo, "ctx": CONTEXTO.get(tipo, {})}) == por_defecto
    ]
    assert genericos == []


def _lanzamientos(funcion: Callable[..., Any]) -> list[str]:
    """Lo que lanza una función que no es un error del contrato, y sus ``assert``."""
    arbol = ast.parse(textwrap.dedent(inspect.getsource(funcion)))
    problemas: list[str] = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Assert):
            problemas.append(f"assert en la línea {nodo.lineno}")
        if isinstance(nodo, ast.Raise) and nodo.exc is not None:
            llamada = nodo.exc
            nombre = (
                llamada.func.id
                if isinstance(llamada, ast.Call) and isinstance(llamada.func, ast.Name)
                else None
            )
            if nombre != "contract_error":
                problemas.append(f"raise {ast.unparse(llamada)}")
    return problemas


def _llamadas_del_modulo(funcion: Callable[..., Any]) -> Iterator[Callable[..., Any]]:
    """Las funciones de su mismo módulo a las que llama por su nombre: también pueden lanzar."""
    modulo = inspect.getmodule(funcion)
    arbol = ast.parse(textwrap.dedent(inspect.getsource(funcion)))
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name):
            llamada = getattr(modulo, nodo.func.id, None)
            if inspect.isfunction(llamada) and llamada.__module__ == funcion.__module__:
                yield llamada


def test_los_validadores_escritos_a_mano_solo_dan_errores_del_contrato(
    recorrido: Recorrido,
) -> None:
    """Un ``ValueError`` o un ``assert`` en un validador dan «value_error» o «assertion_error», que
    no dicen nada al usuario. Los validadores lanzan ``contract_error``, con tipo y mensaje propios."""
    assert recorrido.validadores, "el recorrido no ha encontrado ningún validador"
    problemas: dict[str, list[str]] = {}
    for funcion in recorrido.validadores:
        propia = getattr(funcion, "__func__", funcion)
        assert propia.__module__.startswith("app."), propia
        for revisada in (propia, *_llamadas_del_modulo(propia)):
            if lanzados := _lanzamientos(revisada):
                problemas[f"{revisada.__module__}.{revisada.__qualname__}"] = lanzados
    assert problemas == {}


def test_un_archivo_que_llega_como_texto_lo_rechaza_el_validador_propio(
    recorrido: Recorrido,
) -> None:
    assert recorrido.archivos_sin_guarda == set()


def test_el_mensaje_por_defecto_dice_que_hacer() -> None:
    """Por si llega un tipo nuevo antes que su mensaje: al menos, dónde se consulta qué admite."""
    por_defecto = texts()["validacion"]["por_defecto"]
    assert por_defecto != "El valor no es válido."
    assert "/api/v1/docs" in por_defecto
