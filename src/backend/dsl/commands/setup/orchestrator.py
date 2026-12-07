"""Модуль содержит оркестратор регистрации всех action-обработчиков приложения.
``register_action_handlers`` вызывается на startup и последовательно
запускает функции ``_register_*`` из ``registers_domains.py``,
``registers_integrations.py`` и ``registers_workflow.py``. Перед этим
``_collect_call_function_whitelist_from_manifests`` передаёт в
``CallFunctionProcessor`` union ``call_function_modules`` из ``plugin.toml``.
"""

from __future__ import annotations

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
from src.backend.services.plugins.loader import load_plugin_manifests_for_migrations


def _collect_call_function_whitelist_from_manifests() -> None:
    """Собрать whitelist ``call_function`` модулей из plugin.toml.

    (2026-10-06): источник whitelist'а для
    :class:`CallFunctionProcessor`. Каждый extension декларирует
    ``call_function_modules = [...]`` в ``plugin.toml``; orchestrator
    склеивает union всех плагинов и регистрирует его в процессоре.

    Поведение:
        * работает независимо от ``v11.plugin_loader_enabled`` (sync
          scan, не вызывает lifecycle);
        * идемпотентно (повторный запуск доливает тот же union);
        * безопасный fallback: при сбое scan-прохода whitelist остаётся
          пустым, а процессор выдаст ``PermissionError`` в strict-режиме.
    """
    from src.backend.core.config.settings import settings as app_settings
    from src.backend.dsl.engine.processors.function_call import CallFunctionProcessor

    try:
        extensions_dir = getattr(
            getattr(app_settings, "v11", app_settings), "extensions_dir", None
        )
        if extensions_dir is None:
            return
        for mwp in load_plugin_manifests_for_migrations(extensions_dir):
            CallFunctionProcessor.register_active_whitelist(
                mwp.manifest.call_function_modules
            )
    except (ImportError, AttributeError, TypeError) as exc:
        # settings/v11 не инициализированы или manifest битый — не блокируем
        # bootstrap, whitelist останется пустым (fail-closed на стороне процессора).
        import logging

        logging.getLogger(__name__).debug(
            "call_function_whitelist_scan_failed", extra={"error": str(exc)}
        )


def register_action_handlers() -> None:
    """Регистрирует все action-handlers приложения.

    Функция идемпотентна — вызывается на startup приложения.
    Per-service registration делегировано в ``_register_xxx()`` helpers (extraction).
    Каждый helper делает свои own lazy imports (preserve original pattern).

    Дополнительно собирает ``call_function`` whitelist из
    ``extensions/<name>/plugin.toml`` через
    :func:`load_plugin_manifests_for_migrations` (sync, без лицензионного
    импорта ``entry_class``). Это работает при выключенном PluginLoader
    (``v11.plugin_loader_enabled=false``), чтобы whitelist не зависел от
    того, грузятся ли плагины на этом запуске.
    """
    _collect_call_function_whitelist_from_manifests()
    _register_orders()
    _register_files()
    _register_users()  # ITER 15: DSL-2 fix
    _register_orderkinds()  # ITER 15: DSL-2 fix
    _register_skb_api()
    _register_dadata()
    _register_tech()
    _register_ai()
    _register_admin()
    _register_analytics_clickhouse()
    _register_search_elasticsearch()
    _register_notebooks_wave_9_1()
    _register_rag_vector_db_llm()
    _register_agent_memory()
    _register_webhook_scheduler()
    _register_web_automation_multi_protocol()
    _register_web_search_perplexity_tavily()
    _register_data_export_excel_csv_pdf()
    _register_notifications_email_express_webhook_telegram()
    _register_anomaly_detection()
    _register_message_replay()
    _register_webhook_relay()
    _register_data_quality()
    _register_importgateway_w24()
    _register_scheduled_reports()
    _register_servicedsl_auto_register()
