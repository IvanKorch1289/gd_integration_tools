# Повторная проверка готовности функционала к проду (2026-12-25)

> **Обновление (2026-12-30).** Блокеры F-02/F-25, F-03, F-06, F-23 и F-24
> закрыты — [закрытие блокеров](2026-12-30-blocker-fixes.md). Этот документ
> фиксирует состояние на 2026-12-25 и остаётся историческим снимком.

> **Вердикт не изменился: к проду не готов.** С [проверки исполнением от
> 2026-12-24](2026-12-24-functional-readiness.md) код приложения не менялся:
> ни одна из F-01…F-24 не исправлена, решения 1–11 не выбраны. Этот проход
> добавил шесть находок (F-25 уточняет прежнюю таблицу, F-26…F-30 новые),
> привёл документацию в соответствие с исполнением и переработал четыре
> трудночитаемые функции без изменения поведения.

## 1. Что изменилось с 2026-12-24

| Объект | Состояние | Доказательство |
|---|---|---|
| Код приложения | Не менялся | `git diff --stat 558006112..dbdafa27c -- src extensions routes manage.py alembic config_profiles tools` пуст |
| Живой контур | Приложение перезапускается | `compose-app-1` — 4022 перезапуска; в журнале `LifecycleStartupError` на обязательной операции старта и «Остановка приложения из-за ошибки инициализации»; 4 воркера и ClickHouse healthy |
| CI на `dbdafa27c` | 3 запуска из 20 красные | `lint` — «Service .get(id) without tenant filter: 130 → Many service lookups without tenant filter»; `security` — pip-audit: 19 известных уязвимостей и 1 неблагоприятный статус проекта в 690 пакетах (14 уязвимостей в 2 пакетах), contract-diff: «GraphQL auto-schema не построена (нет actions?)» и «ActionMatrix: 1 validation error for DatabaseConnectionSettings»; `release-gate` — агрегат обязательных статусов |
| Документация | Согласована с исполнением | ветка `docs/readiness-2026-12-25`, раздел 5 |
| Трудночитаемые функции | Переработаны, поведение сохранено | ветка `refactor/readable-functions`, раздел 6 |

## 2. Уточнение к отчёту от 2026-12-24

Строка «Вход по паролю — Работает» в разделе 3 верна только за временной
диагностической правкой RLS-слушателя. На немодифицированном `master` вход
по паролю недоступен — см. F-25. Формулировки в README и `docs/security/AUTH.md`
исправлены.

## 3. Новые находки

### F-25. На `master` вход по паролю отвечает 500 — блокер (уточнение F-02)

Тот же дефект, что F-02: RLS-слушатель выполняет
`SELECT set_config('app.tenant_id', %s, true)` через `exec_driver_sql`
(`src/backend/infrastructure/database/rls_listener.py:86`), asyncpg не
подставляет `%s`, транзакция обрывается. Исполнением на четвёртом стенде
(код `master` без правок, слушатель включён): `POST /api/v1/auth/login` с
step-up токеном → 500 без заголовка `X-Tenant-ID`, с `X-Tenant-ID: default`
и с `X-Tenant-ID: tenant-b`; в журнале — `syntax error at or near "%"` и
`current transaction is aborted`. Следствие: без правки кода JWT-вход
недоступен, а с ним — все защищённые эндпоинты для человека. Закрывается
решением по F-02; отдельного решения не требует.

### F-26. Инвалидация кэша по шаблону и по тегу ничего не делает — серьёзно

Действия `admin.invalidate_cache_by_pattern` и
`admin.invalidate_cache_by_tag` (`src/backend/services/core/admin.py:155,170`)
отвечают 200 с `removed: 0`, пока в процессе не создан `UnifiedCacheFacade`.
`CacheInvalidator` при пустом списке бэкендов возвращает 0
(`src/backend/infrastructure/cache/invalidator.py:200`); бэкенды регистрирует
только фабрика кэша (`src/backend/infrastructure/cache/factory.py:76`), а её
вызывает ленивая svcs-фабрика фасада
(`src/backend/plugins/composition/service_setup.py:182,197,214`).

Исполнением: ключи `probe:s01:key` (в том числе с префиксом тенанта) лежали
в базах 0–3 Redis; `{"pattern": "probe:s01:*"}` → `{"removed": 0}`, ключи на
месте. В отдельном процессе на том же Redis: до `create_cache_backend()` —
`_backends == []`, удалено 0; после — `['TenantCacheBackend']`, удалён 1 ключ.

Побочный вывод: блокировки этот путь не стирает — обёртка добавляет к шаблону
префикс тенанта, поэтому `lock:*` недостижим. Стирает блокировки только
`admin.invalidate_cache` (F-10).

### F-27. SAML-вход всегда 503 — серьёзно

`GET /auth/saml/login` и `POST /auth/saml/acs` отвечают 503 «SAML
SP-initiated flow disabled or not configured». Эндпоинты читают
`app.state.saml_sp_handler` и `app.state.saml_validator_factory`
(`src/backend/entrypoints/api/v1/endpoints/auth_saml.py:39,152`); ни одно из
имён не присваивается в `src`, `extensions`, `routes`, конструктор
`SamlSpHandler(` не вызывается нигде. Runbook
`docs/runbooks/saml-troubleshooting.md` описывает диагностику входа, который
на `master` не работает.

### F-28. HITL-эндпоинты недостижимы — серьёзно

Четыре эндпоинта `/api/v1/hitl/*` читают `app.state.hitl_service`
(`src/backend/entrypoints/api/v1/endpoints/hitl.py:93`); атрибут нигде не
присваивается — за проверкой прав всегда 503 «HITL service not configured».
Исполнением суперпользователь получает 403 «Permission 'hitl.resolve'
required»: разрешение не выдаётся даже `is_superuser` (класс F-15).
Runbook `docs/runbooks/hitl-stuck-workflow.md` опирается на эти эндпоинты.

### F-29. Инвентарь плагинов читает другой атрибут — замечание

Загрузчик плагинов кладётся в `app.state.plugin_loader`
(`src/backend/plugins/composition/lifecycle/plugin_loader.py:75`,
`src/backend/plugins/composition/lifecycle/startup_phases/services.py:223`),
а читатели ищут `plugin_loader_v1`
(`entrypoints/api/v1/endpoints/plugin_inventory.py:43`,
`admin_plugins/helpers.py:123`) и `plugin_loader_v11`
(`src/backend/cli/plugin.py:69`). Загрузчик по умолчанию выключен, поэтому
исполнением ответ `{"enabled": false, "reason": "V11_PLUGIN_LOADER_ENABLED=false"}`
совпадает с ожидаемым; при включении флага инвентарь и админка плагинов
продолжат сообщать, что загрузчик выключен (по коду).

### F-30. `include` в файле с `extends` отбрасывается — замечание

При слиянии родителя с ребёнком из результата исключаются обе директивы
(`src/backend/dsl/yaml_loader/resolve.py:141,145`), поэтому
`include` того же файла не обрабатывается: шаги включённого файла в маршрут
не попадают, ошибки нет. Закреплено характеризационным тестом
`test_include_is_dropped_when_file_also_extends` (ветка
`refactor/readable-functions`, текущее поведение сохранено).
В поставляемых `routes/` и blueprint'ах файлов с обеими директивами нет.

## 4. Кандидаты по коду — исполнением не проверялись

Статический просмотр родственников F-01…F-24. Каждому нужна проверка на
стенде или тест, прежде чем включать в список дефектов.

| Где | Что видно по коду |
|---|---|
| `entrypoints/stream/subscribers.py:23,64` | декораторы `@…router.subscriber` на роутерах, равных `None` (класс F-01) |
| `config_profiles/dev.yml:116,86` | `mongo.enabled: true` без сервиса, `redis.enabled: false` (класс F-01) |
| `manage.py:90` | `http3-serve` ставит переменные окружения внутри команды, дубль `src/backend/cli/runtime.py:101` (класс F-08) |
| `entrypoints/middlewares/api_key.py:139` | тенант ключа API зашит как `default` |
| `entrypoints/middlewares/tenant.py:209`, `entrypoints/websocket/ws_auth.py:64` | `TenantMiddleware` пропускает websocket; сессия WS без тенанта — всегда `default` (класс F-05) |
| `core/auth/auth_selector.py:116,213,246` | вход по API-ключу и экспресс-вход без тенанта в контексте (класс F-05) |
| `infrastructure/repositories/base/helpers.py:105,173`, `base/versioning_mixin.py:84` | `scalars().first()` без `unique()` для сущности с joined-коллекцией (класс F-23) |
| `extensions/core_entities/users/admin.py:35` | sqladmin: создание без пароля, редактирование пишет пароль как есть (класс F-24) |
| `entrypoints/sse/handler.py:57,320` | `_to_primitive` не сериализует ORM-объект |
| `dsl/engine/processors/workflow/workflow_subprocess.py:79` | `app.state.workflow_backend`, `current_workflow_handle`, `workflow_namespace`, `workflow_task_queue` читаются, но нигде не присваиваются: дочерний workflow всегда без связи с родителем |
| `services/ai/ai_agent/__init__.py:131` | `app.state.ai_agent_service` читается, но нигде не присваивается: всегда строится «голый» `AIAgentService` |
| `dsl/engine/processors/streaming/operations.py:75` | `broker.purge(channel)` |
| `services/ops/notification_adapters.py:127` | `TELEGRAM_BOT_TOKEN` читается из окружения напрямую |
| `infrastructure/secrets/vault_backend.py:62` | креды Vault читаются из окружения напрямую, минуя настройки |
| `observability/sentry_init.py:57`, `observability/otel_auto.py:103`, `services/ai/gateway_adapter.py:232` | `APP_ENVIRONMENT` читается из окружения напрямую |

### Проверены и не подтвердились

- «Второй путь стирания блокировок через `invalidate_cache_by_pattern`» —
  блокировки не затрагивает (F-26), но выявил тихий no-op.
- «Ошибки при штатной остановке» (`plugins/composition/lifecycle/shutdown.py:121,199`) —
  остановка по SIGTERM на стенде прошла без ошибок: «Приложение
  остановлено», «Application shutdown complete».
- «Файлы с формой `except A, B:`» — это допустимый синтаксис Python 3.14
  (PEP 758), не дефект.

## 5. Документация

Ветка `docs/readiness-2026-12-25`. В точках входа добавлен статус по
исполнению со ссылкой на отчёт от 2026-12-24, чтобы заявленные возможности не
читались как работающие.

- `README.md`: блок статуса перед значками; таблица «Статус по исполнению»
  вместо абзаца от 2026-12-01 (добавлена строка «Вход по паролю»); верное имя
  переменной `MCP_HTTP_ENABLED`; предупреждение перед «Доступные сервисы»;
  примечание после примера REST и в таблице сервисов.
- `ARCHITECTURE.md`, `CLAUDE.md`, `docs/index.md`: статус gRPC, MCP, SOAP,
  WebSocket, DSL-маршрутов, RLS-слушателя и тенанта в JWT.
- Учебники `00_getting_started`, `01_first_route`, `07_rag_pipeline`,
  `12_mcp_server`: предупреждения о старте, `bootstrap-admin`, маршрутах по
  HTTP-пути, действиях `rag.*` и HTTP-транспорте MCP; для `mcp_http_enabled`
  исправлено умолчание (`False`) и указан верный путь к `mcp_settings`.
- `docs/security/AUTH.md`, `AUTH_PROTOCOL_MATRIX.md`, `docs/middleware/MIDDLEWARE.md`:
  заголовок `X-Tenant-ID`, отсутствие эндпоинта «текущий субъект», 500 на
  входе, WebSocket и ключ API, RLS-слушатель.
- Runbook'и и инструкции: `docs/runbooks/blue-green-rollback.md`,
  `saml-troubleshooting.md` (последствия `FLUSHDB`), `docs/deployment/`,
  `docs/ops/infra-release-checklist.md`, `docs/config/SETTINGS_GUIDE.md`
  (обязательные ключи, `ssl_mode`), `docs/integration/INTEGRATION_GUIDE.md`,
  `src/backend/infrastructure/README.md`, `deploy/k8s/README.md`.

Независимое ревью ветки: первый раунд MAJOR=5, MINOR=7 (лишняя колонка в
таблице, неточности про `X-Tenant-ID` и SOAP, две битые ссылки) — исправлены;
повторный раунд — MAJOR=0, MINOR=5 (имена и формулировки), замечания устранены.
`mkdocs build --strict` — rc=0.

## 6. Переработанные функции

Ветка `refactor/readable-functions`. Изменена только структура: сигнатуры,
тексты ошибок и журналов, порядок операций сохранены; новых классов и
зависимостей нет. Поведение закреплено тестами до правки.

| Функция | Цикломатическая сложность | Покрытие модуля |
|---|---|---|
| `_materialize_control_flow_params` (`dsl/yaml_loader/control_flow.py`) | 30 → 7 | 47% → 100% |
| `run_hub_notebook` (`services/jupyter/hub_run_orchestrator.py`) | 18 → 8 | 98% → 99% |
| `GZipCompressionExcludingMiddleware._compress` | 16 → 9 | 90% → 100% |
| `_resolve_include_extends` (`dsl/yaml_loader/resolve.py`) | самая сложная функция модуля теперь `_apply_includes` — 7 | 20% → 100% |

Сложность — по `crapper --no-coverage`; ни одна функция четырёх модулей не
превышает 9. Добавлено 56 тестов (характеризационные — до правки). Удалены
четыре неиспользуемые sentinel-константы `_MISSING` в пакете загрузчика YAML.

Остальные функции с высокой сложностью (`SagaLRAProcessor.process`,
`PollCDCBackend.subscribe`, `_patch_rpc_methods`, `init_application_logging`)
не трогались: у них средний и высокий риск, нужны отдельные характеризационные
тесты и решение владельца.

Независимое ревью рефакторинга: MAJOR=0, MINOR=3 — момент замера длительности
и позиция `import yaml` возвращены к исходным последующим коммитом; третье
замечание — перенесённый старый комментарий в неизменённой функции.

## 7. Решения за владельцем

Решения 1–11 — в отчёте от 2026-12-24, раздел 7; все остаются открытыми.

| № | Вопрос | Варианты |
|---|---|---|
| 12 | F-26, инвалидация кэша | A) создавать бэкенд кэша при старте и отвечать ошибкой, если бэкендов нет; B) убрать оба действия до ADR; C) оставить, пометить «не работает» |
| 13 | F-27, SAML | A) собирать `SamlSpHandler` и фабрику валидатора в lifespan при включённом SAML; B) не публиковать `/auth/saml/login` и `/acs` до ADR; C) оставить, пометить в runbook |
| 14 | F-28, HITL | A) регистрировать `hitl_service` в lifespan и выдать `hitl.resolve` суперпользователю; B) отключить роутер до ADR |
| 15 | F-29, инвентарь плагинов | A) привести читателей к `app.state.plugin_loader` и добавить тест с включённым загрузчиком; B) оставить до решения по загрузчику плагинов |
| 16 | F-30, `include` с `extends` | A) обрабатывать `include` до слияния; B) ошибка загрузки при обеих директивах в одном файле; C) оставить, задокументировать |
| 17 | CI | A) чинить `lint`, `security` и `release-gate` до каких-либо исправлений продукта; B) сначала блокеры F-01…F-24, CI после |

## 8. Метод и что не проверено

**Стенд (четвёртый подъём).** Рабочее дерево без `.env`, профиль `dev`;
`postgres:16-alpine`, `redis:7-alpine`, `rabbitmq:3.13-management-alpine`;
миграции до head `c4f8a2d6b9e1`; Mongo выключена, заглушки ключей,
`DB_SSL_MODE=disable` (конфигурация F-01). RLS-слушатель выключен штатным
флагом `FEATURE_RLS_POSTGRES_ENFORCE=false` — иначе вход даёт 500 (F-25).
Пользователь создан скриптом тем же путём, что `bootstrap-admin` (команда
падает — F-03). Стенд демонтирован, исходники не правились.

**Не проверено:** вход по API-ключу и LDAP; кандидаты раздела 4 исполнением;
действия по F-07 повторно (код не менялся); профиль `prod`; портал
разработчика; CI локально — использованы журнали GitHub на `dbdafa27c`.
