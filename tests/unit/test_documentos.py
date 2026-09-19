"""Modelos de documento de las seis colecciones de la Tabla 22 (E-15, RNF-BDD-03).

Todo documento se valida con su modelo antes de escribirse. Estas pruebas no necesitan la
base de datos: comprueban que un documento imposible no llega a construirse.

Escritas antes que la implementación.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.repositories.documents import (
    AuditEntryDocument,
    CatalogEntryDocument,
    ColumnDocument,
    DatasetDocument,
    RowBlockDocument,
    TutorialContentDocument,
    UserDocument,
)

AHORA = datetime(2026, 9, 14, 10, 0, tzinfo=UTC)
PROPIETARIO = "sesion:" + "a" * 64


def _columna(**cambios: Any) -> dict[str, Any]:
    return {"nombre": "Puntaje", "escala": "metrica", "inferida": True, **cambios}


def _conjunto(**cambios: Any) -> dict[str, Any]:
    return {
        "nombre": "Anexo B.1",
        "origen": "manual",
        "propietario": PROPIETARIO,
        "columnas": [_columna(), _columna(nombre="Facultad", escala="nominal")],
        "nFilas": 24,
        "nBloques": 1,
        "creadoEn": AHORA,
        "modificadoEn": AHORA,
        "expiraEn": AHORA + timedelta(hours=24),
        **cambios,
    }


def test_un_conjunto_valido_se_escribe_con_los_nombres_de_la_tabla_22() -> None:
    documento = DatasetDocument.model_validate(_conjunto())
    escrito = documento.to_mongo()
    # «guardadoDe», desde la corrección del CU-11 en el E-28: nulo en un conjunto de trabajo, y en
    # la copia de los datos de un análisis guardado, el conjunto del que se copió. «guardadoEn», desde
    # WP-B: cuándo lo guardó su dueño con nombre propio (RF-SES-05); nulo en lo demás.
    assert set(escrito) == {
        "tipo", "nombre", "origen", "propietario", "columnas", "nFilas", "nBloques",
        "generacion", "creadoEn", "modificadoEn", "expiraEn", "guardadoDe", "guardadoEn",
    }  # fmt: skip
    assert (escrito["guardadoDe"], escrito["guardadoEn"]) == (None, None)
    assert (escrito["tipo"], escrito["columnas"][1]["escala"]) == ("conjunto", "nominal")
    assert DatasetDocument.from_mongo({"_id": ObjectId(), **escrito}) == documento


@pytest.mark.parametrize(
    "cambios",
    [
        {"columnas": [_columna(), _columna()]},
        {"columnas": []},
        {"propietario": "cualquiera"},
        {"propietario": {"$ne": ""}},
        {"nFilas": -1},
        {"creadoEn": datetime(2026, 9, 14, 10, 0)},
        {"modificadoEn": AHORA - timedelta(seconds=1)},
        {"expiraEn": AHORA},
        {"origen": "xls"},
        {"campoNuevo": 1},
    ],
    ids=[
        "columnas_repetidas", "sin_columnas", "propietario_libre", "propietario_operador",
        "filas_negativas", "fecha_sin_zona", "modificado_antes_de_creado", "caduca_al_modificarse",
        "origen_desconocido", "campo_no_declarado",
    ],
)  # fmt: skip
def test_un_conjunto_imposible_no_se_construye(cambios: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        DatasetDocument.model_validate(_conjunto(**cambios))


def test_la_caducidad_nula_es_la_de_un_conjunto_guardado_por_un_usuario() -> None:
    assert DatasetDocument.model_validate(_conjunto(expiraEn=None)).expires_at is None


def test_un_conjunto_guardado_con_nombre_es_una_copia_que_no_caduca() -> None:
    """RF-SES-05 (WP-B): lo que una cuenta guarda por sí mismo es una copia de los datos de un conjunto
    de trabajo, que la rejilla no edita, y se conserva hasta que su dueño la borre. Un conjunto de
    trabajo, que caduca y se edita, no puede estar guardado con nombre."""
    origen = ObjectId()
    guardado = DatasetDocument.model_validate(
        _conjunto(expiraEn=None, guardadoDe=origen, guardadoEn=AHORA + timedelta(hours=1))
    )
    assert (guardado.saved_from, guardado.saved_at) == (origen, AHORA + timedelta(hours=1))
    assert DatasetDocument.from_mongo(guardado.to_mongo()) == guardado

    for imposible in (
        _conjunto(expiraEn=None, guardadoEn=AHORA),
        _conjunto(guardadoDe=origen, guardadoEn=AHORA),
    ):
        with pytest.raises(ValidationError):
            DatasetDocument.model_validate(imposible)


@pytest.mark.parametrize(
    "cambios",
    [
        {"escala": "ordinal"},
        {"escala": "nominal", "categorias": ["A", "B"]},
        {"escala": "metrica", "identificador": True},
        {"escala": "ordinal", "categorias": ["A", "A"]},
    ],
    ids=["ordinal_sin_orden", "orden_sin_ordinal", "identificador_metrico", "orden_repetido"],
)
def test_una_columna_con_una_tipificacion_incoherente_no_se_construye(
    cambios: dict[str, Any],
) -> None:
    """La misma coherencia que exige el núcleo (``core.scales.Typing``)."""
    with pytest.raises(ValidationError):
        ColumnDocument.model_validate(_columna(**cambios))


def test_un_bloque_de_filas_admite_celdas_de_numero_texto_o_nada() -> None:
    bloque = RowBlockDocument.model_validate(
        {
            "conjuntoId": ObjectId(),
            "propietario": PROPIETARIO,
            "desde": 0,
            "filas": [[62, "Administración"], [74.5, None]],
            "expiraEn": None,
        }
    )
    assert bloque.to_mongo()["tipo"] == "bloque"
    for celda in (True, float("nan"), [1], {"$gt": 0}):
        with pytest.raises(ValidationError):
            RowBlockDocument.model_validate({**bloque.to_mongo(), "filas": [[celda]]})


def test_un_usuario_no_guarda_mas_datos_que_el_correo_y_la_fecha_de_alta() -> None:
    """RF-SES-09: sin nombre, sin cédula, sin teléfono."""
    usuario = {
        "correo": "estudiante@es.uazuay.edu.ec",
        "verificado": False,
        "rol": "usuario",
        "altaEn": AHORA,
    }
    guardado = UserDocument.model_validate(usuario).to_mongo()
    # Lo único personal es el correo y la fecha de alta; lo demás es el enlace pendiente
    # (E-25), que no dice nada de la persona y se borra al usarlo, y la generación de sesión
    # (E-27), un contador que sube al salir para invalidar las cookies anteriores.
    assert {clave: guardado[clave] for clave in usuario} == usuario
    assert set(guardado) - set(usuario) == {
        "testigoVerificacion",
        "verificacionExpira",
        "generacionSesion",
    }
    assert guardado["generacionSesion"] == 0
    assert guardado["testigoVerificacion"] is None
    with pytest.raises(ValidationError):
        UserDocument.model_validate({**usuario, "nombre": "Juan"})
    # Desde la errata E-22 de la ERS v1.6 la cuenta no tiene que ser de la Universidad: se admite
    # cualquier dirección, y lo que no se escribe es lo que no es una dirección.
    UserDocument.model_validate({**usuario, "correo": "alguien@gmail.com"})
    for mal_escrito in ("alguien", "alguien@", "@dominio.com", "alguien@dominio"):
        with pytest.raises(ValidationError):
            UserDocument.model_validate({**usuario, "correo": mal_escrito})


def test_la_auditoria_solo_registra_contenidos_administrativos() -> None:
    """Tabla 22: quién, qué y cuándo, sobre el catálogo y el tutorial; nunca datos analizados.

    Desde el E-28 «quién» es una persona: la cuenta y su correo (decisión 12). Desde la errata
    E-22 de la ERS v1.6 ese correo ya no tiene que ser de la Universidad.
    """
    entrada = {
        "quien": "usuario:" + "b" * 24,
        "correo": "contenidos@uazuay.edu.ec",
        "accion": "modificar",
        "coleccion": "catalogo_estadisticos",
        "clave": "media",
        "cuando": AHORA,
    }
    assert AuditEntryDocument.model_validate(entrada).to_mongo() == entrada
    with pytest.raises(ValidationError):
        AuditEntryDocument.model_validate({**entrada, "coleccion": "conjuntos_datos"})
    AuditEntryDocument.model_validate({**entrada, "correo": "alguien@gmail.com"})
    with pytest.raises(ValidationError):
        AuditEntryDocument.model_validate({**entrada, "correo": "alguien sin arroba"})
    # Las entradas anteriores al E-28 no llevan correo y se siguen leyendo.
    anterior = {clave: valor for clave, valor in entrada.items() if clave != "correo"}
    assert AuditEntryDocument.from_mongo(anterior).email is None


def test_una_entrada_del_catalogo_y_un_contenido_del_tutorial() -> None:
    catalogo = CatalogEntryDocument.model_validate(
        {
            "clave": "media",
            "nombre": "Media aritmética",
            "definicion": "Valor que resultaría si el total se repartiera por igual.",
            "referencia": "Lind, cap. 3.",
            "huellaSemilla": "c" * 64,
            "actualizadoEn": AHORA,
        }
    )
    assert catalogo.to_mongo()["clave"] == "media"
    tutorial = TutorialContentDocument.model_validate(
        {
            "tipo": "glosario",
            "clave": "media",
            "titulo": "Media aritmética",
            "texto": "Suma de los valores dividida entre su número.",
            "version": 1,
            "actualizadoEn": AHORA,
        }
    )
    assert tutorial.to_mongo()["version"] == 1
    with pytest.raises(ValidationError):
        TutorialContentDocument.model_validate({**tutorial.to_mongo(), "version": 0})
