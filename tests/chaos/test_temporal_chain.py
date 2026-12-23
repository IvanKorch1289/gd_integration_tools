"""Chaos-тесты: Temporal chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_temporal_latency(toxiproxy_temporal: ChaosTarget) -> None:
    """Latency-toxic на proxy Temporal."""
    check_latency(toxiproxy_temporal)


def test_temporal_disconnect(toxiproxy_temporal: ChaosTarget) -> None:
    """Proxy Temporal отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_temporal)


def test_temporal_data_corruption(toxiproxy_temporal: ChaosTarget) -> None:
    """Slicer-toxic на proxy Temporal."""
    check_data_corruption(toxiproxy_temporal)
