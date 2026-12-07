"""Пакет объединяет хранилища и типы состояния pg-runner'а для durable workflow.

``rows.py``: DTO строк; ``state.py``: :class:`WorkflowState` (fold событий);
``event_store.py``: :class:`WorkflowEventStore`; ``instance_store.py``:
:class:`WorkflowInstanceStore``; ``step_keys.py``: ключ идемпотентности шага;
``step_audit.py``: аудит шагов; ``workflow_dlq.py``: DLQ исчерпанных шагов.
"""

from __future__ import annotations

from src.backend.infrastructure.workflow.pg_runner_internals.event_store import (
    WorkflowEventStore,
    _advisory_lock_key,
    _find_last_snapshot,
)
from src.backend.infrastructure.workflow.pg_runner_internals.instance_store import (
    WorkflowInstanceStore,
)
from src.backend.infrastructure.workflow.pg_runner_internals.rows import (
    WorkflowEventRow,
    WorkflowInstanceRow,
)
from src.backend.infrastructure.workflow.pg_runner_internals.state import WorkflowState
from src.backend.infrastructure.workflow.pg_runner_internals.step_audit import (
    AUDIT_CAPABILITY,  # ADR-0414: re-export
    PHASE_CANCELLED,
    PHASE_FAILED,
    PHASE_STARTED,
    PHASE_SUCCEEDED,
    emit_step_audit,
    step_audit_enabled,
    step_start_logged,
    step_terminal_logged,
)
from src.backend.infrastructure.workflow.pg_runner_internals.workflow_dlq import (
    WORKFLOW_DLQ_TRANSPORT,  # ADR-0408: re-export
    WorkflowDLQPublisher,  # ADR-0408: re-export
    build_exhausted_step_envelope,  # ADR-0408: re-export
)

__all__ = (
    "AUDIT_CAPABILITY",
    "PHASE_CANCELLED",
    "PHASE_FAILED",
    "PHASE_STARTED",
    "PHASE_SUCCEEDED",
    "WORKFLOW_DLQ_TRANSPORT",
    "WorkflowDLQPublisher",
    "WorkflowEventRow",
    "WorkflowEventStore",
    "WorkflowInstanceRow",
    "WorkflowInstanceStore",
    "WorkflowState",
    "_advisory_lock_key",
    "_find_last_snapshot",
    "build_exhausted_step_envelope",
    "emit_step_audit",
    "step_audit_enabled",
    "step_start_logged",
    "step_terminal_logged",
)
