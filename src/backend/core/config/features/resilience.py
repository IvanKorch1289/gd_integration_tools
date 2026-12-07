"""Флаги функциональности: устойчивость и масштабирование.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``ResilienceFlags`` входит в :class:`FeatureFlags` через множественное наследование.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ResilienceFlags(BaseSettings):
    """Устойчивость и масштабирование — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    k8s_hpa_exporter: bool = Field(
        default=True,
        title="Prometheus k8s HPA exporter (container-level auto-scaler)",
        description=(
            "Активирует K8sHPAMetricsExporter — уровень 3 auto-scaler (R-V15-10). "
            "Экспортирует метрики в Prometheus-text формате через GET /metrics/hpa. "
            "default-OFF до интеграции с k8s HPA и staging-smoke."
        ),
    )

    otel_asyncpg: bool = Field(
        default=True,
        title="Resilience: OTel auto-instrumentation для asyncpg",
        description=(
            "Активирует opentelemetry-instrumentation-asyncpg. "
            "default-OFF до перформанс-baseline diff <5%."
        ),
    )

    task_watchdog_deadline: bool = Field(
        default=True,
        title="Resilience: TaskWatchdog deadline-эскалация для asyncio-задач",
        description=(
            "Активирует TaskWatchdog: регистрация задач с deadline_seconds + "
            "auto-cancel при превышении. default-OFF до chaos-теста с leak-detection."
        ),
    )

    pool_health_monitor: bool = Field(
        default=True,
        title="Storage: ConnectionPoolHealthMonitor (idle ping + reuse-on-demand)",
        description=(
            "Активирует фоновый health-monitor для DB/Redis/HTTP/ClickHouse pools. "
            "default-OFF до интеграции в 4 reference pools."
        ),
    )

    auto_scaler_process_level: bool = Field(
        default=True,
        title="Resilience: AutoScaler process-level (multi-process replication-safe)",
        description=(
            "Активирует process-level auto-scaler (в отличие от task-level): "
            "psutil.Popen fork-safety + shared memory metrics across workers. "
            "Используется для long-running sync tasks (gunicorn workers, Celery prefork). "
            "default-OFF до multi-process smoke test + shared memory cleanup."
        ),
    )

    auto_scaler_task_level: bool = Field(
        default=True,
        title="Resilience: AutoScaler task-level (asyncio-friendly)",
        description=(
            "Активирует task-level auto-scaler: per-asyncio-task metrics + "
            "current_task / running_task ratio для scale-up/down. "
            "Lightweight (per-task state), suitable для high-concurrency async workloads. "
            "default-OFF до baseline perf comparison vs process-level."
        ),
    )

    # (ADR-0268 Phase 2b): feature flag for middleware
    # migration to BreakerRegistry. When ON, CircuitBreakerMiddleware uses
    # BreakerPolicyAdapter (which delegates to BreakerRegistry, optionally
    # Redis-backed per Phase 1). When OFF, middleware keeps its own
    # _legacy_states dict (current behavior, safe for production).
    # Default OFF — gradual rollout per ADR-0268 §1 Phase 2b.
    circuit_breaker_use_registry: bool = Field(
        default=False,
        title="Phase 2b: middleware → BreakerRegistry via adapter",
        description=(
            "When ON, CircuitBreakerMiddleware records failures via "
            "BreakerPolicyAdapter → BreakerRegistry (multi-pod safe when "
            "registry uses Redis UOW). When OFF, middleware "
            "keeps its own _legacy_states dict (single-process, current "
            "behavior). Default OFF — gradual rollout via env flag. "
            "Plan: dev → staging → prod."
        ),
    )


__all__ = ("ResilienceFlags",)
