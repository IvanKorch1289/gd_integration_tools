"""Поведенческие тесты таблиц registers_workflow / registers_integrations.

Кластер из 17 однотипных ``_register_*`` (ленивый getter сервиса +
``register_many`` спецификаций) не имеет прямого покрытия. Перед
дедупликацией каркаса фиксируем контракт каждого registrar'а: точный набор
action'ов, отображение ``action → service_method``, identity getter'а и
отсутствие payload_model. Любая потерянная/перепутанная пара упадёт здесь.
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from src.backend.dsl.commands.registry import action_handler_registry
from src.backend.dsl.commands.setup import registers_integrations, registers_workflow

_TABLES: list[tuple[Any, str, str, str, dict[str, str]]] = [
    (
        registers_workflow,
        "_register_webhook_scheduler",
        "src.backend.services.ops.webhook_scheduler",
        "get_webhook_scheduler",
        {
            "webhook.schedule": "schedule",
            "webhook.cancel": "cancel",
            "webhook.list_scheduled": "list_scheduled",
            "webhook.execute": "execute_webhook",
        },
    ),
    (
        registers_workflow,
        "_register_web_automation_multi_protocol",
        "src.backend.services.io.web_automation",
        "get_web_automation_service",
        {
            "web.navigate": "navigate",
            "web.click": "click",
            "web.fill_form": "fill_form",
            "web.extract_text": "extract_text",
            "web.extract_table": "extract_table",
            "web.screenshot": "screenshot",
            "web.run_scenario": "run_scenario",
            "web.parse_page": "parse_page",
            "web.monitor_changes": "monitor_changes",
        },
    ),
    (
        registers_workflow,
        "_register_data_export_excel_csv_pdf",
        "src.backend.services.io.export_service",
        "get_export_service",
        {
            "export.to_csv": "to_csv",
            "export.to_excel": "to_excel",
            "export.to_pdf": "to_pdf",
        },
    ),
    (
        registers_workflow,
        "_register_notifications_email_express_webhook_telegram",
        "src.backend.services.ops.notification_hub",
        "get_notification_hub",
        {
            "notify.send": "send",
            "notify.email": "email",
            "notify.express": "express",
            "notify.express_broadcast": "express_broadcast",
            "notify.express_create_chat": "express_create_chat",
            "notify.express_event": "express_event",
            "notify.webhook": "webhook",
            "notify.telegram": "telegram",
            "notify.broadcast": "broadcast",
        },
    ),
    (
        registers_workflow,
        "_register_message_replay",
        "src.backend.services.ops.message_replay",
        "get_replay_service",
        {
            "replay.list": "list_messages",
            "replay.one": "replay_one",
            "replay.bulk": "replay_bulk",
            "replay.stats": "stats",
        },
    ),
    (
        registers_workflow,
        "_register_webhook_relay",
        "src.backend.services.integrations.webhook_relay",
        "get_webhook_relay",
        {
            "webhook.relay": "relay",
            "webhook.transform": "transform",
            "webhook.dlq_list": "dlq_list",
            "webhook.dlq_retry": "dlq_retry",
        },
    ),
    (
        registers_workflow,
        "_register_data_quality",
        "src.backend.services.ops.data_quality",
        "get_dq_monitor",
        {"dq.check": "check", "dq.schema_infer": "schema_infer", "dq.stats": "stats"},
    ),
    (
        registers_workflow,
        "_register_importgateway_w24",
        "src.backend.services.integrations",
        "get_import_service",
        {
            "connector.import": "import_action",
            "connector.list_imported": "list_imported",
        },
    ),
    (
        registers_workflow,
        "_register_scheduled_reports",
        "src.backend.services.ops.scheduled_reports",
        "get_reports_service",
        {
            "reports.schedule": "schedule",
            "reports.list": "list_reports",
            "reports.run_now": "run_now",
            "reports.history": "history",
        },
    ),
    (
        registers_integrations,
        "_register_ai",
        "src.backend.services.ai.ai_agent",
        "get_ai_agent_service",
        {
            "ai.search_web": "search_web",
            "ai.parse_webpage": "parse_webpage",
            "ai.chat": "chat",
            "ai.run_agent": "run_agent",
        },
    ),
    (
        registers_integrations,
        "_register_analytics_clickhouse",
        "src.backend.services.ops.analytics",
        "get_analytics_service",
        {
            "analytics.insert_event": "insert_event",
            "analytics.insert_batch": "insert_batch",
            "analytics.query": "query",
            "analytics.count": "count",
            "analytics.aggregate": "aggregate",
        },
    ),
    (
        registers_integrations,
        "_register_search_elasticsearch",
        "src.backend.services.io.search",
        "get_search_service",
        {
            "search.index_document": "index_document",
            "search.bulk_index": "bulk_index",
            "search.query": "search",
            "search.aggregate": "aggregate",
            "search.delete_document": "delete_document",
        },
    ),
    (
        registers_integrations,
        "_register_notebooks_wave_9_1",
        "src.backend.services.notebooks",
        "get_notebook_service",
        {
            "notebooks.create": "create",
            "notebooks.get": "get",
            "notebooks.update_content": "update_content",
            "notebooks.restore_version": "restore_version",
            "notebooks.list": "list_all",
            "notebooks.delete": "delete",
        },
    ),
    (
        registers_integrations,
        "_register_rag_vector_db_llm",
        "src.backend.services.ai.rag_service",
        "get_rag_service",
        {
            "rag.ingest": "ingest",
            "rag.search": "search",
            "rag.augment_prompt": "augment_prompt",
            "rag.delete": "delete",
            "rag.count": "count",
        },
    ),
    (
        registers_integrations,
        "_register_agent_memory",
        "src.backend.services.ai.agent_memory",
        "get_agent_memory_service",
        {
            "agent_memory.load": "load_memory",
            "agent_memory.save": "save_memory",
            "agent_memory.add_message": "add_message",
            "agent_memory.get_conversation": "get_conversation",
            "agent_memory.clear": "clear_conversation",
            "agent_memory.set_fact": "set_fact",
            "agent_memory.get_facts": "get_facts",
        },
    ),
    (
        registers_integrations,
        "_register_web_search_perplexity_tavily",
        "src.backend.infrastructure.clients.external.search_providers",
        "get_web_search_service",
        {"web_search.query": "query", "web_search.deep_research": "deep_research"},
    ),
    (
        registers_integrations,
        "_register_anomaly_detection",
        "src.backend.services.ops.anomaly_detector",
        "get_anomaly_detector",
        {
            "anomaly.observe": "observe",
            "anomaly.stats": "get_stats",
            "anomaly.list_metrics": "list_metrics",
        },
    ),
]


@pytest.fixture(autouse=True)
def _restore_registry() -> Any:
    """Снапшот процесс-global реестра до теста, восстановление после."""
    handlers = action_handler_registry._handlers  # type: ignore[attr-defined]
    snapshot = dict(handlers)
    yield handlers
    handlers.clear()
    handlers.update(snapshot)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("module", "fn_name", "getter_module", "getter_name", "table"),
    _TABLES,
    ids=[t[1] for t in _TABLES],
)
def test_registrar_registers_exact_table(
    module: Any,
    fn_name: str,
    getter_module: str,
    getter_name: str,
    table: dict[str, str],
    _restore_registry: Any,
) -> None:
    """Registrator кладёт в реестр ровно заданную таблицу action→method."""
    getattr(module, fn_name)()
    handlers = _restore_registry
    for action, method in table.items():
        spec = handlers[action]
        assert spec.service_method == method, (
            f"{fn_name}: {action} → {spec.service_method}"
        )
        assert spec.payload_model is None, (
            f"{fn_name}: {action}: payload_model не ожидан"
        )
    expected_getter = getattr(importlib.import_module(getter_module), getter_name)
    assert handlers[next(iter(table))].service_getter is expected_getter


@pytest.mark.unit
def test_registrar_registers_no_extra_actions(_restore_registry: Any) -> None:
    """Ни один registrar не регистрирует action'ы вне своей таблицы."""
    known: set[str] = set()
    for row in _TABLES:
        known |= set(row[4])
    handlers = _restore_registry
    handlers.clear()
    for row in _TABLES:
        getattr(row[0], row[1])()
    assert set(handlers) == known, "зарегистрированы action'ы вне таблиц"


@pytest.mark.unit
def test_tables_cover_every_registrar() -> None:
    """Таблицы покрывают все 9+8 registrar-функций без пропусков."""
    for module in (registers_workflow, registers_integrations):
        fn_names = {
            name
            for name in dir(module)
            if name.startswith("_register")
            and callable(getattr(module, name))
            and getattr(module, name).__module__ == module.__name__
        }
        covered = {t[1] for t in _TABLES if t[0] is module}
        assert fn_names == covered, (
            f"{module.__name__}: расхождение {fn_names ^ covered}"
        )
