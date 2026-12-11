# Workflows

Temporal (production) + LiteTemporalBackend (dev_light).

## Терминология {#терминология}

* **Шаг** (step) — **основной термин**. Шаг — одна декларация в `steps[]`
  workflow: `type: activity`, `type: saga`, `type: wait_signal`,
  `type: sleep`, `type: pause`, `type: resume` и т.д. У шага есть
  собственные `timeout_s`, `retry_policy`, `output_key`; шаг — единица
  исполнения, retry и step-level события (`step_started` /
  `step_finished` / `step_failed`).
* **Этап** (stage) — **крупная фаза** workflow, объединяющая несколько
  шагов (например, «этап скоринга» = `activity` + `activity` + `saga`).
  Этап — понятийная надстройка для текста и имён шагов; **отдельной
  сущности в коде этапа нет**: в декларации нет поля `stage`, в union
  `WorkflowStep` типа `stage` не существует.

В YAML и в Python-builder используется только «шаг» (`steps[]`); слово
«этап» появляется только в описаниях крупных фаз. Смешение терминов
«step»/«stage» в runbook'ах и туториалах — дефект документации, а не
API.

## Архитектура

Workflow-подсистема разложена по четырём слоям (каталога `workflows/` на
уровне `src/backend/` **не существует**):

```
src/backend/core/workflow/            # протоколы backend'а, компенсации, fake-backend
├── backend.py                        # WorkflowBackend (Protocol)
├── compensation.py                   # saga-компенсации
└── fake_backend.py                   # in-memory backend для тестов

src/backend/dsl/workflow/              # декларации, builder, компиляция
├── builder/                          # WorkflowBuilder (fluent API)
├── spec/                             # WorkflowDeclaration + union шагов (14 типов)
│   ├── activity_declarations.py      # activity / call_function / saga / pause / resume / wait_signal / sleep
│   ├── advanced_declarations.py      # sensor / agent / reflect / checkpoint / guardrail / escalate
│   └── workflow.py                   # WorkflowStep (discriminator = "type")
├── compiler/                         # emitter, activity_bridge, gateways
│   ├── emitter.py                    # WorkflowDeclaration → Temporal @workflow.defn
│   ├── activity_bridge.py            # обёртка activity + capability-guard
│   └── gateways.py                   # runtime-компиляторы XOR/AND/OR
├── gateways.py                       # BranchSpec / GatewaySpec
├── yaml_io.py                        # load_workflow_from_yaml / to_yaml
└── ...                               # launcher, orchestrator, versioning, visualize, dryrun

src/backend/infrastructure/workflow/  # бэкенды исполнения + реестр
├── temporal_backend.py               # production Temporal
├── lite_temporal_backend.py          # dev_light (in-process)
├── pg_runner_backend.py              # durable-runner на Postgres
├── registry.py                       # workflow_registry (descriptor + route_id)
├── executor/, pg_runner_internals/   # исполнение шагов и работа с event log
├── middlewares/                      # step_audit (не подключён — см. «Не реализовано»)
└── worker.py, temporal_worker_runtime.py, versioning/

src/backend/services/workflows/       # прикладные сервисы поверх workflow
├── facade.py                         # WorkflowFacade (сигналы, запуск, отмена)
├── hitl_service.py                   # pending-сигналы HITL
├── hitl_signal_store.py              # хранилище сигналов (in-memory / Redis)
├── sla_alerting.py                   # оценка SLA (evaluate_sla); трекер удалён (ADR-0403)
└── saga_history.py                   # timeline saga-компенсаций
```

Подробная карта — [Workflow-архитектура](../architecture/workflow_architecture.md).

## DSL

Запуск workflow из DSL-роута (`RouteBuilder.invoke_workflow`):

```python
from src.backend.dsl.builders import RouteBuilder

route = (
    RouteBuilder("credit_check_flow")
    .invoke_workflow(
        "credit_check.full",
        mode="async-api",
        args={"applicant_id": "${body.applicant_id}"},
        namespace="default",
        task_queue="default",
        result_property="workflow_result",
        invocation_id_property="invocation_id",
        reply_timeout_seconds=60.0,
    )
    .build()
)
```

Сигнатура `invoke_workflow` (см.
`src/backend/dsl/builders/integration_core/workflow_mixin.py`):

| Параметр | По умолчанию | Назначение |
|---|---|---|
| `name` | — | Логическое имя workflow (обязательный позиционный). |
| `mode` | `"async-api"` | `"sync"` / `"async-api"` / `"async-reply"`. |
| `args` | `None` | Аргументы запуска; `None` → `in_message.body`. |
| `namespace` | `"default"` | Temporal namespace. |
| `task_queue` | `"default"` | Temporal task queue. |
| `result_property` | `"workflow_result"` | Куда писать результат/handle. |
| `invocation_id_property` | `"invocation_id"` | Куда писать `workflow_id`. |
| `reply_timeout_seconds` | `60.0` | Таймаут для `mode="async-reply"`. |
| `version` | `None` | SemVer-диапазон (например `">=1.0,<2.0"`). |

Параметров `wait` и `timeout` у метода **нет** — ожидание реализуется
через `mode` и `reply_timeout_seconds`.

## Декларация workflow

Python-builder (шаги = `ActivityDeclaration`; у `BranchSpec` обязателен
`name`):

```python
from src.backend.dsl.workflow.builder import WorkflowBuilder
from src.backend.dsl.workflow.gateways import BranchSpec
from src.backend.dsl.workflow.spec import ActivityDeclaration

wf = (
    WorkflowBuilder("credit_decision")
    .default_timeout(120.0)
    .activity("fetch_credit_score", args={"applicant_id": "${{ applicant_id }}"})
    .gateway_xor(
        BranchSpec(
            name="high",
            condition="score >= 700",
            steps=[ActivityDeclaration(name="approve_loan")],
        ),
        BranchSpec(
            name="low",
            condition="score < 700",
            steps=[ActivityDeclaration(name="reject_loan")],
        ),
    )
    .activity("send_notification")
    .build()
)
```

YAML (discriminator шага — поле `type`; в union `WorkflowStep` 14 типов,
`gateway` среди них **нет** — gateway кодируется как activity с
`args.gateway`):

```yaml
name: credit_decision
version: "1.0"
default_timeout_s: 120
steps:
  - type: activity
    name: fetch_credit_score
    args:
      applicant_id: "${{ applicant_id }}"
    timeout_s: 30
  - type: activity
    name: __gateway__xor_0
    args:
      gateway:
        kind: xor
        branches:
          - name: high
            condition: "score >= 700"
            steps:
              - type: activity
                name: approve_loan
          - name: low
            condition: "score < 700"
            steps:
              - type: activity
                name: reject_loan
  - type: activity
    name: send_notification
```

Поддерживаемые типы шагов (`type`): `activity`, `call_function`, `saga`,
`wait_signal`, `sleep`, `pause`, `resume`, `sensor`, `agent_invoke`,
`reflect`, `checkpoint`, `guardrail`, `escalate`, `continue_as_new`.

Шаг `call_function` — прямой вызов module-level функции `module:fn`
(без обёртки в `ActionHandlerRegistry`); в YAML у него поле `ref`
вместо `name`. Если в шаге `type: activity` указать `name` вида
`module:fn`, декларация нормализуется в `type: call_function` — поэтому
`required_capabilities` у таких шагов недоступны (у `call_function` нет
такого поля).

Плейсхолдеры в `args` пишутся в DSL-форме `"${{ <path> }}"` (как в
`extensions/credit_pipeline/workflows/credit_assessment.workflow.yaml`);
формы `"${...}"` — это placeholder'ы уровня RouteBuilder, не workflow-DSL.

## Capability-гейт workflow-активити

Шаг `activity` может объявить требуемые capability:

```yaml
steps:
  - type: activity
    name: fetch_credit_score
    required_capabilities: ["net.outbound"]
```

`required_capabilities` (поле `ActivityDeclaration`) проверяется в
`src/backend/dsl/workflow/compiler/activity_bridge.py`: активность
оборачивается в `capability_guarded_activity(...)` **до** регистрации в
Temporal, поэтому отказ происходит fail-closed с
`CapabilityDeniedError` до вызова activity. Если runtime-контекст
плагина недоступен — тоже deny (fail-closed).

Namespace для проверки определяет runtime-резолвер ADR-0366: `route_id`
роута → fallback `"core"` (baseline) → fail-closed DENY. В prod/staging
гейт включён, core-baseline выключен — см.
[Capability runtime](../explanation/capability_runtime.md).

## Схема состояний {#схема-состояний}

Статусы инстанса — `WorkflowStatus`
(`src/backend/core/domain/models/workflow_instance.py`):

| Статус | Значение | Что означает |
|---|---|---|
| `pending` | создан | Инстанс создан, первый шаг ещё не начат (worker не подхватил). |
| `running` | выполняется | Workflow активно исполняется worker'ом. |
| `paused` | приостановлен | Ждёт внешнего события / таймера (`wait_signal`, `pause`). |
| `succeeded` | успешно | Терминальный успешный статус. |
| `failed` | ошибка | Терминальный статус: все retry исчерпаны. |
| `cancelling` | отменяется | Получен сигнал cancel, идёт graceful stop. |
| `cancelled` | отменён | Терминальный статус после отмены. |
| `compensating` | компенсация | Выполняются Saga-компенсации отката. |

Переходы:

```
pending ──► running ──► succeeded
              │  │
              │  ├──► failed
              │  ├──► paused ──► running
              │  └──► cancelling ──► cancelled
              └──► compensating ──► failed | cancelled
```

Наблюдаемость статусов различается по слоям (важно при разборе инстанса):

* `workflow_instances.status` (PG-enum) хранит **instance-level** статус:
  `pending | running | paused | succeeded | failed | cancelling | cancelled`.
  Pg-runner пишет в него `update_status(...)` при переходах;
  `compensating` в эту колонку **не пишется**.
* `compensating` наблюдаем в двух других местах: (а) в **materialized
  state** (`WorkflowState.replay` переводит состояние в `compensating` по
  событию `compensated` — это то, что попадает в `snapshot_state`), и
  (б) в `workflow_state.state` (таблица saga-состояний, литералы
  `running | completed | compensating | rolled_back`) — её читает
  `compensating-driver`, который доигрывает зависшие компенсации.
* `WorkflowStatus` (`src/backend/core/domain/models/workflow_instance.py`)
  содержит `compensating`, поэтому он валиден в фильтре admin-API
  (`GET /api/v1/admin/workflows?status=compensating`), но инстанс в этом
  статусе в PG-таблице не появляется.

Инстанс и его события хранятся в Postgres: `workflow_instances`
(header) и `workflow_events` (append-only event log, `seq` +
`step_name` + `event_type`). Типы событий —
`src/backend/core/domain/models/workflow_event.py`: instance-level
(`created`, `paused`, `resumed`, `cancelled`, `snapshotted`),
step-level (`step_started`, `step_finished`, `step_failed`,
`branch_taken`, `compensated`) и `signal_received`.

## Event log и пагинация (ADR-0398)

Event log растёт линейно по числу шагов, сигналов и ретраев, поэтому он
читается **постранично** по cursor'у `seq`:

* admin-API: `GET /api/v1/admin/workflows/<instance_id>/events?after_seq=<N>&limit=<M>`
  — `after_seq` — нижняя граница `seq` (cursor), `limit` — размер страницы
  (1…1000, по умолчанию 100). Следующая страница — от `seq` последнего
  события предыдущей.
* Внутреннее чтение runner'а (`DurableWorkflowRunner._read_all_events`)
  использует тот же cursor с размером страницы `event_page_size`
  (`RunnerConfig`, по умолчанию 1000) и читает **до конца лога**.

До ADR-0398 runner читал лог одним SELECT'ом с `LIMIT 1000`: при более
длинном логе replay находил последний `snapshotted` только в пределах
первой тысячи событий, состояние откатывалось к старому snapshot'у, а уже
выполненные шаги исполнялись повторно (дубли эффектов). Теперь длинные
workflow корректно восстанавливаются.

> Цена: лог инстанса держится в памяти целиком (потолок — десятки тысяч
> событий на инстанс; апгрейд при необходимости — стриминг fold'а прямо
> в SQL).

## `sub_flow` в pg-runner — fail-fast (ADR-0398)

Шаг `sub_flow` требует внешнего оркестратора (Temporal): pg-runner не
умеет создавать дочерний workflow-инстанс и получать событие
`sub_completed`. Поэтому в pg-runner шаг завершается **терминальным
FAILED** с событием `step_failed` и причиной:

* `sub_flow_unsupported` — spawn дочернего workflow в pg-runner не
  поддерживается, используйте `TemporalWorkflowBackend`;
* `missing_workflow_name` — в шаге не задан `workflow_name`.

Раньше шаг только эмитил событие `sub_spawned` (без `child_workflow_id`),
родитель навсегда оставался в статусе `running`, а шаг переисполнялся на
каждом backup-poll (30 с) без какого-либо продвижения. Теперь оператор
видит причину в event log'е, а workflow не «висит» и не дублирует эффекты.

> В DSL-декларациях (`WorkflowStep`) тип `sub_flow` **не входит** в union
> 14 типов — шаг адресуется только внутренним executor'ом pg-runner'а.
> Workflow-в-workflow на уровне DSL делается через
> `RouteBuilder.sub_workflow(...)` (`mode="async-api"`).

## Retry-бюджет и admin-retry (ADR-0398)

Счётчик падений живёт в event log'е: номер следующей попытки —
`attempts + 1`, а исчерпание бюджета (`max_attempts`) переводит workflow
в терминальный `failed`. Поэтому «просто перезапустить» упавший workflow
через admin-API было нельзя: счётчик оставался, и следующая попытка
сразу превышала `max_attempts` — workflow падал again, не выполнив ни
одного шага.

`POST /api/v1/admin/workflows/<instance_id>/retry` теперь пишет в event log
событие `resumed` с payload `{"reason": "admin_retry", "attempts_reset":
true}` **перед** переводом инстанса в `pending`; при replay этого события
`WorkflowState` обнуляет `attempts`. Один новый тип события не
вводился: `workflow_events.event_type` — нативный PG-enum, добавление
значения потребовало бы Alembic-миграции.

Терминальные статусы (`succeeded` / `cancelled`) admin-retry отвергает
(409).

## Результаты `for_each` (ADR-0398)

Шаг `for_each` клал в exchange только значения **последнего** элемента
(`final_body.update(r)` в цикле): для трёх item'ов оставалось
`{'current_item': 3, 'out': 'A'}`. Теперь per-item результаты
собираются отдельно и кладутся в exchange под ключом
**`for_each_results`** (список), а в `step_finished`-payload попадают
и в `exchange_snapshot` — то есть переживают шаг и сохраняются в
snapshot'е. Контракт `out` не сломан: последнее значение по-прежнему
видно в exchange.

## Метрики (ADR-0399)

Pg-runner эмитит OTel-метрики (meter `gd.workflow`) через
`src/backend/infrastructure/observability/otel/setup.py`:

| Метрика | Тип | Смысл |
|---|---|---|
| `workflow.step_duration` | histogram | Длительность шага (ms). |
| `workflow.step_retries` | counter | Число ретраев шага. |
| `workflow.compensation_total` | counter | Выполненные компенсации (событие `compensated`). |
| `workflow.status` | counter | Переходы в `succeeded` / `failed` / `paused` / `cancelled`. |

Recorders best-effort: отсутствие OTel SDK не ломает исполнение.

## Как отладить {#как-отладить}

Admin-API (`/api/v1/admin/workflows/...`) требует admin-роль
(operator / super_admin).

```bash
# 1. Список инстансов с фильтром по статусу
curl -s "http://localhost:8000/api/v1/admin/workflows?status=running&limit=50"

# 2. Детали инстанса: header + snapshot + полный event log
curl -s "http://localhost:8000/api/v1/admin/workflows/<instance_id>"

# 3. Пагинированный event log (длинные workflow)
curl -s "http://localhost:8000/api/v1/admin/workflows/<instance_id>/events?after_seq=0&limit=100"

# 4. Форсированный retry упавшего workflow (202 Accepted)
curl -s -X POST "http://localhost:8000/api/v1/admin/workflows/<instance_id>/retry"

# 5. Graceful cancel (202 Accepted, тело опционально)
curl -s -X POST "http://localhost:8000/api/v1/admin/workflows/<instance_id>/cancel" \
  -H "Content-Type: application/json" \
  -d '{"reason": "operator escalation"}'

# 6. Возобновить paused workflow (202 Accepted)
curl -s -X POST "http://localhost:8000/api/v1/admin/workflows/<instance_id>/resume"

# 7. Timeline saga-компенсаций
curl -s "http://localhost:8000/api/v1/admin/workflows/<workflow_id>/saga-history?limit=50"

# 8. Запуск workflow по имени (wait=false → 202 Accepted + instance_id)
curl -s -X POST "http://localhost:8000/api/v1/admin/workflows/trigger/credit_decision" \
  -H "Content-Type: application/json" \
  -d '{"applicant_id": "applicant-42"}'

# 9. Тот же запуск с ожиданием терминального статуса (timeout_s: 1..600)
curl -s -X POST \
  "http://localhost:8000/api/v1/admin/workflows/trigger/credit_decision?wait=true&timeout_s=60" \
  -H "Content-Type: application/json" \
  -d '{"applicant_id": "applicant-42"}'
```

Ответ `trigger` — `WorkflowInstanceRef`: `id`, `workflow_name`,
`status` (один из восьми статусов выше), `created_at`, `result`
(только при `wait=true` и успехе), `error`.

Важно: `/api/v1/invocations` — **не** API запуска workflow. Он требует
тело `{"action": ..., "payload": {...}, "mode": ...}` и отвечает
`status` из набора `ok | accepted | error`. Эти статусы — не статусы
workflow; для workflow используйте admin-API (см. выше).

## Режимы

- **Production**: Temporal.io cluster
- **dev_light**: LiteTemporalBackend (in-process)
- **Durable runner**: `pg_runner_backend.py` — исполнение поверх Postgres

## Возможности

- HITL (Human-in-the-loop) signals — `wait_signal`, `services/workflows/hitl_service.py`
- Saga compensations (LRA pattern) — `type: saga`
- Subworkflows — `RouteBuilder.sub_workflow(...)` (`mode="async-api"`)
- Pause/resume/continue — `type: pause` / `type: resume` / `type: continue_as_new`
- Failure recovery — `retry_policy`, admin-API `retry`
- Retry policies (exponential backoff) — `spec/policies.py`
- Async, parallel, sequential — `mode`, `gateway_and` / `gateway_xor` / `gateway_or`

## Не реализовано {#не-реализовано}

* SLA-эскалация **не реализована** (ADR-0403): исполнитель трекинга
  (`SlaTracker`) и протокол диспетчера (`SlaAlertDispatcher`) удалены как
  мёртвый код — они не инстанцировались нигде в `src/`, поэтому эскалация
  по `soft_limit_seconds` / `hard_limit_seconds` в рантайме не
  работала. Вместо эскалации — метрика `workflow_sla_compliance_total`
  (ADR-0408: pg-runner эмитит её на завершениях succeeded/failed при
  наличии бюджета времени) и поставляемые с helm-чартом Prometheus-правила
  (`prometheusrule.yaml`; `prometheusRule.enabled` по умолчанию `false`).
  Чистая оценка SLA — `evaluate_sla` (вызовов в `src/` нет).
  `WorkflowFacade` больше не принимает `sla_tracker` (остался
  `sla_resolver` — SLA hard-limit как бюджет времени), а сам фасад в `src/`
  пока не создаётся: production-путь старта workflow идёт напрямую через
  `WorkflowBackend`. **GAP-WF-4.5** закрыт в коде; остаток — включить
  правила алертинга в окружении.
* `escalate` (`type: escalate`) и downstream-эскалация — объявлены в
  union шагов, но отдельного исполнителя эскалации в проде нет.
* Audit-события **по шагам** эмитит pg-runner (ADR-0414):
  `emit_step_audit` (`pg_runner_internals/step_audit.py`) отправляет
  `workflow.step.started` и `.succeeded` / `.failed` / `.cancelled` в
  unified audit-service (`core.audit.facade.emit_audit`) — только
  метаданные, без значений данных шага; гейт — декларация роутом
  capability `audit.write` (без декларации событий нет). Побочный
  ClickHouse-путь не подключён: `StepAuditMiddleware`
  (`src/backend/infrastructure/workflow/middlewares/step_audit.py`,
  таблица `workflow_step_log`) нигде не инстанцируется — флаг
  `feature_flags.workflow_step_log_enabled` на это не влияет.
  Instance-level event log (`workflow_events`) работает независимо.

Owner-задачи из этого списка закрыты в коде (GAP-WF-4.5 — метрика и
правила, step-level audit — ADR-0414); остаток за владельцем окружения —
включить `prometheusRule.enabled`. Точные идентификаторы — в
`docs/roadmap/PROD_READINESS_GAPS.md`, сводка — в
[OWNER_TASKS.md](../roadmap/OWNER_TASKS.md).

> **DLQ и replay.** Runbook'а `docs/runbooks/dlq-replay.md` относится к
> **messaging** (Kafka/RabbitMQ/NATS/Inbox, admin-API `/api/v1/admin/dlq/*`,
> метрика `dlq_depth` по транспортам). Workflow в DLQ **не** попадает:
> `workflow_events` — append-only event log инстанса, а не очередь
> недоставленных сообщений. У workflow нет собственного DLQ; «DLQ-паттерн»
> в компенсациях — это WARNING-лог + audit-событие, то есть сигнал без
> потери данных, но **не** очередь для переигровки. Temporal-совместимый
> `replay()` в pg-runner не реализован (`NotImplementedError`, deprecated).
>
> **Что происходит при исчерпании попыток шага** (ADR-0403): retry-бюджет
> исчерпан → терминальный `WorkflowStatus.failed` + метрика
> `record_workflow_status` + текст ошибки в `workflow_instances.error`;
> компенсации уже выполненных forward-шагов выполняются (ADR-0396).
> Записи в DLQ и переигровки шага нет — DLQ для workflow не реализована
> (owner-задача, ADR-0403 §Открытое; `docs/runbooks/dlq-replay.md` —
> про messaging-DLQ).

## См. также

- [DSL](../dsl/index.md)
- [Workflow-архитектура](../architecture/workflow_architecture.md)
- [Worker Versioning](worker-versioning.md)
- [Runbook: HITL stuck workflow](../runbooks/hitl-stuck-workflow.md)
- [Owner-задачи и известные ограничения](../roadmap/OWNER_TASKS.md)
- [Tutorial 04 — Temporal workflow](../tutorials/04_temporal_workflow.md)
