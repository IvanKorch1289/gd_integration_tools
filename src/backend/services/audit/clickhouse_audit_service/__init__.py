"""ClickHouse audit service package (decomp from clickhouse_audit_service.py 455 LOC).

2 classes + 4 funcs -> 3 files (per-concern):
- ``state.py``: AuditEvent (1 method)
- ``service.py``: ClickHouseAuditService (4 methods)
- ``helpers.py``: 4 module-level factory funcs

Backward-compat: ``from src.backend.services.audit.clickhouse_audit_service import ClickHouseAuditService`` works.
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
