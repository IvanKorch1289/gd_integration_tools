"""Базовые типы event store: перечисление потоков и доменное событие.

:class:`EventStream` — StrEnum потоков (order, payment, inventory, user,
audit, custom). :class:`Event` — dataclass с aggregate_id, event_type,
payload, stream, version, metadata и автогенерируемыми event_id и timestamp;
есть to_dict().
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from src.backend.core.logging import get_logger

_log = get_logger(__name__)

# ── Event dataclass ─────────────────────────────────────────────────────


class EventStream(StrEnum):
    """Имя event stream / topic / aggregate type."""

    ORDER = "order"
    PAYMENT = "payment"
    INVENTORY = "inventory"
    USER = "user"
    AUDIT = "audit"
    CUSTOM = "custom"


@dataclass
class Event:
    """Immutable domain event.

    Attributes:
        event_id: UUID event (auto-generated if not provided).
        aggregate_id: ID агрегата (order_id, user_id, ...).
        event_type: Семантический тип (``"order.placed"``, ``"payment.refunded"``).
        stream: EventStream (для partitioning / routing).
        payload: Domain data.
        version: Aggregate version (для optimistic concurrency).
        timestamp: Unix timestamp (sec).
        metadata: Audit info (user_id, tenant_id, causation_id, ...).

    """

    aggregate_id: str
    event_type: str
    payload: dict[str, Any] = field(default_factory=dict)
    stream: EventStream = EventStream.CUSTOM
    version: int = 1
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Метод to_dict (см. signature)."""
        return {
            "event_id": self.event_id,
            "aggregate_id": self.aggregate_id,
            "event_type": self.event_type,
            "stream": self.stream.value,
            "payload": dict(self.payload),
            "version": self.version,
            "timestamp": self.timestamp,
            "metadata": dict(self.metadata),
        }
