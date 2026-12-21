"""Корневой conftest для всей тестовой инфраструктуры.

Предоставляет:
  - test_db: SQLAlchemy async engine против тестовой БД
  - test_cache: Redis клиент против тестового Redis
  - _set_test_env_vars: pytest_configure hook sets DB
    env vars BEFORE module-level settings instantiation (env =
    pyproject.toml directive is a pytest-env plugin feature, not core).

Зависимости: pytest-asyncio.
"""

from __future__ import annotations

import os

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Set DB env vars before any test module is imported.

    pydantic_settings auto-loads from config_profiles/{profile}.yml.
    YAML has type=postgresql and no username — fails at module-level
    DatabaseConnectionSettings() instantiation. We override via env
    vars (env vars > YAML in pydantic_settings priority).
    """
    # Набор фиктивных значений общий с tools/checks/ci_app.py (запуск
    # приложения в CI): без них часть настроек не собирается.
    from tools.checks.ci_app import PLACEHOLDER_ENV

    for key, value in PLACEHOLDER_ENV.items():
        os.environ.setdefault(key, value)


# Маркеры принадлежности к комплекту (suite), коррелирующие с директорией.
# Только их наличие блокирует авто-маркировку, чтобы побочные маркеры
# (parametrize, usefixtures, xfail, slow, ...) не мешали выводить категорию.
_SUITE_MARKERS = frozenset({"unit", "integration"})


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Авто-маркировка тестов по директории.

    Без этого хука ``pytest -m unit`` молча пропускает каждый unit-тест без
    явного ``@pytest.mark.unit`` (1192 из 1273 файлов под ``tests/unit/``).
    Категория выводится из пути item, но только если на нём ещё нет явного
    маркера комплекта (``unit``/``integration``) — значит явные маркеры всегда
    приоритетнее, а побочные маркеры (``parametrize``, ``usefixtures``,
    ``xfail``, ``slow`` ...) не блокируют авто-маркировку.
    """
    for item in items:
        existing = {m.name for m in item.iter_markers()}
        if existing & _SUITE_MARKERS:
            continue
        fspath = str(item.fspath).replace("\\", "/")
        if "/tests/unit/" in fspath:
            item.add_marker(pytest.mark.unit)
        elif "/tests/integration/" in fspath:
            item.add_marker(pytest.mark.integration)


@pytest.fixture
def test_db():
    """Заглушка фикстуры тестовой БД.

    Для реального подключения используйте testcontainers в
    tests/integration/conftest.py.
    """
    return


@pytest.fixture
def test_cache():
    """Заглушка фикстуры тестового кэша.

    Для реального подключения используйте testcontainers в
    tests/integration/conftest.py.
    """
    return
