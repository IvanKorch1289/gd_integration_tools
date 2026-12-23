"""Chaos-тесты: RabbitMQ chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_rabbitmq_latency(toxiproxy_rabbitmq: ChaosTarget) -> None:
    """Latency-toxic на proxy RabbitMQ."""
    check_latency(toxiproxy_rabbitmq)


def test_rabbitmq_disconnect(toxiproxy_rabbitmq: ChaosTarget) -> None:
    """Proxy RabbitMQ отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_rabbitmq)


def test_rabbitmq_data_corruption(toxiproxy_rabbitmq: ChaosTarget) -> None:
    """Slicer-toxic на proxy RabbitMQ."""
    check_data_corruption(toxiproxy_rabbitmq)
