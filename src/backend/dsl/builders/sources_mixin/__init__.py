"""SourcesMixin package (decomp from sources_mixin.py 590 LOC).

11 methods decomposed в 7 mixin files:
- http_sources_mixin.py (1): from_webdav
- cdc_sources_mixin.py (3): from_cdc, from_cdc_logical, from_cdc_capture
- messaging_sources_mixin.py (3): from_kafka, from_rabbit, from_mqtt
- streaming_sources_mixin.py (1): from_redis_streams
- file_sources_mixin.py (1): from_filewatcher
- webhook_sources_mixin.py (1): from_webhook
- schedule_sources_mixin.py (1): from_schedule

Добавлен 8-й mixin — sse_sources_mixin.py (1): from_sse.
Добавлен 9-й mixin — telegram_sources_mixin.py (1): from_telegram.
Добавлен 10-й mixin — external_sources_mixin.py (1): from_grpc_stream
  (TD-011 PARTIAL closure). from_nats/from_mongo — ALREADY EXIST в
  transport/sources.py (feature-flag default-OFF) — не дублируем
  per R10 (no parallel versions).

Backward-compat: ``from src.backend.dsl.builders.sources_mixin import SourcesMixin`` works.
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
