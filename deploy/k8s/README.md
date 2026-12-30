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

### Что подготовить до install

1. **Namespace.** По умолчанию (`namespace.create=false`) чарт его не создаёт:
   используйте `--create-namespace` или `kubectl create namespace`. Метка
   PodSecurity — на усмотрение оператора:

   ```bash
   kubectl label namespace gd-integration \
     pod-security.kubernetes.io/enforce=restricted \
     pod-security.kubernetes.io/enforce-version=latest
   ```

   Метка действует на всё в namespace: если PostgreSQL, Redis и Temporal
   ставятся сюда же, их поды обязаны проходить restricted. Иначе — отдельный
   namespace для инфраструктуры или уровень `baseline`.

   `namespace.create=true` — только для namespace, которого ещё нет, и без
   `--create-namespace`: для существующего namespace Helm отказывает установку
   («cannot be imported into the current release»), а вместе с флагом падает
   с AlreadyExists.
2. **Secret с учётными данными** `gd-app-credentials` (имя —
   `secrets.extraSecrets`): ключи перечислены ниже. Поды читают его через
   `envFrom` вместе с Secret чарта.
3. **ServiceAccount** `gd-app` — при `app.serviceAccount.create=false` (по
   умолчанию) создаёт оператор.
4. **Зависимости профиля `prod`** — включены в YAML-профиле, чарт их не
   поднимает:

   * **OPA и Casbin** (`policy.engine_enabled`): OPA — по `opa_url`
     (`POLICY_OPA_URL`), Casbin — из файлов `/etc/casbin/model.conf` и
     `/etc/casbin/policies.csv`. Файлы положите в Secret и смонтируйте через
     `app.extraVolumes` / `app.extraVolumeMounts`. Без файлов Casbin и без
     доступного OPA проверки `authorize()` отвечают deny — функции, требующие
     политик, недоступны.
   * **ClamAV** (`waf.clamav_enabled`, в prod `clamav_fail_open: false`):
     при недоступном `clamd` (`WAF_CLAMAV_HOST`/`WAF_CLAMAV_PORT`) загрузки
     отклоняются.
   * **HTTPS в частные адреса** (S3 `fs.endpoint`, `antivirus.base_url`):
     правило `externalHttps` частные диапазоны исключает — задайте
     `networkPolicy.egressCidrs`.
   * **MongoDB, RabbitMQ, ClickHouse, SMTP** — включены в профиле; адреса и
     учётные данные — ниже.
5. **Значения стенда** — таблица ниже.

| Значение | Зачем |
|---|---|
| `image.tag` | Тег опубликованного образа (`sha-<commit>` из `image.yml`). Без него рендер падает с подсказкой. |
| `image.pullSecrets` | Secret'ы для pull из приватного registry; пусто для публичного. |
| `secrets.*` | `VAULT_TOKEN`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`. При `secrets.allowPlaceholders=false` (по умолчанию) рендер падает на пустом `vaultToken`; пустые `OPENAI_API_KEY`/`ANTHROPIC_API_KEY` рендер пропускает. Значения передавать из хранилища секретов, не коммитить. |
| `app.env.*` | Адреса PostgreSQL, Redis, Vault, OTLP, среда (`APP_ENVIRONMENT`) и адрес сервера (`APP_HOST`, `APP_PORT`) — по составу стенда. Каждая переменная читается приложением: имя — префикс класса настроек плюс имя поля. |
| `networkPolicy.*` | см. ниже. |

### Секреты

Secret чарта (`gd-app-secrets`) содержит только ключи провайдеров AI и Vault.
Остальные учётные данные приложение требует на staging/prod, но чарт их не
создаёт — оператор кладёт их в отдельный Secret:

```bash
kubectl -n gd-integration create secret generic gd-app-credentials \
  --from-literal=DB_USERNAME=... --from-literal=DB_PASSWORD=... \
  --from-literal=MONGO_USERNAME=... --from-literal=MONGO_PASSWORD=... \
  --from-literal=DADATA_API_KEY=... --from-literal=SKB_API_KEY=... \
  --from-literal=SEC_SECRET_KEY=... --from-literal=SEC_API_KEY=... \
  --from-literal=JUPYTER_HUB_API_TOKEN=...
```

| Ключ | Профиль | Назначение |
|---|---|---|
| `DB_USERNAME`, `DB_PASSWORD` | все | PostgreSQL (`DatabaseConnectionSettings`; для `type=sqlite` не нужны) |
| `MONGO_USERNAME`, `MONGO_PASSWORD` | staging, prod | MongoDB (`mongo.enabled` в профиле) |
| `DADATA_API_KEY` | staging, prod | API DaData |
| `SKB_API_KEY` | staging, prod | API СКБ Контур |
| `SEC_SECRET_KEY`, `SEC_API_KEY` | staging, prod | Внутренняя аутентификация сервис-сервис (`SecureSettings`) |
| `JUPYTER_HUB_API_TOKEN` | prod | JupyterHub (`jupyter_hub.enabled` в профиле prod) |

Список закреплён тестом `test_worker_starts_with_chart_environment`: каждый
ключ обязателен, без него под падает на импорте настроек. Изменение профилей
или настроек, добавляющее обязательное поле, падает этим тестом — тогда
дополните таблицу.

Ключи `GD_DATABASE_URL`, `GD_REDIS_URL`, `GD_TEMPORAL_URL` в Secret чарта
кодом не читаются — соединения собираются из `DB_*` и `REDIS_*`.

Для включённых бэкендов нужны их учётные данные. Под стартует и без них, но
операции с этими системами падают или работают не так:

| Ключ | Бэкенд | Что без него |
|---|---|---|
| `FS_ACCESS_KEY`, `FS_SECRET_KEY` | S3/MinIO (`fs.endpoint`) | в логе «ObjectStorage запущен БЕЗ credentials», клиент anonymous |
| `REDIS_PASSWORD` | Redis | отказ аутентификации, если Redis требует пароль |
| `QUEUE_USERNAME`, `QUEUE_PASSWORD` | RabbitMQ (`queue.enabled`) | отказ аутентификации |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | SMTP (`mail.host`) | отказ аутентификации |
| `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` | ClickHouse (в prod) | значения профиля (`user: default`) |

Их кладут в тот же `gd-app-credentials`. Перечень сверяйте с профилем: ключ —
префикс класса настроек плюс имя поля.

Позже в `envFrom` — выше приоритет: ключ из `gd-app-credentials` перекрывает
одноимённый из `gd-app-secrets`.

### Переключатели

Все ключи `values.yaml` читаются шаблонами (проверяет
`test_helm_values_keys_are_read_by_templates`).

| Ключ | По умолчанию | Действие |
|---|---|---|
| `app.env.APP_PROFILE` | `prod` | Профиль приложения. Для стендов — `staging`/`dev`; для `dev` на базе без SSL нужен `DB_SSL_MODE=disable` (F-01). |
| `namespace.create` | `false` | `true` — чарт рендерит Namespace с PodSecurity restricted (с оговоркой выше). |
| `networkPolicy.enabled` | `true` | Политика для подов приложения и воркера. |
| `networkPolicy.egressPorts` | 587, 3000, 3310, 4317, 5432, 5672, 6379, 7233, 8000, 8123, 8181, 8200, 9000, 27017 | TCP-порты инфраструктуры в любом namespace — все включённые бэкенды профиля (проверяет тест против YAML-профиля). Список заменяется целиком. |
| `networkPolicy.externalHttps` | `true` | Внешние HTTPS-вызовы; частные диапазоны и metadata-эндпоинт исключены. |
| `networkPolicy.probeSourceCIDRs` | `[]` | CIDR'ы узлов кластера: kubelet делает HTTP-пробы с IP узла (нужно на Calico, не нужно на Cilium). |
| `networkPolicy.egressCidrs` | `[]` | CIDR'ы вне кластера с теми же портами и 443 (управляемая БД или S3 в VPC). |
| `ingress.enabled` / `ingress.tls.clusterIssuer` | `true` / `letsencrypt-prod` | Ingress и ClusterIssuer cert-manager. |
| `pdb.enabled` | `true` | Отдельные бюджеты приложения и воркера. |
| `hpa.app.enabled` / `hpa.worker.enabled` | `true` / `true` | Автоскейлинг; при включённом HPA `replicas` рендерится только на install. |
| `migration.enabled` | `true` | Job миграций как hook `pre-upgrade`, ограничен `migration.timeout`. |
| `app.serviceAccount.create` | `false` | `false` — ServiceAccount создаёт оператор заранее. |
| `app.extraEnv` | `{}` | Дополнительные non-secret переменные в ConfigMap (пример — `values-sentinel.example.yaml`). Ключ, дублирующий `app.env`, роняет рендер. |
| `serviceMonitor.enabled` / `prometheusRule.enabled` | `true` / `false` | Scrape метрик приложения и воркера, алерты SLA/DLQ. Требуют CRD Prometheus Operator. |
| `secrets.extraSecrets` | `[gd-app-credentials]` | Secret'ы оператора, которые поды читают через `envFrom`. |
| `app.extraVolumes` / `app.extraVolumeMounts` | `[]` / `[]` | Дополнительные тома пода и монтирования в приложение и воркер (Secret с файлами Casbin). |

**Перед первым запуском (обновлено 2026-12-30).** Первый администратор
создаётся штатной командой `manage.py bootstrap-admin` — падение на реальной
PostgreSQL исправлено и проверено. RLS действует только для роли БД без
суперпривилегий: пользователь из `POSTGRES_USER` официального образа
PostgreSQL — суперпользователь и обходит её (F-18). Подробности — в
[строгой оценке готовности](../../docs/analysis/2026-12-24-functional-readiness.md)
и [закрытии блокеров](../../docs/analysis/2026-12-30-blocker-fixes.md).


### Особенности

* **Миграции на первом install.** Hook срабатывает только на `pre-upgrade`;
  перед первым запуском выполните миграции вручную (`deploy/k8s/jobs/migration.yaml`
  или `alembic upgrade head`).
* **Namespace** при `namespace.create=true` помечен `helm.sh/resource-policy:
  keep` — `helm uninstall` его не удалит.
* **ServiceAccount.** Если релиз уже установлен со старым чартом, первый
  upgrade делайте с `--set app.serviceAccount.create=true`.
* **Temporal.** Воркер чарта (`worker run`) выполняет workflow через pg-runner
  (`DurableWorkflowRunner`); Temporal-путь приложения выключен флагом
  `workflow_use_temporal` и адресует Temporal кодом (`localhost:7233`) — через
  переменные окружения адрес не задаётся. Порт 7233 в `egressPorts` оставлен
  на случай включения Temporal.
* **HPA воркера** масштабирует по внешней метрике `temporal_task_queue_depth`
  (источник `External`) — нужен Prometheus Adapter (или другой
  источник external metrics), который её отдаёт. Без адаптера HPA сообщает
  `FailedGetExternalMetric`.
* **ServiceMonitor / PrometheusRule** — CRD Prometheus Operator. Без CRD
  API-сервер отклонит эти ресурсы из рендера — отключите
  `serviceMonitor.enabled=false` / `prometheusRule.enabled=false`.
* **Логи** — stdout в JSON; `kubectl logs` для подов `component=app` и
  `component=worker`. Graylog: TCP + TLS на порт 9000 (`log.*` в профиле).
  Известный дубль: WARNING и выше от stdlib-логгеров без обработчиков
  печатаются в stderr как Python-dict (`logging.lastResort`).
* **Воркер**: сервер проб и метрик — порт `worker.probesPort` (9100),
  `/readyz`, `/healthz`, `/metrics`; startupProbe даёт до 300 с на подключение
  коннекторов.
* **`app.env` и `app.extraEnv`** — имена переменных окружения приложения
  (`DB_HOST`, `REDIS_HOST`, …): они попадают в ConfigMap и читаются
  pydantic-settings. Переменная, которой нет ни в одной модели настроек, молча
  игнорируется — сверяйте имена с классами настроек (`src/backend/core/config/`).

## Raw-манифесты (dev/staging)

| Файл | Назначение |
|---|---|
| `namespace.yaml` | Namespace `gd-integration` с pod-security: restricted |
| `configmap.yaml` | Non-secret env: DB/Redis hosts, адрес сервера, OTEL, sidecar'ы; профиль — `staging` |
| `secret.yaml` | Secret с плейсхолдерами — заменить до применения |
| `deployment-app.yaml` | FastAPI app — 3 реплики, RollingUpdate, пробы, securityContext |
| `deployment-worker.yaml` | Воркер workflow — 2 реплики, graceful drain 300 с, сервер проб на 9100 |
| `service.yaml` | ClusterIP `gd-app` и headless `temporal-worker-metrics` (9100) |
| `ingress.yaml` | TLS + ModSecurity OWASP CRS через nginx-ingress |
| `networkpolicy.yaml` | Default-deny для подов приложения и воркера, DNS, Prometheus, egress к инфраструктуре |
| `pdb.yaml` | PodDisruptionBudget minAvailable=1 для app и worker |
| `hpa-app.yaml` | HPA для app (CPU 70% + memory 80%) |
| `temporal-worker-hpa.yaml` | HPA для worker по `temporal_task_queue_depth` (`type: Pods` — нужен Prometheus Adapter) |
| `jobs/migration.yaml` | Alembic Job с ожиданием PostgreSQL, ограничен 600 с |

В raw-манифестах две ссылки на переменные окружения — теги образов:
`${GD_IMAGE}` (приложение, воркер, Job миграций) и `${GD_INIT_IMAGE}`
(init-контейнер ожидания PostgreSQL). Обе обязательны: `envsubst` не
раскрывает запись с дефолтом (`${VAR:-default}`), поэтому дефолтов в
манифестах нет — без экспорта `kubectl apply` отклонит пустой `image`.
`envsubst` без списка переменных безопасен: скрипты в контейнерах читают
переменные pod'а через `printenv` — их `envsubst` не трогает.

`secret.yaml`: замените плейсхолдеры. Обязательные ключи — таблица в разделе
«Секреты» (для staging — восемь). Ключ `DB_USER` в файле приложением не
читается — настройка называется `DB_USERNAME`.

```bash
# Тег опубликованного образа (sha-<commit> из image.yml)
export GD_IMAGE="ghcr.io/ivankorch1289/gd-integration-tools:sha-<commit>"
# Образ с pg_isready для init-контейнера Job миграций
export GD_INIT_IMAGE="postgres:16-alpine"   # или образ из приватного registry

# 1) Namespace + конфиг
kubectl apply -f deploy/k8s/namespace.yaml
kubectl apply -f deploy/k8s/configmap.yaml
kubectl apply -f deploy/k8s/secret.yaml  # замените плейсхолдеры и добавьте DB_USERNAME

# 2) Миграции
envsubst < deploy/k8s/jobs/migration.yaml | kubectl apply -f -
kubectl wait --for=condition=complete --timeout=600s job/gd-migration -n gd-integration

# 3) NetworkPolicy + PDB + HPA
kubectl apply -f deploy/k8s/networkpolicy.yaml
kubectl apply -f deploy/k8s/pdb.yaml
kubectl apply -f deploy/k8s/hpa-app.yaml
kubectl apply -f deploy/k8s/temporal-worker-hpa.yaml   # нужен Prometheus Adapter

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

Raw-политики открывают порты всех бэкендов, включённых в профиле `staging`
(проверяет тест против YAML-профиля — порт и адресат): PostgreSQL, Redis,
Temporal, MinIO, MongoDB, RabbitMQ, OPA, ClamAV, OpenWebUI, SMTP, Graylog —
поды в том же namespace с меткой `app.kubernetes.io/name: <сервис>`; Vault,
OTel и egress-gateway — по namespace. Для другого состава стенда правьте
`networkpolicy.yaml`: `default-deny` выбирает только поды приложения и
воркера и не задевает инфраструктуру.

## Dry-run валидация

```bash
# Helm: рендер + проверка API-сервером, ничего не применяется
helm upgrade --install gd deploy/helm/gd-integration-tools \
  --namespace gd-integration --set image.tag=sha-<commit> --dry-run=server

# Raw: файлы без подстановок — как есть, с подстановкой — через envsubst
kubectl apply --dry-run=client -f deploy/k8s/namespace.yaml -f deploy/k8s/configmap.yaml \
  -f deploy/k8s/networkpolicy.yaml -f deploy/k8s/pdb.yaml -f deploy/k8s/hpa-app.yaml \
  -f deploy/k8s/temporal-worker-hpa.yaml -f deploy/k8s/service.yaml -f deploy/k8s/ingress.yaml
envsubst < deploy/k8s/deployment-worker.yaml | kubectl apply --dry-run=client -f -
envsubst < deploy/k8s/jobs/migration.yaml | kubectl apply --dry-run=client -f -
```

`--dry-run=server` — то же самое с проверкой API-сервером (нужен доступ к
кластеру и существующий namespace).

## Что не входит в репозиторий

GitOps (ArgoCD / FluxCD), ExternalSecrets, Kustomize overlays, PodMonitor,
VerticalPodAutoscaler, OPA Gatekeeper / Kyverno не настроены — при
необходимости добавляются поверх чарта.

## Связанные документы

* `docs/ops/workflow-sla-alerts.md` — алерты SLA/DLQ и `prometheusRule`.
* `docs/ops/infra-release-checklist.md` — чеклист перед релизом.
* `docs/runbooks/disaster_recovery.md` — DR runbook.
* `ops/backup/` — скрипты резервного копирования.
