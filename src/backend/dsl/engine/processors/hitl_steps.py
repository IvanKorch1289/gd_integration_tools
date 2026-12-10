"""DSL processors ``hitl_request`` / ``hitl_wait`` — двухшаговый HITL.

В отличие от :class:`HitlApprovalProcessor` (запрос+ожидание одним
шагом), эта пара разделяет фазы: ``hitl_request`` регистрирует pending
signal (id в ``body.<to>`` — можно ответить клиентию немедленно и
продолжить асинхронно), ``hitl_wait`` блокирует маршрут до решения
оператора (approve/reject) или таймаута.

Service-object: :class:`HitlService` (svcs_registry, ключ-тип);
injected-инстанс приоритетнее (python-builder путь).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange
    from src.backend.services.workflows.hitl_service import HitlService

__all__ = ("HitlRequestProcessor", "HitlWaitProcessor")


def _resolve_service() -> HitlService | None:
    """HitlService из svcs_registry (None — не зарегистрирован)."""
    from src.backend.core.svcs_registry import get_service, has_service
    from src.backend.services.workflows.hitl_service import HitlService

    if not has_service(HitlService):
        return None
    return get_service(HitlService)


class HitlRequestProcessor(BaseProcessor):
    """Зарегистрировать pending HITL-signal (id в ``body.<to>``)."""

    def __init__(
        self,
        *,
        topic: str,
        context_from: str | None = None,
        timeout_minutes: float | None = None,
        to: str = "body.hitl_request_id",
        hitl_service: HitlService | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"hitl_request:{topic}")
        self._topic = topic
        self._context_from = context_from
        self._timeout_minutes = timeout_minutes
        self._to = to
        self._service = hitl_service

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Создать HitlPendingSignal и зарегистрировать в сервисе."""
        from src.backend.core.tenancy import get_tenant_id
        from src.backend.dsl.engine.processors.entity._resolve_helper import (
            resolve_path_or_literal,
        )
        from src.backend.services.workflows.hitl_models import HitlPendingSignal

        service = self._service or _resolve_service()
        if service is None:
            exchange.fail(
                "hitl_request: HitlService не зарегистрирован в svcs_registry"
            )
            return
        payload = (
            resolve_path_or_literal(exchange, self._context_from)
            if self._context_from
            else dict(exchange.in_message.body or {})
        )
        signal = HitlPendingSignal(
            signal_id=str(uuid4()),
            workflow_id=str(exchange.get_property("workflow_id") or "dsl-route"),
            # ambient-tenant: store fail-closed по tenant (ADR-0345) —
            # регистрация с пустым tenant делала wait/get всегда пустыми
            tenant_id=get_tenant_id(),
            signal_name="hitl_approve",
            initiator="dsl",
            title=self._topic,
            payload=payload if isinstance(payload, dict) else {},
        )
        await service.register_pending(signal)
        if self._timeout_minutes is not None:
            exchange.set_property(
                "hitl_timeout_seconds", float(self._timeout_minutes) * 60
            )
        self.set_result(exchange, self._to, signal.signal_id)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"topic": self._topic}
        if self._context_from:
            spec["context"] = self._context_from
        if self._timeout_minutes is not None:
            spec["timeout_minutes"] = self._timeout_minutes
        spec["to"] = self._to
        return {"hitl_request": spec}


class HitlWaitProcessor(BaseProcessor):
    """Дождаться решения HITL-signal; вердикт-словарь в ``body.<to>``."""

    def __init__(
        self,
        *,
        request_id_from: str = "body.hitl_request_id",
        to: str = "body.decision",
        timeout_minutes: float | None = None,
        hitl_service: HitlService | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "hitl_wait")
        self._request_id_from = request_id_from
        self._to = to
        self._timeout_minutes = timeout_minutes
        self._service = hitl_service

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """wait_for + get → решение {approved, action, resolved_by, timed_out}."""
        from src.backend.dsl.engine.processors.entity._resolve_helper import (
            resolve_path_or_literal,
        )

        service = self._service or _resolve_service()
        if service is None:
            exchange.fail("hitl_wait: HitlService не зарегистрирован в svcs_registry")
            return
        request_id = resolve_path_or_literal(exchange, self._request_id_from)
        if not isinstance(request_id, str) or not request_id:
            exchange.fail(
                f"hitl_wait: request_id {self._request_id_from!r} не разрешён"
            )
            return
        timeout = self._timeout_minutes
        if timeout is None:
            timeout_seconds = exchange.get_property("hitl_timeout_seconds")
            timeout = (
                float(timeout_seconds) / 60
                if isinstance(timeout_seconds, (int, float))
                else None
            )
        resolved = await service.wait_for(
            request_id, timeout=None if timeout is None else timeout * 60
        )
        signal = await service.get(request_id)
        action = getattr(signal, "resolved_action", None) if signal else None
        action_value = getattr(action, "value", action)
        decision = {
            "approved": bool(action_value == "approve"),
            "action": action_value,
            "resolved_by": getattr(signal, "resolved_by", None) if signal else None,
            "timed_out": not resolved,
        }
        self.set_result(exchange, self._to, decision)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"request_id": self._request_id_from, "to": self._to}
        if self._timeout_minutes is not None:
            spec["timeout_minutes"] = self._timeout_minutes
        return {"hitl_wait": spec}
