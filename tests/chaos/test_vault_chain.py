"""Chaos-тесты: Vault chain (latency / disconnect / data-corruption)."""

from __future__ import annotations

from testkit.chaos_fixtures import ChaosTarget
from tests.chaos._chaos_helpers import (
    check_data_corruption,
    check_disconnect,
    check_latency,
)


def test_vault_latency(toxiproxy_vault: ChaosTarget) -> None:
    """Latency-toxic на proxy Vault."""
    check_latency(toxiproxy_vault)


def test_vault_disconnect(toxiproxy_vault: ChaosTarget) -> None:
    """Proxy Vault отключён: соединения не устанавливаются."""
    check_disconnect(toxiproxy_vault)


def test_vault_data_corruption(toxiproxy_vault: ChaosTarget) -> None:
    """Slicer-toxic на proxy Vault."""
    check_data_corruption(toxiproxy_vault)
