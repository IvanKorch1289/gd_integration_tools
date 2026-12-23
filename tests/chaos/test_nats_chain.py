"""Chaos-тесты: NATS chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_nats_latency(toxiproxy_nats: ChaosTarget) -> None:
    """Latency-toxic на proxy NATS."""
    check_latency(toxiproxy_nats)


def test_nats_disconnect(toxiproxy_nats: ChaosTarget) -> None:
    """Proxy NATS отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_nats)


def test_nats_data_corruption(toxiproxy_nats: ChaosTarget) -> None:
    """Slicer-toxic на proxy NATS."""
    check_data_corruption(toxiproxy_nats)
