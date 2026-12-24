"""Structlog бэкенд с поддержкой Graylog (GELF).

Структурированное логирование через structlog с автоматической
отправкой в Graylog. Поддерживает JSON-формат, привязку
контекста, обогащение метаданными.

Переключение на этот бэкенд:
    from src.backend.infrastructure.logging.structlog_backend import StructlogGraylogBackend
    backend = StructlogGraylogBackend()
    backend.configure(host="graylog.example.com", port=12201, ...)
    logger = backend.get_logger("application")
    logger.info("Order created", order_id=123)
"""

from __future__ import annotations

import copy
import logging
import logging.handlers
import sys
import threading
import traceback
from typing import Any, Final, TextIO

from src.backend.infrastructure.logging.base import BaseLoggerBackend, LoggerProtocol

__all__ = ("StructlogGraylogBackend",)

#: «Запись уже идёт через structlog» — на поток: structlog может снова привести
#: запись в этот мост, и без признака вызов уходит в бесконечную рекурсию.
_in_structlog = threading.local()


def _resolve_default_environment() -> str:
    """Окружение по умолчанию для lazy-инициализации logging-стека.

    ADR-0392: дефолт ``"production"`` в lazy-пути (``get_logger()`` без
    ``init_application_logging`` — CLI, воркеры, тесты) означал, что
    окружение профиля игнорировалось. Теперь берётся
    ``settings.app.environment``.

    Импорт ленивый и защищён try/except: при cold-start
    (``config_loader`` → ``core.logging`` → ``structlog_backend``) пакет
    настроек может быть ещё не инициализирован — тогда используется
    безопасный фоллбэк.

    Returns:
        Имя окружения (``"development"`` / ``"staging"`` / ``"production"``).

    """
    try:
        from src.backend.core.config.settings import settings

        value = settings.app.environment
        if isinstance(value, str) and value:
            return value
    except ImportError, AttributeError, RuntimeError, ValueError:
        # settings недоступны на этом этапе загрузки — пробуем лёгкий
        # источник (тот же singleton ``app_base_settings``).
        pass
    try:
        from src.backend.core.config.base import app_base_settings

        value = app_base_settings.environment
        if isinstance(value, str) and value:
            return value
    except ImportError, AttributeError, RuntimeError, ValueError:
        pass
    return "production"


def _is_structlog_record(record: logging.LogRecord) -> bool:
    """Запись создана structlog (``wrap_for_formatter`` передаёт ``_logger`` и ``_name``)."""
    return hasattr(record, "_logger") and hasattr(record, "_name")


#: Атрибуты ``LogRecord``, которые не являются полями события (всё остальное
#: передано через ``extra=...``).
_LOG_RECORD_ATTRS: Final = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
        "_logger",
        "_name",
    }
)

#: Поля ``extra=...``, которые structlog заполняет сам.
_STRUCTLOG_OWN_FIELDS: Final = frozenset(
    {"event", "level", "logger", "timestamp", "exc_info", "stack_info"}
)

#: Стандартные уровни stdlib и одноимённые методы structlog, от строгого к
#: младшему.
_LEVEL_METHODS: Final = (
    (logging.CRITICAL, "critical"),
    (logging.ERROR, "error"),
    (logging.WARNING, "warning"),
    (logging.INFO, "info"),
    (logging.DEBUG, "debug"),
)


def _method_for(levelno: int) -> str:
    """Метод structlog для уровня stdlib.

    ``BoundLogger.log`` знает только стандартные уровни, поэтому кастомный
    уровень идёт ближайшим стандартным снизу (25 → ``info``).
    """
    for threshold, name in _LEVEL_METHODS:
        if levelno >= threshold:
            return name
    return "debug"


class _StdlibRecordHandler(logging.StreamHandler):
    """Записи обычных ``logging``-логгеров идут в sink-и, как structlog-события.

    ``SinkRouter`` доставляет только structlog-события, поэтому запись
    ``logging.getLogger`` (библиотека, модуль без ``get_logger``) попадала в
    root без обработчиков и пропадала. Здесь она прогоняется через цепочку
    structlog: обогащение, маскировка PII, доставка в sink-и профиля.

    Пока sink-и не настроены (старт процесса, CLI без
    ``init_application_logging``), запись ведёт себя как без обработчика:
    INFO пропускается, WARNING+ идут в stderr — текстом и с маскировкой PII.
    Сообщения самого стека логирования (``logging.*``) всегда идут в stderr:
    иначе сбой sink-а превращался бы в бесконечную цепочку записей.
    """

    def __init__(self) -> None:
        super().__init__(sys.stderr)
        self.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        self.addFilter(lambda record: not _is_structlog_record(record))

    @property
    def stream(self) -> TextIO:
        """Актуальный ``sys.stderr``: обработчик живёт дольше подмен потока."""
        return sys.stderr

    @stream.setter
    def stream(self, stream: TextIO) -> None:
        """``StreamHandler`` сохраняет поток один раз; читается свойство выше."""

    def emit(self, record: logging.LogRecord) -> None:
        """Маршрутизирует запись через structlog либо пишет в stderr."""
        from src.backend.infrastructure.logging.router import is_router_configured

        if getattr(_in_structlog, "active", False):
            # structlog вернул эту запись в мост (в его конфигурации нет
            # маркера structlog-записи): пишем текстом, не повторяя вызов.
            logging.StreamHandler.emit(self, record)
        elif is_router_configured() and not record.name.startswith("logging."):
            self._emit_through_structlog(record)
        elif record.levelno >= logging.WARNING:
            super().emit(record)

    def _emit_through_structlog(self, record: logging.LogRecord) -> None:
        """Повторяет вызов через structlog; при сбое — текст с маскировкой в stderr."""
        _in_structlog.active = True
        try:
            import structlog

            fields = {
                key: value
                for key, value in record.__dict__.items()
                if key not in _LOG_RECORD_ATTRS and key not in _STRUCTLOG_OWN_FIELDS
            }
            if record.exc_info:
                fields["exc_info"] = record.exc_info
            if record.stack_info:
                fields["stack_info"] = record.stack_info
            method_name = _method_for(record.levelno)
            if record.levelname.lower() != method_name:
                # Кастомный уровень: исходное имя сохраняется в поле события.
                fields["level_name"] = record.levelname
            getattr(structlog.get_logger(record.name), method_name)(
                record.getMessage(), **fields
            )
        except Exception:
            logging.StreamHandler.emit(self, record)
        finally:
            _in_structlog.active = False

    def handleError(self, record: logging.LogRecord) -> None:
        """Сообщает о невыведенной записи без её текста: в тексте может быть PII.

        Стандартный ``handleError`` печатает исходные ``msg`` и ``args`` —
        например, когда запись не удалось отформатировать.
        """
        error = sys.exc_info()[1]
        try:
            sys.stderr.write(
                "--- запись лога не выведена "
                f"({record.name}, {record.levelname}, "
                f"{type(error).__name__ if error else 'ошибка вывода'}) ---\n"
            )
        except OSError:
            pass

    def format(self, record: logging.LogRecord) -> str:
        """Сообщение, traceback и stack_info маскируются той же функцией, что structlog-события."""
        from src.backend.infrastructure.observability.pii_filter import (
            redact_for_observability,
        )

        masked = copy.copy(record)
        masked.msg = redact_for_observability(record.getMessage())
        masked.args = None
        if record.exc_info and record.exc_info[1] is not None:
            masked.exc_info = record.exc_info
            masked.exc_text = redact_for_observability(
                "".join(traceback.format_exception(record.exc_info[1]))
            )
        elif record.exc_info:
            # Вырожденный ``exc_info=(None, None, None)`` нечем отрендерить.
            masked.exc_info = None
            masked.exc_text = None
        masked.stack_info = redact_for_observability(record.stack_info)
        return super().format(masked)


class StructlogLogger(LoggerProtocol):
    """Обёртка structlog.BoundLogger под LoggerProtocol.

    Compat shim: поддерживает **и** kwargs-only API structlog
    (``logger.info("msg", key=val)``), **и** stdlib-style позиционные args
    (``logger.info("msg %s", arg)``). При наличии ``*args`` — выполняется
    ``msg % args`` форматирование (как в stdlib ``logging``), результат
    передаётся в structlog как plain message.

    Также корректно обрабатывает ``exc_info=True`` (через structlog kwarg).
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def name(self) -> str:
        """Обратная совместимость: ``logger.name`` → structlog logger name."""
        # Приоритет — собственный ``.name`` объекта. Раньше первой шла проверка
        # ``_logger``, но у ``structlog.BoundLoggerLazyProxy`` этот атрибут
        # существует и равен ``None`` до биндинга, поэтому
        # ``getattr(inner._logger, "name", default)`` молча возвращал имя класса
        # прокси ('BoundLoggerLazyProxy') вместо настоящего имени логгера —
        # хотя ``inner.name`` содержал корректное значение.
        inner = self._inner
        direct = getattr(inner, "name", None)
        if isinstance(direct, str) and direct:
            return direct
        # structlog.BoundLogger хранит имя в self._inner._logger.name (stdlib обёртка)
        inner_logger = getattr(inner, "_logger", None)
        if inner_logger is not None:
            nested = getattr(inner_logger, "name", None)
            if isinstance(nested, str) and nested:
                return nested
        return inner.__class__.__name__

    @staticmethod
    def _format(
        msg: str, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        """Compat shim: stdlib-style ``%`` formatting → structlog kwargs.

        Returns:
            (formatted_message, merged_kwargs) — готово к передаче в structlog.

        """
        if not args:
            return msg, kwargs
        try:
            formatted = msg % args
            return formatted, kwargs
        except TypeError, ValueError:
            # msg не содержит %-placeholders ИЛИ args не подходят — отдаём как есть
            # (structlog не упадёт; при рендере JSON просто увидит str)
            return msg, {**kwargs, "args": list(args)}

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log debug message.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.debug(formatted, **merged)

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log info message.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.info(formatted, **merged)

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log warning message.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.warning(formatted, **merged)

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log error message.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.error(formatted, **merged)

    def exception(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log exception with traceback.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        # stdlib-семантика: exception() по умолчанию exc_info=True
        merged.setdefault("exc_info", True)
        self._inner.exception(formatted, **merged)

    def critical(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log critical message.

        Args:
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.critical(formatted, **merged)

    def log(self, level: int, msg: str, *args: Any, **kwargs: Any) -> None:
        """Log message at specified level.

        Args:
            level: Logging level.
            msg: Message format string.
            *args: Format arguments.
            **kwargs: Additional keyword arguments.

        """
        formatted, merged = self._format(msg, args, kwargs)
        self._inner.log(level, formatted, **merged)

    def isEnabledFor(self, level: int) -> bool:
        """True if level enabled в structlog config."""
        return self._inner.isEnabledFor(level)

    def bind(self, **kwargs: Any) -> StructlogLogger:
        """Метод bind (см. signature)."""
        return StructlogLogger(self._inner.bind(**kwargs))


class StructlogGraylogBackend(BaseLoggerBackend):
    """Structlog + Graylog (GELF) бэкенд.

    Настраивает structlog pipeline:
    1. Привязка контекста (environment, hostname)
    2. Добавление timestamp, log_level, caller_info
    3. JSON-рендеринг
    4. Вывод в: Graylog (GELF UDP/TLS) + console + файл
    """

    def __init__(self) -> None:
        self._configured = False
        self._loggers: dict[str, StructlogLogger] = {}

    def configure(
        self,
        *,
        host: str = "",
        port: int | None = None,
        use_tls: bool = False,
        ca_bundle: str | None = None,
        level: str = "INFO",
        environment: str | None = None,
        log_file: str | None = None,
        log_dir: str | None = None,
        debug: bool = False,
        logger_names: list[str] | None = None,
        required_fields: list[str] | None = None,
        **_extra: Any,
    ) -> None:
        """Настраивает structlog + stdlib logging бэкенды.

        В режиме без ``debug`` добавляет обработчик записей обычных
        ``logging``-логгеров (:class:`_StdlibRecordHandler`): они идут в
        sink-и, как structlog-события.

        Args:
            required_fields: Поля, обязательные в каждом log-event.
                Отсутствующие дозаполняются значением ``"unknown"``
                (семантика legacy ``SafeFormatter``). Если ``None`` —
                берётся из ``settings.logging.required_fields``.
            environment: Имя окружения. Если ``None`` — берётся из
                ``settings.app.environment`` (ADR-0392); при недоступных
                настройках — ``"production"``.
        """
        # ADR-0392: окружение по умолчанию — из профиля, а не константа.
        if environment is None:
            environment = _resolve_default_environment()
        # Use settings defaults if not provided.
        # Lazy + failure-tolerant (fix circular import, 2026-09-23): при
        # инициализации из config_loader → core.logging → structlog_backend
        # пакет core.config.services ещё не импортирован (settings-классы
        # наследуют недоинициализированный config_loader) → дефолты.
        try:
            from src.backend.core.config.services.logging import log_settings

            if port is None:
                port = log_settings.port
            if required_fields is None:
                required_fields = list(log_settings.required_fields)
        except ImportError:
            if port is None:
                port = 514  # syslog UDP default; переопределяется настройками
        try:
            import structlog
        except ImportError as exc:
            raise ImportError(
                "structlog не установлен. Добавьте: pip install structlog"
            ) from exc

        from socket import gethostname

        hostname = gethostname()

        # stdlib logging handlers
        handlers: list[logging.Handler] = []

        # Graylog GELF handler
        if host and port:
            try:
                import graypy

                handler_cls = (
                    graypy.GELFTLSHandler if use_tls else graypy.GELFUDPHandler
                )
                gelf_kwargs: dict[str, Any] = {}
                if use_tls and ca_bundle:
                    gelf_kwargs["ca_certs"] = ca_bundle
                gelf_handler = handler_cls(host, port, **gelf_kwargs)
                handlers.append(gelf_handler)
            except ImportError:
                pass

        # Console handler
        if debug:
            console = logging.StreamHandler(sys.stdout)
            console.setLevel(logging.DEBUG)
            handlers.append(console)
        else:
            # Без консольного обработчика stdlib-записи некому выводить.
            handlers.append(_StdlibRecordHandler())

        # File handler
        if log_file and log_dir:
            from pathlib import Path

            log_path = Path(log_dir)
            filename = str(log_path / log_file)
            try:
                log_path.mkdir(parents=True, exist_ok=True)
                file_handler = logging.handlers.TimedRotatingFileHandler(
                    filename=filename,
                    when="midnight",
                    interval=1,
                    backupCount=7,
                    encoding="utf-8",
                )
            except OSError as exc:
                # Недоступный лог-файл не должен ронять конфигурацию
                # logging-стека (регрессия стенда 2026-10-29: bind-mount
                # ``.run`` принадлежал uid=1000, процесс работал как
                # uid=10001 → весь logging-стек падал на старте).
                logging.getLogger(__name__).warning(
                    "Файловый лог недоступен (%s): %s — запись в файл отключена",
                    filename,
                    exc,
                )
            else:
                handlers.append(file_handler)

        # Configure stdlib root logger.
        # (audit HIGH-09): раньше здесь стоял
        # ``logging.basicConfig(..., force=True)``, что запрещено V15-доктриной
        # и опасно: ``force=True`` сносит обработчики, установленные
        # централизованным ``init_application_logging()``, а
        # результат зависит от порядка импортов. Ниже — эквивалентная ручная
        # настройка root-логгера без побочных эффектов на чужие handler'ы.
        log_level = getattr(logging, level.upper(), logging.INFO)
        root_logger = logging.getLogger()
        root_logger.setLevel(log_level)
        for existing in root_logger.handlers[:]:
            root_logger.removeHandler(existing)
        for h in handlers:
            root_logger.addHandler(h)

        # Configure per-name loggers
        names = logger_names or []
        for name in names:
            stdlib_logger = logging.getLogger(name)
            stdlib_logger.setLevel(log_level)
            stdlib_logger.propagate = False
            for h in stdlib_logger.handlers[:]:
                stdlib_logger.removeHandler(h)
            for h in handlers:
                stdlib_logger.addHandler(h)

        # Correlation context injector
        def _inject_correlation(
            logger: Any, method_name: str, event_dict: dict
        ) -> dict:
            """Автоматически добавляет correlation_id/request_id/tenant_id в каждый лог."""
            try:
                from src.backend.infrastructure.observability.correlation import (
                    get_correlation_id,
                    get_request_id,
                    get_tenant_id,
                )

                if cid := get_correlation_id():
                    event_dict.setdefault("correlation_id", cid)
                if rid := get_request_id():
                    event_dict.setdefault("request_id", rid)
                if tid := get_tenant_id():
                    event_dict.setdefault("tenant_id", tid)
            except ImportError, AttributeError:
                pass
            return event_dict

        # Structlog pipeline.
        #
        # После всех обогащающих processor'ов и
        # ДО ``wrap_for_formatter`` подключаем :func:`route_to_sinks`.
        # Sinks получают финальный обогащённый event_dict (с timestamp,
        # log_level, correlation_id, …) и сами решают, как сериализовать
        # его в свой транспорт. Если глобальный :class:`SinkRouter`
        # ещё не инициализирован, ``route_to_sinks`` работает как no-op
        # (см. :func:`is_router_configured`).
        #
        # (MINIMAX plan): import обёрнут в функцию
        # ``_route_to_sinks_lazy`` для устранения circular import при
        # cold-start (см. ADR-0312). ``route_to_sinks`` импортирует
        # ``core.interfaces.log_sink`` → triggers ``get_logger(__name__)``
        # → triggers ``configure()`` → deadlock.
        def _route_to_sinks_lazy(
            logger: Any, method_name: str, event_dict: dict[str, Any]
        ) -> dict[str, Any]:
            from src.backend.infrastructure.logging.router import route_to_sinks

            return route_to_sinks(logger, method_name, event_dict)

        def _mask_pii_lazy(
            logger: Any, method_name: str, event_dict: dict[str, Any]
        ) -> dict[str, Any]:
            from src.backend.infrastructure.observability.pii_filter import mask_pii

            return mask_pii(logger, method_name, event_dict)

        # required_fields: каждый log-event обязан содержать все
        # поля, объявленные в конфиге (``log.required_fields``). Отсутствующие
        # дозаполняются ``"unknown"`` — та же семантика, что и в legacy-пути
        # (``external_apis/logging_service.SafeFormatter``).
        required = list(required_fields or [])

        def _ensure_required_fields(
            logger: Any, method_name: str, event_dict: dict[str, Any]
        ) -> dict[str, Any]:
            """Дозаполняет отсутствующие обязательные поля значением ``"unknown"``."""
            for field in required:
                event_dict.setdefault(field, "unknown")
            return event_dict

        shared_processors: list[Any] = [
            structlog.contextvars.merge_contextvars,
            # После merge_contextvars: значения, привязанные через
            # bind_contextvars (environment/hostname), уже в event_dict и
            # не должны затираться дефолтом.
            *([_ensure_required_fields] if required else []),
            _inject_correlation,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.ExtraAdder(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            # Превращает ``exc_info`` (True / exception / sys.exc_info() tuple)
            # в строковый ключ ``exception`` с отрендеренным traceback.
            # Без этого процессора ``exc_info`` остаётся обычным ключом
            # event_dict и рендерится как ``"exc_info": true`` — traceback
            # теряется полностью (LogRecord.exc_info тоже пуст), т.е. ни
            # ``logger.error(..., exc_info=True)``, ни ``logger.exception()``
            # не дают стека в логах. Проверено runtime-репро на текущем HEAD.
            # Размещён ДО ``_mask_pii_lazy`` — traceback проходит ту же
            # PII-редакцию, что и остальные значения.
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            # V15 S1: PII redaction перед роутингом в backends.
            # Маскирует email/phone/passport/snils/inn/card во всём event_dict.
            _mask_pii_lazy,
            _route_to_sinks_lazy,
        ]

        if debug:
            renderer = structlog.dev.ConsoleRenderer()
        else:
            renderer = structlog.processors.JSONRenderer()  # type: ignore[assignment]

        structlog.configure(
            processors=[
                *shared_processors,
                structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
            ],
            logger_factory=structlog.stdlib.LoggerFactory(),
            wrapper_class=structlog.stdlib.BoundLogger,
            cache_logger_on_first_use=True,
            context_class=dict,
        )

        # Bind default context
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            environment=environment, hostname=hostname
        )

        # Formatter for stdlib handlers
        formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                renderer,
            ]
        )
        for h in handlers:
            # Обработчик stdlib-записей форматирует сам (текст + маскировка PII).
            if not isinstance(h, _StdlibRecordHandler):
                h.setFormatter(formatter)

        self._configured = True

    def get_logger(self, name: str) -> StructlogLogger:
        """Возвращает structlog-логгер с привязанным именем."""
        if name in self._loggers:
            return self._loggers[name]

        try:
            import structlog

            inner = structlog.get_logger(name)
        except ImportError:
            import logging as _logging

            inner = _logging.getLogger(name)

        logger = StructlogLogger(inner)
        self._loggers[name] = logger
        return logger

    def shutdown(self) -> None:
        """Завершает работу — flush всех handler'ов + sync-close GELF sink'ов.

        GELF FD leak: вызывает
        :meth:`GraylogGelfLogSink.close_sync` для всех активных sink'ов,
        зарегистрированных в :class:`SinkRouter` (без event loop, sync
        path). Это гарантирует закрытие persistent UDP/TCP сокетов
        даже при вызове из ``atexit`` / signal-handler / sync-контекста,
        когда ``asyncio.to_thread`` уже не сработает.
        """
        # 1) sync-close GELF sinks (если router инициализирован)
        try:
            from src.backend.infrastructure.logging.router import (
                get_router,
                is_router_configured,
            )

            if is_router_configured():
                router = get_router()
                for sink in router._sinks:
                    if hasattr(sink, "close_sync"):
                        try:
                            sink.close_sync()
                        except (OSError, RuntimeError, AttributeError) as sink_exc:
                            # D-AUDIT-1027: narrow exceptions + observability.
                            # OSError — sink close failure, RuntimeError —
                            # sink unavailable, AttributeError — API change.
                            import logging as _stdlogging

                            _stdlogging.getLogger(__name__).debug(
                                "structlog_backend.sink_close_sync_failed",
                                extra={"error": str(sink_exc)},
                            )
        except (ImportError, AttributeError, RuntimeError) as router_exc:
            # D-AUDIT-1027: см. выше — outer для router access.
            # ImportError — router module missing, AttributeError —
            # API change, RuntimeError — router unavailable.
            # router может быть ещё не инициализирован — no-op
            import logging as _stdlogging

            _stdlogging.getLogger(__name__).debug(
                "structlog_backend.router_access_failed",
                extra={"error": str(router_exc)},
            )

        # 2) flush + close stdlib handlers
        for handler in logging.root.handlers[:]:
            try:
                handler.flush()
                handler.close()
            except (OSError, RuntimeError, AttributeError, TypeError) as handler_exc:
                # D-AUDIT-1026: narrow exceptions + observability.
                # OSError — handler flush failure, RuntimeError —
                # handler unavailable, AttributeError — handler API
                # change, TypeError — wrong arg type.
                import logging as _stdlogging

                _stdlogging.getLogger(__name__).debug(
                    "structlog_backend.handler_flush_close_failed",
                    extra={"error": str(handler_exc)},
                )

        self._loggers.clear()
        self._configured = False
