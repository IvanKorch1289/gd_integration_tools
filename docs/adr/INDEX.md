# ADR Index

> Автоматически сгенерирован из ``docs/adr/*.md``.
> Последнее обновление: see git log.

| ADR | Title | Status |
|-----|-------|--------|
| [ADR-0050](0050-net-waf-strict-single-entry.md) | WAF strict + Single Entry для исходящего HTTP | Accepted |
| [ADR-0051](0051-cache-decorators-facade.md) | Cache-декораторы как фасад поверх CachingDecorator | Accepted |
| [ADR-0052](0052-policy-decorator-order.md) | Каноничный порядок композиции в `@policy` | Accepted |
| [ADR-0053](0053-waf-phase2-migration.md) | WAF Phase-2: flip `outbound_via_facade=True` по умолчанию | Accepted |
| [ADR-0054](0054-sso-federation.md) | SSO Federation (SAML 2.0 + per-tenant IdP) | Accepted |
| [ADR-0055](0055-chaos-engineering.md) | Chaos Engineering + Performance Gate | Accepted |
| [ADR-0056](0056-routes-v11.md) | Routes V11.1a (DSL-routes как лёгкие плагины) | Accepted |
| [ADR-0057](0057-asgi-pure-chain.md) | Pure ASGI Middleware Chain | Accepted |
| [ADR-0058](0058-jsonschema-export.md) | JSON-Schema Export для DSL Processors | Accepted |
| [ADR-0059](0059-granian-rsgi-production.md) | Granian RSGI production tuning | Accepted |
| [ADR-0060](0060-blue-green-deploy.md) | Blue/Green deployment topology | Accepted |
| [ADR-0061](0061-waf-allowlist-tightening.md) | WAF allowlist tightening для Sprint 9 | Accepted |
| [ADR-0062](0062-middleware-layers-distinction.md) | Distinction между ASGI и Action-dispatch middleware | Accepted |
| [ADR-0063](0063-presidio-ru-ner-pii.md) | Presidio + ru NER как обязательный AI Safety layer (PII) | **Accepted** |
| [ADR-0064](0064-nemo-guardrails-llama-guard.md) | NeMo Guardrails + Llama Guard 3 defense-in-depth | **Accepted** |
| [ADR-0065](0065-langgraph-checkpointer-mem0.md) | LangGraph PostgresCheckpointer + Mem0 как единый long-term memory layer | **Accepted** |
| [ADR-0066](0066-ai-gateway-facade.md) | AIGateway — единая точка входа в AI | **Accepted** |
| [ADR-0067](0067-ai-policy-spec-dsl.md) | AIPolicySpec — декларативная политика AI per-workflow | **Draft** |
| [ADR-0068](0068-pii-tokenizer-reversible.md) | PIITokenizer — reversible PII tokenization layer | **Accepted** |
| [ADR-0069](0069-skill-registry-v11-2-toml.md) | SkillRegistry V11.2 — TOML-манифест для AI-tools | **Draft** |
| [ADR-0070](0070-mcp-gateway-namespaces.md) | MCP Gateway — domain namespaces + trusted external registry | **Draft** |
| [ADR-0071](0071-ai-audit-unified-schema.md) | AI Audit Unified Schema — `ai.invocation.*` события | **Draft** |
| [ADR-0072](0072-pii-production-enforcement.md) | PII production enforcement (Presidio + Langfuse + RAG ingest + MCP authz + Policy gate) | **Accepted** |
| [ADR-0073](0073-ragas-evaluation-gate.md) | RAGAS evaluation gate | **Accepted** |
| [ADR-0074](0074-rag-hybrid-retrieval-and-eval-gate.md) | RAG hybrid retrieval, embedding provenance, source attribution & eval gate | **Accepted** |
| [ADR-0075](0075-unified-agent-memory-gateway.md) | UnifiedAgentMemoryGateway (Protocol + dispatch) | **Accepted** |
| [ADR-0078](0078-plugin-toml-capability-syntax.md) | plugin.toml Capability Syntax: Array Format (`[[capabilities]]`) | Unknown |
| [ADR-0079](0079-slo-format-route-toml-slo.md) | SLO Format: Inline `route.toml::slo` (not separate sloth YAML) | Unknown |
| [ADR-0080](0080-single-entry-policy-naming.md) | Single Entry Policy Naming Convention | Unknown |
| [ADR-0081](0081-eventbus-production-backend-faststream-redis.md) | Event Bus Production Backend: FastStream + Redis | Unknown |
| [ADR-0082](0082-markitdown-network-isolation.md) | Network isolation для markitdown через monkey-patch urllib.request | Accepted |
| [ADR-0083](0083-versioning-dsl-continuum-wrapper.md) | Row-Level Versioning: thin DSL wrapper над `sqlalchemy-continuum` | Unknown |
| [ADR-0084](0084-library-adoption-migration-plan.md) | Library Adoption Migration Plan (structlog, typer, rich, aiocache) | Unknown |
| [ADR-0085](0085-user-auth-ldap-integration.md) | User Auth: LDAP as Primary, Password Deprecated | Unknown |
| [ADR-0086](0086-aiocache-migration-plan.md) | aiocache Migration Plan (S60+) | Unknown |
| [ADR-0087](0087-claimcheck-dedup.md) | ClaimCheckProcessor Dedup (S63 W2.1) | Unknown |
| [ADR-0088](0088-eip-10of10-coverage.md) | EIP 10/10 Coverage: TransactionalClient + ProcessManager (S63 W3.0) | Unknown |
| [ADR-0108](0108-di-dsl-for-routes.md) | DI DSL для RouteBuilder / call_function / process_fn | Accepted |
| [ADR-0109](0109-feature-flag-dependency-check-fix.md) | Feature Flag Dependency Check: package-aware + Sprint 41 audit | Accepted |
| [ADR-0110](0110-waf-coverage-100pct-formalize.md) | WAF Coverage 100% (formalize Sprint 41 #4 met) | Accepted |
| [ADR-0111](0111-chaos-multitenant-formalize.md) | Chaos Tests + Multi-Tenant Isolation status (Sprint 41 #1, #6) | Accepted |
| [ADR-0112](0112-security-audit-status.md) | Security Audit status (Sprint 41 #3) | Accepted |
| [ADR-0113](0113-perf-bg-dr-formalize.md) | Perf + Blue/Green + Disaster Recovery status (S41 #2, #7, #10) | Accepted |
| [ADR-0114](0114-dsl-lsp-server-formalize.md) | DSL LSP server status + Makefile integration (Sprint 42 #1) | Accepted |
| [ADR-0115](0115-sprint-42-dx-closure.md) | Sprint 42 closure: Developer Experience Polish (5/5 DoD) | Accepted |
| [ADR-0116](0116-sprint-43-closure.md) | Sprint 43 closure: Streamlit Filters + Vite Cleanup (2/5 DoD) | Accepted |
| [ADR-0117](0117-sprint-44-closure.md) | Sprint 44 closure: Backend Wiring + Admin Build Fix (4/5 DoD) | Accepted |
| [ADR-0118](0118-sprint-45-closure.md) | Sprint 45 closure: TD-006 + TD-018 + filter migration + docstrings (5/5 DoD) | Accepted |
| [ADR-0119](0119-sprint-46-closure.md) | Sprint 46 closure: TraceStorage abstraction + docstring tool + toxiproxy runbook (5/5 DoD) | Accepted |
| [ADR-0120](0120-sprint-47-closure.md) | Sprint 47 closure: ExecutionTracer storage wiring (1/5 substantive) | Accepted |
| [ADR-0121](0121-sprint-48-partial-closure.md) | Sprint 48 partial closure: TD-015 ruff F401 + mypy clean + stub regen verified | Accepted |
| [ADR-0122](0122-sprint-48-closure.md) | Sprint 48 closure: audit + re-scope + 5/5 waves (W1-W4 substantive, W5 closure) | Accepted |
| [ADR-0123](0123-sprint-49-closure.md) | Sprint 49 closure: TD-009 + actions.py decomp + trunk hygiene (4 commits, 5/5 substantive) | Accepted |
| [ADR-0124](0124-sprint-50-closure.md) | Sprint 50 closure: TD backlog + transport.py B3-B5 + ai_banking/rpa god-file decomp (5 commits, 5/5 substantive) | Accepted |
| [ADR-0125](0125-sprint-51-closure.md) | Sprint 51 closure: ai_rpa.py (2-wave) + agent_dsl.py + TD-003 (5 working + 1 fixup commits, 5/5 substantive) | Accepted |
| [ADR-0126](0126-sprint-52-closure.md) | Sprint 52 closure: ai_rpa.py W3 + validator.py + loader_v11.py god-file decomp + TD-010 closure (5+1 commits, 5/5 substantive) | Accepted |
| [ADR-0127](0127-sprint-53-closure.md) | Sprint 53 closure: format_convert + streaming + setup god-file decomp + TD-002 closure (5 commits, 5/5 substantive) | Accepted |
| [ADR-0128](0128-sprint-54-closure.md) | Sprint 54 closure: 4 god-file decomps (mcp_server, ai_agent, invoker, capability_gate) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0129](0129-sprint-55-closure.md) | Sprint 55 closure: 4 god-file decomp (cert_store, control_flow, pg_runner_internals, data_quality) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0130](0130-sprint-56-closure.md) | Sprint 56 closure: 4 god-file decomp (spec, gateway_pipeline_mixin, s3_pool, admin_workflows) (5+1 commits, 5/5 substantive) | Accepted |
| [ADR-0131](0131-sprint-57-closure.md) | Sprint 57 closure: 4 god-file decomp (base RouteBuilder, sources_mixin, collection EIP, sink_publish) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0132](0132-sprint-58-closure.md) | Sprint 58 closure: 4 god-file decomp (crud, saga_lra_processor, format_converters, workflow_builder) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0133](0133-sprint-59-closure.md) | Sprint 59 closure: 4 god-file decomp (banking_processors, lifecycle [sibling W82], redis, 31_DSL_Visual_Editor) (3+1 commits, 5/5 substantive) | Accepted |
| [ADR-0134](0134-sprint-60-closure.md) | Sprint 60 closure: 4 god-file decomp (jupyter, cdc, setup_infra, authorization_gateway) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0135](0135-sprint-61-closure.md) | Sprint 61 closure: 4 god-file decomp (base_service, enrichment, executor, http) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0136](0136-sprint-62-closure.md) | Sprint 62 closure: 4 god-file decomp (admin_plugins, vocabulary, integration_core, yaml_loader) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0137](0137-sprint-63-closure.md) | Sprint 63 closure: 4 god-file decomp (loading, routing, marshal, external_database) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0138](0138-sprint-64-closure.md) | Sprint 64 closure: 4 god-file decomp (graphql, repositories, database, rag_service) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0139](0139-sprint-65-closure.md) | Sprint 65 closure: 4 god-file decomp (components, rpa_operations, grpc_server, idp_pipeline) + 2 W3 sibling WIP fixups (4+1+2 commits, 7/7 substantive) | Accepted |
| [ADR-0140](0140-sprint-66-closure.md) | Sprint 66 closure: 3 god-file decomp (event_store, setup, lifecycle) + 1 sibling WIP fixup (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0141](0141-sprint-67-closure.md) | Sprint 67 closure: 4 god-file decomp (backpressure, ai_enforcer, semantic_cache, ad_directory_client) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0142](0142-sprint-68-closure.md) | Sprint 68 closure: 4 god-file decomp (macros, clickhouse_audit, invoker, ai_providers) (4+1 commits, 5/5 substantive) | Accepted |
| [ADR-0143](0143-sprint-83-w3-closure.md) | Sprint 83 W3: Vault DSL wrapper + PIL leak fix | Accepted |
| [ADR-0144](0144-multi-instance-safety.md) | Multi-instance safety: outbox claim_pending + scheduler leader election + RedisDedupeStore (4 commits, 3/5 substantive) | Accepted |
| [ADR-0145](0145-sprint-65-p0-cleanup-closure.md) | Sprint 65 closure: P0 cleanup (lazy imports, dead enforcement, dsl/workflows LAYERS) (3 commits, 3/3 substantive) | Accepted |
| [ADR-0146](0146-sprint-66-quick-wins-closure.md) | Sprint 66 closure: fact-checked quick wins (4 commits, 4/4 substantive) | Accepted |
| [ADR-0147](0147-sprint-67-torch-namespace-jwt-fix-closure.md) | Sprint 67 closure: torch CVE, namespace markers, JWT consolidation, pre-existing fix (4 commits, 4/4 substantive) | Accepted |
| [ADR-0148](0148-sprint-68-swarm-closure.md) | Sprint 68 closure: 3 parallel teams (swarm), 4 violations closed, 2 ADR docs (3 commits, 3/3 substantive) | Accepted |
| [ADR-0149](0149-core-violations-audit.md) | TD-S65-W2 audit: 34 core→other violations classified + 1 sample refactor (RetryPolicy) | Accepted |
| [ADR-0150](0150-dsl-violations-audit.md) | TD-S65-W4 audit: 124 dsl/workflows violations classified + 1 sample refactor (audit JSON codec) | Accepted |
| [ADR-0151](0151-sprint-69-swarm-2nd-closure.md) | Sprint 69 closure: 2nd SWARM (3 teams) — 1 violation closed + 2 style cleanups (3 commits, 3/3 substantive, scope discipline) | Accepted |
| [ADR-0152](0152-sprint-70-swarm-3rd-closure.md) | Sprint 70 closure: 3rd SWARM (3 teams) — 3 style cleanups (3 commits, 3/3 substantive, 2/3 subagent clean) | Accepted |
| [ADR-0153](0153-sprint-71-pre-existing-bugs-and-multi-instance-safety-closure.md) | Sprint 71 closure: 4 pre-existing import bugs + 3 file+dir merges + 2 P1 multi-instance safety fixes (4 commits, 7+3 NEW tests) | Accepted |
| [ADR-0154](0154-sprint-72-outbox-per-row-claim-closure.md) | Sprint 72 closure: TD-S64-W1 per-row outbox claim (3 files, 5+1 NEW tests, per-row lease + sweeper) | Accepted |
| [ADR-0155](0155-sprint-73-p0-a-except-bug-batch-fix-closure.md) | Sprint 73 closure: P0-A batch fix (106 files, 136 except-A-B fixes, 2 NEW regression tests, pre-push CI gate) (5 commits) | Accepted |
| [ADR-0156](0156-sprint-74-jupyter-execution-ecosystem-closure.md) | Sprint 74 closure: Jupiter Hub + Notebook Execution ecosystem (Papermill + Factory + WebSocket heartbeat, 13 NEW tests) (5 commits) | Accepted |
| [ADR-0157](0157-sprint-75-jupyter-execution-final-closure.md) | Sprint 75 closure: направление #1 final closure (e2b ExecutionBackend + KernelSpecDiscovery, 15 NEW tests) (5 commits) | Accepted |
| [ADR-0158](0158-sprint-76-tools-whitelist-closure.md) | Sprint 76 closure: P0-B tools whitelist в AIPolicySpec (ToolsSpec + enforcement + 21 NEW tests) (5 commits) | Accepted |
| [ADR-0159](0159-sprint-77-ai-policy-dsl-closure.md) | Sprint 77 closure: P0-C AI Policy Spec DSL (hot-reload + JSON-Schema + specificity, 20 NEW tests) (5 commits) | Accepted |
| [ADR-0160](0160-sprint-78-streamlit-cors-xsrf-closure.md) | Sprint 78 closure: P0-D CORS/XSRF в Streamlit (config security + nginx + validator + 17 NEW tests) (5 commits) | Accepted |
| [ADR-0161](0161-sprint-79-capability-gate-tools-integration-closure.md) | Sprint 79 closure: CapabilityGate ↔ AIPolicySpec.tools two-layer integration (FINAL_REPORT_V2 направление #4 closure, 16 NEW tests) (6 commits) | Accepted |
| [ADR-0162](0162-sprint-80-litellm-pool-registration-closure.md) | Sprint 80 closure: P1 #6 LiteLLM Gateway pool registration (PoolHealthMonitor integration, 8 NEW tests) (6 commits) | Accepted |
| [ADR-0163](0163-sprint-81-circuit-breaker-middleware-closure.md) | Sprint 81 closure: P1 #8 CircuitBreakerMiddleware restoration (per-route state, sliding window, 13 NEW tests) (4 commits) | Accepted |
| [ADR-0248](0248-s43-deep-audit-quick-wins.md) | Sprint 43: Deep-Audit Quick Wins (Layer linter P0 + P7 logger + schemas shims) | Unknown |
| [ADR-0249](0249a-s44-audit-followup-facades.md) | Sprint 44: Audit Follow-up — Facades + Migrations | Unknown |
| [ADR-0250](0250-s45-audit-backlog-closure.md) | Sprint 45: Audit Backlog QW10 + S1 Closure | Unknown |
| [ADR-0251](0251-s13-circuit-breaker-shared-state.md) | S13: Circuit Breaker Middleware → Shared State | Unknown |
| [ADR-0306](0306-w0-py2-except-syntax-migration.md) | W0 P0-BLOCKER: миграция `except A, B:` → `except (A, B):` | **Accepted** |
| [ADR-0307](0307-w3-p0-4-shim-inventory-classification.md) | W3 P0-4: shim inventory + classification (MINIMAX Phase 1) | **Accepted** |
| [ADR-0308](0308-w2-prereq-saga-lra-deadline-reapply.md) | W2 prerequisite: SagaLRA deadline integration re-apply (current branch) | **Accepted** |
| [ADR-0309](0309-w3-p0-4-phase2a-reliability-rename.md) | W3 P0-4 Phase 2A: rename `_legacy.py` → `common.py` (reliability) | **Accepted** |
| [ADR-0310](0310-w3-p0-5-pyi-drift-regeneration.md) | W3 P0-5: RouteBuilder/WorkflowBuilder `.pyi` drift fix + CI enforcement | **Accepted** |
| [ADR-0311](0311-w4-p1-6-aiocache-evaluation-hybrid.md) | W4 P1-6: aiocache evaluation + HYBRID decision (sync=cachetools, simple async=aiocache opt-in, advanced=custom) | **Accepted** |
| [ADR-0312](0312-w5-p1-7-structlog-default-circular-fix.md) | W5 P1-7: structlog как default backend (factory auto-detect + circular import fix) | **Accepted** |
| [ADR-0313](0313-w2-p0-3-batch-processor-migration-pilot.md) | W2 P0-3 Phase 1A: BatchProcessor migration pilot (single-file processor consolidation) | **Accepted** |
| [ADR-0314](0314-w2-p0-3-phase1b-remaining-processors.md) | W2 P0-3 Phase 1B: 5 single-file processors migration (strangler_fig, data_lineage, plan_execute, reflection_loop, router_specialist) | **Accepted** |
| [ADR-0315](0315-w2-p0-3-phase1c-event-store-idp-pipeline-subpackages.md) | W2 P0-3 Phase 1C: event_store + idp_pipeline_processor subpackages migration | **Accepted** |
| [ADR-0316](0316-w2-p0-3-phase2-saga-lra-decision.md) | W2 P0-3 Phase 2: SagaLRA — Variant A (migrate legacy mixin-based subpackage) + ADR | Unknown |
| [ADR-0317](0317-w7-p1-9-di-evaluation-dishka-vs-custom.md) | W7 P1-9: DI evaluation — dishka vs самописный module_registry | **Accepted** |
| [ADR-0318](0318-w6-p1-8-pilot-argparse-to-typer.md) | W6 P1-8: argparse → typer CLI migration pilot (tools/import_wsdl.py) | **Accepted** |
| [ADR-0319](0319-w6-p1-8-phase2-import-postman-typer.md) | W6 P1-8 Phase 2: argparse → typer migration (`tools/import_postman.py`) | **Accepted** |
| [ADR-0320](0320-w9-p2-13-routebuilder-protocols-god-module-split.md) | W9 P2-13: `dsl/builders/base/_protocols.py` → package split (god-module decomposition) | **Accepted** |
| [ADR-0321](0321-w9-p2-13-phase2-cache-providers-decomposition.md) | W9 P2-13 Phase 2: `core/di/providers/cache.py` god-module → domain split + duplicate audit | **Accepted** |
| [ADR-0322](0322-w6-p1-8-phase3-check-env-example-typer.md) | W6 P1-8 Phase 3: `tools/check_env_example.py` argparse → typer | **Accepted** |
| [ADR-0323](0323-w6-p1-8-phase4-check-dsn-drivers-typer.md) | W6 P1-8 Phase 4: `tools/check_dsn_drivers.py` argparse → typer | **Accepted** |
| [ADR-0324](0324-w6-p1-8-phase5-s86-workflow-sandbox-guard-typer.md) | W6 P1-8 Phase 5: `tools/s86_workflow_sandbox_guard.py` argparse → typer | **Accepted** |
| [ADR-0325](0325-w6-p1-8-phase6-migrate-to-structlog-typer.md) | W6 P1-8 Phase 6: `tools/migrate_to_structlog.py` argparse → typer | **Accepted** |
| [ADR-0326](0326-w6-p1-8-phase7-generate-adr-index-typer.md) | W6 P1-8 Phase 7: `tools/generate_adr_index.py` argparse → typer | **Accepted** |
| [ADR-0327](0327-w6-p1-8-phase8-check-docstrings-typer.md) | W6 P1-8 Phase 8: `tools/check_docstrings.py` argparse → typer | **Accepted** |
| [ADR-0328](0328-w9-p2-13-phase3-privacy-delete-data-subject-split.md) | W9 P2-13 Phase 3: `core/privacy/delete_data_subject.py` → package split (god-module decomposition) | **Accepted** |
| [ADR-0329](0329-w9-p2-13-phase4-services-ops-health-split.md) | W9 P2-13 Phase 4: `services/ops/health.py` (609 LOC) → package split | **Accepted** |
| [ADR-0330](0330-w9-p2-13-phase5-services-ai-agent-sandbox-split.md) | W9 P2-13 Phase 5: `services/ai/agent_sandbox.py` (601 LOC) → package split | **Accepted** |
| [ADR-0331](0331-w9-p2-13-phase7-core-di-workflow-providers-split.md) | W9 P2-13 Phase 7: `core/di/providers/workflow.py` (602 LOC) → package split | **Accepted** |
| [ADR-0333](0333-w6-p1-8-phase10-scaffold-typer.md) | W6 P1-8 Phase 10: `tools/scaffold.py` argparse → typer (subcommands) + structlog Py2 syntax fix | **Accepted** |
| [ADR-0334](0334-factcheck-master-state-vs-claim.md) | Фактчек заявления о массовой синтаксической регрессии в master | Unknown |
| [ADR-0335](0335-w11-p0-2-config-unsafe-defaults-gate.md) | Configuration matrix gate: unsafe secret defaults detector | Unknown |
| [ADR-0336](0336-w11-p0-3-env-example-matrix-gate.md) | W11 P0-3: Configuration matrix — required secrets & unknown vars | Unknown |
| [ADR-0337](0337-w11-p0-4-canonical-error-contract.md) | Canonical error contract (DomainProblem) | Unknown |
| [ADR-0338](0338-w11-p1-1-outbox-crash-matrix.md) | Outbox state-machine crash matrix (model-based tests) | Unknown |
| [ADR-0339](0339-w11-p1-2-dlq-replay-governance.md) | DLQ replay governance (7-step flow + capability + rate limit + audit) | Unknown |
| [ADR-0340](0340-w11-p2-1-audit-hash-chain.md) | Audit log integrity (hash chain ledger) | Unknown |
| [ADR-0341](0341-w2-p1-2-legacy-processors-inventory.md) | Legacy DSL processors inventory tool | Unknown |
| [ADR-0342](0342-ai-policy-spec-s76-tool-policy-migration.md) | AIPolicySpec S76 tool_policy → tools migration | Unknown |
| [ADR-0343](0343-pluginmanifest-schema-evolution-core-admin-dadata-skb.md) | PluginManifest schema migration: core_admin / dadata / skb | Unknown |
| [ADR-0344](0344-sagalra-convergence-plan.md) | SagaLRA convergence plan (per v4 §9) | Unknown |
| [ADR-0345](0345-p0-object-ownership-policy-options.md) | Object-Level Authorization: ownership policy (P0 audit response) | Unknown |
| [ADR-0348](0348-services-to-dsl-dependency.md) | Разрешение зависимости `services → dsl` | Draft |
| [ADR-0349](0349-dsl-response-binding-to.md) | Response-binding (`to:`) в DSL-роутах | Draft |
| [ADR-0350](0350-remove-dead-code-rate-limiter-cache-keys.md) | Удаление мёртвого кода: `core/rate_limiter/` и `core/utils/cache_keys.py` | Draft |
| [ADR-0357](0357-storage-presign-capability.md) | Отдельная capability `storage.presign` для presigned-URL (cycle 172) | Accepted |
| [ADR-0358](0358-dsl-path-allowlist-config.md) | Allowlist файловых путей в конфиг-системе и единый path-барьер DSL (cycle 172) | Accepted |
| [ADR-0359](0359-dsl-sql-guard-and-infra-db-flag.md) | Канонический SQL-guard для DSL и fail-closed flag для `infra_db_query` (cycle 172) | Accepted |
| [ADR-0360](0360-cdc-identifier-validation.md) | Allowlist-валидация идентификаторов в CDC (cycle 172) | Accepted |
| [ADR-0361](0361-capability-enforcement-required-capability-semantics.md) | Семантика `required_capability` у DSL-процессоров: фактический deny-all и план починки | ACCEPTED |
| [ADR-0362](0362-config-audit-orphan-vs-missing.md) | Двусторонний аудит конфигурации: разделение orphan- и missing-классов, подключение гейта | ACCEPTED |
| [ADR-0363](0363-db-driver-declarations-and-dependency-gate.md) | Драйверы БД: psycopg3 как sync-дефолт, fail-fast на необъявленный драйвер, гейт объявленных зависимостей | ACCEPTED |
| [ADR-0364](0364-remove-dead-code-wave13.md) | Удаление мёртвого кода, найденного в Wave 13 | Accepted |
| [ADR-0365](0365-canonical-sql-identifier-validation.md) | Единый канон валидации SQL-идентификаторов | Accepted |
| [ADR-0366](0366-dsl-capability-gate-runtime-enforcement.md) | Runtime-enforcement capability-гейта DSL-процессоров | Accepted |
| [ADR-0367](0367-rpa-file-access-and-injection-hardening.md) | Файловый доступ и защита от инъекций в RPA-процессорах | Accepted |
| [ADR-0368](0368-rpa-fault-tolerance.md) | Отказоустойчивость RPA: cleanup-финализаторы, живой circuit breaker, таймауты внешних вызовов | Accepted |
| [ADR-0369](0369-rpa-step-reachability-and-yaml-naming.md) | RPA: достижимость шагов из YAML и канон именования | Accepted |
| [ADR-0370](0370-rpa-config-consolidation.md) | Консолидация RPA-конфига, честная документация и тестовая гигиена | Accepted |
| [ADR-0371](0371-profile-hardening-and-invariants.md) | Харденинг prod/staging-профилей и инварианты профилей | Accepted |
| [ADR-0372](0372-settings-sources-priority-and-hot-reload.md) | Приоритет источников конфигурации и рабочий hot-reload | Accepted |
| [ADR-0373](0373-env-secrets-only-rule-and-gates.md) | Правило «в `.env` только секреты» и гейты конфигурации | Accepted |
| [ADR-0375](0375-settings-coverage-merged-validation-constants-and-secret-typing.md) | Полнота покрытия настроек, merged-валидация профиля, константы из YAML, типизация секретов | Accepted |
| [ADR-0376](0376-vault-consul-payload-and-endpoint-resolution.md) | Формат payload Vault/Consul и единое разрешение endpoint Vault | Accepted |
| [ADR-0377](0377-profile-placeholders-waf-allowlist-and-validation.md) | Профили без env-плейсхолдеров, WAF-allowlist интеграций и валидация секции constants | Accepted |
| [ADR-0378](0378-secret-masking-and-undeclared-env-secrets.md) | Маскирование секретов в дампах/логах и необъявленные env-секреты | Accepted |
| [ADR-0379](0379-hot-reload-honesty-profile-validation-and-env-priority.md) | Честный hot-reload, валидация профиля и приоритет env над .env | Accepted |
| [ADR-0380](0380-db-call-procedure-injection-and-fail-closed.md) | SQL-инъекция и fail-open в `db_call_procedure` | Accepted |
| [ADR-0381](0381-db-driver-dsn-compatibility.md) | Драйверы и DSN: совместимость пар (тип СУБД, драйвер), driver-specific connect_args, fail-fast для недостижимых типов | Accepted |
| [ADR-0382](0382-dsl-db-data-loss-and-dialect-correctness.md) | Потеря данных и диалекты в DSL-БД | Accepted |
| [ADR-0383](0383-tenant-isolation-raw-sql-and-error-sanitization.md) | Tenant-изоляция raw SQL, санитизация PII в ошибках БД и breaker | Accepted |
| [ADR-0384](0384-cdc-batch-boundary-dialects-and-dsl-path.md) | CDC: граница батча, диалекты и рабочий DSL-путь | Accepted |
| [ADR-0385](0385-open-tasks-env-vault-waf-and-db-settings.md) | Открытые задачи A1–A11: env-гейт, Vault-refresher, WAF, внешние БД и валидация профиля | Accepted |
| [ADR-0386](0386-tenant-guard-for-connection-and-rls-coverage.md) | Tenant-guard для `Connection.execute` и RLS на всех tenant-таблицах | Accepted |
| [ADR-0387](0387-db-pool-degradation-and-dead-cache-removal.md) | Деградация пула при старте и удаление мёртвого `QueryResultCache` | Accepted |
| [ADR-0388](0388-pillow-12-risk-mitigation.md) | Pillow 12.x: снижение риска без обновления (Pillow <13 из-за streamlit) | Accepted |
| [ADR-0389](0389-db-call-procedure-flag-semantics.md) | Семантика флага `db_call_procedure_enabled`: отключение должно быть явным | Accepted |
| [ADR-0390](0390-storage-production-guard-and-file-limits.md) | Production-guard хранилища, пути/файлы и лимиты (волна 18, G1) | Accepted |
| [ADR-0391](0391-cache-primary-tier-and-tenant-keys.md) | Primary cache-тир, tenant-ключи и деградация кэша (волна 18, кластер G2) | Accepted |
| [ADR-0392](0392-logging-redos-sync-audit-and-request-logging.md) | Логирование: ReDoS в PII-регексе, доставка audit-событий, structlog-стек, дефолты конфигурации | Accepted |
| [ADR-0393](0393-db-capability-gate-and-rpa-authorization.md) | DB-capability-гейт, tenant-изоляция DSL-SQL и авторизация RPA | Accepted |
| [ADR-0394](0394-pg-runner-state-transitions-and-lease.md) | PG-runner: транзиции состояний, payload-контракт, lease и отмена | Accepted |
| [ADR-0395](0395-workflow-declaration-model-and-worker-registration.md) | Модель workflow-деклараций, регистрация Temporal Worker'а и детерминизм | Accepted |
| [ADR-0396](0396-workflow-compensation-and-time-budget.md) | Компенсации Saga в pg-runner-пути и бюджет времени workflow | Accepted |
| [ADR-0397](0397-dsl-authoring-ergonomics.md) | Эргономика авторства DSL: скаффолд, линтер, capability-гейт, вложенный YAML | Accepted |
| [ADR-0398](0398-workflow-event-log-pagination-and-subflow-semantics.md) | Пагинация event-log, семантика sub_flow, retry-бюджет и build-time резолв activity | Accepted |
| [ADR-0399](0399-dsl-schemas-lsp-catalog-and-workflow-metrics.md) | JSON-Schema процессоров в репозитории, каталог LSP-шагов и метрики workflow | Accepted |
| [ADR-0400](0400-snapshot-rls-graphql-hot-reload-and-bls-gate.md) | Snapshot под RLS, интроспекция GraphQL, честный hot-reload и гейт профилей | Accepted |
| [ADR-0401](0401-rpa-runtime-wiring-cache-invalidation-and-quotas.md) | RPA-runtime wiring, инвалидация всех уровней кэша, квоты и PII fast-path (волна 20, кластер W4) | Accepted |
| [ADR-0402](0402-dependency-placement-and-dead-duplicate-removal.md) | Размещение зависимостей по extras и удаление мёртвого дубля OCR (волна 21, кластер A1) | Accepted |
| [ADR-0403](0403-workflow-sla-dlq-and-prod-validator.md) | Workflow-SLA/DLQ: удаление мёртвого трекера, честная фиксация DLQ, прод-валидатор JWT/AI-fallback (волна 21, кластер A2) | Accepted |
| [ADR-0404](0404-order-dependent-test-pollution.md) | Order-dependent тесты: диагностика, устранение загрязнения и гейт | Accepted |
| [ADR-0405](0405-route-capabilities-namespace-migration.md) | Миграция `route.toml` под namespace capability: структурированная форма `[[route.capabilities]]` | Accepted |
| [ADR-0406](0406-pillow-13-blocker-and-criteria.md) | Pillow 13: разблокировка пина, streamlit 1.66.1 и критерии приёмки | Accepted |
| [ADR-0407](0407-production-values-contracts.md) | Прод-значения: контракты HS256, WAF allow_hosts, AI-fallback и replica_dsn (волна 22, кластер B3) | Accepted |
| [ADR-0408](0408-workflow-dlq-contract-and-sla-alerting.md) | Workflow-DLQ: контракт для исчерпавших попыток шагов + SLA-алертинг (волна 22, кластер B4) | Accepted |
| [ADR-0409](0409-multi-tenant-snapshot-and-credit-pipeline-agents.md) | Multi-tenant снапшот (fail-closed tenant-скоуп) и честные агенты credit_pipeline (волна 22, кластер B5) | Accepted |
| [ADR-0410](0410-order-dependent-pollution-final.md) | Финальное закрытие order-dependent падений (волна 22, кластер B6) | Accepted |
| [ADR-0411](0411-jwt-rs256-jwks-support.md) | RS256/JWKS: поддержка асимметричного режима JWT, генерация ключевой пары и контракт ротации (волна 23, кластер C1) | Accepted |
| [ADR-0412](0412-sidecar-dns-and-endpoint-contracts.md) | Service-DNS для sidecar'ов и endpoint-контракты (волна 23, кластер C2) | Accepted |
| [ADR-0413](0413-multi-tenant-snapshot-modes.md) | Режимы межtenant-снапшота (single-tenant / per-tenant / service-role) | Accepted |
| [ADR-0414](0414-workflow-step-audit-model.md) | Модель аудита шагов workflow (волна 23, кластер C4) | Accepted |
| [ADR-0415](0415-jupyter-hub-provider-and-capability-generators.md) | Провайдер capability `jupyter.hub` и миграция генераторов capability | Accepted |
| [ADR-0416](0416-capability-skill-checks-and-wildcard-scope.md) | Capability-проверка скиллов, честный core-baseline и отказ от wildcard-scope | Accepted |
| [ADR-0417](0417-tenant-guard-scope-and-external-sessions.md) | Границы tenant-guard'а: main-контур, внешние БД и fail-closed | Accepted |
| [ADR-0418](0418-db-limits-retries-savepoints-and-batch-guards.md) | Лимиты выборки, retry на сериализацию, savepoint'ы и гварды batch-шагов (волна 24, кластер F3) | Accepted |
| [ADR-0419](0419-jwks-hardening-sandbox-and-masking.md) | JWKS-hardening, Jinja2 sandbox, безопасный pickle и маскирование DSN (волна 24, кластер F4) | Accepted |
| [ADR-0420](0420-db-credential-rotation-and-dead-pool-registrar.md) | Ротация кредов БД без рестарта и подключение регистратора пулов | Accepted |
| [ADR-0421](0421-action-permission-enforcement.md) | Авторизация на action-поверхности (permissions + admin-префикс) | Accepted |
| [ADR-0422](0422-api-contract-and-cors-csrf-ordering.md) | Контракт клиент↔сервер и порядок CORS/CSRF/auth | Accepted |
| [ADR-0423](0423-openapi-completeness-and-upload-limits.md) | Полнота OpenAPI-схемы и лимиты загрузки файлов (кластер F6b-2) | Accepted |
| [ADR-0424](0424-workflow-template-catalog.md) | Каталог шаблонов workflow для быстрой разработки (волна 25, кластер P5) | Accepted |
| [ADR-0425](0425-streamlit-portal-api-path-contract.md) | Контракт API-путей портала: гейт по `pages/` + честные панели | Accepted |
| [ADR-0426](0426-test-isolation-module-object-patching.md) | Тестовая изоляция: патч по объекту модуля, без `sys.modules.pop` | Accepted |
| [ADR-0427](0427-auth-propagation-ws-graphql.md) | Проброс principal/permissions на WS- и GraphQL-поверхности | Accepted |
| [ADR-0428](0428-tenant-filter-compound-statements.md) | Tenant-фильтр для составных запросов: UNION/CTE (D-4, G13) | Accepted |
| [ADR-0429](0429-fail-loud-semantics.md) | «Громкая» семантика провала: ошибка не должна выглядеть как успех | Accepted |
| [ADR-0430](0430-caller-aware-capability-namespace.md) | Caller-aware namespace для capability-проверок + гейт деклараций | Accepted |
| [ADR-0431](0431-workflow-idempotency-and-compensation.md) | Идемпотентность внешних вызовов и единая семантика компенсации | Accepted |
| [ADR-0432](0432-guardrails-metrics-and-webhook-scheduler-endpoints.md) | HTTP-поверхности для метрик guardrails и планировщика webhook'ов | Accepted |
| [ADR-0433](0433-workflow-spec-linter-and-internal-activities.md) | Линтер workflow-спецификаций и внутренние activity `reflect`/`checkpoint` | Accepted |
| [ADR-0434](0434-dsl-linter-consolidation-and-docs.md) | Единый линтер DSL-YAML, error-лог загрузки workflow, экспорт примитивов устойчивости | Accepted |
| [ADR-0435](0435-strict-capability-gate-and-checkpoint-persistence.md) | Строгая проверка ресурсных capability и персистентность checkpoint'ов | Accepted |
| [ADR-0436](0436-dsl-circuit-breaker-and-bulkhead.md) | Circuit breaker + bulkhead для внешних вызовов DSL-процессоров | Accepted |
| [ADR-0437](0437-prompt-versions-endpoints.md) | Версии промптов: реестр + HTTP-поверхность + Prompt Lab | Accepted |
| [ADR-0438](0438-storage-operations-by-key.md) | Storage-операции по ключу (list/get/download) | Accepted |
| [ADR-0439](0439-runtime-metrics-endpoints.md) | Runtime-метрики: пулы соединений и процессы workflow | Accepted |
| [ADR-0440](0440-prometheus-sla-rules.md) | Prometheus-правила SLA/DLQ для workflow | Accepted |
| [ADR-0441](0441-infra-release-checklist.md) | Инфраструктурный чек-лист релиза и явный `audit_clickhouse_enabled` | Accepted |
| [ADR-0442](0442-docker-image-extras-arg.md) | Набор extras образа задаётся build-ARG'ом (`UV_EXTRAS`) | Accepted |
| [ADR-0443](0443-ci-gates-baseline-single-source.md) | Пороги блокирующих гейтов берутся из baseline (single source of truth) | Accepted |
| [ADR-0444](0444-helm-secret-placeholder-guard.md) | Helm Secret не пропускает плейсхолдеры в прод | Accepted |
| [ADR-0446](0446-runtime-container-contract.md) | Рантайм-контур контейнера: расширения, пулы, healthz-алиас, Vault-refresher | Accepted |
| [ADR-0447](0447-helm-chart-renderable.md) | Helm-chart обязан рендериться; CI-шаг `helm lint`/`helm template` | Accepted |
| [ADR-0448](0448-orm-tenant-context-fail-closed.md) | ORM-ветка tenant-изоляции: fail-closed без tenant (вариант А) | Accepted |
| [ADR-0449](0449-processor-declaration-capabilities-enforced.md) | Capability из декларации процессора проверяется в рантайме | Accepted |
| [ADR-0450](0450-layer-violations-paydown.md) | План погашения межслойных нарушений (40 → 0) с рэтчетом | Accepted |
| [ADR-0451](0451-capability-vocabulary-migration.md) | Миграция capability-деклараций в vocabulary (план + рэтчет) | Accepted |
| [ADR-0452](0452-mutation-gate-unblocked.md) | Mutation-гейт разблокирован и переведён на рэтчет | Accepted |
| [ADR-0453](0453-grouped-coverage-run.md) | Coverage по группам + `coverage combine` | Accepted |
| [ADR-0454](0454-audit-write-capability-enforcement.md) | Capability `audit.write`: enforcement процессора + декларации роутов | Accepted |
| [ADR-0455](0455-infra-automation-for-owner-actions.md) | Автоматизация инфраструктурных действий (keypair JWKS, роль BYPASSRLS) | Accepted |
| [ADR-0456](0456-engine-wide-capability-enforcement.md) | Engine-wide enforcement capability в DSL-движке | Accepted |
| [ADR-0457](0457-extension-resource-registry.md) | Реестр ресурсов расширений: инверсия зависимостей `src/ → extensions` | Accepted |
| [ADR-0458](0458-asgi-server-owns-shutdown-signals.md) | Сигналы остановки принадлежат ASGI-серверу: хук приложения удалён | Accepted |
| [ADR-0459](0459-startup-phases-phantom-imports.md) | Фазы старта без фантомных импортов; проверка HMAC-цепочки аудита подключена к старту | Accepted |
| [ADR-0460](0460-vulnerable-deps-updated-and-audit-exemptions.md) | Уязвимые зависимости обновлены до исправленных версий; исключения аудита — с обоснованием | Accepted |
| [ADR-0461](0461-redis-lock-fail-closed.md) | Распределённый лок закрыт по умолчанию: недоступный Redis — лок не захвачен | Accepted |
| [ADR-0462](0462-runtime-image-without-system-pip.md) | Системный pip удалён из runtime-образа: его SBOM блокировал скан | Accepted |
| [ADR-0463](0463-migrations-target-metadata-and-check-gate.md) | Целевые метаданные миграций полны: `alembic check` стал блокирующим гейтом | Accepted |
| [ADR-0464](0464-markdown-to-html-markdown-it.md) | `markdown_to_html` переведён на `markdown-it-py`; дубль конвертеров `dsl/codec/format_converters` удалён | Accepted |
| [ADR-0465](0465-scheduler-leader-lock-loop.md) | Лидер планировщика: лок удерживается циклом, инстансы без лока повторяют захват | Accepted |
| [ADR-0305](ADR-0305-circuit-breaker-consolidation-purgatory.md) | Circuit Breaker consolidation поверх purgatory | **Draft** |
| [ADR-0346](ADR-0346-run-history-store-backfill-catchup.md) | Run-history store для backfill/catchup scheduler-триггеров | ACCEPTED |
| [ADR-0347](ADR-0347-tenant-isolation-boundary-auto-surface.md) | Граница tenant-изоляции для авто-регистрируемой поверхности | PROPOSED |

**Total:** 249 ADRs.

