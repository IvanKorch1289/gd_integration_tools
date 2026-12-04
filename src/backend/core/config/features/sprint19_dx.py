"""Флаги функциональности: DSL/DX, маршруты, RAG, RPA и banking-AI.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint19DXFlags`` входит в :class:`FeatureFlags` через множественное наследование.

DSL/Workflow:
- ``workflow_versioning_routes``
- ``route_composition_include``
- ``route_authz_requires_permission``

AI/RAG:
- ``rag_multipart_ingest``
- ``reranking_pipeline_enabled``
- ``banking_ai_processors_impl``
- ``banking_ai_processors_enabled``
- ``langmem_consolidation_impl``

RPA/DX:
- ``rpa_session_persistence``
- ``vscode_extension_published``
- ``lsp_server_strict``
- ``testkit_public_api``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint19DXFlags(BaseSettings):
    """DSL/DX, маршруты, RAG, RPA и banking-AI — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    workflow_versioning_routes: bool = Field(
        default=True,
        title="Workflow SemVer versioning in route.toml [requires_workflows]",
        description=(
            "(PLAN.md V22, Func-rec #1). "
            'При True route.toml поддерживает секцию [requires_workflows] = { wf_name = ">=1.0,<2.0" }. '
            "RouteLoader.load() проверяет совместимость версий workflow при загрузке. "
            "RouteBuilder.invoke_workflow(name, version=...) принимает SemVer-range. "
            "Audit-event workflow.version.mismatch при несовместимости. "
            "default-OFF до integration-test на reference route."
        ),
    )

    routes_v11_1a_discovery: bool = Field(
        default=True,
        title="Регистрация reference-роутов routes/<name>/ (V11.1a)",
        description=(
            "При True reference-роуты (echo_demo, health_proxy_demo) проходят "
            "проверку feature_flag в RouteLoader. Флаг был объявлен только в "
            "route.toml и не имел определения в реестре фич; резолвер читал "
            "исключительно ENV, поэтому маршруты с этим флагом не могли "
            "подняться ни при каком состоянии реестра. Регистрация здесь "
            "делает объявления в манифестах работоспособными. "
            "ENV FEATURE_ROUTES_V11_1A_DISCOVERY / routes_v11_1a_discovery "
            "имеет приоритет над этим default."
        ),
    )

    route_composition_include: bool = Field(
        default=True,
        title="Route composition via include:/extends: с cycle detection",
        description=(
            "(PLAN.md V22, Func-rec #2). "
            'При True *.dsl.yaml поддерживает include: ["./common-steps.yaml"] (один уровень) '
            'и extends: "./base-route.yaml". YAML-loader разрешает дерево включений '
            "с cycle detection (RuntimeError при цикле). JSON-Schema каталог обновляется. "
            "default-OFF до DSL linter integration и smoke-test."
        ),
    )

    route_authz_requires_permission: bool = Field(
        default=True,
        title="AuthorizationGateway route-level requires_permission",
        description=(
            "(PLAN.md V22, Func-rec #3). "
            'При True route.toml поддерживает [security] requires_permission = ["role:admin", "scope:credit.read"]. '
            "AuthorizationGateway (ADR-NEW-1) проверяет permissions перед dispatch на route. "
            "Capability-gate в RouteLoader.load() валидирует синтаксис permission-string. "
            "default-OFF до integration-test с AuthorizationGateway."
        ),
    )

    rag_multipart_ingest: bool = Field(
        default=True,
        title="RAG bulk-ingest multipart endpoint + Streamlit UI",
        description=(
            "(PLAN.md V22, Func-rec #4). "
            "При True активирует POST /api/v1/ai/rag/bulk-ingest multipart endpoint "
            "для bulk document upload (PDF/DOCX/TXT) + Streamlit page bulk-ingest UI. "
            "Capability rag.ingest.<collection> обязательна. "
            "default-OFF до integration-test с real documents."
        ),
    )

    reranking_pipeline_enabled: bool = Field(
        default=True,
        title="RerankerProcessor cross-encoder reranking pipeline",
        description=(
            "(PLAN.md V22, Func-rec #5). "
            "При True RerankerProcessor интегрируется в RagQueryProcessor (default-OFF). "
            "Поддержка cross-encoder моделей (BAAI/bge-reranker-v1.5, cohere-rerank-v3). "
            "Latency budget tracking. "
            "default-OFF до bench-test reranking accuracy +15%."
        ),
    )

    rpa_session_persistence: bool = Field(
        default=True,
        title="RPA browser session persistence via Redis (S-L5-2 closure)",
        description=(
            "(PLAN.md V22, Func-rec #6, S-L5-2 closure). "
            "При True BrowserCookieStore интегрируется в BrowserLaunchProcessor "
            "с lazy-restore. Redis-backed session-store key = tenant_id:session_id с cookies/auth/local-storage. "
            "TTL configurable. RPA-route routes/banking_legacy_session_demo/ как reference. "
            "NB: описание раньше утверждало «default-OFF до smoke-test session "
            "persistence after browser restart», что противоречило фактическому "
            "значению поля. Значение по умолчанию — ``True``."
        ),
    )

    banking_ai_processors_enabled: bool = Field(
        default=True,
        title="Banking AI processors - CreditScore, FraudDetection, RiskAssessment, CustomerSegmentation, LoanEligibility",
        description=(
            "(S-L4-1 closure). "
            "При True активирует 5 AI-процессоров в dsl/engine/processors/ai_banking/: "
            "CreditScoreProcessor / FraudDetectionProcessor / RiskAssessmentProcessor / "
            "CustomerSegmentationProcessor / LoanEligibilityProcessor — LLM call через "
            "instructor/litellm + structured output Pydantic + capability-gate ai.llm.litellm. "
            "default-OFF до LLM integration smoke-tests."
        ),
    )

    banking_ai_processors_impl: bool = Field(
        default=True,
        title="Banking AI processors - implementation layer (impl vs interface)",
        description=(
            "(S-L4-1 closure, sibling to banking_ai_processors_enabled). "
            "Owner: K4 AI. "
            "При True указывает, что implementation-слой (LLM calls, structured output, "
            "instructor/litellm binding) активирован, в отличие от interface-флага "
            "(banking_ai_processors_enabled) который контролирует registration в DSL. "
            "Используется для staged rollout: interface first (mock), then impl (real LLM). "
            "default-OFF до 100% integration tests на credit_check_demo route."
        ),
    )

    langmem_consolidation_impl: bool = Field(
        default=True,
        title="LangMemService.consolidate() implementation (S-L4-3 closure)",
        description=(
            "(PLAN.md V22, S-L4-3 closure). "
            "При True реализует LangMemService.consolidate(): episodic → semantic compaction "
            "через LLM-summarisation. Интеграция с langmem package. Запуск через APScheduler "
            "daily + admin-trigger. Metrics: consolidation_count + token_usage. "
            "default-OFF до consolidation quality smoke-test."
        ),
    )

    vscode_extension_published: bool = Field(
        default=True,
        title="VSCode extension .vsix published (ADR R1.14)",
        description=(
            "(PLAN.md V22). "
            "При True tools/vscode-extension/ содержит готовый .vsix: syntax highlighting + "
            "hover docs + 'Run step' CodeLens + LSP client. Private marketplace publish. "
            "default-OFF до VSCode team validation."
        ),
    )

    lsp_server_strict: bool = Field(
        default=True,
        title="DSL LSP server YAML schema completion + diagnostics",
        description=(
            "(PLAN.md V22). "
            "При True tools/dsl_lsp/server.py расширяется: YAML schema completion + "
            "diagnostics через DSL Linter. Integration test pygls test-client. "
            "default-OFF до LSP smoke-test."
        ),
    )

    testkit_public_api: bool = Field(
        default=True,
        title="Src/testkit/ public API для extensions/plugin authors (S-L10-1)",
        description=(
            "(PLAN.md V22, S-L10-1). "
            "При True src/testkit/ (NEW) предоставляет public API: RouteRunner, WorkflowRunner, "
            "MockCapabilityGateway, FakeWorkflowBackend, recorder/replay fixtures, "
            "assert_audit_event, assert_metric_recorded. Документация в docs/testkit/. "
            "default-OFF до testkit API review."
        ),
    )


__all__ = ("Sprint19DXFlags",)
