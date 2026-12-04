"""Флаги функциональности: экспериментальные (eventbus, activity, OpenFeature, semver плагинов, frontend).

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``ExperimentalFlags`` входит в :class:`FeatureFlags` через множественное наследование.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ExperimentalFlags(BaseSettings):
    """Экспериментальные (eventbus, activity, OpenFeature, semver плагинов, frontend) — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    eventbus_facade: bool = Field(
        default=True,
        title="EventBus: единая абстракция (Kafka/RabbitMQ/NATS)",
        description=(
            "K7 Wave 1. Owner: K7 EventBus. ETA: S2-W1. "
            "Активирует EventBusBackend ABC + 3 backend'а. "
            "default-OFF до прохождения shared protocol-тестов."
        ),
    )

    eventbus_file_watcher: bool = Field(
        default=True,
        title="EventBus: FileWatcherSource через watchfiles.awatch",
        description=(
            "K7 Wave 4. Owner: K7 EventBus. ETA: S2-W4. "
            "Активирует регистрацию FileWatcherSource в routes-discovery. "
            "default-OFF до подключения в reference route."
        ),
    )

    activity_capability_gate_enabled: bool = Field(
        default=True,
        title="E: capability-проверка для Temporal activities",
        description=(
            "E. Включает CapabilityGate-проверку до вызова "
            "Temporal-activity (V15 R-V15-1). При False декоратор "
            "capability_guarded_activity превращается в NoOp. "
            "default-OFF до интеграции с PluginLoader runtime-контекстом."
        ),
    )

    ai_workflow_activity_enabled: bool = Field(
        default=True,
        title="C: LLM-activity wrapper для Temporal",
        description=(
            "C. Включает регистрацию llm_activity в Temporal "
            "Worker через register_llm_activity(). При False регистрация — "
            "NoOp; activity-функция импортируется, но не подключается. "
            "default-OFF до staging-теста с реальным LiteLLM gateway."
        ),
    )

    openfeature_external: bool = Field(
        default=False,  # D-AUDIT-FIX-184-2 (2026-08-05): code matches doc
        title="OpenFeature external provider (Flagsmith)",
        description=(
            "Sprint 7 Team T5. Owner: T5 Plugin/Platform. ETA: S7. "
            "При True FlagsmithProvider начинает резолвить feature-flag из "
            "external Flagsmith instance (per-tenant scope через "
            "EvaluationContext). При False — все resolve_* возвращают default, "
            "приложение использует только локальный feature_flags.<name>. "
            "default-OFF до развёртывания Flagsmith instance и smoke-теста."
        ),
    )

    plugin_semver_strict: bool = Field(
        default=True,
        title="Plugin semver strict-режим (requires_core обязан иметь верхний bound)",
        description=(
            "(S3-W5). "
            "При True check_plugin_semver() и semver_checker дополнительно проверяют, "
            "что requires_core содержит явный верхний ограничитель (<X.Y или ~=X.Y). "
            "default-OFF до завершения аудита всех plugin.toml манифестов."
        ),
    )

    frontend_plugin_marketplace: bool = Field(
        default=True,
        title="Plugin Marketplace Streamlit UI (таблица плагинов + toggle)",
        description=(
            "K5 Wave 3. Owner: K5 DSL. ETA: S3-W3. "
            "Активирует страницу 60_Plugin_Marketplace.py — список installed plugins, "
            "фильтр по status (active/all/disabled), manifest-expander, action-toggle. "
            "default-OFF до staging-smoke + REST /api/v1/admin/plugins/* endpoints."
        ),
    )

    workflow_exchange_wrapping: bool = Field(
        default=True,
        title="B1-phase-2: опциональный Exchange wrapping в workflow executor",
        description=(
            "Default True — все процессоры мигрированы на Exchange API. "
            "Если False — fallback к dict→dict (legacy processors). "
            "Production читает через getattr(..., True) — теперь match. "
            "B1-phase-2 closure."
        ),
    )


__all__ = ("ExperimentalFlags",)
