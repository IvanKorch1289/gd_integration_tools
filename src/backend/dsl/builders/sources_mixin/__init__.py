"""Пакет предоставляет :class:`SourcesMixin` — builder-методы источников DSL.
Каждый ``from_*`` — classmethod, создающий маршрут с нужным источником:
WebDAV, webhook, Kafka, RabbitMQ, MQTT, Redis Streams, SSE, CDC, file-watcher,
cron-расписание, Telegram, gRPC-stream и EventBus. Реализации лежат в
``http_sources_mixin``, ``cdc_sources_mixin``, ``messaging_sources_mixin``.
В MRO :class:`RouteBuilder` миксин включён как ``TransportSourcesMixin``.
"""

from __future__ import annotations

from src.backend.dsl.builders.sources_mixin.cdc_sources_mixin import (
    CdcSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.event_sources_mixin import (
    EventSourcesMixin,  # FW2: generic EventBus subscription
)
from src.backend.dsl.builders.sources_mixin.external_sources_mixin import (
    ExternalSourcesMixin,  # gRPC stream (TD-011 partial)
)
from src.backend.dsl.builders.sources_mixin.file_sources_mixin import (
    FileSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.http_sources_mixin import (
    HttpSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.messaging_sources_mixin import (
    MessagingSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.schedule_sources_mixin import (
    ScheduleSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.sse_sources_mixin import (
    StreamingSSEMixin,  # SSE
)
from src.backend.dsl.builders.sources_mixin.streaming_sources_mixin import (
    StreamingSourcesMixin,  # MRO
)
from src.backend.dsl.builders.sources_mixin.telegram_sources_mixin import (
    TelegramSourcesMixin,  # Telegram Bot webhook
)
from src.backend.dsl.builders.sources_mixin.webhook_sources_mixin import (
    WebhookSourcesMixin,  # MRO
)

__all__ = ("SourcesMixin",)


class SourcesMixin(
    HttpSourcesMixin,
    CdcSourcesMixin,
    MessagingSourcesMixin,
    StreamingSourcesMixin,
    StreamingSSEMixin,  # SSE
    FileSourcesMixin,
    WebhookSourcesMixin,
    ScheduleSourcesMixin,
    TelegramSourcesMixin,  # Telegram Bot
    ExternalSourcesMixin,  # NATS/Mongo/gRPC (TD-011)
    EventSourcesMixin,  # FW2: generic EventBus
):
    """Sources mixin (11 mixins = 15 methods)."""

    __slots__ = ()
