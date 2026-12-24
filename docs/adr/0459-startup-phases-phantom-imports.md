# ADR-0459 — Фазы старта без фантомных импортов; проверка HMAC-цепочки аудита подключена к старту

* Статус: Accepted (2026-12-24)
* Затрагивает: `src/backend/plugins/composition/lifecycle/startup_phases/__init__.py`,
  `src/backend/plugins/composition/lifecycle/startup_phases/observability.py`,
  `src/backend/plugins/composition/lifecycle/startup_phases/services.py`,
  `src/backend/infrastructure/observability/audit_verify_lifecycle.py` (docstring),
  `tools/checks/pre_prod_check.py`, `.github/workflows/pre-prod-nightly.yml`,
  `tests/unit/plugins/composition/lifecycle/test_startup_phases.py`,
  `tests/unit/tools/test_pre_prod_coverage_gate.py`

## Контекст

Три фазы старта импортировали модули, которых нет в репозитории:

| Фаза | Импорт | Что есть на самом деле |
|---|---|---|
| `observability.phase_logsink_router` | `infrastructure.observability.logsink` | маршрутизацию логов настраивает `infrastructure/logging/factory.py` (`configure_router`) |
| `observability.phase_sentry_init` | `infrastructure.observability.sentry` | `infrastructure.observability.sentry_init` |
| `observability.phase_audit_hmac_verify` | `services.audit.chain_verifier` | `infrastructure.observability.audit_verify_lifecycle` |

Импорты были помечены `# type: ignore[import-not-found, …]`, поэтому mypy на них
не указывал, а `except Exception` превращал `ModuleNotFoundError` в предупреждение
на каждом старте. В результате заявленная функция не работала:

* при `SENTRY_ENABLED=true` Sentry не инициализировался;
* периодическая проверка HMAC-цепочки аудита не запускалась. Фаза читала флаг
  `audit_hmac_periodic_verify`, который нигде не определён, а реальный запуск —
  `try_start_default` — не вызывался ни из одного места кода приложения. При
  включённом `feature_flags.audit_hmac_verify_enabled` защита от подмены записей
  аудита оставалась выключенной.

Там же: `tools/checks/pre_prod_check.py` объявлял аргумент `--skip-optional`, но
не читал его; workflow `pre-prod-nightly` передавал этот аргумент шагу запуска.

## Решение

1. `phase_logsink_router` удалена. Отдельная фаза не нужна: маршрутизацию логов
   настраивает конфигурация логирования при создании приложения.
2. `phase_sentry_init` импортирует `init_sentry` из `sentry_init`.
3. Периодическая проверка HMAC-цепочки — `services.phase_audit_hmac_verify`,
   последняя в `STARTUP_PHASES`. Фаза передаёт фабрику сессий основной БД
   (`get_main_session_manager_provider().create_session`) в `try_start_default`.
   Последней — потому что цикл выполняет первую проверку сразу и нуждается в
   готовом пуле соединений. Семантика best-effort сохранена: выключенный флаг и
   любая ошибка не останавливают старт.
4. Аргумент `--skip-optional` удалён из скрипта и из workflow.
5. Регрессионные тесты:
   * `test_phase_imports_resolve` — статические импорты модулей фаз должны
     указывать на существующие модули;
   * `test_audit_hmac_verify_runs_last`, `test_audit_hmac_verify_passes_session_factory`,
     `test_audit_hmac_verify_survives_broken_session_manager`;
   * `test_cli_flags_are_declared_and_used` — каждый объявленный флаг скрипта
     читается, флаги в workflow входят в число объявленных.

## Последствия

* `STARTUP_PHASES` — 20 фаз: 4 observability, 3 infrastructure, 1 extensions,
  12 services.
* Sentry инициализируется при `SENTRY_ENABLED=true`.
* При `FEATURE_AUDIT_HMAC_VERIFY_ENABLED=true` периодическая проверка цепочки
  теперь действительно запускается: первая проверка — сразу после старта, далее
  раз в 24 часа. Результат и ошибки цикла пишутся в лог.
* Известное ограничение: `ImmutableAuditStore.verify()` читает весь диапазон
  одним запросом и держит строки в памяти — расход растёт с размером
  `audit_log_immutable`. Затем считает HMAC по всем строкам без выхода в
  event loop: пока идёт проверка, приложение не обрабатывает запросы.
  Предел снимается окнами по `seq` (параметры `from_seq` и `to_seq` уже есть
  в сигнатуре) с передачей управления между окнами; до включения флага на
  большой таблице проверку нужно перевести на окна.

## Проверка

* На коде до правки `test_phase_imports_resolve` падает на трёх модулях
  (`observability.logsink`, `observability.sentry`,
  `services.audit.chain_verifier`), `test_cli_flags_are_declared_and_used` —
  с `['--skip-optional']`. После правки проходят.
* `tests/unit/plugins/composition/lifecycle/` (7 файлов),
  `tests/smoke/test_sentry_init.py`,
  `tests/unit/infrastructure/observability/test_audit_verify_lifecycle*.py`,
  `tests/unit/tools/`, `tests/unit/deploy/test_release_workflow_evidence.py`,
  `tests/unit/test_history_marker_ratchet.py` — зелёные.
* ruff, mypy (5 изменённых модулей), `tools/check_docstrings.py` по затронутым
  каталогам, `tools/checks/pre_prod_check.py --dry-run` — exit 0.

## Не покрыто

Реальный запуск цикла на PostgreSQL с включённым флагом не выполнялся: фаза
проверена с подменой `try_start_default`, сам цикл — юнит-тестами
`test_audit_verify_lifecycle*.py` на подменённом хранилище.
