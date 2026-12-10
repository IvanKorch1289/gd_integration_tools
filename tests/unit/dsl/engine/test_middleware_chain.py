"""Контракты MiddlewareChain: симметрия before/after при сбое в before().

Если ``before()`` очередного middleware падает, ``after()`` обязаны
получить все предыдущие (с error) — иначе открытые span'ы/ресурсы
остаются висеть (утечка в TracingMiddleware: ``_spans`` растёт без
предела).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.backend.dsl.engine.middleware import MiddlewareChain


class _RecordingMiddleware:
    def __init__(self, name: str, *, fail_before: bool = False) -> None:
        self.name = name
        self.fail_before = fail_before
        self.after_calls: list[dict[str, Any]] = []

    async def before(
        self, processor_name: str, exchange: Any, context: Any
    ) -> None:
        if self.fail_before:
            raise RuntimeError(f"before failed: {self.name}")

    async def after(
        self,
        processor_name: str,
        exchange: Any,
        context: Any,
        error: Exception | None,
        duration_ms: float,
    ) -> None:
        self.after_calls.append(
            {"processor": processor_name, "error": error, "duration_ms": duration_ms}
        )


class _NoopProcessor:
    name = "proc"

    async def process(self, exchange: Any, context: Any) -> None:
        return None


@pytest.mark.asyncio
async def test_after_runs_when_later_before_fails() -> None:
    first = _RecordingMiddleware("first")
    second = _RecordingMiddleware("second", fail_before=True)
    chain = MiddlewareChain([first, second])

    with pytest.raises(RuntimeError, match="before failed: second"):
        await chain.execute(_NoopProcessor(), MagicMock(), MagicMock())

    assert len(first.after_calls) == 1, (
        "after() первого middleware не вызван после сбоя before() второго — "
        "открытые span/ресурсы утекают"
    )
    assert isinstance(first.after_calls[0]["error"], RuntimeError)
    assert second.after_calls == []


@pytest.mark.asyncio
async def test_after_runs_for_all_on_processor_error() -> None:
    first = _RecordingMiddleware("first")

    class _FailingProcessor:
        name = "failing"

        async def process(self, exchange: Any, context: Any) -> None:
            raise ValueError("boom")

    chain = MiddlewareChain([first])
    with pytest.raises(ValueError, match="boom"):
        await chain.execute(_FailingProcessor(), MagicMock(), MagicMock())

    assert len(first.after_calls) == 1
    assert isinstance(first.after_calls[0]["error"], ValueError)
