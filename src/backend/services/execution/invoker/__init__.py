"""Предоставляет :class:`Invoker` — единый шлюз запуска action в шести режимах.

Миксины: ``invoke_modes_mixin.py`` (sync, async_api, background),
``deferred_mixin.py`` (streaming, deferred), ``temporal_mixin.py``
(async_queue), ``run_mixin.py`` (каналы ответа, фоновые задачи). Сериализация
запроса и :func:`get_invoker` — ``helpers.py``; enum режимов — ``types.py``.
"""

from __future__ import annotations

from src.backend.services.execution.invoker.helpers import (
    _deserialize_request,
    _is_async_iterator,
    _run_deferred_job,
    _serialize_request,
    get_invoker,
)
from src.backend.services.execution.invoker.invoker import Invoker
from src.backend.services.execution.invoker.types import InvocationMode

__all__ = (
    "InvocationMode",
    "Invoker",
    "_deserialize_request",
    "_is_async_iterator",
    "_run_deferred_job",
    "_serialize_request",
    "get_invoker",
)
