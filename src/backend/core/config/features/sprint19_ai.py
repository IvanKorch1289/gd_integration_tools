"""Флаги функциональности: resilience, AI safety и frontend/DX.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint19AIFlags`` входит в :class:`FeatureFlags` через множественное наследование.

Security:
- ``vault_zero_downtime_rotation``
- ``current_frames_fallback``
- ``ai_safety_capability_unify``
- ``prod_hot_reload_disable``

Resilience:
- ``multi_replica_failover``
- ``manage_py_diagnose``
- ``adaptive_timeout_enabled``

AI/RAG:
- ``adaptive_rag_strategy_enabled``

Frontend/DX:
- ``quick_wins_pack``
- ``admin_react_mvp``
- ``dsl_usage_audit_enabled``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint19AIFlags(BaseSettings):
    """Resilience, AI safety и frontend/DX — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── Resilience (2) ─────────────────────────────────────
    multi_replica_failover: bool = Field(
        default=True,
        title="SmartSessionManager multi-replica failover (S-L6-4)",
        description=(
            "(PLAN.md V22, S-L6-4). "
            "При True SmartSessionManager поддерживает multi-replica failover: "
            "replication-lag monitoring через pg_stat_replication + auto-routing по lag-budget. "
            "Chaos test (kill replica) должен проходить. "
            "default-OFF до chaos-test validation."
        ),
    )

    manage_py_diagnose: bool = Field(
        default=True,
        title="manage.py diagnose aggregator JSON output для CI",
        description=(
            "(PLAN.md V22). "
            "При True manage.py diagnose выводит JSON со status всех subsystems: "
            "db/redis/kafka/vault/llm-gateway/health/endpoints. "
            "CI-gate: diagnose JSON exit 0 только при all-healthy. "
            "default-OFF до diagnose output schema review."
        ),
    )

    # ─── Security (4) ──────────────────────────────────────
    vault_zero_downtime_rotation: bool = Field(
        default=True,
        title="Vault zero-downtime secret rotation (S-L6-6)",
        description=(
            "(PLAN.md V22, S-L6-6). "
            "При True graceful Vault reconnect: сохранение старого secret N минут drift-toleration + "
            "validation новых credentials ДО активации. "
            "default-OFF до rotation smoke-test."
        ),
    )

    current_frames_fallback: bool = Field(
        default=True,
        title="sys._current_frames() graceful fallback для PyPy/Jython (F-6)",
        description=(
            "(PLAN.md V22, F-6 carryover). "
            "При True tools/checks/check_deadlock.py использует sys._current_frames() "
            "с graceful fallback на PyPy/Jython (где отсутствует). "
            "default-OFF до fallback smoke-test на PyPy."
        ),
    )

    ai_safety_capability_unify: bool = Field(
        default=True,
        title="AI Safety fs.write.<scope> unified capability (ADR-NEW-16/17/18 closure)",
        description=(
            "(PLAN.md V22). "
            "При True AI workspace fs.write.<scope> унифицирован: все write-operations "
            "проходят через AIWorkspaceManager с capability-checked scopes. "
            "fs.write.artifact / fs.write.session / fs.write.tenant. "
            "default-OFF до AI Safety audit."
        ),
    )

    prod_hot_reload_disable: bool = Field(
        default=True,
        title="APP_PROFILE=prod hot-reload disabled",
        description=(
            "(PLAN.md V22). "
            "При True hot-reload деактивируется при APP_PROFILE=prod "
            "(settings.app.profile == 'prod'). "
            "default-OFF до prod hot-reload validation."
        ),
    )

    # ─── Frontend/DX + K3 DSL (2) ──────────────────────────
    quick_wins_pack: bool = Field(
        default=True,
        title="Make new-adr + completions + release-notes + D3.js arch map",
        description=(
            "(PLAN.md V22). "
            'При True: make new-adr TITLE="..." + manage.py completions install + '
            "make release-notes + frontend/streamlit_app/pages/05_Architecture_Map.py (D3.js). "
            "default-OFF до quick-wins review."
        ),
    )

    dsl_usage_audit_enabled: bool = Field(
        default=True,
        title="DSL usage audit tools/audit/dsl_usage_audit.py",
        description=(
            "(PLAN.md V22). "
            "При True tools/audit/dsl_usage_audit.py собирает статистику использования "
            "DSL процессоров: top-20 steps, avg latency, error rate per step type. "
            "default-OFF до audit dashboard integration."
        ),
    )

    adaptive_timeout_enabled: bool = Field(
        default=True,
        title="Adaptive timeout per (endpoint, client_region, traffic_class)",
        description=(
            "(PLAN.md V22, F-4 closure). "
            "При True HTTP timeout вычисляется per-request на основе: "
            "endpoint historical p99 + client_region latency profile + traffic_class SLA. "
            "Replacement для fixed-timeout config. default-OFF до "
            "12-hour production shadow-mode baseline."
        ),
    )

    admin_react_mvp: bool = Field(
        default=True,
        title="Admin UI React MVP (replace Streamlit 13_Cron_Builder + 14_Cron_Dashboard)",
        description=(
            "(PLAN.md V22, S-L4-2). "
            "При True Streamlit pages 13_Cron_Builder + 14_Cron_Dashboard "
            "redirect на new React admin at /admin/cron/* (separate SPA). "
            "default-OFF до React SPA deployment + 100% Streamlit feature parity."
        ),
    )

    adaptive_rag_strategy_enabled: bool = Field(
        default=True,
        title="Adaptive RAG strategy (HyDE + query-decomposition fallback)",
        description=(
            "(PLAN.md V22, S-L4-4). "
            "При True RAGService выбирает strategy per-query: simple lookup, "
            "HyDE (hypothetical doc embeddings), или query-decomposition для "
            "multi-hop questions. selection = classifier-based. "
            "default-OFF до RAGAS eval shows +5% faithfulness на 500 gold-set."
        ),
    )


__all__ = ("Sprint19AIFlags",)
