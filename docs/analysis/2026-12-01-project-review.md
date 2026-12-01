# Анализ проекта: компоненты, DSL, сравнение с интеграционными платформами

Дата: 2026-12-01. Дерево на момент анализа: `32017c132` (вершина ветки
`hardening/evidence-first-wave`, позже влитой в `master` fast-forward вместе с этим
отчётом) — код
тот же, что в `master` (`68451442d`), плюс две правки production-кода из журнала
ready-check (раздел 14 `docs/audit/2026-11-23-release-rc-hardening.md`).

## 0. Резюме

`gd_integration_tools` — гибрид «ESB + developer framework + AI/RPA-платформа»
на Python 3.14: ≈390 тыс. строк в шести основных слоях backend, 26 192 собранных
теста, 17 входных протоколов, 381 процессор DSL, Temporal-оркестрация,
multi-tenancy и RAG/агенты в одном процессе. По набору возможностей проект
уникален: ни одна из рассмотренных платформ не сочетает SOAP/gRPC/GraphQL,
MQTT, CDC, RPA, durable workflows, multi-tenancy и MCP-сервер — тем более на
Python и с 30 из 35 семейств EIP в виде именованных процессоров.

Главная проблема — не выразительность, а **целостность**: значительная часть
заявленного либо не работает в поставляемой конфигурации, либо не проверяется
автоматически, либо описана в документации неверно.

| # | Главный факт | Доказательство |
|---|---|---|
| 1 | Загрузчик плагинов V11 **выключен во всех профилях**: ни один из 12 манифестов не проходит lifecycle | `config_profiles/base.yml:977` (`plugin_loader_enabled: false`), в 4 профилях нет override |
| 2 | Из «17 протоколов» реальны 12, 3 — каркас, 2 — не подключены к запуску (функции-сироты; планирование при этом работает через `infrastructure/scheduler/`) | раздел 3.3 |
| 3 | DB2 и OpenSearch отсутствуют; Memcached, FAISS, SFTP/FTP реализованы, но их зависимости не объявлены в `pyproject`/`uv.lock` | раздел 3.2 |
| 4 | 80 тестовых файлов никогда не запускаются в основном CI: integration 52, smoke 13, tools 5, security 4, perf 2, property 2, workflow 2 | `tools/run_coverage_grouped.sh:65-74`, `config/test_suites.yml` (9 наборов `not_run`) |
| 5 | 23 standalone check-скрипта из 75 не подключены ни к CI, ни к Make; таргета `make test` не существует (AGENTS.md исправлен на `make unit-tests`) | раздел 3.7 |
| 6 | 262 feature-флага, у 87 % default=True, у 167 описание говорит «default-OFF» | `src/backend/core/config/features/*` |
| 7 | 42 из 89 пакетов core (15,4 тыс. строк) не имеют ни одного потребителя | раздел 3.1 |
| 8 | Образ Docker не содержит `routes/` — V11-маршруты в контейнере не загружаются (`ai_policies/` в prod не читается вовсе) | `ops/compose/Dockerfile:71-75,109-113`; `core/di/providers/ai.py:58,412` |
| 9 | Три inventories DSL расходятся: 391 класс `*Processor`, 94 записи `@processor`, >400 шагов RouteBuilder | раздел 4 |
| 10 | Документация систематически разошлась с кодом: 15 групп противоречий, 1107 из 1131 файлов вне навигации mkdocs | раздел 3.10 |

Сделано в этом проходе: две подтверждённые правки кода с регресс-тестами
(auth webhook-подписок, гейт сложности DSL) и актуализация корневой
документации (раздел 8). Остальное — решения владельца (раздел 7).
Волна 1 (раздел 9) дополнительно закрыла правками с тестами A4, A9, A11, A18,
A24, A25, документированием A22 и часть A5, A7, A10. Повторное ревью нашло A26
(шлюз уведомлений в поставке ничего не отправляет) и понизило A4 до «частично».

## 1. Метод и границы

- Девять независимых read-only аудитов (по слоям и по документации) плюс два
  исследования внешних платформ по первоисточникам; каждый агент работал с
  запретом на запись, `make`/`uv`/pytest и на чтение секретов.
- Все числа этого отчёта, помеченные как проверенные, пересчитаны независимо
  AST-скриптом (`verify_counts*.py`) либо сняты в рантайме (запуск `create_app()`
  с окружением `tests/conftest.py::test_env`, профиль `dev_light`).
- Внешние факты — состояние на 2026-12-01 по официальным release-страницам и
  документации (ссылки в разделе 5). Неподтверждённое по первоисточнику
  помечено «н/п».
- Не проверялось: работа с реальными внешними сервисами (БД, брокеры, Vault,
  СКБ), нагрузочные характеристики, безопасность penetration-тестом. Вердикт
  готовности к проду — `BLOCKED` — в журнале ready-check; здесь он не
  пересматривается.

## 2. Объём и карта кода

| Область | Файлов | Строк | Тесты (файлов) | Комментарий |
|---|---:|---:|---:|---|
| `src/backend/core` | 663 | 100 403 | 553 + 24 | 90 каталогов, 137 Protocol + 23 ABC |
| `src/backend/dsl` | 605 | 100 354 | 472 | из них `engine/` 61,5 тыс., `builders/` 17,8 тыс. |
| `src/backend/infrastructure` | 459 | 81 361 | 323 | 32 подпакета |
| `src/backend/services` | 405 | 57 828 | 364 | `ai/` — 43 % SLOC |
| `src/backend/entrypoints` | 244 | 42 579 | 200 | 17 протоколов + 35 middleware |
| `src/backend/plugins` (composition root) | 32 | 6 965 | 27 | lifecycle: 21 фаза старта, 14 шагов остановки |
| `src/frontend` (Streamlit) | 144 | 18 969 | 33 (413 тестов) | 71 страница |
| `extensions/` + `routes/` | 129 + 19 | 7 862 | — | 12 манифестов в 9 каталогах, 7 пакетов маршрутов |
| `tools/` | 211 | 54 706 | — | 75 check-скриптов |
| `tests/` | 2 595 | — | 2 350 test-файлов | 26 192 собранных, 23 312 функций в `tests/unit` |
| `docs/` | 1 131 `.md` | 229 171 | — | 421 ADR, 365 audit, 71 retro, 54 roadmap |

Тесты к коду: ≈0,9 строки тестов на строку backend (417 868 / ≈390 000) —
соотношение зрелого проекта. Маркеры техдолга в коде почти отсутствуют
(TODO/FIXME/HACK: 8 в core, 0 в infrastructure, 2 в dsl, 0 в entrypoints),
файлов больше 1500 строк нет ни в одном слое.

## 3. Оценка компонентов

Шкала зрелости: **5** — готово, задокументировано и защищено гейтами;
**4** — готово с известными пробелами; **3** — работает, но гарантии не
автоматизированы либо значительный долг; **2** — преимущественно каркас или
заявленное не соответствует факту; **1** — отсутствует или сломано.

| Компонент | Зрелость | Документация соответствует | Главный риск |
|---|:---:|:---:|---|
| 3.1 Core: контракты, DI, tenancy, security | 4 | частично | 42 пакета без потребителей; исключения линтера по имени файла |
| 3.2 Infrastructure: backend'ы | 3,5 | нет | 5 заявленных backend'ов не реализованы; blocking I/O в async |
| 3.3 Entrypoints: протоколы, middleware | 3 | нет | «17 протоколов» номинально; три пути диспетчеризации |
| 3.4 DSL engine и builders | 4 | нет | три расходящихся inventories; YAML без схемы |
| 3.5 Workflow (Temporal) | 4 | частично | PG-runner без replay; зависит от внешнего Temporal |
| 3.6 Services и AI-стек | 4 | нет | README приписывает LangChain, которого в коде нет |
| 3.7 Plugin-система и extensions | 2 | нет | загрузчик выключен во всех профилях |
| 3.8 Frontend (Streamlit) | 3 | нет | 7 страниц DSL на ≈1 тыс. строк |
| 3.9 Tools, CI, тесты | 3 | частично | 80 тестов вне CI; 22 гейта не подключены; `make test` отсутствует |
| 3.10 Config и feature flags | 2 | нет | 262 флага, 168 противоречивых описаний |
| 3.11 Deploy и operations | 3 | частично | образ без `routes/`; Helm tag без git-tag |
| 3.12 Observability | 3,5 | частично | два сборщика HTTP-метрик; 7 правил алертов |
| 3.13 Documentation | 2 | — | 15 групп противоречий; 97,7 % файлов вне навигации |

### 3.1 Core

Сильные стороны: контракты реальны и используются (68 Protocol + 15 ABC в
`core/interfaces`, 163 внешних импортёра); матрица слоёв строгая
(`ALLOWED["core"] = ∅` в `tools/check_layers.py:71`), файл долга пуст
(`tools/check_layers_allowlist.txt`: 6 строк, 0 активных правил); файлы мелкие
(414 из 663 ≤ 150 строк); tenancy и security — граждане core
(`core/tenancy/` 2 584 строк, 56 импортёров; `core/security/` 8 556 строк).

Риски:

- **«0 нарушений слоёв» держалось на исключениях по имени файла.** 58
  cross-layer импортов core (23 файла; поправка к первой редакции — не 87)
  лежат в `core/api/*`, `/core/di/providers/*` и `*facade*` — их пропускал
  `_check_file`. Новый импорт из infrastructure в любой `facade*.py` проходил
  CI молча. FIXED `894940de1`: каждая зависимость записана в allowlist (раздел 9).
- **Скрытая связь с infrastructure**: `core.logging` (844 импортёра, 35 % backend)
  резолвит `infrastructure.logging.factory` через `importlib` — статически
  невидимо (`core/logging/__init__.py:8-10`).
- **Мёртвая масса**: 42 из 89 пакетов (15 434 строки) без импортёров —
  «cockpits/helpers» (idempotency, inbox, dlq_replay, scaling,
  route_simulation, ai_sandbox…) с одним тест-файлом на пакет;
  `core/protocols.py` (10 Protocol, назван в ARCHITECTURE.md источником правды)
  не импортирует ни одна реализация; `config/validator/profile_merge.py`
  (1 112 строк) — 0 импортёров.
- **Дубли «single source of truth»**: `BreakerState` ×2, `BreakerPolicy` ×3,
  `RetryPolicy` ×3, `RedisRateLimiter` ×2; canonical `RateLimiter` Protocol
  не использует ни одна из 6 реализаций.
- **Config**: 100 классов `BaseSettings` в 75 модулях (AGENTS.md: «30+»), 67
  экземпляров создаются на уровне модуля; профили — 2 261 строк
  (`base.yml` 1 044 / 68 ключей; AGENTS.md: «1274 lines, 38 keys»).

### 3.2 Infrastructure: матрица backend'ов

| Возможность | Реально | Каркас / отсутствует |
|---|---|---|
| SQL | PostgreSQL, SQLite (dev_light), MySQL, MSSQL, Oracle | **DB2 — отсутствует** (`core/config/db_drivers.py:109-114`: «не поддерживается»; `ibm_db` не объявлен) — при этом рекламируется в `AGENTS.md`, `docs/backends.md`, `ARCHITECTURE.md` |
| Cache | Redis, KeyDB (subclass), in-memory, tiered | **Memcached — реализован, зависимость `aiomcache` не объявлена** (lazy-import с `RuntimeError` при создании; `cache/backends/memcached.py:45-50`) |
| Storage | S3, MinIO, LocalFS | — |
| Messaging | Kafka, RabbitMQ, Redis Streams, NATS | — |
| Vector | Qdrant, Chroma (CVE-gate) | **FAISS — реализован, зависимость `faiss` не объявлена** (`ModuleNotFoundError` при первом обращении, `clients/storage/faiss.py:35`); `delete` не удаляет векторы (`:98-103`, A13) |
| Secrets | Vault (KV, PKI), env | Consul — только cert-store backend и источник конфига, не secrets-backend |
| Search | Elasticsearch | **OpenSearch — отсутствует** (одно упоминание в docstring `core/interfaces/search.py:17`) |
| Workflow | Temporal, LiteTemporal, PG runner | PG runner: `replay` → `NotImplementedError` |
| CDC | Debezium (consumer), polling, LISTEN/NOTIFY, logminer, PG logical | replay у polling/listen-notify — no-op |
| Notifications | email/SMTP, Telegram, webhook | Slack, SMS, Teams — self-declared scaffolds |
| Файлы | — | **SFTP/FTP**: код есть (`clients/transport/sftp.py`, `ftp.py`), `asyncssh`/`aioftp` не объявлены; `get_sftp_client` без потребителей в `src` |

Гигиена клиентов: пулы и таймауты БД заданы для всех СУБД
(`database/database/initializer.py:195-209`); все прямые `httpx.AsyncClient`
имеют явный таймаут. **Таймауты**: неограничены были у Consul (`timeout=None` в python-consul — cert-store backend
и `ConsulConfigStore`) и у команды `LISTEN` в asyncpg (connect ограничен 60 с) — FIXED
`e5792b389`. Поправка к первой редакции: Qdrant ограничен default qdrant-client 1.19.0 — 5 с
для REST и gRPC (`timeout=None` включает default, а не снимает его); подключение Mongo
ограничено default pymongo (connect 20 с, server selection 30 с), неограничены только
операции (`timeoutMS` не задан; `MongoSettings.timeout` описан как таймаут подключения и
нигде не передаётся — решение за владельцем, раздел 9.3); библиотечные default у hvac (30 с),
NATS (2 с), zeep (300 с); у MSSQL нет query timeout (ADR-0418). **Blocking I/O внутри async**:
синхронные чтения hvac в `async def` (`secrets/vault_backend.py`, `secrets/vault_client.py`,
`application/vault_refresher.py`), разбор WSDL через sync `zeep.Client` (`import_gateway/wsdl.py`) —
FIXED `5ec0a99f9`.

Дубли реализаций: два S3-клиента (`storage/s3.py` 696 строк и
`clients/storage/s3_pool/client.py` 626), три модуля ClickHouse, три цикла
ротации Vault, три Vault-бэкенда. В `infrastructure/resilience/` ≈1,9 тыс.
строк без импортёров (`snapshot_job`, `reconnection`, `region_routing`,
`distributed_rl_cluster`, `supervisor`) при заявлении «production-grade» в
`infrastructure/README.md:101`.

### 3.3 Entrypoints: протоколы

| Статус | Пакеты | Детали |
|---|---|---|
| Реальны (12) | api, soap, sse, websocket, webhook, express, filewatcher, stream, cdc (mgmt API), asyncapi (экспорт спецификации), grpc, mcp | gRPC: 5 ручных servicer'ов реальны, авто-часть — каркас; MCP: `http_enabled=False` в YAML-профилях (в `docker-compose.light.yml` включён по умолчанию), транспорт — Streamable-HTTP в stateless-режиме |
| Каркас (3) | graphql, mqtt, http3 | GraphQL: `Query`/`Mutation` не включены в схему (используются только тестами, `graphql/schema.py:134,197`), 4 типа без резолверов; MQTT: создаётся, но `start()` не вызывается; HTTP/3: opt-in extra |
| Не подключены (2) | email, scheduler | Функции без вызовов в `src` (`ImapMonitor.start()`, `register_scheduled_invocation()` — у последней есть только unit-тесты). Планирование при этом работает через `infrastructure/scheduler/` (`scheduler_manager.py:280-288`); входящая почта доступна только через `EmailSource` в секции `sources:`, которую не задаёт ни один профиль |

Единственный тест заявления «17 протоколов» (`test_17_protocols_smoke.py`)
проверяет импортируемость. `tests/e2e/test_action_six_protocols.py` вызывает
`dispatch_action(source=...)` напрямую — транспорт не задействован.

Авторегистрация одного action на несколько протоколов: REST `/api/v1/auto/*`,
SOAP WSDL и MCP-инструменты строятся из `ActionHandlerRegistry` (все
actions); GraphQL и gRPC — только для 24 CRUD-action. Дефекты gRPC-авточасти:
`CreateMany` → `<svc>.createmany` (зарегистрировано `create_many`) → UNIMPLEMENTED
(`grpc/auto_servicer.py:301-312`); `OrderKindService`/`UserService` (8 RPC) без
servicer; авто-прото объявляют `rpc CreateMany(UserSchemaIn)` — один объект для
массовой операции.

Три пути диспетчеризации с разными гарантиями: REST `ActionRouterBuilder`
вызывает сервисы напрямую и минует `_enforce_permissions`
(`api/generator/actions/__init__.py:270-327`); WS/SSE/Webhook/Express идут
через `DslService` (флаги шлюза выключены); SOAP/gRPC/GraphQL — через
`dispatch_action`. 12 роутеров защищены только глобальной аутентификацией
(`actions_inventory`, `agent_memory`, `ai_*`, `notebooks`, `rag`, `search`…).

Middleware: 35 классов, 32 в реестре (+4 сторонних = 36 в стеке), 2 мёртвых;
дублирование семейств: auth ×7, rate-limit ×6, audit ×4, masking ×2,
idempotency ×2. До Волны 1 в стеке было два сборщика HTTP-метрик с именем
`PrometheusMiddleware` (собственный в `infrastructure/application/monitoring.py:64`
и `starlette_exporter` в реестре) — каждый запрос инструментировался дважды;
дашборды используют имена метрик только собственного (`http_requests_total`).
Регистрация `starlette_exporter` удалена (A11, FIXED).

Поверхность REST: 289 статических маршрутов, 447 путей / 146 схем OpenAPI,
472 операции (472 защищены, 5 публичных), 85 тегов. Не смонтированы:
`api/mobile/` (1 437 строк), `api/versioning.py`.

### 3.4 DSL engine и builders — см. раздел 4.

### 3.5 Workflow

Реальны: Temporal-клиент (`workflow/temporal_client.py:126-156`), LiteTemporal
для dev (`WorkflowEnvironment.start_local`), компилятор workflow-DSL (14 типов
шагов, `extra="forbid"`), 18 шаблонов, best-practice процессоры (Continue-AsNew,
Claim Check, Worker Versioning, Compensate). PG runner — частично (нет replay);
движок по умолчанию выбирается фабрикой с запретом downgrade в prod
(`workflow/factory.py:157-190`). Ограничения Temporal (детерминизм, лимит
51 200 событий / 50 МБ истории) в проекте учтены процессорами — это
соответствует практике.

### 3.6 Services и AI-стек

Доменное правило «ядро domain-agnostic» соблюдено наполовину: entity-сервисы
вынесены в `extensions/core_entities` (в `services/` их больше нет), но клиенты
СКБ/DaData (`services/integrations/skb.py`, `dadata.py`), их настройки
(`core/config/external_apis/`), `core/enums/skb.py`, Protocols репозиториев
(`core/interfaces/repositories.py:97-121`), 6 доменных REST-роутеров и
доменные функции в `registers_domains.py` остались в ядре.

Мёртвый action: `tech.send_email` зарегистрирован на несуществующий
`TechService.send_email` — в рантайме
`AttributeError: 'TechService' object has no attribute 'send_email'`
(README перечисляет его в таблице actions). Рабочий путь — `notify.email`
(`services/ops/notification_hub.py:150`), но у него один получатель `to: str`,
тогда как `EmailSchema` передаёт список.

AI-стек: PydanticAI (типизированные агенты) + LiteLLM (шлюз) — реальны;
LangGraph — опционально (lazy, 2 файла); **импортов `langchain` и `langmem` — 0**
(README: «LangChain», «LangMem»). `services/ai` — 189 файлов, 28 подпакетов,
150 тестовых файлов; Presidio с 7 русскоязычными распознавателями PII;
fail-closed sandbox. 50 AI-флагов с противоречиями
(`features.ai.langmem_enabled=true` при удалённой библиотеке).

SDK: `src/backend/sdk` — 29 имён, 7 импортёров; параллельно существуют prelude
`extensions/__init__.py` (0 импортёров) и `core.api` (64 импортёра, de facto).

### 3.7 Plugin-система, routes, tools, CI, тесты

Plugin-система спроектирована строго (5 async-хуков, manifest `extra="forbid"`,
capability выделяется до import и отзывается при сбое, topo-sort зависимостей,
`trust_tier`), но **`v11.plugin_loader_enabled: false` в `base.yml:977`** и ни
в одном профиле не включён: действия `credit_pipeline.*`, `osint_agent.report`,
`jupyter.hub.run` не регистрируются; 2 из 7 маршрутов `routes/` зависят от этих
плагинов. Ресурсы extensions грузятся безусловно, поэтому CRUD работает. После
старта (профиль `dev_light`) в реестре 3 DSL-маршрута из 7 пакетов на диске.

Инженерная система:

- CI: 20 workflow, 7 обязательных (`release-gate.yml:100-108`). `ai-pr-review.yml`
  дважды прогоняет всё дерево тестов за 10 минут с `continue-on-error` и
  публикует фиксированный комментарий «All checks completed».
- Makefile: 273 таргет; **`make test` и `make service-schema` из README не
  существуют**; тесты запускаются через `unit-tests` / `unit-tests-grouped`;
  `make ci`, `make pr` и `pre-prod-check` («36/36 BLOCKING») не вызываются ни
  одним workflow.
- Tools: 75 check-скриптов; 27 достигаются из CI, 23 — только Make, 23 standalone-скрипта — нигде (ещё 3 подключены через `python -m`, `http_contract_app.py` — помощник)
  (среди них `check_feature_flag_debt`, `check_no_high_cardinality_metrics`,
  `check_routebuilder_mro`, `check_routes_capability_gate`,
  `coverage_per_layer_gate`).
- Тесты: 80 файлов вне CI (integration 52, smoke 13, tools 5, security 4, perf 2,
  property 2, workflow 2; chaos идёт отдельным workflow). 9 наборов `not_run`: 5 — «pre-existing
  failures outside CI scope (ADR-0453)» (property, security, smoke, tools, workflow), integration —
  живые сервисы, perf — pytest-benchmark, factories/fixtures — каталоги-помощники. У ADR-0453 нет
  даты пересмотра.
- Типизация: mypy с отключёнными `arg-type`, `assignment`, `union-attr`,
  `call-arg`, `no-untyped-def` (`pyproject.toml:878-889`), бюджет 12 ошибок;
  в `dsl/` 632 `# type: ignore` (420 `attr-defined`). ruff: только `E,F,W,I,S`,
  `E501` отключён. Мутационный порог — 22 %.

### 3.8 Frontend

71 страница (97 `.py` с подпапками), 13 499 строк в `pages/`, 413 тестов
(реестр страниц, импорт-смок, граница слоев). 70 из 71 имени файла — кириллица,
гейт коллизий имён для них работает в режиме warn-only
(`tools/checks/streamlit_pages.py:79-88`). Страницы DSL — 7 штук на 1 027 строк.

### 3.9 Config и feature flags

262 bool-флага в 24 модулях: 228 default=True, 33 False, 1 вычисляемый; у 167
(64 %) описание говорит «default-OFF», а код — `True`. Флаги сгруппированы по
спринтам, а не по доменам. Политика lifecycle описана на бумаге
(`docs/runbooks/feature-flag-rollout.md`, `tools/checks/feature_flag_registry.toml`), но в
реестре 125 из 127 владельцев — «TBD@bank.local», 122 срока истекли; гейт
`check_feature_flag_debt` не подключён; `check_feature_flags.py` (default-OFF) в CI
снимается только как `--help`-снапшот; цели `make audit-feature-flags` из runbook не существует. `.env.example` — 61 ключ;
`FEATURE_MULTI_TENANT_RATE_LIMIT_ENABLED` читается кодом, но отсутствует в
примере; `SENTRY*` нет. Две несовпадающие схемы `feature_flag` в `route.toml`
(`[route.feature_flag] name=` против `feature_flag = {enabled, gate}`).

### 3.10 Deploy и observability

Образ: multi-stage, base image и uv по digest, non-root, tini. **Не копируется
`routes/`** (`ops/compose/Dockerfile:71-75`) — V11-маршруты в контейнере не загружаются
(мягкий пропуск с логом info, `services/routes/loader.py:198-203`). `ai_policies/` тоже не
копируется, но в prod она и не читается: `PolicyResolver` строится с пустыми корнями
(`core/di/providers/ai.py:58,412`). `HEALTHCHECK` — TCP-connect, не HTTP.
`ruamel-yaml==0.19.1` ставится вручную: пакет есть в `uv.lock` (0.19.1), но объявлен только
в dev-группе (`pyproject.toml:749`), хотя импортируется в рантайме (`dsl/workflow/yaml_io.py`).
Helm: `tag: "1.0.0"` при отсутствии git-tag `v*`; 12 raw-манифестов дублируют
Helm. Compose: 8 файлов, 47 сервисов.

Observability: 10 OTel-инструментаций, Sentry с PII-scrub, structlog + GELF,
LangFuse (off по умолчанию), 96 имён метрик, 17 дашбордов в двух каталогах,
7 правил алертов, scrape-конфига Prometheus в репозитории нет; `/metrics`
публичен.

### 3.11 Documentation

1 131 `.md`; в навигации mkdocs 24 записи, **1 107 файлов (97,7 %) вне nav**;
7 файлов содержали Sphinx-директиву `{toctree}` (Sphinx удалён, mkdocs рендерил
её как literal-код; заменена в этом проходе — раздел 8.1). Три документа дают три разных статуса готовности; AGENTS.md и
CLAUDE.md цитируют самый старый («ГОТОВ К ПРОДУ С ОГОВОРКАМИ», 2026-09-11),
актуальный — `BLOCKED`. 15 групп противоречий перечислены в разделе 8.2.

## 4. Оценка DSL

### 4.1 Что есть

| Слой | Факт |
|---|---|
| Контракт процессора | `async def process(exchange, context) -> None` (`engine/processors/base.py:590`); классовые `side_effect`, `compensatable`, `required_capability`; хуков start/stop нет |
| Реестр | `@processor(name, *, namespace, spec_schema, output_schema, capabilities, replaces, version, tags)` — `dsl/registry/processor.py:293`; 94 использования (82 core, 11 infra, 1 ai), 0 в extensions |
| RouteBuilder | `dsl/builders/base/__init__.py:107`; 92 файла, 77 миксинов, >400 публичных методов (415–432 уникальных имени), 10 имён затенены между миксинами |
| YAML-маршрут | шаг = `{method: {params}}` либо `"method"`; имя должно быть публичным методом RouteBuilder (`yaml_loader/build.py:130-157`); вложенные параметры берутся из аннотаций сигнатур |
| Модель данных | `core/engine/exchange.py`: `Message[T]` (headers, body, data_kind SINGLE/BATCH/STREAM, watermark), `Exchange[T]` (meta, in/out, properties, status, error), `ExchangeStatus`: pending/processing/completed/failed |
| Ошибки | `exchange.fail()` + `exchange.stop()`; движок ловит `Exception`, пишет `_trace`, LIFO-финализаторы; `Exchange.error` — строка, без класса/кода |
| Workflow DSL | 14 типов шагов с дискриминатором `type:`, `extra="forbid"`, 18 шаблонов, `WorkflowBuilder` (24 метода) |
| Версионирование | `apiVersion` v0→v1→v2 с миграциями; `include:`/`extends:` за флагом; hot reload (`dsl/yaml_watcher.py`, `services/routes/hot_reloader.py`) |
| Тесты | 472 файла, 2 411 функций, round-trip тесты |

EIP (Hohpe/Woolf): именованные процессоры есть для 30 из 35 проверенных
семейств (Content-based/Dynamic Router, Routing Slip, Recipient List, Multicast,
Scatter-Gather, Splitter, Aggregator, Resequencer, Claim Check, Wire Tap, Dead
Letter, Retry/Redelivery, Circuit Breaker, Throttler, Idempotent Consumer,
Transactional Client, Process Manager, Composed Message Processor, Message
Translator, Correlation Identifier, Return Address, Message Expiration, Polling
Consumer, Durable Subscriber, Request-Reply, Pipes and Filters, Event Message).
Отсутствуют: Detour, Messaging Bridge, Competing Consumers, Test Message,
Control Bus.

### 4.2 Сильные стороны

1. **Выразительность** — 432 глагола шага и 30 семейств EIP; по покрытию EIP
   проект сопоставим с Camel и превосходит n8n/Logic Apps.
2. **Паритет декларативного и кода**: имя YAML-шага = метод builder'а, один
   whitelist, вложенные шаги материализуются из аннотаций — нет ручного
   дублирования списка.
3. **Единая модель ошибок** (`fail`/`stop`, `_trace`, финализаторы, deny-семантика
   по ADR).
4. **Безопасность в DSL**: per-step capability gate в движке
   (`execution_engine.py:251`), `[[route.capabilities]]` в `route.toml`, линтер-
   коды MISSING_CAPABILITY.
5. **Тестируемость**: `Exchange` — pydantic-модель, round-trip тесты.
6. **Версионирование и миграции** YAML-спек; semver `$id` у схем процессоров.
7. **Хуки наблюдаемости**: `ProcessorMiddleware.before/after`,
   `ExecutionTracer.subscribe`, per-step `_trace`, audit-emitter в `__init_subclass__`.

### 4.3 Пробелы

| Пробел | Факт | Последствие |
|---|---|---|
| Три inventories расходятся | 391 класс `*Processor` (381 имя), 94 `@processor`, >400 шагов builder'а; 10 имён классов продублированы; 153 класса наследуют `to_spec()`, возвращающую `None` (238 переопределяют) | нельзя ответить «сколько процессоров»; round-trip `Pipeline.to_dict/to_yaml` и кодогенерация для 153 процессоров теряют шаг |
| YAML без схемы | pydantic-модели маршрута нет; параметры проверяются только `TypeError` от `method(**params)` (`build.py:374-380`) | ошибка в параметре видна только при загрузке маршрута |
| Типизация | 161 метод builder'а возвращает `Any`; 77 миксинов → 420 `type: ignore[attr-defined]` | IDE/типы не помогают |
| Ошибки | `Exchange.error` — строка; `stop()` без `fail()` финализируется как `completed` | нельзя программно отличить причины |
| Обнаруживаемость | `click`/`rpa_click`, `print_pdf`/`rpa_pdf`; `AILlMMixin` (опечатка); `dsl/processors/` — shim-дерево рядом с `engine/processors/` | два имени для одного действия |
| Инструменты | VSCode-расширение нацелено на `.gd`/`.gds`, а не `.dsl.yaml`; LSP публикует диагностику, но нет `definition`; dry-run — имитация задержек, не выполнение (`engine/dry_run.py:102-143`) | визуальная разработка тонкая |
| Гейты не в CI | `dsl_complexity`, `check_routebuilder_mro`, `check_routes_capability_gate`, `check_dsl_processors_imports` | ограничения не действуют |
| Документация | 33 % методов builder'а упомянуты в docs; `do_try`, `throttle`, `split`, `resequence`, `wire_tap`, `dead_letter` — 0 примеров; `docs/dsl/index.md` называет несуществующие `invoke_llm`, `from_db` | пользователь узнаёт о шагах из исходников |
| Не используется | `@service_dsl` — 0 применений, 0 `service.toml`; `dsl/contracts/` не существует (реально `core/route_contract/`) | заявленный механизм мёртв |

## 5. Сравнение с интеграционными платформами

Обозначения: ✓ — есть; ~ — частично/каркас; ✗ — нет; «н/п» — не подтверждено по
первоисточнику на 2026-12-01. Столбец «gd» — результаты этого аудита.

| Возможность | gd | Apache Camel | WSO2 MI | MuleSoft | Boomi | n8n | Logic Apps | NiFi | Airflow | Temporal |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Модель авторинга | Python + YAML | Java/XML/YAML, Kamelets | XML + VS Code | XML flows + DataWeave | canvas | canvas + code | visual + JSON WDL | canvas + YAML | Python (YAML — AIP-85 exp.) | code |
| EIP / маршрутизация | ✓ 30/35 | ✓ эталон | ✓ mediators | ✓ | ~ | ~ | ~ | ✓ | ✗ | ✗ |
| SOAP / WSDL | ✓ | ✓ | ✓ | ✓ | ✓ | н/п | ~ | н/п | ✗ | ✗ |
| gRPC | ~ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | н/п | н/п | н/п |
| GraphQL | ~ | ✓ | ✓ | н/п | ✓ (EA) | н/п | ✗ | н/п | н/п | н/п |
| MQTT | ~ (не запускается) | ✓ | ✓ | ✗ | ✓ | ✓ | ✗ | н/п | ✗ | ✗ |
| Kafka / AMQP | ✓ | ✓ | н/п | н/п | н/п | н/п | ✓ | н/п | н/п | ✗ |
| AsyncAPI 3.x | ✓ (экспорт) | ✗ | н/п | н/п | ✗ | ✗ | ✗ | н/п | ✗ | ✗ |
| HTTP/3, WebTransport | ~ (opt-in) | ✗ | н/п | н/п | н/п | н/п | н/п | н/п | н/п | н/п |
| Durable workflows | ✓ Temporal + Lite | ✗ | н/п | н/п | н/п | ✗ | ✓ | н/п | ~ (DAG) | ✓ эталон |
| CDC | ✓ Debezium/polling/logminer | н/п | н/п | н/п | н/п | н/п | н/п | н/п | ✗ | ✗ |
| RPA (browser/desktop) | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| LLM/агенты в маршрутах | ✓ (59 AI-процессоров) | ✓ camel-ai | н/п | ✓ Agent Fabric | ✓ Agentstudio | ✓ AI Agent node | ✓ Foundry | ~ | ✓ Common AI Provider 1.0 | н/п |
| MCP | ✓ (FastMCP, off по умолчанию) | ✓ camel-mcp-server 4.22 | ✓ 4.7 | ✓ connector | ✓ MCP Server | ✓ trigger + client | ✓ GA | ✗ (JIRA open) | ✓ MCPHook | н/п |
| Multi-tenancy (RLS, квоты) | ✓ | н/п | н/п | н/п | н/п | н/п | н/п | н/п | н/п | н/п |
| Визуальный редактор | ~ (7 страниц) | н/п | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ~ | ~ |
| Лицензия | внутренний | Apache-2.0 | Apache-2.0 | проприетарная | проприетарная | Sustainable Use | проприетарная | Apache-2.0 | Apache-2.0 | MIT |
| Версия на 2026-12 | 0.20.0 | 4.23.0 / LTS 4.22.3 | 4.7.0 | runtime 4.13 Edge | monthly | 2.49.9 | SaaS | 2.13.0 | 3.4.0 | server 1.32.2 |

### 5.1 Позиционирование

- **Apache Camel** — ближайший аналог по модели (routes + EIP + компоненты) и
  главный ориентир по breadth: 408 компонентов против ≈25 реальных backend'ов
  и 69 «коннекторных» процессоров проекта; у Camel один каталог компонентов с
  генерируемой документацией и JSON-схемой на компонент, у проекта — три
  расходящихся inventories и 45 схем на >400 шагов.
- **WSO2 MI, MuleSoft, Boomi, Logic Apps** — «легковесный ESB / iPaaS» с
  визуальным дизайнером и управлением API. Проект сопоставим по перечню
  протоколов на бумаге, но GraphQL/gRPC-авточасть и визуальный редактор —
  каркас; API-менеджмента (политики на consumer, продуктовый каталог) нет.
- **n8n, Node-RED** — низкий порог, шаблоны, маркетплейс, MCP-trigger из коробки.
  У проекта MCP-сервер выключен по умолчанию, а ревизия протокола MCP
  2026-07-28 убрала сессии и `initialize` (stateless per-request) — поддерживаемую
  сервером ревизию нужно сверить с FastMCP-версией.
- **Airflow 3, Temporal** — оркестрация. Airflow 3 добавил DAG versioning,
  assets, Task SDK, HITL и Common AI Provider с `MCPHook`; Temporal остаётся
  эталоном durable execution. Процессоры Continue-AsNew/Claim Check в проекте —
  правильная реакция на ограничения Temporal.
- **NiFi** — dataflow с визуальным provenance; в проекте есть
  `LineageTrackerProcessor` и пакет `core/lineage_graph` без потребителей.
- **Рынок ESB сжимается**: Apache ServiceMix retired (март 2026, Attic),
  Red Hat Fuse post-EOL (ELS до 2027), WSO2 перешла в Choreo Labs; ни одна из
  рассмотренных платформ не поддерживает HTTP/3 и WebTransport.

### 5.2 Что перенять

| Откуда | Что | Кому в проекте |
|---|---|---|
| Camel | единый каталог компонентов с генерируемой документацией и схемой | `builders/step_catalog.py` → источник правды для `@processor`, схем и docs |
| Camel Kamelets | готовые шаблоны коннекторов «из коробки» | 19 YAML-blueprints + 7 пакетов `routes/` довести до библиотеки эталонных маршрутов |
| WSO2 MI / Mule | protocol-level connectors как универсальный слой | довести GraphQL/gRPC авто-часть до реального состояния либо объявить ручной |
| Airflow 3 | DAG versioning + обязательный набор гейтов | workflow-версионирование есть; гейты — подключить (раздел 7, п. 9) |
| Temporal | явные лимиты истории и Continue-AsNew | уже реализовано; задокументировать в `docs/workflows/` |
| n8n / Logic Apps | MCP trigger/client «из коробки», UX дизайнера | включить MCP хотя бы в staging; визуальный редактор — решение владельца |

### 5.3 Источники (проверены 2026-12-01)

- Apache Camel: <https://camel.apache.org/download/>, <https://camel.apache.org/blog/2026/08/camel-ai-tools-mcp-422/index.md>
- Spring Integration 7.2.0: <https://github.com/spring-projects/spring-integration/releases>
- WSO2 Micro Integrator 4.7.0: <https://github.com/wso2/micro-integrator/releases>
- Apache ServiceMix (retired): <https://attic.apache.org/projects/servicemix.html>
- Red Hat Fuse (EOL): <https://developers.redhat.com/products/red-hat-build-of-apache-camel/migrate-from-fuse>
- MuleSoft: <https://docs.mulesoft.com/release-notes/mule-runtime/lts-edge-release-cadence>, <https://docs.mulesoft.com/mcp-connector/latest>
- Dell Boomi: <https://help.boomi.com/docs/Atomsphere/Release_Notes/summary_oct_2026>
- n8n: <https://github.com/n8n-io/n8n/releases>, <https://github.com/n8n-io/n8n/blob/master/LICENSE.md>
- Azure Logic Apps (Build 2026): <https://techcommunity.microsoft.com/blog/integrationsonazureblog/whats-new-in-azure-logic-apps-at-microsoft-build-2026/4524685>
- Apache NiFi: <https://cwiki.apache.org/confluence/display/NIFI/Release+Notes>
- Apache Airflow: <https://airflow.apache.org/docs/apache-airflow/stable/release_notes.html>, <https://airflow.apache.org/blog/common-ai-provider/>, <https://airflow.apache.org/docs/apache-airflow-providers-common-ai/stable/hooks/mcp.html>
- Temporal: <https://github.com/temporalio/temporal/releases>, <https://docs.temporal.io/workflow-execution/limits.md>
- MCP (ревизия 2026-07-28): <https://modelcontextprotocol.io/specification/2026-07-28/changelog>
- AsyncAPI: <https://github.com/asyncapi/spec/releases>; CloudEvents: <https://github.com/cloudevents/spec>
- Kafka 4.4.0: <https://kafka.apache.org/blog>; Debezium 3.7.1: <https://debezium.io/releases/>

## 6. Реестр находок

Статусы: `FIXED` — исправлено коммитом с регресс-тестом; `CONFIRMED` —
подтверждено чтением кода или рантайм-пробой, правка требует решения; «н/п» —
не проверялось с реальным внешним сервисом.

| ID | Находка | Доказательство | Статус |
|---|---|---|---|
| A1 | Загрузчик плагинов выключен во всех профилях: 7 actions (`credit_pipeline.*` ×5, `osint_agent.report`, `jupyter.hub.run`) не регистрируются, маршруты `osint_agent` и `jupyter_hub_run` помечаются `missing_plugins`, capabilities плагинов не объявляются | `config_profiles/base.yml:977`; `lifecycle/plugin_loader.py:47-49`; `services/routes/loader.py:309-320`; риск включения — дублирование регистрации и перезапись `payload_model` (`artifacts/current_audit/CODE_AUDIT_2026-11-18.md:157`) | CONFIRMED |
| A2 | «17 протоколов»: 12 реальны, 3 каркас, 2 не подключены (сироты — на уровне функций) | раздел 3.3; `test_17_protocols_smoke.py` проверяет только импорт | CONFIRMED |
| A3 | DB2 и OpenSearch отсутствуют; Memcached, FAISS, SFTP/FTP реализованы без объявленных зависимостей | `core/config/db_drivers.py:109-114`; `pyproject.toml:1064-1077` (только mypy-ignore), `uv.lock` | CONFIRMED |
| A4 | `tech.send_email` → `AttributeError` в рантайме | `ActionHandlerRegistry.dispatch(ActionCommandSchema(action="tech.send_email"))` | частично FIXED `dad404966`, `21990f3d9`: action исполняется и честно отчитывает отказ, но доставки нет в поставляемой конфигурации — A26 |
| A5 | gRPC-авточасть: `CreateMany` → UNIMPLEMENTED; 2 сервиса без servicer; `rpc CreateMany(UserSchemaIn)` | `grpc/auto_servicer.py:301-312`, `grpc/grpc_server/server.py:118-122`, `grpc/protobuf/auto/users.proto:37` | частично FIXED `1c9b63d03` (имя RPC → snake_case до поиска action; мёртвый `servicer_fallback` удалён; методы без action пропускаются при регистрации). `rpc CreateMany(XSchemaIn)` передаёт один объект вместо списка — контракт proto за владельцем |
| A6 | GraphQL: `Query`/`Mutation` без декораторов, 4 типа без резолверов | `graphql/schema.py:134,197`, `graphql/types.py` | CONFIRMED |
| A7 | Три пути диспетчеризации; REST-builder минует `_enforce_permissions`; 12 роутеров — только глобальная аутентификация | `api/generator/actions/__init__.py:270-327`, `_action_bridge.py:31-36` | частично FIXED `6ed2b6acc`, `d9f19b335` (4 «голых» роутера получили guard; гейт видит guard уровня `APIRouter`). Три пути диспетчеризации и REST-builder без `_enforce_permissions` — за владельцем |
| A8 | Route-level auth подписок webhook не выполнялся | `webhook/handler.py:36-40` (до правки): неаутентифицированный POST → 200 | FIXED `191294f39` |
| A9 | Blocking I/O в async: hvac (`vault_backend.py:165-181`, `vault_client.py:281`, `vault_refresher.py:135,196`), zeep (`import_gateway/wsdl.py:34,80`) | чтение кода | FIXED `5ec0a99f9` |
| A10 | Без таймаутов: `hvac.Client` (4 файла), Qdrant, Consul, NATS, Mongo, asyncpg LISTEN; MSSQL — без query timeout | `clients/storage/qdrant.py:49`, `security/cert_store/backend_consul.py:70-72`, `database/database/initializer.py:425-427` | частично FIXED `e5792b389` (Consul — оба клиента, asyncpg LISTEN). Поправка: Qdrant ограничен default qdrant-client 1.19.0 (5 с); подключение Mongo ограничено default pymongo, таймаут операций (`timeoutMS`) — решение о значении за владельцем; hvac (30 с) и NATS (2 с) — библиотечные default |
| A11 | Два сборщика HTTP-метрик с именем `PrometheusMiddleware` — каждый запрос инструментируется дважды | рантайм: 2 экземпляра в `app.user_middleware`; `monitoring.py:180`, `setup_middlewares.py:310-315` | FIXED `57639c1a6` |
| A12 | Гейт сложности DSL считал несуществующие `try_catch`/`try`/`catch` | `tools/checks/dsl_complexity.py:51-65` (до правки) | FIXED `4d8ee0f52` |
| A13 | `FAISSVectorStore.delete` не удаляет векторы из индекса | `clients/storage/faiss.py:98-103` | CONFIRMED |
| A14 | Образ Docker не содержит `routes/` (маршруты не загружаются); `ruamel-yaml` объявлен только в dev-группе и ставится вручную; HEALTHCHECK — TCP | `ops/compose/Dockerfile:69,71-75,109-113,120`; `pyproject.toml:749`; `uv.lock:9054` | CONFIRMED |
| A15 | `make test` отсутствует; AGENTS.md предписывает `make lint && make type-check && make test` | `make/pipelines.mk:40-45` (есть только `unit-tests*`) | CONFIRMED |
| A16 | 80 тестовых файлов вне CI; 9 наборов `not_run` (5 — «pre-existing failures», без даты пересмотра) | `tools/run_coverage_grouped.sh:65-74`, `config/test_suites.yml`, `docs/adr/0453-grouped-coverage-run.md` | CONFIRMED |
| A17 | 23 standalone check-скрипта не подключены; `ai-pr-review.yml` — два полных прогона с `continue-on-error` и фиксированный комментарий | `.github/workflows/ai-pr-review.yml:46,74-96` | CONFIRMED |
| A18 | Линтер слоёв пропускает 87 cross-layer импортов core по имени файла | `tools/check_layers.py:455-463` | FIXED `894940de1`. Поправка: 58 импортов в 23 файлах (не 87); ещё 7 импортов core идут по явному списку `CORE_LAZY_PROXY_EXCEPTIONS` |
| A19 | 42 пакета core без потребителей (15 434 строки) | AST-подсчёт импортёров | CONFIRMED |
| A20 | Feature flags: 262, 87 % default=True, 167 описаний противоречат коду; lifecycle-реестр с заглушками владельцев и истёкшими сроками | `core/config/features/*`, `tools/checks/feature_flag_registry.toml` | CONFIRMED |
| A21 | Документация: статус готовности, пути, счётчики, «LangChain», Sphinx-директивы, 1107 файлов вне nav | раздел 8.2 | часть FIXED (раздел 8) |
| A22 | `/ws/invocations`: docstring обещает auth до `accept()`, код делает `accept()` → auth → `close(1008)`; `/ws` — отказ до accept (HTTP 403) | `ws_invocations.py:60-77`, `ws_handler.py:255-263` | docstring и комментарий приведены к коду `eefcec2e0`; поведение не менялось (расхождение, не уязвимость) |
| A23 | MCP: в YAML-профилях выключен, в light-compose включён; транспорт — Streamable-HTTP stateless (`stateless_http=True`), без session-id и без SSE; установленный SDK `mcp` 1.30.0 поддерживает ревизию до 2025-11-25 (FastMCP 3.4.11); docstring `http_server.py:3` всё ещё говорит «HTTP/SSE» | `entrypoints/mcp/http_server.py:50-51`, `uv.lock:2404,5454` | CONFIRMED |
| A24 | 4 роутера (`rag_ingest`, `agent_memory`, `notebooks`, `search`) — «голые» `APIRouter()` без auth-guard: только глобальная аутентификация; нарушает правило V7 (`CLAUDE.md:224`) и контракт `tools/check_auth_coverage.py`, который не видит маршруты, построенные через builder | `entrypoints/api/v1/endpoints/{rag_ingest.py:23,agent_memory.py:166,notebooks.py:180,search.py:278}` | FIXED `6ed2b6acc` (guard), `d9f19b335` (гейт); по ревью — ещё 2 роутера инвентаря (`plugin_inventory.py`), `067c05b9a` |
| A25 | Гейт сложности DSL (после `4d8ee0f52`) не считает вложенные ключи `switch`/`cases`/`default`, `fallback_processors`, `tap_processors`, `request_info_processors`, `variant_a`/`variant_b`, `branches` как list-of-lists; предсуществующий двойной счёт `choice` в цикломатике | `tools/checks/dsl_complexity.py:129-145`; аннотации — `yaml_loader/build.py:218-237` | FIXED `beaf6ba23` |
| A26 | Шлюз уведомлений в поставляемой конфигурации ничего не отправляет: реестр шаблонов пуст (0 регистраций в `src`, каталог `resources/templates/notifications` отсутствует), адаптер канала `email` не реализован (только slack/sms/teams/webhook). `NotificationGateway.send` падает на рендеринге ключа `legacy:<channel>:<slug>` → `failed`. Затронуты все потребители `NotificationHub` (8 action `notify.*`, `scheduled_reports`, `anomaly_detector`) и `tech.send_email` | рантайм-проба: `get_template_registry().keys() == []`, `hub.email(...) → {"status": "failed"}`; `infrastructure/notifications/gateway.py:195-204`, `templates.py:155`, `adapters/` | CONFIRMED (найдено повторным ревью Волны 1) |

## 7. Предложения

Принцип: каждое предложение закрывает подтверждённую находку; «улучшений
ради улучшений» нет. Оценка размера: S — до дня, M — до недели, L — спринт.

Исполнено в Волне 1 (раздел 9): предложения 6, 8, 12, 24; частично — 4
(`tech.send_email`), 5 (hvac/zeep, Consul, asyncpg LISTEN), 7 (маппинг RPC → action).

### P0 — «заявленное = работающее» (истина в интерфейсах)

| № | Что | Почему | Размер |
|---|---|---|---|
| 1 | Решить судьбу загрузчика плагинов: включить `v11.plugin_loader_enabled` хотя бы в `staging` и прогнать lifecycle 12 манифестов, либо убрать заявление о plugin-системе из README/AGENTS.md | A1: строгий контракт написан, но не работает ни в одном профиле | M |
| 2 | Привести «17 протоколов» к факту: в README — таблица «реально / каркас / сирота»; сироты email/scheduler либо подключить, либо удалить; MQTT — запускать в lifespan или удалить | A2 | S (документы) / M (код) |
| 3 | Backend'ы без объявленных зависимостей (DB2, OpenSearch отсутствуют; Memcached, FAISS, SFTP/FTP): объявить extras в `pyproject` (решение владельца по lock-файлу) либо пометить «не поддерживается / нужен extra» в docs и добавить fail-fast по образцу `db_drivers.ensure_driver_available` | A3, A13 | S |
| 4 | Убрать мёртвые поверхности: `tech.send_email` (перенаправить на `notify.email` либо удалить вместе с `SystemService.send_email` и стабом `/tech/send-email`), `api/mobile/`, `api/versioning.py`, GraphQL-схему без резолверов | A4, A6 | S–M |
| 5 | Перевести синхронные вызовы hvac/zeep в async-путях на `asyncio.to_thread` (с блокировкой на клиент) и задать таймауты Vault/Qdrant/Consul/NATS/Mongo | A9, A10 — нарушают правило проекта «никаких blocking I/O в async» | M |
| 6 | Один сборщик HTTP-метрик (дашборды используют собственный: `http_requests_total`) | A11 | S |
| 7 | gRPC: пересобрать авто-прото (`CreateMany` со списком, `Get` с id), добавить servicer'ы `OrderKindService`/`UserService` — либо объявить gRPC «ручной, 3 сервиса» | A5 | M |
| 8 | Явный auth-guard (router-level `require_auth([API_KEY, JWT])`) для 4 роутеров без него — требование V7 | A24 | S |

### P1 — чтобы гарантии проверялись автоматически

| № | Что | Почему | Размер |
|---|---|---|---|
| 9 | Подключить незадействованные гейты в `lint.yml`/`test.yml`: `check_feature_flag_debt`, `check_no_high_cardinality_metrics`, `check_routebuilder_mro`, `check_routes_capability_gate`, `check_dsl_processors_imports`, `coverage_per_layer_gate`, `dsl_complexity`; `pre-prod-check` — в ночной workflow | A17 | S |
| 10 | Разобрать 80 файлов вне CI: починить или удалить (ADR-0453 называет их «pre-existing failures») — интеграционные и security-тесты не должны быть выключены | A16 | M–L |
| 11 | `ai-pr-review.yml`: убрать повторный полный прогон тестов и фиксированный комментарий, оставить только ревью-задачу | A17 | S |
| 12 | Линтер слоёв: заменить исключения по имени файла (`*facade*`, `core/api/*`) на явный список модулей с ratchet на 58 импортов (в первой редакции — 87) | A18 | S |
| 13 | Feature flags: lifecycle (owner, expiry, sunset), сгруппировать по доменам, исправить 168 описаний; инструмент уже есть | A20 | M |
| 14 | 42 пакета core без потребителей — архивировать либо подключить (начать с 7-модульных «cockpits» на 1 тест) | A19 | M |
| 15 | Образ: добавить `routes/` и `ai_policies/` (или убрать их из репозитория), `ruamel-yaml` в `[project].dependencies`, HEALTHCHECK на `/health/live`, Helm tag из `image.yml` | A14 | S |
| 16 | Единый каталог DSL: `step_catalog.py` как источник правды для `@processor`, JSON-схем (45 на >400 шагов) и документации; `to_spec()` для 151 процессора | раздел 4.3 | M–L |
| 17 | Pydantic-схема YAML-маршрута вместо проверки `TypeError`'ом | раздел 4.3 | M |
| 18 | Дособрать доменное разделение: клиенты СКБ/DaData, настройки, enum'ы, доменные роутеры — в `extensions/` (продолжить ADR-0457) | раздел 3.6 | L |

### P2 — долговременная гигиена

| № | Что | Почему | Размер |
|---|---|---|---|
| 19 | Навигация mkdocs для 1 107 файлов вне nav (минимум — индексы `roadmap`, `audit`, `retros`, `adr`); перегенерировать `adr/INDEX.md` (241 запись на 418 ADR). Sphinx-директивы `{toctree}` уже заменены (раздел 8.1) | A21 | S |
| 20 | mypy: включать обратно отключённые коды (`arg-type`, `assignment`, `union-attr`, `call-arg`) по одному пакету с бюджетом; уменьшать 632 `type: ignore` в `dsl/` | раздел 3.7 | L |
| 21 | Один публичный фасад расширений: `core.api` (64 импортёра) вместо трёх (`sdk`, prelude, `core.api`) | раздел 3.6 | M |
| 22 | MCP: обновить SDK (решение владельца по lock-файлу): установленный `mcp` 1.30.0 поддерживает ревизию протокола до 2025-11-25, спецификация тем временем перешла на 2026-07-28 (stateless-модель уже соблюдается); исправить docstring `http_server.py:3` («HTTP/SSE») | A23 | S |
| 23 | Наблюдаемость: правила алертов (сейчас 7), scrape-конфиг, дашборды в одном каталоге, `/metrics` за аутентификацией | раздел 3.10 | S |
| 24 | `/ws/invocations`: привести порядок `accept`/auth к `/ws` либо исправить docstring | A22 | S |

## 8. Актуализация документации в этом проходе

### 8.1 Что изменено

| Файл | Правки |
|---|---|
| `README.md` | перегенерирован блок «Текущие метрики» (`generate_current_metrics.py --write`); «LangChain / LangMem» → PydanticAI + LiteLLM (+ LangGraph как опция); счётчики (процессоры, файлы тестов, утилиты, страницы); `make test` → `make unit-tests`; убран несуществующий `service-schema`; путь `commands/setup.py` → `commands/setup/`; статус готовности — `BLOCKED` со ссылкой на журнал и на этот отчёт |
| `ARCHITECTURE.md` | дата синхронизации; счётчики процессоров/actions/ADR/middleware/тестов; Sphinx → mkdocs; allowlist слоёв (0 активных правил); исправлены 8 путей в «Single source of truth»; раздел CDC приведён к коду; путь RouteBuilder; ссылка на отчёт |
| `AGENTS.md`, `CLAUDE.md` | фактические статус готовности, пути (`PERF_REPORT_P.md`, `dsl/builders/base/`), счётчики (протоколы, blueprints, настройки, страницы), `make test` → `make unit-tests` |
| `docs/architecture/canonical-module-map.md` | дата; `main.py` — не 1 строка |
| `docs/analysis/index.md` | добавлен этот отчёт |
| 7 индексов mkdocs (`docs/index.md`, `architecture/`, `how-to/`, `explanation/`, `tutorials/`, `reference/`, `reference/schemas/`) | Sphinx-директива `{toctree}` заменена на markdown-списки; исправлены ссылки на `*.schema.json` |
| `docs/architecture/canonical-module-map.md`, `docs/architecture/index.md` | дата актуализации; `main.py` — не 1 строка |
| `tests/unit/infrastructure/cdc/test_cdc_status_docs_s7w2.py`, `tests/unit/docs/test_workflow_docs_cluster_e.py` | тесты, прикалывавшие устаревшие значения документации, приведены к факту: CDC polling/listen-notify — `**implemented**` (ADR-0384, как говорит docstring самого тест-модуля и код); индексы проверяются на markdown-список ссылок, а не на Presence строки `toctree` |
| `CONTRIBUTING.md` | ссылки `PLAN.md` → `docs/PROJECT_PLAN.md`; несуществующие планы убраны; отсутствующий `LICENSE` отражён как факт; пример «как добавить DSL processor» переписан под реальный контракт (`process(exchange, context)`, `@processor`, шаг YAML без `type:`) и проверен исполнением |

### 8.2 Исправленные противоречия (по убыванию влияния)

1. Статус готовности: «ГОТОВ К ПРОДУ С ОГОВОРКАМИ» (2026-09-11) → `BLOCKED`
   (журнал ready-check, 2026-12-01).
2. Путь RouteBuilder `dsl/route/builder/` не существует → `dsl/builders/base/__init__.py`.
3. «docs/ — Sphinx» → mkdocs (Sphinx удалён).
4. Процессоры: «50+» и «~318» → 391 определение класса / 381 имя.
5. Тесты: «17412; 72 %» и «1451 files» → 26 192 собранных, 2 595 `.py`.
6. ADR: «252» → 421 файл.
7. Снимок метрик README был сделан на коммите вне истории master.
8. Actions: 124 (статически) и 132 (после `create_app()`).
9. Middleware: «40 файлов / 30 классов» → 35 классов, 36 в стеке (после удаления дублирующего сборщика метрик).
10. AI: «LangChain / LangMem» → PydanticAI + LiteLLM.
11. Allowlist слоёв: «42 строки / 37 правил» → 0 активных на момент фактчека; после Волны 1 — 58 явных записей импортов фасадов (раздел 9).
12. Streamlit: «36+» / «69/95» → 71 / 97.
13. Blueprints: «10 patterns» → 19 YAML + 8 макросов; протоколы «14+» → 17 пакетов.
14. Битые пути: `PLAN.md`, `docs/roadmap/PERF_REPORT_P.md`, `tools/checks/check_layers.py`, `infrastructure/resilience/{breaker,retry}.py`, `core/auth.py`, `dsl/hot_reload.py`, `clients/external/cdc.py`.
15. Команда `make test` (её нет) → `make unit-tests`.

### 8.3 Сознательно не изменено

- `CHANGELOG.md` и датированные снимки (`docs/audit`, `docs/retros`, `docs/roadmap`) —
  это исторические документы.
- Слои L1–L10 в `ARCHITECTURE.md`: оценки 2026-05-21 оставлены как исторические,
  рядом проставлена ссылка на шкалу этого отчёта.
- Код: на момент этого прохода все находки раздела 6, кроме A8 и A12, требовали решения владельца; исполненное позже — раздел 9.

## 9. Ход исполнения (Волны 0–1, 2026-12-01)

Волна 0 — поправки к этому отчёту по итогам фактчека (`96e08b7c6`, `master`).
Волна 1 — малые правки безопасности и корректности: каждый пункт — отдельный
атомарный коммит с тестом «красный → зелёный»; ветка `fix/evidence-wave-1` на
базе `96e08b7c6`. Удалений, переименований, новых зависимостей и правок
lock-файла нет.

### 9.1 Что сделано

| Пункт | Коммит | Результат | Находки |
|---|---|---|---|
| 1.5 Один сборщик HTTP-метрик | `57639c1a6` | регистрация `starlette_exporter.PrometheusMiddleware` удалена; в стеке ровно один сборщик (`infrastructure/application/monitoring.py`); `tests/unit/infrastructure/application/test_prometheus_single_collector.py` | A11 |
| 1.9 WebSocket | `eefcec2e0` | docstring `/ws/invocations` и комментарий `/ws` описывают фактический порядок: accept → auth → `close(1008)` против HTTP 403 до accept на `/ws`; по ревью — docstring модуля и обработчика `/ws` приведены к коду (`08cddf012`) | A22 |
| 1.6 gRPC auto-servicer | `1c9b63d03` | имя RPC переводится в snake_case до поиска action (`CreateMany` → `create_many`); мёртвый параметр `servicer_fallback` удалён; методы без зарегистрированного action пропускаются при регистрации с одним warning на домен вместо UNIMPLEMENTED на каждом вызове; тесты маппинга (7 случаев), диспетчеризации и регистрации; по ревью — round-trip имя action → RPC → action для всех зарегистрированных action (`fa51678b9`) | A5 (частично) |
| 1.7 Гейт сложности DSL | `beaf6ba23` | считаются `switch/cases/default`, `fallback/tap/request_info_processors`, `variant_a/b`, `branches` (в том числе list-of-lists), `forward`/`compensate`; двойной счёт `choice` в цикломатике устранён; на `routes/` и blueprints — 0 нарушений; по ревью — запись saga не считается шагом, `agent_branch`/`agent_loop`/`feature_flag_branch` — ветвления (`65f64c3c9`) | A12, A25 |
| 1.1 Auth-guard | `6ed2b6acc`, `d9f19b335` | `require_auth([API_KEY, JWT])` на уровне `APIRouter` для 4 роутеров (по ревью — ещё 2 роутера инвентаря V11, `067c05b9a`); `check_auth_coverage.py` распознаёт guard уровня роутера, в том числе через константу модуля — находки в дереве 103 → 18 | A7 (частично), A24 |
| 1.2 `tech.send_email` | `dad404966` | `TechService.send_email` через `NotificationHub`: по письму на получателя, ошибка одного адреса не отменяет остальные; REST `/tech/send-email` остался event-only; по ревью — отказ считается по статусу ответа, а не по исключению (`21990f3d9`); доставки в поставке нет — A26 | A4 (частично) |
| 1.3 Blocking I/O | `5ec0a99f9` | сетевые вызовы hvac (`read_secret_version`/`read_secret_metadata`, `is_authenticated`) и `zeep.Client(wsdl)` уходят в `asyncio.to_thread`; чтения `VaultBackend` сериализованы `asyncio.Lock` (форма `vault_secrets.get_secret`) | A9 |
| 1.4 Таймауты | `e5792b389` | `ConsulCertBackend` — timeout 10 с; `ConsulConfigStore` — 40 с (один на все запросы, больше `wait=30s` long-poll `watch`); asyncpg LISTEN — `command_timeout` 30 с | A10 (частично) |
| 1.8 Линтер слоёв | `894940de1` | исключения по имени файла удалены; 58 импортов (23 файла) записаны явно в `tools/check_layers_allowlist.txt`; гейт падает и на новый импорт в фасаде, и на stale-запись | A18 |

### 9.2 Отклонения от согласованного плана и почему

1. **Qdrant не менялся.** План исходил из «`timeout=None` = неограниченно». По
   исходникам qdrant-client 1.19.0 `timeout=None` включает default: 5 с для REST
   (`httpx` без явного timeout) и 5 с для gRPC (`DEFAULT_GRPC_TIMEOUT`).
2. **Mongo не менялся.** План предлагал `timeoutMS=settings.mongo.timeout`.
   `MongoSettings.timeout` (`core/config/mongo.py:88`) описан как «время ожидания
   подключения», а `timeoutMS` в pymongo — таймаут всех операций на клиенте (CSOT):
   при 5000 мс из `config_profiles/base.yml` он уронил бы легитимно долгие
   `aggregate`, `insert_many`, `createIndexes`. Подключение и так ограничено default
   pymongo (connect 20 с, server selection 30 с); неограничены только операции.
3. **Consul — два клиента вместо одного.** Тот же дефект найден во втором месте —
   `ConsulConfigStore` (`core/config/consul_config.py`). python-consul применяет один
   timeout ко всем запросам, поэтому для него значение обязано быть больше `wait`
   blocking-query, иначе hot-reload обрывался бы `ReadTimeout` каждые N секунд.
4. **Линтер слоёв — 58 записей, не 86.** Число 86/87 получено другой методикой; на
   уровне самого гейта исключения по имени файла покрывали 58 импортов в 23 файлах
   (core → infrastructure 23, dsl 20, services 14, schemas 1). Ещё 7 импортов core
   идут по явному списку `CORE_LAZY_PROXY_EXCEPTIONS` — их план не затрагивал.
5. **Записи фасадов лежат в allowlist («долг»), а не в контракте.** ADR-0348
   закрепляет класс «контракт» за `services → dsl` (проверяется тестом
   `test_contract_entries_are_layered_facades`). Фасады core и composition root —
   осознанные зависимости, но отдельного класса для них нет; сводка гейта теперь
   `debt: 58 legacy; contract: 3`.
6. **REST `/tech/send-email` остался event-only.** Синхронная отправка плюс событие
   дублировали бы письмо; action `tech.send_email` и DSL-шаблоны работают через
   `NotificationHub`.
7. **hvac: в поток уходят только сетевые вызовы.** Конструктор `hvac.Client` и setter
   `token` в hvac 2.4.0 сети не трогают.
8. **`/ws/invocations` — только документирование** (вариант по умолчанию): поведение
   не менялось.
9. **`tech.send_email` не доставляет почту в поставляемой конфигурации.** План исходил
   из того, что `NotificationHub.email` отправляет. Повторное ревью проверило путь:
   шлюз требует зарегистрированный шаблон, в поставке их нет, и адаптера `email` у
   шлюза нет вовсе — каждая отправка завершается `failed` до транспорта. Метод больше
   не падает и честно возвращает `sent=0, failed=N`; статус A4 понижен до «частично»,
   путь доставки — решение владельца (9.3). Новый канал доставки без согласования
   не строился.

### 9.3 Что осталось за владельцем

- **A10, Mongo — таймаут операций.** Варианты: A — `connectTimeoutMS=MongoSettings.timeout`
  (честно к описанию настройки; эффективный connect 20 с → 5 с); B — CSOT `timeoutMS` со
  значением, согласованным по самым долгим операциям; C — оставить default и убрать
  мёртвую настройку.
- **A5:** `rpc CreateMany(XSchemaIn)` передаёт один объект вместо списка — контракт
  proto; пересборка авто-прото.
- **A7:** три пути диспетчеризации; REST-builder минует `_enforce_permissions`;
  остаток `check_auth_coverage.py` — 18 находок в его поле зрения (auth/health/asyncapi
  публичны by design и ждут `--public-prefix`; `hitl.py` использует `require_permission`,
  которого нет в списке имён гейта; `rag.py` `POST /upload`).
- **A24, слепые зоны гейта.** `check_auth_coverage.py` видит только роутеры с именем
  `router`/`app` и только декораторы `@router.<method>`. Вне поля зрения: `mobile_router`
  (`api/mobile/router.py`, 7 маршрутов, не смонтирован — сирота; auth/login, auth/refresh
  и health публичны, остальные проверяют токен внутри обработчика), `storage_router`
  (`files.py`, смонтирован на `/storage`, каждый маршрут guarded через
  `common_dependencies` — `require_api_key` + rate limiter; проверено вручную), маршруты,
  добавленные через `add_api_route`/`ActionRouterBuilder`. Обобщить гейт (любое имя,
  привязанное к `APIRouter(...)`, алиасы импорта) — вместе с его подключением в CI (Волна 2).
- **A26 — путь доставки уведомлений.** Варианты: A — `tech.send_email` через SMTP-коннектор
  `smtp_main` (`get_smtp_client_provider()`, ≈10 строк + тест): работает сразу, но в обход
  шлюза (ADR-023); B — починить шлюз для всех потребителей: passthrough-шаблоны для
  `legacy:*` + email-адаптер поверх SMTP-коннектора (закрывает `notify.*`,
  `scheduled_reports`, `anomaly_detector`); C — оставить как есть (честный `failed`) и
  объявить уведомления нерабочими. Рекомендация: B — устраняет класс целиком; A — как
  быстрый шаг, если A4 нужен раньше B.
- **DSL-шаблоны `tech.send_email`** (`dsl/templates_library.py`) пишут статический
  «Notification sent» независимо от результата; ветвления по `failed` нет.
- **A8-оговорка:** с `191294f39` держатели только EXPRESS_JWT не имеют доступа к
  подпискам webhook (как SOAP/SSE).
- **A10, MSSQL:** query timeout (ADR-0418).
- **A18-классификация:** вынести импорты фасадов из «долга» в отдельный класс
  (поправка к ADR-0348) либо оставить в allowlist.
- **Предсуществующие падения:** `tests/unit/cycle_25_batch3_architecture.py::TestLayerCheckAllowlist`
  — 2 теста падают на `master` так же (системный `python3` 3.12 вместо интерпретатора
  проекта; нижняя граница «≥ 100 записей» противоречит закону «allowlist только
  уменьшается», закреплённому в `tests/unit/test_layer_violations_count.py`).

### 9.4 Независимое ревью Волны 1

Read-only ревью диапазона `96e08b7c6..d3a12bf96` независимым агентом:
`MAJOR=1, MINOR=9`. Все десять находок закрыты отдельными коммитами; условие
слияния (MAJOR = 0) — после повторного ревью.

| Находка ревью | Уровень | Правка |
|---|---|---|
| `tech.send_email`: `NotificationHub.email` не бросает, отказ приходит статусом `error`/`failed`/`dlq` — `failed` был недостижим, тест закреплял несуществующее поведение | MAJOR | `21990f3d9`: отправлен ⟺ `status == "sent"` (конвенция `express_broadcast`); тест с реальным hub и fake-шлюзом (`status="failed"`) |
| Гейт сложности DSL считал запись saga шагом (`saga_with_compensation`: 11 вместо 8); `agent_branch`/`agent_loop`/`feature_flag_branch` не были ветвлениями | MINOR | `65f64c3c9` |
| Docstring `/ws` (модуль, `_authenticate_handshake`, обработчик) всё ещё обещал 1008 | MINOR | `08cddf012` |
| `ObservabilityMiddleware`: комментарии описывали `PrometheusMiddleware` как «в стеке»; `_emit_prometheus` — no-op | MINOR | `08cddf012` |
| `test_tech_send_email`: `register_action_handlers()` без save/restore глобального реестра | MINOR | `21990f3d9` (fixture по конвенции ADR-0404) |
| `VaultBackend._read`: при отмене задачи lock отпускается до конца потока | MINOR | `9b7600013` — комментарий `ponytail` с пределом (таймаут hvac 30 с) и путём апгрейда; та же форма у эталона `vault_secrets.get_secret` |
| Сдвиг строки `vault_client.py` пачкал tracked baseline метрик | MINOR | `c19d7ce31` (337 → 342; N16 — тест переписывает настоящий baseline — остаётся) |
| `plugins_router`/`routes_router` без guard, гейт их не видит | MINOR | `067c05b9a` (guard) + тест; слепые зоны гейта — раздел 9.3 |
| `_rpc_to_action_suffix` не гарантированная инверсия `_verb_to_rpc_name` | MINOR | `fa51678b9`: round-trip тест на всех зарегистрированных action (124, 0 необратимых); допущение — в docstring |
| Отчёт: «7 тестов `_make_dispatch_behavior`» | MINOR | исправлено в 9.1 |

Проверено ревью без замечаний: порядок регистрации action до `register_auto_servicers`;
`command_timeout` asyncpg не трогает ожидание нотификаций; python-consul передаёт `timeout`
в `requests`, 40 с > `wait=30s`; deadlock и ре-вход в lock отсутствуют; конструктор
`hvac.Client` сети не трогает; у всех новых регресс-тестов есть «зубы»; слои — 0 новых;
числа в отчёте совпали с кодом (18 находок auth-гейта, 58 записей, 30 файлов DSL без
нарушений).

Повторное ревью правок (`d3a12bf96..269033fc1`): `MAJOR=0, MINOR=3` — все десять
находок закрыты; три doc-расхождения (абзацы S163 в docstring `/ws`, module-docstring
гейта DSL, `GET /health` в `mobile_router` публичен) исправлены в `7951da225` и этом
разделе. Вне вердикта повторное ревью проверило путь доставки `NotificationHub.email`
и нашло A26 — код пути доставки не менялся, статус A4 понижен до «частично».
