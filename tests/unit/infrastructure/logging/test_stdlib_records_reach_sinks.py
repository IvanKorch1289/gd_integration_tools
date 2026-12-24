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
        # Сначала остановка бэкенда: она закрывает обработчики root —
        # восстановленные раньше, они оказались бы закрытыми.
        shutdown_logging()
        root.handlers = saved_handlers
        root.setLevel(saved_level)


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
        shutdown_logging()
        root.handlers = saved_handlers
        root.setLevel(saved_level)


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
        shutdown_logging()
        root.handlers = saved_handlers
        root.setLevel(saved_level)
    assert captured.out.count("debug-mode-record") == 1
    assert "debug-mode-record" not in captured.err


def test_custom_level_record_reaches_sinks(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
) -> None:
    """Запись кастомного уровня идёт в sink-и, как и стандартные уровни."""
    previous = logging.getLevelName(25)
    logging.addLevelName(25, "NOTICE")
    try:
        logging.getLogger("probe.stdlib").log(25, "notice-record")
        (record,) = _delivered(with_sinks[1], 1)
    finally:
        logging.addLevelName(25, previous)
    assert record["event"] == "notice-record"
    assert record["logger"] == "probe.stdlib"
    # Кастомный уровень идёт ближайшим стандартным снизу; имя сохранено.
    assert record["level"] == "info"
    assert record["level_name"] == "NOTICE"


def test_unformattable_record_is_reported_without_its_text(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Запись, которую не удалось отформатировать, не раскрывает текст в stderr.

    Стандартный ``handleError`` печатает исходные ``msg`` и ``args`` — туда может
    попасть PII. Вызов идёт прямо в обработчик: собственные обработчики pytest
    печатали бы то же самое своим путём.
    """
    handler = next(
        item
        for item in logging.getLogger().handlers
        if type(item).__name__ == "_StdlibRecordHandler"
    )
    record = logging.LogRecord(
        "probe.stdlib",
        logging.WARNING,
        __file__,
        1,
        "mail user@example.com %d",
        ("not-a-number",),
        None,
    )
    handler.emit(record)
    err = capsys.readouterr().err
    assert "user@example.com" not in err and "not-a-number" not in err
    assert "запись лога не выведена (probe.stdlib, WARNING, TypeError)" in err
    time.sleep(0.05)
    assert with_sinks[1].records == []


def test_structlog_without_record_marker_does_not_recurse(
    with_sinks: tuple[BaseLoggerBackend, _RecordingSink],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Конфигурация structlog без маркера записи не зацикливает мост.

    structlog приводит запись в stdlib, мост повторяет её через structlog —
    и так по кругу, наращивая поля записи, пока не кончится память. Запись
    повторного входа пишется в stderr, исходная — один раз уходит в sink.
    """
    import structlog

    from src.backend.infrastructure.logging.router import route_to_sinks

    saved_config = structlog.get_config()
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            route_to_sinks,  # type: ignore[list-item]
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.BoundLogger,
        # Фабрика — как у проекта, но задана явно: тест не должен зависеть
        # от конфигурации, оставшейся от других тестов сессии.
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
    try:
        logging.getLogger("probe.stdlib").warning("loop %s", "probe")
    finally:
        structlog.configure(**saved_config)

    assert capsys.readouterr().err.count("loop probe") == 1
    (record,) = _delivered(with_sinks[1], 1)
    assert record["event"] == "loop probe"
    time.sleep(0.05)
    assert len(with_sinks[1].records) == 1
