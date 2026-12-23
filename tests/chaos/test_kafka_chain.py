"""Chaos-тесты: Kafka chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_kafka_latency(toxiproxy_kafka: ChaosTarget) -> None:
    """Latency-toxic на proxy Kafka."""
    check_latency(toxiproxy_kafka)


def test_kafka_disconnect(toxiproxy_kafka: ChaosTarget) -> None:
    """Proxy Kafka отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_kafka)


def test_kafka_data_corruption(toxiproxy_kafka: ChaosTarget) -> None:
    """Slicer-toxic на proxy Kafka."""
    check_data_corruption(toxiproxy_kafka)
