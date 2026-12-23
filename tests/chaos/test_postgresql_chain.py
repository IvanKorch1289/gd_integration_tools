"""Chaos-тесты: PostgreSQL chain (latency / disconnect / data-corruption).

Toxiproxy перед ``127.0.0.1:5432``. Компонент ``db_main`` в этих тестах
не задействован: проверяется внедрение сбоя на уровне proxy.
"""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_postgresql_latency(toxiproxy_pg: ChaosTarget) -> None:
    """Latency-toxic на proxy PostgreSQL."""
    check_latency(toxiproxy_pg)


def test_postgresql_disconnect(toxiproxy_pg: ChaosTarget) -> None:
    """Proxy PostgreSQL отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_pg)


def test_postgresql_data_corruption(toxiproxy_pg: ChaosTarget) -> None:
    """Slicer-toxic на proxy PostgreSQL."""
    check_data_corruption(toxiproxy_pg)
