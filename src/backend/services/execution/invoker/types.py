"""Определяет перечисление :class:`InvocationMode` — режимы вызова action.

Члены — ``SYNC``, ``ASYNC_API``, ``BACKGROUND``, ``STREAMING``,
``DEFERRED``, ``ASYNC_QUEUE``; значения — те же имена в нижнем регистре.
``Invoker`` ветвится по enum из ``core.interfaces.invoker`` (значения
``async-api`` и ``async-queue``), а не по этому перечислению.
"""

from __future__ import annotations

from enum import StrEnum


class InvocationMode(StrEnum):
    """Режимы вызова через Invoker (decomp + InvocationMode enum defined).

    Атрибуты:
        SYNC: блокирующий вызов через ActionDispatcher.
        ASYNC_API: fire-and-forget, результат публикуется в polling-канал.
        BACKGROUND: fire-and-forget без отслеживания результата.
        STREAMING: action возвращает AsyncIterator.
        DEFERRED: однократный отложенный запуск через APScheduler.
        ASYNC_QUEUE: публикация через Temporal-activity adapter.
    """

    SYNC = "sync"
    ASYNC_API = "async_api"
    BACKGROUND = "background"
    STREAMING = "streaming"
    DEFERRED = "deferred"
    ASYNC_QUEUE = "async_queue"
