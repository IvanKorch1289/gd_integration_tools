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

import math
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
            # таймаут живёт в сигнале (а не в exchange-property): переживает
            # async-сценарий «ответили клиенту, ждём в другом exchange» и
            # не коллидирует при двух hitl_request в одном маршруте
            timeout_seconds=(
                float(self._timeout_minutes) * 60
                if self._timeout_minutes is not None
                else None
            ),
        )
        await service.register_pending(signal)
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
        signal = await service.get(request_id)
        if signal is None:
            exchange.fail(
                f"hitl_wait: сигнал {request_id!r} не найден или недоступен "
                "(tenant) — ожидание невозможно"
            )
            return
        # работаем в секундах (в сигнале поле тоже секундное) — без
        # круговой конвертации минуты→секунды→минуты
        timeout_seconds: float | None = (
            self._timeout_minutes * 60 if self._timeout_minutes is not None else None
        )
        timeout_is_legacy = False
        if timeout_seconds is None:
            signal_seconds = getattr(signal, "timeout_seconds", None)
            if isinstance(signal_seconds, (int, float)):
                timeout_seconds = float(signal_seconds)
            else:
                # сигнал создан до появления поля timeout_seconds
                timeout_is_legacy = True
        if timeout_seconds is None:
            # без таймаута wait_for(timeout=None) блокирует маршрут навсегда;
            # fail-fast с диагностикой вместо неограниченного ожидания
            detail = (
                "сигнал создан до апгрейда (без timeout_seconds) — укажите "
                "timeout_minutes в hitl_wait"
                if timeout_is_legacy
                else "укажите timeout_minutes в hitl_wait или hitl_request "
                "(иначе ожидание бессрочно)"
            )
            exchange.fail(f"hitl_wait: таймаут не задан — {detail}")
            return
        if timeout_seconds < 0 or not math.isfinite(timeout_seconds):
            # inf/гигантский таймаут: asyncio.wait_for(timeout=inf) не
            # таймаутится вовсе — вечная блокировка в обход fail-fast
            # (минуты*60 могли переполниться в inf — потому проверка здесь)
            # источник значения может быть signal.timeout_seconds (минут
            # нет вовсе) — печатаем фактические секунды
            exchange.fail(
                f"hitl_wait: таймаут {timeout_seconds!r} с невалиден — "
                "конечное неотрицательное число"
            )
            return
        resolved = await service.wait_for(request_id, timeout=timeout_seconds)
        signal = await service.get(request_id)
        action = getattr(signal, "resolved_action", None) if signal else None
        action_value = getattr(action, "value", action)
        # источник истины для timed_out — итоговое состояние сигнала:
        # резолв в окне между wait_for и get не даёт противоречия
        # {approved: true, timed_out: true}
        finally_resolved = (
            getattr(signal, "resolved_at", None) is not None if signal else False
        )
        decision = {
            "approved": bool(action_value == "approve"),
            "action": action_value,
            "resolved_by": getattr(signal, "resolved_by", None) if signal else None,
            "timed_out": not resolved and not finally_resolved,
        }
        self.set_result(exchange, self._to, decision)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"request_id": self._request_id_from, "to": self._to}
        if self._timeout_minutes is not None:
            spec["timeout_minutes"] = self._timeout_minutes
        return {"hitl_wait": spec}
