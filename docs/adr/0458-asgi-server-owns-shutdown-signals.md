# ADR-0458 — Сигналы остановки принадлежат ASGI-серверу: хук приложения удалён

* Статус: Accepted (2026-12-21)
* Затрагивает: `src/backend/plugins/composition/lifecycle/lifespan.py`,
  `src/backend/plugins/composition/lifecycle/__init__.py`,
  `src/backend/plugins/composition/lifecycle/signals.py` (удалён),
  `tests/unit/plugins/composition/lifecycle/test_lifespan_split.py`,
  `tests/unit/conftest.py`, `tools/checks/custom_code_allowlist.txt`
* Отменяет практику ADR-0197 (раздел «signals.py»: graceful-обработчики SIGTERM/SIGINT в lifespan)

## Контекст

В startup фазе lifespan вызывался `install_signal_handlers()`: на SIGTERM и
SIGINT он писал в лог строку и выставлял `asyncio.Event`, который никто не
читал. Обработчик ставился через `loop.add_signal_handler`, а этот метод не
добавляет обработчик к существующему — он его заменяет. К моменту запуска
lifespan сервер уже поставил свой обработчик в тот же event loop: uvicorn —
`Server.capture_signals`, воркер granian — `granian._signals.set_loop_signals`.
После подмены сервер о сигнале не узнавал: uvicorn не выставлял
`should_exit`, воркер granian не выставлял своё событие остановки.

Замер на профиле `dev_light` (сигнал — головному процессу, ожидание 30 с):

| Конфигурация | С хуком | Без хука |
|---|---|---|
| uvicorn, reload | не вышел | 1,0 с |
| uvicorn, без reload | не вышел | 0,2 с |
| granian, 1 воркер | не вышел | — |
| granian, 4 воркера | не вышел | 2,9 с |

Под granian воркеры после SIGTERM продолжали обслуживать запросы, lifespan
shutdown не запускался, мастер ждал `workers_kill_timeout` (30 с по
`app.graceful_shutdown_timeout`) и затем убивал воркеры. В поде это то же
время, что `terminationGracePeriodSeconds` по умолчанию: завершение
происходит по SIGKILL — без drain, без остановки диспетчеров, без закрытия
синков логов. В dev то же самое проявлялось процессами, которые не
завершаются по `timeout` и `docker stop`.

Без хука все четыре конфигурации выходят за секунды, в логе каждого воркера —
полная цепочка остановки («Завершение работы приложения…», `graceful_drain`,
«Приложение остановлено»).

## Решение

1. Обработчики сигналов ставит владелец event loop. Для приложения это
   ASGI-сервер; lifespan обработчики больше не ставит.
2. `signals.py` удалён вместе с вызовом из `lifespan.py`, ре-экспортом из
   `lifecycle/__init__.py`, записью в `_POLLUTED_MODULE_KEYS` и строкой
   vulture-allowlist.
3. Воркер workflow (`src/backend/infrastructure/workflow/worker.py`) сохраняет
   свои обработчики: он создаёт собственный event loop и владеет им.
4. Тест `test_only_event_loop_owners_install_signal_handlers` запрещает
   `add_signal_handler` и `signal.signal` вне списка владельцев
   (`_SIGNAL_OWNERS`): новый владелец добавляется в список осознанно.

## Последствия

* Плюс: SIGTERM завершает процесс штатно у обоих серверов; drain и lifespan
  shutdown выполняются; под не тратит весь бюджет на ожидание.
* Минус: строки «Received SIGTERM — graceful shutdown triggered» больше нет
  в логе. Остановку обозначают сервер («Shutting down», «Shutting down
  granian») и `run_shutdown`.
* Хук и раньше не действовал под pytest (`PYTEST_CURRENT_TEST`), тесты
  поведения не меняют.

## Проверка

* `tests/unit/plugins/composition/lifecycle/test_lifespan_split.py` — на
  коде с хуком guard-тест называет `signals.py:55` и `signals.py:60`, после
  удаления проходит.
* Ручной замер из таблицы: `python -m src.backend.main` с переменными
  окружения профиля, SIGTERM головному процессу, замер до выхода.

## Не покрыто

Замер выполнен на `dev_light` без внешних сервисов; в кластере с боевой
нагрузкой время drain не измерялось.
