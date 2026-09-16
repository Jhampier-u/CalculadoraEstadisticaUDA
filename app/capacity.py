"""La memoria para el trabajo pesado: cuánto se atiende a la vez (RNF-REN-04, RNF-REN-05).

Medido con el despliegue de la Tabla 25 (1 GB para la aplicación, Chromium incluido): con 20
importaciones de 10 MB a la vez, la aplicación se quedaba sin memoria, el núcleo la mataba y
fallaban todas; con 20 exportaciones a PDF, morían los procesos de Chromium. RNF-REN-04 pide que
superados los límites se rechace con un mensaje explícito y que nunca se agote la memoria.

:class:`MemoryBudget` reparte una cantidad fija de memoria entre las peticiones que trabajan con
muchos datos, según lo que cada una va a ocupar:

- **Lo que no cabe, espera.** Por orden de llegada: una reserva pequeña no adelanta a una grande
  que ya esperaba, o una importación grande podría no entrar nunca.
- **La espera tiene límite.** Quien no consigue memoria a tiempo recibe :class:`ServerBusyError`,
  que la aplicación convierte en una negativa explicada, en vez de esperar sin fin.
- **Lo que no cabe entero se admite solo.** Una reserva mayor que el presupuesto espera a tenerlo
  todo: un conjunto muy grande no se rechaza por serlo, se atiende sin nada al lado.
- **La memoria se devuelve siempre**, también si el trabajo falla o la petición se cancela.

Cada petición lleva sus reservas (:class:`RequestReservations`), y los servicios reservan con
:func:`reserve_memory` antes de cargar lo que ocupa: la importación de un archivo, un conjunto de
datos, las imágenes de un PDF. Solo la primera reserva de una petición espera; las siguientes se
anotan sin esperar, porque si esperaran, dos peticiones que ya tienen memoria y piden un poco más
podrían quedarse esperándose la una a la otra. Fuera de una petición —en las pruebas o en los
scripts de operación— reservar no hace nada.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Final

__all__ = [
    "BUSY_WAIT_SECONDS",
    "DEFAULT_BUDGET",
    "GIL_SWITCH_SECONDS",
    "LARGE_BODY",
    "MIB",
    "MINIMUM_BUDGET",
    "PDF_PICTURE_BYTES",
    "RESERVED_OUTSIDE_BUDGET",
    "MemoryBudget",
    "RequestReservations",
    "ServerBusyError",
    "body_memory",
    "budget_for",
    "container_memory_limit",
    "dataset_memory",
    "import_memory",
    "request_reservations",
    "reserve_memory",
]

MIB: Final = 1024 * 1024

GIL_SWITCH_SECONDS: Final = 0.001
"""Cada cuánto suelta el GIL un hilo que calcula, para que el bucle de eventos lo tome (RNF-REN-06).

Python lo suelta cada 5 ms. Con los cálculos en hilos, cada paso del bucle de eventos esperaba
ese tiempo tras cada uno: medido con 20 usuarios en sesión, el cálculo del tamaño de muestra, 1 ms
en la aplicación, tardaba 86 ms en el servidor.
"""

RESERVED_OUTSIDE_BUDGET: Final = 640 * MIB
"""Lo que el presupuesto deja fuera del límite del contenedor, medido con la Tabla 25.

La aplicación ocupa unos 110 MB en reposo y hasta 240 MB tras exportar, porque no devuelve al
sistema toda la memoria que libera. Chromium, que recoge su basura tras cada dibujo
(:mod:`app.services.chart_images`), se queda en unos 330 MB y llega a 420 mientras dibuja los
gráficos de un PDF. Lo demás es margen para lo que ninguna estimación recoge.
"""

MINIMUM_BUDGET: Final = 128 * MIB
DEFAULT_BUDGET: Final = 1024 * MIB
"""Sin límite de memoria conocido, como en la máquina de desarrollo."""

_CGROUP_ROOT: Final = Path("/sys/fs/cgroup")
_UNLIMITED: Final = 2**62
"""cgroup v1 escribe «sin límite» como un número del orden de 2^63."""


class ServerBusyError(RuntimeError):
    """No ha habido memoria libre a tiempo para empezar el trabajo."""


def container_memory_limit(root: Path = _CGROUP_ROOT) -> int | None:
    """El límite de memoria del contenedor, en bytes, o ``None`` si no tiene o no se sabe."""
    for candidate in (root / "memory.max", root / "memory" / "memory.limit_in_bytes"):
        try:
            content = candidate.read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if content.isdigit() and int(content) < _UNLIMITED:
            return int(content)
        return None
    return None


def budget_for(limit: int | None) -> int:
    """La memoria para el trabajo pesado con ese límite de contenedor."""
    if limit is None:
        return DEFAULT_BUDGET
    return max(MINIMUM_BUDGET, limit - RESERVED_OUTSIDE_BUDGET)


# ─────────────────────────────── lo que ocupa cada trabajo ───────────────────────────────
#
# Estimaciones calibradas con el despliegue de la Tabla 25, midiendo el pico de memoria del
# proceso con cada operación sola y la aplicación recién arrancada (medida de rendimiento). Son
# del código de hoy: si una optimización cambia lo que ocupa una operación, se vuelven a medir.

BUSY_WAIT_SECONDS: Final = 60
"""Lo que una petición espera memoria antes de recibir la negativa."""

LARGE_BODY: Final = 1 * MIB
"""Desde este tamaño, un envío espera memoria antes de leerse."""

BODY_BYTES_PER_BYTE: Final = 45
"""Un conjunto en JSON: 100 000 × 50 respuestas de 1 a 5 (9,7 MB) subieron 415 MB, y 100 000 ×
50 decimales (24 MB), 605 MB."""

IMPORT_PREVIEW_BYTES_PER_BYTE: Final = 17
"""Leer un archivo de 10 MB para su vista previa subió 164 MB, y uno de 100 000 × 50, 149 MB."""

IMPORT_CONFIRM_BYTES_PER_BYTE: Final = 35
"""Confirmar la importación de 10 MB, que además tipifica y guarda las columnas, subió 324 MB, y
la de 100 000 × 50, 343 MB."""

CELL_BYTES: Final = 60
"""Por celda de un conjunto guardado que se carga: entre 24 y 57 bytes, según lo que haya."""

LARGE_DATASET_CELLS: Final = 100_000
"""Un conjunto menor no reserva: sus pocos megabytes no ponen en riesgo la memoria."""

PDF_PICTURE_BYTES: Final = 80 * MIB
"""Escribir un PDF con gráficos, que descomprime sus imágenes de una en una: lo mismo con uno que
con cinco (54 y 56 MB fuera del contenedor). El PDF de 10 resultados y 5 gráficos subió 78 MB."""


def body_memory(size: int) -> int:
    """Lo que ocupa en memoria un envío de ``size`` bytes con datos, al leerlo."""
    return size * BODY_BYTES_PER_BYTE


def import_memory(size: int, *, confirm: bool) -> int:
    """Lo que ocupa importar un archivo de ``size`` bytes: solo leerlo, o también confirmarlo."""
    factor = IMPORT_CONFIRM_BYTES_PER_BYTE if confirm else IMPORT_PREVIEW_BYTES_PER_BYTE
    return size * factor


def dataset_memory(rows: int, columns: int) -> int:
    """Lo que ocupa cargar un conjunto guardado; nada si es pequeño."""
    cells = rows * columns
    return cells * CELL_BYTES if cells >= LARGE_DATASET_CELLS else 0


@dataclass(slots=True)
class _Waiter:
    amount: int
    granted: asyncio.Future[None]


class MemoryBudget:
    """Una cantidad de memoria que se reserva antes de trabajar y se devuelve al terminar.

    Las cantidades son bytes estimados. No se mide la memoria real: se decide, antes de
    ocuparla, si hay sitio para lo que una petición va a ocupar.
    """

    def __init__(self, total: int, *, wait_seconds: float) -> None:
        if total <= 0:
            raise ValueError("el presupuesto de memoria tiene que ser positivo")
        self.total = total
        self.available = total
        self.wait_seconds = wait_seconds
        self._queue: deque[_Waiter] = deque()

    @asynccontextmanager
    async def reserve(self, amount: int) -> AsyncIterator[None]:
        """Reserva ``amount`` bytes mientras dura el bloque.

        Raises:
            ServerBusyError: si no hay memoria libre antes de ``wait_seconds``.
        """
        granted = await self.acquire(amount)
        try:
            yield
        finally:
            self.give_back(granted)

    async def acquire(self, amount: int, *, patient: bool = False) -> int:
        """Espera a que haya ``amount`` bytes libres y los descuenta; devuelve lo descontado.

        Con ``patient``, espera lo que haga falta.

        Raises:
            ServerBusyError: si no es paciente y no hay memoria libre antes de ``wait_seconds``.
        """
        amount = min(max(amount, 0), self.total)
        if amount:
            await self._acquire(amount, None if patient else self.wait_seconds)
        return amount

    def borrow(self, amount: int) -> None:
        """Descuenta ``amount`` bytes sin esperar, aunque no quepan: las reservas nuevas esperan
        a que se devuelvan."""
        self.available -= max(amount, 0)

    def give_back(self, amount: int) -> None:
        """Devuelve lo descontado y deja pasar a quien esperaba, por orden de llegada."""
        if amount > 0:
            self.available += amount
            self._grant()

    async def _acquire(self, amount: int, wait_seconds: float | None) -> None:
        if not self._queue and amount <= self.available:
            self.available -= amount
            return
        waiter = _Waiter(amount, asyncio.get_running_loop().create_future())
        self._queue.append(waiter)
        try:
            async with asyncio.timeout(wait_seconds):
                await waiter.granted
        except BaseException as error:
            if waiter.granted.done() and not waiter.granted.cancelled():
                # Se le concedió en el mismo instante en que dejaba de esperar: la devuelve.
                self.available += amount
            else:
                waiter.granted.cancel()
                self._queue.remove(waiter)
            self._grant()
            if isinstance(error, TimeoutError):
                raise ServerBusyError("no hay memoria libre para empezar el trabajo") from None
            raise

    def _grant(self) -> None:
        while self._queue and self._queue[0].amount <= self.available:
            waiter = self._queue.popleft()
            if waiter.granted.done():
                continue
            self.available -= waiter.amount
            waiter.granted.set_result(None)


# ─────────────────────────────── lo que reserva cada petición ───────────────────────────────


class RequestReservations:
    """Lo que ha reservado una petición, que se devuelve entero al terminarla.

    Una petición ``patient`` espera memoria sin límite: las de la pantalla, porque sus fragmentos
    no saben enseñar una negativa en JSON y quien está delante prefiere esperar a leer un error.
    """

    def __init__(self, budget: MemoryBudget, *, patient: bool = False) -> None:
        self._budget = budget
        self._patient = patient
        self._held = 0
        self._admitted = False

    async def reserve(self, amount: int) -> None:
        """Solo la primera reserva espera turno; las siguientes se anotan sin esperar.

        Raises:
            ServerBusyError: si la primera no consigue memoria a tiempo.
        """
        if amount <= 0:
            return
        if self._admitted:
            self._budget.borrow(amount)
            self._held += amount
            return
        self._held += await self._budget.acquire(amount, patient=self._patient)
        self._admitted = True

    async def release(self) -> None:
        held, self._held = self._held, 0
        self._budget.give_back(held)


_current: ContextVar[RequestReservations | None] = ContextVar("reservas_de_memoria", default=None)


@asynccontextmanager
async def request_reservations(
    budget: MemoryBudget, *, patient: bool = False
) -> AsyncIterator[RequestReservations]:
    """Las reservas de la petición en curso, que se devuelven al salir del bloque."""
    reservations = RequestReservations(budget, patient=patient)
    token = _current.set(reservations)
    try:
        yield reservations
    finally:
        _current.reset(token)
        await reservations.release()


async def reserve_memory(amount: int) -> None:
    """Reserva memoria para lo que queda de la petición en curso; fuera de una, no hace nada.

    Raises:
        ServerBusyError: si es la primera reserva de la petición y no hay memoria a tiempo.
    """
    reservations = _current.get()
    if reservations is not None:
        await reservations.reserve(amount)
