"""Chaos-тесты: Elasticsearch chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_elasticsearch_latency(toxiproxy_es: ChaosTarget) -> None:
    """Latency-toxic на proxy Elasticsearch."""
    check_latency(toxiproxy_es)


def test_elasticsearch_disconnect(toxiproxy_es: ChaosTarget) -> None:
    """Proxy Elasticsearch отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_es)


def test_elasticsearch_data_corruption(toxiproxy_es: ChaosTarget) -> None:
    """Slicer-toxic на proxy Elasticsearch."""
    check_data_corruption(toxiproxy_es)
