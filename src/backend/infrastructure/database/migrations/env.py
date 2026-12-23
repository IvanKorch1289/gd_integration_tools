"""Окружение Alembic: целевая схема, соединение с БД и блокировка на время миграций."""

import asyncio
from collections.abc import AsyncIterator
from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from src.backend.core.config.settings import settings
from src.backend.core.logging import get_logger
from src.backend.infrastructure.database.migrations.target_metadata import (
    load_target_metadata,
)
from src.backend.infrastructure.database.migrations.types import load_types

_logger = get_logger("alembic")

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = load_target_metadata()

config.set_main_option("sqlalchemy.url", settings.database.async_connection_url)  # type: ignore[arg-type]


def run_migrations_offline() -> None:
    """Сгенерировать SQL миграций без соединения с БД (режим ``--sql``).

    Вызовы ``context.execute()`` печатают SQL в стандартный вывод.

    """

    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **load_types(),
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Выполнить миграции на открытом соединении с БД."""

    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Выполнить миграции онлайн.

    PostgreSQL: миграции из ``versions/`` выполняются под распределённой
    блокировкой Redis — одновременно их выполняет один инстанс, остальные ждут
    освобождения; если блокировку взять не удалось, инстанс пропускает миграции.

    SQLite (профиль dev_light): миграции содержат PG-специфичный код (триггер
    ``pg_notify``, ``gen_random_uuid``, ``jsonb``) и не выполняются. Таблицы
    создаются через ``create_all`` по целевой схеме, затем применяется
    идемпотентный seed справочников (``orderkinds``). Привилегированные учётные
    записи создаются отдельно — ``manage.py bootstrap-admin``.

    """

    is_sqlite = settings.database.type.value == "sqlite"

    if is_sqlite:
        connectable = async_engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )
        async with connectable.begin() as connection:
            await connection.run_sync(target_metadata.create_all)
            from src.backend.infrastructure.database.migrations.seed_data import (
                apply_reference_seed,
            )

            await connection.run_sync(apply_reference_seed)
        await connectable.dispose()
        return

    try:
        from src.backend.infrastructure.clients.storage.redis_lock import (
            distributed_lock,
        )

        lock_ctx: Any = distributed_lock(
            "alembic:migrations", ttl_seconds=300, blocking_timeout=60.0
        )
    except ImportError:
        import contextlib

        @contextlib.asynccontextmanager
        async def _lock_ctx() -> AsyncIterator[bool]:
            yield True

        lock_ctx = _lock_ctx()

    async with lock_ctx as acquired:
        if not acquired:
            _logger.warning(
                "Could not acquire migration lock — another instance is running migrations"
            )
            return

        connectable = async_engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )

        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)

        await connectable.dispose()


def run_migrations_online() -> None:
    """Выполнить миграции с соединением с БД."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
