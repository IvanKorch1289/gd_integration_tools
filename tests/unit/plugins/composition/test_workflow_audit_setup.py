"""Инициализация WorkflowAuditSink на startup: применяется DDL и регистрируется sink.

Миграция ``0010_workflow_audit.sql`` нигде не применяется, кроме этого шага.
При переносе файла относительный путь считался от неверного каталога, файл не
находился — и DDL молча пропускался. Тест проверяет, что путь существует.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_init_applies_ddl_and_registers_sink(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Клиенту передаётся существующий DDL-файл, writer стартует, sink регистрируется."""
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

    client.apply_ddl_file.assert_awaited_once()
    ddl_path = client.apply_ddl_file.await_args.args[0]
    assert ddl_path.name == "0010_workflow_audit.sql"
    assert ddl_path.is_file()
    writer.start.assert_awaited_once()
    assert len(registered) == 1
    assert registered[0]._writer is writer
