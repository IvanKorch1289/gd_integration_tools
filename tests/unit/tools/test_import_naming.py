"""Тестовый каталог ``tests/unit/tools`` не затеняет корневой пакет ``tools``.

Каталог назван как корневой пакет, а ``tests/`` и ``tests/unit/`` не являются
пакетами. pytest называет модуль этого каталога ``tests.unit.tools.<имя>``
только при ``consider_namespace_packages``; иначе он регистрирует каталог в
``sys.modules`` как ``tools``, и импорт ``tools.checks`` находит пустой
тестовый пакет вместо ``tools/``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]


def test_module_is_named_under_tests() -> None:
    """Модуль относится к пакету ``tests.unit.tools``, а не к ``tools``."""
    assert __package__ == "tests.unit.tools"


def test_tools_is_the_root_package() -> None:
    """Импортированный ``tools`` — пакет репозитория, не тестовый каталог."""
    import tools

    assert Path(tools.__file__).resolve() == _ROOT / "tools" / "__init__.py"
    assert Path(tools.checks.__file__).resolve().parent == _ROOT / "tools" / "checks"
