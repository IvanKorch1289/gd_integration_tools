"""Модуль регистрирует action-обработчики AI-сервисов, поиска и аналитики.
Каждая функция ``_register_*`` лениво импортирует getter сервиса и
передаёт в ``_register_service_actions`` таблицу пар
``(action, service_method)``: префиксы ``ai`` и ``agent_memory``
(агент, память агента), ``rag``, ``search``, ``web_search``,
``analytics``, ``notebooks`` и ``anomaly``.
"""

from __future__ import annotations

from src.backend.dsl.commands.setup.helpers import _register_service_actions


def _register_ai() -> None:
    from src.backend.services.ai.ai_agent import get_ai_agent_service

    _register_service_actions(
        get_ai_agent_service,
        (
            ("ai.search_web", "search_web"),
            ("ai.parse_webpage", "parse_webpage"),
            ("ai.chat", "chat"),
            ("ai.run_agent", "run_agent"),
        ),
    )


def _register_analytics_clickhouse() -> None:
    from src.backend.services.ops.analytics import get_analytics_service

    _register_service_actions(
        get_analytics_service,
        (
            ("analytics.insert_event", "insert_event"),
            ("analytics.insert_batch", "insert_batch"),
            ("analytics.query", "query"),
            ("analytics.count", "count"),
            ("analytics.aggregate", "aggregate"),
        ),
    )


def _register_search_elasticsearch() -> None:
    from src.backend.services.io.search import get_search_service

    _register_service_actions(
        get_search_service,
        (
            ("search.index_document", "index_document"),
            ("search.bulk_index", "bulk_index"),
            ("search.query", "search"),
            ("search.aggregate", "aggregate"),
            ("search.delete_document", "delete_document"),
        ),
    )


def _register_notebooks_wave_9_1() -> None:
    from src.backend.services.notebooks import get_notebook_service

    _register_service_actions(
        get_notebook_service,
        (
            ("notebooks.create", "create"),
            ("notebooks.get", "get"),
            ("notebooks.update_content", "update_content"),
            ("notebooks.restore_version", "restore_version"),
            ("notebooks.list", "list_all"),
            ("notebooks.delete", "delete"),
        ),
    )


def _register_rag_vector_db_llm() -> None:
    from src.backend.services.ai.rag_service import get_rag_service

    _register_service_actions(
        get_rag_service,
        (
            ("rag.ingest", "ingest"),
            ("rag.search", "search"),
            ("rag.augment_prompt", "augment_prompt"),
            ("rag.delete", "delete"),
            ("rag.count", "count"),
        ),
    )


def _register_agent_memory() -> None:
    from src.backend.services.ai.agent_memory import get_agent_memory_service

    _register_service_actions(
        get_agent_memory_service,
        (
            ("agent_memory.load", "load_memory"),
            ("agent_memory.save", "save_memory"),
            ("agent_memory.add_message", "add_message"),
            ("agent_memory.get_conversation", "get_conversation"),
            ("agent_memory.clear", "clear_conversation"),
            ("agent_memory.set_fact", "set_fact"),
            ("agent_memory.get_facts", "get_facts"),
        ),
    )


def _register_web_search_perplexity_tavily() -> None:
    from src.backend.infrastructure.clients.external.search_providers import (
        get_web_search_service,
    )

    _register_service_actions(
        get_web_search_service,
        (("web_search.query", "query"), ("web_search.deep_research", "deep_research")),
    )


def _register_anomaly_detection() -> None:
    from src.backend.services.ops.anomaly_detector import get_anomaly_detector

    _register_service_actions(
        get_anomaly_detector,
        (
            ("anomaly.observe", "observe"),
            ("anomaly.stats", "get_stats"),
            ("anomaly.list_metrics", "list_metrics"),
        ),
    )
