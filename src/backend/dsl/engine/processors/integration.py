"""Integration processors — EventBus, Agent Memory, Reply-channel."""

from collections.abc import Callable
from typing import Any, ClassVar

from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

__all__ = (
    "AwaitReplyProcessor",
    "EventPublishProcessor",
    "MemoryLoadProcessor",
    "MemorySaveProcessor",
)


class EventPublishProcessor(BaseProcessor):
    """Публикует событие из pipeline через EventBus."""

    required_capability: ClassVar[str | None] = "event.publish"
    audit_event: ClassVar[str | None] = "event.publish"

    def __init__(
        self,
        channel: str,
        event_factory: Callable[[Exchange[Any]], dict[str, Any]] | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name)
        self._channel = channel
        self._event_factory = event_factory

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: integration call для EventPublishProcessor."""
        # Capability gate
        if not await self.auth_check(exchange, action="publish"):
            return
        from pydantic import BaseModel

        from src.backend.core.di.providers.infrastructure_locator import (
            get_event_bus_facade_provider,
        )

        bus = get_event_bus_facade_provider()
        if self._event_factory:
            data = self._event_factory(exchange)
        else:
            data = {
                "route_id": context.route_id,
                "body": exchange.in_message.body,
                "correlation_id": exchange.meta.correlation_id,
            }
        event = type("PipelineEvent", (BaseModel,), data)()
        await bus.publish(self._channel, event)

    def to_spec(self) -> dict[str, Any] | None:
        """Сериализовать шаг как ``{"publish_event": {channel}}``.

        ``event_factory`` (callable) не сериализуется — при его наличии
        шаг в round-trip не участвует (возврат ``None``).
        """
        if self._event_factory is not None:
            return None
        return {"publish_event": {"channel": self._channel}}


class MemoryLoadProcessor(BaseProcessor):
    """Загружает conversation + facts из AgentMemoryService."""

    def __init__(
        self, session_id_header: str = "X-Session-Id", name: str | None = None
    ) -> None:
        super().__init__(name)
        self._session_header = session_id_header

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: integration call для MemoryLoadProcessor."""
        session_id = exchange.in_message.headers.get(self._session_header)
        if not session_id:
            session_id = exchange.meta.correlation_id
        from src.backend.services.ai.agent_memory import get_agent_memory_service

        memory_svc = get_agent_memory_service()
        memory = await memory_svc.load_memory(session_id)
        exchange.set_property("_agent_memory", memory)
        exchange.set_property("_session_id", session_id)


class MemorySaveProcessor(BaseProcessor):
    """Сохраняет результат в AgentMemoryService."""

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name)

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: integration call для MemorySaveProcessor."""
        session_id = exchange.properties.get("_session_id")
        if not session_id:
            return
        from src.backend.services.ai.agent_memory import get_agent_memory_service

        memory_svc = get_agent_memory_service()
        body = exchange.in_message.body
        content = body if isinstance(body, str) else str(body)
        await memory_svc.add_message(session_id, "assistant", content)


class AwaitReplyProcessor(BaseProcessor):
    """Публикует запрос через EventBus и дожидается reply.

    Пример использования в Route:

        .await_reply(channel="events.ai.queries", timeout=30.0)

    Семантика: заменяет ``exchange.in_message.body`` на reply-payload.
    Correlation_id берётся из ``exchange.correlation_id``, так что
    кросс-сервисное трасирование сохраняется.
    """

    def __init__(
        self,
        channel: str,
        *,
        timeout: float = 30.0,
        payload_factory: Callable[[Exchange[Any]], dict[str, Any]] | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name)
        self._channel = channel
        self._timeout = timeout
        self._payload_factory = payload_factory

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange: integration call для AwaitReplyProcessor."""
        from src.backend.core.di.providers.infrastructure_locator import (
            get_event_bus_facade_provider,
        )

        bus = get_event_bus_facade_provider()
        if self._payload_factory is not None:
            payload = self._payload_factory(exchange)
        else:
            body = exchange.in_message.body
            payload = body if isinstance(body, dict) else {"body": body}

        reply = await bus.request(
            self._channel,
            payload,
            timeout=self._timeout,
            correlation_id=exchange.meta.correlation_id,
        )
        exchange.in_message.body = reply
