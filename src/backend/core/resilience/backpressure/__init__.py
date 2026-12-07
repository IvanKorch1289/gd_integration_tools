"""Пакет реализует backpressure для потоковых потребителей и адаптивные лимиты.
:class:`StreamingBackpressureController` ставит потребителей на паузу при
заполнении очереди выше high-watermark и возобновляет ниже low-watermark;
``get_streaming_controller`` возвращает его синглтон, а ``AdaptiveBulkhead``
подстраивает число одновременных слотов. :class:`AdaptiveStreamReader` меняет
размер батча ``XREAD``; контракт потребителя и состояние — в ``types.py``.
"""

from __future__ import annotations

from src.backend.core.resilience.backpressure.bulkhead import AdaptiveBulkhead
from src.backend.core.resilience.backpressure.controller import (
    StreamingBackpressureController,
)
from src.backend.core.resilience.backpressure.helpers import get_streaming_controller
from src.backend.core.resilience.backpressure.stream_reader import AdaptiveStreamReader
from src.backend.core.resilience.backpressure.types import (
    BackpressureState,
    ConsumerControlProtocol,
)

__all__ = (
    "AdaptiveBulkhead",
    "AdaptiveStreamReader",
    "BackpressureState",
    "ConsumerControlProtocol",
    "StreamingBackpressureController",
    "get_streaming_controller",
)
