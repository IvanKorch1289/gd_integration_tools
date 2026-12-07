"""Содержит streaming-процессоры DSL: окна, метаданные, надёжность сообщений.
message_meta.py — MessageExpirationProcessor, CorrelationIdProcessor,
SchemaRegistryValidator; operations.py — ChannelPurgerProcessor,
SamplingProcessor; reliability.py — ReplyToProcessor, ExactlyOnceProcessor,
DurableSubscriberProcessor; windows.py — TumblingWindowProcessor,
SlidingWindowProcessor, SessionWindowProcessor, GroupByKeyProcessor.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.streaming.message_meta import (
    CorrelationIdProcessor,
    MessageExpirationProcessor,
    SchemaRegistryValidator,
)
from src.backend.dsl.engine.processors.streaming.operations import (
    ChannelPurgerProcessor,
    SamplingProcessor,
)
from src.backend.dsl.engine.processors.streaming.reliability import (
    DurableSubscriberProcessor,
    ExactlyOnceProcessor,
    ReplyToProcessor,
)
from src.backend.dsl.engine.processors.streaming.windows import (
    GroupByKeyProcessor,
    SessionWindowProcessor,
    SlidingWindowProcessor,
    TumblingWindowProcessor,
    _BaseWindow,
)

__all__ = (
    "ChannelPurgerProcessor",
    "CorrelationIdProcessor",
    "DurableSubscriberProcessor",
    "ExactlyOnceProcessor",
    "GroupByKeyProcessor",
    "MessageExpirationProcessor",
    "ReplyToProcessor",
    "SamplingProcessor",
    "SchemaRegistryValidator",
    "SessionWindowProcessor",
    "SlidingWindowProcessor",
    "TumblingWindowProcessor",
    "_BaseWindow",
)
