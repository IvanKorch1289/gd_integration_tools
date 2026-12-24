"""Unit-тесты выбора лидера планировщика: захват, удержание, потеря и возврат.

Лок и менеджер планировщика подменяются; реальный Redis не нужен.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from unittest.mock import AsyncMock, MagicMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.backend.infrastructure.clients.storage import redis as redis_module
from src.backend.infrastructure.clients.storage import redis_lock
from src.backend.infrastructure.scheduler import scheduler_manager
from src.backend.plugins.composition.setup_infra import scheduler_leader

pytestmark = pytest.mark.unit

#: Такт цикла в тестах: цикл должен успеть сделать несколько итераций.
_FAST_HEARTBEAT_S = 0.01


class _StubLock:
    """``RedisLock``: результаты захвата и продления задаются атрибутами класса."""

    acquired = True
    extended = True
    instances: list[_StubLock] = []

    def __init__(self, key: str, *, ttl_seconds: int = 60) -> None:
        self.key = key
        self.ttl_seconds = ttl_seconds
        self.released = 0
        _StubLock.instances.append(self)

    async def acquire(self, *, blocking_timeout: float | None = None) -> bool:
        assert blocking_timeout == 0, "выбор лидера не ждёт освобождения лока"
        return self.acquired

    async def extend(self, *, additional_seconds: int | None = None) -> bool:
        return self.extended

    async def release(self) -> bool:
        self.released += 1
        return True


async def _wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> None:
    """Ждать условие, уступая управление циклу событий."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("условие не выполнено за отведённое время")
        await asyncio.sleep(0.005)


@pytest.fixture
async def manager(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[MagicMock]:
    """Подменяет менеджер планировщика и возвращает состояние модуля после теста."""
    # ``start``/``stop`` в менеджере асинхронные, ``pause``/``resume`` — синхронные.
    manager = MagicMock()
    manager.start = AsyncMock()
    manager.stop = AsyncMock()
    monkeypatch.setattr(scheduler_manager, "get_scheduler_manager", lambda: manager)
    for name, value in (
        ("_scheduler_leader_acquired", False),
        ("_scheduler_lock_handle", None),
        ("_scheduler_heartbeat_task", None),
        ("_scheduler_started", False),
    ):
        monkeypatch.setattr(scheduler_leader, name, value)
    monkeypatch.setattr(
        scheduler_leader, "_SCHEDULER_LEADER_HEARTBEAT_S", _FAST_HEARTBEAT_S
    )
    _StubLock.instances.clear()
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
    _StubLock.acquired = True
    _StubLock.extended = True
    return _StubLock


async def test_lock_acquired_starts_scheduler(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Лок захвачен — планировщик и цикл запущены, инстанс — лидер."""
    await scheduler_leader._start_scheduler_with_leader_election()

    manager.start.assert_awaited_once()
    assert scheduler_leader._scheduler_leader_acquired is True
    assert scheduler_leader._scheduler_started is True
    assert scheduler_leader._scheduler_heartbeat_task is not None


async def test_lock_not_acquired_skips_scheduler_and_retries(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Лок занят другим инстансом — планировщик не запускается, цикл повторяет захват."""
    stub_lock.acquired = False

    await scheduler_leader._start_scheduler_with_leader_election()
    await _wait_until(lambda: len(_StubLock.instances) >= 3)

    manager.start.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_heartbeat_task is not None


async def test_follower_takes_over_when_lock_is_released(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Лок освободился — инстанс без лока захватывает его и запускает планировщик."""
    stub_lock.acquired = False
    await scheduler_leader._start_scheduler_with_leader_election()
    await _wait_until(lambda: len(_StubLock.instances) >= 2)

    stub_lock.acquired = True
    await _wait_until(lambda: scheduler_leader._scheduler_leader_acquired is True)

    manager.start.assert_awaited_once()
    assert scheduler_leader._scheduler_started is True
    lock = scheduler_leader._scheduler_lock_handle
    assert isinstance(lock, _StubLock)
    assert lock.key == scheduler_leader._SCHEDULER_LEADER_LOCK_KEY


async def test_unavailable_redis_does_not_start_scheduler(
    manager: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redis недоступен при старте — тот же ответ, что при занятом локе."""

    def _refuse() -> None:
        raise RedisConnectionError("Connection refused")

    monkeypatch.setattr(redis_module, "get_redis_client", _refuse)

    await scheduler_leader._start_scheduler_with_leader_election()

    manager.start.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False


async def test_lost_lock_pauses_scheduler_and_regain_resumes(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Потеря владения приостанавливает задания; возврат лока возобновляет их.

    Планировщик не перезапускается: повторный ``start`` подключил бы слушателей
    метрик и DLQ второй раз.
    """
    await scheduler_leader._start_scheduler_with_leader_election()
    lost = scheduler_leader._scheduler_lock_handle
    assert isinstance(lost, _StubLock)
    stub_lock.extended = False
    await _wait_until(lambda: scheduler_leader._scheduler_lock_handle is None)

    manager.pause.assert_called_once()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_started is True

    stub_lock.extended = True
    stub_lock.acquired = True
    await _wait_until(lambda: scheduler_leader._scheduler_leader_acquired is True)

    manager.resume.assert_called_once()
    manager.start.assert_awaited_once()
    manager.stop.assert_not_awaited()
    assert scheduler_leader._scheduler_lock_handle is not lost


async def test_stop_on_leader_stops_scheduler_and_releases_lock(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Лидер при остановке останавливает планировщик и отпускает лок."""
    await scheduler_leader._start_scheduler_with_leader_election()
    lock = scheduler_leader._scheduler_lock_handle
    assert isinstance(lock, _StubLock)
    # Задаче цикла дают стартовать: отменённая до старта корутина оставляет
    # RuntimeWarning «never awaited».
    await asyncio.sleep(0)

    await scheduler_leader._stop_scheduler_if_leader()

    manager.stop.assert_awaited_once()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_started is False
    assert scheduler_leader._scheduler_heartbeat_task is None
    assert scheduler_leader._scheduler_lock_handle is None
    assert lock.released == 1


async def test_stop_after_lost_lock_stops_paused_scheduler(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Потерявший лок инстанс при остановке выключает приостановленный планировщик."""
    await scheduler_leader._start_scheduler_with_leader_election()
    lock = scheduler_leader._scheduler_lock_handle
    stub_lock.extended = False
    await _wait_until(lambda: scheduler_leader._scheduler_lock_handle is None)
    assert isinstance(lock, _StubLock)

    await scheduler_leader._stop_scheduler_if_leader()

    manager.stop.assert_awaited_once()
    assert lock.released == 0, "лок уже не принадлежит инстансу"
    assert scheduler_leader._scheduler_started is False


async def test_stop_on_non_leader_skips_scheduler_stop(manager: MagicMock) -> None:
    """Инстанс, не запускавший планировщик, не вызывает ``scheduler.stop()``."""
    scheduler_leader._scheduler_leader_acquired = False

    await scheduler_leader._stop_scheduler_if_leader()

    manager.stop.assert_not_awaited()


async def test_non_leader_lifecycle(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Инстанс без лока от старта до остановки не трогает планировщик."""
    stub_lock.acquired = False

    await scheduler_leader._start_scheduler_with_leader_election()
    # Задаче цикла дают стартовать: отменённая до старта корутина оставляет
    # RuntimeWarning «never awaited».
    await asyncio.sleep(0)
    await scheduler_leader._stop_scheduler_if_leader()

    manager.start.assert_not_awaited()
    manager.stop.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False


async def test_failed_start_releases_lock_and_next_tick_retries(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Планировщик не запустился после захвата — лок отдан, захват повторяется.

    Оставленный в Redis ключ с токеном инстанса не дал бы ему повторный захват
    до истечения TTL.
    """
    stub_lock.acquired = False
    await scheduler_leader._start_scheduler_with_leader_election()
    await _wait_until(lambda: len(_StubLock.instances) >= 2)
    manager.start.side_effect = RuntimeError("jobstore unavailable")
    stub_lock.acquired = True
    await _wait_until(lambda: len(_StubLock.instances) >= 3)

    failed = _StubLock.instances[2]
    assert failed.released == 1
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_lock_handle is None
    assert scheduler_leader._scheduler_started is False

    manager.start.side_effect = None
    await _wait_until(lambda: scheduler_leader._scheduler_leader_acquired is True)

    assert manager.start.await_count == 2
    assert scheduler_leader._scheduler_started is True


async def test_failed_resume_stops_scheduler_and_releases_lock(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Возобновление не прошло — планировщик остановлен, лок отдан, затем запуск."""
    await scheduler_leader._start_scheduler_with_leader_election()
    lost = scheduler_leader._scheduler_lock_handle
    assert isinstance(lost, _StubLock)
    stub_lock.extended = False
    await _wait_until(lambda: scheduler_leader._scheduler_lock_handle is None)
    manager.resume.side_effect = RuntimeError("scheduler is not running")

    await _wait_until(lambda: len(_StubLock.instances) >= 2)
    await _wait_until(lambda: _StubLock.instances[1].released == 1)

    manager.stop.assert_awaited_once()
    assert scheduler_leader._scheduler_started is False
    assert scheduler_leader._scheduler_leader_acquired is False

    manager.resume.side_effect = None
    await _wait_until(lambda: scheduler_leader._scheduler_leader_acquired is True)

    assert manager.start.await_count == 2, "после остановки — запуск, не resume"


async def test_failed_start_on_startup_releases_lock_and_reraises(
    manager: MagicMock, stub_lock: type[_StubLock]
) -> None:
    """Ошибка запуска на старте приложения пробрасывается, но лок уже отдан."""
    manager.start.side_effect = RuntimeError("jobstore unavailable")

    with pytest.raises(RuntimeError, match="jobstore unavailable"):
        await scheduler_leader._start_scheduler_with_leader_election()

    assert _StubLock.instances[0].released == 1
    assert scheduler_leader._scheduler_leader_acquired is False
    assert scheduler_leader._scheduler_lock_handle is None
    manager.stop.assert_not_awaited()
