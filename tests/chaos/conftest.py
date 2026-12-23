"""Pytest-конфигурация chaos-suite.

Ставит всем тестам каталога маркеры ``chaos`` и ``requires_toxiproxy`` и
пропускает их, когда ``ENABLE_CHAOS_TESTS=0`` (например, локальный быстрый
прогон). Фикстуры целей подключает плагин ``testkit.pytest_plugin``; здесь они
не импортируются.
"""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Авто-помечает все тесты в этом каталоге маркерами chaos и requires_toxiproxy.

    Args:
        config: pytest config (не используется).
        items: список собранных тестовых items.

    """
    skip_chaos = pytest.mark.skip(reason="ENABLE_CHAOS_TESTS=0")
    disabled = os.environ.get("ENABLE_CHAOS_TESTS", "1") == "0"

    for item in items:
        item.add_marker(pytest.mark.chaos)
        item.add_marker(pytest.mark.requires_toxiproxy)
        if disabled:
            item.add_marker(skip_chaos)
