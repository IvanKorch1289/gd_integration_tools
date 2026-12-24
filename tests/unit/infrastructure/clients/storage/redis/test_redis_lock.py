"""Unit-тесты :class:`RedisLock`: недоступный Redis — лок не захвачен.

Клиент подменяется; реальный Redis не нужен.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import LockNotOwnedError, RedisError

from src.backend.infrastructure.clients.storage import redis as redis_module
from src.backend.infrastructure.clients.storage import redis_lock
from src.backend.infrastructure.clients.storage.redis_lock import (
    RedisLock,
    distributed_lock,
)

pytestmark = pytest.mark.unit


class _FakeLock:
    """``redis.asyncio.Lock``: результат захвата задаёт владелец-клиент."""

    def __init__(self, owner: _FakeRedis) -> None:
        self._owner = owner

    async def acquire(self, *, blocking: bool) -> bool:
        if self._owner.lock_error is not None:
            raise self._owner.lock_error
        return self._owner.lock_acquired

    async def release(self) -> None:
        self._owner.released = True

    async def extend(self, additional_seconds: int) -> bool:
        if self._owner.extend_error is not None:
            raise self._owner.extend_error
        return self._owner.extend_result


class _FakeRedis:
    """Клиент Redis: ``get_client`` (с ``ping`` при создании) и фабрика локов."""

    def __init__(self) -> None:
        self.get_client_error: Exception | None = None
        self.hang = False
        self.lock_error: Exception | None = None
        self.lock_acquired = True
        self.extend_error: Exception | None = None
        self.extend_result = True
        self.lock_calls: list[tuple[str, dict[str, Any]]] = []
        self.released = False

    async def get_client(self, kind: str) -> _FakeRedis:
        if self.get_client_error is not None:
            raise self.get_client_error
        if self.hang:
            await asyncio.sleep(30)
        return self

    def lock(self, key: str, **kwargs: Any) -> _FakeLock:
        self.lock_calls.append((key, kwargs))
        return _FakeLock(self)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> _FakeRedis:
    client = _FakeRedis()
    monkeypatch.setattr(redis_module, "get_redis_client", lambda: client)
    return client


async def test_acquire_false_when_connection_refused(client: _FakeRedis) -> None:
    """Отказ соединения — лок не захвачен, исключение наружу не выходит."""
    client.get_client_error = RedisConnectionError("Connection refused")

    assert await RedisLock("job").acquire() is False


async def test_acquire_false_when_ping_hangs(
    client: _FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Клиент не отвечает за отведённое время — лок не захвачен."""
    client.hang = True
    monkeypatch.setattr(redis_lock, "_CLIENT_TIMEOUT_S", 0.05)

    assert await RedisLock("job").acquire() is False


async def test_acquire_false_when_redis_package_missing(client: _FakeRedis) -> None:
    """Пакет ``redis`` не установлен — лок не захвачен."""
    client.get_client_error = ImportError("No module named 'redis'")

    assert await RedisLock("job").acquire() is False


async def test_acquire_false_when_lock_attempt_raises(client: _FakeRedis) -> None:
    """Ошибка в момент захвата — лок не захвачен, исключение наружу не выходит."""
    client.lock_error = RedisError("LOADING Redis is loading the dataset in memory")

    assert await RedisLock("job").acquire() is False


async def test_acquire_false_when_held_by_other_owner(client: _FakeRedis) -> None:
    """Лок занят другим владельцем — результат тот же, что при недоступном Redis."""
    client.lock_acquired = False
    lock = RedisLock("job", ttl_seconds=30)

    assert await lock.acquire(blocking_timeout=0) is False
    assert await lock.release() is False
    assert client.released is False


async def test_acquire_and_release(client: _FakeRedis) -> None:
    """Захват удался: ключ, TTL и таймаут ожидания уходят в клиент; release освобождает."""
    lock = RedisLock("job", ttl_seconds=30)

    assert await lock.acquire(blocking_timeout=5.0) is True
    assert client.lock_calls == [("lock:job", {"timeout": 30, "blocking_timeout": 5.0})]
    assert await lock.release() is True
    assert client.released is True


async def test_extend_false_when_lock_no_longer_owned(client: _FakeRedis) -> None:
    """TTL истёк и лок забрал другой — ``False``: действовать как владельцу нельзя."""
    lock = RedisLock("job")
    await lock.acquire()
    client.extend_error = LockNotOwnedError(
        "Cannot extend a lock that's no longer owned"
    )

    assert await lock.extend(additional_seconds=30) is False


async def test_extend_raises_when_redis_unavailable(client: _FakeRedis) -> None:
    """Ошибка Redis — не потеря владения: исключение уходит вызывающему."""
    lock = RedisLock("job")
    await lock.acquire()
    client.extend_error = RedisConnectionError("Connection refused")

    with pytest.raises(RedisConnectionError):
        await lock.extend()


async def test_extend_false_when_never_acquired(client: _FakeRedis) -> None:
    """Продлевать нечего, если лок не захвачен."""

    assert await RedisLock("job").extend() is False


async def test_distributed_lock_yields_false_when_redis_unavailable(
    client: _FakeRedis,
) -> None:
    """Контекстный менеджер отдаёт ``False`` и не пытается отпустить чужой лок."""
    client.get_client_error = RedisConnectionError("Connection refused")

    async with distributed_lock("alembic:migrations") as acquired:
        assert acquired is False
    assert client.lock_calls == []
