"""DSL processor ``dlq_scan`` — чтение записей DLQ для replay-сценариев.

Источник — сервис ``"dlq_reader"`` в ``svcs_registry`` с методом
``scan(queue, limit) -> list[dict]`` (dev/test — in-memory реализация,
prod — Kafka/ClickHouse-backed reader). Без зарегистрированного reader'а
шаг делает ``exchange.fail`` с инструкцией — тихо «успешный» пустой
replay недопустим.
"""

from __future__ import annotations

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
        from src.backend.core.svcs_registry import get_service, has_service

        if not has_service(_READER_KEY):
            exchange.fail(
                "dlq_scan: DLQ-reader не зарегистрирован — зарегистрируйте "
                "сервис 'dlq_reader' с методом scan(queue, limit) в "
                "svcs_registry (dev/test: InMemoryDLQReader)"
            )
            return
        reader = get_service(_READER_KEY)
        records = await reader.scan(self._queue, limit=self._limit)
        self.set_result(exchange, self._to, list(records))

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"queue": self._queue}
        if self._limit is not None:
            spec["limit"] = self._limit
        spec["to"] = self._to
        return {"dlq_scan": spec}
