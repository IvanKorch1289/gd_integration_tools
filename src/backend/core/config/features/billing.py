"""Флаги функциональности: billing и расширения.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``BillingFlags`` входит в :class:`FeatureFlags` через множественное наследование.

Per-tenant billing/quotas:
- ``per_tenant_billing_enabled``
- ``supply_chain_finale_strict``
- ``openfeature_flagsmith_backend``

Extensions Migration:
- ``extensions_core_entities``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BillingFlags(BaseSettings):
    """Billing и расширения — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    per_tenant_billing_enabled: bool = Field(
        default=True,
        title="Per-tenant billing/quotas (rpm/rpd/tokens/cost_usd)",
        description=(
            "K1 Sprint 7. Owner: K1 Security. ETA: S7. "
            "Активирует QuotasService (src/backend/services/billing/) и "
            "QuotaCheckMiddleware (src/backend/core/auth/quotas.py) — "
            "проверку per-tenant rpm/rpd/tokens/cost_usd на HTTP-уровне. "
            "При False сервис превращается в no-op (allowed=True для всех). "
            "default-OFF до интеграции с TenantContext + Redis backend и smoke."
        ),
    )

    supply_chain_finale_strict: bool = Field(
        default=True,
        title="Supply-chain finale (cosign sign для SBOM+wheels+image)",
        description=(
            "K1 Sprint 7. Owner: K1 Security. ETA: S7. "
            "Активирует strict-режим supply-chain-finale в "
            "tools/checks/check_supply_chain.py — cosign-sign для всех "
            "release-артефактов (SBOM, dist/*.whl, container image при "
            "наличии docker buildx). default-OFF до проверки полного pipeline "
            "и signing keys readiness."
        ),
    )

    openfeature_flagsmith_backend: bool = Field(
        default=True,
        title="OpenFeature SDK через FlagsmithProvider (external)",
        description=(
            "K1 Sprint 7. Owner: K1 Security. ETA: S7. "
            "Активирует миграцию feature-flag backend с InMemoryProvider на "
            "external Flagsmith через core/feature_flags/openfeature_provider.py. "
            "Управляется ENV FEATURE_FLAG_BACKEND=flagsmith. При False — "
            "in-memory provider (поведение совпадает с локальным реестром). "
            "default-OFF до развёртывания Flagsmith instance в staging."
        ),
    )

    extensions_core_entities: bool = Field(
        default=True,
        title="Extensions: core_entities (users/orders/orderkinds/files) вынесен",
        description=(
            "K9 Wave 3. Owner: K9 Frontend&Ext. ETA: S2-W3. "
            "При True ядро НЕ регистрирует CRUD из extensions/core_entities/. "
            "default-OFF до golden-test migration + ядро без импортов."
        ),
    )


__all__ = ("BillingFlags",)
