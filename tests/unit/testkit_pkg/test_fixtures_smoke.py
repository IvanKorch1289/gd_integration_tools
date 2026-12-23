"""Smoke: фикстуры testkit импортируются без ошибок.

Не поднимает контейнеры — проверяет только, что модули загружаются и
содержат ожидаемые атрибуты. Реальные docker-фикстуры покрыты в
chaos/integration suite'ах.
"""

from __future__ import annotations


def test_fixture_modules_importable() -> None:
    """Все fixture-модули импортируются и экспортируют ожидаемые символы."""
    from testkit.fixtures import db, redis, temporal, tenant, toxiproxy

    assert hasattr(db, "postgres_url")
    assert hasattr(redis, "redis_url")
    assert hasattr(toxiproxy, "Toxiproxy")
    assert hasattr(toxiproxy, "toxiproxy")
    assert hasattr(temporal, "temporal_env")
    assert hasattr(tenant, "tenant_context")


def test_pytest_plugin_lists_fixtures() -> None:
    """pytest_plugins содержит все ожидаемые fixture-модули."""
    from testkit import pytest_plugin

    plugins = set(pytest_plugin.pytest_plugins)
    assert {
        "testkit.chaos_fixtures",
        "testkit.fixtures.db",
        "testkit.fixtures.redis",
        "testkit.fixtures.toxiproxy",
        "testkit.fixtures.temporal",
        "testkit.fixtures.tenant",
    } <= plugins


def test_chaos_chain_fixtures_are_registered() -> None:
    """Фикстуры 11 цепочек — pytest-фикстуры из модуля, подключённого плагином.

    Без модуля в ``pytest_plugins`` тесты ``tests/chaos/test_*_chain.py`` падают
    на setup с «fixture not found» — так они и не выполнялись.
    """

    from testkit import chaos_fixtures, pytest_plugin

    assert "testkit.chaos_fixtures" in pytest_plugin.pytest_plugins
    chain_fixtures = [
        name for name in chaos_fixtures.__all__ if name.startswith("toxiproxy_")
    ]
    assert len(chain_fixtures) == 11
    for name in chain_fixtures:
        fixture = getattr(chaos_fixtures, name)
        # Объект фикстуры: в pytest 9 это экземпляр FixtureFunctionDefinition.
        assert type(fixture).__name__ == "FixtureFunctionDefinition", name


def test_top_level_exports() -> None:
    """testkit.__init__ переэкспортирует основные символы."""
    import testkit

    for name in (
        "HARCassette",
        "HARRecorder",
        "RouteRunResult",
        "RouteRunner",
        "build_replay_transport",
        "load_cassette",
        "record_session",
    ):
        assert hasattr(testkit, name), name
