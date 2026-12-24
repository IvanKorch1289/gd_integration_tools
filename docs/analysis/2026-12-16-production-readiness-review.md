# Повторный многоагентный анализ перед production: сводка, фактчек и план доработки

Дата: 2026-12-16. Ветка `master`, HEAD `6da640e04` (дерево чистое, `uv.lock` не
изменялся). Документ описывает только анализ: ни одна правка кода, профиля или
манифеста не вносилась. План в разделе 9 — предложение, исполнение начинается
после согласования владельцем.

## 0. Резюме

| # | Главный факт | Доказательство |
|---|---|---|
| 1 | Проект к production не готов. Блокируют не бизнес-логика, а слой развёртывания и доставки: helm-чарт запускает приложение на dev-профиле, воркер workflow сразу выходит, оркестрация workflow в отгружаемой конфигурации не работает, диспетчер outbox тихо теряет события | разделы 3.1, 3.2 |
| 2 | Каждый валидный API-ключ получает роли `operator` и `super_admin`; снять это настройкой нельзя. Через эти роли открываются CRUD пользователей, запись DSL-маршрутов с inline-исполнением и панель `/admin` над базой без аутентификации | раздел 3.3 |
| 3 | CI на текущем коммите красный: упали 12 workflow из 14. Девять — на шаге окружения из-за рассинхронизации `uv.lock` | раздел 2.1 |
| 4 | Сквозной корень большинства находок — «заявлено, но не подключено»: настройки без читателя, флаги без потребителя, runbook'и без эндпоинтов, дашборды без эмиттеров метрик, гейты, которые не блокируют | раздел 4 |
| 5 | Метод: 7 аналитиков с чистым контекстом, затем 7 независимых перепроверщиков. Из 82 находок подтверждено 39, уточнено 43, опровергнуто 0; перепроверчики добавили 36 упущений. 19 пунктов реестра (12 из 21 P0 и 7 P1) дополнительно проверены главным агентом: 17 по коду, 2 — по данным CI и PyPI/OSV | разделы 1, 5 |

Оценки блоков по первым отчётам (шкала 1–10, до перепроверки; приведены как
ориентир, не как вердикт): документация 3, production-практики 3, читаемость 5,
архитектура 5, безопасность 5, функционал 6. Перепроверка ни одну оценку не
повысила: уточнения снимали отдельные преувеличения и добавляли более тяжёлые
дефекты в тех же блоках.

## 1. Метод и границы

**Ступень 1 — анализ.** Семь агентов в режиме «только чтение», по одному на блок:
документация; читаемость и поддержка человеком; богатство функционала; баги
безопасности и целостности данных; баги корректности и конкурентности;
архитектурные нарушения; production-готовность по современным практикам
(OWASP ASVS/SSDF, SLSA, Google SRE, Twelve-Factor).

**Ступень 2 — перепроверка.** Каждый отчёт передан отдельному агенту с чистым
контекстом (только путь к файлу). Вердикт на каждую находку: CONFIRMED, PARTLY,
REFUTED, UNVERIFIABLE; дополнительно — пересчёт чисел, проверка раздела «Что в
порядке», проверка гипотез и поиск упущений.

**Фактчек главного агента.** То, что агентам недоступно или что входит в верхушку
реестра: статус CI на HEAD (GitHub API, только чтение), актуальность данных об
orjson (PyPI, OSV), чтение кода по 17 пунктам (отмечено «лично» в таблицах
раздела 3; ещё два пункта с этой меткой, F1 и F2, подтверждены данными CI и PyPI/OSV).

**Ограничения.** Репозиторий не изменялся; `uv`, `make`, `pip`, `pytest` в основном
дереве не запускались; файлы секретов не читались. Сырые отчёты (14 файлов)
лежат вне репозитория в `/tmp/hardening_logs/analysis_20261216/` и не являются
долговечным артефактом; этот документ — самодостаточная выжимка с доказательствами.

**Отклонения агентов от ограничений (раскрыты сами агентами, на результат не
влияют):**
- аналитик по production-практикам открыл два шаблона с `secret` в имени
  (`deploy/helm/gd-integration-tools/templates/secret.yaml`, `deploy/k8s/secret.yaml`) —
  это шаблоны с заглушками, не секреты; перепроверщику эти файлы были закрыты;
- аналитик по документации вызвал `create_app()` в памяти без lifespan, чтобы
  собрать таблицу маршрутов; перепроверщик повторил это статически (AST);
- перепроверщик по функционалу запустил пробу с Presidio, завис и завершил свой
  процесс; выводы по SSE сделаны статически; он же импортировал модули проекта (все модули `src/backend/dsl`, `TemporalWorkflowBackend`, `graphql/schema.py`);
- перепроверщик по production-практикам выполнил один `git ls-remote` (чтение);
- перепроверщик по архитектуре запускал `tools/check_layers.py` и импортировал
  `RouteBuilder`, `dsl.engine.processors`, `core.tenancy.sqlalchemy_filter`
  (вероятная причина изменения `logs/app.log`);
- перепроверщик по безопасности запустил `tools/check_auth_coverage.py --strict`;
- перепроверщик по читаемости использовал Python-сниппеты (AST, grep) после
  `source ci_env.sh`;
- аналитик по функционалу запускал сниппеты `.venv/bin/python -c` с импортом модулей
  проекта.

## 2. Состояние CI и зависимостей на 2026-12-16

### 2.1 CI на HEAD `6da640e04` (проверено главным агентом)

Коммиты запушены; на коммите 14 запусков, 12 завершились ошибкой. Тезис журнала
hardening «CI на актуальном SHA не существует, коммиты не запушены» устарел по
предпосылке — и усугубился по сути.

| Workflow | Итог | Причина |
|---|---|---|
| `test`, `lint`, `type`, `security`, `sbom`, `stubs-drift`, `integration-services`, `sprint-health`, `docs-publish` | ошибка | шаг синхронизации зависимостей: `uv sync --locked` — «lockfile needs to be updated… removed: icalendar>=5, <8; extra == 'dsl-extras'» |
| `image` | ошибка | сборка образа прошла; `Run Trivy image scan` — exit 1 при пороге HIGH/CRITICAL; Sign, Verify, Promote пропущены |
| `zap-api` | ошибка | падает всегда: образ `zaproxy/zap-stable:2025-01-20` не существует, файла `.zap/api-rules.yaml` в репозитории нет |
| `release-gate` | ошибка | агрегация упавших |
| `perf-gate`, `api-fuzz` | успех | приложение в job не поднимается — продукт они не проверяют |

### 2.2 Зависимости

- orjson: последняя версия на PyPI — 3.13.0 (2026-10-07). Записи CVE-2026-111182
  (правка 2026-12-15) и CVE-2026-120506 (правка 2026-12-16) по-прежнему без
  исправленной версии: «unfixed in upstream orjson as of 3.13.0». Открытый PR
  dependabot #182 (3.12.0 → 3.13.0) уязвимости не закрывает.
- `meteorjson` 3.13.0 (2026-12-09) — drop-in замена от Trail of Bits, extra `orjson`.
- filelock 4.2.10 в lock — 30 advisory. `make cve-gate` красный (34 advisory в двух
  пакетах) — по локальному прогону в worktree 2026-12-11, в этом раунде не повторялся.
- `uv.lock` рассинхронизирован с `pyproject.toml`; открыто 7 PR dependabot, у всех
  9–10 красных проверок.

## 3. Сводный реестр

Приоритеты: **P0** — блокирует запуск либо ведёт к потере данных или компрометации;
**P1** — обязательно до боевой нагрузки; **P2** — первые месяцы эксплуатации;
**P3** — долг. В колонке «Проверено»: «лично» — главный агент читал код или
воспроизводил командой; иначе — вердикт перепроверщика. Источники: ID находок
первого этапа (BC, BS, FT, DOC, RD, AR, PR) и упущений перепроверщиков (префикс
K — корректность, S — безопасность, F — функционал, D — документация,
R — читаемость, A — архитектура, P — production).

### 3.1 Развёртывание и запуск (helm, raw-манифесты, compose)

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| A1 | Helm и raw ConfigMap не задают `APP_PROFILE` — приложение стартует на dev-профиле (`debug_mode: true`, `ssl_mode: prefer`); передаётся только `APP_ENV`, который читает один legacy-валидатор. В compose-поставке `APP_PROFILE: prod` есть | P0 | `src/backend/core/config/profile.py:63`; `grep -rn APP_PROFILE deploy/` — пусто; `deploy/helm/gd-integration-tools/values.yaml:44,80` | P-MISS-02 | лично |
| A2 | Воркер workflow запускается без подкоманды `run` (helm и raw) — процесс сразу выходит; `CMD ["run"]` образа при явном `command` отбрасывается | P0 | `templates/deployment-worker.yaml:54-57`; `deploy/k8s/deployment-worker.yaml:66-69`; `src/backend/infrastructure/workflow/worker.py:362,435-437` | P-MISS-01, BC-02 | лично |
| A3 | Оркестрация workflow в prod не работает целиком: адрес Temporal читается из несуществующих полей (`localhost:7233`), `TEMPORAL_*` не читает ни один модуль; флаг `workflow_use_temporal` выключен и не задан ни в одном профиле — воркер Temporal не стартует; фабрика для prod выбирает Temporal и запрещает откат, поэтому `invoke_workflow`, `sub_workflow`, `cancel_workflow` падают; шаг `workflow_subprocess` гасит сбой и возвращает `status: failed` с советом снять защиту (что даёт запуск на fake-бэкенде) | P0 | `temporal_worker_runtime.py:312-314`; `core/config/workflow.py:24-33`; `features/infrastructure.py:401-412`; `workflow/factory.py:100-110,167-184`; `processors/workflow/workflow_subprocess.py:79-94,141-162` | RD-01, R-MISS-02, R-MISS-03, FT-04 | лично |
| A4 | NetworkPolicy: нет правила DNS, создаётся всегда (ключ `enabled` мёртвый), ingress только от `ingress-nginx` (Prometheus не пройдёт), worker вне селектора, не открыты порты ClickHouse, Mongo, RabbitMQ, SMTP, внешних API | P0 | `templates/networkpolicy.yaml:9-40` | PR-08 | перепроверка |
| A5 | Ключи включения в values мёртвые (`namespace.create`, `ingress.enabled`, `pdb.enabled`, `hpa.*.enabled`, `serviceAccount.create`, `migration.*`, `worker.env.*`); шаблон `prometheusrule.yaml` читает `selectorLabels.release`, которого в values нет, — включение `prometheusRule.enabled=true`, по всей видимости, роняет рендер | P1 | `values.yaml:4-6,39-41,65-127,160-166`; `templates/prometheusrule.yaml:26` | P-MISS-03 | перепроверка |
| A6 | Миграции: hook только `pre-upgrade` (первый install проходит без схемы); при занятом локе выход с кодом 0; лок миграций fail-open при недоступном Redis; нет `activeDeadlineSeconds`; ключи `migration.*` не используются | P0 | `templates/job-migration.yaml:9-14`; `migrations/env.py:154,166-170`; `clients/storage/redis_lock.py:84-90` | PR-04 | перепроверка |
| A7 | Метрики и пробы: Service и ServiceMonitor указывают порт 9090, который не слушает ни приложение (`/metrics` на порту приложения), ни воркер (проба-сервер 9100 на loopback, у CLI нет `--probes-host`); в helm у воркера нет проб; в raw — несуществующие пути `/probe/*` | P1 | `templates/service-app.yaml:16-18`; `templates/servicemonitor.yaml:57-58`; `workflow/worker_probes.py:79-80`; `application/monitoring.py:186` | PR-02 | перепроверка |
| A8 | Readiness возвращает 503 при ошибке или деградации любого включённого компонента (Redis, БД, S3, ClickHouse, Kafka, клиенты ConnectorRegistry) — сбой одной зависимости выводит из Service все реплики; startupProbe и readinessProbe на одном пути, startupProbe без `timeoutSeconds`. Liveness не затронута | P0 | `plugins/composition/app_factory.py:511-515`; `health_aggregator.py:212-218`; `templates/deployment-app.yaml:68-81` | PR-01 | перепроверка |
| A9 | ConfigMap передаёт хосты и порты, но не учётные данные; `GD_*_URL`, `TEMPORAL_*` и (кроме legacy-валидатора CORS) `APP_ENV` приложением не читаются | P1 | `core/config/database.py:29,96-108`; `templates/configmap.yaml:10-29` | PR-03 | перепроверка (Secret закрыт правилами) |
| A10 | compose-prod: Vault в режиме `-dev`, Kafka PLAINTEXT с репликацией 1, сервис `postgres` наследует `postgres/postgres`; нет `read_only`, `cap_drop`, `no-new-privileges` | P1 | `ops/compose/docker-compose.prod.yml:76-79,191-193`; `ops/compose/docker-compose.yml:134-135` | P (вне лимита) | перепроверка |
| A11 | PDB один на app и worker; токен ServiceAccount монтируется без необходимости; HTTP-запросам на drain остаётся около 15 с | P2 | `templates/pdb.yaml:9-12`; `templates/deployment-app.yaml:36,104-106` | PR-11 | перепроверка |

### 3.2 Доставка сообщений и workflow

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| B1 | Диспетчер outbox (путь по умолчанию, `outbox.enabled: true`) навсегда оставляет захваченные строки в `processing`: повторно выбираются только `pending`; при остановке посреди пакета, при исчерпании попыток и уходе в DLQ статус не меняется и ничего не освобождает; сброс зависших строк подключён только в legacy-режиме; монитор считает только `pending`; ошибка `mark_sent` обрывает весь пакет | P0 | `repositories/outbox.py:302-321,489-495`; `messaging/outbox/dispatcher.py:279-283,319-327,345-346`; `workflow/outbox_worker.py:132-140`; `lifecycle/shutdown.py:55-58,250` | BC-01 | лично |
| B2 | Outbox-DLQ пишет запись без ссылки на строку и топик (`outbox:unknown`, NULL); у `dlq_inbox` нет читателей и replay | P0 | `messaging/outbox/lifecycle.py:154-170`; `core/messaging/outbox.py:73-88` | K-MISS-01 | перепроверка |
| B3 | MQ-консьюмеры глотают любое исключение и подтверждают сообщение; DLQ writer не подключён в composition root — команды DSL из RabbitMQ/Redis при сбое обработки теряются | P0 | `entrypoints/stream/subscribers.py:36-98`; `entrypoints/stream/_dlq_helper.py:67-81` | K-MISS-02 | перепроверка |
| B4 | `WebhookScheduler.schedule` не регистрирует задание ни в одном планировщике: API возвращает 201, отложенные и периодические webhook'и не отправляются никогда | P0 | `services/ops/webhook_scheduler.py:54-89`; `endpoints/webhook_scheduler.py:111-118` | K-MISS-03 | перепроверка |
| B5 | Лидер планировщика: при потере лока scheduler не останавливается (два лидера, дубли заданий); достаточно одного сбойного heartbeat; при недоступном Redis лок «получают» все инстансы | P0 | `setup_infra/scheduler_leader.py:82-92,141-155,194-200`; `redis_lock.py:114-121` | BC-03, P-MISS-04 | перепроверка |
| B6 | pg-runner: потеря lease во время шага не останавливает шаг и не блокирует запись (нет fencing); catch-all переводит в терминальный `failed` любые ошибки, в том числе до первого effect; LISTEN-соединение не переподключается, `/readyz` остаётся 200; полный snapshot на каждом шаге и перечитывание всего журнала; бюджет graceful shutdown 30 с меньше таймаута шага 300 с | P1 | `workflow/runner.py:398-422,479-505,1072-1102,1141-1175`; `worker.py:306,315` | BC-04…06, 09, 12 | перепроверка |
| B7 | Temporal: компилятор не использует patching, Worker Versioning выключен — изменение DSL-декларации ломает replay выполняющихся workflow; activity без явной retry policy (уверенность перепроверщика средняя: поведение сервера Temporal в коде проекта не проверялось) | P1 | `dsl/workflow/compiler/emitter.py:109-125,161-183`; `workflow/temporal_client.py:72`; `step_compilers/_retry.py:25-49` | K-MISS-04, K-MISS-05 | перепроверка |
| B8 | Webhook: подписки только in-memory (`RedisWebhookRegistry` не подключён), доставка без retry и DLQ; inline-HMAC в handler мёртв и использует схему, несовместимую с собственным middleware; без `webhook_signature_secrets` все `/webhooks/*` в prod отвечают 503 вопреки docstring | P1 | `entrypoints/webhook/registry.py:37-42`; `webhook/handler.py:171-185,254-262`; `core/config/security.py:279,289` | FT-02 (уточнена), F-MISS-03 | перепроверка |
| B9 | Глобальный `TimeoutMiddleware` обрывает любой стриминг через 20 с (30 с в prod) и нарушает протокол (второй `http.response.start` после начатого ответа) — SSE и поток токенов LLM дольше не работают | P1 | `middlewares/timeout.py:143-151,210-226`; `config_profiles/base.yml:59`, `prod.yml:62` | F-MISS-01 | лично |
| B10 | Идемпотентность по `Idempotency-Key` при недоступном Redis fail-open (защита от дублей исчезает именно при сбоях); тело и статус ответа пишутся двумя ключами; метрики degraded нет | P1 | `middlewares/idempotency.py:132-135,217-232` | BC-10 | перепроверка |
| B11 | HTTP circuit breaker: неограниченный словарь по сырому path; путь через реестр глотает исключения, считает 5xx успехом и не восстанавливается (флаг выключен) | P2 | `middlewares/circuit_breaker.py:325-334,353-393`; `core/resilience/breaker_policy_adapter.py:101-176` | BC-07 | перепроверка |
| B12 | Outbox: последовательные inline-ретраи блокируют пакет — короткий сбой брокера отправляет в DLQ до всего batch на реплику | P1 | `dispatcher.py:293-323,369`; `core/config/services/outbox.py:82-99` | BC-08 | перепроверка |

### 3.3 Безопасность и изоляция

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| C1 | Каждый валидный API-ключ получает роли `operator` и `super_admin`; пустой `SEC_API_KEY_ADMIN_ROLES` возвращается к прежнему списку, то есть снять роли настройкой нельзя; при недоступности настроек — тот же список (fail-open); проверка ключа — синхронный Argon2 в event loop со сканированием всех ключей на каждую неверную попытку | P0 | `core/config/security.py:238-247`; `core/auth/auth_selector.py:66`; `core/auth/admin_roles.py:111-126` | BS-03 | лично |
| C2 | CRUD пользователей доступен по одному факту валидности API-ключа (создание, смена `username`/`password`, удаление) | P0 | `entrypoints/api/v1/endpoints/users.py:36`; `entrypoints/api/dependencies/auth.py:28-50` | S-MISS-03 | лично |
| C3 | Роль OPERATOR (есть у каждого ключа) позволяет сохранять DSL-маршруты и исполнять inline-DSL; `/dsl/execute-registered` исполняет маршрут напрямую, в обход его политики прав (`pipeline.security` проверяется только в `DslService.dispatch`) | P0 | `endpoints/dsl_routes.py:257-267`; `endpoints/dsl_console.py:241-242` | S-MISS-04 | лично |
| C4 | `/api/v1/import/*` доступен любому аутентифицированному: `bulk-objects` исполняет любой зарегистрированный маршрут в обход политики прав; `openapi`/`postman` пишут включённую конфигурацию коннектора и перезаписывают реестр actions-заглушек (dispatch не выполняется) | P0 | `endpoints/imports.py:34,145,204,261,329-334,361` | BS-01 | лично |
| C5 | Панель `/admin` (sqladmin над таблицами users, orders, orderkinds, files) без собственного провайдера аутентификации и без проверки роли; в prod `admin_enabled: true` | P0 | `utilities/admin_panel/setup_admin.py:44`; `config_profiles/prod.yml:25` | S-MISS-01 | лично |
| C6 | Guard сырого SQL, заявленный fail-closed, пропускает `tenant_id <> 'x'`, `!=`, `= 'x' OR 1=1` и предикат на другой таблице: регулярное выражение одинаково принимает `=`, `<>`, `!=`. Подключён в event-listener и в шаг DSL для произвольного SQL. Ограничение: защита второго уровня, при включённом RLS база смягчает | P1 | `core/tenancy/sqlalchemy_filter.py:310-312,646-665`; `processors/components/databasequeryprocessor.py:225-227` | A-MISS-01 | лично |
| C7 | Auto-actions: права проверяются только при явной декларации (иначе allow); роль `read_only` получает `role:admin`; `resolved_by` в HITL берётся из тела запроса | P1 | `dsl/commands/action_registry.py:118-160`; `api/generator/auto_register.py:274-296`; `endpoints/hitl.py:193-196` | S-MISS-06 | перепроверка |
| C8 | WAF/SSRF: `strict=True` с пустым allowlist разрешает всё (против docstring); при недоступном конфиге — разрешающая политика; резолва DNS нет; allowlist в prod сам содержит внутренние хосты (`clickhouse`, `jupyterhub`); фрагмент ответа отражается в тексте 400 | P1 | `core/net/waf.py:190`; `core/net/outbound_http.py:63,77`; `core/net/url_guard.py:315-328`; `config_profiles/prod.yml:271-272` | BS-02 | перепроверка |
| C9 | Сессии JWT нельзя отозвать: у login-токенов нет `jti`, blacklist выключен по умолчанию, endpoint'а logout нет, механизмы отзыва в `decode` никем не вызываются; step-up подписан тем же секретом и имеет захардкоженный fallback-ключ | P1 | `core/auth/jwt_backend.py:98`; `core/config/security.py:128`; `middlewares/login_step_up.py:67-81` | BS-06 | перепроверка |
| C10 | Client IP определяется несовместимо: rate-limit входа доверяет `X-Forwarded-For` (обходится заголовком), admin-allowlist смотрит только peer IP (в prod — loopback); механизма доверенного прокси нет | P1 | `middlewares/login_step_up.py:167-174,280`; `dependencies/login_ratelimit.py:94-97`; `middlewares/admin_ip.py:72-73` | BS-04 | перепроверка |
| C11 | PII в потоках: `_safe_sanitize` fail-open всегда; флаг `pii_streaming_fail_closed` по умолчанию выключен и отсутствует в профилях; AI-стрим идёт без редактирования | P1 | `security/pii_streaming.py:140-175`; `features/security.py:42-54`; `endpoints/ai_stream.py` | FT-03 (уточнена) | перепроверка |
| C12 | `RestrictedUnpickler` разрешает `builtins` и блокирует только шесть имён (`getattr`, `open` проходят); формат pickle доступен из DSL | P1 | `core/security/restricted_unpickler.py:45-64,88-117` | S-MISS-05 | перепроверка |
| C13 | WebSocket не биндит tenant: для маршрутов с ORM-шагами без `tenant_aware` и без политики прав principal работает без фильтра | P2 | `entrypoints/websocket/ws_handler.py`; `sqlalchemy_filter.py:893-895` | BS-07 (уточнена) | перепроверка |
| C14 | Гейт `check_auth_coverage.py --strict` на HEAD выходит с кодом 1 (18 строк, часть — ложные: router-level `dependencies` не распознаются) — барьером не является | P1 | `tools/check_auth_coverage.py:240-296` | S-MISS-02 | лично |
| C15 | Прочее: `AuthValidateProcessor` при `required=True` без `request` молча пропускает; тело POST логируется в base/dev (пароль логина в открытом виде, уровень debug); `ShellExecProcessor` проверяет только `argv[0]`; `audit_log` буферизует тело до аутентификации; `RpaPolicyMiddleware` защищает префикс без HTTP-роутов | P2 | `processors/security.py:124,133-137`; `middlewares/request_log.py:89,181`; `rpa/system.py:97-111`; `middlewares/audit_log.py:81-90` | BS-09, BS-11, гипотезы 7, 8, 11 отчёта BS | перепроверка |

Проверено и признано работающим: глобальный HTTP-guard; tenant-разрешение
fail-closed на заголовках; ORM tenant-фильтр и RLS-скоуп; JWT с whitelist
алгоритмов; Argon2id для ключей; HMAC для webhook'ов с окном 300 с; CSRF
double-submit; defusedxml везде; параметризованный SQL; `SandboxedEnvironment`
для шаблонов DSL; security headers; restricted Pod SecurityContext; подпись и
верификация образа в конвейере (на HEAD шаги пропущены из-за Trivy); hash-chain аудита.

### 3.4 Конфигурация и флаги

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| D1 | У 175 из 365 булевых настроек описание говорит «default-OFF» при `default=True` (среди них `inbox_fail_closed`, `rls_postgres_enforce`, `routes_capability_gate_strict`, `clamav_enabled`); обратных расхождений 0; docstring `FeatureFlags` обещает «все default-OFF» при 226 из 262 включённых | P1 | `core/config/services/outbox.py:45-51`; `core/config/waf.py:60-64`; `features/__init__.py:123` | RD-03 | перепроверка |
| D2 | До 127 из 262 feature-флагов не имеют потребителя, в том числе с security-семантикой (`auth_mtls_client`, `workflow_mtls_enabled`, `vault_rotation_enabled`, `dlq_replay_rbac`, `cdc_enabled`); runbook по mTLS советует включить нерабочий флаг | P1 | `features/auth.py:18-20`; `docs/runbooks/temporal-mtls-rotation.md:42`; `core/cdc/registry.py:32` | RD-02 (уточнена) | перепроверка |
| D3 | 227 полей настроек без читателя; 113 прямых `os.getenv` вне `core/config` в 67 файлах; `cb_failure_threshold`, `cb_recovery_seconds` задаются в профиле впустую | P2 | `core/config/integration_base.py:254,262`; `services/llm.py:72,77`; `config_profiles/base.yml:885-886` | RD-07 | перепроверка |
| D4 | Валидатор профиля `validate_profile_config` (включая проверки CRITICAL для prod) на старте приложения не вызывается — только из тестов и ручной команды `manage.py` | P1 | `core/config/validator/profile_merge.py`; `manage.py:475`; в `src` вызовов нет | RD-08 | лично |
| D5 | Настройки-фантомы: `graphql_settings.max_query_depth/max_query_complexity/query_timeout_s` не используются; `grpc.max_message_size_bytes` не используется; `MCP__HTTP_ENABLED` из README не работает (нужно `MCP_HTTP_ENABLED`) | P2 | `core/config/services/graphql.py:29-32`; `core/config/services/queue.py:255`; `README.md:140` | FT-05, FT-10, DOC-06 | перепроверка |
| D6 | Старт «best-effort»: 113 из 133 широких `except` в composition root гасят сбой; `/ready` не видит деградации старта (workflow-рантайм, загрузчики, `register_app_state`) | P1 | `plugins/composition/lifecycle/startup.py:83`; `setup_infra/health.py:216-222` | RD-05 (уточнена) | перепроверка |

### 3.5 Наблюдаемость и эксплуатация

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| E1 | Дашборды и runbook по DLQ построены на метриках без эмиттеров (`dlq_depth`, `dlq_writes_total`, `dlq_replay_total`, `outbox_*_total`); зарегистрирована только `queue_dlq_depth` — рост очереди недоставленных сообщений не виден | P0 | `observability/grafana/dlq_per_transport.json`, `outbox_dlq_depth.json`; `observability/metrics.py:183` | D-MISS-01 | лично |
| E2 | SLO-алерты не поставляются: `slo_burn.yaml` только ручным копированием; recording rule фильтрует по метке `status`, тогда как метрика объявлена с `status_code`; имена алертов в runbook'ах не совпадают с правилами; `prometheusRule.enabled: false` | P1 | `observability/alerts/slo_burn.yaml:18`; `ops/prometheus/rules/…recording-rules.yaml:64-67`; `application/monitoring.py:27` | PR-06 | перепроверка |
| E3 | Backup/restore: CronJob'а нет ни в чарте, ни в compose; `backup_pg.sh` выходит с кодом 0 без выгрузки; каталог не смонтирован при read-only ФС; runbook ссылается на несуществующие скрипты; restore только в `_restore` и без GRANT. RPO ≤ 1 ч / RTO ≤ 30 мин ничем не обеспечены | P0 | `ops/backup/backup_pg.sh:65-74`; `docs/runbooks/disaster_recovery.md:4,50,80,150-151` | P-MISS-05, DOC-09 | перепроверка |
| E4 | HPA воркера смотрит на внешнюю метрику без источника — масштабирование не происходит никогда | P1 | `templates/hpa-worker.yaml:15-24` | P-MISS-04 | перепроверка |
| E5 | Ответы 401/403/503/504 формируются 27 middleware, стоящими внутри request-id, — клиент не может назвать идентификатор запроса, аудит пишет `n/a`; имена слоёв в docstring инвертированы относительно фактического порядка | P1 | `middlewares/setup_middlewares.py:29-31`; `middlewares/registry.py:75-84`; `middlewares/auth_required.py:216-232` | RD-04 | перепроверка |
| E6 | Сбои фоновых задач логируются без stack trace | P2 | `core/utils/task_registry.py:124-131`; `dispatcher.py:258-261` | BC-11 | перепроверка |

### 3.6 CI/CD и supply chain

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| F1 | `uv.lock` рассинхронизирован с `pyproject.toml` — 9 workflow падают на шаге окружения | P0 | раздел 2.1 | — | лично |
| F2 | orjson 3.12.0 — критические CVE без исправленной версии; filelock 4.2.10 — 30 advisory; `image` падает на Trivy (порог HIGH/CRITICAL) | P0 | раздел 2.2 | — | лично |
| F3 | Семь шагов `lint.yml` (все DSL-гейты, кардинальность метрик, долг флагов) стоят с `continue-on-error: true` — merge не блокируют | P1 | `.github/workflows/lint.yml:202-207,320-347` | F-MISS-02 | лично |
| F4 | `integration-services.yml` не входит в `REQUIRED`, запускается по фильтру путей, без `merge_group`; живые testcontainers-тесты Kafka/RabbitMQ всегда skip — `pika` и `kafka-python` не объявлены; Oracle-тест skip с моком; chaos-тесты для брокеров — тавтология `X or not X` | P1 | `.github/workflows/release-gate.yml:109-117`; `tests/integration/test_testcontainers_smoke.py:95-186` | PR-05, FT-01, F-MISS-05 | перепроверка |
| F5 | `zap-api` падает всегда; `perf-gate` и `api-fuzz` не проверяют продукт; `perf.yml` запускает несуществующие `manage.py serve` и ждёт `/api/v1/health`; baseline `.baselines/perf.json` — заглушка | P1 | `.github/workflows/zap.yml:45`; `perf.yml:46,49`; `.baselines/perf.json:5,11` | PR-07 | лично |
| F6 | Релизный путь не проходил ни разу: тегов `v*.*.*` нет; chart 1.0.0 при пакете 0.20.0; Trivy блокирует Sign/Verify/Promote | P1 | `Chart.yaml:7-8`; `values.yaml:10`; `pyproject.toml:3` | PR-09 | лично |
| F7 | Карантин flaky-тестов просрочен (12 `expires` в прошлом) и чекер нигде не вызывается; SKIPPED в mutation-гейте даёт зелёный job; глобального `--timeout` нет | P2 | `tools/checks/flaky_allowlist.toml:35-62`; `lint.yml:417-440` | PR-10 | перепроверка |
| F8 | GitHub Actions закреплены по тегам, а не по SHA (в конвейере с правами `packages: write`); dependabot без экосистемы `docker` | P2 | `grep -rE "uses: .*@[0-9a-f]{40}" .github/` — пусто | P (чеклист) | перепроверка |

### 3.7 Документация и поддержка человеком

Из 31 проверяемого утверждения в документации верно 15 (48 %), неверно 13,
устарело 3; почти все неверные — то, что человек копирует: маршруты, команды, имена.

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| G1 | Аварийные runbook'и опираются на несуществующее: не менее 18 эндпоинтов (`/api/v1/admin/dlq*`, `feature-flags/disable`, `system/info`, `api-keys/{id}/revoke`), 10 make-целей (`freeze-tenant`, `security-review`, `test-e2e`), 5 файлов, метрики. Замена «на `/api/v1/auto/replay.*`» неверна — это in-memory буфер, а не DLQ | P1 | `docs/runbooks/feature-flag-kill-switch.md:55,61,79`; `docs/runbooks/dlq-replay.md:25,39` | DOC-01 | перепроверка |
| G2 | Про DLQ/replay workflow документы противоречат коду: `docs/workflows/index.md` и `dlq-replay.md` отрицают переигровку шага, HITL-runbook описывает её верно; код реализует ADR-0408; ADR-0403 без пометки о замене; docstring `pg_runner_backend.py:47,116` устарел и воспроизводит ошибку | P1 | `docs/workflows/index.md:448-463`; `workflow/pg_runner_backend.py:284-314` | DOC-02 | перепроверка |
| G3 | README ведёт на несуществующие `POST /api/v1/dsl/dispatch` и `POST /api/v1/orders/`; smoke-проверка `tools/probe_smoke.py:134-135` проходит на несуществующих путях (401 приходит до маршрутизации) | P1 | `README.md:145,389,410-415` | DOC-03 | перепроверка |
| G4 | Туториалы 00/01/02 и CONTRIBUTING: `manage.py serve`, `GET /api/v1/health`, `make test`, `make test-cov` не существуют; `make new-service` пишет в каталоги `src/services/`…, которых нет; `manifest_v11` отсутствует | P1 | `docs/tutorials/00_getting_started.md:30,34-35`; `tools/codegen_service.py:76-83`; `CONTRIBUTING.md:36-42` | DOC-05 | перепроверка |
| G5 | Kill switch: `POST /admin/feature-flags/toggle` меняет состояние одного процесса (в поде 4 worker'а, состояние теряется при рестарте); распространение через Redis есть только для другого переключателя; 4 из 7 «критических» флагов в таблице не существуют | P1 | `core/state/runtime.py:12`; `values.yaml:58`; `endpoints/admin_feature_flags.py:47-64` | DOC-04 (уточнена) | перепроверка |
| G6 | Backup/DR: расписания нет, отметки о выполненной DR-проверке (restore) в runbook нет (см. E3) | P0 | `docs/runbooks/disaster_recovery.md:154` | DOC-09 | перепроверка |
| G7 | Admin-API плагинов всегда отдаёт демонстрационные данные — реестр не подключён, признака mock в ответе нет | P1 | `endpoints/admin_plugins/helpers.py:42-66`; `endpoints.py:53-70` | R-MISS-01 | перепроверка |
| G8 | Индекс ADR: 241 слот из 397; генератор матчит только `ADR-NNNN — ` (тире), 159 файлов с двоеточием выпадают; статусы Superseded не проставлены | P2 | `docs/adr/INDEX.md`; `tools/generate_adr_index.py:26` | DOC-08 (уточнена) | перепроверка |
| G9 | Сайт документации: 777 из 1133 страниц недостижимы из навигации, но публикуются; пять разделов навигации — заглушки с остатком shell-команды в заголовке | P2 | `mkdocs.yml:21-26,76-85`; `docs/security/index.md` | DOC-11, D-MISS-05 | перепроверка |
| G10 | `routes/README.md`: несуществующие `/api/v1/demo/echo`, `/api/v1/demo/health`, 4 битые ссылки; `source:` в YAML не подключает HTTP-путь | P2 | `routes/README.md:6,37-48` | RD-06 | перепроверка |
| G11 | Сложность: `_load_one` 243 и 254 строки, `_patch_rpc_methods` 286, `_register_pools_in_unified_manager` 320; `FormatConvertProcessor.__init__` — 17 параметров | P2 | `services/routes/loader.py:278`; `entrypoints/grpc/grpc_server/__init__.py:38` | RD-09 | перепроверка |
| G12 | Тесты держатся на 13 autouse-сбросах глобального состояния; 7 констант вида `EXPECTED_*_FIELD_COUNT` (на HEAD; перепроверщик насчитал 6 — седьмая записана в скобках); рэтчет координат процесса смотрит только `*.py` (93 упоминания в toml/yaml/md/json/sh внутри сканируемых корней, 35 в `ops/`) | P2 | `tests/unit/conftest.py`; `tests/unit/test_history_marker_ratchet.py:118-122` | RD-10, RD-11 | перепроверка |
| G13 | Параметры приняты и игнорируются: `.variable(key, default)`, `should_allow(route, policy)`, `TenantSLO.for_tenant(tenant_id)` | P2 | `dsl/builders/variable_mixin.py:38-57`; `breaker_policy_adapter.py:170-175` | R-MISS-04 | перепроверка |

### 3.8 Архитектура

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| H1 | Ядро не domain-agnostic: банковский домен в `src/backend` (`ai_banking`, `services/integrations/{skb,dadata}.py`…), composition root импортирует три reference-плагина `core_entities` (orders, users, orderkinds); параллельно в `extensions/` плагины `credit_pipeline`, `skb`, `dadata` уже есть, клиент СКБ продублирован | P2 | `dsl/engine/processors/ai_banking/credit.py:1`; `plugins/composition/service_setup.py:254-258` | AR-01 (уточнена) | перепроверка |
| H2 | `core` зависит от 64 нижележащих модулей: 56 в allowlist (58 записей), 7 в исключениях, 1 невидима гейту; пределы рэтчета 167/250 при долге 58 | P2 | `tools/check_layers_allowlist.txt`; `tests/unit/test_layer_violations_count.py:30,33` | AR-03 | перепроверка |
| H3 | Гейт слоёв не проверяет `ast.Import` (каждый `import src.backend.x` пропускается); шесть корней (`sdk`, `cli`, `ai`, …) вне матрицы | P2 | `tools/check_layers.py:273-278,219-221` | AR-04 | перепроверка |
| H4 | `RouteBuilder`: 37 прямых баз, MRO 83, 467 методов, 12 публичных коллизий имён (по уточнённой формулировке перепроверщика — 11 реальных, с разными сигнатурами) | P2 | `dsl/builders/base/__init__.py:96-134` | AR-06 (уточнена) | перепроверка |
| H5 | 145 классов исключений вне таксономии `BaseError` — теряется детерминированный маппинг кодов | P2 | `core/errors.py`; `infrastructure/registry.py:63,67` | AR-08 | перепроверка |
| H6 | Процессоры, зарегистрированные плагином, недоступны из YAML-маршрутов; `.routing_slip()` передаёт процессору реестр с несовместимым контрактом; capability `processor.override` нигде не проверяется; у `EventBusFacade` и фасада СКБ проверка capability не подключена | P2 | `dsl/yaml_loader/build.py:131-158,414-428`; `dsl/builders/eip/routing.py:149-160`; `core/messaging/eventbus/facade.py:14-15` | A-MISS-02, A-MISS-03, A-MISS-05, AR-02 | перепроверка |
| H7 | `temporalio` импортируется в 9 файлах `dsl` вне слоя workflow; фактический путь регистрации процессоров — deprecated-реестр | P3 | `dsl/workflow/compiler/emitter.py`; `dsl/engine/plugin_registry.py:37-41` | AR-09 | перепроверка |
| H8 | Два пакета testkit, два pytest11 entry-point, коллизии фикстур `har_recorder`, `har_cassette_path` | P3 | `pyproject.toml:796-798` | AR-10 | перепроверка |
| H9 | Admin-API плагинов читает `app.state.plugin_loader_v1`, который никто не устанавливает; `helpers.py:121` импортирует `src.backend.main`, где на уровне модуля создаётся приложение | P2 | `endpoints/admin_plugins/helpers.py:121-123`; `endpoints/plugin_inventory.py:43` | A-MISS-04 | перепроверка |

### 3.9 Функционал и зрелость

| ID | Находка | Приор. | Доказательство | Источники | Проверено |
|---|---|---|---|---|---|
| I1 | Шлюзы Tier-A (Oracle, RabbitMQ, Kafka, S3/MinIO) не проверяются на живых системах ни в обязательном, ни в необязательном CI | P1 | см. F4 | FT-01 (уточнена) | перепроверка |
| I2 | 153 из ~421 процессора наследуют `to_spec → None`; `Pipeline.to_dict` молча теряет их с warning (известно с 2026-12-01); `docs/dsl/index.md` обещает несуществующие `route.invoke_llm()`, `route.from_db()`, категорию `calendar_ics` | P2 | `dsl/engine/processors/base.py:594-602`; `dsl/engine/pipeline.py:151-173`; `docs/dsl/index.md:35,42-43,54,89` | FT-08 (уточнена) | перепроверка |
| I3 | MQTT-вход не стартует (handler создаётся, `start()` не вызывается); `entrypoints/scheduler` и `ImapMonitor` — legacy без потребителей; входящая почта работает через `EmailSource` | P3 | `plugins/composition/di.py:246`; `entrypoints/mqtt/mqtt_handler.py:50-53` | FT-06 (уточнена) | перепроверка |
| I4 | MCP выключен во всех YAML-профилях и в helm (G7 в `PROD_READINESS_GAPS.md`); README называет неверное имя переменной | P3 | `config_profiles/base.yml:712-715` | FT-07 (уточнена) | перепроверка |
| I5 | GraphQL: hand-written схема мертва (классы без декораторов), `/api/v1/graphql` строится только из actions с graphql-транспортом — таких нет | P3 | `entrypoints/graphql/schema.py:134,197` | FT-05 (уточнена) | перепроверка |
| I6 | Портал: 9 страниц показывают «endpoint не реализован» по ADR-0425, включая операторские (очереди брокеров, деградация, RLS-инспекция) | P3 | `src/frontend/streamlit_app/pages/67_Задачи.py:45-47` | FT-09 (уточнена) | перепроверка |

### 3.10 Находки живого запуска (2026-12-21)

Найдены при первом запуске приложения в CI-профиле (`tools/checks/ci_app.py`),
вне реестра первого раунда. «Состояние» — на дату проверки.

| ID | Находка | Приор. | Доказательство | Состояние |
|---|---|---|---|---|
| J1 | SIGTERM не останавливал приложение ни под uvicorn, ни под granian: хук lifespan подменял обработчик сервера; воркеры granian убивались по таймауту без drain и lifespan shutdown | P0 | замер на `dev_light`: 4 конфигурации — нет выхода за 30 с, после правки 0,2–2,9 с; ADR-0458 | исправлено (`5f6ae35dc`) |
| J2 | Писатель лог-синка создавал event loop на каждую sync-запись; на DEBUG создание loop само пишется в лог — самоподдерживающийся цикл: около 350 loop/с на простое, старт 21–35 с | P1 | замер: 7985 записей «Using selector» за 25 с → 2; старт 3–8 с | исправлено (`4238e531c`) |
| J3 | Оба маскеровщика ответов (`DataMaskingMiddleware` — всегда, `PIIMaskingResponseMiddleware` — флагом) переписывают все JSON-тела; PHONE, INN и CARD срабатывали внутри UUID и trace-id: портилось 17–21% идентификаторов, `error_id` в каждом пятом ответе 401 | P0 | `core/security/pii_patterns.py`; выборка 3000 UUID: 0 после правки | паттерны исправлены (`a9540189c`); цена — значение, приклеенное дефисом к слову («NDFL-7707083893»), больше не маскируется ни в ответах, ни в логах; эвристика фамилий («Логистический» → «***») и сама политика сплошного маскирования — решение 10 |
| J4 | Гейт фаззинга был ложнозелёным: `--exitfirst` удалён в schemathesis 4.x (команда падала), разбор консольного вывода не видел нарушений, allowlist сравнивал число записей, а не совпадения | P1 | `tools/api_fuzz_runner.py`; живой прогон: exit 0 при коде schemathesis 1 | исправлено (`d54f9c016`): JSON-отчёт, fail-closed, allowlist по `check` и `endpoint` |
| J5 | 401 не соответствовал объявленной схеме (нет `code`); необъявленный метод на публичных GET-путях давал 403 от CSRF вместо 405 | P1 | ST108 на всех защищённых операциях, ST204 на 5 путях | исправлено (`370f396ac`, `0280f345b`) |
| J6 | `/webhooks/*` без `webhook_signature_secrets` отвечают 503, статус не объявлен в OpenAPI | P1 | ST101 и ST103 на 5 операциях | исправлено (`84fd2cdb8`, `390cd1162`, `8ee2b0bfa`, `6e28c4520`): операции под `/webhooks/` получают 503 в `annotate_error_responses` — там же, где 401/403 от middleware (ADR-0422); тест на коде до правки перечисляет все пять операций без 503. Попутно: 503 роутера источников для незапущенного источника отдавал тело `{"detail": …}` без `code` и без идентификаторов корреляции — теперь общий конверт. Поведение без секрета (fail-closed 503) не менялось; остальное по B8 — в 3.8 |
| J7 | Фазы старта импортируют несуществующие модули `infrastructure.observability.logsink` и `services.audit.chain_verifier`: WARNING на каждом запуске во всех профилях; периодической проверки HMAC аудита не существует | P1 | `plugins/composition/lifecycle/startup_phases/observability.py:129,147` | исправлено (`fix/startup-phantom-phases`, ADR-0459): `phase_logsink_router` удалена (маршрутизацию логов настраивает конфигурация логирования); импорт Sentry исправлен на `sentry_init` — при `SENTRY_ENABLED=true` Sentry инициализируется; периодическая проверка HMAC запускается последней фазой старта (`services.phase_audit_hmac_verify` → `try_start_default` с фабрикой сессий основной БД); тест `test_phase_imports_resolve` запрещает импорты несуществующих модулей. Предел: `verify()` держит всю таблицу в памяти — решение 21 |
| J8 | В `dev_light` без миграций диспетчер outbox логирует ERROR с трассировкой каждые 2 с — нет backoff на уровне цикла | P2 | `messaging/outbox/dispatcher.py:252-268` | исправлено (`fix/outbox-dispatcher-backoff`): подряд идущие неудачные итерации удваивают паузу до 60 секунд (или `poll_interval`, если он больше), удачная итерация возвращает `poll_interval`; ожидание прерывается `stop()`. Причина самой ошибки (в `dev_light` без применённых миграций нет таблицы outbox) отдельной правкой не закрывалась |
| J9 | `testcontainers[rabbitmq]` не объявлен в зависимостях: тесты RabbitMQ всегда skip, в CI брокер не проверяется | P1 | `pyproject.toml:567`; прогон теста: 2 skipped, «testcontainers[rabbitmq] не установлен» | тест переписан на aio-pika (`2e7ae2dce`) и пропускается до объявления extra (решение 11) |
| J10 | Локальный compose-prod: `compose-app-1` не проходит healthcheck (`curl` exit 7) и перезапускается — 1646 перезапуска на момент проверки; в логах Vault по `127.0.0.1:8200` из контейнера | P0 | `docker inspect compose-app-1` | не исправлено; относится к 2.8 (A10) |
| J11 | ADR-0306 (Accepted) требует `except (A, B):`, ADR-0304 и KNOWN_ISSUES объявляют `except A, B:` канонической формой (PEP 758, Python 3.14); статический анализ на версии ниже 3.14 даёт ложные «блокеры» | P3 | `docs/adr/0306-w0-py2-except-syntax-migration.md:3-9`; `pyproject.toml:9` | статус ADR-0306 не обновлён — за владельцем |
| J12 | `perf.yml`: `grafana/k6-action` — docker-действие, k6 выполняется в контейнере, и `BASE_URL=http://127.0.0.1:8000` указывает на сам контейнер, а не на приложение раннера; до этого workflow вызывал несуществующий `manage.py serve` — нагрузка никогда не доходила до приложения | P1 | `action.yml` действия v0.3.1 (`using: 'docker'`); локальный прогон новой командой: p(95) 10,7 мс, ошибок 0%, 440 RPS | исправлено (`0c4c4f5bd`) |
| J13 | `zap.yml`: приложение не поднималось, действие не могло открыть цель; кроме того, действие по умолчанию создаёт issue с отчётом, а права `issues` у workflow нет — падало при любом результате; `-a` в `cmd_options` — это альфа-правила, а не активный скан; указанный файл правил отсутствовал | P1 | `action.yml` и `dist/index.js` действия v0.10.0; локальный пассивный скан: 116 PASS / 4 WARN, после правок 119 PASS / 0 WARN | исправлено (`0286ba8a2`); активный скан — решение 12 |
| J14 | Заголовок `Cross-Origin-Resource-Policy` не выставлялся ни на одном ответе | P2 | правило ZAP 90004; `curl` по 10 маршрутам | исправлено (`7a7f61e09`) |
| J15 | Тело 401 middleware подписи webhook (`{"detail": …}`) не соответствовало объявленной схеме ошибки; до J6 путь был закрыт ответом 503 | P1 | ST108 на 5 операциях `/webhooks/*` | исправлено (`cdf886ea3`) |
| J16 | Лаунчер CI-профиля: общий pid-файл для всех экземпляров — `stop` одного снимал другой, а настоящий экземпляр оставался работать; `SIGKILL` завершался ошибкой, если процесс ушёл между проверкой и сигналом | P2 | два потерянных экземпляра после параллельных прогонов; `ProcessLookupError` в `stop` | исправлено (`f29915635`) |
| J17 | Каталоги тестов с `__init__.py` при `tests/` и `tests/unit/` без него pytest 9.2 регистрирует в `sys.modules` под короткими именами: `tests/unit/tools` и `tests/unit/plugins` затеняли пакеты репозитория, `tests/unit/mcp` и `tests/unit/telegram` — одноимённые библиотеки; в основном `.venv` подмену маскировала редактируемая установка | P1 | `INTERNALERROR: No module named 'tools.checks'` в `tests/conftest.py:30` без опции; `__package__ == 'tools'`; без опции 26 и 14 модулей под короткими именами в `tests/chaos` и `tests/smoke` | исправлено (`d88a9a02e`): `consider_namespace_packages`, рэтчет `tests/unit/tools/test_import_naming.py` |
| J18 | `tests/unit/tools/test_check_no_new_optional_tenant.py` переписывает отслеживаемый `.baselines/optional_tenant_baseline.json` при прогоне — дерево становится грязным; поле `line` в baseline устарело после сдвига строк в `dsl/portal/builder_facade.py` (154 → 150, 207 → 203) | P2 | один файл теста: 11 passed, `git status` — baseline изменён | исправлено (`bdaa0502c`, `27ce36327`): restore перегенерацией удалён, фикстура-страж сверяет baseline побайтово, устаревшие `line` обновлены |
| J19 | `test_structlog_pipeline_dispatches_to_sink` уходит в бесконечную рекурсию «stdlib → structlog → stdlib»: тест наследовал фабрику логгера проекта, а маркера structlog-записи в цепочке процессоров не было; мост `_StdlibRecordHandler` повторял запись по кругу, наращивая её поля. Полный прогон по группам обрывался на группе `log_sinks` вместе с запустившей оболочкой, интерактивная сессия падала по памяти | P1 | группа в подробном режиме: 27 passed, далее таймаут 60 секунд, стек повторяет `logging` → `emit` → `_emit_through_structlog` | исправлено (`fix/log-bridge-recursion`): в тесте фабрика логгера задаётся явно; мост хранит на поток признак повторного входа и пишет такую запись в stderr, минуя structlog; новый тест на коде до правки падает по таймауту |

### 3.11 Первый реальный прогон CI на GitHub (34141ca56, 2026-12-21 — 2026-12-23)

До этого раздела состояние CI оценивалось только локально. Пуш владельца
`34141ca56` (2026-12-21) дал первые запуски на раннере. Зелёные на раннере:
`zap-api`, `api-fuzz`, `perf-gate`, `type`, `sbom`, `adr-sync`, `stubs-drift`,
`sprint-health`, ночной `ai-eval-nightly` — правки волны 1 для ZAP, фаззинга и
perf-gate подтверждены. Красные — ниже; «Состояние» на 2026-12-23.

| ID | Workflow: job: шаг | Причина (доказательство) | Состояние |
|---|---|---|---|
| CI-1 | `test`: pytest (grouped) | Job отменён сигналом выключения runner через 14,5 минуты после старта; лимит `timeout-minutes: 45` не достигнут, причина выключения runner по логу не видна. До отмены: тесты читают файлы по абсолютному пути `/home/user/dev/gd_integration_tools/...` (`tests/integration/test_http_endpoints.py`, `.../endpoints/test_admin_router_coverage.py`, `.../graphql/test_context_propagation_e2e.py` — `FileNotFoundError`); `test_replay_registry_real_sdk.py::test_temporal_sdk_locked_version_is_1_34` ждёт 1.34, в lock 1.38.0; `test_release_workflow_evidence.py` — «в tests/conftest.py не найден словарь test_env», список REQUIRED; `test_doc_references.py` — новые битые ссылки из docs на `src/backend`; `test_phase4_staging_runbook_prerequisites_documented`; `test_format_convert_runtime.py` ×2. Абсолютные пути исправлены (`0e79e4b3e`) | исправлено по всем причинам падения: абсолютные пути (`0e79e4b3e`), свидетельство релиза (`45843f7e6`, `699a66533`), baseline ссылок на удалённый `lifecycle/signals.py` (`ccee97dcd`), пин Temporal 1.38 (`f8da761b9`), markdown ×2 (`b85d57cda`: без пакета тесты пропускаются с причиной, CI-17). Проверит следующий прогон после пуша |
| CI-2 | `lint`: Object authorization matrix | `check_object_authorization.py --strict`: владение объектом проверяют 13,4% маршрутов, 130 выборок `get(id)` без фильтра тенанта. Честный красный — та же открытая позиция «Object authorization gate» | за владельцем; ослаблять гейт нельзя |
| CI-3 | `lint`: mutation score (mutmut, ADR-0452) | `mutmut run` завершался с кодом 1 на этапе «Listing all tests»: `AttributeError: 'Function' object has no attribute '_nodeid'` — mutmut 3.7.0 читает приватный атрибут pytest, удалённый в pytest 9. Счёт не измерялся, а workflow показал «FAIL — mutation score ниже baseline»: упавший прогон маппится на FAIL намеренно (`test_fail_when_mutation_run_failed`). Лог получен позже через jobs API | исправлено (`735cc0c5d`): третья заплатка в `tools/checks/run_mutmut.py` — `item._nodeid` → `item.nodeid`. Мини-проект в изолированном окружении (pytest 9.2.0, mutmut 3.7.0): до — AttributeError, exit 1; после — exit 0, мутанты классифицированы. Полный прогон и сравнение с baseline проверит CI; обновление mutmut в lock — за владельцем |
| CI-4 | `integration-services`: Service-dependent tests | `env.py` миграций берёт адрес из настроек с префиксом `DB_`, а фикстура `pg_engine_with_alembic` и `test_alembic_pg_upgrade.py` передают `DATABASE_URL`, который настройки не читают: в CI миграции шли на `localhost:5432` (`Connect call failed`). Локально с PostgreSQL на 5432 такой тест выполняет миграции на dev-базе, а не на контейнере. В `src/backend` и манифестах `DATABASE_URL` не используется | исправлено (`944735787`): миграции запускаются отдельным процессом с `DB_*` контейнера |
| CI-5 | `security`: uv audit gate | 2026-12-21: 19 advisory, 15 ID вне allowlist; локально 2026-12-23: 41 advisory в 8 пакетах, 21 ID вне allowlist. С исправлениями: `mlflow`/`mlflow-skinny` 3.17.2 → 3.18.0, `transformers` 5.17.0 → 5.25.0, `wcmatch` 11.0.1 → 11.2, `virtualenv` 21.14.5 → 21.14.10, `zeep` 4.3.3 → 5.0.0 (XML Signature Wrapping в WS-Security); без исправления — `pillow` 13.0.0; `chromadb` 1.5.9 — 8 advisory, все в allowlist | за владельцем: правка `uv.lock` |
| CI-6 | `security`: SBOM diff gate | `[FAIL] Too many new components: 289 > 20` (добавлено 289, удалено 287, +2). Baseline `.baselines/sbom.baseline.json` от 2026-09-14 собран из другого окружения, не из окружения джобы, и не пересобирался. Лицензии: 0 нарушений, 7 неизвестных | исправлено (`2bc106934`): baseline принят в окружении джобы — изолированный venv из `uv.lock` с теми же extras (`dev-light`, `security`). Прежний baseline содержал системные пакеты Ubuntu (`cloud-init`, `ufw`, `python-apt`), `poetry`, `celery`, `playwright` — и не содержал 131 пакета, который реально ставит джоба. Воспроизведение до правки — 358 компонентов, +289/−287, 7 без лицензии, ровно отчёт CI; после — +0/−0, `RESULT: PASS` |
| CI-7 | `image`: Scan (release: Trivy по digest) | Скан дошёл до конца, exit 1: в образе `ghcr.io/…@sha256:0982625c…` 61 алерт — 23 HIGH, 27 MEDIUM, 11 LOW, все с исправлением (SARIF в code scanning). ОС (базовый образ закреплён digest от 2026-11-18): семейство util-linux `2.38.1-5+deb12u3` → `deb12u4`, glibc `2.36-9+deb12u14` → `deb12u15`, pam `1.5.2-6+deb12u2` → `deb12u3`, shadow `1:4.13+dfsg1-1+deb12u2` → `1:4.13.1+dfsg1-0+deb12u1`, zlib, zstd → `+deb12u1`. Python: `msgpack` 1.1.2 → 1.2.1+, `urllib3` 2.7.0 → 2.8.0, `setuptools` 70.3.0 → 78.1.1. Следствие: Sign, Verify, Promote пропущены — это незакрытая часть F2 | за владельцем: digest базового образа, `uv.lock` |
| CI-8 | `security`: Trivy fs (не блокирует) | `brace-expansion` 2.1.1 — 5 HIGH, `mlflow` 3.17.2 — HIGH, `semver` 7.8.1, `wcmatch` 11.0.1 | не исправлено |
| CI-9 | `docs-publish`: Deploy to GitHub Pages | `mike deploy --push --update-aliases latest latest`: «duplicated version and alias» | исправлено (`fc10cb158`): push в master публикуется версией `dev`, тег — под своим именем, алиас `latest` указывает на последнюю публикацию; добавлен `mike set-default` — без него в корне ветки нет редиректа и корень сайта отдаёт 404. Локально mike 2.2.0 в изолированном репозитории: прежняя команда — `duplicated version and alias`, exit 1; скрипт шага — три сценария (push в master, тег, снова push) с exit 0; ручной запуск выполняется только с master. По независимому ревью из baseline SBOM убран `file:///`-путь корневого пакета. На GitHub Pages сайт не включён (API отдаёт 404), ветки `gh-pages` нет — решение 16 |
| CI-10 | `release-gate`: aggregate-required-status | Aggregate upstream checks — следствие CI-1…CI-9 | следствие |
| CI-11 | `perf` (schedule): locust-headless | 100% ответов 401 на `/api/v1/admin/routes` и `/api/v1/admin/actions` — профиль locust идёт на admin-пути без учётных данных, нагрузка до приложения не доходила; по артефакту `locust-summary` 401 получали все четыре пути, включая `/api/v1/health` и `/api/v1/readiness` — таких маршрутов нет (с ключом 404) | исправлено (`ef9b85da9`): профиль переведён на публичные пробы `/health/live` и `/health/ready`; административные пути нагружаются только с `PERF_API_KEY` (workflow передаёт фиктивный ключ приложения), отказ на них — любой статус, кроме 200. Живой прогон против приложения, поднятого лаунчером CI (20 пользователей, 6 секунд): без ключа — только пробы, 0 отказов; с ключом — административные пути 200, 0 отказов. Наблюдение (локальная машина, включён недоступный Vault): при 20 пользователях медиана `/api/v1/admin/routes` ≈ 570 мс, максимум 2,3 с; `/health/ready` под той же нагрузкой — медиана ≈ 2,8 с, максимум 4,9 с, дважды 503. Сверить с прогоном на раннере |
| CI-12 | `pre-prod-nightly`: pre-prod-check | PASSED 23/37, WARN 7, SKIPPED 3, FAILED 4: «coverage ≥50%» — `coverage.xml` не найден; «SBOM» — `cyclonedx-py` нет в PATH; «feature-flags audit» — 1 нарушение; «ConfigValidator» — Traceback | исправлено (`23976bc90`, `70a8a2ac0`, `e364f4a88`): гейт покрытия без `coverage.xml` пропускается с причиной (отчёт собирает прогон тестов); subprocess валидатора получает фиктивное окружение — тот же `PLACEHOLDER_ENV`, что pytest, и только когда в корне репозитория нет `.env` (иначе затенил бы реальную конфигурацию); окружение процесса важнее (причина падения — `ValidationError` «Для type=postgresql требуется username» до вызова валидатора), в сообщении об ошибке — хвост трейсбека; в sync ночного workflow добавлен `--extra security` (гейту SBOM нужен `cyclonedx-py`, как в `security.yml`); `routes_v11_1a_discovery` внесён в allow-файл default-OFF — включён намеренно с 2026-10-06. Проверит ночной прогон после пуша |
| CI-13 | `chaos` (schedule) | Падал на фикстурах, не подключённых к pytest, — исправлено в волне 1 (остаток 1.6); проверит первый ночной запуск после пуша | исправлено локально, ждёт раннер |
| CI-14 | миграции PostgreSQL | `alembic upgrade head` не мог выполниться нигде: миграция `20036813ff7c` создавала `users.password` и `users_version.password` через `sqlalchemy_utils` `PasswordType`, чей конструктор без `passlib` бросает `ImproperlyConfigured`. `passlib` добавили ради этой миграции (`18deddb17`, 2026-06-24) и удалили как неиспользуемый (`669e5a1f0`, 2026-09-28). На PostgreSQL тип даёт `BYTEA(1024)` при `String(255)` в модели. Миграции запускают `docker-compose.yml:20` и `job-migration.yaml`. Скрыто дефектом CI-4 | исправлено (`21f2a6d82`): `sa.String(length=255)` в обеих таблицах; на контейнере `postgres:16-alpine` с Redis вся цепочка до head проходит (до правки — `ImproperlyConfigured`). Базы, мигрированные с 2026-06-24 по 2026-09-28, сохранили колонки `bytea` — им нужна выравнивающая миграция или пересоздание |
| CI-15 | схема PostgreSQL ≠ модели | Тест на контейнере после исправления CI-4 и CI-14 падает: `column "updated_at" of relation "dsl_snapshots" does not exist` — `BaseModel` добавляет `updated_at`, миграции создают `dsl_snapshots` без него; ORM-вставка в неё на PostgreSQL невозможна. Замер `alembic revision --autogenerate` на контейнере с миграциями до head: 4 колонки (`dsl_snapshots.updated_at`; `scheduler_run_history.lease_owner`, `lease_until`, `attempts`), 16 таблиц и 53 индекса — пары создать/удалить (в замере `upgrade`/`downgrade` не разделены; вероятны неполные метаданные `extensions` в `env.py` и имена индексов — требует разбора). В `dev_light` расхождение невидимо: схема строится через `create_all` по моделям | исправлено в ветке `fix/pg-schema-alignment` (миграция `9a761d1f1695`, гейт на контейнере; 2026-12-23). Воспроизведено на `master` (2026-12-23; контейнер PostgreSQL, Redis, миграции до head): `tests/integration/dsl/versioning/test_snapshot_api_version_pg.py` падает с `UndefinedColumnError: column "updated_at" of relation "dsl_snapshots" does not exist` на INSERT — сохранение снимков DSL на PostgreSQL невозможно. Причины: `dsl_snapshots` создана миграцией `e5f6a7b8c9d0` (2026-04-27) до появления `updated_at` в `BaseModel`; `scheduler_run_history` создана миграцией `c1d2e3f4a5b6` (2026-09-24) без колонок lease, которые модель получила позже, — ни одна миграция не упоминает `lease_owner` и `lease_until`. Замер недооценивал расхождение: модели `core_entities` не попадали в метаданные миграций (обнаружение манифестов смотрело только прямых потомков `extensions/`, а встроенное в `env.py` искало их в несуществующем `src/extensions`). С полными метаданными расхождений семь; блокирующее — в четырёх таблицах версий: Continuum строит таблицу версий по текущим колонкам родителя, поэтому после появления `tenant_id` у родителя запись версии на PostgreSQL падает (`column "tenant_id" of relation "users_version" does not exist`), а с ней вставка и обновление пользователя, заказа, файла и справочника. Исправлено: рекурсивное обнаружение манифестов, `load_target_metadata()`, миграция `9a761d1f1695` (недостающие колонки и таблица, `tenant_id` в таблицах версий, индексы Continuum, уникальность `orderfiles`, RLS истории версий — решение 18) и гейт `tests/integration/test_schema_matches_models_pg.py`: до миграции 7 расхождений, после 0, откат обратим. Побочно: `alembic upgrade head` на SQLite падал на seed справочника. Остаток — объекты базы без моделей в метаданных (решение 19) |
| CI-16 | миграции без Redis | Комментарий в `redis_lock.py` обещает fail-open («запускаем без lock»), фактически `redis_lock._client` → `connection_mixin.get_client` бросает `ConnectionError`: без Redis `alembic upgrade head` падает. Для миграций это fail-closed — безопаснее заявленного, но комментарий в коде продукта неверен. В `test` нет сервиса Redis, поэтому тест миграций там пропускается; реально он выполняется в `integration-services`. Поведение зависит от вида отказа: отказ соединения — исключение (fail-closed); зависание `ping` дольше 2 с или отсутствие пакета `redis` — fail-open, `acquire()` возвращает `True`: все инстансы считают себя лидером планировщика (`scheduler_leader.py`), миграции идут без лока. Если лок не получен за 60 с, `env.py` пишет предупреждение и выходит с кодом 0 без миграций | не исправлено; решение 17 |
| CI-17 | `markdown_to_html`: зависимость не объявлена | Шаг DSL `markdown_to_html` (YAML и `RouteBuilder.markdown_to_html()`) идёт в `FormatConvertProcessor`, которому нужен пакет `markdown`. В `pyproject.toml` он не объявлен, в `uv.lock` попадает только транзитивно — через `mkdocs` из extra `docs`. Поэтому в CI (`uv sync` без `docs`; ошибка шага — «markdown_to_html requires 'markdown' (pip install markdown)») и в образе (`uv sync --frozen --no-dev`) конвертер не работает; локально работает, потому что extra `docs` установлен. Параллельная реализация тех же конвертаций — `src/backend/dsl/codec/format_converters/` (`avro`, `protobuf`, `toml`, `markdown`, `jsonlines`; markdown — на `markdown-it-py`, который есть в стеке через `rich`): как шаги DSL не зарегистрирована, импортируется только `tests/unit/dsl/test_format_converters.py` | за владельцем: A — объявить `markdown` зависимостью (правка `uv.lock`); B — перевести `FormatConvertProcessor` на `markdown-it-py` (меняется словарь `preset`), дубль удалить по ADR; C — оставить и пометить «нужен extra docs». Пока тесты без пакета пропускаются с причиной, отказ без пакета закреплён тестом (`b85d57cda`) |
| CI-18 | реплей Temporal: 4 теста пропущены | `tests/unit/infrastructure/workflow/test_replay_registry_cycle33.py`: четыре теста помечены `skip` с причиной «temporalio>=1.30 API drift: WorkflowHistory.workflow_id attribute returns first arg of from_json (workflow_name param), not JSON value — stub logic не matches реальный WorkflowHistory». Заглушка тестовой инфраструктуры разошлась с SDK на 1.30; с тех пор реплей через реестр проверяется частично, на 1.38.0 не перепроверялась | не исправлено |

### 3.12 Исполнение решений 13–21 и повторный анализ (2026-12-24)

Решения 13–21 исполнены по поддержанным рекомендациям. Полный повторный
семиуровневый анализ и новые решения — в
`2026-12-24-production-readiness-re-check.md`; здесь — статус находок раздела
3.11 и исполненные решения. CI на новых коммитах не запускался (пуш за
владельцем): состояния ниже проверены локально.

| ID | Состояние на 2026-12-24 |
|---|---|
| CI-2 | за владельцем: object authorization matrix — та же открытая позиция |
| CI-3 | исправлено (`735cc0c5d`); обновление mutmut в `uv.lock` за владельцем |
| CI-5 | исправлено: `zeep`, `mlflow`, `wcmatch` обновлены, исключения аудита обоснованы (ADR-0460); `uv audit` — 0 advisory вне allowlist |
| CI-7 | исправлено: новый digest базового образа и удалённый системный pip (ADR-0462); локальный скан образа в режиме CI — без находок |
| CI-8 | зависимости обновлены (ADR-0460); скан файловой системы в CI не перепроверялся |
| CI-14 | за владельцем: базы, мигрировавшие с `bytea`-колонками `password`, выравнивание или пересоздание |
| CI-15 | остаток закрыт: целевые метаданные полны, `alembic check` блокирует (ADR-0463) |
| CI-16 | исправлено (ADR-0461): недоступный Redis — лок не захвачен, миграции завершаются ошибкой |
| CI-17 | исправлено (ADR-0464): `markdown_to_html` на `markdown-it-py`, дубль удалён |
| CI-18 | исправлено (`9b7291907`, `7f39dfaee`): тесты реплея включены |

| Решение | Вариант | Исполнено |
|---|---|---|
| 13 | B | ADR-0464; словарь `preset` — `default` и `commonmark`, разметка HTML экранируется |
| 14 | — | за владельцем: настройка GitHub |
| 15 | A | заглушка читает тип workflow из события истории; отказы SDK сняты прогоном |
| 16 | — | за владельцем: настройка GitHub |
| 17 | A | ADR-0461; следствие — лидер планировщика удерживает лок циклом (ADR-0465) |
| 18 | применено | без изменений |
| 19 | A | ADR-0463 |
| 20 | A | ADR-0463; формулировка про PostgreSQL уточнена в журнале |
| 21 | A | окна по `seq` (`3d5f5f8bd`, `ef519bacd`) |

По ходу исполнения найдены и исправлены три регрессии, которые не видели
точечные тесты, — запись в журнале за 2026-12-24:

* `audit_log_immutable` и `dlq_inbox` попали под raw-SQL guard — запись DLQ и
  аудита отклонялась (`02e9441e6`);
* второе описание `workflow_state` ломало импорт его ORM-модели (`aa3f00a68`);
* после потери лока ни один инстанс не претендовал на лидерство планировщика
  (ADR-0465).

## 4. Сквозные корневые причины

1. **«Заявлено, но не подключено».** Самый частый паттерн — он есть в каждом блоке:
   настройки без читателя (A3, D3, D5), флаги без потребителя (D2), runbook'и без
   эндпоинтов (G1), дашборды без эмиттеров (E1), hook без `pre-install` (A6), CLI без
   подкоманды (A2), DLQ writer и планировщик webhook'ов не подключены (B3, B4),
   валидатор профиля только в тестах (D4), capability-check не подключён (H6),
   MQTT не стартует (I3), гейты не блокируют (F3, F4, C14).
2. **Fail-open по умолчанию.** Лок в Redis (A6, B5), идемпотентность (B10), WAF-политика
   (C8), роли API-ключей (C1), редактор PII (C11), MQ-консьюмеры (B3), старт
   приложения (D6), чтение флагов в процессорах.
3. **Привилегии по умолчанию.** Модель «валидный ключ = super_admin» (C1) превращает
   любую точку входа в админскую (C2–C5, C7).
4. **Защиты второго уровня слабее заявленного.** Guard сырого SQL (C6), таймаут,
   обрывающий стриминг (B9), kill switch на один процесс (G5).
5. **CI не является барьером.** Рассинхронизация lock (F1), warn-only гейты (F3),
   сломанные workflow'ы (F5), необязательная интеграция (F4).

## 5. Статистика перепроверки

| Блок | Находок 1-й ступени | CONFIRMED | PARTLY | REFUTED | Добавлено перепроверщиками |
|---|---|---|---|---|---|
| Документация | 12 | 6 | 6 | 0 | 5 |
| Читаемость и поддержка | 12 | 7 | 5 | 0 | 5 |
| Функционал | 11 | 1 | 10 | 0 | 5 |
| Безопасность | 11 | 6 | 5 | 0 | 6 |
| Корректность и конкурентность | 12 | 11 | 1 | 0 | 5 |
| Архитектура | 12 | 5 | 7 | 0 | 5 |
| Production-готовность | 12 | 3 | 9 | 0 | 5 |
| **Итого** | **82** | **39** | **43** | **0** | **36** |

Типовые причины уточнений (по замечаниям перепроверщиков): вывод без чтения
потребителя (AR-02, AR-07, FT-02 — «HMAC опционален» опровергнут глобальным
middleware); remediation без трассировки ветви «пустое значение» (предложенный
фикс BS-03 оставил бы ключи админами); проверка отсутствия по точному имени (шимы,
файлы `ADR-NNNN-*`); преувеличенные последствия при верном факте (FT-04, BS-01);
«минимальный шаг», который является сменой публичного API или реорганизацией
(AR-06, AR-07, RD-04).

Скорректированные приоритеты: повышены — BS-03 (HIGH → CRITICAL), PR-08 (MEDIUM →
HIGH), DOC-09 (MEDIUM → HIGH); понижены — FT-02, FT-03, FT-04 (HIGH → MEDIUM),
FT-05…FT-07, FT-09, FT-10 (MEDIUM → LOW), AR-01…AR-03 (HIGH → MEDIUM), RD-05 (HIGH → MEDIUM-HIGH), BS-02 (HIGH → MEDIUM),
BS-05, BS-07, BS-08 (MEDIUM → LOW), AR-07 (MEDIUM → LOW), BC-12 (LOW → MEDIUM).

## 6. Статус известных открытых вопросов

| Вопрос | Статус на 2026-12-16 |
|---|---|
| orjson: критические CVE без патча | Закрыто решением 2: `meteorjson[orjson]` (`e8b478635`); полная замена импортов — отдельная задача |
| `uv.lock` рассинхронизирован | Закрыто решением 1 (`979d0c485`, `a46042307`); 25 мажорных обновлений отложены — журнал, «Волна зависимостей» |
| Вердикт release-RC `BLOCKED` | Подтверждён; предпосылка «коммиты не запушены» устарела, CI на SHA существует и красный |
| Реестр feature-флагов («TBD», сроки) | Подтверждён и расширен: до 127 флагов без потребителя (D2) |
| Privacy lifecycle, 130 lookup'ов без tenant-фильтра | Не пересматривались в этом раунде |
| Кандидаты на удаление (`dsl/codec/base64.py`, `converters.py`, `json_utils.py::loads`) | Не опровергнуты; решения не требуют |
| SLA-метрика при падении `_execute_one` | Родственный дефект уточнён: catch-all портит статус инстанса (B6) |
| `AGENTS.md`: «10 из 14 позиций открыты» | Не перепроверялся |

## 7. Что проверено и работает

Перечислено, чтобы следующие раунды не переоткрывали: гейт слоёв зелёный и
fail-closed; `extensions/` не импортируют `infrastructure`/`services`;
ContextVar-ы централизованы в `core`;
Protocol-first (195 Protocol против 43 ABC); гейт запрета деградации Temporal в
фабрике; outbox-claim `FOR UPDATE SKIP LOCKED`; token-bucket одним Lua-скриптом;
`TaskRegistry` — единая точка создания задач; движок DSL — fail-and-break с
finalizers под shield; таймзоны — `datetime.now(UTC)`; образ — non-root, digest-pin,
multi-stage; конвейер образа — push по digest, Trivy, keyless sign, verify;
security headers; трассировка OTel; hash-chain аудита; 45 make-целей из README
существуют; `docs/how-to/01_add_processor.md` верен по всем ссылкам;
`core/api/__init__.py` — 52 имени, 100 % с docstring.

## 8. Решения за владельцем

Без решений 1–3 работа стоит: они блокируют CI, поставку и модель доступа.

| # | Решение | Варианты | Рекомендация |
|---|---|---|---|
| 1 | `uv.lock` | A — синхронизировать (удаление `icalendar` из lock, −15 строк); B — то же и поднять filelock; C — не трогать (CI остаётся красным) | A |
| 2 | orjson | A — `meteorjson[orjson]` как drop-in замена с `exclude-dependencies`; B — stdlib `json` на границах доверия и перевод транзитивных потребителей; C — принять риск с компенсирующими мерами; D — отложить | A |
| 3 | Движок workflow для prod | A — Temporal (нужен кластер; реализовать настройки, старт воркера, versioning); B — pg-runner (разрешить в фабрике для prod, закрыть B6); C — оба по профилю | A, если кластер Temporal есть в целевом контуре; иначе B |
| 4 | Модель API-ключей | A — роли хранятся в записи ключа, по умолчанию без ролей (нужен список интеграций, зависящих от админ-прав по ключу); B — оставить как есть до аудита потребителей | A |
| 5 | Панель `/admin` (sqladmin) в prod | A — выключить; B — провайдер аутентификации и `SUPER_ADMIN` | A |
| 6 | Удаления и переименования (флаги-пустышки, legacy-пакеты, `ai_banking`, testkit) | A — только пометки и `DeprecationWarning`; B — удалять по ADR | A до стабилизации |
| 7 | Объём первой итерации | A — волны 1–2; B — волны 1–4; C — весь план | A |
| 8 | Backup/DR: расписание, S3-бакет, учения restore | решение инфраструктуры | — |

**Решения владельца (2026-12-18):**

| # | Решение | Последствие для плана |
|---|---|---|
| 1 | Синхронизировать `uv.lock` и обновить пакеты | 1.1 — двумя отдельными коммитами: синхронизация, затем обновление |
| 2 | Надёжный вариант: `meteorjson[orjson]` с `exclude-dependencies` | 1.7; форк поддерживается до 2027-05-31 — полная замена импортов остаётся задачей |
| 3 | Temporal | 2.7, 2.9; воркер чарта должен подключаться к кластеру Temporal |
| 4 | Оставить как есть | 4.1 отложена до аудита потребителей |
| 5 | Панель `/admin` остаётся включена в prod | 4.4 — аутентификация и `SUPER_ADMIN`, без отключения |
| 6 | Удалять по ADR и пометки | удаления и переименования — с ADR на пункт |
| 7 | Волны 1–4 | волны 5–7 — вне текущей итерации |
| 8 | Не решено | за инфраструктурой |
| 10 (2026-12-21) | Маскирование тел ответов: `DataMaskingMiddleware` включён всегда, `PIIMaskingResponseMiddleware` — флагом; эвристика фамилий заменяет обычные слова; после исправления J3 значение, приклеенное дефисом к слову, не маскируется ни в ответах, ни в логах | за владельцем: A — маскировать в логах, аудите и на явно перечисленных полях, сплошную перезапись ответов выключить; B — оставить, ограничив перечнем маршрутов; C — разные паттерны для каналов: широкие в логах (перекрытие не вредит), строгие в ответах; D — оставить как есть |
| 11 (2026-12-21) | `testcontainers[rabbitmq]` в зависимостях (изменение `uv.lock`) | за владельцем: A — объявить extra; B — не проверять RabbitMQ в CI |
| 12 (2026-12-21) | Активный ZAP-скан: в CI теперь пассивный режим (`-S`, 79 с на 447 путей); активный по всему API в разы дольше и может не уложиться в таймаут job | за владельцем: A — отдельный ночной workflow с большим таймаутом; B — только на стенде (`tools/checks/check_owasp_zap.py`) |
| 13 (2026-12-23) | `markdown_to_html`: пакет `markdown` не объявлен в зависимостях, конвертер не работает в CI и в образе без extra `docs` (CI-17) | за владельцем: A — объявить `markdown` зависимостью (правка `uv.lock`); B — перевести `FormatConvertProcessor` на `markdown-it-py` (меняется словарь `preset`), дубль `dsl/codec/format_converters/` удалить по ADR; C — оставить, пометить «нужен extra docs». Рекомендация — B: без новой зависимости, одна реализация |
| 14 (2026-12-23) | Обязательные проверки на `master`: 8 workflow, в перечень добавлен `integration-services.yml` (в `release-gate.yml` и `release.yml`, перечень сверен тестом контракта) | за владельцем (настройка GitHub): добавить «Service-dependent integration tests» в required checks ветки |
| 15 (2026-12-23) | Реплей Temporal: 4 теста `test_replay_registry_cycle33.py` пропущены с SDK 1.30 (CI-18) | за владельцем: A — починить заглушки тестовой инфраструктуры и включить тесты; B — удалить устаревшие заглушки, опираясь на `test_workflow_registry_replay_cycle37.py` (9 passed на 1.38.0). Рекомендация — A |
| 16 (2026-12-23) | GitHub Pages: сайт не включён (API отдаёт 404), ветки `gh-pages` нет; после исправления CI-9 первый push в master создаст ветку | за владельцем (настройка GitHub): Settings → Pages → Source = «GitHub Actions», разово |
| 17 (2026-12-23) | `RedisLock.acquire()` при недоступном Redis ведёт себя по-разному: отказ соединения — исключение; зависание `ping` дольше 2 с и отсутствие пакета `redis` — метод возвращает `True`, то есть «лок захвачен» (CI-16). Для лидера планировщика это значит, что все инстансы запускают scheduler; для миграций — гонка между инстансами. Отдельно: лок миграций не получен за 60 с — выход с кодом 0 без миграций | за владельцем: A — fail-closed: недоступный Redis означает «лок не захвачен» (scheduler не стартует, миграции завершаются с ошибкой), комментарий и docstring привести к факту; B — всегда fail-open (ловить и `RedisError`), как заявлено в docstring; C — оставить как есть, исправить только комментарий. Рекомендация — A: дублирование запланированных заданий в нескольких инстансах дороже паузы в их запуске до восстановления Redis |
| 18 (2026-12-23) | RLS на таблицах версий tenant-сущностей (`users_version`, `orders_version`, `files_version`, `orderkinds_version`): история строк получает ту же политику, что и родительская таблица; существующим строкам версий присвоен `tenant_id = 'default'` (CI-15) | применено по ADR-0386 («RLS на всех tenant-таблицах») в миграции `9a761d1f1695`; за владельцем подтвердить: A — оставить: история с данными пользователей не читается из чужого tenant'а, в том числе raw SQL; B — заменить на явное исключение с обоснованием, если есть системный контур, читающий историю вне tenant-контекста (после включения он получит пустой результат). Рекомендация — A |
| 19 (2026-12-23) | Метаданные миграций неполные: таблицы `rule_engine_rulesets`, `workflow_state`, `audit_log_immutable`, `dlq_inbox`, `streaming_watermarks` и 18 индексов созданы миграциями, но моделей в целевых метаданных нет — `alembic revision --autogenerate` без фильтра предлагает 23 операции «удалить» рабочие объекты | за владельцем: A — пополнить целевые метаданные моделями этих таблиц (для таблиц без ORM — фильтр `include_object` в `env.py`) и включить `alembic check` блокирующим гейтом; B — оставить односторонний гейт «модель → база» и запретить автогенерацию без просмотра diff. Рекомендация — A |
| 20 (2026-12-23) | Модель `OrderFile` объявляет уникальность `orderfiles (order_id, file_id)` поверх первичного ключа на тех же колонках. DDL корневой миграции объявляет её вместе с первичным ключом и оставляет одну запись ограничения — `pk_orderfiles`, поэтому в собранной схеме отдельного ограничения не было, и выравнивающая миграция добавила его отдельным `ALTER TABLE` — со вторым уникальным индексом на тех же колонках | исполнено по A (2026-12-24, ADR-0463) |
| 21 (2026-12-24) | Периодическая проверка HMAC-цепочки аудита теперь действительно запускается (J7, ADR-0459), но `ImmutableAuditStore.verify()` читает весь диапазон одним запросом, держит строки в памяти и считает HMAC по всем строкам без выхода в event loop: расход растёт с размером `audit_log_immutable`, на время проверки приложение не обрабатывает запросы; первая проверка выполняется сразу при старте. На реальной таблице проверка не выполнялась | за владельцем: A — до включения `FEATURE_AUDIT_HMAC_VERIFY_ENABLED` на большой таблице перевести проверку на окна по `seq` (параметры `from_seq`/`to_seq` уже есть) с передачей управления между окнами и измерить время и память на копии данных; B — включать флаг только там, где таблица аудита мала. Рекомендация — A |
| 22–35 (2026-12-24) | Повторная проверка готовности: 14 решений по находкам
семи уровней (источники-подписки под `anonymous`, «тесты» без проверок,
мёртвая проводка восстановления, Vault и legacy-outbox, безопасность, CI,
данные, наблюдаемость, реестр флагов, индекс ADR, runbook blue-green,
`FileWatchProcessor`, mkdocs `strict`). Таблица с вариантами — раздел 7
`2026-12-24-production-readiness-re-check.md` | по каждому пункту | A |

## 9. План доработки

Каждая волна — отдельная ветка и worktree, атомарные коммиты, тест «до/после»
на каждый пункт, полный набор локальных гейтов (ruff, границы слоёв, совместимость,
docstring, секреты, метрики README), независимое ревью (MAJOR = 0), полный CI-раннер,
ff-merge. Удаления, переименования и смена публичных API — только по решению 6.

### Волна 1. CI снова становится барьером

| # | Правка | Закрывает |
|---|---|---|
| 1.1 | Синхронизация и обновление `uv.lock` (решение 1); барьер по lock — шаг `uv sync --locked` в начале каждого workflow, `uv export --locked` в гейте CVE | F1 |
| 1.2 | `zap-api`: рабочий job с приложением либо `workflow_dispatch` на стенд; убрать ссылку на отсутствующий файл правил | F5 |
| 1.3 | `perf.yml`: `manage.py run` и `/api/v1/health/liveness`; `perf-gate`, `api-fuzz` — поднимать приложение или перевести в ручные; реальный baseline | F5 |
| 1.4 | `lint.yml`: снять `continue-on-error` с `dsl_complexity --strict` и `check_routes_capability_gate`; остальным — срок в реестре | F3 |
| 1.5 | `check_auth_coverage.py`: учитывать router-level `dependencies` и публичные префиксы; `--strict` зелёный и блокирующий | C14 |
| 1.6 | `integration-services.yml` в `REQUIRED` и `merge_group`; testcontainers-тесты на `aio_pika`/`aiokafka`; отказ от тавтологии в chaos-тестах | F4, I1 |
| 1.7 | Разбор находок Trivy в образе (зависит от решения 2) | F2 |
| 1.8 | Согласовать версии chart и пакета; после зелёного Trivy — пробный релизный прогон с тегом `v*.*.*` (Sign, Verify, Promote, evidence) | F6 |

Выход: все обязательные workflow зелёные на HEAD; `release-gate` проходит.

**Статус (2026-12-18; журнал — «Волна зависимостей»).** Выполнено: 1.1 —
`uv.lock` синхронизирован (`979d0c485`), 332 пакета обновлены в прежних
мажорных версиях (`a46042307`), orjson заменён на `meteorjson[orjson]`
(`e8b478635`, решение 2). CVE-гейт по runtime-зависимостям зелёный:
pip-audit — 0 уязвимостей (было 34 advisory). Из 1.7 закрыта часть F2 по
Python-зависимостям; Trivy-скан образа не выполнялся. Сверх плана:
`presidio-analyzer` возвращён на версию с заявленной поддержкой Python 3.14
(`1c3c31c3a`), добавлены два гейта поддержки Python — по установленным
пакетам и ночной по всему lock (`edb31011d`, `c7721eef3`), диапазон `pypdf`
приведён к фактически разрешаемой версии (`801935eb8`). Подтверждено
локально: `uv lock --check`, `uv pip check`, одиночные тесты. Не выполнено:
1.2–1.6, 1.8; CI на GitHub не запускался.

**Статус (2026-12-21; журнал — «Волна 1: CI на живом приложении»).**
Выполнено локально, той же командой, что в workflow:

- 1.2 — `zap.yml`: пассивный скан против приложения, блокирующий; 119 PASS /
  0 WARN, 79 с на 447 путей (`0286ba8a2`).
- 1.3 — `perf.yml`, `perf-gate.yml`, `api-fuzz.yml` работают с приложением,
  которое поднимает `tools/checks/ci_app.py` (`b585a477f`, `0c4c4f5bd`).
  k6 — в контейнере с сетью хоста: p(95) 10,7 мс, ошибок 0%, 440 RPS на
  `/health/live`. perf-gate — пороги пройдены. Раннер фаззинга fail-closed
  (`d54f9c016`); полный прогон по 447 путям — 0 нарушений при пустом
  allowlist. Реальный baseline (`tests/perf/baseline.json`) не снимался: в CI
  пороги smoke-уровня.
- 1.4, 1.5 — выполнены; warn-only остались «DSL processor schemas export
  (soft)» и «Feature flag debt gate» в `lint.yml`.
- 1.6 — `integration-services.yml` в `REQUIRED`, без фильтра путей, с
  `merge_group`; тесты брокеров переписаны на aiokafka и aio-pika
  (`2e7ae2dce`). Не выполнено: отказ от тавтологии в chaos-тестах; RabbitMQ в
  CI по-прежнему не проверяется (решение 11).
- Сверх плана — находки живого запуска (3.10): J1–J5, J12–J16.

Не выполнено: 1.7 (Trivy по образу), 1.8 (версии chart и пакета, релизный
прогон). **CI на GitHub не запускался**: фактическое состояние восьми
обязательных workflow покажет первый push после слияния.

**Статус (2026-12-23; журнал — «Остаток 1.6: chaos-тесты и затенение
пакетов»).** 1.6 закрыт полностью: тавтология в chaos-тестах устранена
(`1b3977eff`, `d9cf2d5fd`, `1d52e21be`), фикстуры 11 целей подключены к
pytest, `chaos.yml` запускает toxiproxy в сети хоста и читает отчёт pytest
(`838c17355`, `f288b442b`). `tests/chaos` — 54 passed в режиме CI и в
docker-режиме. Сверх плана исправлено затенение пакетов тестовыми
каталогами (J17). Исправлено также J18 (`bdaa0502c`, `27ce36327`).

### Волна 2. Штатный запуск в кластере

| # | Правка | Закрывает |
|---|---|---|
| 2.1 | `APP_PROFILE` в ConfigMap helm и raw; `args: ["run"]` для воркера | A1, A2 |
| 2.2 | Мёртвые ключи values → условия в шаблонах; `prometheusRule.selectorLabels`; `helm lint` и `helm template` в CI | A5 |
| 2.3 | NetworkPolicy: DNS, параметризованный egress, селектор worker, рабочий `enabled`, ingress для Prometheus | A4 |
| 2.4 | Порты метрик и проб: `--probes-host` в CLI, Service и ServiceMonitor на реальные порты, пробы воркера | A7 |
| 2.5 | Миграции: `pre-install,pre-upgrade`; ненулевой код при занятом локе; fail-closed лок; `activeDeadlineSeconds` | A6 |
| 2.6 | Readiness: обязательные проверки (БД) против информационных; `timeoutSeconds` у startupProbe | A8 |
| 2.7 | Workflow (решение 3): поля адреса и namespace в `WorkflowSettings`, единый источник для воркера, фабрики и scheduler; явное значение флага в профилях; понятная ошибка шага `workflow_subprocess` без совета снимать защиту; убрать мёртвые `GD_*_URL`; сверить ключи Secret с именами настроек (`DB_USERNAME`, `DB_PASSWORD`, `REDIS_PASSWORD`) | A3, A9 |
| 2.8 | compose-prod: убрать Vault `-dev`, PLAINTEXT и учётные данные по умолчанию | A10 |
| 2.9 | HPA воркера: метрика с реальным источником (глубина очереди pg-runner) или CPU | E4 |

Выход: `helm template` с включёнными ключами проходит; на стенде под Ready за 60 с;
workflow запускается end-to-end; миграции применяются при первом install.

**Статус (2026-12-17; журнал — «Волна улучшений 20»).** Выполнено: 2.1–2.4;
из 2.5 — `activeDeadlineSeconds` у Job миграций (helm и raw); из 2.6 —
`timeoutSeconds` у startupProbe и окно запуска воркера (300 с). Не выполнено:
hook `pre-install`, ненулевой код при занятом локе и fail-closed лок (2.5),
разделение readiness на обязательные и информационные проверки (2.6); 2.7 и 2.8
ждут решений 3 и владельца, 2.9 зависит от 2.7. Критерий выхода волны не
достигнут: на стенде чарт не запускался, подтверждены рендер (реальный Helm
3.15, kubeconform strict), старт приложения и воркера в окружении чарта и
юнит-тесты. Сверх плана закрыто: дубль `ServiceAccount` в рендере,
несуществующий тег образа по умолчанию (`image.tag` обязателен), общий PDB
приложения и воркера, удаление Namespace при `helm uninstall`, поды вне
PodSecurity restricted, отсутствие логов в stdout у staging/prod при
недоступном файле логов, неработающий `values-sentinel.example.yaml`;
учётные данные приложения через `secrets.extraSecrets` (без них поды падали на
импорте настроек), десять нечитаемых переменных ConfigMap, порты NetworkPolicy
по профилю, `image.pullSecrets`, тома оператора, init-процесс образа у воркера,
образы raw-манифестов без порчи `envsubst`, последние записи логов воркера,
записи обычных `logging`-логгеров (пропадали во всех профилях),
guard plaintext-паролей по каноническому `APP_ENVIRONMENT`, гейт чарта в CI
(`tools/checks/check_helm_chart.py`). Осталось внутри волны: ключи-фантомы в
файлах секретов, Temporal-адрес вне настроек, HPA воркера по неподтверждённой
метрике, дубль конвейеров логирования.

### Волна 3. Не терять сообщения

| # | Правка | Закрывает |
|---|---|---|
| 3.1 | Outbox: release/nack при stop, cancel и после DLQ-handoff; `_ack` без обрыва пакета; сброс зависших строк в режиме диспетчера; gauge `processing`; DLQ со ссылкой на строку и replay; ретраи диспетчера вынести из пакетного цикла (backoff не блокирует batch) | B1, B2, B12 |
| 3.2 | MQ-консьюмеры: DLQ writer в composition root; nack/requeue для неклассифицированных ошибок; poison — в DLQ | B3 |
| 3.3 | `WebhookScheduler`: регистрация в leader-elected scheduler | B4 |
| 3.4 | Лидер планировщика: остановка при потере лока, повторный acquire, fail-closed лок в prod | B5 |
| 3.5 | pg-runner: fencing при записи; ошибки до шага без смены статуса; reconnect LISTEN; бюджет graceful shutdown | B6 |
| 3.6 | Эмиттеры метрик под дашборды DLQ; SLO-правила в чарте; сверка имён меток и алертов с runbook'ами | E1, E2 |
| 3.7 | Идемпотентность: метрика degraded (или 503 для критичных маршрутов); тело и статус одним ключом | B10 |
| 3.8 | Доставка webhook через outbox; реестр подписок в Redis или PG; удалить мёртвый inline-HMAC | B8 |

Выход: интеграционные тесты на реальном PostgreSQL/RabbitMQ/Kafka — 0 потерянных
событий при остановке посреди пакета и при сбое брокера; панель DLQ показывает
реальную глубину.

### Волна 4. Минимальные привилегии

| # | Правка | Закрывает |
|---|---|---|
| 4.1 | API-ключи (решение 4): убрать fallback на legacy-роли; роли, tenant, `expires_at` в записи ключа; `verify_async` и прямой lookup по `key_id` | C1 |
| 4.2 | users-CRUD — admin на мутациях; auto-actions deny-by-default; `read_only` без `role:admin`; `resolved_by` из auth-контекста | C2, C7 |
| 4.3 | `dsl-routes` и `execute-inline` — `SUPER_ADMIN`; `execute-registered`, `/import/bulk-objects`, MCP `route_execute` — через `DslService.dispatch`; `/import` — admin-guard | C3, C4 |
| 4.4 | Панель `/admin` (решение 5) | C5 |
| 4.5 | Guard сырого SQL: предикат — только `=`; тесты на `<>`, `!=`, `OR`, другую таблицу; случай `OR` — отдельное решение | C6 |
| 4.6 | Стриминг: таймаут до первого байта либо исключение `text/event-stream`; без второго `response.start`; `_safe_sanitize` fail-closed по флагу; флаг в prod/staging; AI-стрим с редактированием | B9, C11 |
| 4.7 | JWT: `jti`, logout и отзыв, blacklist в prod; отдельный ключ step-up | C9 |
| 4.8 | Client IP: доверенные прокси, единый резолвер для rate-limit и allowlist | C10 |
| 4.9 | WAF: strict с пустым allowlist — deny; fail-closed при недоступном конфиге; убрать внутренние хосты из allowlist prod; не отражать ответ в 400 | C8 |
| 4.10 | `RestrictedUnpickler`: убрать `builtins`, расширить запрет | C12 |
| 4.11 | `validate_profile_config` на старте в prod/staging; startup degraded → `/ready`; request-id выше отвечающих слоёв; docstring слоёв middleware | D4, D6, E5 |

Выход: `check_auth_coverage --strict` зелёный и блокирующий; тест на каждый пункт;
ключ без ролей получает 403 на всех admin-поверхностях.

### Волна 5. Истинность конфигурации

| # | Правка | Закрывает |
|---|---|---|
| 5.1 | Привести 175 описаний «default-OFF» к факту (или значения к описанию — по группам); гейт «описание default-OFF ⇔ `default=False`» | D1 |
| 5.2 | Флаги без потребителя: пометить в реестре после исключения динамических; по security-флагам — решение; исправить runbook mTLS | D2 |
| 5.3 | Рэтчет «поле настроек без читателя»; убрать из профиля поля без читателя | D3 |
| 5.4 | Настройки-фантомы GraphQL и gRPC — использовать или удалить описания; исправить имя переменной MCP в README | D5 |
| 5.5 | Admin-API плагинов — 503 вместо mock; атрибут загрузчика — одно имя | G7, H9 |

### Волна 6. Эксплуатация и документация

| # | Правка | Закрывает |
|---|---|---|
| 6.1 | Backup: CronJob в чарте с монтированием и учётными данными из Vault; ненулевой код без выгрузки; ночной restore с отчётом; GRANT в дампе (решение 8) | E3, G6 |
| 6.2 | Runbook'и: заменить фантомные команды; DLQ/replay привести к ADR-0408; kill switch по факту с проверкой на каждом поде; DR | G1, G2, G5 |
| 6.3 | Docs-гейт: статическая сверка эндпоинтов, make-целей и имён env из `docs/{runbooks,ops,tutorials,how-to,security}` и README с кодом | G1, G3, G4, G10 |
| 6.4 | README, туториалы 00/01/02/06/12, CONTRIBUTING, `routes/README.md` | G3, G4, G10 |
| 6.5 | Индекс ADR: regex генератора, пометки Superseded; mkdocs: `exclude_docs`, заполнить или убрать разделы-заглушки | G8, G9 |
| 6.6 | Тесты: счётчики полей → множества имён; рэтчет координат на не-Python файлах и `ops/` | G12 |

### Волна 7. Архитектурный долг (по ADR на пункт)

| # | Правка | Закрывает |
|---|---|---|
| 7.1 | Гейт слоёв: `ast.Import`, шесть корней в матрице, пределы рэтчета к факту | H2, H3 |
| 7.2 | `RouteBuilder`: устранить коллизии (тест на отсутствие публичных коллизий, ratchet 83) | H4 |
| 7.3 | Исключения: 10 самых частых → `BaseError` с сохранением совместимости | H5 |
| 7.4 | Банковский домен → `extensions/` с ADR; дублирование клиента СКБ | H1 |
| 7.5 | Контракт `.routing_slip()`; проверка `processor.override`; capability-check фасадов | H6 |
| 7.6 | Temporal: patching в компиляторе, Worker Versioning, retry policy по умолчанию | B7 |
| 7.7 | testkit: один пакет | H8 |
| 7.8 | `to_spec` у процессоров, strict-режим экспорта; `docs/dsl/index.md` | I2 |

## 10. Что не покрыто и ограничения

- Реальный кластер, CI-раннеры и настройки branch protection не наблюдались; выводы
  о deploy — по манифестам и коду; фактический способ запуска воркеров в кластере
  неизвестен.
- Streamlit-портал: сессия между UI и backend, XSS, CSRF портала — не разбирались.
- AI/RAG: intake по URL, изоляция workspace, prompt injection, лимиты инструментов MCP.
- DLQ-replay и saga: идемпотентность повторов — только структура.
- Temporal: детерминизм единственной workflow-функции — на уровне структуры.
- Циклы на уровне пакетов: перепроверщик воспроизвёл 3 SCC на module-level (крупнейший —
  `core` ↔ `dsl` ↔ `infrastructure`) и ещё 3 SCC размера 2 среди листовых модулей (AR-05);
  утверждение «пакетный граф ацикличен, 0 SCC» не подтверждено.
- Осознанно не включены в реестр: AR-05 (обратные зависимости `entrypoints` →
  `main` и composition root; частично отражён в H9), DOC-07, DOC-10 (MEDIUM без изменений),
  пониженные BS-05, BS-08, AR-07, LOW-находки BS-10, RD-12, FT-11 (частично отражён в F3),
  AR-11, AR-12, DOC-12, PR-12 и упущения R-MISS-05, D-MISS-02, D-MISS-03 (MEDIUM).
- Фронтенд, `.gitlab/` CI, нагрузочные тесты, региональная DR.
- Числа, которые не воспроизвели перепроверщики: 438/271/167 процессоров (по импорту —
  421/268/153), 57 блокирующих вызовов (по более широкому списку — 75–80), 146
  координат в не-Python файлах (пересчёт — 93), 227 полей без читателя и 226 включённых флагов
  (полный пересчёт не выполнялся). В реестре приведены пересчитанные значения там, где
  пересчёт был.
- Журнал `logs/app.log` (в `.gitignore`) изменился во время работы агентов —
  побочный эффект чьего-то импорта модуля; на tracked-файлы не повлияло.
