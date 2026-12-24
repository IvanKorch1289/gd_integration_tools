# PROD_READINESS_GAPS — 2026-09-14 (обновлено 2026-12-24)

> Реестр позиций, не позволяющих заявить «ГОТОВ К ПРОДУ» без оговорок, либо
> требующих внешних условий. Каждая: owner, тип, причина, минимальный шаг,
> done-criterion, риск, срок. Метод/evidence: `CURRENT_BASELINE.md`,
> `FUNCTIONAL_TEST_REPORT.md` (2026-09-11), `repository-navigation-audit.md`.

## G1. Coverage sweep на	dev-box не достигает ≥70% объединённо

- **Тип**: test-infra. **Owner**: platform-team (QA-инфра).
- **Причина**: полный unit-набор (17.5k тестов) под coverage требует >2 ч
  последовательного прогона на dev-box; чанки >25 мин нестабильны (timeout-kill
  терял данные appends); часть suite'ов (perf, chaos, e2e) по определению
  исключена. Замер этой сессии — см. CURRENT_BASELINE (комбинированный
  coverage.xml + gate).
- **Шаг**: CI-runner с `pytest -n auto --cov` (parallel=true уже в pyproject) +
  единый `coverage combine` на CI; локальные чанки — только для диагностики.
- **Done**: coverage.xml с CI ≥70%, gate strict PASS в pipeline.
  **Частично выполнено (2026-11-10, ADR-0443):** baseline пересчитан по
  последнему валидному замеру — 74 % (было 52.25 %, замер на прогоне с 206
  упавшими тестами), порог гейта берётся из baseline; красный гейт
  (`--threshold 75` при фактических 74 %) устранён.
  **Перемерено (2026-11-18, ADR-0453, волна 34):** grouped-прогон переведён в
  канонический CI-режим (`-n 2 --dist loadfile`) — прежние 74 % были
  branch-числом, гейт же сравнивает line-rate из `coverage.xml`. Перемер дал
  **77.68 %** line-rate (branch 75 %); baseline `.baselines/coverage.json`
  приведён к метрике гейта, порог `target_threshold` = 75 % (S19 K2 W4)
  достигнут. **Остаток:** воспроизвести перемер на CI-раннере (набор тестов
  раннера может отличаться) и поднять порог гейта с 70 % до 75 %.
- **Риск**: локальные числа невоспроизводимы → возможен дрейф вниз без сигнала.
- **Срок**: следующий спринт.

## G2. Push load SLO p99<300ms @300 VU — не измерен на prod-like host

- **Тип**: infra. **Owner**: perf-team + infra.
- **Причина**: dev-box не воспроизводит prod-контенцию; reference 444 RPS /
  p99 150ms есть (LOAD_TEST_RESULTS_2026-09-05), push-профиль требует выделенного
  хоста с prod-yaml.
- **Шаг**: прогон locust-профиля 300 VU на pre-prod стенде.
- **Done**: отчёт с p99 <300ms либо формальный SLO-exception с владельцем.
- **Риск**: неизвестный p99 под пиками → SLA-риск на приёме.
- **Срок**: до приёма в prod.

## G3. R2.DEPS-3: 34 outdated, из них MAJOR-цепочки с родительскими пинами

- **Тип**: dependency. **Owner**: platform-team.
- **Причина**: цепочки aio-pika→aiormq→pamqp, elasticsearch→elastic-transport,
  protobuf/thinc/deepeval, rich→textual, redis 5→8, mypy 1→2 требуют
  скоординированных миграций; patch-хвост (googleapis-common-protos,
  presidio-anonymizer, python-semantic-release) заблокирован родительскими пинами.
- **Шаг**: волнами по одной цепочке: `uv lock --upgrade-package` + прогон
  доменных suite'ов + коммит. Начать с redis 5→8 (наибольший security-хвост).
- **Done**: outdated ≤30 либо каждая позиция с ADR-планом (текущий документ —
  временная ADR-замена).
- **Риск**: накопление security-debt; redis 5.x EOL-окно.
- **Срок**: 2 спринта.

## G4. SOAP business invoke — ✅ ЗАКРЫТО (2026-09-11, `49d929b05`)

- **Тип**: code (P2). **Owner**: entrypoints-team. **Статус**: закрыт.
- **Корень**: `create_app()` никогда не вызывал `register_app_state()` —
  `app.state.invoker` (и reply_registry/vault_refresher) не заполнялись;
  SOAP-роут объявляет `Depends(get_invoker_dep)` → AttributeError в
  dependency-solve → 500 (маскировался CancelledError-шумом очистки
  aiosqlite-сессии, что уводило три раунда диагностики в сторону).
- **Фикс**: вызов `register_app_state(app)` в `_configure_application_components`
  (guarded, как остальные шаги композиции).
- **Live-верификация**: `POST /soap/invoke` с конвертом InvokeRequest
  (action=users.list) + JWT → **200**, `status=ok`, result присутствует;
  незарегистрированная операция → **404 SOAP Fault** (протокольно-корректный
  ответ); forged token → 401.
- **Косметика в backlog**: результат list-экшнов сериализуется через str()
  ORM-объектов — применить _jsonable-нормализацию из auto_register в
  Invoker-сериализации.
- **Шаг**: (1) локализовать cancel-scope (трассировка `anyio.CancelScope.cancel`);
  (2) решить семантику: honest 504/SOAP-Fault при отмене + запрет кидать отмену
  поверх незавершённой DB-транзакции.
- **Done**: `/soap/invoke` с валидной операцией → 200 SOAP-response (или корректный
  SOAP Fault без потери JSON-обёртки).
- **Риск**: SOAP-потребители получают opaque 500; отмена поверх транзакции.
- **Срок**: следующий спринт.

## G5. gRPC business dispatch: мост готов (2026-09-11), остались контракты proto

- **Тип**: code/feature. **Owner**: entrypoints-team. **Статус**: частично закрыт `c348cee87`.
- **Сделано**: RPC auto-доменов более не падают UNIMPLEMENTED NotImplementedError —
  мост `auto_servicer._make_dispatch_behavior` диспетчеризует в
  `dispatch_action("<domain>.<rpc>", source="grpc")` (алиас create→add,
  data-wrap для CRUD, dict→ParseDict). Live-verified: transport → AuthInterceptor
  → регистрация экшнов (добавлена в standalone serve) → dispatch → сервис → БД.
- **Остаток**: (а) proto-стабы lossy — `Get(EmptyRequest)` без id, списки не
  маппятся в single-message, `UserSchemaIn` не несёт обязательные поля
  (SecretStr→Any) — нужна **регенерация proto v2** из JSON-schema экшенов;
  (б) standalone `InvokerGRPCServicer.Invoke` — `get_invoker` DI требует
  app_state, которого в standalone нет (нужен composition-бридж).
- **Done**: (а) proto v2 сгенерированы, Get/List/Create с полным фиделити;
  (б) Invoke в standalone отвечает данными.
- **Риск**: gRPC-потребители имеют транспорт+auth, но бизнес-вызовы через
  авто-домены ограничены; полный обходной путь сегодня — REST/auto.
- **Срок**: следующий спринт.

## G6. MQ-протоколы (Kafka/Rabbit/Redis Streams) — BLOCKED(infra)

- **Тип**: infra. **Owner**: infra + QA.
- **Причина**: брокеры недоступны на dev-box (docker-socket permission,
  M6-#3); подписчики/паблишеры код-верифицированы unit-тестами, live
  producer-consumer не прогонялся в этой сессии.
- **Шаг**: поднятие compose-профиля на CI-runner с docker; прогон
  smoke-сценариев из `tests/integration`.
- **Done**: FUNCTIONAL_TEST_REPORT-строки Kafka/Rabbit/Redis Streams = PASS.
- **Риск**: контрактные regression между версиями брокеров не ловятся.
- **Срок**: вместе с G2 (один стенд).

## G7. MCP HTTP mount default-OFF; MCP серверная часть не верифицирована live

- **Тип**: config/test. **Owner**: ai-team.
- **Причина**: `mcp.http_enabled=false` (default, D-AUDIT-20810) — по дизайну;
  live-проверка MCP tool-call требует подъёма с флагом + auth-конфигурации.
- **Шаг**: dev-профиль с http_enabled=true; smoke: tools/list + restricted call.
- **Done**: матрица MCP = PASS (или явное решение «только stdio-транспорт»).
- **Риск**: низкий (фича off by default).
- **Срок**: по плану ai-team.

## G8. Documentation accuracy: мета-доки с битыми ссылками и противоречиями

- **Тип**: docs (P1, частично исправлено). **Owner**: docs-owner.
- **Исправлено 2026-09-11**: README-пути `/events` и `/webhooks`; navigation
  audit зафиксировал расхождения.
- **Исправлено 2026-11-18 (волна 34, сверка документации с кодом)**:
  * README — блок «Текущие метрики» перегенерирован (`tools/generate_current_metrics.py --write`):
    actions 124 → **132**, OpenAPI 414/142 → **447/146**, тестов 22 389 → **25 639**,
    layer baseline «debt: 37 legacy; contract: 4» → **debt 0; contract 3**;
  * `docs/index.md` — «190+ ADR» → **400**, устаревшая таблица «Status (S164)»
    заменена ссылками на актуальные источники правды, диаграмма слоёв
    приведена к канонической;
  * CLAUDE.md — путь гейта слоёв (`tools/checks/check_layers.py` → `tools/check_layers.py`),
    несуществующие цели `make service-schema` / `make perf` → `make check-service-docs` /
    `make perf-gate`, `make docs` → `make docs-mkdocs`, статус docstring-гейта
    («1 отсутствующий docstring» → **0 missing**), путь `ResponseValidatorProcessor`,
    корень импорта расширений (`gd_integration_tools.core.*` → `src.backend.core.*`);
  * `docs/reference/capabilities.md` — пересобран (`make capability-catalog`):
    `function.call` помечена публичной (ADR-0456);
  * ADR-0450/0452/0453 — добавлены пометки о последующих изменениях волны 34
    (долг слоёв 0, fail-closed мутационный гейт, coverage 77.68 %);
  * `docs/analysis/index.md`, ADR-0087/0088 — исправлены битые/неверно-глубинные
    ссылки;
  * `docs/ARCHITECTURE.md` — «190+ ADR» → 400, несуществующий якорь
    `#stability-matrix` в README, `core.storage.facade` → `services.storage.facade`,
    несуществующие `route.use_auth()` / `route.use_secret()`, таблица слоёв
    приведена к фактической;
  * `docs/adr/WIKI.md` — пересобран (`tools/build_adr_wiki.py`): 288 → **397** ADR
    (был сгенерирован 2026-09-30, новые ADR 0346–0457 отсутствовали);
  * `docs/STATUS.md` — помечен как срез от 2026-10-15 (значения 414 paths и др.
    устарели) со ссылками на актуальные источники;
  * якоря с кириллицей в `docs/ai/AGENT_GUIDE.md` и `docs/workflows/index.md` —
    проставлены явные `{#…}` (mkdocs генерировал пустые `_N`, ссылки работали
    только в GitHub-рендере).
- **Осталось (на 2026-11-20 закрыто)**: mkdocs nav (`mkdocs.yml` — вне зоны правки
  документации): 20 разделов объявлены как «каталог», а mkdocs 1.6 резолвит
  только файлы → в `--strict` это 20 предупреждений; нужен либо явный перечень
  файлов в nav, либо плагин section-index. Плюс 7 ссылок из `docs/**` на файлы
  вне `docs/` (`README.md`, `CHANGELOG.md`, `.security/*.policy.md`,
  `.shared/context/*`, `src/**`) — они корректны для чтения в репозитории, но
  не резолвятся в собранном сайте.
- **Исправлено 2026-11-20 (хвост G8 закрыт, строгая сборка зелёная)**:
  * Воспроизведён реальный дефект: `mkdocs build --strict` падал с
    **27 warnings** → `Aborted with 27 warnings in strict mode!`. Тем самым
    CI-джоб `docs-publish.yml` (`uv run mkdocs build --clean --strict`) был
    красным — это не «документационный хвост», а сломанный гейт;
  * **nav (20 записей)**: mkdocs 1.6 резолвит только файлы, а разделы были
    объявлены каталогами (`dsl/`, `adr/`, …) → 20 × «A reference to '…' is
    included in the 'nav' configuration, which is not found». Исправлено на
    реальные файлы: 17 разделов → `<dir>/index.md`, `cookbooks/` →
    `cookbooks/README.md` (в разделе нет `index.md`), `adr/` → `adr/INDEX.md`
    (канонический slot-индекс со ссылками на все 400 ADR; `adr/WIKI.md` —
    хронологическая сводка, остаётся доступен);
  * **7 ссылок на файлы вне `docs/`** заменены на inline-код путей: в
    собранном сайте такие ссылки всё равно не резолвятся, а читаемость в
    репозитории сохранена. Для генерируемого `docs/adr/WIKI.md` правка
    внесена в **генератор** (`tools/build_adr_wiki.py`), WIKI пересобран;
  * **новый `docs/runbooks/index.md`** — у раздела Runbooks не было точки входа
    (25 плоских файлов); добавлена посадочная страница с группировкой по
    сценариям;
  * пересобраны оба ADR-индекса (`tools/build_adr_index.py`,
    `tools/build_adr_wiki.py`) — они отстали от фактических 421 ADR-файлов;
  * **попутно**: `tools/checks/check_tenant_isolation.py` — в обработчике
    ошибки загрузки allowlist'а использовался `sys.stderr` без `import sys`
    (латентный NameError в пути ошибки гейта) → добавлен импорт;
  * **Итог**: `uv run mkdocs build --strict` → **exit 0, 0 warnings**
    (было: abort на 27 warnings).
- **Остаток**: 18 «дополнительных» ADR-документов вида `0109a-…`,
  `0352.1-…` не попадают в `adr/INDEX.md` — генератор выделяет слоты только
  по шаблону `^(\d{3,4})-` (первичные ADR). Файлы собираются и доступны в
  сайте, но не связаны с индексом. Требует решения владельца: расширять
  слот-семантику генератора или завести отдельный индекс addenda.
- **Шаг**: волна doc-fix по §8 navigation audit (каждая правка — атомарный
  commit; числа — только из `manage.py` inventory).
- **Done**: 0 битых путей в CLAUDE.md/mkdocs nav; согласованные числа actions.
  **Выполнено 2026-11-20**: `uv run mkdocs build --strict` → 0 warnings, exit 0;
  nav-ссылки резолвятся; 7 внешних ссылок заменены на inline-код путей.
- **Риск**: AI-агенты/новые разработчики ориентируются на «источник правды»,
  которого не существует.
- **Срок**: закрыто 2026-11-20 (хвост: индекс addenda ADR — на решение владельца).

## G9. 8 S20-scaffold pre-prod gates в WARN (требуют прод-трафика)

- **Тип**: test-infra. **Owner**: SRE.
- **Причина**: semantic-cache hit-rate, RCA и др. — warn-only до появления
  прод-трафика; не кодо-дефекты.
- **Шаг**: переключение gate в enforcing после 2 недель трафика.
- **Done**: 33/36 PASSED enforcing.
- **Риск**: отсутствует (осознанный scaffold).
- **Срок**: post-production.

## G10. Navigation debt (CONSOLIDATE/DEPRECATE/DELETE-кандидаты)

- **Тип**: architecture. **Owner**: architecture-team.
- **Причина**: полный список — navigation audit §8: байт-в-байт дубль
  `core/services/base_external_api.py` (0 импортёров), тройная терминология
  plugin, тройной дубль AI-процессоров, runtime-dead `entrypoints/email|scheduler`,
  `dsl/setup.py`, `audit_versioning.py`.
- **Шаг**: волнами per navigation-audit verdicts; удаление — только после
  полного static+dynamic proof и в новом release cycle.
- **Done**: 0 CONSOLIDATE-пар с живыми потребителями по обе стороны.
- **Риск**: дубли расходятся поведением → скрытые баги (прецедент —
  create_task-контракт в этой сессии).
- **Срок**: 2-3 спринта.

## G11. DSN-драйверы вне extras: `pyodbc` (MSSQL sync), `ibm_db_sa` (DB2)

- **Тип**: dependency. **Owner**: platform-team.
- **Статус**: 🟡 ЧАСТИЧНО ЗАКРЫТ (2026-10-28, гриллинг раунд 2, Q2 —
  согласовано владельцем, lock-чанж выполнен).
- **Причина**: DSN-конструкторы (`core/config/database.py`) упоминали
  `pyodbc` и `ibm_db_sa`, но они не были объявлены ни в `[project.dependencies]`,
  ни в одном extra — сборка DSN падала бы в рантайме как
  `ModuleNotFoundError` внутри SQLAlchemy. Дополнительно: `psycopg`
  (новый дефолт sync-драйвера PostgreSQL) объявлен в extra `sources-cdc`,
  а не в `db_drivers`; `aiosqlite` — в `dev-light`/test-extra'ах, не в core.
- **Закрыто**: `clickhouse-connect>=0.7.0,<1.0.0` и `pyodbc>=5.0.0,<6.0.0`
  объявлены в extra `db_drivers` (`pyproject.toml:216-217`), lock обновлён
  (`uv lock` → 681 пакет, `uv lock --check` — зелёный); allowlist'ы очищены
  (`check_declared_dependencies` 78 → 77 записей, `check_dsn_drivers` — только
  `ibm_db_sa`); `DB_DRIVER_DECLARATIONS` дополнен `pyodbc`/`clickhouse_connect`;
  DSN MSSQL sync теперь собирается: `mssql+pyodbc://sa:P%40ssw0rd@host:1433/db`.
  Гейт `tools/check_dsn_drivers.py` получил разделение scope: в CI блокирует
  только класс «драйвер не объявлен» (`--scope declarations`), availability
  требует установленных extras и не блокирует.
- **Осталось**: `ibm_db_sa` — проприетарный пакет (требует установки IBM DB2),
  в публичных extras недоступен → остаётся в allowlist. `psycopg[binary]`
  объявлен в `sources-cdc`, а не в `db_drivers`: prod-образ без этого extra
  деградирует sync-движок в `None` + warning; перенос — отдельное решение
  (увеличивает образ).
- **Риск**: MSSQL/DB2 нельзя сконфигурировать без ручной установки драйвера;
  в compose-образе (`--extra dev-light`) `oracledb`/`aioodbc`/`aiomysql`
  тоже отсутствуют.
- **Срок**: закрыто для `pyodbc`/`clickhouse-connect`; `ibm_db_sa` — Sprint 36+.

---

## G12. Capability-декларации процессоров не проверяются в рантайме

- **Тип**: security-архитектура. **Owner**: platform-team + владелец
  авторизации.
- **Статус**: 🟢 ЗАКРЫТО (2026-11-18, ADR-0456, волна 34) — enforcement перенесён
  в движок; ранее (ADR-0361) статус был «зафиксирован, починка отложена».
- **Причина (было)**: `BaseProcessor.auth_check` ведёт в синхронный
  `AuthorizationGateway.check`, где единственный allow-источник — exact
  in-memory policy (в проде пусто), sync-хуки Casbin/OPA отсутствуют (есть
  только async `casbin_step`/`opa_step`), а `CapabilityGate.check` в этом пути
  не вызывается → **deny для любого** `required_capability` (41+ процессоров).
  Runtime-проверка: `allowed=False, reason='policy denied: read'`; контрольный
  эксперимент — после `add_policy("anonymous","read","rpa.file.list","allow")`
  → allow.
- **Что сделано в Wave 13**: capability-охват НЕ расширялся (добавление
  `required_capability` сломало бы процессор); риски закрыты доменными
  guard'ами (ADR-0359) и path-allowlist (ADR-0358); декларативность
  зафиксирована гейтом `tools/check_decorative_capabilities.py` (baseline 45).
- **Что сделано в волне 34 (ADR-0456)**: проверка capability шага вынесена из
  процессоров (opt-in, 7 из 64) **в движок** — `dsl/engine/capability_guard.py`
  вызывается до `processor.process()` в основном, параллельном и вложенном
  путях. Шаг без декларации → поведение не меняется; шаг с декларацией →
  канонический гейт (runtime-resolver, ADR-0366), отказ = `failed` + `stopped`,
  шаг не выполняется, в trace — `denied`. Идемпотентность: `capability_verified`
  не даёт второй проверки и второго audit-события `capability.check`.
  Гейт декоративных деклараций: `tools/check_decorative_capabilities.py` → 0.
- **Осталось**: единый app-level gateway с OPA/Casbin в processor-пути (ADR-0361
  вариант «отдельный ADR + владелец») — не входит в волну 34. Маппинг
  principal→plugin НЕ рекомендуется (открывает 71 core-capability для
  `principal=anonymous`).

---

## GAP-WF-4.5. SLA-алертинг workflow не реализован (`SlaTracker` мёртв)

- **Тип**: code (P1). **Owner**: K3 DSL+Workflow.
- **Статус**: 🟢 ЗАКРЫТО (2026-10-30, `d06526789` — ADR-0403;
  2026-11-02, `2b6ceb149` — ADR-0408).
- **Решение**: мёртвый класс `SlaTracker` удалён вместе с
  эскалационной логикой; контракт заменён измеримым — pg-runner
  (`infrastructure/workflow/runner.py`, `_record_sla_compliance`) при
  наличии бюджета времени (маркеры инстанса `__sla_hard_limit_s` /
  `__execution_timeout_s` → `run_timeout_s` спеки) эмитит
  `workflow_sla_compliance_total` на завершениях succeeded и failed; при
  cancel, без бюджета и при падении runner'а с неожиданным исключением
  (инстанс помечается failed без оценки SLA) метрика не эмитится. См.
  `core/observability/workflow_sla.py` и `docs/ops/workflow-sla-alerts.md`.
  Email/Slack-эскалации по-прежнему нет. Остаток за владельцем: включить
  поставляемые с helm-чартом Prometheus-правила
  (`deploy/helm/gd-integration-tools/templates/prometheusrule.yaml`,
  ADR-0440) — `prometheusRule.enabled` по умолчанию `false`.
- **Сводка**: [OWNER_TASKS.md](OWNER_TASKS.md) § 8.

---

## Обновление 2026-09-14 (волны 6–9)

| Изменение | Коммит |
|---|---|
| G4 SOAP invoke → ✅ ЗАКРЫТ (underscore→dot + type coercion) | `1d93316aa` |
| G5(b) standalone Invoke → ✅ (state bootstrap + get_invoker fix) | `a6730dced` |
| P0 bootstrap-admin (reference-only seed) → ✅ | `e7ab9aeba` |
| OP-3/OP-6 гейты → blocking CI jobs | `d201251ba` |
| CVE-diff в SBOM gate | `619040c6c` |
| Contract matrix (action × REST/gRPC/SOAP) | `35f06b299` |
| Write-CRUD восстановлен (ServiceHelper) | `a6730dced` |
| auth_login admin_roles claim | `817eff4c1` |
| Temporal runtime app fix | `5ee45d8db` |

## G13. D-4: UNION/CTE обходят ORM tenant-фильтр (кросс-tenant чтение)

- **Тип**: security / multi-tenancy. **Owner**: platform-team.
- **Статус**: 🟢 ЗАКРЫТ (ADR-0428, волна 26) — patch-слой `_filter_statement`
  фильтрует ветви `CompoundSelect` и определения CTE; 4 кейса
  `tests/unit/core/tenancy/test_tenant_filter_union_cte_d4.py` переведены из
  strict-xfail в обычные тесты (проходят на реальном SQLAlchemy 2.0.55 + SQLite).
- **Суть (было)**: фильтр добавлял tenant-предикат только к верхнему уровню
  statement; в `CompoundSelect`/CTE сущности живут в ветвях → под tenant-a
  `union_all` возвращал строки tenant-b.
- **Почему прежние попытки не сработали**: `replacement_traverse` требует
  **callback** (функцию замены), а не словарь; пересборка `CompoundSelect`
  через приватный API нестабильна.
- **Что сделано в волнах 24–25**: raw-SQL guard стал fail-closed без tenant-контекста
  и ограничен main-движком (ADR-0417); добавлен единый канон tenant-таблиц
  (`core/tenancy/tenant_tables.py`), из него же импортируется RLS-политика миграции.
  Остаточная дыра — только ORM-ветвление.
- **Критерии приёмки — выполнены**: (1) кейсы перешли из strict-xfail в обычные
  тесты; (2) проверка на реальном SQLAlchemy 2.0.55 (не на моках), SQLite
  in-memory; (3) решение на публичном API
  (`sqlalchemy.sql.visitors.replacement_traverse`), приватные атрибуты не
  используются; (4) версия SQLAlchemy и режим SQLite зафиксированы в ADR-0428.

Оставшиеся инфраструктурные: G1/G2/G6 — требуют CI-runner, prod-стенд, брокеры.
Оставшиеся кодовые: G5(a) proto v2 (backlog), G8 docs хвост (backlog), G10 nav debt (backlog).

---

## Обновление 2026-11-20 (re-verification)

| Изменение | Статус |
|---|---|
| G8 docs хвост → закрыт: `mkdocs build --strict` 27 warnings → **0**, exit 0 (CI-джоб `docs-publish.yml` был красным) | ✅ |
| Tenant-allowlist инвариант «100 % classified» → восстановлен (40 unclassified → 0): дрейф allowlist после Wave 4.3 (`8712f3640`, разбиение `SQLAlchemyRepository` на миксины) и волны 33 (LAYERS-инверсия AI-gateway) | ✅ |
| `tools/checks/check_tenant_isolation.py`: латентный `NameError` (`sys` без импорта) в пути ошибки гейта | ✅ |
| `tools/checks/check_tenant_isolation.py`: JSON-отчёт дополнен счётчиками `total_direct_get_allowlisted/unclassified` | ✅ |
| Регрессионный тест инварианта классификации (`test_all_findings_classified`) | ✅ |
| G10 nav debt — доказательство мёртвости кандидатов (`core/tool_sandbox`, `dsl/audit_versioning`, `dsl/setup`, `entrypoints/email`, `entrypoints/scheduler`): production-импортёров нет, только собственный тест | 📋 в работу |
| G13 / G12 — статус без изменений | — |

Актуальный статус: **G8 закрыт**, GAP-WF-4.5 закрыт (см. выше); остальные
кодовые позиции — G5(a) proto v2, G10 nav debt, G12 (app-level
OPA/Casbin gateway).
Инфраструктурные G1/G2/G6/G9 — вне репозитория (CI-runner, prod-стенд,
брокеры, прод-трафик).

## Обновление 2026-12-24 (повторная проверка готовности)

Источник: `docs/analysis/2026-12-24-production-readiness-re-check.md` —
семь уровней, находки с доказательствами, решения за владельцем. Позиция
закрывается доказательством; что доказательства не получило — переносится.

| Изменение | Статус |
|---|---|
| G1 (coverage на CI): локальная серия по группам CI — 54 группы, 26 326 passed; на CI-раннере не воспроизведено | без изменений |
| G5(a) proto v2, G10 nav debt, G12, G13 — без изменений; новый кандидат G10 — RPA-процессор `FileWatchProcessor` (`rpa/operations/`) недостижим из YAML | без изменений |
| G9 (pre-prod gates в WARN) — нужна прод-нагрузка | без изменений |
| Восстановление из бэкапа ни разу не прогонялось (`docs/runbooks/disaster_recovery.md`); прогон runbook blue-green не зафиксирован | новая позиция, решения 8 и 12 повторной проверки |
| Реестр фич-флагов: все владельцы `TBD`, 121 из 124 сроков истёк | новая позиция, решение 10 |
| Готовность в целом: «к продусу — с оговорками», три позиции до подписи релиза — раздел 1 повторной проверки | — |
