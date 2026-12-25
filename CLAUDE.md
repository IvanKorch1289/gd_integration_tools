# CLAUDE.md — gd_integration_tools

> **Версия документа**: V23 (синхронизирована с `ARCHITECTURE.md` от 2026-08-19
> и с волной 34 от 2026-11-18). Sprint 3 audit cleanup: bandit HIGH blocking,
> lazy `__getattr__` proxies fix, ADR regen.
> Любая работа выполняется в соответствии с этим документом и `ARCHITECTURE.md`.
> GAP-анализ: `docs/architecture/repository-navigation-audit.md` (актуальный, 2026-09-11).
>
> **Версия 23 (2026-11-18, волна 34)** — синхронизация с кодом:
> путь гейта слоёв (`tools/check_layers.py`, не `tools/checks/…`), актуальные
> make-цели (`docs-mkdocs`, `perf-gate`; `make service-schema`/`make perf`
> не существуют), статус docstring-гейта (0 missing), путь
> `ResponseValidatorProcessor`, долг межслойных нарушений **0** (ADR-0457),
> coverage-baseline **77.68 %** (ADR-0453), engine-wide capability (ADR-0456).

---

## Проект

`gd_integration_tools` — **универсальное domain-agnostic ядро** интеграционной шины на Python 3.14+ (Apache-Camel- и Airflow-style). Внутренний продукт банка для:
- декларативного построения интеграционных маршрутов (DSL: YAML + Python builder, Camel-style fluent);
- workflow / orchestration (Temporal как default backend через protocol; LiteTemporalBackend для dev_light);
- multi-protocol auto-registration (один handler → REST + SOAP + XML + gRPC + GraphQL + MQ + WS + SSE + MCP + MQTT); — статус по исполнению: gRPC, MCP, SOAP-операции с сущностями и запись сущностей через REST не работают, см. `docs/analysis/2026-12-24-functional-readiness.md`;
- multi-backend gateways (PG↔Oracle↔MSSQL↔MySQL; DB2 не поддерживается — драйвер не объявлен; Redis↔KeyDB; S3↔MinIO↔LocalFS; Kafka↔RabbitMQ↔Redis Streams↔NATS);
- RPA, CDC, file-watcher, webhook source/sink;
- AI/RAG/agents с MCP-сервером (FastMCP) и AI Safety (workspace isolation);
- multi-tenancy (TenantContext + per-tenant SLO/quotas);
- developer portal на Streamlit (71 страница).

**Бизнес-логика — только в `extensions/<name>/`**, ядро domain-agnostic. Кредитный конвейер — внешний потребитель; его текущая логика мигрирует в первый плагин (Sprint 7-9).

**80% декларативно (YAML/TOML) / 20% Python** — через `call_function('module:fn')` без обёрток в Action.

---

## Текущий план

**Главные документы**: `ARCHITECTURE.md` (карта архитектуры) и `docs/architecture/canonical-module-map.md` (каноническая карта модулей, 2026-09-11).

**Срок**: 14-15 недель ≈ 3.5 месяца при параллельной работе **4 разработчиков**:
- **Dev1 — Plugin/Platform** (capability-gate, ASGI middleware, Auth, WAF, supply-chain, leak prevention)
- **Dev2 — DSL/Workflow** (RouteBuilder split Wave G, Sinks, Workflow DSL, Temporal, конвертеры, perf)
- **Dev3 — Frontend/Ops** (Frontend split, tools/Makefile/manage.py, docs Sphinx + Diátaxis, dashboards, chaos, auto-scaler)
- **Dev4 — AI/Data** (PydanticAI, LiteLLM, RAG cache 3 уровня, LangMem + RLM-toolkit, FastMCP, Multimodal RAG, AI Safety, AI cost dashboard)

**21 базовое + 12 V15 GAP архитектурных решения** — обязательны.

---

## Что читать сначала

1. `ARCHITECTURE.md` — карта архитектуры;
2. `graphify-out/GRAPH_REPORT.md` (если есть; генерируется `graphify update .`) — графовый отчёт;
3. `docs/architecture/canonical-module-map.md` — каноническая карта модулей;
4. `artifacts/current_audit/AUDIT_2026-10-06_runtime_wiring.md` — аудит рантайм-связывания
   (что было сломано и что исправлено; актуальнее любых «известных проблем» ниже);
5. Точечные документы и исходники по задаче.

> **Важно про корень импорта.** Реальный корень импорта — `src.backend.*`,
> а **не** `gd_integration_tools.*`, как указано в разделе «Ограничения слоёв»
> ниже и в других документах. Проверено: `import gd_integration_tools` →
> `ModuleNotFoundError`, тогда как `from src.backend.core import protocols`
> работает. Импортируйте через `src.backend.*`. Расхождение задокументировано
> как долг: переименование — это переписывание ~9 100 мест импорта, а не
> рефакторинг; исправлению подлежит спецификация.
>
> **Спецификация приведена в соответствие (2026-11-18, волна 34).** Раздел
> «Ограничения слоёв» ниже и `AGENTS.md` теперь используют `src.backend.*`;
> оставшиеся упоминания `gd_integration_tools.*` — исторические ADR и
> отчёты спринтов (фиксируют состояние на момент принятия).

Связи через `graphify query/path/explain`. **Не читать весь репозиторий целиком без необходимости.**

---

## Приоритет источников

1. **`ARCHITECTURE.md`** (карта архитектуры, текущий курс развития);
2. исходный код;
3. Graphify (`graphify-out/...`);
4. `ARCHITECTURE.md`;
5. `.claude/rules/...`;
6. `.claude/DECISIONS.md`;
6.5. `.claude/DECISIONS.md` → `docs/rationale/` (YAGNI-обоснования);
7. `.claude/KNOWN_ISSUES.md`;
8. `artifacts/current_audit/AUDIT_2026-10-06_runtime_wiring.md` (аудит рантайм-связывания).

---

## Архитектура (V15 FINAL)

```text
┌─────────────────────────────────────────────────────────────────────┐
│  src/frontend/streamlit_app/  (97 .py with subdirs, 71 root  )                            │
│                          │                                          │
│                          ▼  REST/gRPC/WS                            │
├─────────────────────────────────────────────────────────────────────┤
│  src/backend/entrypoints/   (REST, SOAP, gRPC, GraphQL, WebSocket,  │
│                              SSE, MQTT, MCP[FastMCP], CDC,          │
│                              FileWatcher, Email, Scheduler, Stream, │
│                              Webhook)                               │
│      │  middlewares (pure ASGI: idempotency, rate-limit,            │
│      │   correlation-id, error-envelope, tenant-context, audit, waf)│
│      ▼                                                              │
│  src/backend/services/      (core[5-7 universal], ai, integrations,│
│                              ops, execution, plugins,               │
│                              schema_registry, notebooks)            │
│      │  ActionHandlerRegistry, ServiceDSLRegistry, RouteRegistry    │
│      ▼                                                              │
│  src/backend/core/          (config, interfaces[11 доменов], di,    │
│                              tenancy, plugin_runtime, workflow      │
│                              protocols, actions, auth,              │
│                              ai[AIWorkspaceManager], net[WAF],      │
│                              messaging[outbox], scaling, utils)     │
│      ▲                                                              │
│      │ (контракты/Protocols)                                        │
│  src/backend/infrastructure/ (db, cache, storage, messaging,       │
│                               search, audit, logging[Graylog pool],│
│                               sources, sinks, repositories,        │
│                               resilience, observability[Watchdog],  │
│                               secrets[Vault], workflow              │
│                               [Temporal+Lite], execution[Dask],     │
│                               scheduler, clients[ClickHouse pool])  │
│                                                                     │
│  src/backend/dsl/    (route/, workflow/, service/, contracts/,       │
│                      engine/processors/{ai,rpa,eip,streaming,…},    │
│                      blueprints/[10 паттернов R2], cli/)            │
└─────────────────────────────────────────────────────────────────────┘
                           ▲
                           │ только public API + capability-checked фасады
                           │
┌─────────────────────────────────────────────────────────────────────┐
│  extensions/<name>/  (БИЗНЕС-ЛОГИКА — domain plugins)               │
│    ├── plugin.toml   (capabilities, requires_core, semver, …)       │
│    ├── domain/, repositories/, services/clients/, functions/        │
│    ├── services/<name>.service.toml  (декларативный @service_dsl)   │
│    ├── routes/<route>/{route.toml, *.dsl.yaml}                      │
│    ├── workflows/<wf>.workflow.yaml  (Temporal через DSL)           │
│    ├── actions/, processors/, settings/, migrations/, tests/        │
│    └── frontend/pages/<NN>_<name>.py                                │
└─────────────────────────────────────────────────────────────────────┘
                           ▲
                           │
┌─────────────────────────────────────────────────────────────────────┐
│  routes/<name>/      (DSL-routes как «лёгкие плагины» V11.1a)       │
│    ├── route.toml    (manifest + capabilities + schedule + slo)     │
│    └── *.dsl.yaml    (steps[] любых типов)                          │
└─────────────────────────────────────────────────────────────────────┘

Ограничения слоёв (enforce через tools/check_layers.py)

    entrypoints импортирует только services, schemas, core (Protocols)
    services импортирует только core, schemas
    infrastructure реализует контракты из core (Protocols)
    core не импортирует код из src/ (только stdlib + Protocols)
    dsl импортирует core (контракты) + infrastructure через registries
    extensions/<name>/ импортирует только `src.backend.core.*` + `testkit.*` + capability-checked фасады. Прямой импорт из infrastructure//services/ запрещён.

    **Exception** (P1-L1, audit 2026-08-18): extensions с durable workflows могут также импортировать `src.backend.sdk` (`WorkflowBuilder`, `WorkflowDeclaration`, `ActivityDeclaration`, `SensorDeclaration`, `SleepDeclaration`) для декларации ``WorkflowDeclaration``. Production use: `extensions/core_entities/orders/workflows/orders_dsl.py` (saga-based migration, S213). Future migrations: ADR-0244 plan.
    src/frontend/streamlit_app/ импортирует только публичный API + REST через api_client.py.

Капитальные структурные элементы V15
Элемент	Где	Назначение
BasePlugin + PluginLoader	core/plugin_runtime/	Discovery + lifecycle + capability-gate
RouteLoader	dsl/route/	Сканирует routes/<name>/route.toml
ServiceDSLRegistry	dsl/service/registry.py	@service_dsl(crud=True) + service.toml
RouteBuilder (Camel-style)	dsl/builders/base/	Python fluent API; .crud_*, .proxy(), .call_function(), .invoke_workflow(), .get_setting(), .validate_response(), .db_call_procedure()
WorkflowBuilder + Workflow DSL	dsl/workflow/	Temporal-шаги декларативно
ActionDispatcher + ActionHandlerRegistry	core/actions/	Service Activator + 6 invoke modes
ProcessorRegistry (formal API, R1)	dsl/registry/	@processor декоратор для плагинов
Schema-registry (RAM, R1)	services/schema_registry/	JSON-Schema каталог для LSP/docs/AsyncAPI
ResilienceCoordinator + Breaker (purgatory)	infrastructure/resilience/	11 fallback chains, Bulkhead, RateLimiter
AIWorkspaceManager + AIFsFacade	core/ai/	AI Safety: workspace isolation
OutboundHttpClient + WAF-фасад	core/net/	Все :external через WAF
TaskRegistry + Watchdog	infrastructure/observability/	Leak prevention, deadline-эскалация
LiteTemporalBackend	infrastructure/workflow/	In-process Temporal для dev_light
MCP server (FastMCP)	entrypoints/mcp/mcp_server/	Auto-export Tier 1+2 actions как MCP tools (package: http_server.py + workflow_tools.py + namespaces/)
BaseExternalAPIClient (расширенный)	services/core/	Per-service timeouts/pool/retry-policy
ConnectionReuseManager	infrastructure/clients/	Idle ping + reuse-on-demand
ResponseValidatorProcessor	dsl/engine/processors/validate_response.py	Pydantic-validation response_body + DLQ (S171 cycle 37 fix: single file, не split в validation/ subdir)
Обязательный режим работы

Любое изменение файлов выполняется только после точного плана.

Порядок:

    **Если задача «размытая» — сначала `grilling`.** Новая фича / архитектурное решение / дизайн / бизнес-логика с множеством неопределённостей, противоречивыми требованиями или неявными допущениями → сначала запустить `grilling` (Skill tool, model-invocable) или рекомендовать пользователю `/grill-me` (user-invoked обёртка над grilling, `disable-model-invocation: true`). Цель — выявить скрытые допущения и зафиксировать дизайн-дерево **до** планирования. Когда дизайн уже сформулирован или задача механическая (багфикс, рефакторинг с готовым планом) — этот шаг пропускается.
    Определить цель задачи (привязать к Wave/Sprint из CHANGELOG.md).
    Определить потенциально затронутые модули, импортёры и зависимости (Graphify).
    Если задача требует актуальных внешних данных — выполнить web research.
    Проверить проект через бибилотеку codeclone.
    Составить точный план (plan-execute skill / planmode + Opus). После составления — отправить на согласование. После одобрения — переключиться на Sonnet.
    Выполнять шаги строго по плану.
    После каждого шага — самопроверка (verify-change skill).
    При необходимости отклонения от плана — остановиться и согласовать.
    После крупной завершённой задачи — /compact.

Даже при изменении одного файла учитывать: импортёров, публичные интерфейсы, схемы, DSL и DI-регистрации.
Согласование с пользователем

Для новых фич, DSL-расширений, workflow-изменений, новых коннекторов и любых многофайловых задач:

    сначала согласование через AskUserQuestion;
    затем план;
    реализация после явного подтверждения.

Безопасность
Запрещено без явного подтверждения

    менять публичные API и сигнатуры;
    удалять или переименовывать файлы, классы, модули;
    добавлять зависимости (см. dependency-decision.md);
    делать push или release;
    читать .env, secrets/, *.pem, *.key, файлы с secret/token в имени.

Commit разрешён только если пользователь явно попросил.
V15 Security Constraints

    Capability-runtime-gate (V11.1): плагин получает БД/секреты/HTTP/FS/MQ только через capability-checked фасады по plugin.toml::capabilities. Доступ вне декларации → CapabilityDeniedError + audit-event.
    WAF strict policy: все net.outbound.<host>:external через WAF-прокси (включая RPA browser-automation + cloud LLM). Исключения :internal требуют ADR + audit. CI gate make check-waf-coverage обязательный.
    AI Safety (V22): AI читает проект, но изменяет ТОЛЬКО новые файлы в ${AI_WORKSPACE}/<tenant>/<session>/<artifact>. Запрещено: write существующих файлов, удаление, прямой subprocess.run. Code-execution только sandboxed (e2b/pyodide). Capability fs.write.* запрещена для AI-плагинов.
    Plugin code injection (V21): call_function('module:fn') валидирует module через whitelist в plugin.toml::call_function_modules.
    FTP TLS (V1, hotfix Sprint 0): запрещено ssl.CERT_NONE / check_hostname=False. Только ssl.create_default_context() + verify_mode=CERT_REQUIRED.
    Auth-стек (V7): R1 = JWT + API-key + mTLS; R2 = SAML+AD. Все non-public endpoints должны иметь explicit auth-guard.
    Idempotency (V5): snok/asgi-idempotency-header middleware обязательно для всех POST/PATCH endpoints.
    Webhook signature (V9): входящие webhooks верифицируются HMAC-SHA256/JWS (Stripe-style).
    Supply-chain (V4): SBOM (cyclonedx) + pip-audit + cosign sign — обязательные CI gates (R3).
    OWASP API Top 10 (V19): OWASP ZAP gate в CI (R3).

DSL Dual-Mode Principle

DSL поддерживается двумя способами одновременно и равноправно.
> **Актуально на 2026-10-06 (проверено на живом коде).** Раньше этот раздел
> описывал *проект* API. Сейчас расхождения устранены частично; ниже — что
> работает, а что нет.
>
> **Что починено:**
>
> * **`from:` работает.** В YAML это алиас `source`
>   (`dsl/yaml_loader/build.py::_build_pipeline`). Если заданы оба ключа —
>   явная ошибка, а не молчаливый выбор;
> * **`route_id` необязателен для `routes/<name>/*.dsl.yaml`.** RouteLoader
>   передаёт `default_route_id` из имени манифеста
>   (`services/routes/loader.py` → `plugins/composition/lifecycle/plugin_loader.py`).
>   Автономная загрузка YAML без loader'а осталась строгой: `route_id`
>   обязателен;
> * **YAML-шаг `feature_flag:` — это НЕ процессор.** Он выставляет
>   `Pipeline.feature_flag`, который проверяется как route-level гейт в
>   `execution_engine._check_feature_flag()` и останавливает pipeline целиком.
>   Поля `default` / `stop_on_disabled` / `output_field` принимаются и
>   сохраняются как декларация, но процессор не создаётся
>   (`dsl/builders/base/feature_mixin.py`).
>
> **Что НЕ работает (пробелы):**
>
> * **`to: {response: {...}}` в YAML не реализован.** У `Pipeline` нет такого
>   поля, `_build_pipeline()` ключ `to` просто не читает — он **молча**
>   игнорировался. Во всех `routes/*/*.dsl.yaml` блок удалён;
> * **`RouteBuilder.to(...)` — это алиас `process(processor)`**
>   (`dsl/builders/base/fluent_mixin.py:49`), т.е. принимает объект
>   процессора, а НЕ `(sink, code, body)`.
>
>   > **Amendment 2026-10-16.** `.to_response()` теперь существует
>   > (`dsl/builders/base/__init__.py:332`, через ADR-0349):
>   > `def to_response(self, binding: ResponseBinding) -> Self`.
>   > Используется в `dsl/builders/variable_mixin.py:28`.
>   > Но **YAML-loader по-прежнему не читает ключ `to:`** —
>   > response-binding закрыт только в Python-моде, в YAML остаётся
>   > gap (см. ADR-0349 Draft);
> * **`policy` — `@property`, а не метод**, поэтому как YAML-шаг не
>   вызывается. Политика повторов задаётся через `retry`;
> * **`call_function` сейчас неисполним в strict-режиме.** Whitelist
>   недостижим: `ExecutionContext` не имеет поля `properties` (есть только у
>   `Exchange`), поэтому ветка чтения `context.properties.call_function_modules`
>   — мёртвый код; в манифестах нет поля `call_function_modules`
>   (`CapabilityRef` = `additionalProperties: false`), а
>   `settings.call_function_modules` в конфиге отсутствует. При
>   `call_function_whitelist_strict=True` (дефолт) любой такой шаг даёт
>   `PermissionError`. Требуется ADR на источник whitelist.
>
> **Точные имена шагов** (сверка с сигнатурами `RouteBuilder`):
>
> | В шагах было | Правильно |
> |---|---|
> | `validate_request:` | `schema_validate:` |
> | `transform.set:` (map-форма) | `transform.expression:` (JMESPath) |
> | `audit.event:` | `audit.action:` |
> | `audit.details:` | `audit.metadata_from:` |
> | `call_function.kwargs:` / `kwargs_from:` | `call_function.payload_from:` |
> | `log:` + произвольный `message` | `log:` принимает только `level` |
> | `llm_call:` | метода нет; есть `call_llm` / `llm_structured` / `ai_invoke` |
>
> `proxy.src` требует вида `<protocol>:<address>` (например `http:/path`);
> `proxy.dst` — реальный HTTP-вызов, поэтому у demo-роутов указывает на
> внешнюю цель, которую разворачивает окружение.

Python (Camel-style fluent)

```python
RouteBuilder.from_(
    "credit_check_v2",
    source="http:POST /api/v1/credit/check",
) \
    .policy.idempotency(key="header.X-Idempotency-Key") \
    .get_setting("skb.api_url", to="body.api_url") \
    .proxy(src="http:/legacy", dst="http://legacy:8080") \
    .call_function("extensions.credit.normalizer:apply_rules") \
    .crud_create("orders", body=Ref("body.order")) \
    .validate_response(schema="CreditDecision", on_error="dlq") \
    .dispatch_action("credit.score.calculate", mode="sync") \
    .invoke_workflow("credit_assessment_ai", mode="async-api")
# `.to("response", code=..., body=...)` НЕ добавляйте: to() — это process().
```

YAML (route.toml + *.dsl.yaml)

```yaml
# `from:` — алиас `source:`; можно писать любой. Оба сразу — ошибка.
from: "http:POST /api/v1/credit/check"
route_id: credit_check_v2   # для routes/<name>/*.dsl.yaml необязателен:
                            # loader подставляет имя из route.toml
steps:
  - get_setting: { path: "skb.api_url", to: body.api_url }
  - proxy: { src: "http:/legacy", dst: "http://legacy:8080" }
  - call_function: { ref: extensions.credit.normalizer:apply_rules }
  - crud_create: { entity: orders, body: ${body.order} }
  - validate_response: { schema: CreditDecision, on_error: dlq }
  - dispatch_action: { name: credit.score.calculate, mode: sync }
  - invoke_workflow: { name: credit_assessment_ai, mode: async-api }
# Блока `to:` нет и быть не должно: response-binding не реализован (GAP).
```

Принципы:

    Один JSON-Schema каталог (R1) экспортирует обе спецификации (Route + Workflow + Service + Plugin).
    В route разрешены несколько однотипных операций подряд (proxy/proxy/proxy, call_function × N, crud_create × N).
    Кастомная логика — в extensions/<name>/functions/*.py через call_function('module:fn') без обёрток в Action.
    Auto-registration: один handler автоматически в REST + SOAP + XML + gRPC + GraphQL + MQ + WS + SSE + MCP + MQTT.

V15-специфичные правила
R-V15-1: Plugin contract V11.1

Любой плагин в extensions/<name>/ должен:

    иметь plugin.toml с name, version, requires_core, capabilities[], tenant_aware, provides[];
    проходить make plugin-schema валидацию;
    декларировать все используемые ресурсы через capabilities[] (вне декларации → CapabilityDeniedError).

R-V15-2: Routes как «лёгкие плагины»

DSL-routes живут в routes/<name>/ с route.toml + *.dsl.yaml (не в dsl_routes/ — legacy). Поддерживаются: semver, requires_core, requires_plugins[], capability-gate, hot-reload, tenant_aware, feature_flag, slo, schedule.
R-V15-3: Auto-registration во всех протоколах

Один раз зарегистрировать handler через @service_dsl(protocols=["all"]) или service.toml → автоматически REST + SOAP + XML + gRPC + GraphQL + MQ + WS + SSE + MCP + MQTT (3-tier model).
R-V15-4: AI Safety (workspace isolation)

AI имеет capability fs.read.<path> (чтение проекта) и fs.create_new.<workspace> (только новые файлы в ${AI_WORKSPACE}/<tenant>/<session>/<artifact>). Запрещено: fs.write.*, удаление, прямой subprocess.run. Code-execution только sandboxed (e2b/pyodide).
R-V15-5: WAF strict для external

Все net.outbound.<host>:external capabilities проходят через WAF-прокси (включая RPA browser-automation + cloud LLM). :internal исключения требуют ADR + audit-event. CI gate make check-waf-coverage.
R-V15-6: 80% YAML / 20% Python

Бизнес-логика плагина — в extensions/<name>/functions/<file>.py как обычные Python-функции. Все routes/services/workflows — декларативно (YAML). Кастомная Python-логика подключается через call_function('module:fn').
R-V15-7: TaskIQ не подключаем

Temporal полностью покрывает функциональность TaskIQ (background/deferred/cron + saga/replay/versioning). Стек: FastStream (MQ) + APScheduler (простой scheduling) + Temporal (durable execution через Workflow DSL).
R-V15-8: Tenacity unification (Sprint 6)

Tenacity 9.0+ уже в стеке (✅ подключён). Custom retry-логика в core/orchestration/retry.py и infrastructure/resilience/retry.py консолидируется через единый API поверх tenacity.
R-V15-9: AI-функции через Workflow DSL

LLM-вызовы в Workflow декларируются как activity (в YAML или Python WorkflowBuilder). Поддерживается structured_output (Pydantic через Instructor), cost_budget_usd, retry, tools.
R-V15-10: Auto-scaling 3 уровня

    Process-level: Granian dynamic workers (SIGUSR1 → fork);
    Task-level: asyncio Bulkhead (HighWatermark/LowWatermark);
    Container-level: k8s HPA exporter (Prometheus metrics).

R-V15-11: Leak prevention обязательно

    TaskRegistry для всех asyncio.create_task (auto-cancel в shutdown).
    Watchdog с deadline_seconds для long-running tasks.
    Connection pool health-check + idle-timeout + max-lifetime.
    AI workspace TTL cleanup (7 дней) + size quota per tenant.
    Все temp-files через tempfile.TemporaryDirectory.

R-V15-12: Универсальная формула роута

Каждый route = route.toml (manifest) + один или несколько *.dsl.yaml с массивом steps[]. Каждый step произвольного типа (proxy/redirect/call_function/dispatch_action/transform/choice/parallel/try_catch/saga/invoke_workflow/policy/db_query_external/db_call_procedure/get_setting/validate_response/crud_*/publish_event/notify_cascade/audit). Несколько однотипных операций подряд разрешены.
R-V15-13: Per-service timeouts

Каждый business-сервис в extensions/<name>/services/clients/*.py объявляет свои connect_timeout/read_timeout/write_timeout/pool_timeout/total_timeout через конструктор BaseExternalAPIClient или декларативно в service.toml::[timeouts]. Глобальные httpx-settings — только дефолты.
R-V15-14: Connection pools обязательно

Все backend-clients используют explicit connection pools:

    DB (SQLAlchemy): pool_size, max_overflow, pool_recycle, pool_pre_ping;
    Redis: max_connections, socket_keepalive, health_check_interval;
    HTTP (httpx): Limits(max_connections, max_keepalive_connections, keepalive_expiry);
    ClickHouse: pool_size, pool_overflow, recycle_seconds (через clickhouse-connect[asyncio] или asynch);
    Graylog: persistent TCP/HTTPS pool через pygelf/graypy + circuit breaker;
    ConnectionReuseManager для idle ping + reuse-on-demand.

R-V15-15: Health-check без DSL-процессоров

Health-checks реализуются как обычные методы в TechService + регистрация через ActionSpec. Не создавать .from_health_check() или HealthCheckProcessor — текущий паттерн (tech.py 13 методов) достаточен.
R-V15-16: Миграция CRUD из ядра в extensions/

Существующие 4 CRUD-ресурса (users, orders, orderkinds, files) мигрируют из ядра в extensions/core_entities/ (Sprint 7 Dev2). После миграции ядро содержит только universal endpoints (admin, tech, system, health, schemas, scheduler).
R-V15-17: Settings access из DSL

Builder .get_setting("path.to.value", default=...) + YAML-step get_setting: { path: "...", to: body.x }. Capability-checked: settings.read.<scope>. Глобальная инъекция settings.section остаётся для Python-кода.
R-V15-18: Response validation для внешних API

ResponseValidatorProcessor (dsl/engine/processors/validate_response.py) — Pydantic-validation на входящий response_body. Builder: .validate_response(schema=PydanticModel, on_error="dlq"|"fail"|"warn").
Запрещённые паттерны (V15)

    God Object (>300 строк, >10 публичных методов).
    God-modules (>500 LOC) — split на семейные модули.
    Прямой импорт infrastructure/ в services//core/.
    Хардкод конфигурации и секретов.
    time.sleep() в async-контексте.
    Прямой SomeClass() в обход DI.
    except Exception: pass.
    Логирование через print или logging.basicConfig.
    Кастомные функции при наличии библиотечных аналогов (см. dependency-decision.md).
    aiohttp / prefect / taskiq в DSL.
    Прямой subprocess.run в плагинах (только sandboxed).
    ssl.CERT_NONE / check_hostname=False (V1).
    pickle / marshal для untrusted данных.
    yaml.load без safe_load.
    eval / exec без явного sandboxing.
    AI-агент изменяет существующие файлы проекта (V22).
    Capability-обращение вне plugin.toml::capabilities (V11.1).
    Push в main без явного запроса.
    Skip pre-commit/pre-push hooks без обоснования.
    .from_health_check() / HealthCheckProcessor (V15: использовать TechService + ActionSpec).
    Глобальные httpx-settings вместо per-service timeouts в business-сервисах.

Внешнее исследование

Сначала использовать внутренний контекст: Graphify, ARCHITECTURE.md, .claude/DECISIONS.md, релевантные исходники. Только если задача требует актуальных внешних данных — Context7 MCP (для документации библиотек) + DuckDuckGo MCP (для сравнений/статуса/мнений) + Fetch MCP / WebSearch / WebFetch.

Инструменты (порядок предпочтения):
1. **Context7 MCP** (`mcp__context7__resolve-library-id` + `mcp__context7__query-docs`) — ПЕРВИЧНЫЙ для API/конфигурации/синтаксиса/version-specific документации. Использовать ВСЕГДА для библиотечных вопросов, даже популярных (FastAPI, Pydantic, SQLAlchemy, Temporal, httpx, structlog). Цитаты помечать `[ctx7: <library>@<version>]`.
2. **DuckDuckGo MCP** (`mcp__duckduckgo__search` + `mcp__duckduckgo__fetch_content`) — для сравнений, статуса проектов, GitHub issues, blog-постов, миграционного опыта.
3. **Fetch MCP** — углублённое чтение 1-2 страниц.
4. **WebSearch/WebFetch** — fallback при недоступности MCP.

Когда внешний поиск обязателен

Сравнение библиотек/SDK; новая библиотека; совместимость с Python 3.14+; changelog/breaking changes; статус поддержки; best practices; производительность; вопросы вида «что лучше», «совместимо ли», «не устарела ли».
Правила

    2-5 коротких целевых запросов.
    Context7 → официальная документация → GitHub releases/changelog → PyPI → migration guides.
    Fetch MCP для углублённого чтения 1-2 страниц.
    Разделять: внешние факты (со ссылкой и датой) vs вывод применительно к проекту.
    Context7-цитаты помечать `[ctx7: <library>@<version>]`.
    Если web search недоступен — явно сообщить.

Верификация
Базовый набор

    make format / make format-check
    make lint / make lint-strict
    make type-check / make type-check-strict
    make deps-check / make deps-check-strict
    make secrets-check

По области изменений

    Public contracts / DI / DSL: make routes + make actions + make plugin-schema + make route-schema + make check-service-docs.
    Документация: make docs-mkdocs (канонический mkdocs; make docs — deprecated-обёртка).
    Зависимости/секреты/релиз: make deps-check + make secrets-check + make readiness-check.
    Performance-критичные: make perf-gate (enforced, k6 + SLO) / make perf-full / make perf-smoke.
    Resilience-критичные: make chaos.
    Security-критичные: make security + make check-waf-coverage.

V15-специфичные gates

    make check-waf-coverage — все :external capabilities идут через OutboundHttpClient (R3).
    make custom-code-audit — поиск кастомного кода с библиотечными аналогами (Sprint 6).
    make ci = lint + type + test + coverage + security (composite).
    make pr = ci + docs (composite перед PR).

Документация и docstring policy
Pre-push docstring gate (Sprint 0)

    tools/check_docstrings.py через .pre-commit-config.yaml (stages: pre-push).
    GitHub Action docs-required.yml блокирует merge без docstring на новых def/class.
    GitLab CI mirror.
    Amnesty-baseline tools/check_docstrings_allowlist.txt.

    > **Исправлено 2026-10-06.** Ранее здесь было указано
    > `tools/checks/check_docstrings.py --strict`. Такого пути нет
    > (каталога `tools/checks/` не существует), а опции `--strict` нет —
    > запуск падал с `No such option: --strict`, то есть предписанный
    > гейт не запускался как задокументировано. Проверено:
    > `tools/check_docstrings.py --strict` → `No such option`.
    >
    > **Перепроверено 2026-11-18 (волна 34):** гейт зелёный —
    > `.venv/bin/python tools/check_docstrings.py` → **exit 0, 0 missing**
    > (полный обход дерева). Прежняя пометка «1 отсутствующий
    > docstring — `src/backend/entrypoints/graphql/graphql_guards.py:27`»
    > больше не актуальна.

Auto-gen API reference (mkdocs, канонично — FW3)

Сборка документации — mkdocs (`make docs-mkdocs` → `mkdocs build --clean --strict`); Sphinx удалён (FW3, P2-001 RESIDUAL). Multi-version публикация — `docs-publish.yml` (mike, ветка `gh-pages`); Diátaxis-структура; Vale prose linter + ru-language proofreader (`make docs-vale`).
Docstring правила

    Все docstrings и комментарии — на русском языке.
    Google-style.
    Полные docstrings обязательны для public API всех слоёв core/, dsl/engine/, core/interfaces/, core/protocols.py.
    Запрет пустых/TODO docstrings.

Память сессий

После крупной задачи: обновлять .claude/CONTEXT.md; сохранять подробную сводку в vault/session-YYYY-MM-DD-HHMM-summary.md; создавать feedback_*.md или project_*.md в .claude/projects/.../memory/.

make wave-memory NAME=<slug> [TYPE=feedback|project] — создаёт скелет.
Команда (4 разработчика, V15)
Dev	Зона ответственности
Dev1 — Plugin/Platform	Plugin contract, capability-gate, ASGI middleware, Auth, WAF, supply-chain, leak prevention, ConnectionReuseManager
Dev2 — DSL/Workflow	RouteBuilder split (Wave G), .crud_*, .get_setting(), .validate_response(), .db_call_procedure(), Sinks, Workflow DSL, Temporal, конвертеры, perf
Dev3 — Frontend/Ops	Frontend split, tools/Makefile/manage.py reorganization, docs (Sphinx + Diátaxis + pre-push gate), 3-tier auto-reg, dashboards, chaos-tests, auto-scaler, Graylog pool
Dev4 — AI/Data	PydanticAI, LiteLLM, RAG cache (3 уровня), LangMem + RLM-toolkit, FastMCP, Multimodal RAG, AI Safety, AI cost dashboard, ClickHouse pool

См. CHANGELOG.md (история спринтов).
Основные агенты (.claude/agents/)
Агент	Назначение	Запуск
feature-coordinator	Главный координатор фич; AskUserQuestion → план → делегирование subagents → контроль	proactive / /plan
code-reviewer	Проверка соответствия архитектуре, типизации, operational-правилам	/review
dsl-analyst	Анализ покрытия DSL, предложения расширений	/dsl-review
runtime-debugger	Диагностика runtime/БД/Redis/RabbitMQ/health/profiling	/trace
docs-navigator	Минимальный маршрут чтения по graphify/wiki/docs/vault	/docs-scan
verification-runner	Запуск минимально достаточных проверок Makefile	/verify
integration-contract-reviewer	Проверка контрактов коннекторов, схем, совместимости DSL/runtime	/contract-review
dead-code-hunter	Поиск мёртвого кода, лишних импортов, неиспользуемых зависимостей	/dead-code
system-analyst	Анализ внешних технологий (web research обязателен)	/research, /upgrade-check
Основные команды (.claude/commands/)

/plan, /map, /trace, /verify, /review, /contract-review, /dsl-review, /dead-code, /docs-scan, /research, /upgrade-check, /commit-work, /compact.
Основные skills (.claude/skills/)

plan-execute, codebase-map, verify-change, commit-work, compact-session, feature-development, connector-building, refactoring, research-current-tech, workflow-engineering, grill-me, grilling.
Pre-step initialization ritual

graphify update . && \
cat .claude/DECISIONS.md .claude/KNOWN_ISSUES.md && \
.venv/bin/python tools/check_layers.py

Файлы правил (@include)

@include .claude/rules/refactoring.md
@include .claude/rules/runtime-debug.md
@include .claude/rules/operating-mode.md
@include .claude/rules/verification-policy.md
@include .claude/rules/commit-policy.md
@include .claude/rules/skill-policy.md
@include .claude/rules/subagent-policy.md
@include .claude/rules/online-research.md
@include .claude/rules/dependency-decision.md
@include .claude/rules/path-policy.md
## Ссылки

    docs/architecture/canonical-module-map.md — каноническая карта модулей
    ARCHITECTURE.md — карта архитектуры (требует обновления после Wave 12)
    .claude/CONTEXT.md — оперативная сводка (**ФАЙЛА НЕТ** — см. аудит)
    .claude/DECISIONS.md — устойчивые решения
    .claude/KNOWN_ISSUES.md — открытый техдолг
    vault/session-*-summary.md — архив сессий
    docs/middleware/MIDDLEWARE.md — middleware guide (Sprint 171 M5)
    docs/rpa/RPA_GUIDE.md — RPA tools guide (Sprint 171 M6)
    docs/config/SETTINGS_GUIDE.md — settings + Consul + hot-reload (Sprint 171 M6.1)
    docs/ai/BEST_PRACTICES.md — AI/LLM best practices (Sprint 170 M3)
    docs/ai/AGENT_GUIDE.md — AI agent workflow (Sprint 171 M7)
    docs/integration/INTEGRATION_GUIDE.md — integration layer (Sprint 171 M7)

## Sprint 171 M5 — Middleware Audit (2026-06-24)

Полная инвентаризация 30+ ASGI middleware + 3 DSL middleware.

### Централизация (D-rules D137, D138)
- `extensions/osint_agent` теперь использует `src/backend/dsl/helpers/banking.validate_inn`
  (раньше — локальная дублирующая копия)
- `audit_log`, `admin_audit`, `response_cache` теперь используют
  `src/backend/entrypoints/middlewares/_body_hash.payload_hash/etag_hash`
  (раньше — 4× копия inline hashlib.sha256(...).hexdigest()[:16])

### Scaffolding (D-rule D136)
- `make new-middleware NAME=foo [--layer 1-4] [--description '...']`
- Создаёт `src/.../foo.py` + `tests/.../test_foo.py` с правильным order для слоя
- Layer 1: 0-249 (early exit), Layer 2: 250-499 (request mgmt),
  Layer 3: 500-749 (body/auth), Layer 4: 750-999 (logging/metrics)

### Новые helpers (D-rules D139-D142)
| Helper | Назначение | Replaces |
|--------|-----------|----------|
| `core.utils.timeout_helper.with_timeout` | asyncio.wait_for + structured logging | 8+ scattered uses |
| `core.utils.timeout_helper.async_timeout` | async context manager (soft) | inline blocks |
| `core.utils.retry_helper.retry_async` | tenacity retry with logging | inline `for attempt in range` loops |
| `entrypoints.middlewares._streaming_hash.StreamingBodyHasher` | incremental sha256 | OOM risk in data_masking.py |
| `entrypoints.middlewares._streaming_hash.hash_stream` | async iterator hashing | n/a |
| `entrypoints.middlewares.observability.ObservabilityMiddleware` | facade OTel+Prom+Audit (opt-in) | 3 separate middlewares (additive, not replacement) |

### Test results
- 19/19 M5 новых тестов pass (4 + 5 + 6 + 4)
- Middleware suite: 258/258 pass
- Core: 45 failed = HEAD baseline (zero new regression)

## Sprint 171 M6 — RPA + Security (2026-06-25)

Полная инвентаризация RPA + 9 новых DSL процессоров + deny-by-default security.

### Sprint 171 M6.1 — Re-review + settings audit (2026-06-25)
- 5 more DSL: CsvRead, CsvWrite, EmailRead (IMAP), FtpUpload, HttpRequest
- aiohttp → httpx replacement (Ponytail: no new deps, better API)
- Domain re-review: no duplicates with Camel HTTP / marshal CSV
- Settings: 30+ pydantic-settings модулей + hot-reload (watchfiles) verified
- YAML profiles: 5 files (base + dev + dev_light + staging + prod) = 1274 lines, 38 keys
- Constants: src/backend/core/config/constants.py (Constants dataclass + 7 re-exports)
- `core/config/mixins.py` — миксины для новых Settings (rationale: docs/rationale/SETTINGS_MIXINS_YAGNI.md).
- Consul: ConsulCertBackend + ConsulConfigSettingsSource (opt-in, file fallback)
- D-rules D155-D159 (config patterns)

См. `docs/config/SETTINGS_GUIDE.md`.

### Новые RPA DSL (M6 gap-fill)
- `FileDeleteProcessor` (rpa.file.delete) — secure file/dir deletion
- `FileListProcessor` (rpa.file.list) — glob-поиск через `asyncio.to_thread`
- `FileWatchProcessor` (rpa.file.watch) — watchdog Observer wrapper
- `TerminalExecProcessor` (rpa.shell.exec) — async subprocess с timeout

### Security (defense in depth — 3 слоя)
1. `RpaPolicyMiddleware` (Layer 1) — deny-by-default для `/api/v1/rpa/*`,
   требует `rpa.admin` role в `X-Roles` header
2. DSL `required_capability` (Layer 2) — per-processor capability string
3. Audit events `rpa.*` (Layer 3) — ClickHouse/Redis

### Performance helpers (D146)
- `src.backend.core.utils.cpu_bound.run_cpu_bound(fn, *, use_process_pool=False)`
  - Default: `asyncio.to_thread` (lightweight)
  - `use_process_pool=True`: `ProcessPoolExecutor` (cpu_count - 1)
  - Для PDF merge, OCR, image resize

### D-rules (M6 promotions)
- D143: RPA thin wrapper pattern (1-line delegation)
- D144: RCE-shaped capability gating (audit + role)
- D145: async subprocess pattern (create_subprocess_shell + wait_for)
- D146: file I/O via asyncio.to_thread (non-blocking event loop)
- D147: RpaPolicyMiddleware deny-by-default
- D148: Russian docstring requirement + RPA documentation pattern

### Test results
- M6 new: 15/15 pass (6 RPA DSL + 4 rpa_policy + 5 cpu_bound)
- Total: 3037 passed (+251 от M5 baseline 2786)
- Core: 45 failed = HEAD baseline (zero new regression)

## Sprint 171 M7 — Integration Layer (2026-06-25)

### Унифицированные middleware facades (D160)
- `src/backend/core/api/__init__.py` — единая точка импорта для 17 primitives
  (auth + timeout + retry + ratelimit + CB + bulkhead)
- (P1-4 cycle 241 → Sprint 18): `core/facades.py` существует как backward-compat shim (4 LOC re-export из `core/api/__init__.py`).
  Рекомендуется использовать `core.api` напрямую.
- Заменяет 40+ unique facade imports
- Lazy `__getattr__` для circular deps
- 8/8 tests pass

### Per-route policies (policy_mixin.py, 8 types)
- `.policy.cache(ttl_seconds=60)` — idempotent reads
- `.policy.circuit_breaker(threshold=5, recovery_seconds=30)` — external APIs
- `.policy.rate_limit(rate=100, per_seconds=1)` — public endpoints
- `.policy.timeout(seconds=10)` — slow ops
- `.policy.retry(max_attempts=3)` — transient failures
- `.policy.bulkhead(limit=10)` — concurrent limits
- `.policy.adaptive_timeout()` — ML-based
- `.policy.idempotency(ttl=86400)` — webhook dedup

### Multi-protocol (14+) + Routes
- 8 routes в `routes/` + plugin routes (extensible)
- Multi-protocol: REST/SOAP/WSDL/gRPC/GraphQL/AsyncAPI/WS/SSE/MCP/MQTT/
  HTTP3/CDC/email/filewatcher/scheduler
- Entity CRUD auto-gen (entity.py: 5 ops)
- Call types: sync/async/deferred/background/distributed/multithreaded

### M7 NEW: Directory scan DSL
- `FilteredDirectoryScanProcessor` (M7) — recursive `**` + min_size/max_size/modified_after
- Safety: max_results=10_000 + asyncio.wait_for timeout (M7 deep-review P0-1)
- Differs from FileListProcessor (M6): recursive + metadata filters
- Differs from `fs_directory_scan.DirectoryScanProcessor` (S35): returns string paths, not dicts with metadata

### M7 NEW: AI Agent Guide (8 sections, 503 LOC)
- Policies + masking + workflow + prompts + memory + RLM + decision matrix
- Тестирование (unit + integration + AsyncMock + runtime)

### Existing (M3): CDC + External DB DSL
- `db_call_procedure.py` — any SQL DB (PG/MSSQL/Oracle/MySQL; диалект `db2` принимается, подключение к DB2 — вне DSN-контура проекта)
- `cdc_capture.py` + `cdc_transform.py` — Debezium/Kafka/Postgres

### M7+ deep-review fixes (general-20 swarm)
- DirectoryScanProcessor → FilteredDirectoryScanProcessor (name collision fix with S35)
- 16 facade primitives (9 eager + 7 lazy) — was wrongly claimed 17
- YAML-in-Python block in AGENT_GUIDE.md fixed
- 3 P0 + 6 P1 + 5 P2 findings from end-of-milestone review

### D-rules (M7 promotions)
- D160: Unified middleware facade pattern
- D161: Per-route DSL (8 policies)
- D162: Multi-protocol auto-registration
- D163: Call type DSL (6 types)
- D164: External DB facade
- D165: CDC DSL
- D166: Directory scan DSL

### Test results
- 45 failed = HEAD baseline (zero regression)
- M7: 19/19 pass
- Total: 3058 passed (+11)

---

## Комментарии и docstrings — про текущее поведение (D281, 2026-12-07)

Проект не в проде, история изменений живёт в git (`git log -L`, `git blame`), поэтому
координаты процесса удалены из кода; новые — запрещены.

**Правило D281.** Комментарий и docstring описывают, как код работает сейчас.
Координаты процесса в них не пишем: «Sprint N», «S… W…», «cycle N», «Wave N»,
`[wave:…]`, «волна/цикл N», «спринт/раунд №N», номера задач, раундов и K/M/P-блоков,
дефисные идентификаторы находок (`S-30`, `S-L7-5`, `W-3`, `M-1`, `Q18`, `K-OPS`,
`CP-22`), метки `ITER N`, ссылки на план и версии roadmap. Допустимы и
приветствуются ссылки на документы и артефакты: `ADR-NNN`, `D-AUDIT-NNN`,
`TD-NN`, `R-V…`, идентификаторы находок аудитов, даты и хеши коммитов.

- **Проверка:** `pytest tests/unit/test_history_marker_ratchet.py -q` — число координат
  в комментариях и docstring не растёт; `BASELINE` в тесте уменьшается, но не увеличивается.
  Файл, который не парсится (SyntaxError/TokenError), — сразу провал, а не пропуск.
- **Два набора правил:** базовый действует во всём дереве; строгий
  (дефисные идентификаторы, `Wave <буква>`, `ITER N`, «раунд N») — только вне
  `tests/`: в тестах координаты часто самоссылочные якоря регрессий, их чистка —
  отдельная волна.
- **Что не считается рэтчетом:** строковые литералы (сообщения логов, исключения,
  OpenAPI-summary, описания флагов и capability) и идентификаторы (имена файлов тестов,
  `features/sprint*.py`). В строках координаты тоже недопустимы — такие правки
  проверяются прогоном связанных тестов; переименование идентификаторов — отдельное
  решение владельца. Каталоги `migrations/`, `protobuf/`, `deliverables/` —
  исторические артефакты и сгенерированный код, вне действия правила.
- **Как писать вместо истории:** «Раньше X, теперь Y» — только если это объясняет
  неочевидное текущее поведение (например, обратную совместимость); иначе — только
  описание текущего поведения.
- **Первая строка docstring** — поведение, с заглавной буквы, с точкой.
- **Docstring модуля** описывает ответственность модуля и его ключевые публичные имена,
  а не то, из какого файла он «выделен».

Версия CLAUDE.md: V24 (2026-12-07, правило D281 — история изменений в git). При обновлении архитектурных решений синхронизировать с ARCHITECTURE.md.
