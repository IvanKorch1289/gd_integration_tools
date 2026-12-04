"""Флаги функциональности: AI/RAG и расширения workflow.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``AIRAGFlags`` входит в :class:`FeatureFlags` через множественное наследование.

AI/RAG Completion:
- ``rag_pii_retrieval_mask``
- ``guardrails_per_tenant``
- ``distributed_rl_redis_cluster``
- ``multimodal_rag_full``
- ``adaptive_rag_strategy``
- ``langgraph_checkpoint_ui``
- ``dspy_feedback_loop``
- ``ai_model_registry_ui``
- ``ai_route_optimization``
- ``embedding_ab_migration``
- ``embedding_v2_traffic`` (int 0.100)

Workflow Enhancement:
- ``workflow_audit_extended`` (default-ON)
- ``workflow_mtls_enabled``
- ``workflow_sla_dashboard_enabled`` (default-ON)
- ``workflow_worker_autoscale_enabled``
- ``workflow_visual_diff_enabled`` (default-ON)
- ``workflow_cron_builder_enabled`` (default-ON)
- ``workflow_cost_estimation_enabled`` (default-ON)
- ``workflow_reactive_triggers_enabled`` (REMOVED in Layer 3)
- ``workflow_template_library_enabled`` (default-ON)
- ``workflow_template_semantic_search``
- ``workflow_saga_viewer_enabled`` (default-ON)
- ``workflow_cancel_dsl_enabled`` (default-ON)
- ``workflow_versioning_ui_enabled`` (default-ON)
- ``ai_workflow_examples_enabled``
- ``ai_workflow_cost_estimation_enabled`` (default-ON)
- ``workflow_template_streamlit_enabled`` (default-ON)
- ``hitl_history_enabled`` (default-ON)
- ``workflow_cron_dashboard_enabled`` (default-ON)
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AIRAGFlags(BaseSettings):
    """AI/RAG и расширения workflow — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── AI/RAG Completion ────────────────────────────────────
    rag_pii_retrieval_mask: bool = Field(
        default=True,
        title="PII redaction в RAG retrieval pipeline",
        description=(
            "K1 Sprint 11 Wave 1 (wave:s11/k1-w1-rag-pii-redaction). "
            "Активирует RagPIIRedactionProcessor "
            "маскирует CC/SSN/email/phone в augment_result.documents[*].content. "
            "Capability: ai.rag.pii_redaction. default-OFF до staging-smoke."
        ),
    )

    guardrails_per_tenant: bool = Field(
        default=True,
        title="Per-tenant guardrails (Lakera + NeMo)",
        description=(
            "K1 Sprint 11 Wave 2 (wave:s11/k1-w2-guardrails-per-tenant). "
            "Подключает Lakera Guard / NeMo Colang клиенты "
            "с per-tenant thresholds (TenantSettings.guardrails). "
            "Capabilities: ai.guardrails.lakera:external, ai.guardrail.evaluate. "
            "Rebuff удалён (archived upstream) — research/agent-framework/REPORT.md F4.2. "
            "default-OFF до coordination с tenant-config."
        ),
    )

    distributed_rl_redis_cluster: bool = Field(
        default=True,
        title="Distributed rate-limiter поверх Redis Cluster",
        description=(
            "K2 Sprint 11 Wave 1 (wave:s11/k2-w1-distributed-rl-redis-cluster). "
            "DistributedRedisRateLimiter (Lua CL.THROTTLE "
            "token-bucket per-tenant) поверх RedisClusterAdapter. Активируется "
            "вместо in-memory RL. default-OFF до perf-smoke (10K req/s)."
        ),
    )

    multimodal_rag_full: bool = Field(
        default=True,
        title="Multimodal RAG full pipeline (BLIP2 + Whisper + cross-modal)",
        description=(
            "( "
            "). "
            "Подключает BLIP2 captioning + Whisper STT + cross-modal retrieval. "
            "Lazy-import тяжёлых deps (transformers, openai-whisper, librosa). "
            "default-OFF до staging-smoke (heavy model weights ~8GB)."
        ),
    )

    adaptive_rag_strategy: bool = Field(
        default=True,
        title="Adaptive RAG strategy selection (LLM classifier)",
        description=(
            "K4 Sprint 11 Wave 3 (wave:s11/k4-w3-adaptive-rag-strategy). "
            "Активирует strategy=adaptive в RagQueryProcessor: "
            "LLM-classifier выбирает dense|hybrid|hyde|multi_query по типу query. "
            "Overhead < 50ms (DoD #2). default-OFF до bench-validation."
        ),
    )

    langgraph_checkpoint_ui: bool = Field(
        default=False,
        title="LangGraph checkpoint UI (time-travel restore)",
        description=(
            "K4 Sprint 11 Wave 4 (wave:s11/k4-w4-langgraph-checkpoint-ui). "
            "P0 fix (2026-10-14): default=False — UI endpoint /admin/langgraph/checkpoints "
            "вернёт 404 (документированное поведение при выключенном feature). "
            "Checkpoint UI требует LangGraphPostgresSaverWrapper, который удалён "
            "(Proposal 3, commit 00cba5a71). Не меняй default=True без полного "
            "восстановления persistent checkpoint backend."
        ),
    )

    dspy_feedback_loop: bool = Field(
        default=True,
        title="DSPy feedback nightly training loop",
        description=(
            "K4 Sprint 11 Wave 5 (wave:s11/k4-w5-ai-feedback-dspy). "
            "Cron 0 3 * * * — собирает labeled feedback из "
            "AIFeedbackService → DSPy BootstrapFewShot → LangfusePromptStorage. "
            "Capability: ai.feedback.train. default-OFF до staging-tuning."
        ),
    )

    ai_model_registry_ui: bool = Field(
        default=True,
        title="AI Model Registry UI (HF Hub + MLflow composite)",
        description=(
            "K4 Sprint 11 Wave 6 (wave:s11/k4-w6-ai-model-registry-ui). "
            "Подключает HuggingFaceBackend параллельно MLflow "
            "через CompositeModelRegistry, + admin REST + Streamlit page 49. "
            "Capabilities: ai.model_registry.read/write. default-OFF."
        ),
    )

    ai_route_optimization: bool = Field(
        default=True,
        title="AI Route optimization (cost + latency aware planner)",
        description=(
            "K4 Sprint 11 Wave 7 (wave:s11/k4-w7-ai-route-optimization). "
            "Подключает AIRoutePlanner — выбирает model + "
            "provider + tier по cost/latency budget из request.meta и "
            "AIRoutePolicy (per-tenant). Capabilities: ai.route.plan, "
            "ai.route.telemetry. default-OFF до bench-validation."
        ),
    )

    embedding_ab_migration: bool = Field(
        default=True,
        title="Embedding A/B progressive migration",
        description=(
            "K4 Sprint 11 Wave 8 (wave:s11/k4-w8-embedding-ab-migration). "
            "Параллельная индексация двух коллекций "
            "(docs_bge_m3 + docs_bge_m3_v2), A/B retrieval split по hash(query), "
            "progressive switch через embedding_v2_traffic. default-OFF."
        ),
    )

    embedding_v2_traffic: int = Field(
        default=0,
        title="Процент трафика на v2 embedding (0.100)",
        description=(
            "Доля трафика, направляемая "
            "на новую embedding-коллекцию при включённом embedding_ab_migration. "
            "0..100, шаг прогрессивного переключения: 0 → 25 → 50 → 100."
        ),
    )

    # ------------------------------------------------------------------ #
    # Workflow Enhancement (18 feature-flags)               #
    # ------------------------------------------------------------------ #

    workflow_audit_extended: bool = Field(
        default=True,
        title="Расширенный workflow_audit event-set",
        description=(
            "K1 Sprint 12 Wave 1 (wave:s12/k1-w1-workflow-audit-log). "
            "Активирует расширенный event_type allowlist: "
            "workflow.start/signal/cancel/complete/fail/compensation_* + hitl.*. "
            "Колонки actor/duration_ms/parent_workflow_id. default-ON для prod."
        ),
    )

    workflow_mtls_enabled: bool = Field(
        default=True,
        title="Temporal mTLS через Vault PKI engine",
        description=(
            "K1 Sprint 12 Wave 2 (wave:s12/k1-w2-temporal-mtls-finale). "
            "Production-ready mTLS worker → server через "
            "Vault PKI; cert rotation TaskRegistry TTL 23h. default-OFF до "
            "staging-smoke."
        ),
    )

    workflow_sla_dashboard_enabled: bool = Field(
        default=True,
        title="Workflow SLA Grafana dashboard + 99% SLO",
        description=(
            "K2 Sprint 12 Wave 1 (wave:s12/k2-w1-workflow-sla-grafana). "
            "SLA compliance rate (last 24h) поверх "
            "workflow_audit ClickHouse; Prometheus counter "
            "workflow_sla_compliance_total. default-ON."
        ),
    )

    workflow_worker_autoscale_enabled: bool = Field(
        default=True,
        title="TemporalWorkerPool dynamic scaling по queue depth",
        description=(
            "K2 Sprint 12 Wave 2 (wave:s12/k2-w2-temporal-worker-autoscale). "
            "TemporalWorkerScaler min=2 max=20 + "
            "K8s HPA через PrometheusAdapter. default-OFF dev / ON prod."
        ),
    )

    workflow_visual_diff_enabled: bool = Field(
        default=True,
        title="Workflow Diff (side-by-side Graphviz) в page 31",
        description=(
            "K3 Sprint 12 Wave 1 (wave:s12/k3-w1-visual-workflow-diff). "
            "visualize.py:to_graphviz + structured "
            "step_diff + color-coded changes. default-ON."
        ),
    )

    workflow_cron_builder_enabled: bool = Field(
        default=True,
        title="Visual cron builder + croniter preview (page 13)",
        description=(
            "K3 Sprint 12 Wave 2 (wave:s12/k3-w2-cron-builder-ui). "
            "croniter dep + timezone-aware preview + "
            "dry-run; admin_cron REST. default-ON."
        ),
    )

    workflow_cost_estimation_enabled: bool = Field(
        default=True,
        title="Pre-run cost estimation (page 15)",
        description=(
            "K3 Sprint 12 Wave 3 (wave:s12/k3-w3-workflow-cost-estimation). "
            "WorkflowCostEstimator (p50/p95 из "
            "workflow_audit) + admin_workflow_cost REST. default-ON."
        ),
    )

    # Layer 3: workflow_reactive_triggers_enabled flag REMOVED
    # (после удаления ReactiveWorkflowDispatcher — flag больше
    # ничего не toggles, остался dead config). Если reactive workflows
    # действительно нужны, реализовать через текущие DSL declarations +
    # EventBus facade + composition lifecycle, не через standalone service.

    workflow_template_library_enabled: bool = Field(
        default=True,
        title="Workflow template library (10 templates)",
        description=(
            "K3 Sprint 12 Wave 5 (wave:s12/k3-w5-workflow-template-library). "
            "10 yaml в dsl/workflow/templates/ + "
            "WorkflowTemplateRegistry; admin_workflow_templates REST. default-ON."
        ),
    )

    workflow_template_semantic_search: bool = Field(
        default=True,
        title="BGE-M3 semantic search для template registry",
        description=(
            "K3 Sprint 12 Wave 5 (wave:s12/k3-w5-workflow-template-library). "
            "Включает BGE-M3 semantic search; "
            "auto-ON если sentence_transformers установлен, иначе fallback на "
            "rapidfuzz. default-OFF."
        ),
    )

    workflow_saga_viewer_enabled: bool = Field(
        default=True,
        title="Saga Compensation Viewer (pages 17/19)",
        description=(
            "K3 Sprint 12 Wave 6 (wave:s12/k3-w6-saga-compensation-viewer). "
            "SagaProcessor emit workflow.compensation_* "
            "events + timeline view в pages 17/19. default-ON."
        ),
    )

    workflow_cancel_dsl_enabled: bool = Field(
        default=True,
        title=".cancel_workflow() DSL step + audit event",
        description=(
            "K3 Sprint 12 Wave 7 (wave:s12/k3-w7-cancel-workflow-dsl). "
            ".cancel_workflow(workflow_id, reason) "
            "builder method + CancelWorkflowProcessor + manage.py workflow "
            "cancel. default-ON."
        ),
    )

    workflow_versioning_ui_enabled: bool = Field(
        default=True,
        title="UI для WorkflowVersionRegistry (page 18)",
        description=(
            "K3 Sprint 12 Wave 8 (wave:s12/k3-w8-workflow-versioning-ui). "
            "Page 18 + admin_workflow_versioning REST: "
            "pin/rollback/history/running-count. Depends on "
            "workflow_versioning_strict ON. default-ON."
        ),
    )

    ai_workflow_examples_enabled: bool = Field(
        default=True,
        title="3 production AI workflow examples",
        description=(
            "K4 Sprint 12 Wave 1 (wave:s12/k4-w1-ai-workflow-examples-lib). "
            "rag_augmented_saga + multi_agent_supervisor + "
            "code_interpreter_loop в extensions/credit_pipeline/workflows/. "
            "Depends on extensions_credit_workflow ON. default-OFF."
        ),
    )

    ai_workflow_cost_estimation_enabled: bool = Field(
        default=True,
        title="LLM cost estimation для AI workflow",
        description=(
            "K4 Sprint 12 Wave 2 (wave:s12/k4-w2-llm-workflow-cost-est). "
            "LLMModelPricing + _estimate_llm_cost + AI "
            "breakdown tab в page 15. Depends on workflow_cost_estimation_enabled. "
            "default-ON."
        ),
    )

    workflow_template_streamlit_enabled: bool = Field(
        default=True,
        title="Workflow templates Streamlit (page 33 extension)",
        description=(
            "K5 Sprint 12 Wave 1 (wave:s12/k5-w1-workflow-template-streamlit). "
            "Page 33 extension: route/workflow templates "
            "toggle + Mermaid render + visualize.py:to_mermaid. default-ON."
        ),
    )

    hitl_history_enabled: bool = Field(
        default=True,
        title="HITL history viewer (page 72 tab)",
        description=(
            "K5 Sprint 12 Wave 2 (wave:s12/k5-w2-hitl-history-viewer). "
            "HitlHistoryService + History tab в page 72 "
            "+ hitl/history endpoint + emit hitl.* events. Depends on "
            "hitl_panel_enabled. default-ON."
        ),
    )

    workflow_cron_dashboard_enabled: bool = Field(
        default=True,
        title="Cron schedule dashboard (page 14)",
        description=(
            "K5 Sprint 12 Wave 3 (wave:s12/k5-w3-cron-dashboard). "
            "Page 14 + CronDashboardService + run-now "
            "endpoint. Depends on workflow_cron_builder_enabled. default-ON."
        ),
    )


__all__ = ("AIRAGFlags",)
