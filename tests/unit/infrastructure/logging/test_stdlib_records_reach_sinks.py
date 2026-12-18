"""Stdlib-записи не теряются после настройки structlog-бэкенда.

``SinkRouter`` доставляет только structlog-события, а записи обычного
``logging.getLogger`` (библиотека, модуль без ``get_logger``) попадали в root
без обработчиков и пропадали: INFO — целиком, WARNING+ — без времени и имени
логгера. Теперь при настроенных sink-ах запись проходит через цепочку
structlog и приходит в sink-и с полями события, traceback и маскировкой PII.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

import pytest

from src.backend.core.interfaces.log_sink import LogSink
from src.backend.infrastructure.logging.base import BaseLoggerBackend
from src.backend.infrastructure.logging.factory import (
    configure_logging,
    shutdown_logging,
)
from src.backend.infrastructure.logging.router import configure_router, reset_router

pytestmark = pytest.mark.unit

DELIVERY_TIMEOUT = 15.0

#: Сообщения стека логирования не возвращаются в sink-и.
INTERNAL_LOGGER = "logging.probe"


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
def with_sinks() -> Iterator[tuple[BaseLoggerBackend, _RecordingSink]]:
    """Настраивает бэкенд и router на sink-рекордер; восстанавливает root."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    backend = configure_logging(backend="structlog")
    sink = _RecordingSink()
    configure_router([sink])
    try:
        yield backend, sink
    finally:
        reset_router()
        root.handlers = saved_handlers
        root.setLevel(saved_level)
        shutdown_logging()


@pytest.fixture
def without_sinks() -> Iterator[BaseLoggerBackend]:
    """Настраивает один бэкенд — как в CLI без ``init_application_logging``."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    reset_router()
    try:
        yield configure_logging(backend="structlog")
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)
        shutdown_logging()


def _delivered(sink: _RecordingSink, count: int) -> list[dict[str, Any]]:
    """Ждёт доставки ``count`` записей в sink (sync-путь — через writer-поток)."""
    deadline = time.monotonic() + DELIVERY_TIMEOUT
    while len(sink.records) < count and time.monotonic() < deadline:
        time.sleep(0.01)
    return sink.records


def test_stdlib_record_reaches_sinks_with_event_fields(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
) -> None:
    """INFO-запись обычного логгера приходит в sink с уровнем, именем и ``extra``."""
    logging.getLogger("probe.stdlib").info(
        "hello %s", "world", extra={"connector": "redis"}
    )
    (record,) = _delivered(with_sinks[1], 1)
    assert record["event"] == "hello world"
    assert record["level"] == "info"
    assert record["logger"] == "probe.stdlib"
    assert record["connector"] == "redis"
    assert record["timestamp"]


def test_stdlib_traceback_and_pii_are_masked_in_sinks(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
) -> None:
    """Traceback доходит до sink полностью, PII в сообщении и в нём замаскирован."""
    log = logging.getLogger("probe.stdlib")
    try:
        raise RuntimeError("card 4111111111111111")
    except RuntimeError:
        log.exception("mail user@example.com")
    (record,) = _delivered(with_sinks[1], 1)
    assert record["level"] == "error"
    assert record["event"] == "mail <email>"
    assert "Traceback (most recent call last)" in record["exception"]
    assert "RuntimeError: card <card>" in record["exception"]


def test_structlog_event_reaches_sinks_once(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
) -> None:
    """Structlog-событие обработчик не повторяет: оно доставлено цепочкой."""
    with_sinks[0].get_logger("probe.struct").info("struct-only-event")
    (record,) = _delivered(with_sinks[1], 1)
    assert record["event"] == "struct-only-event"
    assert record["logger"] == "probe.struct"


def test_logging_stack_messages_go_to_stderr_not_sinks(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Сообщение стека логирования не возвращается в sink-и — иначе сбой sink-а зациклится."""
    logging.getLogger(INTERNAL_LOGGER).error("sink failed")
    assert "ERROR logging.probe: sink failed" in capsys.readouterr().err
    time.sleep(0.05)
    assert with_sinks[1].records == []


def test_without_sinks_info_is_dropped_and_warning_is_masked(
    without_sinks: BaseLoggerBackend, capsys: pytest.CaptureFixture[str]
) -> None:
    """Без sink-ов — как без обработчика: INFO пропущен, WARNING+ в stderr, PII замаскирован."""
    log = logging.getLogger("probe.stdlib")
    log.info("dropped-record")
    log.warning("mail user@example.com, inn 123456789012")
    err = capsys.readouterr().err
    assert "dropped-record" not in err
    assert "WARNING probe.stdlib: mail <email>, inn <inn>" in err
    assert "user@example.com" not in err and "123456789012" not in err


def test_without_sinks_traceback_is_masked(
    without_sinks: BaseLoggerBackend, capsys: pytest.CaptureFixture[str]
) -> None:
    """Traceback в stderr полный, PII в нём замаскирован."""
    try:
        raise RuntimeError("card 4111111111111111")
    except RuntimeError:
        logging.getLogger("probe.stdlib").exception("failed")
    err = capsys.readouterr().err
    assert "Traceback (most recent call last)" in err
    assert "RuntimeError: card <card>" in err
    assert "4111111111111111" not in err


def test_debug_mode_prints_stdlib_record_to_stdout_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """С консольным обработчиком (``debug=True``) запись видна один раз — в stdout."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    reset_router()
    try:
        configure_logging(backend="structlog", debug=True)
        logging.getLogger("probe.stdlib").info("debug-mode-record")
        captured = capsys.readouterr()
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)
        shutdown_logging()
    assert captured.out.count("debug-mode-record") == 1
    assert "debug-mode-record" not in captured.err
