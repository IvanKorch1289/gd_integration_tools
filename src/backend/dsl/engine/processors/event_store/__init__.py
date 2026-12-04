"""Event store + CQRS package (decomp from event_store.py 468 LOC).

9 classes + 3 funcs → 5 files (per-concern):
- ``types.py``: EventStream, Event (2 data types)
- ``store.py``: EventStore (ABC) + InMemoryEventStore (impl)
- ``cqrs.py``: Projection, CommandBus, QueryBus, CQRSMixin (4 CQRS classes)
- ``processor.py``: EventStoreProcessor (DSL integration)
- ``helpers.py``: 3 module-level funcs (get/set/reset)

Backward-compat: ``from src.backend.dsl.engine.processors.event_store import EventStore`` works.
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
