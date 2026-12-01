# Tutorials

Step-by-step learning paths (Diátaxis tutorial quadrant): от «простой
роут» до workflow, RAG и MCP.

- [Getting Started](00_getting_started.md)
- [Build first action](01_build_first_action.md)
- [Создание первого DSL-маршрута](01_first_route.md)
- [Build first plugin](02_first_plugin.md)
- [Tutorial 03 — RouteLoader hot-reload](03_route_hot_reload.md)
- [Tutorial 04 — Temporal workflow с XOR/AND gateways](04_temporal_workflow.md)
- [Tutorial 05 — HITL workflow с approval signal](05_hitl_workflow.md)
- [Tutorial 06 — Streamlit custom dashboard](06_streamlit_dashboard.md)
- [Tutorial 07 — RAG pipeline с Qdrant + reranker + freshness](07_rag_pipeline.md)
- [Tutorial 08 — OutboundHttpClient + WAF + capability](08_outbound_http_client.md)
- [Tutorial 09 — DLQ debug + replay](09_dlq_replay.md)
- [Tutorial 10 — Per-tenant token budget setup](10_token_budget.md)
- [Tutorial 11 — ClickHouse bulk writer + audit sink](11_clickhouse_audit.md)
- [MCP-сервер — FastMCP integration](12_mcp_server.md)
- [ServiceDSL — декларативная регистрация сервисов с авто-созданием endpoints](13_service_dsl.md)
- [RouteBuilder — Python (Camel-style) fluent API](14_routebuilder_python_api.md)
- [Dependency Injection (DI) для DSL-роутов](15_dependency_injection.md)

## Learning path

| # | Туториал | Что даёт |
|---|---|---|
| 00 | [Getting started](00_getting_started.md) | Старт окружения, hello-world. |
| 01 | [Build first action](01_build_first_action.md) | Первый action в `ActionDispatcher`. |
| 01 | [First route](01_first_route.md) | Первый DSL-роут. |
| 02 | [First plugin](02_first_plugin.md) | Плагин с `plugin.toml` и capability. |
| 03 | [Route hot reload](03_route_hot_reload.md) | Перезагрузка роутов без рестарта. |
| 04 | [Temporal workflow](04_temporal_workflow.md) | Workflow с XOR/AND gateway, запуск через admin-API. |
| 05 | [HITL workflow](05_hitl_workflow.md) | Workflow с approval-сигналом. |
| 06 | [Streamlit dashboard](06_streamlit_dashboard.md) | Портал разработчика. |
| 07 | [RAG pipeline](07_rag_pipeline.md) | Индексация и retrieval. |
| 08 | [Outbound HTTP client](08_outbound_http_client.md) | Исходящие HTTP-вызовы с ретраями. |
| 09 | [DLQ replay](09_dlq_replay.md) | Разбор и повтор DLQ. |
| 10 | [Token budget](10_token_budget.md) | Квоты токенов на tenant. |
| 11 | [ClickHouse audit](11_clickhouse_audit.md) | Доставка audit-событий в ClickHouse. |
| 12 | [MCP server](12_mcp_server.md) | MCP-сервер проекта. |
| 13 | [Service DSL](13_service_dsl.md) | Авто-CRUD сервисов. |
| 14 | [RouteBuilder Python API](14_routebuilder_python_api.md) | Fluent API роутов. |
| 15 | [Dependency injection](15_dependency_injection.md) | DI-провайдеры и фасады. |

## Терминология

**Шаг** (step) — одна декларация в `steps[]` workflow; **этап** (stage) —
крупная фаза из нескольких шагов. В коде есть только шаги. См.
[Workflows → Терминология](../workflows/index.md#терминология).
