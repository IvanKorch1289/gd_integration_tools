"""Пакет ``HttpClient`` — асинхронный HTTP-клиент на httpx с retry и breaker.
``HttpClient`` собирается из миксинов: ``session_mixin`` (``AsyncClient``),
``prep_mixin``, ``request_mixin`` (``make_request``: tenacity retry и
circuit breaker), ``observability_mixin`` (логи, метрики); ``base.py`` —
``FilePart`` и абстрактный ``BaseHttpClient``; ``factory.py`` —
``get_http_client()`` и ``get_http_client_dependency()``.
"""

from __future__ import annotations

import asyncio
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


class HttpClient(SessionMixin, PrepMixin, RequestMixin, ObservabilityMixin):
    """HTTP client (4 mixins = 15 methods + 2 core).

    MRO: PrepMixin ДО RequestMixin, чтобы concrete ``_prepare_request_kwargs``
    брался из PrepMixin, а Protocol в RequestMixin/ObservabilityMixin оставался
    structural shape (без конфликта signature).
    """

    __slots__ = (
        "_bound_loop",
        "_metrics_lock",
        "active_requests",
        "circuit_breaker",
        "client",
        "last_activity",
        "logger",
        "metrics",
        "purger_task",
        "session_lock",
        "settings",
    )

    def __init__(self) -> None:

        self.settings = settings.http_base_settings
        self.logger = get_logger("request")

        self.client: httpx.AsyncClient | None = None  # type: ignore[assignment]

        self.last_activity: float = 0.0
        self.active_requests: int = 0
        self.session_lock = asyncio.Lock()
        self._metrics_lock = asyncio.Lock()
        self._bound_loop: asyncio.AbstractEventLoop | None = None
        self.purger_task: asyncio.Task | None = None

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

    def rebind_to_current_loop(self) -> None:
        """Пересоздать loop-привязанное состояние под текущий event loop.

        DI-синглтон ``HttpClient`` разделяется несколькими приложениями
        (uvicorn-in-thread, integration-тесты): httpcore-anyio биндит
        ``read_event`` TCP-соединений к loop создания, а session_lock —
        к loop первого acquire. Второй loop получал
        ``... is bound to a different event loop`` (KNOWN_ISSUES
        2026-12-09). Старый purger отменяется через его loop (иначе он
        мог acquire'нуть новый session_lock со старого loop); старую
        сессию закрыть нельзя — её loop мёртв, соединения освободятся
        GC-сокетом (при двух живых loop'ах старый клиент живёт до GC —
        осознанный потолок). Прод-режим: один loop, поведение не меняется.
        """
        loop = asyncio.get_running_loop()
        if self._bound_loop is loop:
            return
        if self.purger_task is not None:
            old_loop = self.purger_task.get_loop()
            if not old_loop.is_closed():
                try:
                    old_loop.call_soon_threadsafe(self.purger_task.cancel)
                except RuntimeError:
                    pass  # loop закрылся между проверкой и вызовом
            self.purger_task = None
        self.session_lock = asyncio.Lock()
        self._metrics_lock = asyncio.Lock()
        self.client = None
        self._bound_loop = loop

    async def close(self) -> None:
        """Метод close (см. signature)."""
        try:
            if self.purger_task:
                self.purger_task.cancel()
                try:
                    await self.purger_task
                except asyncio.CancelledError:
                    pass
                self.purger_task = None
            async with self.session_lock:
                await self._close_session()
        except Exception as exc:
            self.logger.error(f"Ошибка закрытия сетевых ресурсов: {exc}", exc_info=True)
