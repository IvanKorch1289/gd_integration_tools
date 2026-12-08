"""Инициализация WorkflowAuditSink на startup: применяются миграции и регистрируется sink.

Внутри одного запуска sink пишет все колонки таблицы ``workflow_audit``, поэтому
применяются все SQL-файлы каталога миграций — в порядке имён, как
``docker-entrypoint-initdb.d`` в prod-compose. Если применить только файл с
``CREATE TABLE``, колонок ``actor``/``duration_ms``/``parent_workflow_id`` в
таблице не будет, и ClickHouse отклонит вставки.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_MIGRATIONS_DIR = (
    Path(__file__).resolve().parents[4]
    / "src"
    / "backend"
    / "services"
    / "audit"
    / "migrations"
)


@pytest.mark.asyncio
async def test_init_applies_all_migrations_then_registers_sink(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Миграции передаются клиенту по порядку имён, затем стартует writer и sink."""
    from src.backend.plugins.composition.setup_infra import (
        workflow_audit as audit_setup,
    )
    from src.backend.services.audit import workflow_audit_sink as sink_module

    client = SimpleNamespace(apply_ddl_file=AsyncMock())
    writer = MagicMock()
    writer.start = AsyncMock()
    registered: list[object] = []
    monkeypatch.setattr(audit_setup, "get_clickhouse_client", lambda: client)
    monkeypatch.setattr(sink_module, "set_workflow_audit_sink", registered.append)

    with patch(
        "src.backend.infrastructure.clients.storage.clickhouse_bulk_writer."
        "ClickHouseBulkWriter",
        return_value=writer,
    ):
        await audit_setup._init_workflow_audit_sink()

    applied = [call.args[0] for call in client.apply_ddl_file.await_args_list]
    expected = sorted(_MIGRATIONS_DIR.glob("*.sql"))
    assert applied == expected
    names = [path.name for path in applied]
    # Колонки, которые пишет sink, добавляет отдельная миграция после CREATE TABLE.
    assert names.index("0011_workflow_audit_columns.sql") > names.index(
        "0010_workflow_audit.sql"
    )
    assert all(path.is_file() for path in applied)
    writer.start.assert_awaited_once()
    assert len(registered) == 1
    assert registered[0]._writer is writer


@pytest.mark.asyncio
async def test_sink_stays_none_when_migrations_dir_is_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Без SQL-файлов writer не стартует и sink не регистрируется."""
    from src.backend.plugins.composition.setup_infra import (
        workflow_audit as audit_setup,
    )
    from src.backend.services.audit import workflow_audit_sink as sink_module

    client = SimpleNamespace(apply_ddl_file=AsyncMock())
    registered: list[object] = []
    monkeypatch.setattr(audit_setup, "get_clickhouse_client", lambda: client)
    monkeypatch.setattr(audit_setup, "_MIGRATIONS_DIR", tmp_path)
    monkeypatch.setattr(sink_module, "set_workflow_audit_sink", registered.append)

    await audit_setup._init_workflow_audit_sink()

    client.apply_ddl_file.assert_not_awaited()
    assert registered == []
