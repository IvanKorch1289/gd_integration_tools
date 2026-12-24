"""Схема PostgreSQL, собранная миграциями, совпадает с целевыми метаданными.

Два теста, два направления:

* модель → база: после ``alembic upgrade head`` у каждой таблицы целевых
  метаданных есть все колонки модели. Расхождение в этом направлении означает,
  что ORM-запись падает на PostgreSQL (нет таблицы или колонки), а в dev_light
  оно невидимо: схема строится через ``create_all`` по моделям;
* база → модель: ``alembic check`` не находит операций. Расхождение означает,
  что объект создан миграцией и не описан в метаданных — автогенерация
  предложит его удалить.

Границы проверки: наличие колонок и индексов, но не типы и не значения по
умолчанию — дрейф вида «колонка сменила тип» эти тесты не замечают.

"""

from __future__ import annotations

import pytest
from sqlalchemy import URL, create_engine, inspect

from src.backend.infrastructure.database.migrations.target_metadata import (
    load_target_metadata,
)
from tests.integration.conftest import (
    pg_settings_env,
    run_alembic_check,
    run_alembic_upgrade,
)

#: Таблицы, модели которых обязаны попасть в целевые метаданные. Без этой
#: проверки гейт проходит впустую, если модели расширений не загрузились
#: (например, из-за неполных настроек окружения): сравнивать нечего.
_EXPECTED_TABLES: frozenset[str] = frozenset(
    {"dsl_snapshots", "files", "orderkinds", "orders", "scheduler_run_history", "users"}
)


def _missing_in_schema(db_env: dict[str, str]) -> list[str]:
    """Перечислить модели, не попавшие в метаданные, и отсутствующие в схеме таблицы и колонки."""
    url = URL.create(
        "postgresql+psycopg",
        username=db_env["DB_USERNAME"],
        password=db_env["DB_PASSWORD"],
        host=db_env["DB_HOST"],
        port=int(db_env["DB_PORT"]),
        database=db_env["DB_NAME"],
    )
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        schema_tables = set(inspector.get_table_names())
        problems: list[str] = []
        tables = load_target_metadata().tables
        for name in sorted(_EXPECTED_TABLES - tables.keys()):
            problems.append(f"{name}: модель не загрузилась в целевые метаданные")
        for name, table in sorted(tables.items()):
            if name not in schema_tables:
                problems.append(f"{name}: таблица есть в моделях, в схеме нет")
                continue
            schema_columns = {column["name"] for column in inspector.get_columns(name)}
            missing = [c.name for c in table.columns if c.name not in schema_columns]
            if missing:
                problems.append(f"{name}: нет колонок {missing}")
        return problems
    finally:
        engine.dispose()


@pytest.mark.integration
@pytest.mark.postgres
@pytest.mark.timeout(120)
def test_model_columns_exist_after_migrations() -> None:
    """После ``upgrade head`` в схеме есть все таблицы и колонки моделей."""
    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError:
        pytest.skip("testcontainers[postgres] не установлен")

    with PostgresContainer("postgres:16-alpine") as pg:
        db_env = pg_settings_env(pg)
        run_alembic_upgrade(db_env)

        problems = _missing_in_schema(db_env)

    assert not problems, "схема отстаёт от моделей:\n" + "\n".join(problems)


@pytest.mark.integration
@pytest.mark.postgres
@pytest.mark.timeout(180)
def test_schema_matches_target_metadata_without_drift() -> None:
    """``alembic check`` чист: в базе нет объектов, которых нет в метаданных."""
    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError:
        pytest.skip("testcontainers[postgres] не установлен")

    with PostgresContainer("postgres:16-alpine") as pg:
        db_env = pg_settings_env(pg)
        run_alembic_upgrade(db_env)

        output = run_alembic_check(db_env)

    assert "No new upgrade operations detected" in output
