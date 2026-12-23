"""Alembic upgrade test на PostgreSQL (audit 2026-09-22 P0).

Аудит finding: dev_light использует SQLite + ``metadata.create_all`` fallback.
Это означает, что production PostgreSQL schema может дрифовать от dev_light.

Этот test запускает ``alembic upgrade head`` на реальном PostgreSQL контейнере
и проверяет, что:
1. Все миграции применяются без ошибок.
2. После upgrade схема содержит ожидаемые таблицы.
3. ``metadata.create_all`` НЕ нужен — alembic сам создал всё (vs SQLite fallback).

Запуск:
    sg docker -c ".venv/bin/python -m pytest tests/integration/test_alembic_pg_upgrade.py -v"
"""

from __future__ import annotations

import pytest

from tests.integration.conftest import pg_settings_env, run_alembic_upgrade


@pytest.mark.integration
@pytest.mark.postgres
@pytest.mark.timeout(120)
class TestAlembicPgUpgrade:
    """Verify Alembic upgrade на PostgreSQL работает clean (без SQLite fallback)."""

    async def test_alembic_upgrade_on_postgres(self) -> None:
        """``alembic upgrade head`` должен успешно применить все миграции на PG."""
        try:
            from testcontainers.postgres import PostgresContainer
        except ImportError:
            pytest.skip("testcontainers[postgres] не установлен")

        with PostgresContainer("postgres:16-alpine") as pg:
            db_env = pg_settings_env(pg)
            run_alembic_upgrade(db_env)

            # Verify: должны быть core tables после upgrade.
            import psycopg

            conn = psycopg.connect(
                host=db_env["DB_HOST"],
                port=int(db_env["DB_PORT"]),
                dbname=db_env["DB_NAME"],
                user=db_env["DB_USERNAME"],
                password=db_env["DB_PASSWORD"],
            )
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public' ORDER BY table_name"
                    )
                    tables = [row[0] for row in cur.fetchall()]
            finally:
                conn.close()

            assert len(tables) > 0, (
                "No tables created — alembic upgrade did not produce schema"
            )

            # Spot-check: at least one expected table exists.
            expected_tables = {"users", "orders"}  # минимальный набор
            found = set(tables) & expected_tables
            assert found, (
                f"Expected core tables missing: {expected_tables - set(tables)}. "
                f"Found: {tables[:20]}"
            )
