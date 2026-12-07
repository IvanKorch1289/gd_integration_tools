"""Пакет event store с CQRS: хранение событий и DSL-процессор их записи.

types.py — EventStream и Event; store.py — Protocol EventStore и
InMemoryEventStore; cqrs.py — Projection, CommandBus, QueryBus, CQRSMixin;
processor.py — EventStoreProcessor; helpers.py — get_event_store,
set_event_store, reset_event_store. Все имена входят в __all__.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.event_store.cqrs import (
    CommandBus,
    CQRSMixin,
    Projection,
    QueryBus,
)
from src.backend.dsl.engine.processors.event_store.helpers import (
    get_event_store,
    reset_event_store,
    set_event_store,
)
from src.backend.dsl.engine.processors.event_store.processor import EventStoreProcessor
from src.backend.dsl.engine.processors.event_store.store import (
    EventStore,
    InMemoryEventStore,
)
from src.backend.dsl.engine.processors.event_store.types import Event, EventStream

__all__ = (
    "CQRSMixin",
    "CommandBus",
    "Event",
    "EventStore",
    "EventStoreProcessor",
    "EventStream",
    "InMemoryEventStore",
    "Projection",
    "QueryBus",
    "get_event_store",
    "reset_event_store",
    "set_event_store",
)
