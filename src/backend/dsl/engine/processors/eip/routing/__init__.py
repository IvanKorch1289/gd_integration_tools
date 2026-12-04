"""EIP routing processors package (decomp from routing.py 496 LOC).

6 processor classes decomposed в 5 files (per routing pattern):
- ``dynamic.py``: DynamicRouterProcessor
- ``scatter_gather.py``: ScatterGatherProcessor
- ``recipient_list.py``: RecipientListProcessor
- ``load_balancer.py``: LoadBalancerProcessor
- ``multicast.py``: MulticastProcessor, MulticastRoutesProcessor

Backward-compat: ``from src.backend.dsl.engine.processors.eip.routing import DynamicRouterProcessor`` works.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.eip.routing.dynamic import DynamicRouterProcessor
from src.backend.dsl.engine.processors.eip.routing.load_balancer import (
    LoadBalancerProcessor,
)
from src.backend.dsl.engine.processors.eip.routing.multicast import (
    MulticastProcessor,
    MulticastRoutesProcessor,
)
from src.backend.dsl.engine.processors.eip.routing.recipient_list import (
    RecipientListProcessor,
)
from src.backend.dsl.engine.processors.eip.routing.scatter_gather import (
    ScatterGatherProcessor,
)

__all__ = (
    "DynamicRouterProcessor",
    "LoadBalancerProcessor",
    "MulticastProcessor",
    "MulticastRoutesProcessor",
    "RecipientListProcessor",
    "ScatterGatherProcessor",
)
