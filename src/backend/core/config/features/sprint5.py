"""Флаги функциональности: security и DLQ.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint5Flags`` входит в :class:`FeatureFlags` через множественное наследование.

Security:
- ``supply_chain_ci_gate``
- ``dlq_replay_rbac``
- ``inbox_audit_pii_mask``

Resilience+Perf:
- ``dlq_unified_enabled``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint5Flags(BaseSettings):
    """Security и DLQ — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    supply_chain_ci_gate: bool = Field(
        default=True,
        title="Supply-chain CI gate (SBOM + pip-audit + cosign)",
        description=(
            "K1 Wave 3. Owner: K1 Auth/Secrets. ETA: S3-W3. "
            "Активирует обязательные supply-chain проверки в release pipeline: "
            "CycloneDX SBOM генерация, pip-audit vulnerability scan, "
            "cosign artifact signing. При False — gates пропускаются (warn-only). "
            "default-OFF (BLOCKER #4)."
        ),
    )

    dlq_replay_rbac: bool = Field(
        default=True,
        title="DLQ replay endpoint @require_role admin + audit-event",
        description=(
            "K1 Sprint 5 Wave 4. Owner: K1 Security. ETA: S5-W4. "
            "Активирует RBAC-проверку для /api/v1/admin/dlq/replay endpoint: "
            "@require_role('admin') + audit-event + @capability_guarded. "
            "default-OFF до интеграции с CasbinAuthorizationService и smoke-теста."
        ),
    )

    inbox_audit_pii_mask: bool = Field(
        default=True,
        title="Inbox dedup audit с PII masking через presidio",
        description=(
            "K1 Sprint 5 Wave 5. Owner: K1 Security. ETA: S5-W5. "
            "Активирует PII-маскировку (presidio) для audit-записей Inbox dedup. "
            "default-OFF до интеграции с PresidioAnalyzer и audit_events."
        ),
    )

    dlq_unified_enabled: bool = Field(
        default=True,
        title="DLQ transport-agnostic facade + Postgres dlq_events",
        description=(
            "K2 Sprint 5 Wave 2. Owner: K2 Resilience. ETA: S5-W2. "
            "Активирует UnifiedDeadLetterQueue (core/messaging/dlq.py) + "
            "Postgres-table dlq_events(transport,action,payload,error,...) + "
            "REST /api/v1/admin/dlq/replay + DSL .dlq(target,max_attempts). "
            "default-OFF до миграции существующих transport-specific DLQ."
        ),
    )


__all__ = ("Sprint5Flags",)
