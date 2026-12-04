"""Sink publish processors package (decomp from sink_publish.py 561 LOC).

6 processor classes + 1 spec + 2 helpers decomposed в 3 files (per protocol family):
- ``protocols.py``: GrpcCallProcessor, SoapCallProcessor (RPC)
- ``messaging.py``: MqPublishProcessor, WsPublishProcessor, MqttPublishProcessor (messaging)
- ``generic.py``: GenericSinkPublishProcessor + _OutSpec + _resolve_payload + _store_result

Backward-compat: ``from src.backend.dsl.engine.processors.sink_publish import GrpcCallProcessor`` works.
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
