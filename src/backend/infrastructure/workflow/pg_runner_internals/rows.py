"""Модуль отвечает за неизменяемые DTO строк таблиц pg-runner'а.

:class:`WorkflowEventRow` — строка event log (seq, event_type, payload,
step_name); :class:`WorkflowInstanceRow` — header инстанса workflow (статус,
версия, snapshot, lease, tenant). Оба создаются через ``from_orm`` из
ORM-объектов ``WorkflowEvent``/``WorkflowInstance`` и не привязаны к сессии.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from src.backend.core.domain.models.workflow_event import (
    WorkflowEvent,
    WorkflowEventType,
)
from src.backend.core.domain.models.workflow_instance import (
    WorkflowInstance,
    WorkflowStatus,
)

# ─────────────────────────────── DTO ───────────────────────────────


@dataclass(slots=True, frozen=True)
class WorkflowEventRow:
    """Immutable DTO одной строки event log'а.

    Использование DTO (а не ORM-объекта) делает API независимым от
    сессии — row можно хранить, передавать между корутинами и т.п.
    """

    seq: int
    workflow_id: UUID
    event_type: WorkflowEventType
    payload: dict[str, Any]
    step_name: str | None
    occurred_at: datetime

    @classmethod
    def from_orm(cls, obj: WorkflowEvent) -> WorkflowEventRow:
        """Создаёт DTO из ORM-объекта."""
        return cls(
            seq=int(obj.id),
            workflow_id=obj.workflow_id,
            event_type=obj.event_type,
            payload=dict(obj.payload or {}),
            step_name=obj.step_name,
            occurred_at=obj.occurred_at,
        )


@dataclass(slots=True, frozen=True)
class WorkflowInstanceRow:
    """Immutable DTO header-записи workflow инстанса."""

    id: UUID
    workflow_name: str
    route_id: str
    status: WorkflowStatus
    current_version: int
    last_event_seq: int | None
    snapshot_state: dict[str, Any] | None
    next_attempt_at: datetime | None
    locked_by: str | None
    locked_until: datetime | None
    tenant_id: str
    input_payload: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None

    @classmethod
    def from_orm(cls, obj: WorkflowInstance) -> WorkflowInstanceRow:
        """Создаёт DTO из ORM-объекта."""
        return cls(
            id=obj.id,
            workflow_name=obj.workflow_name,
            route_id=obj.route_id,
            status=obj.status,
            current_version=int(obj.current_version),
            last_event_seq=(
                int(obj.last_event_seq) if obj.last_event_seq is not None else None
            ),
            snapshot_state=(dict(obj.snapshot_state) if obj.snapshot_state else None),
            next_attempt_at=obj.next_attempt_at,
            locked_by=obj.locked_by,
            locked_until=obj.locked_until,
            tenant_id=obj.tenant_id,
            input_payload=dict(obj.input_payload or {}),
            created_at=obj.created_at,
            updated_at=obj.updated_at,
            finished_at=obj.finished_at,
        )
