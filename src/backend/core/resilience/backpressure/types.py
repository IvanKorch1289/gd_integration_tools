"""Модуль задаёт базовые типы подсистемы backpressure.
:class:`ConsumerControlProtocol` — контракт потребителя с асинхронными
``pause()``/``resume()``. :class:`BackpressureState` хранит размер и предел
очереди, флаг ``is_paused`` и время последнего переключения; свойство
``utilization`` возвращает отношение ``queue_size`` к ``queue_limit``.
Оба типа используются контроллером из ``controller.py``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol

# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class ConsumerControlProtocol(Protocol):
    """Контракт для consumer'ов с pause/resume.

    Реализуется FastStream Kafka subscriber'ом, kafka-python consumer'ом,
    aiokafka и т.п. — Protocol-only, реальные адаптеры.
    """

    async def pause(self) -> None:
        """Приостановить consumer (не fetch новые сообщения)."""
        ...

    async def resume(self) -> None:
        """Возобновить consumer."""
        ...


@dataclass
class BackpressureState:
    """Текущее состояние backpressure.

    Attributes:
        queue_size: Размер in-flight очереди обработки.
        queue_limit: Максимально допустимый размер очереди.
        is_paused: Текущее состояние pause/resume.
        last_state_change_at: Время последнего изменения is_paused (monotonic).

    """

    queue_size: int = 0
    queue_limit: int = 1000
    is_paused: bool = False
    last_state_change_at: float = field(default_factory=time.monotonic)

    @property
    def utilization(self) -> float:
        """Текущая загрузка очереди в долях (0.0 - 1.0+)."""
        if self.queue_limit <= 0:
            return 0.0
        return self.queue_size / self.queue_limit
