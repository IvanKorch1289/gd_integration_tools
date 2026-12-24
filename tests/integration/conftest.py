"""Conftest для интеграционных тестов.

Поднимает реальные контейнеры через testcontainers:
  - PostgreSQL (SQLAlchemy async engine)
  - Redis (aioredis клиент)

Фикстуры наследуют root conftest.py и переопределяют test_db / test_cache.

Зависимости: testcontainers-python, sqlalchemy[asyncio], asyncpg, redis.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def pg_settings_env(container: Any) -> dict[str, str]:
    """Переменные ``DB_*``, под которые настройки приложения указывают на контейнер.

    ``env.py`` миграций собирает адрес из ``settings.database`` (префикс ``DB_``)
    и заменяет им ``sqlalchemy.url`` из конфига; ``DATABASE_URL`` настройки не
    читают. Передать URL контейнера через ``sqlalchemy.url`` или ``DATABASE_URL``
    — значит выполнить миграции по адресу из профиля или CI-профиля.
    """
    return {
        # Тип задаётся явно: иначе subprocess наследует профиль окружения, и
        # dev_light уведёт миграции в SQLite-ветку env.py.
        "DB_TYPE": "postgresql",
        "DB_HOST": container.get_container_host_ip(),
        "DB_PORT": str(container.get_exposed_port(5432)),
        "DB_NAME": container.dbname,
        "DB_USERNAME": container.username,
        "DB_PASSWORD": container.password,
    }


def assert_schema_at_head(db_env: dict[str, str]) -> None:
    """Схема по адресу из ``db_env`` применена до головы цепочки миграций."""
    import psycopg
    from alembic.config import Config as AlembicConfig
    from alembic.script import ScriptDirectory

    # Относительный script_location alembic разрешает от текущего каталога
    # процесса, а не от каталога ini — путь привязывается к каталогу ini.
    cfg = AlembicConfig(str(ALEMBIC_INI))
    location = Path(cfg.get_main_option("script_location") or "")
    cfg.set_main_option(
        "script_location",
        str(location if location.is_absolute() else ALEMBIC_INI.parent / location),
    )

    with (
        psycopg.connect(
            host=db_env["DB_HOST"],
            port=int(db_env["DB_PORT"]),
            dbname=db_env["DB_NAME"],
            user=db_env["DB_USERNAME"],
            password=db_env["DB_PASSWORD"],
            connect_timeout=10,
        ) as conn,
        conn.cursor() as cur,
    ):
        try:
            cur.execute("SELECT version_num FROM alembic_version")
            applied = {row[0] for row in cur.fetchall()}
        except psycopg.errors.UndefinedTable:
            # Миграции не выполнялись вовсе.
            applied = set()
    heads = set(ScriptDirectory.from_config(cfg).get_heads())
    assert applied == heads, (
        f"схема не на голове миграций: применено {sorted(applied)}, голова {sorted(heads)}"
    )


def run_alembic_upgrade(db_env: dict[str, str]) -> None:
    """``alembic upgrade head`` отдельным процессом с адресом БД из ``db_env``.

    Отдельный процесс: настройки читают окружение при импорте, а в процессе
    pytest они уже созданы.

    Код возврата 0 мало: факт миграций проверяется схемой на голове цепочки
    (:func:`assert_schema_at_head`).

    Без Redis миграции не выполняются: ``env.py`` не получает распределённый
    лок и завершается с ошибкой — тест пропускается.
    """
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), "upgrade", "head"],
        cwd=ALEMBIC_INI.parent,
        env={**os.environ, **db_env, "VAULT_ENABLED": "false"},
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode != 0:
        tail = result.stderr[-3000:]
        if "Migration lock not acquired" in tail:
            pytest.skip(
                "alembic upgrade без Redis не выполняется: env.py не получает "
                "распределённый лок и завершается с ошибкой"
            )
        pytest.fail(
            "alembic upgrade head на контейнере PostgreSQL не выполнен:\n"
            f"{tail[-1500:]}"
        )
    assert_schema_at_head(db_env)


def run_alembic_check(db_env: dict[str, str]) -> str:
    """``alembic check`` отдельным процессом; расхождение с целевыми метаданными — fail.

    Возвращает стандартный вывод команды. Нужен доступный Redis: ``check``
    загружает ``env.py`` с тем же распределённым локом, что и миграции.
    Без Redis тест пропускается — так же, как и ``upgrade``.
    """
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), "check"],
        cwd=ALEMBIC_INI.parent,
        env={**os.environ, **db_env, "VAULT_ENABLED": "false"},
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode != 0:
        tail = result.stderr[-3000:]
        if "Migration lock not acquired" in tail:
            pytest.skip(
                "alembic check без Redis не выполняется: env.py не получает "
                "распределённый лок и завершается с ошибкой"
            )
        pytest.fail(
            "alembic check: схема, собранная миграциями, расходится с целевыми "
            "метаданными:\n"
            f"{(result.stdout + result.stderr)[-2500:]}"
        )
    return result.stdout


@pytest.fixture(scope="session")
def test_db():
    """PostgreSQL через testcontainers.

    Scope=session: контейнер поднимается один раз на всю сессию.
    Используйте транзакцию + rollback в каждом тесте для изоляции.

    Yields:
        SQLAlchemy async engine с подключением к тестовой БД.

    """
    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError:
        pytest.skip("testcontainers не установлен")

    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg.get_connection_url()


@pytest.fixture(scope="session")
def test_cache():
    """Redis через testcontainers.

    Yields:
        URL подключения к тестовому Redis.

    """
    try:
        from testcontainers.redis import RedisContainer
    except ImportError:
        pytest.skip("testcontainers не установлен")

    with RedisContainer() as redis:
        yield redis.get_connection_url()


@pytest.fixture(scope="session")
def pg_engine_with_alembic() -> Iterator[AsyncEngine]:
    """Поднимает Postgres-контейнер и накатывает alembic-миграции.

    Используется для тестов, требующих актуальной production-схемы
    (как правило, проверка PG-specific миграций или новых колонок).

    Yields:
        SQLAlchemy ``AsyncEngine`` поверх ``asyncpg``-URL.

    """
    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError:
        pytest.skip("testcontainers[postgres] не установлен")

    try:
        from sqlalchemy.ext.asyncio import create_async_engine
    except ImportError as exc:
        pytest.skip(f"sqlalchemy недоступен: {exc}")

    try:
        container = PostgresContainer("postgres:16-alpine")
        container.start()
    except Exception as exc:  # docker недоступен/нет прав/нет образа
        pytest.skip(f"Docker недоступен для testcontainers: {exc}")

    try:
        sync_url = container.get_connection_url()
        async_url = sync_url.replace("postgresql://", "postgresql+asyncpg://").replace(
            "postgresql+psycopg2://", "postgresql+asyncpg://"
        )

        run_alembic_upgrade(pg_settings_env(container))

        engine = create_async_engine(async_url, future=True)
        try:
            yield engine
        finally:
            import asyncio

            # Фикстура живёт дольше event loop'ов тестов: закрывать соединения
            # пула поздно — они привязаны к уже закрытому loop. Пул заменяется
            # новым, соединения закроет сборщик мусора вместе с контейнером.
            asyncio.run(engine.dispose(close=False))
    finally:
        container.stop()
