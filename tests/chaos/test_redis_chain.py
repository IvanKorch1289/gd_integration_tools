"""Chaos-тесты: Redis chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_redis_latency(toxiproxy_redis: ChaosTarget) -> None:
    """Latency-toxic на proxy Redis."""
    check_latency(toxiproxy_redis)


def test_redis_disconnect(toxiproxy_redis: ChaosTarget) -> None:
    """Proxy Redis отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_redis)


def test_redis_data_corruption(toxiproxy_redis: ChaosTarget) -> None:
    """Slicer-toxic на proxy Redis."""
    check_data_corruption(toxiproxy_redis)
