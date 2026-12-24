# ADR-0463 — Целевые метаданные миграций полны: `alembic check` стал блокирующим гейтом

* Статус: Accepted (2026-12-24)
* Затрагивает: `src/backend/core/domain/models/raw_sql_tables.py` (новый),
  `src/backend/core/domain/models/{__init__,rule_engine,outbox,dsl_snapshot}.py`,
  `src/backend/core/tenancy/{tenant_tables,sqlalchemy_filter}.py`,
  `src/backend/infrastructure/database/migrations/target_metadata.py`,
  `src/backend/infrastructure/workflow/saga_state.py` (комментарий таблицы),
  `src/backend/infrastructure/README.md`,
  `extensions/core_entities/files/domain/models.py`,
  миграции `c4f8a2d6b9e1` (комментарий также в `9a761d1f1695`),
  `tests/integration/{conftest,test_schema_matches_models_pg}.py`,
  `tests/unit/core/tenancy/test_tenant_guard_adr0417.py`
* Дополняет: ADR-0188 (модели ядра в `core/domain/models`), ADR-0417
  (канонический список tenant-таблиц)
* Пересматривает: ADR-0188 (Q5 — «зафиксировать изоляцию `RuleEngineBase`») и
  ADR-0203 (собственный `RuleEngineBase` — by-design)

## Контекст

`alembic check` на схеме, собранной миграциями, предлагал 23 операции «удалить»:

* 5 таблиц созданы миграциями и не имели описания в целевых метаданных —
  `rule_engine_rulesets`, `dlq_inbox`, `workflow_state`, `audit_log_immutable`,
  `streaming_watermarks`;
* 18 индексов, созданных отдельными миграциями, не были объявлены в моделях
  (`outbox_messages`, `dsl_snapshots`, и индексы тех же пяти таблиц).

Автогенерация по таким метаданным удалила бы рабочие объекты. Проверка схемы
была односторонней (модель → база) и замечала только отсутствие таблиц и колонок.

Три находки, вскрытые при наполнении:

* `RuleEngineRulesetORM` жил в отдельном `DeclarativeBase` «чтобы не подключать
  SQLAlchemy-Continuum», поэтому выпадал из общих метаданных. Continuum
  версионирует только модели с `__versioned__`; отдельный базовый класс для этого
  не нужен.
* Комментарий таблицы `workflow_state` содержал координаты работ вместо описания
  назначения.
* `workflow_state` — не таблица без ORM: модель `WorkflowState` объявлена в
  `infrastructure/workflow/saga_state.py`. Таблицы моделей ядра попадали в
  метаданные только если их модули уже загрузил другой импорт, и от
  `load_target_metadata()` это не зависело. Первая правка описала `workflow_state`
  вторым `Table` на том же `MetaData` — импорт модели стал падать
  («Table 'workflow_state' is already defined»), это поймала полная серия тестов.

Там же (решение владельца по избыточной уникальности): модель `OrderFile`
объявляла уникальность `(order_id, file_id)` поверх первичного ключа на тех же
колонках, и выравнивающая миграция `9a761d1f1695` добавила её отдельным
`ALTER TABLE` — со вторым уникальным индексом.

Таблицы без ORM имеют колонку `tenant_id`, а tenant-guard собирает tenant-таблицы
динамически — по этой колонке в метаданных. С объявлением таблиц в метаданных
`audit_log_immutable` и `dlq_inbox` попали под raw-SQL guard, который стал
отклонять запись DLQ, append и verify аудита: они идут raw SQL через ORM-сессию из
служебных потоков без tenant-контекста. Миграция RLS `e2f3a4b5c6d7` выводит обе
таблицы из своего охвата по той же причине.

## Решение

1. **Таблицы без ORM описаны в метаданных.** `core/domain/models/raw_sql_tables.py`
   объявляет `audit_log_immutable`, `dlq_inbox`, `streaming_watermarks` со всеми
   колонками, ограничениями и индексами. Владельцы продолжают работать с ними
   SQL-запросами; определения используются миграциями и `create_all` в dev_light.
2. **Модели ядра загружаются явно.** `_load_core_models()` в `target_metadata.py`
   импортирует пакет `core.domain.models` и модули из `_CORE_MODEL_MODULES`
   (сейчас — `infrastructure.workflow.saga_state`). `alembic check` сверяет базу
   с полной схемой независимо от порядка импортов.
3. **Недостающие индексы объявлены в моделях**: `rule_engine.py` (2),
   `outbox.py` (3, один частичный), `dsl_snapshot.py` (1).
4. **`RuleEngineRulesetORM` наследует общий `Base`**; `RuleEngineBase` удалён,
   `_known_metadatas()` в `core/tenancy/sqlalchemy_filter.py` работает с одним
   источником метаданных.
5. **`load_target_metadata()` возвращает один `MetaData`.** Alembic копирует из
   `target_metadata.naming_convention` соглашение об именах в таблицы миграций
   (`alembic/operations/schemaobj.py`); у списка метаданных такого атрибута нет,
   имена ограничений уходят от соглашения — миграции, ссылающиеся на имена по
   соглашению, падают на чистой базе.
6. **Миграция `c4f8a2d6b9e1`** снимает `uq_order_file` (`DROP CONSTRAINT IF
   EXISTS`: ограничение добавлялось условно) и задаёт комментарий `workflow_state`;
   модель `WorkflowState` несёт тот же комментарий. Модель `OrderFile` объявление
   уникальности больше не содержит.
7. **`alembic check` — блокирующий тест**
   `test_schema_matches_target_metadata_without_drift` в
   `tests/integration/test_schema_matches_models_pg.py`: после `upgrade head` на
   PostgreSQL в контейнере команда не должна находить операций. Тест попадает в CI
   job `integration-services` по маркеру `postgres`; для лока миграций ему нужен
   сервис Redis, он в job уже поднят.
8. **Платформенные журналы — вне tenant-guard.** `NON_ISOLATED_TABLES` в
   `core/tenancy/tenant_tables.py` (`audit_log_immutable`, `dlq_inbox`) выводит
   таблицы из `tenant_aware_tables()`. Состав сверяется с исключениями миграции
   RLS `e2f3a4b5c6d7`; тест `test_platform_journals_stay_outside_guard` падает,
   если исключение снять.

## Последствия

* В dev_light через `create_all` теперь создаются таблицы аудита, DLQ и водяных
  знаков — раньше их в SQLite не было. Запись аудита по-прежнему требует
  PostgreSQL (`pg_advisory_xact_lock`, `JSONB`).
* Удалены: класс `RuleEngineBase`, ограничение `uq_order_file` и его второй
  уникальный индекс. Первичный ключ `pk_orderfiles` остаётся, поэтому откат
  миграции не упирается в накопившиеся дубликаты.
* `load_target_metadata()` импортирует пакет `infrastructure.workflow` вместе с
  его зависимостями (хранилище событий, менеджер сессий, настройки приложения).
  Для `alembic` они и так загружаются.
* Проверка остаётся в границах `alembic check`: наличие таблиц, колонок и
  индексов. Типы колонок сверяются, значения по умолчанию — нет
  (`compare_server_default` выключен).

## Проверка

* Свежая PostgreSQL (контейнер): `alembic upgrade head` → `alembic check` —
  «No new upgrade operations detected»; на коде до правки — 23 операции.
* `alembic check` чист и после замены описания `workflow_state` его ORM-моделью:
  индексы, ограничения и типы модели совпадают с миграциями.
* Откат миграции `c4f8a2d6b9e1` возвращает ограничение, его индекс и прежний
  комментарий; повторное применение и `check` — чисто.
* Уникальность `orderfiles` на образе `postgres:16-alpine` (16.15): DDL корневой
  миграции (`PRIMARY KEY (order_id, file_id)` и `CONSTRAINT uq_order_file UNIQUE
  (order_id, file_id)` в одном `CREATE TABLE`) оставляет одну запись ограничения
  — `pk_orderfiles`; отдельный `ALTER TABLE … ADD CONSTRAINT … UNIQUE` создаёт
  вторую запись с собственным индексом. После `c4f8a2d6b9e1` в таблице один
  индекс `pk_orderfiles`.
* Tenant-guard: `guard_raw_sql` для `INSERT INTO dlq_inbox`, `INSERT INTO
  audit_log_immutable` и чтения аудита снова проходит с tenant-контекстом и без
  него, как до этого ADR; `InboxDLQWriter` через настоящую сессию с включённым
  guard'ом доходит до выполнения SQL.
* `create_all` на SQLite по целевым метаданным создаёт 27 таблиц: 17 ядра
  (включая три без ORM, `rule_engine_rulesets`, `workflow_state`) и 10
  расширений с таблицами версий.
* `tests/integration/test_schema_matches_models_pg.py` — 2 passed (сервис Redis).
* Полная серия по группам CI (`tools/run_coverage_grouped.sh`): 54 группы,
  26 336 passed, 219 skipped, невыполненных групп нет. Две группы упали по 8
  тестам, каждый запускает subprocess через `.venv/bin/python`; в каталоге
  прогона (worktree) `.venv` нет, к изменениям ветки это отношения не имеет.
  Первая серия — до замены описания `workflow_state` моделью — падала ещё в
  двух группах (`Table 'workflow_state' is already defined`).
* Юнит-тесты: `test_target_metadata.py` (4), `test_models_package.py` (11),
  `test_rls_all_tenant_tables.py` (17), `test_tenant_guard_adr0417.py` (21),
  `test_rule_engine_repository.py` (6), `test_tenant_guard_adr0393.py` (20).

## Не покрыто

* Значения по умолчанию колонок: у моделей они перечислены не везде, сверка
  включена не была — включение покажет объём отдельно.
* Имена CHECK-ограничений в базе несут лишний бэктик из соглашения об именах
  (`ck_<таблица>_`ck_<имя>`); `alembic check` на это расхождение не указывает.
  Исправление — отдельная миграция переименования.
* Модель `WorkflowState` осталась в `infrastructure/workflow/saga_state.py`.
  Перенос в `core/domain/models` (по ADR-0188) снимет и `_CORE_MODEL_MODULES`, и
  импорт пакета `infrastructure.workflow` миграциями.
* `scheduler_run_history` и её таблица версий: входят в tenant-guard (модель с
  `tenant_id`) и выведены из RLS. Расхождение существовало до этого ADR.
* `audit_log_immutable` и `dlq_inbox` без tenant-скоупа — в приложении и в БД;
  доступ к ним ограничен ролями. Включение изоляции — после появления
  tenant-скоупа в writer'ах (так записано в follow-up миграции RLS).
