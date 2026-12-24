# DSL (Domain-Specific Language)

Маршруты, шаги, шаблоны, валидация для всей интеграционной шины.

## Архитектура

```
src/backend/dsl/
├── builders/          # Fluent API (RouteBuilder, WorkflowBuilder)
│   ├── base/          # базовые миксины шагов
│   └── */             # ai_rpa, eip, transport, sources_mixin, integration_core, agent_dsl
├── engine/            # Runtime
│   ├── exchange.py    # Message envelope
│   ├── context.py     # Execution context
│   ├── versioning.py
│   ├── trace_storage.py
│   └── processors/    # процессоры шагов (agent_dsl, ai, eip, entity, rpa, db, …)
├── yaml_loader/       # YAML DSL parser
│   ├── loaders.py
│   ├── resolve.py
│   └── build.py
└── commands/          # Setup CLI
```

## Builders (fluent API)

| Builder | Описание | Mixin count |
|---|---|---|
| `RouteBuilder` | Single integration route | ~80 mixin-классов в MRO |
| `WorkflowBuilder` | Multi-step Temporal workflow | workflow_mixin |
| `AgentDSLMixin` | LangGraph agent route | orchestration + infra |

## Processors

Полный перечень шагов — `src/backend/dsl/builders/step_catalog.py`; ниже — основные группы.


| Категория | Описание | DSL-метод |
|---|---|---|
| `cdc_capture` | PostgreSQL/Oracle CDC source | `route.from_cdc_capture()` |
| `cdc_transform` | CDC event normalization | `route.cdc_transform()` |
| `eip` | Enterprise Integration Patterns | `route.aggregate()` etc. |
| `ai` | LLM, RAG, RLM | `route.call_llm()`, `route.rag_query()` |
| `data_query` | SQL queries | `route.db_query()`, `route.db_query_external()` |
| `data_store` | CRUD operations | `route.crud_*()` |
| `converters` | Format conversion | `route.convert()` |
| `messaging` | MQ/MQTT/WebSocket | `route.to_eventbus()` |
| `notify` | Email/Telegram/Push | `route.notify()` |
| `control_flow` | Choice/Saga/LRA | `route.choice()` etc. |
| `saga_lra` | Saga compensations | saga_mixin |
| `agent_dsl` | LangGraph agents | agent_dsl_mixin |
| `batch` | Batch processing | batch.py |
| `dask_compute` | Dask distributed | dask_mixin |
| `streaming_llm` | LLM streaming | streaming_mixin |
| `calendar_ics` | Calendar integration | calendar_ics |

## Пример

```python
route = (
    RouteBuilder
    .from_cdc_capture("orders.changes", profile="prod", tables=["orders"])
    .cdc_transform(operations=["INSERT", "UPDATE"], project=["id", "table", "operation"])
    .to_eventbus("domain.orders")
    .cache(key_fn=lambda ex: f"orders:{ex.in_message.body['id']}", ttl=60)
    .log(level="info", message="Order ${properties.action} processed")
    .audit(action="order.processed", metadata_from="properties.action_result")
    .dispatch_action("analytics.process_changes")
    .build()
)
```

> **Cycle 169 (DSL_AUDIT_CACHE_LOGGING_2026-10-20):**
>
> - `.cache(key_fn, ttl=60)` → :class:`CacheProcessor`
>   (`dsl/engine/processors/ai/cache_processor.py`) — Redis-backed с TTL.
>   ⚠️ НЕ оборачивается в `TenantCacheBackend` (cycle 170+ TODO); для
>   multi-tenant deployment используйте собственную key_fn с tenant-prefix.
> - `.log(level, message="...")` (cycle 169) — поддерживает
>   `${body.x}` / `${properties.foo}` / `${result.bar}` / `${header.X-Foo}`
>   интерполяцию через `_resolve` helper.
> - `.audit(action, metadata_from=...)` → :class:`AuditProcessor` —
>   immutable audit log (HMAC-chained).
> - ⚠️ `policy.cache(ttl_seconds, key, backend)` — это
>   `PolicyMarkerProcessor`, **не** реальный cache (no-op). Для реального
>   cache используйте `.cache(key_fn=..., ttl=...)`.

## Validation

Pydantic-based через `BaseProcessor.to_spec()`. All processors implement `to_spec()` per S164 W22 contract.

## См. также

- [ADRs](../adr/) — Architecture decisions
- [Index](../index.md) — Project overview
- [ARCHITECTURE](../ARCHITECTURE.md) — Layer map