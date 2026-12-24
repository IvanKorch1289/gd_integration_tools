# Повторная проверка готовности к проду — 2026-12-24

> **Уточнение от 2026-12-24 (позже в тот же день).** Вердикт раздела 1
> получен по коду и исполнением не подтверждается: проверка на реальных
> PostgreSQL, Redis и RabbitMQ нашла блокирующие дефекты основного контура —
> [`2026-12-24-functional-readiness.md`](./2026-12-24-functional-readiness.md).
> Ниже — исходный текст без изменений.

Срез: `master` на `105b94a29` — после слияния исправлений по проверке от
2026-12-16 (`2026-12-16-production-readiness-review.md`, решения 13–21) и
исправлений этой итерации (раздел 5). Семь уровней
проверены независимыми read-only аудитами по коду; то, что выполнялось
исполнением, помечено явно.

## 1. Вердикт

**К продусу — с оговорками; блокирующих дефектов основного контура
(PostgreSQL + RLS, REST/SOAP/GraphQL/SSE/WS с аутентификацией) не найдено.**
Три позиции должны быть закрыты или явно приняты до подписи релиза:

1. **Источники-подписки не работают без ручной выдачи политик.** Шесть
   источников проверяют право чтения под жёстко зашитым `anonymous`, а шлюз
   авторизации без явного правила для этой тройки отказывает; правила при старте
   не заводятся. До выдачи политик события `mq`/`nats`/`sse`/`graphql`/`ws`
   отбрасываются, в тестах проверка заменена на «разрешено».
2. **Механизмы восстановления написаны и не подключены.** Финализатор зависших
   saga, очистка DLQ, монитор застрявших записей outbox, retention таблиц — в
   composition root их нет.
3. **Эксплуатационные доказательства отсутствуют**: восстановление из бэкапа ни
   разу не прогонялось, CI на новых коммитах и Sign/Verify/Promote не
   выполнялись, реестр фич-флагов просрочен.

Четвёртая позиция той же тяжести — планировщик не возвращал лидерство после
его потери — исправлена в этой итерации (ADR-0465); на нескольких инстансах с
живым Redis не проверялась.

На работу системы не влиял, но вводил в заблуждение ещё один блок —
документация: клиентские примеры расходились с сигнатурами, runbook'и
ссылались на отсутствующие инструменты и устаревшие пути, runbook blue-green
обещает поведение, которого у скрипта нет. Первые два исправлены в этой
итерации (раздел 5), третий помечен в самом runbook'е (решение 12).

## 2. Что сделано с проверки от 2026-12-16

| Решение | Что исполнено | Коммиты / ADR |
|---|---|---|
| CI: lint, integration-services, sprint-health | исправлены после падений на запушенном `2c57bdd0d` | `ab8d5d3b9` |
| 13 (B) | `markdown_to_html` переведён на `markdown-it-py`; дубль `dsl/codec/format_converters/` удалён; разметка HTML экранируется | `aa0bc4209`…`0437dc0a3`, ADR-0464 |
| 15 (A) | тесты реплея Temporal включены; заглушка повторяет отказы SDK, снятые прогоном | `9b7291907`, `7f39dfaee` |
| 17 (A) | распределённый лок закрыт по умолчанию | `070c9aadf`, ADR-0461 |
| 18 | RLS на таблицах версий — подтверждено владельцем | миграция `9a761d1f1695` |
| 19 + 20 (A) | целевые метаданные миграций полны, `alembic check` блокирует; снята избыточная уникальность `orderfiles` | `97358816a`…`22ab57b25`, ADR-0463 |
| 21 (A) | проверка HMAC-цепочки аудита подключена к старту | `3e3ba639e`, ADR-0459 |
| deps, образ | уязвимые зависимости обновлены, исключения аудита обоснованы; системный pip удалён из runtime | `cf566cb35` (ADR-0460), `cb4e4b3c5` (ADR-0462) |
| OpenAPI | `POST /webhooks/sources/{source_id}` объявляет 400/404/401 | `ec3b203cc` |
| 14, 16 | branch protection и GitHub Pages — настройка GitHub, за владельцем | — |
| повторный анализ | лидер планировщика удерживает лок циклом; неудачный запуск после захвата откатывает лидерство | `f76509eb1`…`105b94a29`, ADR-0465 |
| повторный анализ | туториал RouteBuilder, обзор DSL, runbook'и, `CLAUDE.md` и `AGENTS.md` приведены к коду; гейт сверяет примеры с сигнатурами | `2e4bb5f9b`…`45649da38` |

По ходу найдены и исправлены три регрессии, которые не видели точечные тесты:

* объявление `audit_log_immutable` и `dlq_inbox` в метаданных включило для них
  raw-SQL guard — запись DLQ и аудита отклонялась (`02e9441e6`);
* таблица `workflow_state` имеет ORM-модель вне пакета моделей; второе
  описание таблицы ломало импорт модели (`aa3f00a68`);
* heartbeat лидера планировщика не возвращал лидерство после потери лока
  (ADR-0465).

## 3. Итог по уровням

| Уровень | Вердикт аудитора | BLOCKER | MAJOR | MINOR | OBS |
|---|---|---|---|---|---|
| CI/CD и поставка | зрелый; конвейер образа реализован полностью | 0 | 4 | 7 | 5 |
| Тесты и качество | зрелая база; часть «тестов» ничего не проверяет | 0 | 5 | 5 | 7 |
| Безопасность и изоляция tenant | conditionally ready | 0 | 3 | 5 | 4 |
| Надёжность | условно готов; «мёртвая проводка» | 0 | 7 | 5 | 4 |
| Данные и миграции | условно готов | 0 | 4 | 7 | 6 |
| Наблюдаемость и эксплуатация | conditionally ready | 0 | 7 | 7 | 3 |
| Документация и сигнатуры | MAJOR: примеры расходятся с сигнатурами, runbook'и ведут на отсутствующие инструменты | 0 | 13 | 15 | 7 |

Числа — по классификации аудиторов на момент проверки; исправления этой
итеренции в таблице не вычтены (см. раздел 5).

## 4. Находки

### 4.1. CI/CD и поставка

Готово: базовые образы по digest, многстадийная сборка, non-root, HEALTHCHECK,
`.dockerignore`; build → scan → verify → promote с cosign keyless, тег выдаётся
только после verify; обязательный набор из восьми workflow агрегируется
release-gate по `head_sha`; lock-дисциплина (`uv sync --locked`, `uv audit`
fail-closed), SBOM- и contract-diff блокирующие; Helm: probes, securityContext,
PDB, HPA, NetworkPolicy, migration Job, rolling `maxUnavailable: 0`.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| CI-01 | MAJOR | 35 `actions/checkout` без `persist-credentials: false` — токен остаётся в `.git/config` на весь job | выставить везде, кроме шагов с git-push |
| CI-02 | MAJOR | сторонние actions закреплены по тегам, ни одного по SHA | пиннинг по SHA (обновление — Dependabot) |
| CI-03 | MAJOR | Windows-образ (`deploy/windows-worker/Dockerfile.windows`) вне CI: не сканируется, не подписывается; pip и setuptools остаются, зависимостей `>=` | собрать и сканировать в `image.yml`, зафиксировать версии по lock |
| CI-04 | MAJOR | gitleaks, safety, trivy-fs — advisory-only (`continue-on-error: true`) | gitleaks сделать блокирующим с baseline; trivy-fs — `exit-code: 1` |
| CI-05 | MINOR | мутационный гейт: SKIPPED не роняет job; 4 гейта с `\|\| true` | рэтчет на SKIPPED, baseline вместо `\|\| true` |
| CI-06 | MINOR | Helm отдаёт только `repository:tag`, digest невозможен; на master публикуется `latest` | helper `image.digest`, digest в values для prod |
| CI-07 | MINOR | `release.yml`: `workflow_dispatch` без guard'а по ref | условие на тег |
| CI-08 | MINOR | migration Job без `readOnlyRootFilesystem` | включить + `emptyDir` для tmp |
| CI-09 | MINOR | анти-аффинити только preferred, нет topology spread | `topologySpreadConstraints` по хосту |
| CI-10 | MINOR | `automountServiceAccountToken: true` без потребности в K8s API | `false` |
| CI-11 | MINOR | inline `--ignore-vuln CVE-2025-69872` в workflow вне канонического allowlist | перенести в `.security/pip-audit-allowlist.txt` |
| CI-12 | OBS | HEALTHCHECK образа — TCP-коннект, а не HTTP | `curl /health/live` |
| CI-13 | OBS | compose: `kafka-ui:latest`, инфраструктурные образы без digest; dev-compose публикует порты postgres/redis | digest для prod-compose |
| CI-14 | OBS | docs-publish запрашивает `pages: write` и `id-token: write`, публикуя push'ем в gh-pages | убрать неиспользуемые права |
| CI-15 | OBS | SLSA-провенанс не генерируется (есть cosign attest) | зафиксировать в roadmap |
| CI-16 | OBS | release-gate: `cancel-in-progress: true` против комментария «наблюдатель» | согласовать |

### 4.2. Тесты и качество

Готово: `--strict-markers`, 19 маркеров, `importlib`-режим, эталонная изоляция
process-global состояния между тестами, честный grouped-runner с fail-closed
агрегатом, coverage-рэтчет (baseline 77.68 %), мутационный гейт на 10 модулях,
contract-гейты, xfail-банк с гейтом размера.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| T-01 | MAJOR | `tests/integration/test_http_endpoints.py`: 17 тестов, 0 `assert`, возвращают `bool` — всегда зелёные | удалить или переписать на ASGITransport; `-W error::pytest.PytestReturnNotNoneWarning` |
| T-02 | MAJOR | гейт flaky-карантина `check_flaky_test_budget.py` не подключён ни к одному workflow; все 10 записей allowlist просрочены | подключить в lint; починить или перевести в xfail-банк |
| T-03 | MAJOR | 6 тестов компиляции workflow-шагов отключены `skip` с формулировкой «tests pass individually» | снять skip, починив изоляцию |
| T-04 | MAJOR | в основном CI-прогоне нет таймаута на тест | `--timeout` в grouped-runner |
| T-05 | MAJOR | job `integration-services` отбирает `-m "requires_pg or testcontainers or postgres"` — таких тестов 4; остальные контейнерные тесты без маркеров | проставить маркеры + гейт «testcontainers ⇒ маркер» |
| T-06 | MINOR | 8 `assert True`, в том числе тесты только с docstring | заменить на реальные проверки |
| T-07 | MINOR | ~283 тест-функции без `assert`/`raises` (эвристика) | AST-гейт |
| T-08 | MINOR | `importorskip("fastexcel")`: пакет не объявлен ни в pyproject, ни в uv.lock — тест не выполняется нигде | объявить или перевести на openpyxl |
| T-09 | MINOR | `asyncio_default_fixture_loop_scope` не задан — deprecation-предупреждение в каждом прогоне | задать `function` |
| T-10 | MINOR | per-layer coverage-пороги только informational | включить `--strict` после калибровки |
| T-11 | OBS | `tests/perf` не выполняется нигде | perf-gate или удалить |
| T-12 | OBS | 55 `time.sleep(` в тестах, 15 `wait_for` с таймаутом 0.01–0.1 с | event-driven ожидания |
| T-13 | OBS | 1307 `# type: ignore` и 206 `# noqa` в тестах | рэтчет |
| T-14 | OBS | 167 прямых мутаций `sys.modules`, компенсирующая инфраструктура в conftest | monkeypatch.setitem |
| T-15 | OBS | mutation score baseline 22 % | поднимать инкрементально |
| T-16 | OBS | hypothesis без единого profile | profile `ci` |
| T-17 | OBS | `tests/unit/test_main.py` игнорируется и выполняется нигде | перенести на `app_factory` |

### 4.3. Безопасность и изоляция tenant

Готово: глобальный auth-guard с узким allowlist, authN на WS/SSE/SOAP/GraphQL,
capability-гейт обязателен в prod/staging (нарушение CRITICAL блокирует старт),
RLS с `FORCE`, Argon2id для API-ключей, JWT без `none`, SSRF-guard на части
путей, SandboxedEnvironment для Jinja2, defusedxml, `RestrictedUnpickler`,
`yaml.safe_load`, rate limit на вход, CSRF для cookie-auth, заголовки
HSTS/XCTO/XFO/CSP.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| F-1 | MAJOR | Streamlit: страница «Мастер генерации кода» запускает локальный `subprocess` без `require_auth`; `require_auth` есть в 23 страницах из 71 | централизованный гейт в `setup_page` |
| F-2 | MAJOR | без tenant-контекста ORM-запрос идёт без фильтра (ADR-0448): вне HTTP-путей защита — только RLS | обязать `bind_tenant` на не-HTTP путях |
| F-3 | MAJOR | raw-SQL guard принимает предикат `tenant_id` в любом месте, с `<>`/`!=`, не вырезает `$$…$$`; предикат по другой таблице легализует внешний DML | привязать предикат к целевой таблице |
| F-4 | MINOR | `TABLE <имя>` не разбирается guard'ом | добавить в регулярное выражение |
| F-5 | MINOR | `HashChainLedger` — мёртвый код (0 использований), боевой путь — HMAC `ImmutableAuditStore` | удалить |
| F-6 | MINOR | `OutboundHttpClient` не вызывает `assert_safe_url`; `assert_safe_url` не резолвит DNS | встроить, запретить `**` в `net.*` |
| F-7 | MINOR | CORS: default localhost + `allow_credentials=True`; prod-валидатор запрещает только `*` | запретить localhost в prod |
| F-8 | MINOR | Graylog GELF: TLS-verify отключается опцией | CRITICAL в валидаторе при `tls_verify=false` |
| F-9 | OBS | gRPC: один общий статический `api_key`, mTLS опционален | per-tenant ключи |
| F-10 | OBS | нет `Referrer-Policy` | добавить |
| F-11 | OBS | `/metrics`, `/docs`, `/openapi.json` в public-allowlist безусловно | убрать `/metrics` из allowlist |
| F-12 | OBS | ключ HMAC аудита fallback'ится на общий `secret_key` | выделенный ключ + валидатор prod |

### 4.4. Надёжность

Готово: `LifecycleRunner` с per-op таймаутами и откатом частично поднятых
операций, порядок остановки (дренаж HTTP → подсистемы → соединения → TaskRegistry),
503 на новые запросы при остановке, health-агрегатор с per-check таймаутами,
transactional outbox с claim-lease (`SKIP LOCKED` + advisory lock + sweeper),
inbox-идемпотентность, лок миграций fail-closed, TaskRegistry с сильными ссылками,
персистентные курсоры CDC, circuit breaker fail-closed на misconfig.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| R-1 | MAJOR | Vault: `hvac.Client` без таймаута, чтение под общей `asyncio.Lock`; неудачное чтение возвращает `None` и кэшируется на TTL | таймаут сессии, не кэшировать ошибку |
| R-2 | MAJOR | `CompensatingDriverWorker` не вызывается в composition root — saga с незавершёнными компенсациями не финализируется | подключить в startup (leader-only) |
| R-3 | MAJOR | DLQ retention cleanup не подключён; `dlq.enabled/interval_hours` — dead config | подключить |
| R-4 | MAJOR | Temporal replay без таймаута; на обрезанной истории `replay_workflow` не завершается (проверено исполнением: `asyncio.wait_for` не срабатывает) | предвалидация истории + внешний таймаут job |
| R-5 | MAJOR | legacy outbox-путь (`fetch_pending`, «не multi-instance safe») достижим флагом; sweeper регистрируется на каждом инстансе | запретить legacy в prod, guard по лидерству |
| R-6 | MAJOR | лидер планировщика: одна попытка захвата при старте, без re-acquire | **исправлено** (ADR-0465) |
| R-7 | MAJOR | stuck-pending монитор default-OFF, не включён ни в одном профиле | включить в prod.yml |
| R-8 | MINOR | неограниченные `asyncio.Queue()` в workflow-runner и file-watcher | `maxsize` + метрика |
| R-9 | MINOR | granian без ограничения конкурентности (uvicorn — hardcoded 1000) | вынести в settings |
| R-10 | MINOR | Mongo — REQUIRED-операция старта для опциональной зависимости | понизить критичность |
| R-11 | MINOR | file-watcher без стартового скана — события за время простоя теряются | стартовый scan / reconcile |
| R-12 | MINOR | Kafka-публикация без per-attempt таймаута | producer timeout |
| R-13 | OBS | doc drift: `OutboxSettings.enabled` «default-OFF», фактически `True` | поправить описание |
| R-14 | OBS | `except A, B:` (PEP 758) в прод-коде — пол Python 3.14 | уже зафиксировано: `requires-python = ">=3.14,<3.15"` |
| R-15 | OBS | `shutdown_timeout = graceful − 15`: предположение о preStop захардкожено | один источник |
| R-16 | OBS | HTTP: pool-timeout (30) больше read (15) | `pool` ≤ `connect` |

### 4.5. Данные и миграции

Готово: цепочка линейна (28 файлов, одна голова `c4f8a2d6b9e1`), все downgrade
содержательные (единственный `pass` — `ALTER TYPE ADD VALUE`, обоснован),
лок миграций fail-closed, `alembic check` блокирует, seed без учётных данных,
bootstrap-admin с политикой паролей, RLS-миграция канонична, tenant-колонки
добавлены online-safe, пулы и таймауты настраиваемы, backup-скрипты и
DR-runbook существуют.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| D-01 | MAJOR | retention написан и не подключён: `purge_old_versions`, `start_dlq_cleanup`; `outbox_messages` не удаляется никогда | подключить в scheduler/TaskRegistry, настройки в профиле |
| D-02 | MAJOR | восстановление из бэкапа не прогонялось ни разу (в `disaster_recovery.md` строка «Последняя успешная DR-проверка» была не заполнена); RPO 1 ч только pg_dump без PITR | restore-drill на копии дампа |
| D-03 | MAJOR | все `CREATE INDEX` блокирующие, без `CONCURRENTLY`; на DDL-соединении нет `lock_timeout`/`statement_timeout` | `SET lock_timeout` + retry в `env.py` |
| D-04 | MAJOR | SQLite не запрещён в prod валидатором; на SQLite миграции не выполняются (create_all) | CRITICAL-правило «sqlite в prod запрещён» |
| D-05 | MINOR | FK без индексов: `orders.order_kind_id`, `orderfiles.file_id` | добавить индексы |
| D-06 | MINOR | статусные колонки без CHECK (кроме `audit_log_immutable.outcome`) | CHECK-констрейнты |
| D-07 | MINOR | `username`/`email` глобально уникальны при multi-tenant | зафиксировать в ADR или `(tenant_id, email)` |
| D-08 | MINOR | `audit_hmac_verify_enabled` default False, ни в одном профиле не включён | включить в prod.yml |
| D-09 | MINOR | миграции требуют Redis: убитый по `activeDeadlineSeconds` pod держит лок TTL 300 с | runbook, TTL < deadline |
| D-10 | MINOR | Helm-hook только `pre-upgrade`: при первом `helm install` миграции не выполняются | `pre-install,pre-upgrade` |
| D-11 | OBS | `DateTime` без `timezone=True` в BaseModel и моделях расширений | новые таблицы — только `timezone=True` |
| D-12 | OBS | бэктик в `ck` naming convention (ADR-0463, «Не покрыто») | отдельная миграция |
| D-13 | OBS | `compare_server_default` выключен | включить |
| D-14 | OBS | `application_name` не задаётся; SQL роли приложения с минимальными грантами отсутствует | `app_role.sql` |
| D-15 | OBS | pgbouncer нигде не упомянут | зафиксировать режим pooling |
| D-16 | OBS | docstrings миграций содержат координаты спринтов (рэтчет D281 исключает `versions/`) | почистить |
| D-17 | OBS | slug `seed_default_admin` устарел (админ из миграции удалён) | косметика |

### 4.6. Наблюдаемость и эксплуатация

Готово: structlog-JSON с маскированием PII, async-GELF с очередью и
disk-fallback, единый Prometheus-реестр с CI-гейтом на кардинальность, набор
k8s-проб, multi-window SLO burn-rate алерты с runbook_url, 14 дашбордов,
27 runbook'ов, prod-валидатор с блокирующими CRITICAL, HMAC-цепочка аудита.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| OBS-01 | MAJOR | `PrometheusAlertManager` (cert_expired, circuit_breaker_open…) нигде не инстанцируется — правила не доставляются | рендерить `render_rules_yaml()` при сборке |
| OBS-02 | MAJOR | `CertPrometheusExporter` не создаётся ни в одном lifespan | инстанцировать в startup-phase |
| OBS-03 | MAJOR | OTel TracerProvider без Sampler — 100 % сэмпл в prod | `ParentBased(TraceIdRatioBased(…))` |
| OBS-04 | MAJOR | traceparent не переносится в outbox dispatcher и RabbitMQ publisher | inject/extract |
| OBS-05 | MAJOR | реестр флагов: 124 записи, все владельцы `TBD`, 121 срок истёк; 261 bool-флаг в коде; гейт warn-only | заполнить, включить `--strict` |
| OBS-06 | MAJOR | alertmanager-правила: 3 алерта; helm `prometheustrule` default-OFF; нет правил на пулы, DLQ, лидера, CDC, Graylog | включить в prod, добавить правила |
| OBS-07 | MAJOR | потеря логов при переполнении GELF-очереди не экспортируется и не алертится | gauge `logging_dropped_total` |
| OBS-08 | MINOR | `user_id` в логах всегда `unknown` | биндить из auth-контекста |
| OBS-09 | MINOR | описания ~13 флагов говорят «default-OFF» при `default=True` | гейт |
| OBS-10 | MINOR | нет `/tech/version` (git sha, образ) | реализовать |
| OBS-11 | MINOR | `docs/adr/INDEX.md` неполон (числа — DOC-17) | решение 11 |
| OBS-12 | MINOR | README-блок метрик зафиксирован на HEAD от 2026-12-18 | `--write` перед тегом |
| OBS-13 | MINOR | Streamlit: `require_auth` есть в 23 страницах из 71; 3 страницы исполняют subprocess | гейт в `setup_page` |
| OBS-14 | MINOR | admin-действия пишутся в лог-канал, не в HMAC-цепочку; verify opt-in | писать в `ImmutableAuditStore` |
| OBS-15 | OBS | экспортёр сертификатов в отдельном реестре, не смерженном в `/metrics` | см. OBS-02 |
| OBS-16 | OBS | ветка graypy мёртвая (пакета нет в зависимостях) | удалить |
| OBS-17 | OBS | нет метрик и алертов по лидеру планировщика и отставанию CDC | `scheduler_leader_active`, `cdc_lag_seconds` |

### 4.7. Документация и сигнатуры

Готово: OpenAPI/AsyncAPI/JSON-Schema генерируются из кода; примеры `routes/`
валидны; docstring'и core и dsl в выборке из 40 функций точны; метрики README,
счётчики плагинов и маршрутов генерируются и гейтятся; большая часть
SETTINGS_GUIDE и RPA_GUIDE соответствует коду.

| ID | S | Что | Рекомендация |
|---|---|---|---|
| DOC-01 | MAJOR | туториал 14: `db_call_procedure` с одним позиционным аргументом и несуществующим `args=` | **исправлено** |
| DOC-02 | MAJOR | `db_query(params=…)` — параметра нет | **исправлено** |
| DOC-03 | MAJOR | `db_query_external(query=…)` вместо `sql=` | **исправлено** |
| DOC-04 | MAJOR | `dispatch_action(…, mode=)` — параметра нет; `mode` есть у `invoke` | **исправлено** |
| DOC-05 | MAJOR | `policy.rate_limit(requests=, window_seconds=)` вместо `rate=`, `per_seconds=` | **исправлено** |
| DOC-06 | MAJOR | `policy.circuit_breaker(failure_threshold=…)` — параметры другой версии метода (обёртка процессоров) | **исправлено** |
| DOC-07 | MAJOR | `write_file(content=…)` — параметра нет | **исправлено** |
| DOC-08 | MAJOR | `to("response", code=…)` — строковой формы в Python-цепочке нет | **исправлено** |
| DOC-09 | MINOR | `email(body=)` вместо `body_template=` | **исправлено** |
| DOC-10 | MINOR | `shell(args="<строка>", result_property=…)` | **исправлено** |
| DOC-11 | MINOR | `webhook_verify(signature=…)` вместо `header=` | **исправлено** |
| DOC-12 | MINOR | `docs/dsl/index.md`: `route.from_db()` — метода нет | **исправлено** |
| DOC-13 | MINOR | `route.invoke_llm()` — метода нет (`call_llm`) | **исправлено** |
| DOC-14 | MINOR | дерево в `docs/dsl/index.md`: `builders/base.py` — пакет, `yaml_loader/validate.py` нет | **исправлено** |
| DOC-15 | MINOR | «25 категорий» против «18 categories» в одном файле | **исправлено** |
| DOC-16 | MAJOR | `CLAUDE.md` обещает DB2; код и `AGENTS.md` — не поддерживается | **исправлено** |
| DOC-17 | MAJOR | `docs/adr/INDEX.md`: 249 записей против 426 файлов с номерами (405 вида `NNNN-`, 17 `NNNNa-`, 3 `ADR-NNN-`, один `NNNN.N-`). `generate_adr_index.py` берёт только файлы с заголовком `# ADR-XXXX — …` и не видит 177; `build_adr_index.py` видит 408 и выдаёт другой формат | решение 11 |
| DOC-18 | MAJOR | runbook blue-green и сам скрипт ссылались на устаревший путь `scripts/` (скрипт перенесён в `tools/`) | **исправлено**; прогон runbook'а — решение 12 |
| DOC-19 | MAJOR | DR-runbook: `check_pre_prod.py --only secrets_rotation` (нет ни файла, ни режима), `replay_audit_disk_buffer.sh` | команда исправлена, скрипт помечен |
| DOC-20 | MAJOR | incident-response: `tools/audit/redact_logs.py` не существует | помечен |
| DOC-21 | MINOR | `infrastructure/README.md`: «33 импорта в 16 файлах», фактически 42 в 21 | **исправлено** |
| DOC-22 | MINOR | MIDDLEWARE.md: импорт `core.utils.retry_helper` — модуля нет | **исправлено** |
| DOC-23 | MINOR | docstring `ftp_upload`: «FTP/SFTP», фактически FTP over TLS, SFTP не реализован | **исправлено** |
| DOC-24 | MINOR | SETTINGS_GUIDE: `core/config/base.py` и `services.py` стали пакетами | **исправлено** |
| DOC-25 | MINOR | `yaml_loader/validate.py` в дереве | **исправлено** |
| DOC-26 | MINOR | `AGENTS.md`: фаза от 2026-12-01, повторная проверка не упомянута | **исправлено** |
| DOC-27 | MINOR | пять ссылок на отсутствующий `PLAN.md` | **исправлено** |
| DOC-28 | MINOR | семь скриншотов «(TODO)» в `grafana-import.md`; scaffold-статусы в DR | статус DR снят; скриншоты — за командой |
| DOC-29 | OBS | RPA-процессор `FileWatchProcessor` (`engine/processors/rpa/operations/filewatchprocessor.py`) недостижим из YAML: builder-метода нет. Одноимённый процессор в `engine/processors/file_watch.py` достижим через `watch_files()` | решение 13 |
| DOC-30 | OBS | шаги-конвертеры (`markdown_to_html`, `avro_*`, `protobuf_*`, `toml_*`) не описаны в клиентских гайдах | дописать раздел |
| DOC-31 | OBS | числа в AGENTS и CLAUDE (LOC, профили, модули настроек) разъехались | AGENTS обновлён, хрупкие LOC убраны |
| DOC-32 | OBS | mkdocs: строгий режим включён флагом в CI и Makefile, в `mkdocs.yml` нет `strict: true`; около 900 страниц вне навигации | решение 14 |
| DOC-33 | OBS | перечень entrypoints в `AGENTS.md` неполный | **исправлено** |
| DOC-34 | OBS | «Phase B» в docstring протокола `ActionDispatcher` | **исправлено** |
| DOC-35 | OBS | `dsl/processors/` в дереве — каталога нет | **исправлено** |

При переписывании нашлось больше, чем в аудите (аудитор отметил 9 вызовов из
примерно 35, неверны свыше 25): точка входа `RouteBuilder("id").from_(…)`
вместо classmethod `from_(route_id, source=…)`, `crud_*(id=…)`,
`expose_proxy(port=, path=)`, `timer`, `poll`, `publish_event(topic=, body=)`,
`notify_cascade(…, body=)`, `schedule("…")`, `write_s3(content=…)`,
`proxy(src="/legacy")` (`src` — `<protocol>:<address>`), YAML-блок с
верхнеуровневым `to.response` (в YAML ответ с кодом — шаг в `steps`).

## 5. Исправлено в этой итерации по итогам повторного анализа

| Находка | Исправление | ADR |
|---|---|---|
| R-6 лидер планировщика без re-acquire | единый цикл удержания и захвата; потеря владения приостанавливает задания, возврат возобновляет; неудачный запуск после захвата откатывает лидерство | ADR-0465 |
| — | разметка HTML в `markdown_to_html` экранируется (у пресетов `commonmark`/`gfm-like` библиотеки `html=True`) | ADR-0464 |
| DOC-01…16, 21…27, 33…35 | туториал RouteBuilder и обзор DSL переписаны по сигнатурам; пути, счётчики, DB2, `ftp_upload`, координата фазы в docstring; примеры взяты под гейт `tests/unit/docs/test_tutorial_builder_signatures.py` | — |
| DOC-18…20 | runbook'и DR и incident-response помечают шаги с отсутствующими инструментами; DR говорит, что проверка не проводилась. В runbook blue-green и в самом скрипте исправлен путь к скрипту (`tools/`),
расхождение тела runbook'а со скриптом помечено в статус-блоке; в трёх runbook'ах ссылки на отсутствующий `PLAN.md` заменены на существующий план | — |
| — | стаб `RouteBuilder` перегенерирован: `tools.gen_dsl_stubs --check` находил дрейф двух docstring, один остался после ADR-0464 | — |

## 6. Что проверено исполнением, а что нет

Проверено исполнением локально:

* полная серия по группам CI на срезе метаданных миграций: 54 группы,
  26 336 passed, 219 skipped; 8 тестов, запускающих subprocess через
  `.venv/bin/python`, пройдены в основном дереве;
* полная серия по группам CI на срезе с исправлениями этой итерации
  (`835d7073a`; после него менялись только тексты документов): 54 группы,
  26 332 passed, 222 skipped, 14 xfailed, ошибок нет; упали те же 8 тестов с
  subprocess через `.venv/bin/python`, в основном дереве — 48 passed;
* `alembic upgrade head` → `alembic check` на PostgreSQL 16 (контейнер),
  откат и повторное применение `c4f8a2d6b9e1`;
* DDL корневой миграции `orderfiles` на PostgreSQL 16.15 (одна запись
  ограничения при inline-объявлении);
* tenant-guard для `dlq_inbox` и `audit_log_immutable` до и после правки;
* отказы реального `Replayer` (temporalio 1.38.0) на полной и на обрезанной
  истории;
* пресеты `markdown-it-py` 4.4.0;
* Trivy в режиме CI на образе из master — без находок;
* гейт документации: на страницах до правки 3 failed (сигнатуры, импорты,
  YAML-блок не разбирался парсером), после — 3 passed;
* ветка лидера: 15 тестов с `-W error::RuntimeWarning`, четыре мутанта
  откатной ветки ловятся, 344 passed смежных наборов в worktree и в основном
  дереве после слияния;
* `mkdocs build --strict` по ветке документации — exit 0, предупреждений нет.

Не проверено: CI на новых коммитах (пуш за владельцем), Sign/Verify/Promote,
Trivy в CI с другой базой уязвимостей, сборка образа,
восстановление из бэкапа, поведение на реальных Redis/PostgreSQL/брокерах
под нагрузкой, фактическая конфигурация прод-инстансов, несколько инстансов
планировщика с живым Redis.

На запушенном `2c57bdd0d` красны два job'а. `pre-prod-check` — 25 из 37
проверок, единственный провал — `ruff` хотел переформатировать один файл; на
текущем master `ruff format --check --diff ./src` чист. `Scan (Trivy)` в
`image` — exit 1 по HIGH/CRITICAL, каких уязвимостей — в журнале job'а нет;
локальный скан образа из master чист. Закрывают ли эти падения сделанные
исправления, покажет CI после пуша.

## 7. Решения за владельцем

По умолчанию берётся вариант A. Пункты 1–5 закрывают MAJOR, которые влияют на
работу в проде; 6–14 — усиление. Решение 13 — удаление кода, исполняется
только после подтверждения.

| # | Вопрос | Варианты | Рекомендация |
|---|---|---|---|
| 1 | Источники-подписки под `anonymous` (mq, nats, nats_jetstream, sse, graphql_subscription, websocket) | **A** — источник работает от сервисного принципала; право выдаётся ему явно; без права источник не стартует с понятной ошибкой, тесты без подмены проверки. **B** — оставить `anonymous`, завести политики в seed, описать в runbook. **C** — проверку сделать опциональной флагом. | A |
| 2 | «Тесты» без проверок: `test_http_endpoints.py` (17 без `assert`), 8 `assert True` | **A** — удалить файл, `assert True` заменить проверками, включить `-W error::pytest.PytestReturnNotNoneWarning`. **B** — переписать 17 тестов на ASGITransport. **C** — оставить. | A |
| 3 | Тестовая инфраструктура: flaky-гейт не подключён и 10 записей просрочены; нет таймаута на тест; маркеры integration-job; 6 тестов на skip | **A** — всё: гейт в lint и разбор просроченных записей, `--timeout` в grouped-runner, маркеры контейнерным тестам, снять 6 skip. **B** — только таймаут и гейт. **C** — отдельным планом. | A |
| 4 | Механизмы восстановления не подключены: финализатор saga, очистка DLQ, монитор застрявших записей outbox, retention | **A** — подключить как фоновые задачи лидера, настройки в профиле, ADR. **B** — только монитор и очистка DLQ. **C** — пометить «не включено». | A |
| 5 | Vault-клиент без таймаута и с кэшированием ошибок; legacy-путь outbox; replay без бюджета | **A** — исправить все три (для replay — предвалидация истории и таймаут job). **B** — только Vault. | A |
| 6 | Безопасность: Streamlit без общего гейта; мёртвый `HashChainLedger`; `TABLE` и предикат по чужой таблице в raw-SQL guard; платформенный scope без контекста | **A** — Streamlit-гейт, `TABLE`, удаление `HashChainLedger`; предикат — отдельной задачей; scope — решение по ADR-0448. **B** — только Streamlit-гейт. | A |
| 7 | CI: `persist-credentials`, advisory-сканы секретов и ФС, actions по SHA, Windows-образ вне конвейера, мелочи (guard release, `readOnlyRootFilesystem` миграции, SA token, права docs-publish) | **A** — `persist-credentials`, блокирующий gitleaks и мелочи сейчас; пиннинг по SHA отдельной волной; Windows-образ отдельной задачей. **B** — только `persist-credentials`. | A |
| 8 | Данные: DDL без `lock_timeout`; SQLite не запрещён в prod; миграции не выполняются при первом `helm install`; restore не проверялся | **A** — `lock_timeout`, запрет SQLite в prod, `pre-install` hook — кодом; restore-drill — за владельцем инфраструктуры. **B** — только запрет SQLite. | A |
| 9 | Наблюдаемость: экспортёр сертификатов и реестр алертов не подключены; потеря логов невидима; трейсинг без сэмплирования; нет метрики лидера | **A** — подключить всё кодом в следующей итерации. **B** — экспортёр, реестр алертов, счётчик потерянных логов. | A |
| 10 | Реестр фич-флагов: все владельцы `TBD`, 121 из 124 сроков истёк; описания ~13 флагов противоречат умолчанию | **A** — гейт «описание ↔ умолчание» и чистка ключей — кодом; владельцев и сроки назначает команда. **B** — только гейт. | A |
| 11 | `docs/adr/INDEX.md`: 249 записей против 426 файлов с номерами. `tools/generate_adr_index.py` берёт только файлы с заголовком `# ADR-XXXX — …`; `tools/build_adr_index.py` не видит файлы с суффиксом `a` и выдаёт другой формат | **A** — один генератор (номер из имени файла) в нынешнем трёхколоночном формате, режим `--check` в lint. **B** — оставить. | A |
| 12 | Runbook blue-green расходится со скриптом: обещает перезапись `active.conf`, проверку `nginx -t` и автоматический reload, а `tools/blue_green.sh` меняет только `.blue_green.state` (reload — лишь в `switch` и при `BLUE_GREEN_RELOAD_NGINX=1`; `rollback` не перезагружает nginx). Helm-чарт blue/green не реализует | **A** — сверить runbook со скриптом и прогнать переключение и откат на стенде. **B** — доработать скрипт до поведения runbook'а (`active.conf`, `nginx -t`, reload в `rollback`). **C** — если прод на Helm — переписать runbook под Helm. | A |
| 13 | RPA-процессор `FileWatchProcessor` (`rpa/operations/filewatchprocessor.py`) недостижим из YAML: builder-метода нет; одноимённый процессор `engine/processors/file_watch.py` используется через `watch_files()` и не затрагивается | **A** — удалить процессор по ADR как неиспользуемый. **B** — добавить builder-метод и тест. | A |
| 14 | mkdocs: строгий режим — только флагом команды в CI и Makefile; около 900 страниц вне навигации | **A** — `strict: true` в `mkdocs.yml`, архив объявить `not_in_nav`. **B** — оставить: строгая сборка уже проверяется в job'е. | B |
