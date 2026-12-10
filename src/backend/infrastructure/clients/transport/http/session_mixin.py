from __future__ import annotations

import asyncio
from time import monotonic
from typing import TYPE_CHECKING

import httpx

from src.backend.core.utils.task_registry import get_task_registry
from src.backend.infrastructure.clients.transport.http._protocol import (
    _HttpClientProtocol,
)


class SessionMixin(_HttpClientProtocol):
    """session lifecycle (ensure, create, purger, close, connection purger) для HttpClient. extraction."""

    __slots__ = ()

    if TYPE_CHECKING:
        from src.backend.infrastructure.clients.transport.http import _LoopContext

    async def _ensure_session(self) -> httpx.AsyncClient:
        """Вернуть живой клиент контекста текущего loop (создать при необходимости)."""
        ctx = self._context()
        async with ctx.session_lock:
            now = monotonic()
            if ctx.client is None or ctx.client.is_closed:
                self._create_new_session(ctx)
                self.logger.debug(
                    "Создана новая HTTP-сессия", extra={"session_id": id(ctx.client)}
                )
            self.last_activity = now
            self._start_purger_if_needed(ctx)
            return ctx.client

    def _create_new_session(self, ctx: _LoopContext) -> None:
        limits = httpx.Limits(
            max_connections=self.settings.limit,
            max_keepalive_connections=self.settings.limit_per_host,
            keepalive_expiry=self.settings.keepalive_timeout,
        )
        timeout = httpx.Timeout(
            connect=self.settings.connect_timeout,
            read=self.settings.sock_read_timeout,
            write=self.settings.sock_read_timeout,
            pool=self.settings.total_timeout,
        )
        ctx.client = httpx.AsyncClient(
            limits=limits,
            timeout=timeout,
            http2=True,
            http1=True,
            verify=bool(self.settings.ssl_verify),
            trust_env=True,
            follow_redirects=True,
        )

    def _start_purger_if_needed(self, ctx: _LoopContext) -> None:
        if ctx.purger_task is None or ctx.purger_task.done():
            ctx.purger_task = get_task_registry().create_task(
                self._connection_purger(ctx), name="http-client-connection-purger"
            )

    async def _close_session(self, ctx: _LoopContext) -> None:
        if ctx.client and not ctx.client.is_closed:
            await ctx.client.aclose()
            self.logger.debug(
                "HTTP-сессия закрыта", extra={"session_id": id(ctx.client)}
            )
        ctx.client = None  # type: ignore[assignment]

    def _purger_should_close(self) -> bool:
        """Условие закрытия idle-сессии; вызывается и ПОД ``session_lock``."""
        return (
            self.active_requests == 0
            and monotonic() - self.last_activity > self.settings.keepalive_timeout
        )

    async def _connection_purger(self, ctx: _LoopContext) -> None:
        while True:
            try:
                await asyncio.sleep(self.settings.purging_interval)
                if not self.settings.enable_connection_purging:
                    continue
                if not self._purger_should_close():
                    continue
                async with ctx.session_lock:
                    # перепроверка под lock: пока purger ждал acquire, мог
                    # прийти запрос и создать/начать использовать сессию —
                    # закрывать её в этом окне нельзя
                    if not self._purger_should_close():
                        continue
                    await self._close_session(ctx)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.logger.error(f"Ошибка очистки соединений: {exc}", exc_info=True)
