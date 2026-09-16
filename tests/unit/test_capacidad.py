"""El presupuesto de memoria del trabajo pesado (RNF-REN-04, medida de rendimiento).

Medido con el despliegue de la Tabla 25: con 20 importaciones de 10 MB a la vez, la aplicación
se quedaba sin memoria, el núcleo la mataba y fallaban todas; con 20 exportaciones a PDF, morían
los procesos de Chromium. RNF-REN-04 pide que nunca se agote la memoria del servidor.

El presupuesto reparte una cantidad fija de memoria entre las peticiones que trabajan con muchos
datos. Lo que no cabe espera su turno, por orden de llegada; quien no consigue memoria a tiempo
recibe una negativa explicada, y la memoria reservada se devuelve siempre, también si el trabajo
falla o la petición se cancela.

Escritas antes que la implementación.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.capacity import (
    DEFAULT_BUDGET,
    MIB,
    MINIMUM_BUDGET,
    RESERVED_OUTSIDE_BUDGET,
    MemoryBudget,
    RequestReservations,
    ServerBusyError,
    budget_for,
    container_memory_limit,
    request_reservations,
    reserve_memory,
)


def test_una_reserva_que_cabe_entra_sin_esperar() -> None:
    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        async with presupuesto.reserve(60):
            return presupuesto.available

    assert asyncio.run(probar()) == 40


def test_una_reserva_que_no_cabe_espera_a_que_se_devuelva_memoria() -> None:
    async def probar() -> list[str]:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        sucesos: list[str] = []
        liberar = asyncio.Event()

        async def primera() -> None:
            async with presupuesto.reserve(60):
                sucesos.append("primera entra")
                await liberar.wait()
                sucesos.append("primera sale")

        async def segunda() -> None:
            async with presupuesto.reserve(60):
                sucesos.append("segunda entra")

        tarea = asyncio.ensure_future(primera())
        await asyncio.sleep(0)
        espera = asyncio.ensure_future(segunda())
        await asyncio.sleep(0.01)
        sucesos.append("segunda sigue esperando")
        liberar.set()
        await asyncio.gather(tarea, espera)
        return sucesos

    assert asyncio.run(probar()) == [
        "primera entra",
        "segunda sigue esperando",
        "primera sale",
        "segunda entra",
    ]


def test_las_reservas_se_atienden_por_orden_de_llegada() -> None:
    """Una reserva pequeña no adelanta a una grande que ya esperaba: si no, una importación
    grande podría no entrar nunca mientras sigan llegando cálculos pequeños."""

    async def probar() -> list[str]:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        entradas: list[str] = []
        liberar = asyncio.Event()

        async def ocupa() -> None:
            async with presupuesto.reserve(80):
                await liberar.wait()

        async def pide(nombre: str, cantidad: int) -> None:
            async with presupuesto.reserve(cantidad):
                entradas.append(nombre)

        ocupada = asyncio.ensure_future(ocupa())
        await asyncio.sleep(0)
        grande = asyncio.ensure_future(pide("grande", 50))
        await asyncio.sleep(0)
        pequena = asyncio.ensure_future(pide("pequeña", 10))
        await asyncio.sleep(0.01)
        assert entradas == [], "la pequeña ha adelantado a la grande"
        liberar.set()
        await asyncio.gather(ocupada, grande, pequena)
        return entradas

    assert asyncio.run(probar()) == ["grande", "pequeña"]


def test_una_reserva_mayor_que_el_presupuesto_espera_a_tenerlo_entero() -> None:
    """Se admite, pero sola: un conjunto de datos muy grande no se rechaza por ser grande."""

    async def probar() -> tuple[int, int]:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        async with presupuesto.reserve(250):
            durante = presupuesto.available
        return durante, presupuesto.available

    assert asyncio.run(probar()) == (0, 100)


def test_quien_no_consigue_memoria_a_tiempo_recibe_servidor_ocupado() -> None:
    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=0.05)
        liberar = asyncio.Event()

        async def ocupa() -> None:
            async with presupuesto.reserve(100):
                await liberar.wait()

        ocupada = asyncio.ensure_future(ocupa())
        await asyncio.sleep(0)
        with pytest.raises(ServerBusyError):
            async with presupuesto.reserve(10):
                pass
        liberar.set()
        await ocupada
        # La espera fallida no se ha quedado con nada, ni en la cuenta ni en la cola.
        async with presupuesto.reserve(100):
            return presupuesto.available

    assert asyncio.run(probar()) == 0


def test_una_espera_cancelada_no_se_queda_con_memoria() -> None:
    """La petición que se va mientras espera: su sitio en la cola no bloquea a las siguientes."""

    async def probar() -> list[str]:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        entradas: list[str] = []
        liberar = asyncio.Event()

        async def ocupa() -> None:
            async with presupuesto.reserve(100):
                await liberar.wait()

        async def pide(nombre: str, cantidad: int) -> None:
            async with presupuesto.reserve(cantidad):
                entradas.append(nombre)

        ocupada = asyncio.ensure_future(ocupa())
        await asyncio.sleep(0)
        cancelada = asyncio.ensure_future(pide("cancelada", 90))
        await asyncio.sleep(0)
        siguiente = asyncio.ensure_future(pide("siguiente", 90))
        await asyncio.sleep(0)
        cancelada.cancel()
        liberar.set()
        await asyncio.gather(ocupada, siguiente)
        with pytest.raises(asyncio.CancelledError):
            await cancelada
        return [*entradas, str(presupuesto.available)]

    assert asyncio.run(probar()) == ["siguiente", "100"]


def test_la_memoria_se_devuelve_aunque_el_trabajo_falle() -> None:
    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        with pytest.raises(ValueError, match="el cálculo ha fallado"):
            async with presupuesto.reserve(70):
                raise ValueError("el cálculo ha fallado")
        return presupuesto.available

    assert asyncio.run(probar()) == 100


@pytest.mark.parametrize("cantidad", [0, -5])
def test_una_reserva_vacia_no_espera_ni_descuenta(cantidad: int) -> None:
    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=0.01)
        async with presupuesto.reserve(100), presupuesto.reserve(cantidad):
            return presupuesto.available

    assert asyncio.run(probar()) == 0


# ─────────────────────────────── lo que reserva cada petición ───────────────────────────────


def test_una_peticion_solo_espera_en_su_primera_reserva() -> None:
    """Las siguientes se anotan sin esperar, aunque no quepan. Si esperaran, dos peticiones que
    ya tienen memoria y piden un poco más podrían quedarse esperándose la una a la otra."""

    async def probar() -> list[int]:
        presupuesto = MemoryBudget(100, wait_seconds=0.05)
        reservas = RequestReservations(presupuesto)
        await reservas.reserve(80)
        await reservas.reserve(50)
        durante = presupuesto.available
        await reservas.release()
        return [durante, presupuesto.available]

    assert asyncio.run(probar()) == [-30, 100]


def test_lo_anotado_de_mas_retrasa_a_las_peticiones_nuevas() -> None:
    async def probar() -> None:
        presupuesto = MemoryBudget(100, wait_seconds=0.05)
        ocupa = RequestReservations(presupuesto)
        await ocupa.reserve(80)
        await ocupa.reserve(50)
        nueva = RequestReservations(presupuesto)
        with pytest.raises(ServerBusyError):
            await nueva.reserve(10)
        await ocupa.release()
        await nueva.reserve(100)
        await nueva.release()

    asyncio.run(probar())


def test_una_peticion_paciente_espera_su_turno_sin_limite() -> None:
    """Las de la pantalla: quien está delante prefiere esperar a que se libere memoria antes que
    leer un error. Lo que espera no ha cargado nada todavía, así que la memoria sigue a salvo."""

    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=0.01)
        ocupa = RequestReservations(presupuesto)
        await ocupa.reserve(100)
        paciente = RequestReservations(presupuesto, patient=True)
        espera = asyncio.ensure_future(paciente.reserve(60))
        await asyncio.sleep(0.05)
        assert not espera.done(), "la petición paciente ha dejado de esperar"
        await ocupa.release()
        await espera
        durante = presupuesto.available
        await paciente.release()
        return durante

    assert asyncio.run(probar()) == 40


def test_reservar_dentro_de_una_peticion_usa_sus_reservas() -> None:
    async def probar() -> list[int]:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        async with request_reservations(presupuesto):
            await reserve_memory(30)
            await reserve_memory(20)
            durante = presupuesto.available
        return [durante, presupuesto.available]

    assert asyncio.run(probar()) == [50, 100]


def test_fuera_de_una_peticion_reservar_no_hace_nada() -> None:
    """Las pruebas y los scripts de operación usan los mismos servicios sin presupuesto."""

    async def probar() -> None:
        await reserve_memory(10**12)

    asyncio.run(probar())


def test_lo_reservado_se_devuelve_aunque_la_peticion_falle() -> None:
    async def probar() -> int:
        presupuesto = MemoryBudget(100, wait_seconds=1)
        with pytest.raises(RuntimeError, match="la ruta ha fallado"):
            async with request_reservations(presupuesto):
                await reserve_memory(60)
                raise RuntimeError("la ruta ha fallado")
        return presupuesto.available

    assert asyncio.run(probar()) == 100


# ─────────────────────────────── de cuánta memoria se dispone ───────────────────────────────


def _grupo_de_control(tmp_path: Path, **archivos: str) -> Path:
    for nombre, contenido in archivos.items():
        ruta = tmp_path / nombre.replace("__", "/")
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="ascii")
    return tmp_path


def test_el_limite_del_contenedor_sale_de_su_grupo_de_control(tmp_path: Path) -> None:
    raiz = _grupo_de_control(tmp_path, **{"memory.max": "1073741824\n"})
    assert container_memory_limit(raiz) == 1024 * MIB


@pytest.mark.parametrize(
    "archivos",
    [
        {"memory.max": "max\n"},
        {},
        {"memory.max": "ilimitado\n"},
        # cgroup v1 sin límite: un número enorme, del orden de 2^63.
        {"memory__memory.limit_in_bytes": "9223372036854771712\n"},
    ],
)
def test_sin_limite_conocido_no_hay_limite(tmp_path: Path, archivos: dict[str, str]) -> None:
    assert container_memory_limit(_grupo_de_control(tmp_path, **archivos)) is None


def test_el_limite_de_cgroup_v1_tambien_se_lee(tmp_path: Path) -> None:
    raiz = _grupo_de_control(tmp_path, **{"memory__memory.limit_in_bytes": "2147483648\n"})
    assert container_memory_limit(raiz) == 2048 * MIB


def test_el_presupuesto_es_el_limite_menos_lo_que_ocupan_chromium_y_la_aplicacion() -> None:
    """Medido con la Tabla 25: la aplicación ocupa unos 110 MB en reposo y hasta 240 MB tras
    exportar, y Chromium, que recoge su basura tras cada dibujo, hasta 420 MB mientras dibuja los
    gráficos de un PDF. Con 1 GB quedan algo menos de 400 MB para el trabajo pesado."""
    assert budget_for(1024 * MIB) == 1024 * MIB - RESERVED_OUTSIDE_BUDGET
    assert 350 * MIB <= budget_for(1024 * MIB) <= 400 * MIB
    assert budget_for(4096 * MIB) == 4096 * MIB - RESERVED_OUTSIDE_BUDGET


def test_con_poca_memoria_el_presupuesto_no_baja_del_minimo() -> None:
    assert budget_for(256 * MIB) == MINIMUM_BUDGET


def test_sin_limite_el_presupuesto_es_el_de_por_defecto() -> None:
    assert budget_for(None) == DEFAULT_BUDGET
