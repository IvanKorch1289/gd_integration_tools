"""Модуль содержит ``PollingConsumerProcessor`` — вызов action из DSL-пайплайна.
За один вызов ``process`` процессор собирает ``ActionCommandSchema`` (action
и payload) и диспатчит его через ``context.action_registry.dispatch``,
пробрасывая principal и permissions из ``ExecutionContext`` в ``meta``.
Списковый результат можно отфильтровать ``filter_fn``; результат пишется
в body и в свойство ``result_property`` (по умолчанию ``polled_data``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_comp_logger = get_logger("dsl.components")


class PollingConsumerProcessor(BaseProcessor):
    """Camel Polling Consumer — periodically calls an action and feeds results into pipeline."""

    def __init__(
        self,
        source_action: str,
        *,
        payload: dict[str, Any] | None = None,
        filter_fn: Callable[[Any], bool] | None = None,
        result_property: str = "polled_data",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"poll:{source_action}")
        self._action = source_action
        self._payload = payload or {}
        self._filter_fn = filter_fn
        self._result_property = result_property

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Метод process (см. signature).

        Пробрасываем principal/permissions
        из ExecutionContext в ActionCommandSchema.meta. Раньше DSL-routed
        actions через ``PollingConsumerProcessor`` получали anonymous
        principal/permissions → Tier-1/2 actions с permission checks теряли
        auth context (как в DispatchActionProcessor).
        """
        from src.backend.schemas.invocation import (
            ActionCommandMetaSchema,
            ActionCommandSchema,
        )

        command = ActionCommandSchema(
            action=self._action,
            payload=self._payload,
            meta=ActionCommandMetaSchema(
                principal=context.principal, permissions=list(context.permissions)
            ),
        )
        try:
            result = await context.action_registry.dispatch(command)
        except (KeyError, Exception) as exc:
            exchange.fail(f"Polling action '{self._action}' failed: {exc}")
            return

        if self._filter_fn and isinstance(result, list):
            result = [item for item in result if self._filter_fn(item)]

        exchange.set_property(self._result_property, result)
        exchange.set_out(body=result, headers=dict(exchange.in_message.headers))
