"""DSL processor ``dlq_scan`` — чтение записей DLQ для replay-сценариев.

Источник — сервис ``"dlq_reader"`` в ``svcs_registry`` с методом
``scan(queue, limit) -> list[dict]`` (prod — Kafka/ClickHouse-backed
reader). Без зарегистрированного reader'а шаг делает ``exchange.fail``
с инструкцией — тихо «успешный» пустой replay недопустим; ``None``
вместо списка — тоже fail (контракт читателя).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("DlqScanProcessor",)

_READER_KEY = "dlq_reader"


class DlqScanProcessor(BaseProcessor):
    """Считать записи DLQ ``queue`` (до ``limit``) в ``body.<to>``."""

    def __init__(
        self,
        *,
        queue: str,
        limit: int | None = None,
        to: str = "body.batch",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"dlq_scan:{queue}")
        self._queue = queue
        self._limit = limit
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Считать DLQ-записи через зарегистрированный reader."""
        import inspect

        from src.backend.core.svcs_registry import get_service

        try:
            reader = get_service(_READER_KEY)
        except KeyError:
            exchange.fail(
                "dlq_scan: DLQ-reader не зарегистрирован — зарегистрируйте "
                "фабрику в svcs_registry: register_factory('dlq_reader', "
                "<ваша фабрика читателя DLQ>) с методом scan(queue, limit) "
                "-> list[dict]"
            )
            return
        except Exception as exc:  # noqa: BLE001 — фабрика упала при инстанцировании
            exchange.fail(
                f"dlq_scan: DLQ-reader недоступен: {type(exc).__name__}: {exc}"
            )
            return
        try:
            if inspect.iscoroutinefunction(reader.scan):
                records = await reader.scan(self._queue, limit=self._limit)
            else:
                # sync-ридер (scan → list): в поток, «await list» — TypeError
                records = await asyncio.to_thread(
                    reader.scan, self._queue, limit=self._limit
                )
            if records is None:
                # None — нарушение контракта scan -> list (пустая DLQ — []),
                # а не «молча пустой replay»
                exchange.fail(
                    "dlq_scan: reader вернул None — контракт scan(queue, limit) "
                    "требует list (пустая очередь — пустой список)"
                )
                return
        except Exception as exc:  # noqa: BLE001 — шаг обязан fail, не ронять маршрут
            exchange.fail(f"dlq_scan: {type(exc).__name__}: {exc}")
            return
        self.set_result(exchange, self._to, list(records))

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"queue": self._queue}
        if self._limit is not None:
            spec["limit"] = self._limit
        spec["to"] = self._to
        return {"dlq_scan": spec}
