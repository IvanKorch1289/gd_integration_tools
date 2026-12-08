"""Флаги функциональности: AI safety, AI gateway/policy, prompts и agent DSL.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprints2427Flags`` входит в :class:`FeatureFlags` через множественное наследование.

AI Safety Hardening:
- ``presidio_pii_enabled`` (ADR-NEW-16)
- ``nemo_guardrails_enabled`` (ADR-NEW-17)
- ``langgraph_checkpointer_enabled`` (ADR-NEW-18)

AI Gateway + Policy DSL:
- ``ai_gateway_enforce`` (ADR-NEW-19)
- ``ai_policy_enforce`` (ADR-NEW-20)
- ``ai_pii_tokenizer_enabled`` (ADR-NEW-21)

Prompts Pipeline + Skills Registry:
- ``ai_prompt_sweep_strict``
- ``ai_prompt_eval_blocking``
- ``ai_skill_toml_enabled`` (ADR-NEW-22)

Agent DSL + MCP Gateway + Audit Unified:
- ``ai_agent_dsl_enabled``
- ``mcp_gateway_namespaces_enabled`` (ADR-NEW-23)
- ``ai_audit_unified_enabled`` (ADR-NEW-24)
- ``workflow_invoke_agent_enabled`` (R-V15-9)
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprints2427Flags(BaseSettings):
    """AI safety, AI gateway/policy, prompts и agent DSL — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── AI Safety Hardening (ADR-NEW-16/17/18) ─────────────
    presidio_pii_enabled: bool = Field(
        default=True,
        title="Presidio + ru NER PII layer (ADR-NEW-16)",
        description=(
            "(gap-2026-05-22, ADR-NEW-16). "
            "Активирует services/ai/pii/presidio_analyzer.py — Presidio AnalyzerEngine "
            "+ AnonymizerEngine + spaCy ru_core_news_lg + 4 custom recognizers (INN, "
            "СНИЛС, паспорт РФ, номер кредитного дела). При True get_ai_sanitizer_provider() "
            "возвращает PresidioSanitizerAdapter; при False — legacy AIDataSanitizer "
            "(regex-based). default-OFF до `make pii-audit` precision/recall >= 0.9 "
            "на ru hybrid gold-set (1000 docs) + production-config rollout."
        ),
    )

    nemo_guardrails_enabled: bool = Field(
        default=True,
        title="NeMo Guardrails + Llama Guard 3 defense-in-depth (ADR-NEW-17)",
        description=(
            "(gap-2026-05-22, ADR-NEW-17). "
            "Активирует self-hosted defense-in-depth pipeline: NeMo Guardrails (Colang "
            "input rails, jailbreak detection, banking topic filter) + Llama Guard 3 "
            "output classifier (vLLM/TGI). Per-tenant policy через tenant_config.py. "
            "При False — только Lakera SaaS-вызовы по существующим capabilities "
            "(Rebuff удалён: upstream архивирован). "
            "default-OFF до 100/100 jailbreak gold-set (block rate >= 95%) + p95 <= 80ms."
        ),
    )

    langgraph_checkpointer_enabled: bool = Field(
        default=True,
        title="LangGraph PostgresCheckpointer + Mem0 unified memory (ADR-NEW-18)",
        description=(
            "(gap-2026-05-22, ADR-NEW-18). "
            "Активирует langgraph-checkpoint-postgres для durable graph-state "
            "MultiAgentSupervisor + Mem0 OSS на pgvector как unified long-term memory "
            "(поверх legacy LangMemService). При False — graph state in-memory, "
            "LangMemService default-OFF. default-OFF до chaos-test resume-after-crash "
            "4/4 + LangMem consolidate() рефакторинга через Mem0."
        ),
    )

    # ─── AI Gateway + Policy DSL (ADR-NEW-19/20/21) ────────
    ai_gateway_enforce: bool = Field(
        default=True,
        title="AIGateway единая точка входа в AI (ADR-NEW-19)",
        description=(
            "(ADR-NEW-19). "
            "При True все LLM-вызовы проходят через AIGateway.invoke() pipeline "
            "(policy_resolve → sanitize → guards → render → invoke_llm → "
            "output_guards → output_sanitize → audit → cost). При False "
            "AIGateway.invoke() и production-wiring бросают "
            "AIGatewayEnforcementRequiredError; гибридный адаптер уходит в "
            "dev-fallback (с warning); DSL-шаг .llm_call идёт legacy-путём "
            "напрямую в AI-агент сервис — без policy/sanitize/cost pipeline. "
            "default-ON: основные callsites обёрнуты."
        ),
    )

    ai_policy_enforce: bool = Field(
        default=True,
        title="AIPolicySpec + PolicyResolver обязательная резолюция (ADR-NEW-20)",
        description=(
            "(ADR-NEW-20). "
            "При True AIGateway.invoke() требует resolved AIPolicySpec из "
            "ai_policies/*.policy.yaml (PolicyResolver lookup workflow_id + tenant_id). "
            "Без подходящей политики (`required=true`) — поднимает PolicyNotResolvedError. "
            "При False — fallback `AIPolicySpec(name='default', required=False)`. "
            "default-OFF до миграции 100% workflow → policy + JSON-Schema валидация."
        ),
    )

    ai_pii_tokenizer_enabled: bool = Field(
        default=True,
        title="PIITokenizer reversible mask/unmask round-trip (ADR-NEW-21)",
        description=(
            "(ADR-NEW-21). "
            "Активирует core/security/pii_tokenizer.py — reversible маскировка "
            "PII через Presidio + UUIDv7-токены + AES-GCM шифрованный "
            "TokenRegistry в Redis (TTL = policy.ttl_s). Обязателен для банковских "
            "use-case'ов (LLM генерирует ответ клиенту по договору → unmask перед "
            "отправкой). При False — DSL pii_mask/pii_unmask отключены, доступен "
            "только legacy PIIMasker (irreversible). default-OFF до roundtrip-теста "
            "500/500 exact-match + AES-GCM encryption verified at-rest."
        ),
    )

    # ─── Prompts Pipeline + Skills Registry (ADR-NEW-22) ──────
    ai_prompt_sweep_strict: bool = Field(
        default=True,
        title="AST-checker блокирует hardcoded `system_prompt=`",
        description=(
            "При True `tools/checks/check_hardcoded_prompts.py` валит CI при наличии "
            'литералов `system_prompt=`, `system_message=`, `system="..."` длиннее '
            "50 символов в src/backend/ (вне allowlist). При False — warn-only. "
            "default-OFF; включается после первого месяца наблюдения."
        ),
    )

    ai_prompt_eval_blocking: bool = Field(
        default=True,
        title="RAGAS CI-gate blocking mode (faithfulness/answer_relevancy)",
        description=(
            "При True `make ai-prompt-eval` валит PR при `faithfulness < 0.8` "
            "или `answer_relevancy < 0.75` на 500 gold-set. При False — warn-only "
            "(nightly cron). default-OFF; включается после первого месяца наблюдения."
        ),
    )

    ai_skill_toml_enabled: bool = Field(
        default=True,
        title="Skills Registry TOML frontmatter (ADR-NEW-22)",
        description=(
            "(ADR-NEW-22). "
            "При True `core/skills/registry.py` загружает skill definitions из "
            "TOML-файлов с frontmatter (name/description/policy/runtime) вместо "
            "legacy Python-маркеров. CI check `tools/checks/check_skill_format.py` "
            "валит при невалидном TOML. При False — fallback на Python discovery. "
            "default-OFF до 100% skill migration + PoC credit_check_demo через TOML."
        ),
    )

    # ─── Agent DSL + MCP Gateway + Audit Unified ──────────────
    ai_agent_dsl_enabled: bool = Field(
        default=True,
        title="Agent DSL processors (agent_run/branch/loop/parallel)",
        description=(
            "При True регистрирует 9 новых DSL processors: agent_run, agent_branch, "
            "agent_loop, agent_parallel, guardrails_apply, pii_mask, pii_unmask, "
            "skill_invoke, memory_recall/store. Все через AIGateway. Builder fluent "
            ".agent_run()/.ai_invoke()/.guardrails_apply()/.pii_mask()/.ai_memory_*(). "
            "default-OFF до ≥90% coverage unit-тестами + PoC route credit_check_demo."
        ),
    )

    mcp_gateway_namespaces_enabled: bool = Field(
        default=True,
        title="MCP Gateway domain namespaces + trusted external (ADR-NEW-23)",
        description=(
            "(ADR-NEW-23). "
            "При True split монолита mcp_server.py на 3 namespace (credit/analytics/"
            "system) через MCPGateway aggregator (backward-compat). MCPClientRegistry "
            "для trusted external — все запросы через OutboundHttpClient + WAF "
            "capability net.outbound.<host>:external. FastMCP 3.2.4+ JWTAuthProvider "
            "через SSO. default-OFF до integration-теста `mcp.tools.count() == "
            "pre_split_count` + 1 external MCP smoke."
        ),
    )

    ai_audit_unified_enabled: bool = Field(
        default=True,
        title="AI Audit Unified Schema `ai.invocation.*` (ADR-NEW-24)",
        description=(
            "(ADR-NEW-24). "
            "При True 9 типов событий ai.invocation.{requested|policy_resolved|"
            "sanitized|guarded|completed|denied|failed|pii.mask|pii.unmask} эмитятся "
            "через единый AuditService. LangfuseOTelAuditSink экспортирует в "
            "Langfuse v3 OTel. Legacy audit_clickhouse.py deleted (миграция "
            "dual-write). PII в audit-payload маскируется через mask_irreversible. "
            "default-OFF до ClickHouse query coverage 100% AIGateway путей."
        ),
    )

    workflow_invoke_agent_enabled: bool = Field(
        default=True,
        title="WorkflowBuilder.invoke_agent() — LangGraph через Temporal activity",
        description=(
            "(R-V15-9 «AI-функции через Workflow DSL»). "
            "При True WorkflowBuilder.invoke_agent(agent_name, durable=True) "
            "оборачивает LangGraph multi-agent supervisor в Temporal activity "
            "с LangGraph Checkpointer integration. При False — invoke_agent "
            "поднимает FeatureDisabledError. default-OFF до chaos-теста "
            "kill-worker-mid-conversation → resume successful ≥ 2 turn."
        ),
    )


__all__ = ("Sprints2427Flags",)
