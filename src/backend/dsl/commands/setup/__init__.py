"""Пакет переэкспортирует функции регистрации action-обработчиков приложения.
Точка входа — ``register_action_handlers`` в ``orchestrator.py``; она
вызывается на startup и запускает функции ``_register_*`` из модулей
``registers_domains.py`` (доменные сущности, tech, admin, Service DSL),
``registers_integrations.py`` (ai, rag, поиск, analytics, notebooks) и
``registers_workflow.py`` (webhook, уведомления, export, replay, отчёты).
"""

from __future__ import annotations

from src.backend.dsl.commands.setup.helpers import _register_crud_actions
from src.backend.dsl.commands.setup.orchestrator import register_action_handlers
from src.backend.dsl.commands.setup.registers_domains import (
    _register_admin,
    _register_dadata,
    _register_files,
    _register_orderkinds,  # ITER 15: DSL-2 fix
    _register_orders,
    _register_servicedsl_auto_register,
    _register_skb_api,
    _register_tech,
    _register_users,  # ITER 15: DSL-2 fix
)
from src.backend.dsl.commands.setup.registers_integrations import (
    _register_agent_memory,
    _register_ai,
    _register_analytics_clickhouse,
    _register_anomaly_detection,
    _register_notebooks_wave_9_1,
    _register_rag_vector_db_llm,
    _register_search_elasticsearch,
    _register_web_search_perplexity_tavily,
)
from src.backend.dsl.commands.setup.registers_workflow import (
    _register_data_export_excel_csv_pdf,
    _register_data_quality,
    _register_importgateway_w24,
    _register_message_replay,
    _register_notifications_email_express_webhook_telegram,
    _register_scheduled_reports,
    _register_web_automation_multi_protocol,
    _register_webhook_relay,
    _register_webhook_scheduler,
)

__all__ = (
    "_register_admin",
    "_register_agent_memory",
    "_register_ai",
    "_register_analytics_clickhouse",
    "_register_anomaly_detection",
    "_register_crud_actions",
    "_register_dadata",
    "_register_data_export_excel_csv_pdf",
    "_register_data_quality",
    "_register_files",
    "_register_importgateway_w24",
    "_register_message_replay",
    "_register_notebooks_wave_9_1",
    "_register_notifications_email_express_webhook_telegram",
    "_register_orderkinds",  # ITER 15: DSL-2 fix
    "_register_orders",
    "_register_rag_vector_db_llm",
    "_register_scheduled_reports",
    "_register_search_elasticsearch",
    "_register_servicedsl_auto_register",
    "_register_skb_api",
    "_register_tech",
    "_register_users",  # ITER 15: DSL-2 fix
    "_register_web_automation_multi_protocol",
    "_register_web_search_perplexity_tavily",
    "_register_webhook_relay",
    "_register_webhook_scheduler",
    "register_action_handlers",
)
