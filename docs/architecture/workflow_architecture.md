# Workflow-архитектура

> Канон: [Workflows](../workflows/index.md) — пользовательский контракт.
> Здесь — карта модулей и границы слоёв. Общая карта репозитория:
> [Canonical Module Map](canonical-module-map.md).

## Слои

Workflow-подсистема разложена по четырём слоям. Каталога
`workflows/` на уровне `src/backend/` **не существует** — это была
ошибка ранней документации.

| Слой | Каталог | Что внутри | Публичный вход |
|---|---|---|---|
| Контракты | `src/backend/core/workflow/` | `WorkflowBackend` (Protocol), saga-компенсации, fake-backend | `from src.backend.core.workflow import ...` |
| Runtime / DSL | `src/backend/dsl/workflow/` | декларации, builder, компиляция в Temporal, gateway'и | `WorkflowBuilder`, `load_workflow_from_yaml` |
| Бэкенды | `src/backend/infrastructure/workflow/` | Temporal, LiteTemporal, PG-runner, реестр, worker'ы | `workflow_registry`, `TemporalWorkerPool` (через DI-facade) |
| Прикладные сервисы | `src/backend/services/workflows/` | HITL, SLA-alerting, saga-history, cost-estimator | `HitlService` и т.п. |

Правило слоёв то же, что и в остальном проекте: `core` не импортирует
`infrastructure` напрямую; наружу бэкенды отдаются через
`core/di/providers/workflow.py` (`get_workflow_provider()`).

## Runtime / DSL — `src/backend/dsl/workflow/`

| Модуль | Роль |
|---|---|
| `spec/workflow.py` | `WorkflowDeclaration` + union `WorkflowStep` (14 типов, discriminator — поле `type`). |
| `spec/activity_declarations.py` | `activity`, `call_function`, `saga`, `pause`, `resume`, `wait_signal`, `sleep`; поле `required_capabilities` (у `activity`). |
| `spec/advanced_declarations.py` | `sensor`, `agent_invoke`, `reflect`, `checkpoint`, `guardrail`, `escalate`, `continue_as_new`. |
| `spec/policies.py` | `RetryPolicy`, `SlaPolicy`, `MemoryScope`. |
| `builder/` | Fluent `WorkflowBuilder` (activity, gateway_xor/and/or, wait_for_signal, pause/resume, saga, sla, reflect/checkpoint/guardrail/escalate). |
| `compiler/emitter.py` | `WorkflowDeclaration` → Temporal `@workflow.defn`-класс. |
| `compiler/activity_bridge.py` | Регистрация activity + capability-guard (`required_capabilities`). |
| `compiler/gateways.py` | Runtime-компиляторы XOR / AND / OR. |
| `gateways.py` | `BranchSpec` / `GatewaySpec` / `GatewayCompiler`. |
| `yaml_io.py` | `load_workflow_from_yaml` / `to_yaml` / `diff`. |

Gateway в YAML не является отдельным типом шага: union содержит 14
типов, `gateway` среди них нет. Gateway кодируется как шаг
`type: activity` с `args.gateway` (`kind` + `branches`) — это делает
BPMN-импортёр и Python-builder (`gateway_xor`/`gateway_and`/`gateway_or`).

## Бэкенды — `src/backend/infrastructure/workflow/`

| Модуль | Роль |
|---|---|
| `temporal_backend.py` | Production: Temporal.io cluster. |
| `lite_temporal_backend.py` | dev_light: in-process, без внешнего сервиса. |
| `pg_runner_backend.py` | Durable-runner поверх Postgres (`workflow_instances` + `workflow_events`). |
| `registry.py` | `workflow_registry`: `WorkflowDescriptor` + связка `workflow_name → route_id`. |
| `worker.py`, `temporal_worker_runtime.py` | Temporal-worker и его runtime. |
| `executor/`, `pg_runner_internals/` | Исполнение шагов и работа с event log. |
| `versioning/` | Worker Versioning (BuildID pinning). |
| `outbox_worker.py`, `compensating_driver.py`, `saga_state.py` | Outbox, saga-компенсации. |

## Прикладные сервисы — `src/backend/services/workflows/`

| Модуль | Роль |
|---|---|
| `hitl_service.py` + `hitl_signal_store*.py` | Pending-сигналы HITL (in-memory / Redis), resolve, pub/sub. |
| `facade.py` | `WorkflowFacade` — запуск/сигнал/отмена workflow. |
| `sla_alerting.py` | `SlaBreachRecord`, чистая оценка `evaluate_sla` (вызовов в `src/` нет); `SlaTracker` удалён (ADR-0403). |
| `saga_history.py` | Timeline saga-компенсаций для admin-API. |
| `cost_estimator.py`, `template_registry.py` | Оценка стоимости и шаблоны workflow. |

## Персистентность

| Таблица | Назначение |
|---|---|
| `workflow_instances` | Header инстанса: `status`, `current_version`, `last_event_seq`, `snapshot_state`, `input_payload`. |
| `workflow_events` | Append-only event log: `seq`, `event_type`, `step_name`, `payload`, `occurred_at`. |

Статусы инстанса — `WorkflowStatus`
(`src/backend/core/domain/models/workflow_instance.py`): `pending`,
`running`, `paused`, `succeeded`, `failed`, `cancelling`, `cancelled`,
`compensating`. Полная схема переходов — в
[Workflows → Схема состояний](../workflows/index.md#схема-состояний).

## Точки входа

| Точка | Что делает |
|---|---|
| `POST /api/v1/admin/workflows/trigger/{workflow_name}` | Запуск workflow по имени (с опциональным `wait`/`timeout_s`). |
| `GET /api/v1/admin/workflows/{instance_id}` | Header + snapshot + event log. |
| `GET /api/v1/admin/workflows/{instance_id}/events` | Пагинированный event log. |
| `POST /api/v1/admin/workflows/{instance_id}/retry|cancel|resume` | Управление жизненным циклом инстанса. |
| `GET /api/v1/admin/workflows/{workflow_id}/saga-history` | Timeline saga-компенсаций. |
| `POST /api/v1/hitl/{signal_id}/resolve` | Разрешение HITL-сигнала. |
| `RouteBuilder.invoke_workflow(...)` | Запуск workflow из DSL-роута. |

## Не реализовано (owner-задачи)

* SLA-эскалация (email/Slack) — `SlaTracker` удалён как мёртвый код
  (ADR-0403); вместо неё метрика `workflow_sla_compliance_total`
  (ADR-0408) и Prometheus-правила helm-чарта (`prometheusRule.enabled`, по
  умолчанию `false`). Остаток — включить правила в окружении.
  GAP-WF-4.5 закрыт в коде.
* Step-level audit в ClickHouse — таблица `workflow_step_log` не
  заполняется: `StepAuditMiddleware`
  (`infrastructure/workflow/middlewares/step_audit.py`) нигде не
  инстанцируется. Сами события шагов эмитятся pg-runner'ом
  (`pg_runner_internals/step_audit.py`, `emit_step_audit`, ADR-0414) в
  unified audit-service — `workflow.step.started` / `.succeeded` /
  `.failed` / `.cancelled`, только метаданные, при декларации роутом
  capability `audit.write`. Instance-level event log (`workflow_events`)
  работает независимо.
* `escalate` (`type: escalate`) — объявлен в union шагов, но отдельного
  исполнителя эскалации нет.

## См. также

* [Workflows](../workflows/index.md) — DSL, схема состояний, «как отладить».
* [Worker Versioning](../workflows/worker-versioning.md).
* [Tutorial 04 — Temporal workflow](../tutorials/04_temporal_workflow.md).
* [Runbook: HITL stuck workflow](../runbooks/hitl-stuck-workflow.md).
