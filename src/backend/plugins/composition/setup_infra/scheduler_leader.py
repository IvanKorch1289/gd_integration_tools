"""Выбор лидера для APScheduler: задания выполняются на одном инстансе.

Вызывается в startup-фазе :func:`perform_infrastructure_operation`. Инстанс,
захвативший лок в Redis, запускает планировщик; фоновый цикл удерживает лок и
следит за владением. Инстанс без лока планировщик не запускает и повторяет
захват на каждом такте цикла (ADR-0144, ADR-0465).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger
from src.backend.core.utils.task_registry import get_task_registry

if TYPE_CHECKING:
    from src.backend.infrastructure.clients.storage.redis_lock import RedisLock

app_logger = get_logger("application")

# Лок лидера: TTL 5 минут, продлевается каждые TTL/5 = 60 с. Пока TTL не истёк,
# другой инстанс лок не захватит; на освобождении его занимает первый успевший.
_SCHEDULER_LEADER_LOCK_TTL_S: int = 300
_SCHEDULER_LEADER_LOCK_KEY: str = "scheduler:leader:v1"
_SCHEDULER_LEADER_HEARTBEAT_S: float = _SCHEDULER_LEADER_LOCK_TTL_S / 5

# Состояние инстанса (module-level):
# * ``_scheduler_leader_acquired`` — инстанс владеет локом и назначения заданий
#   идут (используется в stop() для symmetric shutdown);
# * ``_scheduler_started`` — планировщик на этом инстансе запускался и его
#   нужно остановить при завершении процесса;
# * ``_scheduler_heartbeat_task`` — фоновый цикл, живёт до остановки приложения.
_scheduler_leader_acquired: bool = False
_scheduler_started: bool = False
_scheduler_heartbeat_task: asyncio.Task[None] | None = None
_scheduler_lock_handle: RedisLock | None = None


async def _start_scheduler_with_leader_election() -> None:
    """Пробует захватить лок лидера и запускает цикл удержания и захвата.

    Захват идёт без ожидания: лок либо свободен, либо занят другим инстансом,
    либо Redis недоступен. Дальше работает :func:`_scheduler_heartbeat_loop`.

    * Лок захвачен — ``scheduler.start()``; задания выполняются на этом
      инстансе, пока лок принадлежит ему.
    * Лок не захвачен — планировщик не запускается, цикл повторяет захват.

    Недоступный Redis не открывает лок (fail-closed, ADR-0461): пока Redis
    недоступен, ни один инстанс не лидер и задания не выполняются. Иначе
    каждый инстанс считал бы себя лидером и задания выполнялись бы на всех.
    """
    global _scheduler_heartbeat_task

    from src.backend.infrastructure.clients.storage.redis_lock import RedisLock

    # Start heartbeat BEFORE scheduler, чтобы lock не expired
    # до того, как scheduler начнёт работать.
    _scheduler_heartbeat_task = get_task_registry().create_task(
        _scheduler_heartbeat_loop(), name="scheduler-leader-heartbeat"
    )

    lock = RedisLock(
        _SCHEDULER_LEADER_LOCK_KEY, ttl_seconds=_SCHEDULER_LEADER_LOCK_TTL_S
    )
    if not await lock.acquire(blocking_timeout=0):
        app_logger.info(
            "Scheduler leader election: lock NOT acquired — another instance "
            "holds it or Redis is unavailable. Scheduler not started on this "
            "instance; the heartbeat loop keeps retrying.",
            extra={
                "lock_key": _SCHEDULER_LEADER_LOCK_KEY,
                "ttl_seconds": _SCHEDULER_LEADER_LOCK_TTL_S,
            },
        )
        return
    app_logger.info(
        "Scheduler leader election: lock acquired — this instance is "
        "scheduler leader. Starting scheduler.",
        extra={
            "lock_key": _SCHEDULER_LEADER_LOCK_KEY,
            "ttl_seconds": _SCHEDULER_LEADER_LOCK_TTL_S,
            "heartbeat_seconds": _SCHEDULER_LEADER_HEARTBEAT_S,
        },
    )
    await _run_as_leader(lock)


async def _start_running_scheduler() -> None:
    """Запускает планировщик; ошибка пробрасывается вызывающему."""
    global _scheduler_started

    from src.backend.infrastructure.scheduler.scheduler_manager import (
        get_scheduler_manager,
    )

    await get_scheduler_manager().start()
    _scheduler_started = True


def _pause_running_scheduler() -> None:
    """Приостанавливает назначения заданий; ошибка пишется в лог."""
    from src.backend.infrastructure.scheduler.scheduler_manager import (
        get_scheduler_manager,
    )

    try:
        get_scheduler_manager().pause()
    except Exception as exc:
        app_logger.warning("scheduler.pause() raised (continuing): %s", exc)


def _resume_running_scheduler() -> None:
    """Возобновляет назначения заданий после :func:`_pause_running_scheduler`.

    Ошибка пробрасывается вызывающему — он откатывает лидерство.
    """
    from src.backend.infrastructure.scheduler.scheduler_manager import (
        get_scheduler_manager,
    )

    get_scheduler_manager().resume()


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
    """Фоновый цикл: удерживает лок лидера или повторяет его захват.

    Каждый такт — ``_SCHEDULER_LEADER_HEARTBEAT_S`` секунд.

    * Инстанс с локом продлевает его. Исключение — Redis недоступен: это не
      потеря владения, предупреждение и повтор на следующем такте; лок
      действует до истечения TTL (пять тактов). ``False`` — лок больше не
      принадлежит инстансу (TTL истёк, продлить нельзя): назначения заданий
      приостанавливаются, иначе они шли бы вдвоём с новым владельцем лока.
    * Инстанс без лока пробует захват. Успех — планировщик запускается, если
      на этом инстансе ещё не работал, иначе возобновляется.

    Планировщик не выключается при потере лока намеренно: повторный ``start``
    подключил бы слушателей метрик и DLQ второй раз.
    """
    global _scheduler_leader_acquired, _scheduler_lock_handle, _scheduler_started

    from src.backend.infrastructure.clients.storage.redis_lock import RedisLock

    app_logger.info(
        "Scheduler heartbeat loop started (interval=%.1fs, ttl=%ds)",
        _SCHEDULER_LEADER_HEARTBEAT_S,
        _SCHEDULER_LEADER_LOCK_TTL_S,
    )
    try:
        while True:
            await asyncio.sleep(_SCHEDULER_LEADER_HEARTBEAT_S)
            if _scheduler_lock_handle is None:
                await _acquire_leadership(RedisLock)
                continue
            try:
                extended = await _scheduler_lock_handle.extend(
                    additional_seconds=_SCHEDULER_LEADER_LOCK_TTL_S
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Ошибка Redis — не потеря владения: повтор на следующем такте.
                app_logger.warning(
                    "Scheduler heartbeat: extend failed (will retry): %s", exc
                )
                continue
            if extended:
                app_logger.debug("Scheduler heartbeat: lock extended OK")
                continue
            app_logger.error(
                "Scheduler heartbeat: lock no longer owned by this "
                "instance — pausing scheduler to avoid duplicate jobs."
            )
            _scheduler_leader_acquired = False
            _scheduler_lock_handle = None
            _pause_running_scheduler()
    except asyncio.CancelledError:
        app_logger.info("Scheduler heartbeat loop cancelled (shutdown)")
        raise


async def _acquire_leadership(lock_cls: type[RedisLock]) -> None:
    """Пробует захватить лок лидера для инстанса, который его не держит.

    Захват без ожидания. ``RedisLock.acquire`` любую ошибку Redis превращает в
    ``False`` — недоступный Redis не делает инстанс лидером.
    """
    lock = lock_cls(
        _SCHEDULER_LEADER_LOCK_KEY, ttl_seconds=_SCHEDULER_LEADER_LOCK_TTL_S
    )
    if not await lock.acquire(blocking_timeout=0):
        return
    app_logger.info(
        "Scheduler leader election: lock acquired — this instance is scheduler leader."
    )
    try:
        await _run_as_leader(lock)
    except Exception as exc:
        # Планировщик не запустился: следующий такт повторит захват и запуск.
        app_logger.error(
            "Scheduler could not start after acquiring the leader lock: %s", exc
        )


async def _run_as_leader(lock: RedisLock) -> None:
    """Инстанс с захваченным локом запускает или возобновляет планировщик.

    Ошибка запуска и возобновления откатывает лидерство и пробрасывается
    вызывающему: цикл повторит на следующем такте, старт приложения — нет.
    """
    global _scheduler_leader_acquired, _scheduler_lock_handle

    _scheduler_lock_handle = lock
    _scheduler_leader_acquired = True
    try:
        if _scheduler_started:
            _resume_running_scheduler()
        else:
            await _start_running_scheduler()
    except asyncio.CancelledError:
        raise
    except Exception:
        await _abandon_leadership(lock)
        raise


async def _abandon_leadership(lock: RedisLock) -> None:
    """Возвращает инстанс в состояние «без лока» после ошибки запуска планировщика.

    Лок отдан: ключ в Redis с токеном инстанса не дал бы ему повторный захват до
    истечения TTL. Если планировщик считался запущенным, признак «запущен»
    снимается: возобновление не прошло, и следующий захват должен запустить
    планировщик заново. Остановка здесь — подстраховка на случай, если
    планировщик ещё работает (после внешней остановки она ничего не делает).
    """
    global _scheduler_leader_acquired, _scheduler_lock_handle, _scheduler_started

    if _scheduler_started:
        await _stop_running_scheduler()
        _scheduler_started = False
    _scheduler_leader_acquired = False
    _scheduler_lock_handle = None
    try:
        await lock.release()
    except Exception as exc:
        app_logger.warning("lock release failed (best-effort): %s", exc)


async def _stop_scheduler_if_leader() -> None:
    """Symmetric shutdown: останавливает цикл, планировщик и отпускает лок.

    APScheduler бросает :class:`apscheduler.schedulers.SchedulerNotRunningError`
    при попытке ``stop()`` на никогда не стартовавшем scheduler'е. Инстанс, не
    запускавший планировщик, пропускает остановку; потерявший лок — нет:
    планировщик на нём приостановлен и должен быть выключен.
    Lock release — best-effort, не raise на shutdown.
    """
    global _scheduler_leader_acquired, _scheduler_heartbeat_task
    global _scheduler_lock_handle, _scheduler_started

    # 1. Cancel heartbeat first (stop renewing lock).
    if _scheduler_heartbeat_task is not None and not _scheduler_heartbeat_task.done():
        _scheduler_heartbeat_task.cancel()
        try:
            await _scheduler_heartbeat_task
        except asyncio.CancelledError:
            pass
    _scheduler_heartbeat_task = None

    # 2. Scheduler that was started on this instance is stopped.
    if _scheduler_started:
        app_logger.info("Scheduler leader election: stopping scheduler.")
        await _stop_running_scheduler()
        _scheduler_started = False
    else:
        app_logger.info(
            "Scheduler leader election: this instance never started "
            "the scheduler — skipping scheduler.stop()."
        )
    _scheduler_leader_acquired = False

    # 3. Release lock if held (best-effort).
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
