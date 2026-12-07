"""Флаги функциональности: resilience и производительность.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint5K2Flags`` входит в :class:`FeatureFlags` через множественное наследование.

Resilience+Perf:
- ``inbox_fail_closed``
- ``tenacity_finalized``
- ``per_tenant_rate_limit``
- ``graylog_chain_enabled``
- ``genai_chain_enabled``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint5K2Flags(BaseSettings):
    """Resilience и производительность — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── К2 Resilience+Perf ────────────────────────────────────
    inbox_fail_closed: bool = Field(
        default=True,
        title="Inbox dedup fail-closed (Redis-error → InboxUnavailable)",
        description=(
            "При True seen_or_mark() поднимает InboxUnavailable при Redis-error "
            "вместо silently-allowing duplicate. default-OFF до stress-теста."
        ),
    )

    tenacity_finalized: bool = Field(
        default=True,
        title="Tenacity unification финал (RetryPolicy/Budget → make_async_retry)",
        description=(
            "Активирует строгий режим: legacy RetryPolicy/RetryBudget classes "
            "поднимают DeprecationWarning. default-OFF до миграции callsites."
        ),
    )

    per_tenant_rate_limit: bool = Field(
        default=True,
        title="Per-tenant namespace в RateLimiter (scope=tenant)",
        description=(
            "Активирует scope=tenant key prefix в RateLimiter ключах. "
            "default-OFF до интеграции с TenantContext и smoke."
        ),
    )

    graylog_chain_enabled: bool = Field(
        default=True,
        title="Graylog fallback chain (TCP→HTTPS→disk)",
        description=(
            "Активирует graylog_chain.py — fallback при недоступности Graylog: "
            "TCP-pool → HTTPS-batch → disk-rotating buffer. "
            "default-OFF до прохождения chaos-теста."
        ),
    )

    genai_chain_enabled: bool = Field(
        default=True,
        title="GenAI provider fallback chain (primary→secondary→degraded)",
        description=(
            "Активирует genai_chain.py — fallback при недоступности primary "
            "LLM-провайдера: openai → anthropic → degraded local model. "
            "default-OFF до интеграции с LiteLLM gateway."
        ),
    )


__all__ = ("Sprint5K2Flags",)
