# Читаемость кода: координаты процесса, docstring, дубликаты, найденные дефекты

Дата: 2026-12-07 (вторая волна — 2026-12-08). Ветка `refactor/readability-wave-1`
от `master` (`1f88ecb75`), влита до `887d407ed`; ветка `refactor/readability-wave-2`
от `cbd13954a` — правки по итогам независимого ревью. Точные SHA —
`git log -1 master`. Журнал — раздел «Читаемость кода…» в
`docs/audit/2026-11-23-release-rc-hardening.md`.

## 0. Резюме

| # | Главный факт | Доказательство |
|---|---|---|
| 1 | Утверждение «комментарии, завязанные на спринты, излишни» подтверждено: на `master` было 10 830 координат процесса в комментариях и docstring (3 910 файлов) — сейчас 0 по базовым правилам и 0 по строгим (вне `tests/`), рэтчет не даёт вернуться | раздел 1; `pytest tests/unit/test_history_marker_ratchet.py -q` (30 тестов) |
| 2 | Попутно найдено и исправлено 7 дефектов, не связанных с текстами: бесконечная доставка outbox-событий, никогда не применявшиеся миграции аудита, два нерабочих шага DSL, игнорируемый таймаут, красный pre-push-гейт deadline, три разных класса вместо одного, `ai_gateway_enforce` без оговорки о legacy-пути | раздел 3; каждый исправлен коммитом с тестом «красный → зелёный» |
| 3 | 197 модулей с docstring-заглушками после разбиения файлов описаны по коду; удалены 27 мёртвых копий прежнего docstring пакета; 16 осечек кодемода вида «param: — описание» вычищены | раздел 2 |
| 4 | Сложность: из 12 558 функций 43 имеют CC ≥ 20. Переработаны две самые громоздкие (`_convert`: CC 36 → 2; `core.api.__getattr__`: CC 41 → 4); список остальных — раздел 4 | раздел 4 |
| 5 | Дубликаты: 44 кластера точных копий ≥ 20 строк в рукописном коде (≈1 500 лишних строк). Устранены 3 (загрузчик плагинов, регистрация outbox, health-проверка sink); остальные — раздел 5 | раздел 5 |
| 6 | Скан «параметр принят и игнорируется»: 168 функций, где игнорируется параметр, кроме `context`; большинство — легитимные сигнатуры, 10 требуют решения владельца | раздел 6, O18 |
| 7 | Производительность: 27 статических находок без измерений; утверждение о cross-tenant кэше опровергнуто | раздел 9 |
| 8 | Независимое ревью первой волны: 4 MAJOR и 3 MINOR оказались артефактами системного Python 3.12 (проект требует 3.14); подтверждённые находки исправлены второй волной; рэтчет расширен найденными форматами координат | раздел 10 |

## 1. Проверка утверждения о спринт-комментариях

**Утверждение:** проект не в проде, поэтому комментарии, завязанные на спринты,
излишни.

**Метод.** Счётчик координат процесса в комментариях и docstring (tokenize + AST):
«Sprint N», «S.. W..», «cycle N», «Wave N», теги `[wave:…]`, «спринт/волна/цикл N»,
ссылки на файл плана и версии roadmap, «Task/Item N», «P0-5», «M1-#9», `K-OPS`.
Строковые литералы не считались. Срезы — `master` (`1f88ecb75`) и вершина ветки.

| Срез | Координат | Файлов |
|---|---:|---:|
| `master` до | 10 830 | 3 910 |
| после первой волны (по правилам на тот момент) | 0 | 0 |
| после расширения правил (ревью M8) — внейсенное число по строгим правилам вне `tests/` | 0 | 0 |

На `master`: `src/backend` 6 576, `tests` 3 379, `tools` 396, `src/frontend` 253,
`extensions` 203, остальное — `testkit`, `routes`, `deploy`.

**Вердикт:** подтверждено. Комментарий вида «added in Sprint 171 (M5)» не говорит,
как код работает сейчас, и через месяц требует сверяться с планом, которого в
репозитории нет. Что оставлено: идентификаторы документов и находок (`ADR-*`,
`D-AUDIT-*`, `TD-*`, `R-V*`, `F-*`, `B-*`, `G-*`), даты и хеши коммитов — они
проверяемы.

**Расширение правил (вторая волна).** Независимое ревью (M8) показало, что
исходные правила пропускали форматы: `Wave R2`/`Wave K5`/`Wave OP-3` (буква +
цифры), `pre-Wave 9`, дефисные идентификаторы находок (`S-30`, `S-L7-5`, `W-3`,
`M-1`, `Q18`), `ITER N`, «раунд N», «спринт №N», а также docstrings-атрибуты
(PEP 224) и не проверяли файлы с синтаксической ошибкой. Инвентаризация
расширенным сканером нашла ~150 остатков вне `tests/` (~113 в комментариях и
docstring, ~35 в строковых литералах — генераторы кода, визарды, заголовки
UI-страниц, логи). Всё вычищено (коммит `53a139386`); правила расширены
(`c3da6e821`): строгие действуют вне `tests/` — координаты в тестах часто
самоссылочные якоря регрессий, их чистка — отдельная волна (O21). Ближайший
пример слепого пятна: attribute-docstring `K-OPS-3: WARN…` в
`tools/checks/pre_prod_check.py` висела вне зоны старого сканера.

**Ограничение проверки.** Утверждение касается пользы комментариев для читателя;
она не измерялась — замерена только численность и устранена возможность отката.
Удаление выполнено посимвольно контролируемо: структура AST каждого коммита
сравнивалась с предыдущим (строковые литералы заменялись заполнителем, docstring
исключался); структурно менялись только запланированные рефакторинги.

## 2. Что сделано по читаемости

| Группа | Коммиты | Содержание |
|---|---|---|
| Координаты в комментариях и docstring | `7254ccc2d` … `1a5701a29`, `bcf0ae990`, `3135db4f7`, `53a139386` | codemod по слоям, затем три прохода по остаткам (последний — по расширенным правилам) |
| Координаты в пользовательских строках | `ddc096105`, `53a139386` | описания feature-флагов и capability, сообщения логов/исключений/deprecation, OpenAPI/CLI help, подписи Streamlit, генераторы кода и визарды |
| Тесты, привязанные к координатам | `7898accc1`, `58f5d27e4`, `c3da6e821` | проверки «в docstring есть номер спринта» заменены на проверки публичных имён; Wave-метки в docstring-заголовках тестов убраны |
| Пустые `if TYPE_CHECKING: pass` | `8b14418fa` | 110 файлов, +91/−532 |
| Docstring после `from __future__` | `6a4b80144` | module docstring снова первый оператор — иначе это не docstring |
| Docstring-заглушки разбиения | `0d2587d49` | 197 модулей: «X.py part of Y decomp: N methods → M files, LOC» → ответственность и публичные имена по коду |
| Docstrings-заглушки, найденные только под Python 3.14 | `ddc640574` | module docstrings `ValidationMixin` и `ApplyMixin`; заодно сняты ложные пометки «extraction» и «263 LOC» |
| Мёртвые bare-строки | `0d2587d49` | 27 копий прежнего docstring пакета после импортов (5 пакетов) |
| Осечки кодемода | `ddc640574` | 16 docstring-обрывков «param: — описание» (после среза осталось колонка-тире без слова); оборванная строка «History: pattern) …» в `core/api/__init__.py` |
| Потерянные при замене ссылки | `1952703b8` | восстановлены ссылки на ADR и пометка intentional-освобождения фронтенд-файла (на ней построен тест) |
| Битые пути | `bdfe901e2` | 32 ссылки в 24 файлах вели на несуществующие файлы |
| Экспорт `head_health` | `ddc640574` | функция используется и `WebhookSink`, но не была в `__all__` |
| Правило | `0450fb46e`, `c3da6e821` | D281 в `CLAUDE.md` и `AGENTS.md`: комментарий и docstring описывают текущее поведение; границы действия уточнены |
| Рэтчет | `0450fb46e`, `c3da6e821` | база 0; строгие правила вне `tests/`; все строковые-выражения (включая docstrings-атрибуты); SyntaxError/TokenError — провал; 30 параметризованных случаев |

Тексты 197 docstrings сверены с исходником автоматически (AST без docstring не
менялся; имена из docstring есть в модуле или его пакете) и выборочно вручную.
Найденные при этом расхождения кода и docstring исправлены: описание флага
`ai_gateway_enforce` обещало soft-mode, а по коду при `False` бросается
`AIGatewayEnforcementRequiredError` (`c68edb4b3`; уточнено в `5eaeb62a5` — у
DSL-шага `.llm_call` есть legacy-путь напрямую в AI-агент); `get_redis_client` и
`get_s3_client` назывались singleton, а создают экземпляр на вызов;
`AuthorizationGateway.check` описывал делегирование в Casbin/OPA, которого нет
(`0a5906344` — decider'ы регистрируются composition-root'ом для `authorize()`,
но sync-`check()` их не видит).

## 3. Найденные дефекты

Каждый пункт — отдельный коммит; тест падает на коде до коммита.

| Коммит | Дефект | Как проявлялся | Доказательство |
|---|---|---|---|
| `1ae8d07f2` | На startup вызывалась старая копия регистрации outbox-диспетчера. Исправление ack (`84bc7cfe1`) внесено только в `outbox_setup.py`; тест того исправления грузил файл напрямую, поэтому был зелёным | При `outbox_settings.enabled=True`: событие с реальным `correlation_id` не подтверждалось, lease истекал — событие доставлялось бесконечно; DLQ писался в `outbox_messages` вместо `dlq_inbox` | `test_ack_marks_row_sent_when_message_has_real_correlation_id`: на старом коде `mark_sent` — 0 вызовов |
| `9d658bce3` + `f2cb7b8b6` | Путь к миграциям аудита считался от неверного каталога после переноса; применялся только `CREATE TABLE` | `0010_workflow_audit.sql` не применялась никогда, молча; `0011` (колонки `actor`/`duration_ms`/`parent_workflow_id`, которые пишет sink) не применялась приложением вовсе — только `docker-entrypoint-initdb.d` при развёртывании с нуля; INSERT sink'а падал бы на неизвестных колонках | `test_init_applies_all_migrations_then_registers_sink`: на старом коде `apply_ddl_file` — 0 вызовов; применение всех миграций по порядку имён |
| `c9f7e1d1f` | `sink_email` передавал `kind="email"`, которого нет в `SinkKind`; `to_nats_js` — `kind`, отсутствующий в allowlist и в фабрике | Шаг `sink_email` всегда проваливался; `to_nats_js` падал при сборке маршрута | `test_sink_kinds_wiring.py`: 6 видов через реальную фабрику |
| `0e9142eff` | Параметр `timeout_seconds` макроса `safe_action` документирован и не использовался | Действие выполнялось без ограничения по времени | `test_safe_action_timeout.py`: «зависшее» действие ждали 5 с полностью |
| `dbd750657` | `FileWatchProcessor` и `ImageOcrProcessor` не учитывали бюджет deadline запроса | Блокирующий pre-push-гейт `check_deadline_propagation --strict` красный на `master` (legacy = 2, exit 1); шаг ждал полный таймаут при истёкшем бюджете | 4 теста в `test_wait_for_deadline_focused.py`; гейт: legacy 2 → 0, exit 0 |
| `be9e1cbd7` | После разбиения `LoadedPlugin` и `PluginInventoryConflictError` объявлены по три раза | `isinstance` по записи, импортированной из `loader.loading`, всегда `False`; `except` по чужой копии не ловил ошибку | `TestLoaderTypesSingleClass`: на старом коде 2 красных |
| `be0871ec4` | Admin-API плагинов ищет у `PluginLoader` несуществующий `get_instance` и всегда отдаёт демонстрационные данные | `/api/v1/plugins` показывает фиктивные `core_entities`/`credit_workflow` | Добавлен warning; подключение реестра — O15 |

Замечание по сообщениям коммитов (m12 ревью): в `9d658bce3` и `0d2587d49`
формулировки «миграция не применялась нигде» и «снимались docstring'ы» были
неточны (миграции применяет prod-compose при init; снимались не все docstring'ы).
История не переписывалась; верные формулировки — здесь и в журнале.

## 4. Сложность функций

`crapper --no-coverage` по `src/backend`: 12 558 функций.

| CC | ≥ 10 | ≥ 15 | ≥ 20 | ≥ 25 | ≥ 30 | ≥ 40 |
|---|---:|---:|---:|---:|---:|---:|
| функций | 492 | 132 | 43 | 18 | 8 | 1 |

Переработано:

| Функция | Было | Стало | Коммит |
|---|---|---|---|
| `FormatConvertProcessor._convert` | CC 36, 74 строки — цепочка `if` по парам форматов | CC 2, 5 строк — диспетчер по реестру направлений | `83491e090` |
| `core.api.__getattr__` | CC 41, 218 строк — 41 ветка `if name ==` | CC 4, 16 строк — таблица ленивых импортов | `cc463a6d3` |

Остальное топ-10 (кандидаты, не трогались — каждый требует отдельного плана и
тестов поведения):

| CC | Функция |
|---:|---|
| 46 | `_patch_rpc_methods` — `entrypoints/grpc/grpc_server` |
| 37 | `PollCDCBackend.subscribe` |
| 35 | `_register_pools_in_unified_manager` — `setup_infra/pools.py` |
| 32 | `SagaLRAProcessor.process`; `StructlogGraylogBackend.configure` |
| 31 | `DataQualityEngine._check_rule` |
| 30 | `init_application_logging`; `run_shutdown` |
| 29 | `LLMCallProcessor.process` |

Метрики гейта CRAP не снимались: покрытие для изменённых функций считалось
только в серии (раздел 11).

## 5. Дубликаты

`dryer --min-lines 8` по `src/backend`: 4 006 пар, из них 1 972 точных. Блоки
≥ 20 строк образуют 48 кластеров; 4 из них — сгенерированный protobuf и миграции
(не трогаются). Рукописных кластеров — 44, ≈1 540 лишних строк.

Устранено в этой ветке:

| Что | Коммит | Лишних строк |
|---|---|---:|
| `LoadedPlugin`, `PluginInventoryConflictError` ×3 → объявлены один раз, реэкспорт | `be9e1cbd7` | 66 |
| Регистрация outbox-диспетчера ×2 → одна функция, реэкспорт | `1ae8d07f2` | 123 |
| `health()` у `HttpSink`/`WebhookSink` → `head_health()` | `96e0cbeab` | 27 |

Крупнейшие оставшиеся кластеры (полный список — приложение A):

| Лишних строк ~ | Блок | Файлы |
|---:|---:|---|
| 108 | 55 | `entrypoints/mcp/namespaces/{analytics,credit,system}_mcp.py` |
| 83 + 66 + 53 + 42 + 23 | 23–53 | `dsl/commands/setup/registers_{integrations,workflow,domains}.py` |
| 73 | 37 | `services/ai/rag/multimodal/_legacy.py` (внутри файла) |
| 68 | 33 | `dsl/builders/{data_store,template_engine}.py`, `builders/transport/persistence.py` |
| 66 | 26 | `dsl/builders/ai_rpa/banking_scripts.py` (×4 внутри файла) |
| 47 | 25 | `dsl/workflow/builder/gateway_mixin.py` (×3) |
| 44 | 46 | `dsl/builders/sources_mixin/{messaging,streaming}_sources_mixin.py` |

Почему не устранены: прямых тестов на большинство кластеров нет (для
`pii_mask`/`pii_unmask`, `send_file`, `messaging_sources_mixin`, `banking_scripts`
— 0 тестовых файлов), а дедупликация без тестов поведения обменивает один риск
на другой. Порядок работы — O20.

## 6. «Параметр принят и игнорируется»

AST-скан публичных функций с телом, где параметр не встречается в теле (кроме
`context`/`exchange` процессоров и заглушек `...`): 506 функций; после исключения
`process(context)`, `health_check(mode)` и заглушек с `NotImplementedError` (22) — 168 кандидатов. Список из 168
просмотрен по именам и игнорируемым параметрам; тела прочитаны у 15 самых
подозрительных (не `context`, не колбэк).

- Исправлен как дефект: `safe_action(timeout_seconds)` — раздел 3.
- Легитимно (большинство): параметры сигнатур колбэков и hook'ов, `request` в
  CRUD-генераторе, optional-параметры fallback-реализаций, задокументированные
  ограничения.
- Требуют решения владельца (O18): API принимает параметр с обещанием в
  docstring и молча его не использует.

## 7. Шумы

| Шум | Состояние |
|---|---|
| Координаты процесса в комментариях, docstring, строках | устранены (вне `tests/`); рэтчет с двумя наборами правил |
| Обрывки фраз после срезов («param: — описание», «Instead .», висящие союзы) | устранены (`bcf0ae990`, `ddc096105`, `ddc640574`) |
| Мёртвые bare-строки — копии docstring пакета | устранены (27) |
| Проверки номеров спринтов в тестах | заменены на проверки имён |
| Docstring-заглушки «Выполнить операцию X.» | осталось 111 в 12 файлах — не информативны, но и не неверны |
| Имена с координатами (`test_s91_…`, `tests/unit/cycle_*`, `features/sprint*.py`) | остались — переименование есть удаление публичного имени, O21 |
| Ложное «флаг `nats_jetstream_dsl` (default-OFF)» в четырёх docstring | устранено: флага не существует (`c9f7e1d1f`) |
| Директивы `# noqa: violation-check — …` (ruff считает их неверными) | устранены, превращены в обычные комментарии (`1952703b8`) |
| Устаревшие `# type: ignore[assignment]` в `PluginLoader` (m1) | сняты, mypy по модулю чист (`cbd13954a`) |

## 8. Битые ссылки в комментариях и docstring

Ссылки вида `` ``src/…/file.py`` `` на несуществующие файлы: 118 (139 упоминаний)
→ 93 (109). Исправлено 32 — все вида «нет сегмента `backend/`» или «модуль стал
пакетом» (существование нового пути проверено). Остальные — заполнители примеров
(`routes/my_route/main.dsl.yaml`), упоминания «переехал из …» и ссылки на
ненаписанные документы (`docs/PROCESSORS.md`); по одному не исправлялись.

## 9. Производительность: статические находки

Два read-аудита (код не запускался, величины из кода и docstring самого проекта):
горячий путь запроса — 15 находок, старт и импорты — 11 + мелочи. Полные тексты с
файл:строка и вариантами правок — приложение Б. Ни одна не исправлена: сначала
нужны измерения (список в приложении Б, раздел D).

| ID | Что | Суть |
|---|---|---|
| PERF-01 | Argon2 на event loop | `APIKeyManager.validate_key` — sync verify ≈70 мс на loop; готовый `verify_async` не используется |
| PERF-02 | `get_redis_client()` на операцию | новый пул и TCP-соединение на вызов; per-instance breaker никогда не срабатывает (30 вызовов в `src`) — O16 |
| PERF-03 | Рост по сырым путям | breaker и Prometheus-gauge ключуются сырым `path`, без вытеснения |
| PERF-04 | `get_all` без пагинации | generated CRUD при `page=None` читает всю таблицу |
| PERF-05 | `DataMaskingMiddleware` | полный parse/serialize каждого JSON-ответа на loop, без лимита размера |
| PERF-06 | Brotli не применяется | gzip внутренний сжимает первым; браузеры всегда получают gzip |
| PERF-07 | `OtelMiddleware` | накапливает тело ответа списком, который нигде не читается (включая SSE) |
| PERF-08 | Тело запроса читается дважды | `request_body_cache` внутренний — audit-слои его не видят; до трёх correlation-id на запрос |
| PERF-09 | `jsonschema.validate` на сообщение | валидатор строится заново каждый раз |
| PERF-10 | Логи | sync-запись файла на loop + Task на каждое событие |
| PERF-11 | Аудит в ClickHouse | одна single-row INSERT на событие; `emit_batch` не используется |
| PERF-12 | `TimeoutMiddleware` режет SSE | каждый запрос под `wait_for(request_timeout)`, исключений нет |
| PERF-13 | Мелкие потери CPU | 17 `PurePosixPath` на запрос в `is_path_public`, ~12 inline-импортов в горячих middleware |
| PERF-14 | httpx-клиент на уведомление | TCP + TLS handshake на каждое сообщение |
| PERF-15 | `add_many` | N INSERT и N инвалидаций кэша вместо готового `bulk_create` |
| START-01 | `processors/__init__` | грузит 48 модулей (378 транзитивно) ради любого одного класса — ≈29% модулей import-фазы |
| START-02 | Langfuse | клиент создаётся на старте, хотя `langfuse.enabled: false` во всех профилях |
| START-03 | Ресурсы расширений | грузятся в `create_app()` при импорте `main`, синхронно (оценка в docstring фазы — «~3 с») |
| START-04 | polars | импорт на уровне модуля ради одного вызова в `services/core/tech.py` |
| START-05 | fastmcp | импорт на уровне модуля процессора `mcp_tool` |
| START-06 | `.env` | парсится заново на каждый `XSettings()` (65 инстансов на импорте) |
| START-07 | Фазы старта | строго последовательно, включая независимый I/O |
| START-08 | Слияние YAML-профилей | повторяется 2–3 раза на инстанс настроек |
| START-09 | `plugins/composition/__init__` | eagerly импортирует весь composition root — «lazy» импорты внутри пакета ничего не откладывают |
| START-10 | `phase_plugin_loader` | всегда падает в warning: фаза пустая (`app.state.plugin_loader` ещё не установлен) |
| START-11 | Consul-источник настроек | без кэша, в сеть на каждый `XSettings()` (сейчас opt-in) |

**Фактчек.** Утверждение аудита «ключ `response_cache` на `BaseService.get` не
содержит tenant — возможна отдача кэша другого tenant'а» — **опровергнуто**:
декоратор создан с `key_builder=response_cache_key`, ключ имеет вид
`cache:{tenant}:{owner}:{func}:{sha}`, без tenant — сегмент `_unscoped_`
(`infrastructure/decorators/caching/__init__.py`, ADR-0391; регрессия —
`tests/unit/infrastructure/decorators/caching/test_tenant_keys.py`). Аудит
смотрел на универсальный `build_cache_key`, который декоратор не использует.

**Подтверждено ранее и не менялось:** DLQ Replay UI работает только с собственным
`FakeOutbox()` и не показывает реальные записи `dlq_inbox` (текст страницы теперь
говорит это прямо — `ddc096105`).

## 10. Независимое ревью и вторая волна правок

Первую волну проверил read-only субагент. Итог триажа:

| Находка | Вердикт | Что сделано |
|---|---|---|
| M1–M4, M7, m4, m6-часть: «202 файла с SyntaxError», «дерево не импортируется», «README не генерируется» | **ложные**: ревьюер работал под системным Python 3.12.3, проект требует `>=3.14,<3.15` (PEP 758 `except A, B:`); под `.venv` 3.14 все файлы парсятся, `conftest` импортируется, метрики генерируются | — |
| M5: описание `ai_gateway_enforce` умалчивало legacy-путь `.llm_call` | подтверждено | `5eaeb62a5`: описание говорит про legacy-путь без policy/sanitize/cost |
| M6: «фабрики casbin/opa нигде не регистрируются» — неверно | подтверждено (регистрируются в `plugins/composition/di.py` для `authorize()`); верно только про sync `check()` | `0a5906344`: docstring приведён к коду; вопрос мёртвых веток — O17 |
| M8: пропуски рэтчета (Wave R2/K5/OP, pre-Wave, S-30, S-L7-5, №N, ITER N, attribute-docstrings, SyntaxError-файлы) | подтверждено и расширено (инвентаризация ~150 остатков) | `53a139386` (чистка), `c3da6e821` (правила); D281 дополнен границами |
| m1: устаревшие `# type: ignore[assignment]` в `loader/__init__.py` | подтверждено | `cbd13954a`: сняты, mypy чист |
| m2: применялась только `0010`, а sink пишет колонки из `0011` | подтверждено | `f2cb7b8b6`: применяются все миграции каталога по порядку имён |
| m3: `to_spec` эмитит `sink_publish`, а `RouteBuilder.sink_publish` нет | подтверждено (pre-existing) | O26 |
| m5: `head_health` не экспортирован | подтверждено | `ddc640574` |
| m7: «пустой `__slots__ = ()`» противоречил EIP-базе | подтверждено | `247654ac1`: контракт переформулирован |
| m8: осечки кодемода «param: — …» (16), обрывок «History: pattern)…» | подтверждено | `ddc640574` |
| m9: ложные срабатывания рэтчета («в цикле 5 попыток», «W12», «Task N») | учтено | правила оставлены узкими; «№N» ограничен словами спринт/волна/цикл/раунд |
| m10: долг слоёв 58 → 56 — артефакт (зависимости ушли в строки `_LAZY`) | подтверждено | `19f59d3f4`: гейт парсит строки «модуль:attr» в dict-литералах; долг честно 58 |
| m11: `gateway.py` «(default)» при фактическом True | подтверждено | `5eaeb62a5` |
| m12: гигиена коммитов (смешанные docs+test, неточные формулировки) | подтверждено | история не переписывалась; коррективы — раздел 3 и журнал |
| INFO: `safe_action` теперь реально режет по 30 с в шаблонах | изменение поведения | отмечено как поведение макроса (тест `test_safe_action_timeout.py`) |
| INFO (pre-existing): `enrichment/jwt.py` `to_spec()` сериализует `secret_key` в YAML | находка безопасности | O27 |

Повторное ревью второй волны — раздел 11.

## 11. Верификация

Серия выполнялась в worktree; полный единый прогон с faulthandler на
`23d04daf4` (24 мин 30 с):

| Прогон | Результат |
|---|---|
| единый (faulthandler, tests/unit) | **8 failed, 24 997 passed**, 159 skipped, 52 xfailed, 48 xpassed — все 8 падений: тесты, резолвящие `PROJECT_ROOT/.venv/bin/python` и `pip-audit` (subprocess-тесты tools, SBOM, layer-linter); в свежем worktree не было локального `.venv`, в предыдущем был. После симлинка на основной venv эти наборы — **48 passed**; код не менялся |
| повторно затронутые наборы | 48 passed (8 упавших файлов), 33 passed (MINOR-фиксы), 30 passed (рэтчет), 18 passed (слои) |

Этапы runner/coverage и три перемешанных seed остановлены по решению владельца
(запрос на слияние); предыдущая полная серия на `887d407ed` (код волны 1) —
24 987 passed / 0 failed во всех пяти прогонах (`/tmp/hardening_logs/read_final_attempt*`).
Гейты на `23d04daf4` — все exit 0 (раздел 3 журнала); повторное независимое
ревью второй волны — **MAJOR = 0** (2 MINOR исправлены `68dbe5662`, 4 INFO
учтены: O21/журнал).

## 12. Решения владельца

| ID | Вопрос | Варианты | Рекомендация |
|---|---|---|---|
| O14 | Два `InvocationMode`: `core.interfaces.invoker` (`async-api`) и `services.execution.invoker.types` (`async_api`). Член второго не совпадает ни с одной веткой `Invoker.invoke` — метод молча возвращает `None` | A — теневой enum заменён реэкспортом канонического (значения двух членов изменятся; пользователей теневого enum в репозитории нет). B — оставить. C — `Invoker` принимает оба | A: смена публичных значений, нужно подтверждение |
| O15 | Admin-API плагинов отдаёт демонстрационные данные: реестр с `list_all/get/activate/deactivate` не подключён | A — адаптер над `PluginLoader` (`app.state.plugin_loader`). B — убрать эндпоинты. C — помечать ответ полем `mock` | A, флаг `admin_marketplace_endpoints` до тех пор не включать |
| O16 | `get_redis_client()`/`get_s3_client()` создают экземпляр на вызов | A — кэш на event loop + сброс для тестов и shutdown; общий breaker уровня модуля (как у S3). B — статус-кво. C — singleton уровня модуля (риск привязки к loop между тестами) | измерить (PERF-02, пункт 2 приложения Б), затем A |
| O17 | Casbin/OPA: sync-`check()` содержит мёртвые ветки `_casbin_check`/`_opa_check` (mixins их не реализуют) | A — удалить мёртвые ветки. B — реализовать mixins. C — оставить | A, отдельным ADR |
| O18 | API принимает параметр и молча игнорирует: `.variable(key, default)`, `.from_imap(user, password)`, `RPAWorkflow.run_step(step_fn)`, `TenantSLO.for_tenant(tenant_id)`, `ExecutionPolicy.tenant_scoped(tenant_id)`, `BreakerPolicyAdapter.should_allow(policy)`, `ConsulVariableBackend.set(ttl)`, `RedisCluster.pipeline(routing_key)`, `PerplexityProvider.search(max_results)`, `QuotasService.consume_request/check_tokens` (заглушки) | по каждому: A — реализовать, B — убрать параметр, C — описать ограничение в docstring | `TenantSLO` и `QuotasService` важнее прочих: в `AGENTS.md` заявлены per-tenant SLO и квоты, которых нет |
| O19 | In-memory fallback blacklist: `is_iat_revoked` всегда `False`, `revoke_before_time` — no-op, `revoke` держит запись 24 ч независимо от `expires_at` | A — fail-closed при недоступном Redis. B — статус-кво. C — задокументировать | A для `prod`-профиля: массовый отзыв токенов не действует |
| O20 | Дубликаты: 42 кластера (≈1 440 строк) | A — сначала кластеры с тестами, с тестами поведения перед правкой; B — не делать | A, отдельными волнами |
| O21 | Идентификаторы с координатами: имена тестов, `tests/unit/cycle_*`, `features/sprint*.py`; координаты в docstring тестов (якоря регрессий) | A — механическое переименование отдельной волной. B — оставить | B до выхода в прод, затем A |
| O22 | Производительность (раздел 9) | A — измерить 8 пунктов из приложения Б, затем дешёвые правки (PERF-07, PERF-06, START-04, START-10). B — не делать | A |
| O23 | `SECRETS_BACKEND=vault` не подключён в composition root (`VaultSecretsBackend` есть) | A — подключить. B — убрать настройку. C — оставить | A |
| O24 | DLQ Replay UI показывает только локальный `FakeOutbox()` | A — читать `dlq_inbox`. B — убрать страницу. C — оставить с honest-текстом | A |
| O25 | Идентификаторы `ARC-NNN` (57 упоминаний) и `D-AGENTS-P1-NNN` (19) не резолвятся ни в один документ репозитория (`ARCHITECTURAL_AUDIT_V2.md` их не содержит) | A — создать документ-реестр (по образцу KNOWN_ISSUES) и оставить ссылки. B — вычистить, заменив описанием поведения. C — оставить как есть | A: ссылки уже несут информацию о происхождении кода |
| O26 | Round-trip разрыв: `GenericSinkPublishProcessor.to_spec` эмитит ключ `sink_publish`, а `RouteBuilder.sink_publish` не существует — YAML, выгруженный из пайплайна, нельзя собрать обратно (как и для 153 процессоров без `to_spec`) | A — добавить builder-метод `sink_publish`. B — убрать `to_spec` у generic-процессора. C — задокументировать ограничение round-trip | C сейчас, A при восстановлении полного round-trip |
| O27 | `enrichment/jwt.py`: `to_spec()` сериализует `secret_key` в YAML-spec (pre-existing) | A — исключить секрет из spec (ссылка на Vault). B — оставить (dev-only) | A: spec может попасть в экспорт/логи |
| O28 | Метрика layer-долга: после `19f59d3f4` гейт снова видит зависимости ленивых таблиц, долг 56 → 58 | A — принять 58 как честное число и гасить записи по одной. B — вынести 2 записи в contract-baseline | A |

## 13. Откат

Каждый пункт — отдельный коммит: `git revert <sha>` точечно; волны — revert
диапазонов `1f88ecb75..887d407ed` и `cbd13954a..master` в обратном порядке.
Удалений, переименований, новых зависимостей и правок lock-файла нет. Изменения
поведения, которые нужно учитывать при откате: `1ae8d07f2` (при включённом
`outbox_settings.enabled` поведение меняется на исправленное), `dbd750657` (шаги
учитывают бюджет deadline), `0e9142eff` (`safe_action` режет по `timeout_seconds`,
в шаблонах — 30 с), `f2cb7b8b6` (startup применяет все миграции аудита).
Откат правила D281 — `git revert 0450fb46e c3da6e821`.

## Приложение A. Кластеры точных дублей ≥ 20 строк (рукописный код)

| Лишних строк ~ | Блок | Файлы | Модулей упомянуто в тестах |
|---:|---:|---|---:|
| 108 | 55 | `entrypoints/mcp/namespaces/analytics_mcp.py`, `entrypoints/mcp/namespaces/credit_mcp.py`, `entrypoints/mcp/namespaces/system_mcp.py` | 3/3 |
| 83 | 28 | `dsl/commands/setup/registers_integrations.py`, `dsl/commands/setup/registers_workflow.py` | 1/2 |
| 73 | 37 | `services/ai/rag/multimodal/_legacy.py` | 1/1 |
| 68 | 33 | `dsl/builders/data_store.py`, `dsl/builders/template_engine.py`, `dsl/builders/transport/persistence.py` | 3/3 |
| 66 | 33 | `services/plugins/loader/discovery.py`, `services/plugins/loader/loading/state.py`, `services/plugins/loader/validation.py` | 3/3 |
| 66 | 33 | `dsl/commands/setup/registers_integrations.py` | 0/1 |
| 66 | 26 | `dsl/builders/ai_rpa/banking_scripts.py` | 0/1 |
| 53 | 53 | `dsl/commands/setup/registers_workflow.py` | 1/1 |
| 47 | 25 | `dsl/workflow/builder/gateway_mixin.py` | 1/1 |
| 44 | 46 | `dsl/builders/sources_mixin/messaging_sources_mixin.py`, `dsl/builders/sources_mixin/streaming_sources_mixin.py` | 0/2 |
| 42 | 43 | `dsl/commands/setup/registers_domains.py`, `dsl/commands/setup/registers_integrations.py` | 1/2 |
| 37 | 37 | `core/shadow_route/comparator.py` | 1/1 |
| 35 | 35 | `services/ai/rag/docs_indexer.py`, `services/ai/rag/project_docs.py` | 2/2 |
| 34 | 34 | `dsl/engine/processors/agent_dsl/pii_mask.py`, `dsl/engine/processors/agent_dsl/pii_unmask.py` | 2/2 |
| 31 | 33 | `dsl/builders/transport/persistence.py` | 1/1 |
| 31 | 31 | `services/ai/rag/docs_indexer.py`, `services/ai/rag/project_docs.py` | 2/2 |
| 31 | 31 | `dsl/workflow/gateways.py` | 1/1 |
| 29 | 31 | `dsl/engine/processors/agent_dsl/plan_execute.py`, `dsl/engine/processors/agent_dsl/reflection_loop.py` | 2/2 |
| 29 | 29 | `core/ai/gateway_pipeline_mixin/input_mixin.py`, `core/ai/gateway_pipeline_mixin/output_mixin.py` | 2/2 |
| 27 | 31 | `infrastructure/sinks/http_sink.py`, `infrastructure/sinks/webhook_sink.py` | 2/2 |
| 26 | 28 | `services/authorization/facade.py` | 1/1 |
| 25 | 25 | `entrypoints/grpc/grpc_server/order.py` | 1/1 |
| 25 | 25 | `dsl/builders/template_engine_mixin.py` | 1/1 |
| 25 | 25 | `dsl/builders/integration_core/utils_mixin.py`, `dsl/builders/sources_mixin/file_sources_mixin.py` | 1/2 |
| 25 | 25 | `dsl/builders/ai_rpa/ai_llm.py`, `dsl/builders/control_flow.py` | 1/2 |
| 24 | 35 | `entrypoints/email/imap_monitor.py`, `infrastructure/sources/email_utils.py` | 1/2 |
| 24 | 24 | `services/integrations/facade.py` | 1/1 |
| 24 | 24 | `dsl/engine/processors/agent_dsl/agent_pii_mask.py` | 1/1 |
| 23 | 33 | `entrypoints/middlewares/pii_masking_response.py`, `infrastructure/workflow/executor/sequential_mixin.py` | 2/2 |
| 23 | 24 | `dsl/engine/processors/express/send_file.py`, `dsl/engine/processors/telegram/send_file.py` | 2/2 |
| 23 | 23 | `services/ai/feedback/feedback_service.py`, `services/notebooks/service.py` | 2/2 |
| 23 | 23 | `dsl/commands/setup/registers_integrations.py`, `dsl/commands/setup/registers_workflow.py` | 1/2 |
| 22 | 24 | `services/ai/feedback/repository.py`, `services/notebooks/repository.py` | 2/2 |
| 21 | 25 | `dsl/engine/processors/security/pii_erase.py`, `dsl/engine/processors/template_engine.py` | 2/2 |
| 21 | 24 | `services/pii/facade.py` | 1/1 |
| 21 | 22 | `dsl/engine/processors/ai/cache_processor.py`, `dsl/engine/processors/ai/cachewrite_processor.py` | 2/2 |
| 21 | 21 | `dsl/codec/base64.py`, `infrastructure/external_apis/_base64_codec.py` | 2/2 |
| 20 | 25 | `entrypoints/email/imap_monitor.py`, `infrastructure/sources/email.py` | 2/2 |
| 20 | 23 | `core/config/services/cache.py`, `core/config/services/queue.py` | 2/2 |
| 20 | 22 | `infrastructure/observability/otel/setup.py` | 1/1 |
| 20 | 22 | `dsl/orchestration/triggers.py` | 1/1 |
| 20 | 20 | `infrastructure/clients/storage/sqlite_search.py`, `infrastructure/storage/sqlite_doc_store.py` | 2/2 |
| 20 | 20 | `dsl/workflow/builder/__init__.py`, `dsl/workflow/builder/sla_mixin.py` | 1/2 |
| 20 | 20 | `dsl/builders/base/config_mixin.py` | 0/1 |

## Приложение Б. Производительность: измерения и порядок правок

# Perf: горячий путь запроса (read-only агент, 2026-12-04)

Статический аудит src/backend/ (2376 .py, прочитано ~115 файлов). Ничего не запускалось: только чтение.
Оценки величин — из кода/docstring, требуют измерений (раздел D).

## Сводка
- Блокирующее в async: ~150 сайтов → подтверждено 4 (+1)
- Неэффективность на запрос: 45 → 5
- Middleware: 36 built-in + PrometheusMiddleware (все pure ASGI) → 6 находок
- Блокировки: 217 sync `with lock` (46 в async), 74 asyncio.Lock; lock через await — 0 → 2 находки
- Кэши/память: 12 module-level контейнеров → 2
- Итого 15 находок: high 12, medium 3.

## Находки

### PERF-01 (high) Sync-Argon2 на event loop при API-key аутентификации
`infrastructure/security/api_key_manager.py:110,133,192,205` — `validate_key()` async, но вызывает sync `PasswordHasher.verify` (Argon2id, memory_cost=65536). Собственный замер проекта в `core/auth/api_key_backend.py:270-293`: «~70 мс… целиком блокирует event loop». Там же есть готовый `verify_async` через `to_thread`, но менеджер его не использует. Endpoint с `Depends(require_api_key)` платит дважды (`entrypoints/api/dependencies/auth.py:45`). Дополнительно: при промахе по глобальному ключу — `scan_iter("apikey:*")` + `MGET` всех ключей + Argon2 по каждому последовательно (`:161,165,181`).
Fix: `_verify_against_hash` → async через `verify_async`; `_hash_key` через `to_thread`; короткий in-process TTL-кэш проверенных ключей; в fallback искать по `client_id`, а не полным SCAN.
Риск: потолок default-executor (32 потока × 70 мс ≈ 450 проверок/с) — возможно, нужен выделенный пул.

### PERF-02 (high) `get_redis_client()` не singleton: новое TCP-соединение на операцию
`infrastructure/clients/storage/redis/__init__.py:200-206`; `connection_mixin.py:137-147` — docstring обещает «Lazy singleton», но каждый вызов создаёт `RedisClient` с пустым `_clients`. Первый `get_client()` делает `Redis.from_url` (новый пул) + `await client.ping()`. Экземпляр отбрасывается, соединение закрывается только сборщиком мусура; per-instance `ClientCircuitBreaker` никогда не срабатывает.
Кто вызывает на каждую операцию: `infrastructure/decorators/caching/decorator.py:336,457` (`response_cache` на `BaseService.get`: 1 соединение на попадание, 3 на промах); `dsl/builders/infrastructure_dsl.py:146-147,170-171`; `infrastructure/clients/storage/redis_lock.py:60`; `core/auth/mobile_jwt_redis.py:143,265`; `entrypoints/api/mobile/refresh_token_store_redis.py:71`; `services/authorization/facade.py:384` (cookie-session, «hot-path auth»).
Fix: module-level instance + `reset_redis_client()` для тестов и shutdown; заодно двойной GET в `decorator.py:238,264`.
Риск: тесты, рассчитанные на свежие инстансы; `asyncio.Lock` привязан к loop.

### PERF-03 (high) Неограниченный рост: breaker и Prometheus-gauge по сырым путям
`entrypoints/middlewares/circuit_breaker.py:201,354,396,435`; `core/observability/metrics.py:104` — `_sliding_breakers` ключуется сырым `scope["path"]` и не эвичируется; gauge `circuit_breaker_state` с label `name=path` пишется на каждый успешный запрос — новая серия на каждый уникальный путь.
Fix: ключ — нормализованный префикс (готовый `_normalize_path_prefix` в `timeout.py`); bounded LRU с TTL; метрика — только при смене состояния.

### PERF-04 (high) Generated `get_all`/`filter` без пагинации читают всю таблицу
`entrypoints/api/generator/actions/crud/read_mixin.py:71-86`; `query_mixin.py:41-58`; `infrastructure/repositories/base/crud_mixin.py:89,119-123`; `helpers.py:102` — `page`/`size` по умолчанию `None` → `pagination=None` → select без LIMIT → `.scalars().unique().all()`; дальше pydantic-конвертация каждой строки, полная буферизация в DataMasking, хеш и gzip.
Fix: дефолт `Params(page=1, size=<default>)`, когда оба `None`; лимит в `get_paginated` при `pagination=None`.
Риск: клиенты, рассчитанные на полный список.

### PERF-05 (high) `DataMaskingMiddleware`: полный parse/serialize JSON на event loop для каждого ответа
`entrypoints/middlewares/data_masking.py:180-182,200,218,251-254,279-280` — всегда включён (без feature flag); каждый JSON-ответ: полная буферизация без лимита размера, `decode("utf-8")` (лишний — orjson принимает bytes), парсинг, рекурсивный обход, два regex на каждую строку, сериализация; ~5-6 копий тела в памяти.
Fix: `orjson.loads(raw)`; тела больше порога — через `to_thread`; лимит размера с fail-closed; пропуск regex, когда в строке нет `@` и цифр.
Риск: безопасность (fail-closed) — ветку сохранить.

### PERF-06 (high) Brotli никогда не применяется, если клиент принимает и gzip
`entrypoints/middlewares/setup_middlewares.py:370-394`; `brotli_compression.py:130-136`; `gzip_compression_excluding.py:136-142` — gzip (order 900) внутренний — сжимает первым; внешний brotli (920) видит `Content-Encoding` и уходит в passthrough. В prod оба включены (`config_profiles/prod.yml:34`), браузеры шлют `gzip, deflate, br` → всегда gzip. Тест фиксирует только порядок регистрации (`tests/unit/entrypoints/middlewares/test_compression_masking_order.py:173-176`).
Fix: brotli внутренний относительно gzip (order < 900). Риск: переписать `test_brotli_is_outermost_so_it_prefers_over_gzip`.

### PERF-07 (high) `OtelMiddleware` накапливает тело ответа, которое нигде не читается
`entrypoints/middlewares/otel_middleware.py:136,155` — список растёт на каждый chunk любого ответа, включая SSE. Плюс импорты внутри запроса (`:122`, `:278`) и два словаря заголовков (`:204-207`, `:242-248`).
Fix: удалить две строки; импорты и словарь заголовков — один раз. Риск: нулевой.

### PERF-08 (high) Тело запроса читается дважды, «cached body» недостижим из-за порядка
`entrypoints/middlewares/audit_replay.py:104-109,168`; `audit_log.py:80-93`; `request_log.py:157-170` — `state['body']` кладёт только `request_body_cache.py:148` (order 380, внутренний); внешние audit_replay (780) и audit_log (760) его никогда не видят и читают `receive()` сами; audit_replay — для всех методов, включая GET, через `asyncio.wait_for`. До трёх разных correlation-id на запрос без заголовков (`request_context.py:173-174`, `request_id.py:65-66`).
Fix: `request_body_cache` наружу (order > 800); в audit_replay пропускать методы без тела; один источник ID.
Риск: средний — здесь уже были prod-фиксы.

### PERF-09 (high) `jsonschema.validate()` на каждое сообщение
`dsl/engine/processors/streaming/message_meta.py:143,158` — схема кэшируется, валидатор — нет: `validate()` каждый раз строит валидатор и прогоняет `check_schema`.
Fix: кэшировать `validator_for(schema)(schema)` рядом со схемой. Риск: hot-reload схем — инвалидировать вместе.

### PERF-10 (medium) Логи: sync-запись файла на loop + по Task на каждое событие
`infrastructure/logging/structlog_backend.py:320,465-470`; `infrastructure/logging/router.py:422-424`; `core/utils/task_registry.py:81-101,112-115` — structlog → stdlib `TimedRotatingFileHandler` (sync) + GELF; минимум 2 события на запрос; каждое событие создаёт Task через TaskRegistry (`copy_context()` + rebinding contextvars + внутренний `wait_for` от Watchdog).
Fix: `QueueHandler` + поток-писатель; для sinks — одна bounded-очередь и один worker. Риск: потеря хвоста логов при crash — нужен drain.

### PERF-11 (medium) Audit: одна single-row INSERT в ClickHouse на событие
`services/audit/clickhouse_audit_service/service.py:298-302`; `infrastructure/audit/jsonl_audit.py:44-45,56` — `emit()` пишет по одной строке на HTTP-запрос и на каждый шаг DSL-процессора (`_base.py:234`); `emit_batch` есть (`service.py:325`), но не используется. В fallback `JsonlAuditBackend` держит `asyncio.Lock` через `await to_thread` и открывает файл на каждую строку.
Fix: буфер с flush по размеру/времени через `emit_batch`; в JSONL — держать файл открытым.

### PERF-12 (medium) `TimeoutMiddleware` режет стримы по `request_timeout`
`entrypoints/middlewares/timeout.py:147`; `config_profiles/base.yml:59` (20.0), `prod.yml:62` (30.0) — каждый HTTP-запрос, включая SSE, завёрнут в `wait_for`; исключений нет; SSE-эндпоинты смонтированы в основном приложении (`entrypoints/api/v1/routers.py:306` — LLM token stream).
Fix: применять таймаут только до `http.response.start`; отдельный idle-таймаут для стримов. Нужна runtime-проверка.

### PERF-13 (high, малый вклад) Мелкие потери CPU на каждый запрос
`entrypoints/middlewares/auth_required.py:88-91` — `is_path_public` строит 17 `PurePosixPath` на запрос; `core/security/ip_restriction_store.py:175-178,185` — `threading.Lock` + копирование трёх контейнеров на запрос, `re.search` со строковым паттерном; ~12 inline-импортов на запрос в горячих middleware (`degradation.py:114-118`, `circuit_breaker.py:352`, `timeout.py:102,115,131`, `request_context.py:97,116,217`, `global_ratelimit.py:380`).
Fix: нормализованные префиксы в `__init__`; immutable snapshot; импорты на уровень модуля.

### PERF-14 (high) Новый httpx-клиент на каждое уведомление
`services/ops/notification_adapters.py:145-146,164-166,190`; `services/ops/webhook_scheduler.py:186-187` — `make_http_client()` возвращает новый `httpx.AsyncClient` — TCP + TLS handshake на каждое сообщение.
Fix: клиент на уровне адаптера с ленивым созданием (как `OPAClient._ensure_client`), `aclose()` при shutdown.

### PERF-15 (high) `add_many`: N последовательных INSERT и N инвалидаций кэша
`services/core/base/crud_mixin.py:63-65` — каждый элемент через `add()`; в репозитории есть готовый `bulk_create` (`infrastructure/repositories/base/crud_mixin.py:185`). `repo.get(pagination=...)` на каждый вызов делает `import warnings` + `warnings.warn` (`:59-72`).
Fix: `bulk_create` + одна инвалидация по тегу таблицы.

## C. Проверено — проблем нет
- `time.sleep` — 0; sync `requests` не используется; subprocess — только в sync-функциях; БД — `create_async_engine` + `AsyncSession`.
- `threading.Lock` через `await` — 0 из 46 блоков в async-функциях. `RedisClient.get_client`/`execute` — double-checked. Локи в DSL-процессорах — только счётчики.
- Кэширование: `CapabilityGate` (bounded LRU), `PolicyResolver`, `WorkflowTemplateRegistry`, `ExecutionEngine._validation_cache`; JWT `public_key`, `JwksCache`.
- Regex: EMAIL с possessive-квантификаторами и fast-path; log PII-фильтр с fast-path (ADR-0401).
- Middleware: `ResponseCacheMiddleware` (лимит 1 MiB, passthrough для стримов); brotli/gzip — компрессия ≥1KB в executor; `PrometheusMiddleware` нормализует path через `scope["route"].path`.
- Клиенты: `OPAClient` — singleton с пулом; `DiskTTLCache`, sqlite-поиск, `APIKeyAuth.verify_async` — через `to_thread`.
- `require_admin`, `require_permission` читают `request.state.auth` без I/O.
- Ограниченной кардинальности: `_log_throttle_counters`, `_wrapper_cache`, `_processor_class_cache`, `_semaphores`.

## D. Требует измерений
1. Argon2: реальная стоимость verify и потолок thread pool после `to_thread`.
2. Redis churn: `INFO stats → total_connections_received` до/после singleton.
3. DataMasking: ms на loop для 10KB/100KB/1MB/10MB JSON; в связке с PERF-04 — p99 и RSS.
4. Loop lag под нагрузкой (300 запросов через полную цепочку): вклад 37 middleware, логов, TaskRegistry.
5. PERF-03: `len(_sliding_breakers)` и число серий `circuit_breaker_state` после N случайных путей.
6. PERF-12: SSE-стрим дольше 30 с в prod-профиле — обрывается ли.
7. PERF-06: распределение `content-encoding` в prod-логах для браузерных UA.
8. PERF-11: число INSERT в `audit_events` в `system.query_log` на 10³ запросов.
9. PERF-09: микробенчмарк `validate()` против кэшированного валидатора.
10. APScheduler: sync `SQLAlchemyJobStore` в `AsyncIOScheduler` 3.x (`infrastructure/scheduler/scheduler_manager.py:50-55`; admin-эндпоинты `admin_cron.py` вызывают sync `list_jobs/add_job`) — loop lag при wakeup задач.
11. `asyncio.wait_for` ×2 на запрос — µs на запрос.
12. `SqliteDocStore` (dev_light fallback): `aiosqlite.connect` на операцию, `count(filters)` загружает все строки (`infrastructure/storage/sqlite_doc_store.py:68-227`).

## Вне перф-скоупа (требует проверки)
- Ключ `response_cache` на `BaseService.get` не содержит tenant (`core/utils/cache_keys.py:34-40`) — при multi-tenant данных возможна отдача кэша другого tenant'а.

## Не покрыто глубоко
`extensions/`, `routes/`, `plugins/composition` (только grep); WebSocket/MQTT/gRPC entrypoints; `services/ai`; DSL-процессоры — только паттерн-скан.

# Perf: старт приложения и стоимость импорта (read-only агент, 2026-12-04)

Метод: AST-граф module-level импортов от `src.backend.main` и приближённый call-graph `create_app()` + lifespan.
Код проекта не импортировался. Все времена — из комментариев самого проекта, не замеры.

## Сводка
- Статический module-level closure от `src.backend.main`: 735 модулей (dsl 342, core 266, infrastructure 58, entrypoints 31, plugins 19), ~120 сторонних/stdlib имён. Runtime closure (create_app + lifespan): 1318 модуль.
- Подтверждено: тяжёлые импорты 5/22 (high 5); работа при импорте 3/6 (high 2, medium 1); последовательность старта 3/7 (high 3); плагины/DSL-роуты 0; память 0. Итого 11 находок (high 10, medium 1) + мелочи (low).
- Множитель: каждый worker granian (`settings.app.workers`) повторяет import, `create_app()` и lifespan целиком.

## Находки

### START-01 (high) `dsl/engine/processors/__init__.py` грузит все процессоры ради любого одного класса
`src/backend/dsl/engine/processors/__init__.py:7-250`. Цепочка: `main.py:31` → `plugins/composition/app_factory.py:13` → `entrypoints/graphql/schema.py:28` → `core/api/extensions.py:16` → `processors/__init__.py`. Вторые входы: `dsl/builders/base/__init__.py:93`, `dsl/engine/plugin_registry.py:27` (через `di.py:79`). 48 module-level импортов при любом `from ...processors import BaseProcessor`; транзитивно 378 модулей против 16 для одного `processors.base`; ~216 из 735 модулей import-фазы (29%) лежат только под этим узлом; вместе грузятся glom, pydash, ruamel, fastmcp.
Fix: PEP 562 `__getattr__`/`__dir__` в `__init__.py` (прецедент — `infrastructure/messaging/dlq/__init__.py:55`, комментарий «Saves ~9.5s»); явную точку «импортировать всё» добавить там, где нужна полнота реестра (`services/schema_registry/populator.py:50`, `entrypoints/mcp/mcp_server/tools_system.py:84`).
Риск: средний — регистрация идёт декораторами `@processor(...)` при импорте (`mcp_tool.py:51`); star-импортов из пакета нет.

### START-02 (high) Langfuse-клиент создаётся на старте безусловно, хотя фича выключена во всех профилях
`src/backend/core/ai/prompt_registry.py:61-67`; вызов `plugins/composition/lifecycle/protocols.py:181-183` (`register_protocol_providers`). `base.yml:827-828` задаёт `langfuse.enabled: false`; флаг соблюдают `langfuse_callback_v3.py:67`, `ai_costs.py:53`, `langfuse_reader.py:57`, но не `PromptRegistry`. Импорт `langfuse` (6,7 МБ, 594 .py, тянет opentelemetry) идёт всегда; при заданных ключах создаётся `LangfuseResourceManager` с `TracerProvider`, глобальным `set_tracer_provider`, двумя очередями на 100 000 и consumer-потоками.
Fix: ленивая инициализация при первом обращении (`prompt_registry.py:109-111` уже проверяет `self._langfuse is not None`) под условием `langfuse_settings.enabled and public_key and secret_key`.

### START-03 (high) Ресурсы расширений грузятся внутри `create_app()` при импорте `main`, а не в lifespan
`src/backend/utilities/admin_panel/setup_admin.py:44-45` → `core/extension_registry.py:407-410`; вызов `app_factory.py:162`. `admin_enabled: true` во всех четырёх профилях. `get_extension_resource` при промахе сам вызывает `load_extension_resources()` — импорт всех `extensions/*/resources.py` попадает на критический путь импорта; фаза `phase_extension_resources` после этого ничего не делает; docstring фазы оценивает импорт в «~3 с» (`startup_phases/extensions.py:8`); в async-фазе вызов синхронный, без `to_thread` (`extensions.py:46`).
Fix: вызывать `setup_admin(app)` в lifespan после загрузки ресурсов; в фазе — `await asyncio.to_thread(load_extension_resources)`.
Риск: `/admin` появится только после lifespan — затронет тесты, которые зовут `create_app()` без lifespan.

### START-04 (high) polars импортируется на уровне модуля ради одного вызова
`src/backend/services/core/tech.py:8-12`, единственное использование `:217`. Цепочка: `phase_service_registration` → `plugins/composition/service_setup.py:261` → `services/core/tech.py:9`. Остальные 13 мест в проекте импортируют polars внутри функций.
Fix: перенести импорт в `import_excel_data()`. Риск: патч `tests/unit/services/core/test_tech.py:244` (`...tech.pl.read_excel`).

### START-05 (high) fastmcp импортируется на уровне модуля процессора `mcp_tool`
`src/backend/dsl/engine/processors/agent_dsl/mcp_tool.py:41-46` (попадает в старте через START-01). fastmcp (5,6 МБ, 262 модуля, тянет `mcp`) грузится при импорте, хотя `mcp_settings.http_enabled` по умолчанию `False` (`core/config/ai_stack.py:293`); `Client` используется только внутри методов (`:174`, `:187`).
Fix: импорт внутри метода ленивой инициализации; `Client is None` → `importlib.util.find_spec("fastmcp")`. Патчи `tests/unit/dsl/engine/processors/test_mcp_tool.py:195,218` перевести на новый атрибут/геттер.

### START-06 (high) `.env` парсится заново на каждый `XSettings()`, хотя значения уже закэшированы
`src/backend/core/config/config_loader.py:986` (`env_file=str(_REPO_ROOT / ".env")`), `:1030-1038` (`dotenv_settings` в цепочке источников). pydantic-settings 2.16.1 вызывает все источники на каждый инстанс, а `dotenv_values(file_path)` не кэшируется. В `core/config` 65 module-level `XSettings()`, из них 43 синглтона импортирует один `settings.py`; при этом `load_env_file()` уже сложил разбор файла в `_ENV_FILE_VALUES` (`config_loader.py:90`, `:180`).
Fix: подкласс `DotEnvSettingsSource` с `_static_read_env_file`, кэшируемым по (mtime_ns, size) по образцу `_read_yaml_cached` (`config_loader.py:254-272`); сброс в `reload_settings`. Сохранить `dotenv_filtering="only_existing"` и приоритет «ниже YAML».

### START-07 (high) Фазы старта и операции выполняются строго последовательно, включая независимый I/O
`plugins/composition/lifecycle/startup.py:224-225` — 20 фаз подряд; `lifecycle/operations.py:345-363` — `LifecycleRunner` идёт по плану последовательно, несмотря на `dependencies`; `lifecycle/protocols.py:78-142` — восемь `await ...ensure_indexes()` к Mongo и Elasticsearch подряд; `setup_infra/pools.py:411-425` — прогрев внешних БД ждёт завершения основного.
Что можно распараллелить: шесть observability-фаз независимы между собой и от infrastructure; `ensure_indexes`, `phase_feature_flag_broadcaster`, `phase_outbox_dispatcher` — независимый I/O; CPU-bound `phase_schema_registry` и импорт расширений — кандидаты на `to_thread`.
Fix: `asyncio.gather(..., return_exceptions=True)` / TaskGroup для независимых групп; в раннере — операции одного уровня зависимостей запускать вместе, сохранив обратный откат.
Риск: средний — неявные предположения о порядке (например `phase_dsl_commands` fail-closed после регистрации сервисов); потокобезопасность реестров при `to_thread`.

### START-08 (high, вклад низко-средний) Слияние YAML-профилей повторяется на каждый `XSettings()`
`src/backend/core/config/config_loader.py:325-336`; вызовы в `:396` (`_is_vault_enabled`), `:578-581` (`YamlConfigSettingsLoader`), `:731` (Vault source). Парсинг `base.yml` (38,9 КБ) и overlay кэширован (`:204-272`), но `_deep_merge` выполняется 2–3 раза на инстанс — порядка 100–200 полных слияний за импорт.
Fix: кэш результата по ключу (profile, stamp base, stamp overlay); сброс в `clear_yaml_cache()`.

### START-09 (high) `plugins/composition/__init__.py` eagerly импортирует весь composition root
`src/backend/plugins/composition/__init__.py:9-11` → `setup_infra/__init__.py:14-39` (redis, clickhouse/httpx, mongodb, elasticsearch, sqlalchemy, temporal_worker_runtime). Любые «lazy» импорты внутри пакета (`lifespan.py:76-79`, `app_factory.py:129`) ничего не откладывают. Для не-HTTP входов (`cli/_bootstrap.py:38`, `infrastructure/workflow/worker.py:162`) любой импорт из composition тянет app_factory и 735 модулей.
Fix: PEP 562 для этих четырёх атрибутов или пустой `__init__` (30 module-level `__getattr__` в проекте уже есть). Риск: проверить `from src.backend.plugins.composition import create_app` и точки патчей в тестах.

### START-10 (high, влияние low) Фаза `phase_plugin_loader` всегда падает в warning
`startup_phases/services.py:217-236` → `services/plugins/loader/__init__.py:343-356`: `app.state.plugin_loader` на этот момент ещё не установлен, фабрика аксессора бросает `RuntimeError`. Фаза пустая, реальную загрузку делает `bootstrap_v11_plugin_loader` ниже по списку. Мёртвая фаза и warning на каждом старте.

### START-11 (medium, ветка условная) Consul-источник ходит в сеть на каждый `XSettings()` без кэша
`src/backend/core/config/config_loader.py:846-871`: при `CONSUL_ENABLED=true` и `CONSUL_ADDR` каждый инстанс создаёт новый `ConsulConfigStore` и делает `kv.get(prefix, recurse=True)` на этапе импорта; у Vault-источника TTL-кэш есть (`:594-634`), у Consul нет. Сейчас opt-in: упоминаний `CONSUL_ENABLED` в `config_profiles`, `deploy`, `ops`, `Makefile`, `manage.py`, `.env.example` нет.

### START-12 (low) Мелочи
- `main.py:15-19`: импортируются и `uvicorn`, и `granian`, используется один.
- `app_factory.py:29`: `sqladmin` импортируется на уровне модуля даже при `admin_enabled=False`.
- `app_factory.py:349`: `get_stream_client()` создаёт `StreamClient` и `SchedulerManager`, даже если redis и queue отключены.

## C. Проверено — проблем нет
- Тяжёлые ML/данные (torch, transformers, sentence_transformers, sklearn, pandas, numpy, PIL, scipy, grpc, temporalio, zeep, lxml, qdrant_client, motor, pymongo, presidio, openai, langchain) не входят ни в статический, ни в runtime closure.
- Уже lazy и под флагом: aiobotocore (`infrastructure/storage/s3.py:66`), e2b (`ai_safety_setup.py:100-114`), opentelemetry (`OTEL_ENABLED`), sentry, watchfiles.
- `re.compile` на уровне модуля: 39 вхождений в 13 модулях статического closure. Чтение файлов, `os.environ` и динамические импорты на уровне модуля в статическом closure: 0.
- OpenAPI собирается лениво (`openapi_security.py:288-319`); вызовов `.openapi()` при старте нет.
- YAML-профили: парсинг кэширован по (mtime_ns, size) (`config_loader.py:217-272`); у Vault TTL-кэш 300 с.
- Workflow YAML: `ensure_workflow_declarations_loaded` кэшируется (`workflow_setup.py:149-157`).
- Авто-роуты: существующие имена собираются в set за один проход (`auto_register.py:116-127`).
- Плагины и роуты: деревья малы (12 `plugin.toml`, 7 `route.toml`); `load_extension_resources` идемпотентен (`extension_registry.py:248-250`); тяжёлых импортов на уровне модуля в `extensions/` и `routes/` нет.
- Логирование: fire-and-forget при живом loop или один writer-поток с bounded-очередью (`infrastructure/logging/router.py:82-128`, `:379-396`); TCP-connect Graylog через `to_thread`.
- PoolWarmup: backends прогреваются параллельно (`pool_warmup.py:202-227`).
- Память: больших module-level литералов нет; неограниченных module-level кэшей нет; `lru_cache(maxsize=None)` только на синглтоне `get_app_settings` (`settings.py:196-204`).
- Паттерны lazy в проекте: 30 module-level `__getattr__`, 87 function-level `import_module`.

## D. Нужны измерения
1. Доли import-фазы: `python -X importtime -c "import src.backend.main"`; гипотезы — поддерево `dsl.engine.processors`, `fastmcp`, `polars`, `extensions.*`, `pydantic_settings`.
2. Фактическое время `load_extension_resources()` (cProfile `create_app()` через asgi-lifespan).
3. Число вызовов `dotenv_values` и `_deep_merge` за `import src.backend.main` (ожидание ~55–65 и 100–200). `PYDANTIC_SETTINGS_DEBUG` не использовать — вывод содержит секреты.
4. Стоимость `import langfuse` и `Langfuse()`; после старта — `threading.enumerate()`.
5. Время каждой STARTUP_PHASE и каждого `ensure_indexes()`.
6. RSS после import / `create_app` / lifespan.
7. Первый вызов `build_auto_strawberry_schema()` (`entrypoints/graphql/schema.py:78`) идёт до `register_action_handlers()` (`app_factory.py:411`) — не дублируется ли сборка strawberry-схемы (`auto_schema.py:145`, без кэша).
8. Корректность START-01 после правки: полнота `get_processor_registry().list_specs()` и `dir(processors)` для MCP-инструмента.
9. Множитель workers: пункты 1–2 при `APP_WORKERS>1`.

## Приложение В. Коммиты веток

### Первая волна (`1f88ecb75..887d407ed`)

- `7254ccc2d` refactor(comments): из core удалены координаты спринтов/волн/циклов
- `890dcdb86` refactor(comments): из infrastructure удалены координаты спринтов/волн/циклов
- `40634577d` refactor(comments): из services удалены координаты спринтов/волн/циклов
- `81684bd04` refactor(comments): из entrypoints удалены координаты спринтов/волн/циклов
- `b2dbe5715` refactor(comments): из dsl удалены координаты спринтов/волн/циклов
- `ce1822991` refactor(comments): из plugins удалены координаты спринтов/волн/циклов
- `0d96119d9` refactor(comments): из остальных пакетов backend удалены координаты спринтов
- `26b7eee5f` refactor(comments): из frontend/testkit удалены координаты спринтов/волн
- `7db80be45` refactor(comments): из tools и extensions удалены координаты спринтов/волн
- `18ee6f836` refactor(comments): из tests/testkit удалены координаты спринтов/волн
- `3135db4f7` refactor(comments): второй проход codemod — фразы с предлогами и скобки-истории
- `bcf0ae990` refactor(comments): финальный проход codemod - остатки координат и обрывки после срезов
- `8b14418fa` refactor(typing): удалены пустые блоки if TYPE_CHECKING: pass и неиспользуемый импорт
- `7898accc1` test: проверки координат спринтов в docstring заменены на устойчивые
- `cc463a6d3` refactor(core): core.api.__getattr__ - таблица ленивых импортов вместо цепочки if
- `83491e090` refactor(dsl): FormatConvertProcessor._convert - диспетчер по реестру направлений
- `6a4b80144` fix(docs): module docstring перенесён выше from __future__ import
- `1a5701a29` refactor(comments): чистка координат процесса в комментариях и docstring
- `58f5d27e4` fix(tests,layers): тесты без координат спринтов, чистка stale allowlist, регенерация V11-артефактов
- `ddc096105` refactor(strings,comments): координаты процесса убраны из runtime-строк, литералов флагов и остатка комментариев
- `be9e1cbd7` refactor(plugins): общие типы загрузчика объявлены один раз
- `1ae8d07f2` fix(outbox): на startup используется исправленная регистрация dispatcher'а
- `9d658bce3` fix(audit): DDL workflow_audit применяется на startup
- `c9f7e1d1f` fix(dsl): шаги sink_email и to_nats_js работают с фабрикой Sink
- `0e9142eff` fix(dsl): safe_action применяет timeout_seconds
- `bdfe901e2` docs(comments): исправлены устаревшие пути в комментариях и docstring
- `c68edb4b3` fix(config): описание флага ai_gateway_enforce приведено к коду
- `0d2587d49` docs(docstrings): модули после разбиения файлов описаны по текущему коду
- `be0871ec4` fix(admin): предупреждение, когда API плагинов отдаёт демонстрационные данные
- `0450fb46e` docs(rules): правило D281 — история в git, код описывает текущее поведение
- `96e0cbeab` refactor(sinks): общая health-проверка для HttpSink и WebhookSink
- `fa4495c8b` docs(rpa): run_step создаёт checkpoint и не вызывает step_fn
- `dc5403cec` docs(readme): перегенерирован блок метрик
- `dbd750657` fix(dsl): file_watch и ocr учитывают бюджет deadline запроса
- `ed94f486f` docs(readme): блок метрик — 26301 теста
- `1952703b8` docs(docstrings): восстановлены ссылки на ADR и пометка intentional-освобождения
- `887d407ed` chore(baselines): сдвиг строк метрик после чистки комментариев

### Правки по ревью, влиты в `master` (`887d407ed..cbd13954a`)

- `f2cb7b8b6` fix(audit): применяются все миграции каталога при старте WorkflowAuditSink
- `5eaeb62a5` fix(config): описание ai_gateway_enforce учитывает legacy-путь .llm_call
- `0a5906344` docs(authz): docstring пакета приводит регистрацию casbin/opa decider'ов к коду
- `247654ac1` docs(dsl): контракт миксинов RouteBuilder допускает slots транспортных миксинов
- `cbd13954a` refactor(plugins): убраны устаревшие type: ignore в PluginLoader

### Вторая волна (`cbd13954a..HEAD`)

- `ddc640574` fix(docs): вычищены осечки кодемода и дополнены экспорты/docstrings по ревью
- `19f59d3f4` fix(tools): check_layers видит зависимости ленивых таблиц core.api
- `53a139386` fix(comments): вычищены остатки координат процесса в src/tools/frontend
- `c3da6e821` test(ratchet): строгие правила координат вне tests + все docstring-выражения
