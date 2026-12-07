"""DSL-процессор записи событий exchange в event store.

:class:`EventStoreProcessor` читает список событий из properties[events_field]
или body[events_field]: Event дописывает как есть, dict превращает в Event
(aggregate_id, event_type, stream процессора) и пишет в заданный event_store
или singleton get_event_store(); ставит свойство events_appended.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, ClassVar

from src.backend.core.logging import get_logger
from src.backend.core.types.side_effect import SideEffectKind
from src.backend.dsl.engine.processors.base import BaseProcessor, handle_processor_error
from src.backend.dsl.engine.processors.event_store.helpers import get_event_store
from src.backend.dsl.engine.processors.event_store.store import EventStore
from src.backend.dsl.engine.processors.event_store.types import Event, EventStream

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

_log = get_logger(__name__)


class EventStoreProcessor(BaseProcessor):
    """Capture events из exchange и append к EventStore.

    Источники событий (в порядке приоритета):

    1. ``exchange.properties[events_field]`` — список :class:`Event` или dict;
    2. ``exchange.in_message.body[events_field]`` — для входящих payload'ов.

    События добавляются в module-level singleton :func:`get_event_store`
    либо в явно переданный ``event_store``.
    """

    side_effect: ClassVar[SideEffectKind] = SideEffectKind.SIDE_EFFECTING
    compensatable: ClassVar[bool] = False

    def __init__(
        self,
        *,
        stream: EventStream | str = EventStream.CUSTOM,
        event_store: EventStore | None = None,
        aggregate_id_field: str = "aggregate_id",
        events_field: str = "events",
        event_type_field: str = "event_type",
        name: str | None = None,
    ) -> None:
        """Инициализировать процессор.

        Args:
            stream: Поток событий (:class:`EventStream` или его строковое значение).
            event_store: Явный стор; по умолчанию — module-level singleton.
            aggregate_id_field: Ключ aggregate_id в dict-событии.
            events_field: Ключ списка событий в exchange/body.
            event_type_field: Ключ типа события в dict-событии.
            name: Имя процессора; по умолчанию ``event_store_{stream}``.

        Raises:
            ValueError: Если ``stream`` — строка, не являющаяся known value.
        """
        if isinstance(stream, str) and stream not in [s.value for s in EventStream]:
            raise ValueError(
                f"stream должен быть EventStream или known value, получено {stream!r}"
            )
        super().__init__(name=name or f"event_store_{stream}")
        self._stream = EventStream(stream) if isinstance(stream, str) else stream
        self._store: EventStore = event_store or get_event_store()
        self._aggregate_id_field = aggregate_id_field
        self._events_field = events_field
        self._event_type_field = event_type_field

    @handle_processor_error
    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Capture events из body[events_field] или properties[events_field]."""
        # Source 1: exchange.properties['events']
        events_raw = exchange.properties.get(self._events_field)
        # Source 2: exchange.in_message.body['events']
        if events_raw is None:
            body = exchange.in_message.body
            if isinstance(body, dict):
                events_raw = body.get(self._events_field)

        if not events_raw:
            return  # no events → no-op

        if not isinstance(events_raw, list):
            raise TypeError(
                f"{self._events_field} должен быть list, "
                f"получено {type(events_raw).__name__}"
            )

        for ev_raw in events_raw:
            if isinstance(ev_raw, Event):
                self._store.append(ev_raw)
            elif isinstance(ev_raw, dict):
                # Auto-convert dict → Event
                aggregate_id = ev_raw.get(self._aggregate_id_field, str(uuid.uuid4()))
                event_type = ev_raw.get(self._event_type_field, "unknown")
                payload = {
                    k: v
                    for k, v in ev_raw.items()
                    if k
                    not in (
                        self._aggregate_id_field,
                        self._event_type_field,
                        "event_id",
                        "version",
                        "timestamp",
                    )
                }
                self._store.append(
                    Event(
                        aggregate_id=aggregate_id,
                        event_type=event_type,
                        stream=self._stream,
                        payload=payload,
                    )
                )
            else:
                raise TypeError(
                    f"event должен быть Event или dict, "
                    f"получено {type(ev_raw).__name__}"
                )

        # Record count в exchange properties
        exchange.set_property("events_appended", len(events_raw))
