"""Chaos-тесты: Graylog GELF chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_graylog_latency(toxiproxy_graylog: ChaosTarget) -> None:
    """Latency-toxic на proxy Graylog."""
    check_latency(toxiproxy_graylog)


def test_graylog_disconnect(toxiproxy_graylog: ChaosTarget) -> None:
    """Proxy Graylog отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_graylog)


def test_graylog_data_corruption(toxiproxy_graylog: ChaosTarget) -> None:
    """Slicer-toxic на proxy Graylog."""
    check_data_corruption(toxiproxy_graylog)
