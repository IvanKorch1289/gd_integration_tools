"""Chaos для ``antivirus_chain``: smoke импорта модуля цепочки.

Сбои в цепочку не инжектятся — проверяется только, что модуль
resilience-цепочки загружается. Сценарии с toxiproxy для целей
проводятся в ``test_*_chain.py``.
"""

from __future__ import annotations

import pytest

from tests.chaos._chaos_helpers import assert_chain_module_loadable

pytestmark = [pytest.mark.chaos, pytest.mark.requires_toxiproxy, pytest.mark.slow]


def test_antivirus_chain_chaos() -> None:
    """Модуль ``antivirus_chain`` импортируется без ошибок."""
    assert_chain_module_loadable(
        "src.backend.infrastructure.resilience.components.antivirus_chain"
    )
