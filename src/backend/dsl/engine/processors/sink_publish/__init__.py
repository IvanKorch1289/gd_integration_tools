"""Содержит процессоры исходящей публикации для sink-шагов DSL-маршрута.
generic.py — GenericSinkPublishProcessor (kind: http, webhook, file, email,
s3, nats_js) и общие хелперы _OutSpec, _resolve_payload, _store_result;
messaging.py — MqPublishProcessor, WsPublishProcessor, MqttPublishProcessor;
protocols.py — GrpcCallProcessor, SoapCallProcessor. В DSL их добавляют
методы sink_* миксина dsl/builders/transport/sinks.py.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.sink_publish.generic import (
    GenericSinkPublishProcessor,
    _OutSpec,
    _resolve_payload,
    _store_result,
)
from src.backend.dsl.engine.processors.sink_publish.messaging import (
    MqPublishProcessor,
    MqttPublishProcessor,
    WsPublishProcessor,
)
from src.backend.dsl.engine.processors.sink_publish.protocols import (
    GrpcCallProcessor,
    SoapCallProcessor,
)

__all__ = (
    "GenericSinkPublishProcessor",
    "GrpcCallProcessor",
    "MqPublishProcessor",
    "MqttPublishProcessor",
    "SoapCallProcessor",
    "WsPublishProcessor",
    "_OutSpec",
    "_resolve_payload",
    "_store_result",
)
