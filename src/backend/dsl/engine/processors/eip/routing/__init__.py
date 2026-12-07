"""Пакет EIP routing: процессоры маршрутизации exchange по DSL-маршрутам.

dynamic.py — DynamicRouterProcessor; load_balancer.py —
LoadBalancerProcessor; multicast.py — MulticastProcessor и
MulticastRoutesProcessor; recipient_list.py — RecipientListProcessor;
scatter_gather.py — ScatterGatherProcessor. Все шесть классов в __all__.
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
