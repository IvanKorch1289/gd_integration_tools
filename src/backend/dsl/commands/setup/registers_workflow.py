"""Модуль регистрирует action-обработчики планировщиков, уведомлений и отчётов.
Каждая функция ``_register_*`` лениво импортирует getter сервиса и
передаёт в ``_register_service_actions`` таблицу пар
``(action, service_method)``: префиксы ``webhook`` (scheduler и relay с
DLQ), ``web`` (web-автоматизация), ``notify``, ``export``, ``replay``,
``dq``, ``connector`` и ``reports``.
"""

from __future__ import annotations

from src.backend.dsl.commands.setup.helpers import _register_service_actions


def _register_webhook_scheduler() -> None:
    from src.backend.services.ops.webhook_scheduler import get_webhook_scheduler

    _register_service_actions(
        get_webhook_scheduler,
        (
            ("webhook.schedule", "schedule"),
            ("webhook.cancel", "cancel"),
            ("webhook.list_scheduled", "list_scheduled"),
            ("webhook.execute", "execute_webhook"),
        ),
    )


def _register_web_automation_multi_protocol() -> None:
    from src.backend.services.io.web_automation import get_web_automation_service

    _register_service_actions(
        get_web_automation_service,
        (
            ("web.navigate", "navigate"),
            ("web.click", "click"),
            ("web.fill_form", "fill_form"),
            ("web.extract_text", "extract_text"),
            ("web.extract_table", "extract_table"),
            ("web.screenshot", "screenshot"),
            ("web.run_scenario", "run_scenario"),
            ("web.parse_page", "parse_page"),
            ("web.monitor_changes", "monitor_changes"),
        ),
    )


def _register_data_export_excel_csv_pdf() -> None:
    from src.backend.services.io.export_service import get_export_service

    _register_service_actions(
        get_export_service,
        (
            ("export.to_csv", "to_csv"),
            ("export.to_excel", "to_excel"),
            ("export.to_pdf", "to_pdf"),
        ),
    )


def _register_notifications_email_express_webhook_telegram() -> None:
    from src.backend.services.ops.notification_hub import get_notification_hub

    _register_service_actions(
        get_notification_hub,
        (
            ("notify.send", "send"),
            ("notify.email", "email"),
            ("notify.express", "express"),
            ("notify.express_broadcast", "express_broadcast"),
            ("notify.express_create_chat", "express_create_chat"),
            ("notify.express_event", "express_event"),
            ("notify.webhook", "webhook"),
            ("notify.telegram", "telegram"),
            ("notify.broadcast", "broadcast"),
        ),
    )


def _register_message_replay() -> None:
    from src.backend.services.ops.message_replay import get_replay_service

    _register_service_actions(
        get_replay_service,
        (
            ("replay.list", "list_messages"),
            ("replay.one", "replay_one"),
            ("replay.bulk", "replay_bulk"),
            ("replay.stats", "stats"),
        ),
    )


def _register_webhook_relay() -> None:
    # Layer 11: get_webhook_relay переехал из
    # `entrypoints/webhook/transformer` в
    # `services/integrations/webhook_relay` для соблюдения layer
    # invariants (dsl → services — allowed, dsl → entrypoints — нет).
    # backward-compat shim в entrypoints оставлен для extensions/tests.
    try:
        from src.backend.services.integrations.webhook_relay import get_webhook_relay
    except ImportError:
        return  # services module unavailable; skip registration

    _register_service_actions(
        get_webhook_relay,
        (
            ("webhook.relay", "relay"),
            ("webhook.transform", "transform"),
            ("webhook.dlq_list", "dlq_list"),
            ("webhook.dlq_retry", "dlq_retry"),
        ),
    )


def _register_data_quality() -> None:
    from src.backend.services.ops.data_quality import get_dq_monitor

    _register_service_actions(
        get_dq_monitor,
        (
            ("dq.check", "check"),
            ("dq.schema_infer", "schema_infer"),
            ("dq.stats", "stats"),
        ),
    )


def _register_importgateway_w24() -> None:
    from src.backend.services.integrations import get_import_service

    _register_service_actions(
        get_import_service,
        (
            ("connector.import", "import_action"),
            ("connector.list_imported", "list_imported"),
        ),
    )


def _register_scheduled_reports() -> None:
    from src.backend.services.ops.scheduled_reports import get_reports_service

    _register_service_actions(
        get_reports_service,
        (
            ("reports.schedule", "schedule"),
            ("reports.list", "list_reports"),
            ("reports.run_now", "run_now"),
            ("reports.history", "history"),
        ),
    )
