"""Процессор EIP Recipient List: рассылка по динамическому списку маршрутов.

:class:`RecipientListProcessor` берёт список route_id из выражения
recipients_expression(exchange) и рассылает копию body/headers в каждый
маршрут (parallel — asyncio.gather, иначе по очереди) через
SubPipelineExecutor.execute_route_safe; результаты — recipient_results.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_eip_logger = get_logger("dsl.eip")
_camel_logger = get_logger("dsl.camel")


class RecipientListProcessor(BaseProcessor):
    """Отправляет сообщение на динамический список маршрутов.

    Список маршрутов вычисляется из Exchange. Каждый получатель
    получает копию сообщения. Результаты собираются в property.
    """

    def __init__(
        self,
        recipients_expression: Callable[[Exchange[Any]], list[str]],
        *,
        parallel: bool = True,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "recipient_list")
        self._expr = recipients_expression
        self._parallel = parallel

    async def _send_to(
        self, route_id: str, body: Any, headers: dict, context: ExecutionContext
    ) -> tuple[str, Any, str | None]:
        from src.backend.dsl.engine.processors.base import SubPipelineExecutor

        return await SubPipelineExecutor.execute_route_safe(
            route_id, body, headers, context
        )

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Выполняет Recipient List: отправляет сообщение всем получателям параллельно или последовательно.

        ADR-0305: ``RecipientListProcessor`` не имеет собственного timeout —
        только aggregator параллельных/последовательных вызовов route_ids.
        Deadline integration: admission control на входе через
        ``budget.is_expired()`` — expired → ``exchange.fail`` без fan-out.

        Args:
            exchange: Текущий обмен с сообщением-источником.
            context: Контекст выполнения процессора.

        """
        recipients = self._expr(exchange)

        # ADR-0305: admission control для RecipientList (нет timeout для narrow).
        try:
            from src.backend.core.async_utils.deadline_budget import (
                DeadlineExpiredError,
            )
            from src.backend.core.request_context import RequestContext

            ctx = RequestContext.current()
            if ctx is not None and ctx.deadline_budget is not None:
                if ctx.deadline_budget.is_expired():
                    exchange.fail(
                        f"RecipientList skipped: deadline budget exhausted "
                        f"({len(recipients)} recipients)"
                    )
                    return
        except DeadlineExpiredError:
            raise
        except Exception:
            # Не ломаем recipient-list при недоступности RequestContext.
            pass

        if not recipients:
            return

        body = exchange.in_message.body
        headers = exchange.in_message.headers

        if self._parallel:
            tasks = [self._send_to(rid, body, headers, context) for rid in recipients]
            raw = await asyncio.gather(*tasks, return_exceptions=True)
        else:
            raw = []
            for rid in recipients:
                raw.append(await self._send_to(rid, body, headers, context))

        results: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for item in raw:
            if isinstance(item, BaseException):
                errors["_exception"] = str(item)
            else:
                rid, result, error = item
                if error:
                    errors[rid] = error
                else:
                    results[rid] = result

        exchange.set_property("recipient_results", results)
        if errors:
            exchange.set_property("recipient_errors", errors)
