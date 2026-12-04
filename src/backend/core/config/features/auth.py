"""Флаги функциональности: аутентификация (mTLS, mobile JWT).

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``AuthFlags`` входит в :class:`FeatureFlags` через множественное наследование.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthFlags(BaseSettings):
    """Аутентификация (mTLS, mobile JWT) — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # auth_mtls_client остаётся (НЕ удалён в scope W1 — ТОЛЬКО
    # auth_joserfc). Subagent случайно удалил оба; orchestrator
    # restore, чтобы не ломать 2 pre-existing tests.
    auth_mtls_client: bool = Field(
        default=False,
        title="Auth: mTLS client certificate authentication",
        description=(
            "mTLS client-cert аутентификация "
            "на entrypoints. default-OFF: требует CA-bundle конфигурации "
            "на ingress; включать только после K1 mTLS-test прогонов."
        ),
    )

    # mobile_jwt_enabled (ADR-0262/ADR-0264). Phase 1
    # skeleton. Default OFF keeps current demo-fail-closed production path.
    # Phase 2: revocation + per-device rate limit. Phase 3: OWASP review.
    mobile_jwt_enabled: bool = Field(
        default=False,
        title="Auth: mobile JWT authentication (ADR-0262/ADR-0264)",
        description=(
            "Phase 1 skeleton; "
            "default-OFF сохраняет текущий fail-closed demo-путь. "
            "Phase 2: revocation + per-device rate limit. "
            "Phase 3: OWASP review перед prod-включением."
        ),
    )

    # C2 (ledger, 2026-09-04): Phase 2 protections (revocation + per-device
    # rate limit, M1-#22) — opt-in. Включать ВМЕСТЕ с mobile_jwt_enabled в
    # production: RedisRevocationStore fail-CLOSED при Redis outage
    # (mobile_jwt_revoc_fail_closed, default True).
    mobile_jwt_protections_enabled: bool = Field(
        default=False,
        title="Auth: mobile JWT Phase 2 protections (revocation + rate limit)",
        description=(
            "C2 (ledger, 2026-09-04). Opt-in; включать "
            "ВМЕСТЕ с mobile_jwt_enabled в production. "
            "RedisRevocationStore fail-CLOSED при Redis outage."
        ),
    )


__all__ = ("AuthFlags",)
