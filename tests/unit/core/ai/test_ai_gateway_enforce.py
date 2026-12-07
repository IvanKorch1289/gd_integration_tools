"""Regression test для ai_gateway_enforce default = True.

Regression guard: ``ai_gateway_enforce`` default = True (ADR-NEW-19).
Если default изменится на False — тест падает.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_ai_gateway_enforce_default_is_true() -> None:
    """Regression guard: ai_gateway_enforce default = True.

    Установил default=True (ADR-NEW-19). Если кто-то изменит
    на False — silent pass-through вернётся → bypass paths работают.
    """
    from src.backend.core.config.features.sprints_24_27 import Sprints2427Flags

    config = Sprints2427Flags()
    assert config.ai_gateway_enforce is True, (
        "ai_gateway_enforce default changed to False! "
        "S85 W1 _legacy_invoke was removed, AIGatewayEnforcementRequiredError "
        "will now block all production traffic. Restore default=True."
    )
