"""Profile-based маршрутизация логов в активные :class:`LogSink`-ы.

Единая точка, через которую structlog отправляет
event_dict во все настроенные backend-sinks (console / disk / Graylog).

Состав:
    * :func:`build_sinks_for_profile` — фабрика sink-ов по
      :class:`AppProfileChoices` (dev_light / dev / staging / prod);
    * :class:`SinkRouter` — держит активный список sink-ов, имеет
      ``dispatch`` и ``aclose``;
    * :func:`route_to_sinks` — structlog-processor, пересылающий
      event_dict во все активные sinks параллельно через
      :func:`asyncio.gather`.

Поведение в sync-контексте: structlog вызывает processor синхронно. Внутри
работающего loop запись передаётся задачей через реестр задач; без loop
(CLI, threadpool, старт приложения) — ставится в очередь, которую разбирает
ОДИН фоновый writer-поток (ADR-0392); записи доставляются в event loop этого
потока, пока очередь не пуста.
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import queue
import threading
import time
from collections.abc import Iterable
from typing import Any

from src.backend.core.config.profile import AppProfileChoices, get_active_profile
from src.backend.core.interfaces.log_sink import LogSink
from src.backend.infrastructure.logging.backends import (
    ConsoleJsonLogSink,
    DiskRotatingLogSink,
    GraylogGelfLogSink,
)

__all__ = (
    "RouterLike",
    "SinkRouter",
    "build_sinks_for_profile",
    "configure_router",
    "drain_sync_queue",
    "get_router",
    "is_router_configured",
    "reset_router",
    "route_to_sinks",
)


class RouterLike:
    """Минимальный protocol-like контракт router'а (sync + batching).

    Реализуют :class:`SinkRouter` и :class:`BatchingSinkRouter`. Введён,
    чтобы :func:`route_to_sinks` мог одинаково работать с обоими типами.
    """

    async def dispatch(self, record: dict[str, Any]) -> None:  # pragma: no cover
        """Разослать record по sink-ам (или поставить в очередь batch'а)."""
        raise NotImplementedError

    async def aclose(self) -> None:  # pragma: no cover
        """Корректно закрыть router и все sink-ы."""
        raise NotImplementedError


_INTERNAL_LOG = logging.getLogger("logging.router")

# ─────────────── sync-диспатчер: один writer-поток + очередь ───────────────
#
# ADR-0392 (кластер G3 — логирование): раньше каждый sync-вызов
# ``route_to_sinks`` порождал СВОЙ поток (``threading.Thread(...).start()``) —
# проба аудита: 50 вызовов → 50 потоков (CLI, воркеры, threadpool).
#
# Теперь записи складываются в bounded-очередь, а разбирает их ОДИН фоновый
# writer-поток (по образцу ``batching_router``). Переполнение очереди →
# drop со счётчиком (логгер никогда не блокируется).
SYNC_WRITER_THREAD_NAME = "log-sink-writer"
_SYNC_QUEUE_MAXSIZE = 10_000
# Элемент очереди — (router, record): router фиксируется В МОМЕНТ постановки
# записи. Writer не разрешает глобальный router при разборе: иначе запись,
# поставленная до reset_router() и разобранная после, лениво пересоздавала
# router и уходила в sink'и следующей конфигурации (гонка test↔writer в едином
# прогоне набора; то же — после shutdown_log_sinks(), 2026-11-30).
_sync_queue: queue.Queue[tuple[Any, dict[str, Any]] | None] = queue.Queue(
    maxsize=_SYNC_QUEUE_MAXSIZE
)
_sync_writer: threading.Thread | None = None
_sync_writer_lock = threading.Lock()
_sync_dropped = 0


def _close_writer_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Закрыть loop writer'а: снять незавершённые задачи, остановить executor.

    Ошибка закрытия пишется во внутренний журнал: писатель должен продолжать
    разбирать очередь.
    """
    try:
        pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()
    except Exception:
        _INTERNAL_LOG.exception("closing sync writer loop failed")


def _sync_writer_loop() -> None:
    """Фоновый writer: разбирает очередь и диспатчит записи в sinks.

    Event loop живёт, пока в очереди есть записи. ``asyncio.run`` на каждую
    запись создавал новый loop, а asyncio пишет создание loop в DEBUG-лог: в
    dev-профилях такая запись снова попадала в эту очередь, и цикл не
    заканчивался — сотни loop в секунду на простое приложения. Когда очередь
    разобрана, loop закрывается: простаивающий writer не держит дескрипторы.
    ``None`` в очереди — sentinel остановки writer'а.

    Batching-роутер обходится (``inner``): его рабочий цикл живёт в event
    loop, а loop writer'а работает только пока разбирается запись — flush
    ожидал бы следующей записи. Sync-записи идут сразу в sink-и; батчинг
    нужен горячему пути внутри работающего loop.
    """
    loop: asyncio.AbstractEventLoop | None = None
    while True:
        item = _sync_queue.get()
        try:
            if item is None:
                break
            if loop is None:
                loop = asyncio.new_event_loop()
            router, record = item
            loop.run_until_complete(getattr(router, "inner", router).dispatch(record))
        except Exception:
            _INTERNAL_LOG.exception("sync log dispatch failed")
        finally:
            # Закрытие loop — часть разбора записи: ``drain_sync_queue``
            # вернувшийся 0 оставляет writer без открытых дескрипторов.
            if loop is not None and _sync_queue.empty():
                _close_writer_loop(loop)
                loop = None
            _sync_queue.task_done()
    if loop is not None:
        _close_writer_loop(loop)


def _ensure_sync_writer() -> threading.Thread:
    """Лениво создать единственный writer-поток для sync-контекста.

    Returns:
        Живой writer-поток.

    """
    global _sync_writer
    with _sync_writer_lock:
        if _sync_writer is not None and _sync_writer.is_alive():
            return _sync_writer
        thread = threading.Thread(
            target=_sync_writer_loop, name=SYNC_WRITER_THREAD_NAME, daemon=True
        )
        thread.start()
        _sync_writer = thread
        return thread


def _enqueue_sync_dispatch(router: Any, record: dict[str, Any]) -> None:
    """Поставить запись в очередь writer'а (non-blocking).

    Args:
        router: Router, при котором запись испущена (доставляется в его sink'и).
        record: Копия event_dict для доставки в sinks.

    """
    global _sync_dropped
    _ensure_sync_writer()
    try:
        _sync_queue.put_nowait((router, record))
    except queue.Full:
        _sync_dropped += 1
        if _sync_dropped % 1000 == 1:
            _INTERNAL_LOG.warning(
                "log sync queue full — dropped %d records (total)", _sync_dropped
            )


def _shutdown_sync_writer() -> None:
    """Остановить writer-поток (вызывается на выходе процесса)."""
    global _sync_writer
    with _sync_writer_lock:
        thread = _sync_writer
        _sync_writer = None
    if thread is None:
        return
    try:
        _sync_queue.put_nowait(None)
    except queue.Full:
        return
    thread.join(timeout=5.0)


atexit.register(_shutdown_sync_writer)


def drain_sync_queue(timeout: float | None = None) -> int:
    """Дождаться, пока writer-поток не разберёт очередь sync-записей.

    Записи из потоков без event loop (``to_thread``, коннекторы) доставляет
    writer-поток: закрыть sink-и раньше — потерять их. ``timeout`` — общий
    предел с момента вызова, а не на каждую запись: при непрерывном потоке
    записей ожидание всё равно конечно. ``None`` — ждать без предела.

    Returns:
        Число записей, оставшихся в очереди (``0`` — очередь разобрана).
    """
    deadline = None if timeout is None else time.monotonic() + timeout
    with _sync_queue.all_tasks_done:
        while _sync_queue.unfinished_tasks:
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                break
            if not _sync_queue.all_tasks_done.wait(remaining):
                break
        return _sync_queue.unfinished_tasks


# ---------------------------------------------------------------------- factory
def _disk_sink_if_writable(path: str) -> list[LogSink]:
    """Файловый sink, если каталог доступен для записи, иначе — пустой список.

    В поде с ``readOnlyRootFilesystem`` запись в файл невозможна: sink
    отключается одним предупреждением, а не ошибкой на каждую запись.
    """
    try:
        return [DiskRotatingLogSink(path=path)]
    except OSError as exc:
        _INTERNAL_LOG.warning(
            "Файловый лог недоступен (%s): %s — sink отключён", path, exc
        )
        return []


def build_sinks_for_profile(
    profile: AppProfileChoices | None = None,
    *,
    disk_path: str = "logs/app.jsonl",
    graylog_host: str = "graylog",
    graylog_port: int = 12201,
    graylog_protocol: str = "udp",
    graylog_use_tls: bool = False,
    graylog_ca_bundle: str | None = None,
    graylog_tls_verify: bool = True,
) -> list[LogSink]:
    """Построить список sink-ов согласно профилю запуска.

    Маппинг:

    * ``dev_light`` → ``[ConsoleJsonLogSink]``;
    * ``dev`` → ``[ConsoleJsonLogSink, DiskRotatingLogSink]``;
    * ``staging`` / ``prod`` → ``[ConsoleJsonLogSink, GraylogGelfLogSink,
      DiskRotatingLogSink]``.

    ``ConsoleJsonLogSink`` есть в каждом профиле: stdout — единственный канал,
    который читают ``kubectl logs`` и ``docker logs``. Файловый sink в список
    не попадает, если каталог логов недоступен для записи.

    Аргументы:
        profile: явный профиль; если ``None`` — берётся
            :func:`~src.core.config.profile.get_active_profile`.
        disk_path: путь к файлу для disk-rotating sink.
        graylog_host/port/protocol: параметры Graylog input.
        graylog_use_tls: оборачивать TCP-транспорт в TLS. Раньше флаг
            ``use_tls`` из конфигурации использовался **только** как выбор
            ``tcp``/``udp`` и само шифрование не выполнялось, поэтому
            production отправлял логи открытым текстом (audit CRITICAL-04).
        graylog_ca_bundle: путь к CA-бандлу для проверки сертификата.
        graylog_tls_verify: проверять сертификат и hostname. Default ``True``;
            отключение — осознанный компромисс и логируется WARNING'ом.
    """
    active = profile if profile is not None else get_active_profile()

    match active:
        case AppProfileChoices.dev_light:
            return [ConsoleJsonLogSink()]
        case AppProfileChoices.dev:
            return [ConsoleJsonLogSink(), *_disk_sink_if_writable(disk_path)]
        case AppProfileChoices.staging | AppProfileChoices.prod:
            return [
                ConsoleJsonLogSink(),
                GraylogGelfLogSink(
                    host=graylog_host,
                    port=graylog_port,
                    protocol="tcp" if graylog_protocol == "tcp" else "udp",
                    use_tls=graylog_use_tls,
                    ca_bundle=graylog_ca_bundle,
                    tls_verify=graylog_tls_verify,
                ),
                *_disk_sink_if_writable(disk_path),
            ]
        case _:
            return [ConsoleJsonLogSink()]


# ---------------------------------------------------------------------- router
class SinkRouter:
    """Хранилище активных sink-ов + диспатчер event_dict.

    :class:`SinkRouter` сам не настраивает structlog; он лишь предоставляет
    :meth:`dispatch`, который structlog-processor вызывает на каждый
    лог-event. Параллельная отправка в sinks делается через
    :func:`asyncio.gather` с ``return_exceptions=True`` — отказ
    одного sink не должен ронять другие.
    """

    def __init__(self, sinks: Iterable[LogSink] | None = None) -> None:
        self._sinks: list[LogSink] = list(sinks or [])

    @property
    def sinks(self) -> tuple[LogSink, ...]:
        """Текущий список sink-ов (read-only snapshot)."""
        return tuple(self._sinks)

    def add(self, sink: LogSink) -> None:
        """Добавить sink в список активных."""
        self._sinks.append(sink)

    def replace(self, sinks: Iterable[LogSink]) -> None:
        """Полностью заменить набор sink-ов."""
        self._sinks = list(sinks)

    async def dispatch(self, record: dict[str, Any]) -> None:
        """Разослать ``record`` во все sink-ы параллельно.

        Только healthy sink-и получают запись; нездоровые пропускаются,
        чтобы router быстро смог переключиться на fallback (например,
        с Graylog на disk при downtime).
        """
        targets = [s for s in self._sinks if s.is_healthy]
        if not targets:
            # все нездоровы — пробуем хотя бы первый (auto-recovery попытка)
            targets = self._sinks[:1]
        if not targets:
            return
        await asyncio.gather(
            *(s.write(record) for s in targets), return_exceptions=True
        )

    async def aclose(self) -> None:
        """Корректно закрыть все sink-ы (flush + close)."""
        for sink in self._sinks:
            try:
                await sink.flush()
            except Exception as _:
                _INTERNAL_LOG.warning("flush failed for sink %s", sink.name)
            try:
                await sink.close()
            except Exception as _:
                _INTERNAL_LOG.warning("close failed for sink %s", sink.name)
        self._sinks.clear()


# ---------------------------------------------------------------------- module-level
_router: SinkRouter | Any | None = None
_router_lock = threading.Lock()


def configure_router(
    sinks: Iterable[LogSink] | None = None,
    *,
    profile: AppProfileChoices | None = None,
    batching: bool | None = None,
    batch_size: int = 100,
    flush_interval_ms: int = 200,
    queue_maxsize: int = 10_000,
) -> Any:
    """Настроить глобальный router.

    Args:
        sinks: Явный список sink-ов; если ``None`` — строится по profile.
        profile: Профиль (``dev_light`` / ``prod`` / ...). По умолчанию
            берётся из окружения.
        batching: Принудительно вкл/выкл async batching.
            При ``None`` — auto-on для ``staging`` / ``prod``.
        batch_size: Размер пачки в batching-режиме.
        flush_interval_ms: Период принудительного flush'а.
        queue_maxsize: Лимит очереди (защита от unbounded growth).

    Returns:
        :class:`SinkRouter` либо :class:`BatchingSinkRouter` (зависит от
        ``batching``).

    """
    global _router
    with _router_lock:
        active = profile if profile is not None else get_active_profile()
        chosen = list(sinks) if sinks is not None else build_sinks_for_profile(active)
        base = SinkRouter(chosen)

        use_batching = batching
        if use_batching is None:
            use_batching = active in (AppProfileChoices.staging, AppProfileChoices.prod)

        if use_batching:
            from src.backend.infrastructure.logging.batching_router import (
                BatchingSinkRouter,
            )

            _router = BatchingSinkRouter(
                base,
                batch_size=batch_size,
                flush_interval_ms=flush_interval_ms,
                queue_maxsize=queue_maxsize,
            )
        else:
            _router = base
        return _router


def get_router() -> Any:
    """Получить (или лениво создать) глобальный router.

    Если router ещё не инициализирован явно через :func:`configure_router`,
    создаёт :class:`SinkRouter` (без batching) на основе активного профиля
    окружения. Безопасен для использования в structlog-processor'ах в
    pre-init контексте.
    """
    global _router
    if _router is None:
        with _router_lock:
            if _router is None:
                _router = SinkRouter(build_sinks_for_profile())
    return _router


def is_router_configured() -> bool:
    """Возвращает ``True``, если глобальный :class:`SinkRouter` уже инициализирован.

    Используется в :func:`route_to_sinks`, чтобы избежать ленивого
    создания router'а в pre-init и тестовых контекстах: до явного
    вызова :func:`configure_router` processor работает как no-op.
    """
    return _router is not None


def reset_router() -> None:
    """Сбросить глобальный :class:`SinkRouter` (для тестов).

    Не вызывает ``aclose`` — это ответственность вызывающего кода.
    """
    global _router
    with _router_lock:
        _router = None


# ---------------------------------------------------------------------- structlog processor
def route_to_sinks(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Structlog processor — fan-out event_dict во все активные sink-ы.

    Должен быть подключён в structlog-pipeline ПОСЛЕ всех обогащающих
    processor-ов, но ДО final renderer (поскольку sinks сами сериализуют
    event_dict через ``orjson``).

    Вызовы structlog синхронные, поэтому:

    1. Если есть запущенный event loop в текущем потоке — создаём
       :class:`asyncio.Task` (fire-and-forget); запись попадёт в sinks
       на ближайшей итерации loop.
    2. Если loop не запущен (например, на старте приложения или в
       sync-контексте) — запись ставится в очередь, которую разбирает
       ОДИН фоновый writer-поток (ADR-0392); раньше на каждый вызов
       создавался отдельный поток.

    Processor возвращает ``event_dict`` без изменений — он не должен
    мешать дальнейшему рендерингу.

    Если глобальный router ещё не инициализирован явно через
    :func:`configure_router` — processor работает как no-op
    (избегаем ленивого spawn'а sink-ов и dispatch-потоков в pre-init
    и тестовых контекстах).

    Router читается из глобальной переменной ровно один раз: запись
    доставляется в sink'и того router, при котором она испущена, даже если
    глобальный router сброшен или заменён, пока запись ждала доставки.
    """
    router = _router
    if router is None:
        return event_dict
    snapshot = dict(event_dict)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and loop.is_running():
        from src.backend.core.utils.task_registry import get_task_registry

        get_task_registry().create_task(
            router.dispatch(snapshot), name="log-sink-dispatch", deadline_seconds=10.0
        )
    else:
        # ADR-0392: один writer-поток + очередь вместо потока на вызов.
        _enqueue_sync_dispatch(router, snapshot)

    return event_dict
