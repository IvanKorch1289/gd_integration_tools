"""Модуль даёт доступ к общему контроллеру backpressure.
:func:`get_streaming_controller` лениво создаёт один на процесс экземпляр
:class:`StreamingBackpressureController` с настройками по умолчанию.
"""

from __future__ import annotations

from src.backend.core.resilience.backpressure.controller import (
    StreamingBackpressureController,
)

# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------

_controller_instance: StreamingBackpressureController | None = None


def get_streaming_controller() -> StreamingBackpressureController:
    """Singleton — один экземпляр StreamingBackpressureController."""
    global _controller_instance
    if _controller_instance is None:
        _controller_instance = StreamingBackpressureController()
    return _controller_instance
