"""Пакет ``HttpClient`` — асинхронный HTTP-клиент на httpx с retry и breaker.
``HttpClient`` собирается из миксинов: ``session_mixin`` (``AsyncClient``),
``prep_mixin``, ``request_mixin`` (``make_request``: tenacity retry и
circuit breaker), ``observability_mixin`` (логи, метрики); ``base.py`` —
``FilePart`` и абстрактный ``BaseHttpClient``; ``factory.py`` —
``get_http_client()`` и ``get_http_client_dependency()``.
"""

from __future__ import annotations

import asyncio
import threading
import weakref
from typing import TYPE_CHECKING as TYPE_CHECKING
from typing import Any as Any

import httpx

from src.backend.core.config.settings import settings as settings
from src.backend.core.logging import get_logger as get_logger
from src.backend.infrastructure.clients.transport.http.base import (
    BaseHttpClient,
    FilePart,
)
from src.backend.infrastructure.clients.transport.http.factory import (
    get_http_client,
    get_http_client_dependency,
)
from src.backend.infrastructure.clients.transport.http.observability_mixin import (
    ObservabilityMixin,  # MRO
)
from src.backend.infrastructure.clients.transport.http.prep_mixin import (
    PrepMixin,  # MRO
)
from src.backend.infrastructure.clients.transport.http.request_mixin import (
    RequestMixin,  # MRO
)
from src.backend.infrastructure.clients.transport.http.session_mixin import (
    SessionMixin,  # MRO
)

__all__ = (
    "BaseHttpClient",
    "FilePart",
    "HttpClient",
    "get_http_client",
    "get_http_client_dependency",
)


class _LoopContext:
    """Loop-привязанное состояние синглтона ``HttpClient``.

    httpcore (anyio-backend) биндит ``read_event`` TCP-соединений к loop
    создания, а ``asyncio.Lock`` — к loop первого acquire: один клиент/lock
    не может обслуживать два event loop'а (KNOWN_ISSUES 2026-12-09 —
    loop-гонка skb_mock_e2e). Каждый loop получает собственный контекст
    lazily; ключ — слабая ссылка, мёртвый loop не удерживается, его контекст
    (и клиент) освобождается GC-сокетом.
    """

    __slots__ = ("client", "purger_task", "session_lock")

    def __init__(self) -> None:
        self.client: httpx.AsyncClient | None = None
        self.purger_task: asyncio.Task | None = None
        self.session_lock = asyncio.Lock()


class HttpClient(SessionMixin, PrepMixin, RequestMixin, ObservabilityMixin):
    """HTTP client (4 mixins = 15 methods + 2 core).

    MRO: PrepMixin ДО RequestMixin, чтобы concrete ``_prepare_request_kwargs``
    брался из PrepMixin, а Protocol в RequestMixin/ObservabilityMixin оставался
    structural shape (без конфликта signature).
    """

    __slots__ = (
        "_contexts",
        "_contexts_guard",
        "_metrics_lock",
        "active_requests",
        "circuit_breaker",
        "last_activity",
        "logger",
        "metrics",
        "settings",
    )

    def __init__(self) -> None:

        self.settings = settings.http_base_settings
        self.logger = get_logger("request")

        self.last_activity: float = 0.0
        self.active_requests: int = 0
        # threading.Lock вместо asyncio.Lock: критические секции короткие,
        # без await внутри, и не привязаны к event loop (см. _LoopContext)
        self._metrics_lock = threading.Lock()
        self._contexts_guard = threading.Lock()
        self._contexts: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, _LoopContext
        ] = weakref.WeakKeyDictionary()

        self.metrics: dict[str, Any] = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "average_response_time": 0.0,
        }

        from src.backend.core.resilience.breaker import (
            BreakerSpec,
            get_breaker_registry,
        )

        self.circuit_breaker = get_breaker_registry().get_or_create(
            "http_client",
            BreakerSpec(
                failure_threshold=self.settings.circuit_breaker_max_failures,
                recovery_timeout=self.settings.circuit_breaker_reset_timeout,
            ),
        )

    def _context(self) -> _LoopContext:
        """Контекст текущего event loop (lazily; прод-режим — один контекст).

        Изолирует loop-bound состояние (клиент, session_lock, purger)
        между приложениями, разделяющими DI-синглтон (uvicorn-in-thread,
        integration-тесты): каждому loop'у — свой клиент.
        """
        loop = asyncio.get_running_loop()
        with self._contexts_guard:
            ctx = self._contexts.get(loop)
            if ctx is None:
                ctx = _LoopContext()
                self._contexts[loop] = ctx
            return ctx

    async def close(self) -> None:
        """Метод close (см. signature)."""
        try:
            current = asyncio.get_running_loop()
            with self._contexts_guard:
                snapshots = list(self._contexts.items())
            for loop, ctx in snapshots:
                if loop is current:
                    await self._close_context(ctx)
                elif not loop.is_closed():
                    # чужой живой loop: cancel/lock выполняются в его потоке;
                    # закрытие остальных контекстов не должно прерываться
                    # гонкой «loop закрылся между проверкой и вызовом»
                    try:
                        loop.call_soon_threadsafe(self._schedule_context_close, ctx)
                    except RuntimeError:
                        pass  # loop закрылся — контекст уйдёт GC-сокетом
        except Exception as exc:
            self.logger.error(f"Ошибка закрытия сетевых ресурсов: {exc}", exc_info=True)

    async def _close_context(self, ctx: _LoopContext) -> None:
        """Отменить purger контекста и закрыть его сессию (в loop контекста)."""
        if ctx.purger_task is not None:
            ctx.purger_task.cancel()
            try:
                await ctx.purger_task
            except asyncio.CancelledError:
                pass
            ctx.purger_task = None
        async with ctx.session_lock:
            await self._close_session(ctx)

    def _schedule_context_close(self, ctx: _LoopContext) -> None:
        """Запланировать ``_close_context`` в текущем loop (threadsafely)."""
        from src.backend.core.utils.task_registry import get_task_registry

        try:
            get_task_registry().create_task(
                self._close_context(ctx), name="http-client-ctx-close"
            )
        except RuntimeError:
            pass  # loop/registry уже закрываются на shutdown — контекст уйдёт GC
