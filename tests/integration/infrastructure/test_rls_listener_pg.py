"""RLS tenant listener на реальном PostgreSQL (asyncpg).

Закрывает дефект: слушатель выполнял ``set_config`` через
``exec_driver_sql("... %s ...")`` — ``%s`` уходил в asyncpg как есть
(диалект использует позиционные ``$n``), первый же оператор рвал транзакцию,
и каждый запрос с тенантным контекстом отвечал 500 (вход по паролю, CRUD
сущностей).

Здесь проверяется весь путь: ``tenant_scope`` → ``after_begin`` → asyncpg.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.backend.core.tenancy import TenantContext, tenant_scope
from src.backend.infrastructure.database.rls_listener import (
    _INSTALLED_ENGINES,
    install_rls_tenant_listener,
)

pytestmark = [pytest.mark.integration, pytest.mark.postgres, pytest.mark.timeout(120)]

#: Тенант для проверки привязки настройки.
_TENANT = "tenant-rls-it"


@pytest.fixture(autouse=True)
def _enable_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Включает ``rls_postgres_enforce`` и чистит реестр engine'ов."""
    monkeypatch.setattr(
        "src.backend.infrastructure.database.rls_listener.feature_flags",
        SimpleNamespace(rls_postgres_enforce=True),
    )
    _INSTALLED_ENGINES.clear()


def _async_url(sync_url: str) -> str:
    """URL контейнера PostgreSQL для ``asyncpg``-драйвера."""
    return sync_url.replace("postgresql+psycopg2://", "postgresql+asyncpg://").replace(
        "postgresql://", "postgresql+asyncpg://"
    )


async def _current_setting(engine) -> str | None:
    """Значение ``app.tenant_id`` в транзакции свежей сессии."""
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(text("SELECT current_setting('app.tenant_id', true)"))
        ).scalar()


class TestRlsListenerOnPostgres:
    """after_begin-слушатель поверх настоящего asyncpg."""

    async def test_tenant_scope_binds_tenant_setting(self, test_db: str) -> None:
        """Внутри ``tenant_scope`` сессия получает ``app.tenant_id`` тенанта."""
        engine = create_async_engine(_async_url(test_db))
        try:
            install_rls_tenant_listener(engine)
            with tenant_scope(TenantContext(tenant_id=_TENANT)):
                value = await _current_setting(engine)
            assert value == _TENANT
        finally:
            await engine.dispose()

    async def test_without_tenant_scope_setting_stays_empty(self, test_db: str) -> None:
        """Без тенантного контекста слушатель не пишет настройку (fail-closed)."""
        engine = create_async_engine(_async_url(test_db))
        try:
            install_rls_tenant_listener(engine)
            value = await _current_setting(engine)
            assert value in (None, "")
        finally:
            await engine.dispose()
