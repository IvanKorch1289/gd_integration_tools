# Развёртывание в Kubernetes — `gd-integration-tools`

Два пути:

* **Helm-чарт** `deploy/helm/gd-integration-tools/` — production;
* **raw-манифесты** `deploy/k8s/` — dev/staging: применяются по одному через
  `kubectl apply`, тег образа подставляется через `envsubst`.

Чарт проверяется офлайн: `tests/unit/deploy/test_deploy_launch.py` и реальный
`helm lint` / `helm template` в CI (`.github/workflows/lint.yml`). На кластере
ни чарт, ни raw-манифесты ещё не запускались — первый запуск на стенде
обязателен до production.

## Helm-чарт

```bash
helm upgrade --install gd deploy/helm/gd-integration-tools \
  --namespace gd-integration --create-namespace \
  --set image.tag=sha-<commit> \
  -f values-env.yaml
```

Что обязательно задаёт оператор:

| Значение | Зачем |
|---|---|
| `image.tag` | Тег опубликованного образа (`sha-<commit>` из `image.yml`). Без него рендер падает с подсказкой. |
| `secrets.*` | При `secrets.allowPlaceholders=false` (по умолчанию) рендер требует реальные значения — передавать из хранилища секретов, не коммитить. |
| `app.env.*` | Адреса PostgreSQL, Redis, Temporal, Vault, OTLP — по составу стенда. |
| `networkPolicy.*` | см. ниже. |

Основные переключатели (все читаются шаблонами; полный список — `values.yaml`):

| Ключ | По умолчанию | Действие |
|---|---|---|
| `app.env.APP_PROFILE` | `prod` | Профиль приложения. Для стендов — `staging`/`dev`. |
| `networkPolicy.enabled` | `true` | Политика для подов приложения и воркера. |
| `networkPolicy.egressPorts` | 5432, 6379, 7233, 8200, 4317 | TCP-порты инфраструктуры в любом namespace. Список заменяется целиком. |
| `networkPolicy.externalHttps` | `true` | Внешние HTTPS-вызовы; частные диапазоны и metadata-эндпоинт исключены. |
| `networkPolicy.probeSourceCIDRs` | `[]` | Pod CIDR'ы узлов для HTTP-проб kubelet (нужно на Calico, не нужно на Cilium). |
| `networkPolicy.egressCidrs` | `[]` | CIDR'ы вне кластера с теми же портами (управляемая БД в VPC). |
| `ingress.enabled` / `ingress.tls.clusterIssuer` | `true` / `letsencrypt-prod` | Ingress и ClusterIssuer cert-manager. |
| `pdb.enabled` | `true` | Отдельные бюджеты приложения и воркера. |
| `hpa.app.enabled` / `hpa.worker.enabled` | `true` / `true` | Автоскейлинг; при включённом HPA `replicas` рендерится только на install. |
| `migration.enabled` | `true` | Job миграций как hook `pre-upgrade`, ограничен `migration.timeout`. |
| `app.serviceAccount.create` | `false` | `false` — ServiceAccount создаёт оператор заранее. |
| `app.extraEnv` | `{}` | Дополнительные non-secret переменные в ConfigMap (пример — `values-sentinel.example.yaml`). |
| `serviceMonitor.enabled` / `prometheusRule.enabled` | `true` / `false` | Scrape метрик приложения и воркера, алерты SLA/DLQ. |

Особенности:

* **Миграции на первом install.** Hook срабатывает только на `pre-upgrade`;
  перед первым запуском выполните миграции вручную (`deploy/k8s/jobs/migration.yaml`
  или `alembic upgrade head`).
* **Namespace** помечен `helm.sh/resource-policy: keep` — `helm uninstall` его
  не удалит.
* **ServiceAccount.** Если релиз уже установлен со старым чартом, первый
  upgrade делайте с `--set app.serviceAccount.create=true`.
* **Логи** — stdout в JSON; `kubectl logs` для подов `component=app` и
  `component=worker`.
* **Воркер**: сервер проб и метрик — порт `worker.probesPort` (9100),
  `/readyz`, `/healthz`, `/metrics`.

## Raw-манифесты (dev/staging)

| Файл | Назначение |
|---|---|
| `namespace.yaml` | Namespace `gd-integration` с pod-security: restricted |
| `configmap.yaml` | Non-secret env: DB/Redis/Temporal hosts, OTEL, sidecar'ы, feature-flags; профиль — `staging` |
| `secret.yaml` | Secret с плейсхолдерами — заменить до применения |
| `deployment-app.yaml` | FastAPI app — 3 реплики, RollingUpdate, пробы, securityContext |
| `deployment-worker.yaml` | Воркер workflow — 2 реплики, graceful drain 300 с, сервер проб на 9100 |
| `service.yaml` | ClusterIP `gd-app` и headless `temporal-worker-metrics` (9100) |
| `ingress.yaml` | TLS + ModSecurity OWASP CRS через nginx-ingress |
| `networkpolicy.yaml` | Default-deny для подов приложения и воркера, DNS, Prometheus, egress к инфраструктуре |
| `pdb.yaml` | PodDisruptionBudget minAvailable=1 для app и worker |
| `hpa-app.yaml` | HPA для app (CPU 70% + memory 80%) |
| `temporal-worker-hpa.yaml` | HPA для worker (внешняя метрика `temporal_task_queue_depth`) |
| `jobs/migration.yaml` | Alembic Job с ожиданием PostgreSQL |

```bash
# Тег опубликованного образа (sha-<commit> из image.yml)
export GD_IMAGE="ghcr.io/ivankorch1289/gd-integration-tools:sha-<commit>"

# 1) Namespace + конфиг
kubectl apply -f deploy/k8s/namespace.yaml
kubectl apply -f deploy/k8s/configmap.yaml
kubectl apply -f deploy/k8s/secret.yaml  # замените плейсхолдеры!

# 2) Миграции
envsubst < deploy/k8s/jobs/migration.yaml | kubectl apply -f -
kubectl wait --for=condition=complete --timeout=600s job/gd-migration -n gd-integration

# 3) NetworkPolicy + PDB + HPA
kubectl apply -f deploy/k8s/networkpolicy.yaml
kubectl apply -f deploy/k8s/pdb.yaml
kubectl apply -f deploy/k8s/hpa-app.yaml
kubectl apply -f deploy/k8s/temporal-worker-hpa.yaml

# 4) Workloads + Services
envsubst < deploy/k8s/deployment-app.yaml | kubectl apply -f -
envsubst < deploy/k8s/deployment-worker.yaml | kubectl apply -f -
kubectl apply -f deploy/k8s/service.yaml

# 5) Ingress (нужны cert-manager и ingress-nginx)
kubectl apply -f deploy/k8s/ingress.yaml

# Проверка
kubectl get all -n gd-integration
kubectl logs -l app.kubernetes.io/component=app -n gd-integration --tail=50
```

Raw-политики рассчитаны на PostgreSQL, Redis и Temporal в том же namespace
(адреса в `configmap.yaml`). Для другого состава стенда правьте
`networkpolicy.yaml`: `default-deny` выбирает только поды приложения и воркера
и не задевает инфраструктуру.

## Dry-run валидация

```bash
kubectl apply --dry-run=server -f deploy/k8s/ -R   # с кластером
kubectl apply --dry-run=client -f deploy/k8s/ -R   # без кластера
```

## Что не входит в репозиторий

GitOps (ArgoCD / FluxCD), ExternalSecrets, Kustomize overlays, PodMonitor,
VerticalPodAutoscaler, OPA Gatekeeper / Kyverno не настроены — при
необходимости добавляются поверх чарта.

## Связанные документы

* `docs/ops/workflow-sla-alerts.md` — алерты SLA/DLQ и `prometheusRule`.
* `docs/ops/infra-release-checklist.md` — чеклист перед релизом.
* `docs/runbooks/disaster_recovery.md` — DR runbook.
* `ops/backup/` — скрипты резервного копирования.
