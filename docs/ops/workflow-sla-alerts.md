# Workflow: SLA-алерты и DLQ-поступление (волна 22, ADR-0408)

> Owner: K3 DSL+Workflow (контракт), K2/SRE (доставка правил в Prometheus).

Runbook по зависшим workflow'ам: [hitl-stuck-workflow.md](../runbooks/hitl-stuck-workflow.md).
Решение: [ADR-0408](../adr/0408-workflow-dlq-contract-and-sla-alerting.md).
Поставка правил с helm-чартом: [ADR-0440](../adr/0440-prometheus-sla-rules.md).

## Что эмитится

| Метрика | Labels | Смысл |
|---|---|---|
| `workflow_sla_compliance_total` | `level` (`none`/`soft`/`hard`) | Оценка SLA при завершении workflow'а как `succeeded`/`failed` (только при заданном бюджете времени) |
| `workflow_dlq_publish_total` | `status` (`published`/`duplicate`/`no_writer`/`error`) | Публикация исчерпанного шага в DLQ (transport `workflow`) |

Labels ограничены уровнем/статусом: `workflow_id`, `tenant_id`, `route_id`
в Prometheus-labels не попадают (cardinality + PII-политика) — детали
ищите в DLQ-записи и в логах.

Эмиссия происходит в pg-runner runner'е
(`src/backend/infrastructure/workflow/runner.py`, `_record_sla_compliance`).
Уровень определяется только временем относительно бюджета
(`elapsed >= hard_limit` → `hard`) и не зависит от статуса: workflow,
завершившийся `succeeded` с опозданием, тоже даёт `hard`.
Метрика **не** эмитится: при cancel; без бюджета времени; когда runner
падает с неожиданным исключением (`_execute_one` помечает инстанс `failed`
без оценки SLA — такое нарушение бюджета в метрике не видно). Счётчики
объявлены в `src/backend/core/observability/workflow_sla.py`.

## Порог нарушения

Бюджет времени workflow'а (SLA hard-limit) определяется так:

1. `__sla_hard_limit_s` — маркер в payload'е инстанса;
2. `__execution_timeout_s` — тот же лимит, прокинутый как
   `execution_timeout` (ADR-0396);
3. `run_timeout_s` — бюджет времени из спеки workflow'а (реестр
   workflow'ов).

Если бюджет не задан — SLA не оценивается (метрика не растёт).

Бюджет выставляется автором workflow'а в соответствии с **SLO роутов**
(`route.toml::slo`):

```toml
# routes/hello_route/route.toml
slo = { p95_ms = 500, timeout_ms = 5000 }
```

`timeout_ms` — тот же бюджет, что и `SlaPolicy.hard_limit_seconds`
(`sla:` в декларации workflow'а) и `run_timeout_s` в спеке. Soft-уровень
(`level="soft"`) используется, если soft-лимит задан явно.

Агрегированный порог — **error budget 5 %** (SLO-цель 95 %,
соответствует p95-целям роутов): доля workflow'ов, превысивших бюджет,
не должна быть выше 5 % за час. Доля поставляется recording rule
`workflow:sla_hard_breach_ratio:rate5m`; алерт на порог 5 % в поставляемый
набор не входит (опциональное правило — ниже).

## Правила Prometheus / alertmanager

Источник правды — helm-шаблон
`deploy/helm/gd-integration-tools/templates/prometheusrule.yaml`
(ADR-0440); значения `for`/`severity`/`interval` —
`deploy/helm/gd-integration-tools/values.yaml`, секция `prometheusRule`.
Ниже — тот же набор со значениями по умолчанию (для Prometheus без helm —
использовать как статический файл):

```yaml
groups:
  - name: workflow.sla
    interval: 1m
    rules:
      - record: workflow:sla_hard_breach_ratio:rate5m
        expr: |
          sum(rate(workflow_sla_compliance_total{level="hard"}[5m]))
            /
          clamp_min(sum(rate(workflow_sla_compliance_total[5m])), 0.000001)

      - alert: WorkflowSlaHardBreach
        expr: sum(rate(workflow_sla_compliance_total{level="hard"}[15m])) > 0
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Жёсткое нарушение SLA workflow"
          description: >-
            Workflow'и нарушают жёсткий SLA-бюджет (level="hard").
            Проверьте задержки внешних зависимостей и лимиты шагов.

      - alert: WorkflowSlaSoftBreach
        expr: sum(rate(workflow_sla_compliance_total{level="soft"}[30m])) > 0
        for: 30m
        labels:
          severity: info
        annotations:
          summary: "Мягкое нарушение SLA workflow"
          description: >-
            Workflow'и приближаются к SLA-бюджету (level="soft").

  - name: workflow.dlq
    interval: 1m
    rules:
      - alert: WorkflowDlqNoWriter
        expr: sum(rate(workflow_dlq_publish_total{status="no_writer"}[15m])) > 0
        for: 10m
        labels:
          severity: critical
        annotations:
          summary: "DLQ workflow недоступен"
          description: >-
            События исчерпанных шагов не попадают в DLQ (status="no_writer").
            Проверьте настройки DLQ-хранилища и права сервиса.

      - alert: WorkflowDlqPublishError
        expr: sum(rate(workflow_dlq_publish_total{status="error"}[15m])) > 0
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Ошибка публикации в DLQ"
          description: >-
            Публикация событий в DLQ завершается ошибкой (status="error").
```

Опционально (в helm-шаблон не входит) — алерт на порог 5 % из ADR-0408:

```yaml
groups:
  - name: gd_workflow_sla_error_budget
    rules:
      - alert: WorkflowSlaComplianceDegraded
        expr: >-
          sum(increase(workflow_sla_compliance_total{level="hard"}[1h]))
          / clamp_min(sum(increase(workflow_sla_compliance_total[1h])), 1) > 0.05
        for: 15m
        labels:
          severity: warning
        annotations:
          summary: "Доля SLA-нарушений workflow > 5 % (error budget)"
          description: >-
            Порог 5 % соответствует SLO-цели 95 % (error budget) из настроек
            SLO роутов. Проверьте бюджеты времени workflow'ов и маршруты,
            попавшие в DLQ (transport=workflow).
```

## Доставка правил

Правила поставляются с helm-чартом и включаются флагом
`prometheusRule.enabled` (по умолчанию `false` — chart ставится и без
Prometheus Operator CRD):

```bash
# До запуска: Secret с учётными данными (deploy/k8s/README.md, «Секреты»)
# и namespace должны существовать.
helm upgrade --install gd deploy/helm/gd-integration-tools \
  --set image.tag=sha-<commit> \
  --set prometheusRule.enabled=true
```

Проверка после включения — `docs/ops/infra-release-checklist.md` § 3.

Без helm — статический файл: скопировать YAML-блок в
`prometheus/rules/workflow-sla.yml` и подключить в `prometheus.yml`
(`rule_files`). Альтернатива — отрендерить правила через реестр
приложения (`PrometheusAlertManager`,
`src/backend/infrastructure/observability/prometheus_alerting.py`); путь
отличается от helm-набора параметрами — `interval: 30s` и `for: 5m` для
всех алертов (`render_rules_yaml`):

```python
from src.backend.infrastructure.observability.prometheus_alerting import (
    PrometheusAlertManager,
)

mgr = PrometheusAlertManager()
mgr.register_alert(
    "WorkflowSlaHardBreach",
    condition='sum(rate(workflow_sla_compliance_total{level="hard"}[15m])) > 0',
    severity="warning",
    summary="Жёсткое нарушение SLA workflow",
    description="Workflow'и нарушают жёсткий SLA-бюджет (level=\"hard\").",
)
print(mgr.render_rules_yaml())
```

## Проверка в рантайме

```bash
# 1) Метрика растёт (жёсткое нарушение бюджета):
curl -s http://<api>/metrics | grep workflow_sla_compliance_total

# 2) DLQ-записи исчерпанных шагов (transport=workflow):
curl -s "http://<api>/api/v1/admin/dlq?transport=workflow"
```

Ожидаемый вид метрики:

```
workflow_sla_compliance_total{level="none"} 42.0
workflow_sla_compliance_total{level="hard"} 3.0
workflow_dlq_publish_total{status="published"} 3.0
```

## Что делать при срабатывании

1. `WorkflowSlaHardBreach` — найти workflow'и, превысившие бюджет:
   со статусом `failed` и ошибкой `max_attempts exceeded` — по DLQ-записи
   (transport `workflow`); завершившиеся `succeeded`, но не уложившиеся в
   бюджет, — по времени инстанса (admin-API
   `/api/v1/admin/workflows/<wf_id>`). Починить первопричину шага либо
   пересмотреть бюджет.
2. `WorkflowSlaSoftBreach` — workflow'и близки к бюджету: проверить
   задержки внешних зависимостей; если workflow ждёт сигнал (HITL) — см.
   runbook [hitl-stuck-workflow.md](../runbooks/hitl-stuck-workflow.md).
3. `WorkflowDlqNoWriter` / `WorkflowDlqPublishError` — конфигурация
   DLQ (см. ADR-0408 §Открытое): writer подключается в composition root
   (`DurableWorkflowRunner(dlq_writer=...)` / `set_dlq_writer(...)`).
