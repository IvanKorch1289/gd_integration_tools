"""Пакет отвечает за запись audit-событий в ClickHouse с DLQ-fallback.

:class:`AuditEvent` (``state.py``) — неизменяемое событие с ``to_row``;
:class:`ClickHouseAuditService` (``service.py``) пишет события в таблицу
``audit_events``; ``helpers.py`` даёт ``make_audit_event`` (конструктор
события с дефолтами) и потокобезопасный singleton ``get_audit_service``.
"""

from __future__ import annotations

from src.backend.services.audit.clickhouse_audit_service.helpers import (
    _make_default_event_id,
    _make_default_timestamp,
    _service_instance,
    _service_lock,
    get_audit_service,
    make_audit_event,
)
from src.backend.services.audit.clickhouse_audit_service.service import (
    ClickHouseAuditService,
)
from src.backend.services.audit.clickhouse_audit_service.state import AuditEvent

__all__ = (
    "AuditEvent",
    "ClickHouseAuditService",
    "_make_default_event_id",
    "_make_default_timestamp",
    "_service_instance",
    "_service_lock",
    "get_audit_service",
    "make_audit_event",
)
