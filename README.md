# GD Integration Tools

Интеграционная шина — «швейцарский нож» для связи с внешними сервисами и внутренними workflow. Любой бизнес-метод регистрируется один раз и становится доступен через **все протоколы** без дублирования кода.

> **Статус готовности (обновлено 2026-12-30): к проду не готов.**
> Старт в чистом окружении, изоляция тенантов по токену, gRPC, MCP и 28
> действий из 132 с ошибкой 500 — по-прежнему открыты; полный список —
> [строгая оценка готовности](docs/analysis/2026-12-24-functional-readiness.md).
> Блокеры записи данных исправлены и проверены на реальном стеке — вход по
> паролю, первый администратор, создание/изменение заказа, хеширование
> пароля, неизменяемый аудит —
> [закрытие блокеров](docs/analysis/2026-12-30-blocker-fixes.md).

[![Python](https://img.shields.io/badge/Python-3.14+-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-blue?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-blue?logo=postgresql&logoColor=white)](https://postgresql.org)
[![RabbitMQ](https://img.shields.io/badge/RabbitMQ-orange?logo=rabbitmq&logoColor=white)](https://rabbitmq.com)
[![Docker](https://img.shields.io/badge/Docker-blue?logo=docker&logoColor=white)](https://docker.com)
[![Audit R9](https://img.shields.io/badge/audit--r9-93%25-brightgreen)](docs/audit/RE_AUDIT_2026-08-28.md)
[![God-objects](https://img.shields.io/badge/god--objects-4%2F5-blue)](docs/audit/RE_AUDIT_2026-08-28.md)
[![Static gates](https://img.shields.io/badge/ruff%2Bbandit%2Bvulture-0%2F0%2F0-brightgreen)](docs/audit/RE_AUDIT_2026-08-28.md)

## Архитектура

```
┌─────────────────────────────────────────────────────────────┐
│                     Входные протоколы                        │
│  REST │ GraphQL │ gRPC │ SOAP │ WebSocket │ SSE │ Webhook   │
│  RabbitMQ │ Redis Streams │ Kafka │ MCP                     │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────┐
│                  DSL Engine (Pipeline)                       │
│  RouteBuilder → Processors → Exchange → ActionHandlerRegistry│
│  Choice │ TryCatch │ Retry │ Parallel │ Saga │ FeatureFlag  │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────┐
│  ActionHandlerRegistry (кол-во — в блоке «Текущие метрики» ниже)          │
│  orders.* │ users.* │ files.* │ orderkinds.* │ skb.*        │
│  dadata.* │ tech.* │ admin.* │ ai.*                         │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────┐
│               ServiceRegistry (бизнес-сервисы)               │
│  OrderService │ UserService │ FileService │ APISKBService    │
│  APIDADATAService │ TechService │ AdminService │ AIAgentSvc  │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────┐
│                    Инфраструктура                            │
│  PostgreSQL │ Redis/KeyDB │ S3/MinIO │ RabbitMQ │ Kafka     │
│  MongoDB │ Elasticsearch │ ClickHouse │ Qdrant │ LangFuse   │
│  WAF proxy │ CDC │ Temporal workflows                        │
└─────────────────────────────────────────────────────────────┘
```

## Текущие метрики

Метрики ниже **генерируются из кода**, а не поддерживаются вручную.
Inline-числа в тексте README могут разойтись с фактом — поэтому для значимых
величин используйте эту таблицу.

<!-- BEGIN GENERATED METRICS -->

<!-- СГЕНЕРИРОВАНО: `uv run python tools/generate_current_metrics.py --write`.
     Проверка актуальности (CI-гейт): `... --check` → exit 1 при расхождении с кодом.
     Правьте код, а не этот блок. -->

**Снимок кода:** `d4ea6d63dfae` · сгенерировано 2026-12-18 10:22 UTC

| Метрика | Значение | Источник |
|---|---:|---|
| HEAD | `d4ea6d63dfae` | `git rev-parse HEAD` |
| Actions (после create_app) | 132 | `ActionHandlerRegistry.list_actions()` после `create_app()` (без ASGI lifespan — см. `--json`) |
| DSL-маршрутов (runtime) после create_app | 0 | `RouteRegistry.list_routes()` после `create_app()` (без ASGI lifespan — см. `--json`) |
| Плагинов загружено | n/a | манифестов в extensions/: 12 |
| Lifespan | custom (0 startup / 0 shutdown) | `app.router.lifespan_context` / `on_startup` / `on_shutdown` |
| Route-пакетов (static) | 7 | `routes/<name>/route.toml` на диске |
| Протоколов | 17 | пакеты entrypoints: api, asyncapi, cdc, email, express, filewatcher, graphql, grpc, http3, mcp, mqtt, scheduler, soap, sse, stream, webhook, websocket |
| Middleware в стеке | 36 | `len(app.user_middleware)` |
| OpenAPI paths / schemas | 447 / 146 | `app.openapi()` |
| Тестов собрано | 26531 | `pytest --collect-only -q` |
| Порог покрытия | 70% | `[tool.coverage.report] fail_under` |
| Layer baseline | Нарушений: 0 новых  (файлов: 2604; debt: 58 legacy; contract: 3) | `tools/check_layers.py` |

<!-- END GENERATED METRICS -->


## Recent improvements (Sprint 171, M9-M10)

### Workflow (Temporal best practices)
- **Worker Versioning** (D172) — `Worker(build_id=...)` + `WorkerDeploymentOptions` для безопасного rollout workflow-кода
- **Continue-AsNew** (D169) — `WorkflowContinueAsNewProcessor` + runtime handler для предотвращения роста Event History
- **Claim Check** (D170) — `WorkflowClaimCheckProcessor` для payload >1MB (s3/redis/local backends)

### Workflow (compensation + extensibility)
- **CompensateWorkflow** (D173) — Saga-pattern compensation через `COMPENSATE_SIGNAL = "_compensation_request"`
- **WorkflowSubprocess** + **WorkflowConvert** (M8) — sub-workflow invoke + format conversion

### Security
- **PIITokenizer** (D174 area) — PII-токенизация через Presidio для banking/SOX compliance.
  ⚠️ `EnvelopeEncryptionService` удалён в Sprint 226 (false claim в предыдущих версиях README).
- **WafCheckProcessor** (D171) — DSL обёртка над core/net/waf (19 OWASP CRS patterns)

### Observability
- **Grafana dashboards** (D172, D173) — Circuit Breaker (7 panels) + Rate Limit (6 panels) detail
- **OTEL + Sentry + Prometheus** — full observability stack

### DSL
- **Schema-registry R1** (D175) — in-memory JSON-Schema catalog для LSP/AsyncAPI export
- **Middleware facades** (D160) — `core/api/__init__.py` (canonical public facade) +
  per-domain facades в `core/{auth,cache,storage,...}/facade.py`. 16+ primitives
  (lazy `__getattr__` pattern). `core/facades.py` — backward-compat shim (Sprint 18)
  re-exporting from `core.api`; новый код должен импортировать `core.api` напрямую.
- **FilteredDirectoryScanProcessor** — OWASP-safe file operations (max_results + timeout)

### Infra
- 33 feature flags → default=False (проект не в проде)
- 18 новых repository pattern tests для 4 core_entities
- 14 → 0 pre-existing test failures в core/config/ (test/code consistency)

## Протоколы

| Протокол | Endpoint | Описание |
|----------|----------|----------|
| REST | `/api/v1/*` | CRUD + бизнес-операции |
| GraphQL | `/graphql` | Типизированные Query/Mutation + DSL fallback |
| gRPC | Unix socket | Orders, Users, Files, OrderKinds |
| SOAP | `POST /soap/` | XML envelope → dispatch через DSL/actions |
| SOAP WSDL | `GET /soap/wsdl` | Автогенерированный WSDL |
| WebSocket | `/ws/*` | Bidirectional messaging |
| SSE | `/events/stream` | Server-Sent Events |
| Webhook | `/webhooks/*` | Входящие webhooks |
| RabbitMQ | `/stream/rabbit/*` | Pub/Sub через AMQP |
| Redis Streams | `/stream/redis/*` | Pub/Sub через Redis |
| MCP | FastMCP server | Model Context Protocol для LLM-агентов |
| CDC | `/api/v1/cdc/*` | Change Data Capture подписки |
| RAG | `/api/v1/rag/*` | Vector ingest / search / augment (Qdrant) |
| GraphQL | `/graphql` | CRUD-action 4 сущностей |
| MQTT | `gd/<domain>/<method>` | Каркас: обработчик не запускается |
| File Watcher | `/api/v1/watchers` | Мониторинг каталогов → DSL-триггер |
| HTTP/3 | `manage.py http3-serve` | Opt-in extra `http3`, отдельный процесс |
| Email (IMAP), Scheduler | — | Не подключены к запуску приложения |

Статус по исполнению на 2026-12-24 (реальные PostgreSQL, Redis, RabbitMQ;
[строгая оценка](docs/analysis/2026-12-24-functional-readiness.md)):

| Протокол | Статус | Что именно |
|---|---|---|
| REST `/api/v1/auto/*` | частично | 97 действий из 132 вызываются; 28 отвечают 500, 7 не принимают ни одного тела |
| Вход по паролю `/api/v1/auth/login` | работает | RLS-слушатель исправлен (2026-12-30): step-up → login → JWT на реальном стеке; JWT по-прежнему не несёт тенант (F-05) |
| REST `/api/v1/order/*`, `/api/v1/user/*` | работает | чтение, удаление, создание и изменение заказа, создание пользователя (пароль хешируется, вход созданным проверен) — исправлено 2026-12-30; изоляция тенантов по-прежнему за F-05 |
| GraphQL, SSE, AsyncAPI | работает | базовые запросы |
| WebSocket | частично | JWT через subprotocol работает; ключ API не принимается |
| SOAP | частично | скалярные результаты работают; сущности — Fault 500; 9 операций WSDL не вызываются |
| gRPC | не работает | любой ключ отклоняется, `--socket` не действует |
| MCP | не работает | выключен (`MCP_HTTP_ENABLED`, по умолчанию `false`); при включении — 500 |
| RAG | не работает | действия `rag.*`, `search.*` не зарегистрированы при старте |
| DSL-маршруты по HTTP-пути | не работает | исполнение — только через `/api/v1/dsl/execute-registered` |

MQTT — каркас, HTTP/3 — opt-in, email и scheduler не подключены (оценка по коду,
исполнением не проверялись). Более ранняя оценка по коду — в
[анализе проекта](docs/analysis/2026-12-01-project-review.md), раздел 3.3.

## Бизнес-actions

Actions (132 после `create_app()`) доступны через REST (`/api/v1/auto/<action>`,
`/api/v1/dsl/dispatch`), SOAP (WSDL-операция) и MCP tools (если включён
HTTP-транспорт); GraphQL и gRPC — только для CRUD-action 4 сущностей. Состав по
доменам снят из `ActionHandlerRegistry.list_actions()` 2026-12-01:

По исполнению на 2026-12-24: 28 действий отвечают 500, ещё 7 (`*.update`,
`*.delete` у сущностей и `notebooks.delete`) не принимают ни одного тела. Через
SOAP операции с результатом-сущностью дают Fault 500 и 9 операций WSDL не
вызываются (F-13); MCP выключен (F-09) — см. статус протоколов выше.

| Домен | Actions |
|-------|---------|
| **orders** (14) | add, create, create_many, get, list, update, delete, create_skb_order, get_result, get_file_and_json, get_file_from_storage, get_file_base64, get_file_link, send_order_data |
| **users** (7), **files** (7), **orderkinds** (7) | add, create, create_many, get, list, update, delete |
| **skb** (5) | get_request_kinds, add_request, get_response_by_order, get_orders_list, get_objects_by_address |
| **dadata** (1) | get_geolocate |
| **tech** (5) | check_all_services, check_database, check_redis, check_s3, send_email (через `NotificationHub`, по письму на получателя; **в поставке не доставляет** — у шлюза нет шаблонов и email-канала, A26 в [анализе проекта](docs/analysis/2026-12-01-project-review.md)) |
| **admin** (7) | get_config, get_cache_value, list_cache_keys, invalidate_cache, invalidate_cache_by_pattern, invalidate_cache_by_tag, invalidate_table |
| **ai** (4) | search_web, parse_webpage, chat, run_agent |
| **rag** (5) | ingest, search, augment_prompt, count, delete |
| **agent_memory** (7) | add_message, clear, get_conversation, get_facts, load, save, set_fact |
| **notify** (9) | send, email, express, express_broadcast, express_create_chat, express_event, telegram, webhook, broadcast |
| **web** (9) | navigate, click, fill_form, extract_text, extract_table, parse_page, screenshot, run_scenario, monitor_changes |
| **webhook** (8) | schedule, cancel, execute, relay, transform, dlq_list, dlq_retry, list_scheduled |
| **analytics** (5) | insert_event, insert_batch, query, aggregate, count |
| **search** (5) | index_document, bulk_index, delete_document, query, aggregate |
| **notebooks** (6) | create, get, list, update_content, delete, restore_version |
| **replay** (4), **reports** (4) | bulk, list, one, stats; history, list, run_now, schedule |
| **export** (3), **dq** (3), **anomaly** (3) | to_csv, to_excel, to_pdf; check, schema_infer, stats; observe, list_metrics, stats |
| **web_search** (2), **connector** (2) | deep_research, query; import, list_imported |

## DSL Engine

Каждый action доступен как DSL-маршрут с pipeline-обработкой:

```python
route = (
    RouteBuilder.from_("orders.enriched", source="internal:orders.enriched")
    .set_header("x-route-id", "orders.enriched")
    .validate(OrderSchemaIn)
    .dispatch_action("orders.add")
    .enrich("skb.get_request_kinds")
    .transform("data.items[0]")
    .log()
    .build()
)
```

### Процессоры DSL

#### Базовые

| Процессор | Назначение |
|-----------|-----------|
| SetHeader / SetProperty | Установка заголовков и свойств |
| DispatchAction | Вызов action через ActionHandlerRegistry |
| Transform | Маппинг полей через jmespath |
| Filter | Условная маршрутизация |
| Enrich | Обогащение из другого action |
| Validate | Валидация через Pydantic |
| Log | Логирование Exchange |
| MCPTool | Вызов внешнего MCP tool |
| AgentGraph | Запуск агентного графа |
| CDC | Подписка на изменения в БД |

#### Control-flow (управление потоком)

| Процессор | Назначение | RouteBuilder-метод |
|-----------|-----------|-------------------|
| **ChoiceProcessor** | Условное ветвление When/Otherwise — выполняет первую подходящую ветку | `.choice(when=[...], otherwise=[...])` |
| **TryCatchProcessor** | Try/Catch/Finally — обработка ошибок внутри pipeline | `.do_try(try_procs, catch_procs, finally_procs)` |
| **RetryProcessor** | Повтор sub-pipeline с экспоненциальным backoff | `.retry(procs, max_attempts=3, backoff="exponential")` |
| **PipelineRefProcessor** | Вызов другого зарегистрированного DSL-маршрута | `.to_route("route_id")` |
| **ParallelProcessor** | Параллельное выполнение нескольких веток | `.parallel({"branch1": [...], "branch2": [...]})` |
| **SagaProcessor** | Saga-паттерн: шаги с компенсациями при откате | `.saga([SagaStep(forward, compensate)])` |

### Feature Flags

DSL-маршруты можно защитить именованными feature-флагами. Если флаг отключён, все маршруты с этим флагом возвращают `503 Service Unavailable`.

**Объявление при создании маршрута:**
```python
route = (
    RouteBuilder.from_("orders.new_algo", source="internal:orders.new_algo")
    .dispatch_action("orders.create_skb_order")
    .feature_flag("new_skb_algorithm")  # защищён флагом
    .build()
)
```

**Управление через API:**
```bash
# Отключить флаг (маршруты станут недоступны)
curl -X POST "http://localhost:8000/api/v1/admin/feature-flags/toggle?flag_name=new_skb_algorithm&enable=false"

# Включить флаг
curl -X POST "http://localhost:8000/api/v1/admin/feature-flags/toggle?flag_name=new_skb_algorithm&enable=true"

# Список всех флагов и их состояний
curl http://localhost:8000/api/v1/admin/feature-flags
```

**Программное управление:**
```python
from src.backend.dsl.commands.registry import route_registry

route_registry.toggle_feature_flag("new_skb_algorithm", enable=False)
disabled = route_registry.list_disabled_routes()
```

### Пример сложного pipeline (control-flow)

```python
from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.processors import (
    DispatchActionProcessor, LogProcessor, SagaStep,
)

route = (
    RouteBuilder.from_("orders.complex_flow", source="internal:orders.complex")
    .validate(OrderSchemaIn)                          # валидация входа
    .choice(                                          # условное ветвление
        when=[
            (lambda ex: ex.in_message.body.get("urgent"),
             [DispatchActionProcessor("orders.express_create")]),
        ],
        otherwise=[DispatchActionProcessor("orders.add")],
    )
    .retry(                                           # повтор с backoff
        [DispatchActionProcessor("skb.add_request")],
        max_attempts=3,
        backoff="exponential",
    )
    .do_try(                                          # обработка ошибок
        try_processors=[DispatchActionProcessor("orders.send_order_data")],
        catch_processors=[LogProcessor(level="error")],
    )
    .feature_flag("complex_order_flow")               # feature flag
    .build()
)
```

### Introspection API

Эндпоинты для мониторинга и диагностики (все под `/api/v1/admin/`):

| Endpoint | Метод | Описание |
|----------|-------|----------|
| `/admin/services` | GET | Список зарегистрированных сервисов из ServiceRegistry |
| `/admin/actions` | GET | Список всех action-команд из ActionHandlerRegistry |
| `/admin/routes` | GET | DSL-маршруты с их статусом и feature-флагами |
| `/admin/feature-flags` | GET | Все feature-флаги, их состояние и связанные маршруты |
| `/admin/feature-flags/toggle` | POST | Включить/отключить feature-флаг |
| `/admin/system-info` | GET | Сводка: кол-во сервисов, actions, маршрутов, флагов |
| `/admin/config` | GET | Текущая конфигурация приложения |
| `/admin/cache/keys` | GET | Ключи Redis по шаблону |
| `/admin/routes/toggle` | POST | Включить/отключить HTTP-маршрут |

## AI-функционал

- **Perplexity Search** — поиск в интернете через WAF-прокси
- **BeautifulSoup** — парсинг веб-страниц через WAF
- **PydanticAI** — типизированные агенты (`core/ai/pydantic_ai_*`, `services/ai/agents_pydantic/`)
- **LiteLLM** — шлюз к LLM-провайдерам (`core/ai/gateway`, `services/ai/ai_providers/`)
- **LangGraph** — агентские графы (опциональная зависимость, extra `ai`)
- **LangFuse** — observability для LLM-вызовов (выключен по умолчанию)
- **FastMCP** — actions экспортируются как MCP tools (HTTP-транспорт выключен по умолчанию: `mcp.http_enabled=False`)

## Middleware

| Middleware | Назначение |
|-----------|-----------|
| PrometheusMiddleware | Метрики |
| TrustedHostMiddleware | Проверка хостов |
| IPRestrictionMiddleware | Ограничение по IP |
| APIKeyMiddleware | Аутентификация по API-ключу |
| BlockedRoutesMiddleware | Блокировка маршрутов |
| GZipMiddleware | Сжатие ответов |
| ResponseCacheMiddleware | HTTP-кэширование (ETag) |
| DataMaskingMiddleware | Маскировка PII |
| RequestIDMiddleware | Request ID + Correlation ID |
| TimeoutMiddleware | Таймаут запросов |
| AuditLogMiddleware | Аудит-логирование |
| InnerRequestLoggingMiddleware | Логирование тел запросов/ответов |
| CircuitBreakerMiddleware | Circuit breaker |
| ExceptionHandlerMiddleware | Обработка исключений |

## Стек технологий

- **Python 3.14** / FastAPI / SQLAlchemy / Alembic
- **PostgreSQL** / Redis (KeyDB совместим) / MongoDB / Elasticsearch /
  ClickHouse / S3 (MinIO/LocalFS fallback)
- **Qdrant** + **sentence-transformers** — RAG stack
- **RabbitMQ** / Kafka / Redis Streams (FastStream-унификация)
- **gRPC** / GraphQL (Strawberry) / SOAP (Zeep)
- **Temporal** — workflow orchestration (primary engine)
- **DSL durable workflows** (LiteTemporalBackend для dev_light)
- **PydanticAI** (агенты) / **LiteLLM** (шлюз) / LangGraph (опция) / LangFuse — AI
- **FastMCP** — Model Context Protocol
- **Prometheus** / OpenTelemetry / Grafana — observability
- **Granian** (prod ASGI) / **uvicorn** (dev) / **uvloop** / **msgspec**
- **polars** (заменил pandas, ADR-008) / DuckDB
- **Docker** / **uv** (пакетный менеджер)
- **APScheduler** — cron и фоновые задачи
- **Consul KV** — feature flags и конфигурация

## Требования

- Python 3.14
- [uv](https://github.com/astral-sh/uv) (пакетный менеджер)
- Docker и Docker Compose (для контейнерного запуска)
- PostgreSQL, RabbitMQ, Redis и другие зависимости

## Установка

```bash
# Установить uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# Инициализировать проект (uv sync)
make init

# Настроить .env
cp .env.example .env

# Применить миграции
make migrate

# Запустить
make run
```

> **Старт в чистом окружении по этим шагам падает** (проверка исполнением
> 2026-12-24, F-01). Ключи `DADATA_API_KEY` (не менее 32 символов) и `SKB_API_KEY`
> и адрес с учётными данными Mongo обязательны, хотя эти интеграции
> необязательные; Mongo — обязательная операция старта, а в
> `ops/compose/docker-compose.yml` её нет; при включённом Redis и выключенном
> RabbitMQ `create_app()` падает; профиль `dev` задаёт `ssl_mode: prefer` — для
> базы без SSL нужен `DB_SSL_MODE=disable`. Конфигурация, на которой стенд
> поднялся: `DB_SSL_MODE=disable`, `MONGO_ENABLED=false`, заглушки ключей,
> включённый RabbitMQ.
>
> Первый администратор: `manage.py bootstrap-admin` работает — падение
> (F-03) исправлено 2026-12-30 и проверено на реальной PostgreSQL.

## Доступные сервисы

| Сервис | URL |
|--------|-----|
| FastAPI | `http://localhost:8000` |
| Swagger UI | `http://localhost:8000/docs` |
| ReDoc | `http://localhost:8000/redoc` |
| GraphQL | `http://localhost:8000/graphql` |
| gRPC Schema | `http://localhost:8000/grpc/schema` |
| SOAP WSDL | `http://localhost:8000/soap/wsdl` |
| RAG API | `http://localhost:8000/api/v1/rag` |
| Streamlit | `http://localhost:8501` |

По исполнению на 2026-12-24 действия `rag.*` и `search.*` не зарегистрированы —
отвечают 500 (F-07); REST API RAG при настройках по умолчанию отвечает 503
«RAG отключён» (по коду, исполнением не проверялся); SOAP-операции с
сущностями дают Fault 500 (F-13).

## Примеры вызовов

### REST
```bash
curl -X POST http://localhost:8000/api/v1/orders/ -H "Content-Type: application/json" \
  -d '{"pledge_cadastral_number": "77:01:0001:123", "order_kind_id": 1}'
```

По исполнению на 2026-12-24 этот запрос не работает: фасад `/api/v1/orders/*`
несовместим со службами (F-04), создание заказа по `/api/v1/order/create/` —
500 (F-23), а запросы к сущностям обрывает RLS-слушатель (F-02). Рабочего
примера обращения к сущностям на текущем `master` нет.

### GraphQL
```graphql
query { order(orderId: 1) { id objectUuid isActive orderKind { name } } }
mutation { createSkbOrder(orderId: 1) { success data } }
```

### SOAP
```xml
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <orders.create_skb_order>
      <order_id>1</order_id>
    </orders.create_skb_order>
  </soap:Body>
</soap:Envelope>
```

### DSL dispatch (универсальный)
```bash
curl -X POST http://localhost:8000/api/v1/dsl/dispatch \
  -H "Content-Type: application/json" \
  -d '{"action": "orders.create_skb_order", "payload": {"order_id": 1}}'
```

## Структура проекта

```
gd_integration_tools/
├── src/backend/                # Основной код (backend API)
│   ├── core/                  # Ядро: конфигурация, ошибки, DI, протоколы
│   │   ├── config/           # Pydantic Settings
│   │   ├── interfaces/       # ABC-варианты (antivirus, cache, notification, storage)
│   │   ├── protocols.py      # Protocol-варианты (typing)
│   │   ├── ai/               # AI workspace, gateway, guardrails
│   │   ├── auth/             # JWT, API-key, mTLS
│   │   ├── tenancy/          # TenantContext, RLS-helpers
│   │   └── ...
│   ├── dsl/                   # DSL Engine — ядро интеграционной шины
│   │   ├── engine/
│   │   │   ├── exchange.py    # Exchange, Message, ExchangeStatus
│   │   │   ├── pipeline.py   # Pipeline + feature_flag
│   │   │   └── processors/   # ≈390 классов процессоров в 10 семействах (control-flow, EIP, AI, RPA, коннекторы...)
│   │   ├── builder.py        # RouteBuilder (фасад) — реализация в builders/base/, 77 миксинов
│   │   ├── workflow/         # WorkflowBuilder + Temporal DSL
│   │   ├── commands/          # ActionHandlerRegistry, RouteRegistry
│   │   ├── blueprints/       # 19 YAML-blueprints + 8 Python-макросов
│   │   └── contracts/        # DSL data contracts
│   ├── entrypoints/           # 17 протоколов: REST/gRPC/GraphQL/SOAP/WS/SSE/MQTT/MCP/CDC/filewatcher/http3/asyncapi/email/express/scheduler/stream/webhook
│   │   ├── api/              # FastAPI REST
│   │   ├── graphql/          # Strawberry GraphQL
│   │   ├── grpc/            # gRPC + protobuf
│   │   ├── websocket/        # WebSocket
│   │   ├── sse/             # Server-Sent Events
│   │   ├── webhook/         # Inbound webhooks
│   │   ├── stream/          # RabbitMQ/Kafka/Redis Streams
│   │   ├── mcp/             # FastMCP server
│   │   ├── cdc/             # Change Data Capture
│   │   ├── filewatcher/     # FS monitoring → DSL trigger
│   │   └── middlewares/     # 35 классов ASGI-middleware (36 в стеке)
│   ├── services/              # Бизнес-логика
│   │   ├── ai/              # AIAgentService, RAGService, HybridRAGSearch
│   │   ├── core/            # OrderService, UserService, FileService
│   │   ├── integrations/    # APISKBService, APIDADATAService
│   │   └── ops/             # AdminService
│   └── infrastructure/       # DB, cache, storage, messaging, observability
│       ├── database/        # PostgreSQL (SQLAlchemy async)
│       ├── cache/           # Redis/KeyDB + tiered + RAG cache
│       ├── storage/        # S3/MinIO/LocalFS + fallback chain
│       ├── eventing/        # CloudEvents, Outbox, Inbox, Schema Registry
│       ├── messaging/       # Outbox + FastStream
│       ├── observability/   # OTel, Prometheus, Graylog, Watchdog
│       ├── secrets/        # Vault + env fallback
│       ├── workflow/        # Temporal + LiteTemporalBackend + PG runner
│       ├── cdc/            # Debezium, Polling, Listen/Notify
│       ├── resilience/     # Circuit Breaker, Rate Limiter, Bulkhead, Retry
│       ├── scheduler/      # APScheduler + Temporal scheduler
│       ├── notifications/  # Email, Telegram, Slack, SMS, Webhook
│       └── clients/        # HTTP, gRPC, SOAP, WebSocket pools
│
├── extensions/               # V11 plugin system: plugin.toml + BasePlugin
│   ├── core_entities/       # Orders, Users, Files, OrderKinds
│   ├── credit_pipeline/     # Credit scoring pipeline
│   ├── osint_agent/         # OSINT agent (INN → web-search → LLM report)
│   └── example_plugin/     # Эталонный плагин
│
├── routes/                   # DSL routes как «лёгкие плагины»
│   └── <route>/route.toml + *.dsl.yaml
│
├── src/frontend/
│   └── streamlit_app/        # Streamlit developer portal (71 страница, 97 .py с подпапками)
│
├── ops/                      # Operations: backup, compose, prometheus
│   ├── backup/              # Backup scripts
│   ├── compose/             # Docker Compose configs
│   └── prometheus/          # Prometheus configs
│
├── make/                     # Makefile includes (modular)
│   ├── agent.mk             # Agent targets
│   ├── codegen.mk           # Code generation
│   ├── docker.mk            # Docker targets
│   ├── docs.mk              # Documentation
│   ├── quality.mk           # Lint, type-check, test
│   ├── runtime.mk           # Dev/prod run targets
│   └── security.mk          # Security audit
│
├── tools/                    # 200+ утилит (75 check-скриптов в tools/checks/)
├── tests/                    # unit/integration/e2e/chaos/security/smoke (2 350 тестовых файлов)
├── testkit/                  # Публичный API для plugin authors
├── config_profiles/          # Environment configs (dev, staging, prod)
├── config/                   # Vocabularies
├── deploy/                   # Helm + K8s manifests
├── dashboards/               # Grafana dashboards
├── ai_policies/              # AI policies (промпты, guards, sanitizers)
└── docs/                     # ADR/tutorials/how-to/explanation
```

## Как добавить новый action (для новых разработчиков)

1. **Создайте метод в сервисе** (`src/backend/services/<domain>/my_service.py`):
   ```python
   async def my_new_method(self, param: str) -> dict:
       return {"result": param}
   ```

2. **Зарегистрируйте action** (`src/backend/dsl/commands/setup/registers_*.py`):
   ```python
   action_handler_registry.register(
       action="myservice.my_new_method",
       service_getter=get_my_service,
       service_method="my_new_method",
   )
   ```

3. **Готово!** Action автоматически доступен через:
   - REST (`/api/v1/auto/myservice.my_new_method`, dispatch через `/api/v1/dsl/dispatch`)
   - SOAP (`<myservice.my_new_method>...</myservice.my_new_method>`)
   - MCP tools (для LLM-агентов; HTTP-транспорт включается флагом)
   - GraphQL и gRPC — автоматически только для CRUD-action; для прочих нужны ручные определения

4. **(Опционально)** Добавьте REST-эндпоинт через ActionSpec:
   ```python
   ActionSpec(
       name="my_new_method",
       method="POST",
       path="/my-endpoint",
       service_getter=get_my_service,
       service_method="my_new_method",
   )
   ```

## Как создать DSL-маршрут с feature flag

```python
from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.processors import DispatchActionProcessor, SagaStep

# Простой маршрут
route = (
    RouteBuilder.from_("my.route", source="internal:my.route")
    .dispatch_action("orders.get")
    .build()
)

# Маршрут с feature flag (заблокирован до включения)
route = (
    RouteBuilder.from_("my.beta_route", source="internal:my.beta")
    .dispatch_action("orders.new_experimental_method")
    .feature_flag("beta_orders")
    .build()
)

# Маршрут с retry + saga
route = (
    RouteBuilder.from_("orders.safe_create", source="internal:orders.safe")
    .saga([
        SagaStep(
            forward=DispatchActionProcessor("orders.add"),
            compensate=DispatchActionProcessor("orders.delete"),
        ),
        SagaStep(
            forward=DispatchActionProcessor("skb.add_request"),
            compensate=None,  # read-only, компенсация не нужна
        ),
    ])
    .build()
)
```

## Управление проектом

### Запуск

| Target | Описание |
|--------|---------|
| `make dev` | Запуск backend (uvicorn, dev режим) |
| `make dev-light` | Запуск без Docker (APP_PROFILE=dev_light) |
| `make prod` | Запуск backend (granian, production) |
| `make run-all` | Запуск backend + frontend |
| `make stop` | Остановка проекта |

### Качество кода

| Target | Описание |
|--------|---------|
| `make format` | Форматирование (Ruff) |
| `make format-check` | Проверка форматирования |
| `make lint` | Мягкий lint (mypy/vulture non-blocking) |
| `make lint-strict` | Строгий lint без mypy/vulture |
| `make type-check` | Проверка типов (mypy, non-blocking) |
| `make type-check-strict` | Строгий mypy |
| `make type-check-budget` | Budget gate (Sprint 10 K2) |
| `make vulture-check` | Dead code scan |
| `make refurb-check` | Modern Python idioms |
| `make layers` | Проверка архитектурных слоёв |
| `make dsl-complexity-check` | DSL complexity budget |

### Тесты и безопасность

| Target | Описание |
|--------|---------|
| `make unit-tests` / `make unit-tests-grouped` | Запуск unit-тестов (целиком / по группам с coverage) |
| `make audit` | Security + dependency audit |
| `make bandit-strict` | Bandit high-severity |
| `make secrets-check` | Скан секретов (detect-secrets) |
| `make check-waf-coverage` | WAF coverage gate |
| `make check-ai-safety` | AI workspace + sandbox safety |

### CI Gates

| Target | Описание |
|--------|---------|
| `make ci` | lint + type + test + coverage + security |
| `make pr` | ci + docs (перед PR) |
| `make readiness-check` | All anti-forget guards локально |
| `make http-contract-smoke` | HTTP-контракт на живом uvicorn (кэш/SSE/сжатие/tenant) |
| `make skb-mock-e2e` | Бизнес-workflow СКБ на mock'е (заказ → результат → документ) |
| `make release-evidence` | Машинный manifest о готовности (SHA, профиль, коды, артефакты, блокеры) |

### Deployment

| Target | Описание |
|--------|---------|
| `make docker-build` | Docker сборка |
| `make docker-run` | Docker запуск |
| `make init` | Инициализация проекта (uv) |
| `make install` | Установка зависимостей |
| `make update` | Обновление зависимостей |

### Утилиты

| Target | Описание |
|--------|---------|
| `make doctor` | Comprehensive dev environment health check |
| `make simulate` | CLI dry-run route (ROUTE=\<name\>) |
| `make plugin-dev` | Infra-only docker + hot-reload + tests |
| `make new-adr` | Создать ADR из шаблона |
| `make release-notes` | Generate release notes |
| `make wave-memory` | Post-wave memory skeleton |
| `make routes` | Рендер всех DSL routes |
| `make actions` | Рендер всех actions |
| `make plugin-schema` | Plugin schema валидация |
| `make route-schema` | Route schema валидация |

> Полный список: `make help`

## Автор

**crazyivan1289**

## Статус

В активной разработке

---

## Production Readiness

Исторические отчёты о готовности (проценты, разборы прошлых сессий, ссылки на
коммиты) вынесены из README в
[`docs/audit/README_PRODUCTION_READINESS_HISTORY.md`](docs/audit/README_PRODUCTION_READINESS_HISTORY.md).

Причина: значения вроде «62% / 70% / 78% / 82% / 94%» — слепки прошлых
аудитов. В README они читались как актуальные, хотя никогда не
пересчитывались. Текущие величины — в секции
[«Текущие метрики»](#текущие-метрики), они генерируются из кода командой
`uv run python tools/generate_current_metrics.py --write` и проверяются гейтом
`... --check`.

### Актуальная проверка (2026-12-01)

Вердикт — **`BLOCKED`** (не «готов к проду»): локальная финальная серия на
срезе `e6fe170d3` (теперь в `master`) зелёная (единый прогон и три
перемешанных seed — по 24 878 passed; CI-раннер — 24 967), но CI на этом SHA не существует,
Sign/Verify/Promote и `release.yml` вживую не выполнялись, аудит зависимостей
блокируется 17 уязвимостями (virtualenv, tornado). Полный журнал —
[`docs/audit/2026-11-23-release-rc-hardening.md`](docs/audit/2026-11-23-release-rc-hardening.md)
(раздел 14). Оценка компонентов, DSL и сравнение с интеграционными платформами —
[`docs/analysis/2026-12-01-project-review.md`](docs/analysis/2026-12-01-project-review.md).

### Проверка 2026-11-20

Срез `bd707471a220` проверен на трёх подтверждённых дефектах HTTP-контракта
(политика кэширования, буферизация streaming-ответов, release gate) и на
согласованности tenant-контекста. Фактчек, найденные при исправлении
дефекты, внесённые правки и evidence — в
[`docs/audit/2026-11-20-audit-factcheck.md`](docs/audit/2026-11-20-audit-factcheck.md).

Итог: кодовая часть закрыта и проверена локально, но вердикт «готов к
проду» на этом срезе **не подтверждён** — обязательные workflow на HEAD
красные (причины найдены, но прогон CI на этом SHA не выполнен),
положительный бизнес-E2E недоступен (нет доступа к внешнему сервису),
по `uv audit` есть 14 новых advisory вне allowlist.

Локально доступные проверки (детерминированные, без внешних сервисов):
`make http-contract-smoke` — HTTP-контракт на живом сервере (политика кэша,
условный GET, инкрементальная доставка SSE, сжатие, tenant);
`make skb-mock-e2e` — бизнес-workflow «заказ → результат → документ» на
mock'е внешнего сервиса с реальным SKB-роутером.
