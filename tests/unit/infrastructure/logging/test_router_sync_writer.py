"""Sync-диспатчер логов: один writer-поток вместо потока на каждый вызов.

ADR-0392 (кластер G3 — логирование).

Дефект: ``infrastructure/logging/router.py::route_to_sinks`` в sync-контексте
создавал поток на КАЖДЫЙ log-call (``threading.Thread(...).start()``).
Проба аудита: 50 sync-вызовов → 50 потоков. В CLI/воркерах/threadpool это
истощает ресурсы процесса.

Контракт после фикса:

* записи складываются в очередь;
* их разбирает ОДИН фоновый writer-поток (``log-sink-writer``);
* переполнение очереди → drop со счётчиком (логгер не блокируется).
"""

from __future__ import annotations

import asyncio
import queue
import threading
import time
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

from src.backend.core.config.profile import AppProfileChoices
from src.backend.core.interfaces.log_sink import LogSink
from src.backend.infrastructure.logging import router
from src.backend.infrastructure.logging.router import (
    configure_router,
    reset_router,
    route_to_sinks,
)

#: Имя единственного writer-потока.
WRITER_THREAD_NAME = "log-sink-writer"

#: Таймаут ожидания доставки всех записей (секунды).
DELIVERY_TIMEOUT = 15.0


class _RecordingSink(LogSink):
    """Sink-заглушка: складывает записи в список."""

    name = "recording"
    is_healthy = True

    def __init__(self) -> None:
        """Создать пустой список записей."""
        self.records: list[dict[str, Any]] = []

    async def write(self, record: dict[str, Any]) -> None:
        """Сохранить запись."""
        self.records.append(record)

    async def flush(self) -> None:
        """Flush не требуется."""

    async def close(self) -> None:
        """Close не требуется."""


@pytest.fixture
def recording_sink() -> Iterator[_RecordingSink]:
    """Настроить router на sink-заглушку."""
    sink = _RecordingSink()
    configure_router([sink])
    try:
        yield sink
    finally:
        reset_router()


@pytest.mark.unit
class TestSyncDispatchSingleWriter:
    """Sync-вызовы логов обслуживает один writer-поток."""

    def test_fifty_sync_calls_do_not_create_fifty_threads(
        self, recording_sink: _RecordingSink
    ) -> None:
        """50 sync-вызовов → 1 writer-поток, а не 50 потоков."""
        before = {thread.name for thread in threading.enumerate()}

        for index in range(50):
            route_to_sinks(None, "info", {"event": f"sync.{index}"})

        deadline = time.monotonic() + DELIVERY_TIMEOUT
        while len(recording_sink.records) < 50 and time.monotonic() < deadline:
            time.sleep(0.01)

        writers = [
            thread
            for thread in threading.enumerate()
            if thread.name == WRITER_THREAD_NAME
        ]
        assert len(writers) == 1, f"ожидался один writer-поток, найдено: {len(writers)}"

        after = {thread.name for thread in threading.enumerate()}
        new_threads = after - before
        assert len(new_threads) <= 2, f"слишком много новых потоков: {new_threads}"

    def test_all_records_are_delivered(self, recording_sink: _RecordingSink) -> None:
        """Все sync-записи доходят до sink'а (очередь не теряет записи)."""
        for index in range(50):
            route_to_sinks(None, "info", {"event": f"sync.{index}"})

        deadline = time.monotonic() + DELIVERY_TIMEOUT
        while len(recording_sink.records) < 50 and time.monotonic() < deadline:
            time.sleep(0.01)

        assert len(recording_sink.records) == 50
        assert {record["event"] for record in recording_sink.records} == {
            f"sync.{index}" for index in range(50)
        }


def _enqueue_without_writer(event: str) -> None:
    """Поставить запись в очередь так, чтобы writer её ещё не разобрал.

    Writer не запускается: ``_ensure_sync_writer`` подменён на весь тест (см.
    ``setup_method``). Запись лежит в очереди, пока поток не планировался —
    легитимное состояние гонки, воспроизводимое без ожиданий и sleep'ов.
    """
    route_to_sinks(None, "info", {"event": event})


def _drain_sync_queue() -> None:
    """Синхронно разобрать очередь одним прогоном writer-цикла (до sentinel'а)."""
    router._sync_queue.put_nowait(None)
    drain = threading.Thread(
        target=router._sync_writer_loop, name="test-sync-writer-drain", daemon=True
    )
    drain.start()
    drain.join(timeout=DELIVERY_TIMEOUT)
    assert not drain.is_alive(), "writer-цикл не завершился за отведённое время"
    assert router._sync_queue.qsize() == 0, "очередь разобрана не полностью"


@pytest.mark.unit
class TestSyncWriterUsesRouterAtEnqueueTime:
    """Запись доставляется в тот router, при котором она была испущена.

    Дефект (единый прогон всего набора в одном процессе, 2026-11-30): writer-поток
    разрешал глобальный router в момент РАЗБОРА очереди (``get_router()`` в цикле
    writer'а). Запись, поставленная до ``reset_router()`` и разобранная после,
    лениво пересоздавала router и уходила в sink'и следующей конфигурации:
    ``test_centralized_init`` видел «router configured» сразу после сброса, а
    capture-sink в ``test_required_fields`` получал чужую запись с другим
    ``environment``. То же происходило после ``shutdown_log_sinks()``.
    """

    def setup_method(self) -> None:
        """Остановить writer ранее выполненных тестов и не дать ему запуститься в тесте."""
        router._shutdown_sync_writer()
        self._writer_patch = patch.object(router, "_ensure_sync_writer")
        self._writer_patch.start()

    def teardown_method(self) -> None:
        """Вернуть глобальное состояние router'а в исходное."""
        self._writer_patch.stop()
        reset_router()

    def test_record_queued_before_reset_does_not_recreate_router(self) -> None:
        """После ``reset_router()`` разобранная запись не создаёт router заново."""
        configure_router([_RecordingSink()])
        _enqueue_without_writer("before-reset")
        reset_router()

        _drain_sync_queue()

        assert not router.is_router_configured()

    def test_record_queued_before_reset_stays_with_old_router(self) -> None:
        """Запись уходит в sink'и своего router'а, а не в новый."""
        old_sink, new_sink = _RecordingSink(), _RecordingSink()
        configure_router([old_sink])
        _enqueue_without_writer("before-reset")
        reset_router()
        configure_router([new_sink])

        _drain_sync_queue()

        assert [record["event"] for record in old_sink.records] == ["before-reset"]
        assert new_sink.records == []


@pytest.mark.unit
class TestSyncWriterReusesEventLoop:
    """Writer не создаёт event loop на каждую запись.

    Дефект (dev-профили с DEBUG): ``asyncio.run`` на каждую запись создавал
    новый loop, а asyncio пишет создание loop в DEBUG-лог; такая запись снова
    попадала в очередь writer'а — самоподдерживающийся цикл грузил ядро и
    раздувал лог на простое приложения.
    """

    def setup_method(self) -> None:
        """Остановить writer ранее выполненных тестов: loop теста создаётся при старте writer'а."""
        router._shutdown_sync_writer()

    def teardown_method(self) -> None:
        """Остановить writer теста и вернуть глобальное состояние router'а."""
        router._shutdown_sync_writer()
        reset_router()

    def test_writer_releases_descriptors_when_idle(
        self, monkeypatch: pytest.MonkeyPatch, recording_sink: _RecordingSink
    ) -> None:
        """После разбора очереди loop writer'а закрыт (простой не держит FD)."""
        closed: list[asyncio.BaseEventLoop] = []
        real_close = asyncio.BaseEventLoop.close

        def counting_close(self: asyncio.BaseEventLoop) -> None:
            closed.append(self)
            real_close(self)

        monkeypatch.setattr(asyncio.BaseEventLoop, "close", counting_close)

        route_to_sinks(None, "info", {"event": "sync.one"})
        assert router.drain_sync_queue(DELIVERY_TIMEOUT) == 0

        assert len(closed) == 1
        assert closed[0].is_closed()

    def test_record_from_loop_creation_does_not_feed_back(
        self, monkeypatch: pytest.MonkeyPatch, recording_sink: _RecordingSink
    ) -> None:
        """Loop нужен не чаще, чем на одну запись; его запись разобрана им же."""
        real_new_event_loop = asyncio.new_event_loop
        created = 0

        def logging_new_event_loop() -> asyncio.AbstractEventLoop:
            nonlocal created
            created += 1
            if created <= 200:  # без предела старый код зацикливается навсегда
                route_to_sinks(None, "debug", {"event": "loop.created"})
            return real_new_event_loop()

        monkeypatch.setattr(asyncio, "new_event_loop", logging_new_event_loop)
        monkeypatch.setattr(asyncio.events, "new_event_loop", logging_new_event_loop)

        router._ensure_sync_writer()
        for index in range(50):
            route_to_sinks(None, "info", {"event": f"sync.{index}"})

        # На каждый созданный loop приходится ровно одна запись «loop.created».
        deadline = time.monotonic() + DELIVERY_TIMEOUT
        while (
            len(recording_sink.records) < 50 + created and time.monotonic() < deadline
        ):
            time.sleep(0.01)

        assert created <= 50
        assert len(recording_sink.records) == 50 + created


@pytest.mark.unit
class TestSyncDispatchWithBatchingRouter:
    """Sync-запись доходит до sink'а и через batching-роутер (staging, prod).

    Дефект: writer вызывал ``dispatch`` в одноразовом ``asyncio.run``.
    Batching-роутер лишь ставил запись в свою очередь и создавал задачу слива
    в текущем loop, а loop закрывался — запись пропадала.
    """

    def test_sync_record_reaches_sink_through_batching_router(self) -> None:
        sink = _RecordingSink()
        configure_router([sink], profile=AppProfileChoices.prod)
        try:
            route_to_sinks(None, "info", {"event": "sync.prod"})
            deadline = time.monotonic() + 2.0
            while not sink.records and time.monotonic() < deadline:
                time.sleep(0.01)
            assert [record["event"] for record in sink.records] == ["sync.prod"]
        finally:
            reset_router()


@pytest.mark.unit
def test_drain_sync_queue_reports_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """``drain_sync_queue`` возвращает число записей, которые не дождались."""
    stuck: queue.Queue[Any] = queue.Queue()
    stuck.put_nowait(object())
    stuck.put_nowait(object())
    monkeypatch.setattr(router, "_sync_queue", stuck)
    assert router.drain_sync_queue(0.01) == 2

    for _ in range(2):
        stuck.get_nowait()
        stuck.task_done()
    assert router.drain_sync_queue(0.01) == 0
    assert router.drain_sync_queue() == 0
