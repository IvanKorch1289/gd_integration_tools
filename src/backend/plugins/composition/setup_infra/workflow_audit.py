"""Модуль отвечает за инициализацию и закрытие sink аудита workflow в ClickHouse.
``_init_workflow_audit_sink`` применяет все миграции каталога audit-миграций по
порядку имён, стартует ``ClickHouseBulkWriter`` (таблица ``workflow_audit``) и
регистрирует singleton ``WorkflowAuditSink``; при любом сбое, включая отсутствие
миграций, sink остаётся ``None``. ``_close_workflow_audit_sink`` сбрасывает
singleton, выполнив финальный flush.
"""

from __future__ import annotations

from pathlib import Path

from src.backend.core.logging import get_logger
from src.backend.infrastructure.clients.storage.clickhouse import get_clickhouse_client

app_logger = get_logger("application")

#: Каталог с SQL-миграциями аудита; тот же примонтирован в prod-compose в
#: ``docker-entrypoint-initdb.d``.
_MIGRATIONS_DIR = (
    Path(__file__).resolve().parents[3] / "services" / "audit" / "migrations"
)


async def _init_workflow_audit_sink() -> None:
    """Создаёт :class:`WorkflowAuditSink` + :class:`ClickHouseBulkWriter`.

    Применяет все миграции :data:`_MIGRATIONS_DIR` по порядку имён (каждая
    идемпотентна: таблицу ``workflow_audit`` создаёт ``0010``-, колонки, которые
    пишет sink, добавляет ``0011_workflow_audit_columns``), стартует bulk-writer
    и регистрирует singleton sink. Все шаги обёрнуты в ``try/except``: если
    ClickHouse недоступен — sink остаётся ``None``, и :class:`WorkflowFacade`
    работает в no-op режиме (см. docstring facade).
    """
    from src.backend.infrastructure.clients.storage.clickhouse_bulk_writer import (
        ClickHouseBulkWriter,
    )
    from src.backend.services.audit.workflow_audit_sink import (
        WorkflowAuditSink,
        set_workflow_audit_sink,
    )

    try:
        client = get_clickhouse_client()
        migrations = sorted(_MIGRATIONS_DIR.glob("*.sql"))
        if not migrations:
            raise FileNotFoundError(f"Миграции аудита не найдены: {_MIGRATIONS_DIR}")
        for ddl_path in migrations:
            await client.apply_ddl_file(ddl_path)
        writer = ClickHouseBulkWriter(client=client, table="workflow_audit")
        await writer.start()
        sink = WorkflowAuditSink(writer=writer)
        set_workflow_audit_sink(sink)
        app_logger.info("WorkflowAuditSink инициализирован")
    except Exception as exc:
        app_logger.warning("WorkflowAuditSink init skipped: %s", str(exc)[:200])


async def _close_workflow_audit_sink() -> None:
    """Graceful shutdown sink: финальный flush + остановка writer'а."""
    from src.backend.services.audit.workflow_audit_sink import (
        get_workflow_audit_sink,
        reset_workflow_audit_sink,
    )

    sink = get_workflow_audit_sink()
    if sink is None:
        return
    try:
        await sink.aclose()
    finally:
        reset_workflow_audit_sink()
