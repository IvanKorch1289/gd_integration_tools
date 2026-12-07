"""Макрос ``safe_action`` ограничивает каждую попытку ``timeout_seconds``.

Параметр был описан в docstring, но не применялся: «зависшее» действие блокировало
маршрут на неограниченное время. Теперь попытка — ``TimeoutProcessor`` вокруг
``DispatchActionProcessor`` внутри ``RetryProcessor``; шаг остаётся сериализуемым.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
import yaml

from src.backend.dsl.blueprints.macros import safe_action
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange, ExchangeStatus, Message
from src.backend.dsl.engine.processors import (
    DispatchActionProcessor,
    RetryProcessor,
    TimeoutProcessor,
)
from src.backend.dsl.yaml_loader import load_pipeline_from_yaml


class _SlowRegistry:
    """Реестр действий, чей ``dispatch`` «зависает» дольше таймаута попытки."""

    def __init__(self) -> None:
        self.calls = 0

    async def dispatch(self, command: Any) -> dict[str, Any]:
        self.calls += 1
        await asyncio.sleep(5.0)
        return {"done": True}


def _pipeline(timeout_seconds: float) -> Any:
    return safe_action(
        "orders.slow", "orders.process", max_retries=2, timeout_seconds=timeout_seconds
    )


def test_timeout_wraps_each_attempt() -> None:
    """Попытка — ``TimeoutProcessor(timeout_seconds)`` вокруг вызова действия."""
    (step,) = _pipeline(7).processors
    assert isinstance(step, RetryProcessor)
    (attempt,) = step._processors
    assert isinstance(attempt, TimeoutProcessor)
    assert attempt._seconds == 7
    (call,) = attempt._processors
    assert isinstance(call, DispatchActionProcessor)
    assert call.action == "orders.process"


@pytest.mark.asyncio
async def test_timed_out_action_is_retried_and_fails() -> None:
    """Действие дольше таймаута не ждём: попытки повторяются, маршрут провален."""
    registry = _SlowRegistry()
    exchange = Exchange(in_message=Message(body={"order": 1}))
    (step,) = _pipeline(0.05).processors

    started = time.monotonic()
    await step.process(
        exchange, ExecutionContext(route_id="orders.slow", action_registry=registry)
    )

    assert time.monotonic() - started < 3.0
    assert registry.calls == 2
    assert exchange.status == ExchangeStatus.failed
    assert exchange.error is not None and "2 attempts failed" in exchange.error


def test_timeout_step_survives_round_trip() -> None:
    """Шаг сериализуется в YAML и собирается обратно с тем же таймаутом."""
    dump = _pipeline(3).to_dict()
    assert dump["processors"][0]["retry"]["processors"][0]["timeout"]["seconds"] == 3

    rebuilt = load_pipeline_from_yaml(yaml.safe_dump(dump, sort_keys=False))
    (attempt,) = rebuilt.processors[0]._processors
    assert isinstance(attempt, TimeoutProcessor)
    assert attempt._seconds == 3
