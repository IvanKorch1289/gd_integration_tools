"""Chaos-тесты: S3 chain (latency / disconnect / data-corruption).

Используется MinIO-port (9001) как S3-совместимый backend.
"""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_s3_latency(toxiproxy_s3: ChaosTarget) -> None:
    """Latency-toxic на proxy S3."""
    check_latency(toxiproxy_s3)


def test_s3_disconnect(toxiproxy_s3: ChaosTarget) -> None:
    """Proxy S3 отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_s3)


def test_s3_data_corruption(toxiproxy_s3: ChaosTarget) -> None:
    """Slicer-toxic на proxy S3."""
    check_data_corruption(toxiproxy_s3)
