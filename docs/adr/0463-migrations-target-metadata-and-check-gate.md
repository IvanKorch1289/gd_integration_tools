# ADR-0463 — Целевые метаданные миграций полны: `alembic check` стал блокирующим гейтом

* Статус: Accepted (2026-12-24)
* Затрагивает: `src/backend/core/domain/models/raw_sql_tables.py` (новый),
  `src/backend/core/domain/models/{__init__,rule_engine,outbox,dsl_snapshot}.py`,
  `src/backend/core/tenancy/sqlalchemy_filter.py`,
  `src/backend/infrastructure/database/migrations/target_metadata.py`,
  `extensions/core_entities/files/domain/models.py`,
  миграция `c4f8a2d6b9e1`,
  `tests/integration/{conftest,test_schema_matches_models_pg}.py`
* Дополняет: ADR-0188 (модели ядра в `core/domain/models`)

## Контекст

`alembic check` на схеме, собранной миграциями, предлагал 23 операции «удалить»:

* 5 таблиц созданы миграциями и не имели описания в целевых метаданных —
  `rule_engine_rulesets`, `dlq_inbox`, `workflow_state`, `audit_log_immutable`,
  `streaming_watermarks`;
* 18 индексов, созданных отдельными миграциями, не были объявлены в моделях
  (`outbox_messages`, `dsl_snapshots`, и индексы тех же пяти таблиц).

Автогенерация по таким метаданным удалила бы рабочие объекты. Проверка схемы
была односторонней (модель → база) и замечала только отсутствие таблиц и колонок.

Две находки, вскрытые при наполнении:

* `RuleEngineRulesetORM` жил в отдельном `DeclarativeBase` «чтобы не подключать
  SQLAlchemy-Continuum», поэтому выпадал из общих метаданных. Continuum
  версионирует только модели с `__versioned__`; отдельный базовый класс для этого
  не нужен.
* Комментарий таблицы `workflow_state` содержал координаты работ вместо описания
  назначения.

Там же (решение владельца по избыточной уникальности): модель `OrderFile`
объявляла уникальность `(order_id, file_id)` поверх первичного ключа на тех же
колонках. PostgreSQL не сохраняет такую уникальность в `CREATE TABLE`, поэтому
выравнивающая миграция добавила её отдельным ограничением — со вторым уникальным
индексом.

## Решение

1. **Таблицы без ORM описаны в метаданных.** `core/domain/models/raw_sql_tables.py`
   объявляет `audit_log_immutable`, `dlq_inbox`, `workflow_state`,
   `streaming_watermarks` со всеми колонками, ограничениями и индексами.
   Владельцы продолжают работать с ними SQL-запросами; определения используются
   миграциями и `create_all` в dev_light.
2. **Недостающие индексы объявлены в моделях**: `rule_engine.py` (2),
   `outbox.py` (3, один частичный), `dsl_snapshot.py` (1).
3. **`RuleEngineRulesetORM` наследует общий `Base`**; `RuleEngineBase` удалён,
   `_known_metadatas()` в `core/tenancy/sqlalchemy_filter.py` работает с одним
   источником метаданных.
4. **`load_target_metadata()` возвращает один `MetaData`.** Alembic копирует из
   `target_metadata.naming_convention` соглашение об именах в таблицы миграций
   (`alembic/operations/schemaobj.py`); у списка метаданных такого атрибута нет,
   имена ограничений уходят от соглашения — миграции, ссылающиеся на имена по
   соглашению, падают на чистой базе.
5. **Миграция `c4f8a2d6b9e1`** снимает `uq_order_file` (`DROP CONSTRAINT IF
   EXISTS`: ограничение добавлялось условно) и задаёт комментарий `workflow_state`.
   Модель `OrderFile` объявление уникальности больше не содержит.
6. **`alembic check` — блокирующий тест**
   `test_schema_matches_target_metadata_without_drift` в
   `tests/integration/test_schema_matches_models_pg.py`: после `upgrade head` на
   PostgreSQL в контейнере команда не должна находить операций. Тест попадает в CI
   job `integration-services` по маркеру `postgres`; для лока миграций ему нужен
   сервис Redis, он в job уже поднят.

## Последствия

* В dev_light через `create_all` теперь создаются таблицы аудита, DLQ, saga и
  водяных знаков — раньше их в SQLite не было.
* Удалены: класс `RuleEngineBase`, ограничение `uq_order_file` и его второй
  уникальный индекс.
* Проверка остаётся в границах `alembic check`: наличие таблиц, колонок и
  индексов. Типы колонок сверяются, значения по умолчанию — нет
  (`compare_server_default` выключен).

## Проверка

* Свежая PostgreSQL (контейнер): `alembic upgrade head` → `alembic check` —
  «No new upgrade operations detected»; на коде до правки — 23 операции.
* Откат миграции `c4f8a2d6b9e1` возвращает ограничение, его индекс и прежний
  комментарий; повторное применение и `check` — чисто.
* `create_all` на SQLite создаёт 17 таблиц ядра, включая четыре новые.
* `tests/integration/test_schema_matches_models_pg.py`,
  `tests/integration/test_alembic_pg_upgrade.py` — 3 passed (сервис Redis).
* Юнит-тесты: `test_target_metadata.py` (3), `test_models_package.py` (11),
  `test_rls_all_tenant_tables.py` (17), `test_rule_engine_repository.py` (6),
  `test_tenant_guard_adr0393.py` (20), `test_tenant_guard_adr0417.py` (20).

## Не покрыто

* Значения по умолчанию колонок: у моделей они перечислены не везде, сверка
  включена не была — включение покажет объём отдельно.
* Имена CHECK-ограничений в базе несут лишний бэктик из соглашения об именах
  (`ck_<таблица>_`ck_<имя>`); `alembic check` на это расхождение не указывает.
  Исправление — отдельная миграция переименования.
