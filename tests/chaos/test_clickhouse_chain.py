"""Chaos-тесты: ClickHouse chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_clickhouse_latency(toxiproxy_clickhouse: ChaosTarget) -> None:
    """Latency-toxic на proxy ClickHouse."""
    check_latency(toxiproxy_clickhouse)


def test_clickhouse_disconnect(toxiproxy_clickhouse: ChaosTarget) -> None:
    """Proxy ClickHouse отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_clickhouse)


def test_clickhouse_data_corruption(toxiproxy_clickhouse: ChaosTarget) -> None:
    """Slicer-toxic на proxy ClickHouse."""
    check_data_corruption(toxiproxy_clickhouse)
