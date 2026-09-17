"""El programador de las copias da señales de vida mientras espera (E-28, RNF-FIA-02).

El servicio ``copias`` pasa casi todo el día dormido hasta la hora de la copia. Antes lo hacía en
un solo sueño de hasta 24 horas, y no había manera de distinguir un programador dormido de uno
colgado, ni de saber si MongoDB le respondería llegada la hora: su comprobación de estado estaba
desactivada. Ahora duerme a tramos y, en cada uno, comprueba MongoDB y deja un latido que lee su
comprobación de estado (``scripts/vigilante.py``).

Escritas antes que la implementación.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from copia_seguridad import beat_copying, beat_waiting, wait_until
from vigilante import HEARTBEAT_SECONDS, Heartbeat, SchedulerState, read_heartbeat

AHORA = 1_800_000_000.0


class _Reloj:
    """Un reloj que solo avanza cuando alguien duerme."""

    def __init__(self, inicio: datetime) -> None:
        self.momento = inicio
        self.esperas: list[float] = []

    def ahora(self) -> datetime:
        return self.momento

    def dormir(self, segundos: float) -> None:
        self.esperas.append(segundos)
        self.momento += timedelta(seconds=segundos)


def test_el_programador_late_a_tramos_mientras_espera_la_siguiente_copia() -> None:
    reloj = _Reloj(datetime(2026, 9, 16, 2, 58, 20, tzinfo=UTC))
    copia = datetime(2026, 9, 16, 3, 0, tzinfo=UTC)
    latidos: list[datetime] = []
    wait_until(copia, lambda: latidos.append(reloj.ahora()), now=reloj.ahora, sleep=reloj.dormir)
    assert reloj.esperas == [HEARTBEAT_SECONDS, HEARTBEAT_SECONDS, HEARTBEAT_SECONDS, 10.0]
    assert latidos[0] == datetime(2026, 9, 16, 2, 58, 20, tzinfo=UTC)
    assert latidos[-1] == copia
    assert len(latidos) == 5


def test_con_la_hora_ya_pasada_no_espera() -> None:
    reloj = _Reloj(datetime(2026, 9, 16, 3, 0, 1, tzinfo=UTC))
    latidos: list[datetime] = []
    wait_until(
        datetime(2026, 9, 16, 3, 0, tzinfo=UTC),
        lambda: latidos.append(reloj.ahora()),
        now=reloj.ahora,
        sleep=reloj.dormir,
    )
    assert reloj.esperas == []
    assert len(latidos) == 1


def test_mientras_espera_el_latido_dice_si_mongodb_le_responde(tmp_path: Path) -> None:
    """RNF-FIA-02: la dependencia de las copias es la base de datos, y se comprueba antes de la
    hora de la copia, no cuando ya no hay remedio."""
    ruta = tmp_path / "latido.json"
    beat_waiting(ruta, since=AHORA - 60, responds=lambda: False, clock=lambda: AHORA)
    assert read_heartbeat(ruta) == Heartbeat(
        moment=AHORA, state=SchedulerState.WAITING, since=AHORA - 60, mongodb=False
    )
    beat_waiting(ruta, since=AHORA - 60, responds=lambda: True, clock=lambda: AHORA + 30)
    latido = read_heartbeat(ruta)
    assert latido is not None and latido.mongodb and latido.moment == AHORA + 30


def test_al_empezar_una_copia_lo_anota_para_que_no_parezca_un_programador_colgado(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "latido.json"
    beat_copying(ruta, clock=lambda: AHORA)
    assert read_heartbeat(ruta) == Heartbeat(
        moment=AHORA, state=SchedulerState.COPYING, since=AHORA, mongodb=True
    )
