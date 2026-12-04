"""Backpressure + adaptive bulkhead package (decomp from backpressure.py 465 LOC).

5 classes + 1 func -> 5 files (per-concern):
- ``types.py``: ConsumerControlProtocol (interface) + BackpressureState (data)
- ``controller.py``: StreamingBackpressureController (main, 11 methods)
- ``stream_reader.py``: AdaptiveStreamReader (3 methods)
- ``bulkhead.py``: AdaptiveBulkhead (7 methods)
- ``helpers.py``: 1 module-level func

Backward-compat: ``from src.backend.core.resilience.backpressure import StreamingBackpressureController`` works.
"""

from __future__ import annotations

from src.backend.core.resilience.backpressure.bulkhead import AdaptiveBulkhead
from src.backend.core.resilience.backpressure.controller import (
    StreamingBackpressureController,
)
from src.backend.core.resilience.backpressure.helpers import get_streaming_controller
from src.backend.core.resilience.backpressure.stream_reader import AdaptiveStreamReader
from src.backend.core.resilience.backpressure.types import (
    BackpressureState,
    ConsumerControlProtocol,
)

__all__ = (
    "AdaptiveBulkhead",
    "AdaptiveStreamReader",
    "BackpressureState",
    "ConsumerControlProtocol",
    "StreamingBackpressureController",
    "get_streaming_controller",
)
