"""Unit-тесты выбора лидера планировщика: лок захвачен или нет.

Лок и менеджер планировщика подменяются; реальный Redis не нужен.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.backend.infrastructure.clients.storage import redis as redis_module
from src.backend.infrastructure.clients.storage import redis_lock
from src.backend.infrastructure.scheduler import scheduler_manager
from src.backend.plugins.composition.setup_infra import scheduler_leader

pytestmark = pytest.mark.unit


class _StubLock:
    """``RedisLock``: результат захвата задаётся атрибутом класса ``acquired``."""

    acquired = True

    def __init__(self, key: str, *, ttl_seconds: int = 60) -> None:
        self.released = 0

    async def acquire(self, *, blocking_timeout: float | None = None) -> bool:
        assert blocking_timeout == 0, "выбор лидера не ждёт освобождения лока"
        return self.acquired

    async def extend(self, *, additional_seconds: int | None = None) -> bool:
        return True

    async def release(self) -> bool:
        self.released += 1
        return True


@pytest.fixture
async def manager(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncMock]:
    """Подменяет менеджер планировщика и возвращает состояние модуля после теста."""
    manager = AsyncMock()
    monkeypatch.setattr(scheduler_manager, "get_scheduler_manager", lambda: manager)
    monkeypatch.setattr(scheduler_leader, "_scheduler_leader_acquired", False)
    monkeypatch.setattr(scheduler_leader, "_scheduler_lock_handle", None)
    monkeypatch.setattr(scheduler_leader, "_scheduler_heartbeat_task", None)
    yield manager
    task = scheduler_leader._scheduler_heartbeat_task
    scheduler_leader._scheduler_heartbeat_task = None
    if task is not None and not task.done():
        # Задаче дают стартовать: отменённая до старта корутина оставляет
        # RuntimeWarning «never awaited».
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.fixture
def stub_lock(monkeypatch: pytest.MonkeyPatch) -> type[_StubLock]:
    monkeypatch.setattr(redis_lock, "RedisLock", _StubLock)
    return _StubLock


async def test_lock_acquired_starts_scheduler(
    manager: AsyncMock, stub_lock: type[_StubLock]
) -> None:
    """Лок захвачен — планировщик и heartbeat запущены, инстанс — лидер."""
    stub_lock.acquired = True

    await scheduler_leader._start_scheduler_with_leader_election()

    manager.start.assert_awaited_once()
    assert scheduler_leader._scheduler_leader_acquired is True
    assert scheduler_leader._scheduler_heartbeat_task is not None


async def test_lock_not_acquired_skips_scheduler(
    manager: AsyncMock, stub_lock: type[_StubLock]
) -> None:
    """Лок занят другим инстансом — планировщик и heartbeat не запускаются."""
    stub_lock.acquired = False

    await scheduler_leader._start_scheduler_with_leader_election()

    manager.start.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_heartbeat_task is None


async def test_unavailable_redis_does_not_start_scheduler(
    manager: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redis недоступен при старте — тот же ответ, что при занятом локе."""

    def _refuse() -> None:
        raise RedisConnectionError("Connection refused")

    monkeypatch.setattr(redis_module, "get_redis_client", _refuse)

    await scheduler_leader._start_scheduler_with_leader_election()

    manager.start.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False


async def test_stop_on_leader_stops_scheduler_and_releases_lock(
    manager: AsyncMock, stub_lock: type[_StubLock]
) -> None:
    """Лидер при остановке останавливает планировщик и отпускает лок."""
    stub_lock.acquired = True
    await scheduler_leader._start_scheduler_with_leader_election()
    lock = scheduler_leader._scheduler_lock_handle
    assert isinstance(lock, _StubLock)
    # Задаче heartbeat дают стартовать: отменённая до старта корутина
    # оставляет RuntimeWarning «never awaited».
    await asyncio.sleep(0)

    await scheduler_leader._stop_scheduler_if_leader()

    manager.stop.assert_awaited_once()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_heartbeat_task is None
    assert scheduler_leader._scheduler_lock_handle is None
    assert lock.released == 1


async def test_stop_on_non_leader_skips_scheduler_stop(manager: AsyncMock) -> None:
    """Не лидер не вызывает ``scheduler.stop()``: планировщик не запускался."""
    scheduler_leader._scheduler_leader_acquired = False

    await scheduler_leader._stop_scheduler_if_leader()

    manager.stop.assert_not_awaited()


async def test_non_leader_lifecycle(
    manager: AsyncMock, stub_lock: type[_StubLock]
) -> None:
    """Инстанс без лока от старта до остановки не трогает планировщик."""
    stub_lock.acquired = False

    await scheduler_leader._start_scheduler_with_leader_election()
    await scheduler_leader._stop_scheduler_if_leader()

    manager.start.assert_not_awaited()
    manager.stop.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False
