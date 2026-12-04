"""Флаги функциональности: расширения (plugins).

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``PluginsFlags`` входит в :class:`FeatureFlags` через множественное наследование.

T3:
- ``credit_pipeline_v2`` (T3 S7, credit_pipeline plugin (SKB/НБКИ) — V11 layout)
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PluginsFlags(BaseSettings):
    """Расширения (plugins) — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    extensions_credit_workflow: bool = Field(
        default=True,
        title="Extensions: credit_workflow первый reference plugin",
        description=(
            "K9 Wave 4. Owner: K9 Frontend&Ext. ETA: S2-W4. "
            "Активирует extensions/credit_workflow/ как первый business plugin. "
            "default-OFF до запуска reference workflow через Temporal."
        ),
    )

    credit_pipeline_v2: bool = Field(
        default=False,
        title="T3 S7: credit_pipeline plugin (SKB/НБКИ) — V11 layout",
        description=(
            "Активирует "
            "extensions/credit_pipeline/* как канонический credit-bus "
            "(SKB-Техно клиент через BaseExternalAPIClient + WAF) + "
            "Workflow DSL credit_assessment + DSL routes. "
            "При False — используется legacy services/integrations/skb.py. "
            "default-OFF до завершения миграции (flip ON)."
        ),
    )


__all__ = ("PluginsFlags",)
