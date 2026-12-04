"""CDC client package (decomp from cdc.py 538 LOC).

7 classes + 1 helper decomposed в 3 files (per concern):
- ``events.py``: CDCEvent, CDCSubscription (data classes)
- ``strategies.py``: _CDCStrategy (base) + _PollingStrategy + _ListenNotifyStrategy + _LogMinerStrategy
- ``client.py``: CDCClient (main client) + 1 top-level helper

Backward-compat: ``from src.backend.infrastructure.clients.external.cdc import CDCClient`` works.
"""

from __future__ import annotations

from src.backend.infrastructure.clients.external.cdc.client import (
    CDCClient,
    get_cdc_client,
    get_task_registry,
    reset_cdc_client,
)
from src.backend.infrastructure.clients.external.cdc.events import (
    CDCEvent,
    CDCSubscription,
)
from src.backend.infrastructure.clients.external.cdc.strategies import (
    _CDCStrategy,
    _ListenNotifyStrategy,
    _LogMinerStrategy,
    _PollingStrategy,
)

__all__ = (
    "CDCClient",
    "CDCEvent",
    "CDCSubscription",
    "_CDCStrategy",
    "_ListenNotifyStrategy",
    "_LogMinerStrategy",
    "_PollingStrategy",
    "get_cdc_client",
    "get_task_registry",
    "reset_cdc_client",
)
