"""Heartbeat лидера планировщика: продление лока, потеря владения, ошибка Redis."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.mark.asyncio
async def test_heartbeat_extends_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Heartbeat loop should extend lock every TTL/5 seconds."""
    from src.backend.plugins.composition.setup_infra import scheduler_leader

    # Setup: lock handle exists, extend returns True
    fake_lock = AsyncMock()
    fake_lock.extend = AsyncMock(return_value=True)
    monkeypatch.setattr(scheduler_leader, "_scheduler_lock_handle", fake_lock)
    monkeypatch.setattr(scheduler_leader, "_SCHEDULER_LEADER_HEARTBEAT_S", 0.01)

    # Run 3 iterations then cancel
    task = asyncio.create_task(scheduler_leader._scheduler_heartbeat_loop())
    await asyncio.sleep(0.05)  # ~5 iterations
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    assert fake_lock.extend.await_count >= 1, "extend was never called"
    for call in fake_lock.extend.call_args_list:
        assert call.kwargs.get("additional_seconds") == 300


@pytest.mark.asyncio
async def test_heartbeat_pauses_when_extend_returns_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If extend returns False (lock lost) → scheduler paused, leader status cleared."""
    from src.backend.infrastructure.clients.storage import redis_lock
    from src.backend.infrastructure.scheduler import scheduler_manager
    from src.backend.plugins.composition.setup_infra import scheduler_leader

    class _NeverAcquired:
        """Лок после потери не захватывается: проверяется только потеря владения."""

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def acquire(self, *, blocking_timeout: float | None = None) -> bool:
            return False

    monkeypatch.setattr(redis_lock, "RedisLock", _NeverAcquired)
    manager = MagicMock()
    manager.start = AsyncMock()
    manager.stop = AsyncMock()
    monkeypatch.setattr(scheduler_manager, "get_scheduler_manager", lambda: manager)
    fake_lock = AsyncMock()
    fake_lock.extend = AsyncMock(return_value=False)
    monkeypatch.setattr(scheduler_leader, "_scheduler_lock_handle", fake_lock)
    monkeypatch.setattr(scheduler_leader, "_SCHEDULER_LEADER_HEARTBEAT_S", 0.01)
    monkeypatch.setattr(scheduler_leader, "_scheduler_leader_acquired", True)
    monkeypatch.setattr(scheduler_leader, "_scheduler_started", True)

    task = asyncio.create_task(scheduler_leader._scheduler_heartbeat_loop())
    try:
        for _ in range(400):
            if scheduler_leader._scheduler_lock_handle is None:
                break
            await asyncio.sleep(0.005)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    manager.pause.assert_called_once()
    manager.stop.assert_not_awaited()
    assert scheduler_leader._scheduler_leader_acquired is False
    assert fake_lock.extend.await_count == 1


@pytest.mark.asyncio
async def test_heartbeat_retries_on_transient_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Network blip → log + continue (next iteration)."""
    from src.backend.plugins.composition.setup_infra import scheduler_leader

    fake_lock = AsyncMock()
    fake_lock.extend = AsyncMock(side_effect=[ConnectionError("redis blip"), True])
    monkeypatch.setattr(scheduler_leader, "_scheduler_lock_handle", fake_lock)
    monkeypatch.setattr(scheduler_leader, "_SCHEDULER_LEADER_HEARTBEAT_S", 0.01)

    task = asyncio.create_task(scheduler_leader._scheduler_heartbeat_loop())
    await asyncio.sleep(0.05)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    assert fake_lock.extend.await_count >= 2
