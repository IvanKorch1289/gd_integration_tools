"""Флаги функциональности: security, multi-tenancy, observability и sandbox.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprints1821Flags`` входит в :class:`FeatureFlags` через множественное наследование.

Operational + Security GAP Carryover:
- ``waf_strict_zero_allowlist``
- ``failing_tests_quarantined_off``
- ``sandbox_amortised_final`` (ADR-NEW-6 / B-4)
- ``core_entities_legacy_off``
- ``eventbus_dsl_enabled`` (V22 NEW)
- ``langfuse_production_wired``
- ``opa_runtime_query_enabled``
- ``multi_tenant_rate_limit_enabled`` (Gateway-centralization)
- ``pii_response_middleware_enabled``
- ``per_route_timeout_enabled`` (Gateway-centralization gap)

Resilience & Multi-tenancy:
- ``rls_postgres_enforce`` (B-03/G-08, ADR-NEW-12)
- ``tenant_cache_prefix_enabled`` (B-03 closure)
- ``rpa_resilience_wrapper_enabled`` (B-02 closure, ADR-NEW-13)
- ``scheduler_dlq_enabled`` (G-09 closure)
- ``webhook_resilience_policy_enabled`` (G-07 closure)
- ``desktop_rpa_session_pool_enabled`` (F-12/B-09 closure)
- ``browser_cookies_redis_persist`` (G-06 closure)
- ``workflow_state_sqlite_persist`` (B-05 closure, ADR-NEW-14)
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprints1821Flags(BaseSettings):
    """Security, multi-tenancy, observability и sandbox — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    @staticmethod
    def _env_aware_default(env_var_name: str, prod_value: bool) -> bool:
        """(V2 P0 #5): env-aware default для security flags.

        Якщо env var не встановлена явно — повертає ``prod_value`` в production,
        ``not prod_value`` в development/staging. Дозволяє secure-by-default в prod
        без зламування dev/staging workflow.
        """
        import os

        from src.backend.core.config.base.app_base import AppBaseSettings

        # Read raw env var BEFORE pydantic-settings processing.
        explicit = os.environ.get(env_var_name)
        if explicit is not None:
            return explicit.lower() in ("1", "true", "yes", "on")

        # Try to read app environment from AppBaseSettings singleton.
        try:
            app_env = AppBaseSettings().environment  # type: ignore[attr-defined]
        except (ImportError, AttributeError, RuntimeError, ValueError) as app_exc:
            # D-AUDIT-983: narrow exceptions + observability.
            # ImportError — AppBaseSettings module missing, AttributeError
            # — environment attribute change, RuntimeError — settings
            # unavailable, ValueError — invalid env value.
            import logging

            logging.getLogger(__name__).debug(
                "sprints_18_21.app_env_fallback", extra={"error": str(app_exc)}
            )
            # AppBaseSettings not yet initialized (e.g. unit tests without env).
            # Default to NOT-prod для safety (rate limit OFF як default).
            return not prod_value
        return prod_value if app_env == "production" else not prod_value

    # ─── Operational + Security GAP Carryover (backbone) ──────
    waf_strict_zero_allowlist: bool = Field(
        default=True,
        title="WAF strict — нулевой allowlist (все :external через make_http_client)",
        description=(
            "(PLAN.md V22). "
            "При True tools/check_waf_coverage.py требует пустой allowlist; "
            "23 callsites из tools/check_waf_coverage_allowlist.txt должны быть "
            "мигрированы на OutboundHttpClient через core.net.make_http_client(). "
            "default-OFF до завершения миграции (express_bot / telegram_bot / opa / "
            "clickhouse / vault_cipher / ml_inference / proxy / imports / webhooks / "
            "search_providers / Vault×2 / bots×2) и make check-waf-coverage exit 0."
        ),
    )

    failing_tests_quarantined_off: bool = Field(
        default=True,
        title="Failing tests quarantine off (~91 pre-existing tests triage)",
        description=(
            "(PLAN.md V22). "
            "При True CI требует zero quarantined pre-existing failing tests; "
            "каждый тест должен быть либо fix / либо xfail-с-ADR / либо skip-под-FF. "
            "default-OFF до завершения triage ~91 теста (coverage ratchet 50→70%)."
        ),
    )

    sandbox_amortised_final: bool = Field(
        default=True,
        title="Plugin trust 2-tier (Tier-A signed / Tier-B sandboxed) — ADR-NEW-6",
        description=(
            "(ADR-NEW-6 / B-4, PLAN.md V22). "
            "При True plugin.toml::trust_tier = 'A' | 'B' обязателен. Tier-A (signed by "
            "org-CA cosign) — runtime sandbox disabled; isolation через capability-gate "
            "+ code-review CI + supply-chain. Tier-B (untrusted/external) — strict e2b/"
            "pyodide. F-2 closure через model change, не sandbox-tuning. "
            "default-OFF до cosign-signing pipeline integration в make security."
        ),
    )

    core_entities_legacy_off: bool = Field(
        default=True,
        title="core_entities legacy removal (users/orders/orderkinds final cleanup)",
        description=(
            "(PLAN.md V22). "
            "При True services/core/{users.py,orders.py,orderkinds.py} удаляются; "
            "все импортёры переключены на extensions/core_entities/ (carryover). "
            "default-OFF до 0 импортов legacy путей в src/backend/."
        ),
    )

    eventbus_dsl_enabled: bool = Field(
        default=True,
        title="RouteBuilder .to_eventbus()/.from_eventbus() DSL",
        description=(
            "(V22 NEW, PLAN.md). "
            "При True активирует RouteBuilder.to_eventbus(topic, payload_ref) + "
            ".from_eventbus(topic_pattern, ack_mode) + 2 step-type (eventbus_publish / "
            "eventbus_subscribe). EventBus production backend — (R1.8)."
        ),
    )

    langfuse_production_wired: bool = Field(
        default=True,
        title="LangFuse production wiring + cost dashboard",
        description=(
            "(PLAN.md V22). "
            "При True LangFuse callbacks v3 подключены в production (ai_workflow_handlers "
            "rag_query/multi_agent_supervisor/e2b_execute); AI cost dashboard собирает "
            "tokens × cost_usd per tenant/workflow. default-OFF до staging-smoke "
            "с LangFuse instance и cost-dashboard валидации."
        ),
    )

    opa_runtime_query_enabled: bool = Field(
        default=True,
        title="OPA runtime-query + Casbin tenant-scoped enforcer (S-L8-1/S-L8-2)",
        description=(
            "(PLAN.md V22, S-L8-1, S-L8-2). "
            "При True CapabilityPolicy интегрирован с Casbin tenant-scoped enforcer; "
            "AuthorizationGateway.opa_step() выполняет runtime-query к OPA-серверу; "
            "политики живут в infrastructure/policy/opa/policies/*.rego. "
            "default-OFF до smoke-test allow/deny decision + OPA-server в staging."
        ),
    )

    multi_tenant_rate_limit_enabled: bool = Field(
        default_factory=lambda: Sprints1821Flags._env_aware_default(
            env_var_name="FEATURE_MULTI_TENANT_RATE_LIMIT_ENABLED", prod_value=True
        ),
        title="Global rate-limit middleware (fastapi-limiter + per-tenant)",
        description=(
            "(PLAN.md V22  Gateway-centralization). "
            "При True entrypoints/middlewares/global_rate_limit.py "
            "RateLimitMiddleware активна: global default + per-route override + per-tenant "
            "namespace через Casbin/OPA. Базируется на fastapi-limiter (Redis backend). "
            "(V2 P0 #5 HIGH): env-aware default — production → True, "
            "development/staging → False. Override через "
            "FEATURE_MULTI_TENANT_RATE_LIMIT_ENABLED env var."
        ),
    )

    pii_response_middleware_enabled: bool = Field(
        default=True,
        title="PIIMaskingResponseMiddleware (S-L8-4) — глобальная маскировка JSON-ответов",
        description=(
            "(PLAN.md V22, S-L8-4). "
            "При True entrypoints/middlewares/pii_masking_response.py применяет "
            "core.security.pii_masker.default_masker к JSON-телам ответов на "
            "configurable path patterns (8 типов PII: jwt/iban/snils/card/passport/"
            "email/inn/phone). Унифицирует с DSL processor mask_pii и audit PII "
            "masking (foundation для A-07 PII Masker Unification). "
            "default-OFF до интеграции с RequestContext + smoke-test на realistic "
            "API path matrix."
        ),
    )

    per_route_timeout_enabled: bool = Field(
        default=True,
        title="Per-route timeout (route.toml [timeout] + DSL .policy.timeout)",
        description=(
            "(PLAN.md V22  Gateway-centralization gap). "
            "При True TimeoutMiddleware читает per-route "
            "registry (path-prefix → total seconds) и применяет route-specific cap "
            "вместо global settings.secure.request_timeout. Fallback на global "
            "default при отсутствии match. Source-of-truth: "
            "RouteManifest.timeout (RouteTimeoutSpec dataclass) либо DSL "
            ".policy.timeout(total=...). default-OFF до wiring RouteLoader → "
            "TimeoutMiddleware registry в lifespan + smoke-test на realistic "
            "route matrix."
        ),
    )

    # ─── Resilience & Multi-tenancy ───────────────────────────
    rls_postgres_enforce: bool = Field(
        default=True,
        title="PostgreSQL Row-Level Security + SET LOCAL tenant_id",
        description=(
            "(B-03/G-08, ADR-NEW-12). "
            "Активирует Alembic-policy ENABLE ROW LEVEL SECURITY на tenant-aware "
            "таблицах (начало: workflow_instance) + SQLAlchemy event listener "
            "SET LOCAL app.tenant_id из current_tenant() ContextVar на каждом "
            "begin-tx. При False — RLS-политики не накладываются (legacy WHERE filter). "
            "default-OFF до полного аудита tenant_id колонок и staging-smoke. "
            "Источник: gap-analysis/DEEP-RESEARCH-gd_integration_tools-2026-05-20.md."
        ),
    )

    tenant_cache_prefix_enabled: bool = Field(
        default=True,
        title="TenantCacheBackend wrapper с auto-prefix tenant:{id}:",
        description=(
            "(B-03 closure). "
            "Активирует infrastructure/cache/tenant_wrapper.py::TenantCacheBackend — "
            "auto-prefix всех cache-keys через tenant ContextVar. "
            "При False — wrapping no-op (прямая делегация в underlying backend)."
            " NB: описание раньше утверждало «default-OFF до миграции callsites», "
            "что противоречило фактическому значению поля. Значение по умолчанию — "
            "``True`` (изоляция включена); менять его на False имеет смысл только "
            "вместе с отключающим аудитом кода."
        ),
    )

    rpa_resilience_wrapper_enabled: bool = Field(
        default=True,
        title="RPACallPolicy единый resilience-фасад для RPA/CDC/FileWatcher",
        description=(
            "(B-02 closure, ADR-NEW-13). "
            "Активирует core/resilience/rpa_policy.py::RPACallPolicy — композиция "
            "tenacity retry + circuit breaker + DLQ для browser_pool/cdc/file_watcher/"
            "webhook_scheduler/desktop_rpa_client. При False — call-сайты используют "
            "legacy ad-hoc try/except (события теряются без DLQ). "
            "NB: описание раньше утверждало «default-OFF до миграции 5 callsites», "
            "что противоречило фактическому значению поля. Значение по умолчанию — "
            "``True`` (resilience-обёртка включена); отключать его следует только "
            "вместе с аудитом call-сайтов."
        ),
    )

    scheduler_dlq_enabled: bool = Field(
        default=True,
        title="APScheduler EVENT_JOB_ERROR → DLQ writer (G-09)",
        description=(
            "(G-09 closure). "
            "Активирует infrastructure/scheduler/dlq.py — listener для "
            "EVENT_JOB_ERROR пишет failed job в DLQWriter с kind='scheduler_job'. "
            "Admin endpoint /admin/scheduler/dlq (list/retry/delete) — RBAC OPERATOR/SUPER_ADMIN. "
            "default-OFF до интеграции с UnifiedDLQ Postgres backend и audit."
        ),
    )

    webhook_resilience_policy_enabled: bool = Field(
        default=True,
        title="WebhookSink + webhook_scheduler через RPACallPolicy (G-07)",
        description=(
            "(G-07 closure). "
            "Активирует обёртку send()/execute_webhook() через RPACallPolicy — "
            "tenacity retry + circuit breaker per-host + DLQ при исчерпании budget. "
            "При False — webhook вызовы используют legacy try/except (события теряются). "
            "default-OFF до интеграции с RPACallPolicy (W3) и chaos-теста 5xx burst."
        ),
    )

    desktop_rpa_session_pool_enabled: bool = Field(
        default=True,
        title="DesktopRPASessionPool persistent httpx-AsyncClient (F-12/B-09)",
        description=(
            "(F-12 + B-09 closure). "
            "Активирует services/rpa/desktop_session_pool.py — pool persistent "
            "httpx-clients с session affinity по app_name, auto-reconnect на stale "
            "handle, TTL 30 min через TaskRegistry. При False — DesktopRpaClient "
            "создаёт новый httpx-instance на каждый вызов (B-09). "
            "NB: описание раньше утверждало «default-OFF до warm 5 sessions smoke», "
            "что противоречило фактическому значению поля. Значение по умолчанию — "
            "``True`` (пул включён)."
        ),
    )

    browser_cookies_redis_persist: bool = Field(
        default=True,
        title="Browser session cookies persistence через Redis hash (G-06)",
        description=(
            "(G-06 closure). "
            "Активирует services/rpa/browser_pool.py::save_cookies/restore_cookies "
            "через Redis hash 'browser:session:{tenant}:{user}:{domain}' c TTL 24h. "
            "При False — каждый acquire() = новый login (S-L5-2). "
            "NB: описание раньше утверждало «default-OFF до integration-теста на "
            "browser restart preservation», что противоречило фактическому значению "
            "поля. Значение по умолчанию — ``True`` (cookies персистятся)."
        ),
    )

    workflow_state_sqlite_persist: bool = Field(
        default=True,
        title="WorkflowState SQLAlchemy + saga compensating persistence (ADR-NEW-14)",
        description=(
            "(B-05 closure, ADR-NEW-14, carryover K-OPS-1). "
            "Owner: K3 Workflow. "
            "Активирует infrastructure/workflow/saga_state.py::WorkflowState SQLAlchemy "
            "model + WorkflowStateRepository (save/load/list_compensating) + alembic "
            "migration. PGRunnerBackend checkpoint после step + restore compensating "
            "actions при retry. При False — checkpoints в памяти (теряются на restart, B-05). "
            "default-OFF до integration test 4 crash-recover сценариев."
        ),
    )


__all__ = ("Sprints1821Flags",)
