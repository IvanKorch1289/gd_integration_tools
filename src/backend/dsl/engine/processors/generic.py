# ruff: noqa: F401 — false positive (optional-import probe / re-export / availability check)
"""Универсальные неспецифические процессоры: shadow mode, bulkhead,
lineage, SSE, schema validation, A/B test router, feature flag guard.

Эти процессоры не привязаны к банковскому домену и полезны в любом
интеграционном сценарии.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from typing import Any, ClassVar

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor, run_sub_processors


class BulkheadTimeoutError(asyncio.TimeoutError):
    """Bulkhead не освободил слот за отведённое время.

    Наследуется от :class:`asyncio.TimeoutError` для backward-compat
    с ``except TimeoutError``, но имеет конкретный type для диагностики
    и метрик (bulkhead name, timeout).
    """

    def __init__(self, message: str, *, bulkhead: str, timeout_s: float) -> None:
        super().__init__(message)
        self.bulkhead = bulkhead
        self.timeout_s = timeout_s


__all__ = (
    "AbTestRouterProcessor",
    "BulkheadProcessor",
    "FeatureFlagGuardProcessor",
    "LineageTrackerProcessor",
    "SchemaValidateProcessor",
    "ShadowModeProcessor",
    "SseSourceProcessor",
)

logger = get_logger("dsl.generic")


class ShadowModeProcessor(BaseProcessor):
    """Исполняет вложенные процессоры в «теневом режиме» — без side effects.

    Любые write-операции (HTTP POST/PUT, DB insert, file write) в ветке
    получают пометку `exchange.properties["shadow_mode"] = True`; процессоры,
    её поддерживающие, должны пропускать побочные эффекты и только логировать.

    Используется для канареечного тестирования пайплайна на продовом трафике.
    """

    def __init__(self, processors: list[BaseProcessor]) -> None:
        super().__init__(name="shadow_mode")
        self._processors = processors

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Запустить nested processors в shadow mode (read-only dry-run).

        Args:
            exchange: Текущий exchange.
            context: Контекст исполнения workflow.

        Side Effects:
            - ``exchange.properties["shadow_mode"]`` устанавливается в ``True``
              на время выполнения nested processors.
            - Восстанавливается исходное значение ``shadow_mode`` после
              завершения (даже при exception).

        Notes:
            Nested processors, поддерживающие shadow flag, должны пропускать
            side effects и только логировать попытки.

        """
        was_shadow = exchange.get_property("shadow_mode", False)
        exchange.set_property("shadow_mode", True)
        try:
            await run_sub_processors(self._processors, exchange, context)
        finally:
            exchange.set_property("shadow_mode", was_shadow)


class BulkheadProcessor(BaseProcessor):
    """Ограничивает одновременное выполнение вложенной ветки на уровне всего процесса.

    Защищает внешних провайдеров от перегрузки при всплеске трафика:
    если concurrency исчерпан, новые запросы ждут или получают ошибку.

    Реализован через asyncio.Semaphore — общий на имя bulkhead'а.
    """

    _semaphores: ClassVar[dict[str, asyncio.Semaphore]] = {}

    def __init__(
        self,
        name: str,
        limit: int,
        processors: list[BaseProcessor],
        wait: bool = True,
        timeout: float | None = None,
    ) -> None:
        super().__init__(name=f"bulkhead:{name}")
        if limit < 1:
            raise ValueError("limit должен быть >= 1")
        self.bulkhead_name = name
        self.limit = limit
        self._processors = processors
        self.wait = wait
        self.timeout = timeout

    def _get_semaphore(self) -> asyncio.Semaphore:
        sem = self._semaphores.get(self.bulkhead_name)
        if sem is None or sem._value > self.limit:
            sem = asyncio.Semaphore(self.limit)
            self._semaphores[self.bulkhead_name] = sem
        return sem

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: BulkheadProcessor processor.

        ADR-0305: ``self.timeout`` сужается через ``min(timeout, budget.remaining())``.
        Admission control: budget expired → ``BulkheadTimeoutError`` без ожидания.
        """
        # ADR-0305: narrow bulkhead timeout by remaining deadline budget.
        effective_timeout: float | None = self.timeout
        try:
            from src.backend.core.async_utils.deadline_budget import (
                DeadlineExpiredError,
            )
            from src.backend.core.request_context import RequestContext

            ctx = RequestContext.current()
            if ctx is not None and ctx.deadline_budget is not None:
                remaining = ctx.deadline_budget.remaining()
                if remaining <= 0.0:
                    # Deadline budget истёк — admission control: мгновенный BulkheadTimeoutError.
                    raise BulkheadTimeoutError(
                        f"Bulkhead '{self.bulkhead_name}' skipped: deadline budget exhausted",
                        bulkhead=self.bulkhead_name,
                        timeout_s=self.timeout,
                    )
                if self.timeout is not None:
                    effective_timeout = min(self.timeout, remaining)
        except DeadlineExpiredError:
            raise
        except BulkheadTimeoutError:
            raise
        except Exception:
            # Не ломаем bulkhead при недоступности RequestContext.
            pass

        sem = self._get_semaphore()
        if not self.wait and sem.locked():
            raise RuntimeError(f"Bulkhead '{self.bulkhead_name}' исчерпан")

        acquire = sem.acquire()
        if effective_timeout:
            try:
                await asyncio.wait_for(acquire, timeout=effective_timeout)
            except TimeoutError:
                raise BulkheadTimeoutError(
                    f"Bulkhead '{self.bulkhead_name}' не освободился за {effective_timeout}s",
                    bulkhead=self.bulkhead_name,
                    timeout_s=effective_timeout,
                )
        else:
            await acquire
        try:
            await run_sub_processors(self._processors, exchange, context)
        finally:
            sem.release()


class LineageTrackerProcessor(BaseProcessor):
    """Фиксирует происхождение данных: какой pipeline и processor положил значение.

    В `exchange.properties["_lineage"]` дописывается запись
    {"route_id": ..., "processor": ..., "at": ...} каждый раз, когда
    пайплайн проходит через этот процессор.

    Упрощает data governance: по результату можно восстановить путь.
    """

    def __init__(self, tag: str = "step") -> None:
        super().__init__(name=f"lineage:{tag}")
        self.tag = tag

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: LineageTrackerProcessor processor."""
        lineage: list[dict[str, Any]] = exchange.get_property("_lineage", [])
        lineage.append(
            {
                "route_id": getattr(exchange.meta, "route_id", None)
                if exchange.meta
                else None,
                "tag": self.tag,
            }
        )
        exchange.set_property("_lineage", lineage)


class SseSourceProcessor(BaseProcessor):
    """Source-процессор для Server-Sent Events.

    Сам процессор — маркер; реальное подключение к SSE-stream'у
    делегируется в сервис через action.
    """

    def __init__(self, url: str, event_types: list[str] | None = None) -> None:
        super().__init__(name=f"sse:{url}")
        self.url = url
        self.event_types = event_types or []

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: SseSourceProcessor processor."""
        exchange.set_property("sse_url", self.url)
        exchange.set_property("sse_event_types", self.event_types)
        exchange.set_property("dispatch_action", "sse.consume")


class SchemaValidateProcessor(BaseProcessor):
    """Валидация body по JSON Schema (Draft 2020-12).

    Использует библиотеку jsonschema, если она установлена; иначе —
    минимальная проверка (type + required). Для строгих контрактов
    рекомендуется переключиться на Pydantic через `.validate()`.
    """

    def __init__(self, schema: dict[str, Any]) -> None:
        super().__init__(name="schema_validate")
        self.schema = schema
        try:
            import jsonschema

            self._strict = True
        except ImportError:
            self._strict = False

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: SchemaValidateProcessor processor."""
        body = exchange.in_message.body
        if self._strict:
            import jsonschema

            jsonschema.validate(instance=body, schema=self.schema)
            return

        # Fallback: минимальная проверка type + required
        expected = self.schema.get("type")
        if expected == "object" and not isinstance(body, dict):
            raise ValueError(f"body must be object, got {type(body).__name__}")
        required = self.schema.get("required") or []
        if isinstance(body, dict):
            missing = [k for k in required if k not in body]
            if missing:
                raise ValueError(f"Missing required fields: {missing}")

    def to_spec(self) -> dict[str, Any] | None:
        """Сериализовать шаг как ``{"schema_validate": {schema}}``."""
        return {"schema_validate": {"schema": self.schema}}


class AbTestRouterProcessor(BaseProcessor):
    """Стабильная маршрутизация X% трафика на вариант B.

    Хэш ключа (по умолчанию — идентификатор exchange) mod 100 сравнивается
    с `split_percent`: если меньше — вариант B, иначе — вариант A.

    Стабильно: один и тот же ключ всегда попадает в одну ветку.
    """

    def __init__(
        self,
        variant_a: list[BaseProcessor],
        variant_b: list[BaseProcessor],
        split_percent: int = 50,
        key_fn: Callable[[Exchange[Any]], str] | None = None,
    ) -> None:
        super().__init__(name="ab_test")
        if not 0 <= split_percent <= 100:
            raise ValueError("split_percent: 0..100")
        self._a = variant_a
        self._b = variant_b
        self.split_percent = split_percent
        self._key_fn = key_fn or (
            lambda ex: str(getattr(ex.meta, "exchange_id", "") or id(ex))
        )

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: AbTestRouterProcessor processor."""
        key = self._key_fn(exchange)
        bucket = (
            int(hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest(), 16) % 100
        )
        variant = "B" if bucket < self.split_percent else "A"
        exchange.set_property("ab_variant", variant)
        branch = self._b if variant == "B" else self._a
        await run_sub_processors(branch, exchange, context)


class FeatureFlagGuardProcessor(BaseProcessor):
    """Пропускает вложенную ветку только если feature-flag включен.

    Источник флагов — callable `resolver(flag_name) -> bool`.
    Если флаг выключен, ветка пропускается (no-op), exchange не меняется.
    """

    def __init__(
        self,
        flag: str,
        processors: list[BaseProcessor],
        resolver: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__(name=f"ff_guard:{flag}")
        self.flag = flag
        self._processors = processors
        self._resolver = resolver

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: FeatureFlagGuardProcessor processor."""
        enabled = False
        if self._resolver:
            try:
                enabled = bool(self._resolver(self.flag))
            except Exception as exc:
                # D-AUDIT-14401 fix: narrow от bare
                # 'except Exception: _' (swallow'ил exc_type/exc_msg) +
                # structured warn log. Feature flag resolver — user
                # callback, может fail с любым exception.
                logger.warning(
                    "feature flag resolver failed for %s (exc_type=%s exc_msg=%s)",
                    self.flag,
                    type(exc).__name__,
                    exc,
                )
        else:
            flags = exchange.get_property("_feature_flags") or {}
            enabled = bool(flags.get(self.flag, False))

        if not enabled:
            return
        await run_sub_processors(self._processors, exchange, context)
