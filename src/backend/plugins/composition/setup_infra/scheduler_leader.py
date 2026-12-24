"""Выбор лидера для APScheduler: задания выполняются на одном инстансе.

Вызывается в startup-фазе :func:`perform_infrastructure_operation`. Инстанс,
захвативший лок в Redis, запускает планировщик и продлевает лок фоновым
heartbeat; остальные инстансы планировщик не запускают (ADR-0144).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger
from src.backend.core.utils.task_registry import get_task_registry

if TYPE_CHECKING:
    from src.backend.infrastructure.clients.storage.redis_lock import RedisLock

app_logger = get_logger("application")

# Лок лидера: TTL 5 минут, продлевается heartbeat'ом каждые TTL/5 = 60 с.
# Пока TTL не истёк, другой инстанс лок не захватит. Попытка захвата
# выполняется один раз — при старте инстанса.
_SCHEDULER_LEADER_LOCK_TTL_S: int = 300
_SCHEDULER_LEADER_LOCK_KEY: str = "scheduler:leader:v1"
_SCHEDULER_LEADER_HEARTBEAT_S: float = _SCHEDULER_LEADER_LOCK_TTL_S / 5

# Module-level state: был ли этот инстанс выбран leader'ом.
# Используется в stop() для symmetric shutdown — non-leader не должен
# вызывать scheduler.stop() (APScheduler бросает SchedulerNotRunningError).
_scheduler_leader_acquired: bool = False
_scheduler_heartbeat_task: asyncio.Task[None] | None = None
_scheduler_lock_handle: RedisLock | None = None


async def _start_scheduler_with_leader_election() -> None:
    """Захватывает лок лидера и, если удалось, запускает планировщик.

    Лок удерживается всё время работы планировщика: ``acquire()`` без
    ожидания, затем фоновый ``_scheduler_heartbeat_loop()`` продлевает его.
    ``distributed_lock`` не подходит — он отпускает лок при выходе из
    ``async with``.

    * Лок захвачен — ``scheduler.start()`` и heartbeat; задания выполняются
      только на этом инстансе.
    * Лок не захвачен — планировщик не запускается. Для вызывающего причины
      неразличимы (см. :meth:`RedisLock.acquire`): лок занят другим
      инстансом либо Redis недоступен.

    Недоступный Redis не открывает лок (fail-closed, ADR-0461): пока инстанс
    не перезапущен с доступным Redis, планировщик не стартует ни на одном
    инстансе. Иначе каждый инстанс считал бы себя лидером и задания
    выполнялись бы на всех.
    """
    global _scheduler_leader_acquired, _scheduler_heartbeat_task
    global _scheduler_lock_handle

    from src.backend.infrastructure.clients.storage.redis_lock import RedisLock

    lock = RedisLock(
        _SCHEDULER_LEADER_LOCK_KEY, ttl_seconds=_SCHEDULER_LEADER_LOCK_TTL_S
    )
    acquired = await lock.acquire(blocking_timeout=0)
    if not acquired:
        app_logger.info(
            "Scheduler leader election: lock NOT acquired — another instance "
            "holds it or Redis is unavailable. Skipping scheduler.start() on this instance.",
            extra={
                "lock_key": _SCHEDULER_LEADER_LOCK_KEY,
                "ttl_seconds": _SCHEDULER_LEADER_LOCK_TTL_S,
            },
        )
        return
    _scheduler_leader_acquired = True
    _scheduler_lock_handle = lock
    app_logger.info(
        "Scheduler leader election: lock acquired — this instance is "
        "scheduler leader. Starting scheduler + heartbeat.",
        extra={
            "lock_key": _SCHEDULER_LEADER_LOCK_KEY,
            "ttl_seconds": _SCHEDULER_LEADER_LOCK_TTL_S,
            "heartbeat_seconds": _SCHEDULER_LEADER_HEARTBEAT_S,
        },
    )
    from src.backend.infrastructure.scheduler.scheduler_manager import (
        get_scheduler_manager,
    )

    # Start heartbeat BEFORE scheduler, чтобы lock не expired
    # до того, как scheduler начнёт работать.
    _scheduler_heartbeat_task = get_task_registry().create_task(
        _scheduler_heartbeat_loop(), name="scheduler-leader-heartbeat"
    )
    await get_scheduler_manager().start()


async def _stop_running_scheduler() -> None:
    """Останавливает планировщик; ошибка остановки пишется в лог."""
    from src.backend.infrastructure.scheduler.scheduler_manager import (
        get_scheduler_manager,
    )

    try:
        await get_scheduler_manager().stop()
    except Exception as exc:
        app_logger.warning("scheduler.stop() raised (continuing): %s", exc)


async def _scheduler_heartbeat_loop() -> None:
    """Фоновая задача: продлевает лок лидера каждые TTL/5 секунд.

    Создаётся в :func:`_start_scheduler_with_leader_election`, отменяется в
    :func:`_stop_scheduler_if_leader`.

    На каждом такте — ``lock.extend()``:

    * исключение — Redis недоступен: предупреждение, повтор на следующем
      такте. Лок действует до истечения TTL (5 тактов);
    * ``False`` — лок больше не принадлежит инстансу (TTL истёк, продлить
      нельзя): планировщик на этом инстансе останавливается, иначе его
      задания выполнялись бы вдвоём с новым владельцем лока.
    """
    global _scheduler_leader_acquired

    app_logger.info(
        "Scheduler heartbeat loop started (interval=%.1fs, ttl=%ds)",
        _SCHEDULER_LEADER_HEARTBEAT_S,
        _SCHEDULER_LEADER_LOCK_TTL_S,
    )
    try:
        while True:
            await asyncio.sleep(_SCHEDULER_LEADER_HEARTBEAT_S)
            if _scheduler_lock_handle is None:
                app_logger.warning("Scheduler heartbeat: lock handle is None, stopping")
                break
            try:
                extended = await _scheduler_lock_handle.extend(
                    additional_seconds=_SCHEDULER_LEADER_LOCK_TTL_S
                )
                if not extended:
                    app_logger.error(
                        "Scheduler heartbeat: lock no longer owned by this "
                        "instance — stopping scheduler to avoid duplicate jobs."
                    )
                    # Флаг снят до остановки: shutdown не станет вызывать
                    # scheduler.stop() второй раз.
                    _scheduler_leader_acquired = False
                    await _stop_running_scheduler()
                    break
                app_logger.debug("Scheduler heartbeat: lock extended OK")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Ошибка Redis — не потеря владения: повтор на следующем такте.
                app_logger.warning(
                    "Scheduler heartbeat: extend failed (will retry): %s", exc
                )
    except asyncio.CancelledError:
        app_logger.info("Scheduler heartbeat loop cancelled (shutdown)")
        raise


async def _stop_scheduler_if_leader() -> None:
    """Symmetric shutdown: только leader вызывает ``scheduler.stop()``.

    APScheduler бросает :class:`apscheduler.schedulers.SchedulerNotRunningError`
    при попытке ``stop()`` на уже остановленном (или никогда не
    стартовавшем) scheduler'е. Non-leader инстансы никогда не
    стартовали scheduler → должны skip stop.

    Update: отменяет heartbeat task и release'ит lock (если был
    acquired). Lock release — best-effort, не raise на shutdown.
    """
    global _scheduler_leader_acquired, _scheduler_heartbeat_task
    global _scheduler_lock_handle

    # 1. Cancel heartbeat first (stop renewing lock).
    if _scheduler_heartbeat_task is not None and not _scheduler_heartbeat_task.done():
        _scheduler_heartbeat_task.cancel()
        try:
            await _scheduler_heartbeat_task
        except asyncio.CancelledError:
            pass
    _scheduler_heartbeat_task = None

    # 2. If not leader, nothing more to do.
    if not _scheduler_leader_acquired:
        app_logger.info(
            "Scheduler leader election: this instance was NOT leader — "
            "skipping scheduler.stop()."
        )
        _scheduler_lock_handle = None
        return

    # 3. Leader path: stop scheduler + release lock.
    app_logger.info("Scheduler leader election: stopping scheduler (was leader).")
    await _stop_running_scheduler()
    _scheduler_leader_acquired = False

    # 4. Release lock (best-effort).
    if _scheduler_lock_handle is not None:
        try:
            await _scheduler_lock_handle.release()
        except Exception as exc:
            app_logger.warning("lock release failed (best-effort): %s", exc)
        _scheduler_lock_handle = None


__all__ = (
    "_SCHEDULER_LEADER_HEARTBEAT_S",
    "_SCHEDULER_LEADER_LOCK_KEY",
    "_SCHEDULER_LEADER_LOCK_TTL_S",
    "_scheduler_heartbeat_loop",
    "_start_scheduler_with_leader_election",
    "_stop_running_scheduler",
    "_stop_scheduler_if_leader",
)
