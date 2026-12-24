"""Тонкая обёртка над нативным ``redis.asyncio.Lock`` для leader election.

redis-py реализует SET NX EX + token verification + auto-extend через Lua
из коробки. Этот модуль сохраняет публичный API (``RedisLock``,
``distributed_lock``) для обратной совместимости с
существующими use-site'ами (alembic ``env.py`` и др.).

Лок закрыт по умолчанию (fail-closed): недоступный Redis означает «лок не
захвачен» — тот же ответ, что и лок, занятый другим владельцем (ADR-0461).
Открытый лок позволял бы каждому инстансу считать себя владельцем:
планировщик запускался бы на всех, миграции выполнялись бы конкурентно.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger

if TYPE_CHECKING:
    from redis.asyncio import Redis as Redis
    from redis.asyncio.lock import Lock as RedisAsyncLock

__all__ = ("RedisLock", "distributed_lock")

logger = get_logger("core.redis_lock")

# ``get_client()`` делает ``ping()`` при создании клиента: на недоступном Redis
# ожидание не ограничено само по себе.
_CLIENT_TIMEOUT_S = 2.0


class RedisLock:
    """Distributed lock на нативном ``redis.asyncio.Lock``.

    Обёртка инкапсулирует получение raw redis-клиента и держит ссылку на
    активный ``Lock``-объект между ``acquire()``/``release()``.
    """

    def __init__(
        self, key: str, *, ttl_seconds: int = 60, key_prefix: str = "lock"
    ) -> None:
        self._key = f"{key_prefix}:{key}"
        self._ttl = ttl_seconds
        self._lock: RedisAsyncLock | None = None

    async def _client(self) -> Redis:
        """Raw-клиент ``redis.asyncio.Redis``; ожидание ограничено ``_CLIENT_TIMEOUT_S``."""
        import asyncio

        from src.backend.infrastructure.clients.storage.redis import get_redis_client

        raw: Redis = await asyncio.wait_for(
            get_redis_client().get_client("cache"), timeout=_CLIENT_TIMEOUT_S
        )
        return raw

    async def acquire(self, *, blocking_timeout: float | None = None) -> bool:
        """Захватывает лок.

        :returns: ``True`` — лок принадлежит вызывающему до ``release()``;
            ``False`` — лок занят другим владельцем либо Redis недоступен
            (ошибка подключения, таймаут, пакет ``redis`` не установлен).
        """
        try:
            raw = await self._client()
            lock = raw.lock(
                self._key, timeout=self._ttl, blocking_timeout=blocking_timeout
            )
            acquired = await lock.acquire(blocking=blocking_timeout is not None)
        except Exception as exc:
            logger.warning("Redis lock not acquired (%s): %s", self._key, exc)
            return False
        if acquired:
            self._lock = lock
        return bool(acquired)

    async def release(self) -> bool:
        """Отпускает лок; ``False`` — он не был захвачен или уже не принадлежит вызывающему."""
        if self._lock is None:
            return False
        try:
            await self._lock.release()
            return True
        except Exception as exc:
            logger.warning("Lock release failed: %s — %s", self._key, exc)
            return False
        finally:
            self._lock = None

    async def extend(self, *, additional_seconds: int | None = None) -> bool:
        """Продлевает TTL захваченного лока (по умолчанию — на исходный TTL).

        :returns: ``False`` — лок не был захвачен или его уже забрал другой
            владелец (TTL истёк). Дальше действовать как владельцу нельзя.

        :raises redis.exceptions.RedisError: Redis недоступен или ответил
            ошибкой. Это не потеря владения: лок действует до истечения TTL,
            продление повторяют на следующем такте.
        """
        from redis.exceptions import LockNotOwnedError

        if self._lock is None:
            return False
        try:
            return bool(await self._lock.extend(additional_seconds or self._ttl))
        except LockNotOwnedError:
            logger.warning("Lock no longer owned: %s", self._key)
            return False


@asynccontextmanager
async def distributed_lock(
    key: str, *, ttl_seconds: int = 60, blocking_timeout: float | None = None
) -> AsyncIterator[bool]:
    """Async context manager: захватывает Redis-лок, по выходу — отпускает.

    Yielded value: ``True``, если лок захвачен, иначе ``False`` — лок занят
    или Redis недоступен (:meth:`RedisLock.acquire`).
    """
    lock = RedisLock(key, ttl_seconds=ttl_seconds)
    acquired = await lock.acquire(blocking_timeout=blocking_timeout)
    try:
        yield acquired
    finally:
        if acquired:
            await lock.release()
