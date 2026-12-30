# AGENTS.md — gd_integration_tools (для Kimi Code CLI)

> Краткий summary для Kimi Code. **Полный контекст проекта — в `CLAUDE.md`**
> (V22; план — `docs/PROJECT_PLAN.md`, файла `PLAN.md` в корне нет). Этот файл — точка входа;
> при неоднозначности читай `CLAUDE.md` через `Read`.

---

## Проект

`gd_integration_tools` — **универсальное domain-agnostic ядро** интеграционной
шины на Python 3.14+ (Apache-Camel- и Airflow-style). Внутренний продукт банка.

Ключевые возможности:
- DSL: YAML + Python builder (Camel-style fluent);
- Workflow / orchestration: Temporal (default) + LiteTemporalBackend (dev_light);
- Multi-protocol auto-registration: один handler → REST + SOAP + XML + gRPC +
  GraphQL + MQ + WS + SSE + MCP + MQTT;
- Multi-backend gateways: PG↔Oracle↔MSSQL↔MySQL (DB2 не поддерживается); Redis↔KeyDB;
  S3↔MinIO↔LocalFS; Kafka↔RabbitMQ↔Redis Streams↔NATS;
- RPA, CDC, file-watcher, webhook source/sink;
- AI/RAG/agents с MCP-сервером (FastMCP) и AI Safety (workspace isolation);
- Multi-tenancy (TenantContext + per-tenant SLO/quotas);
- Developer portal на Streamlit (71 страница).

**Бизнес-логика — только в `extensions/<name>/`**, ядро domain-agnostic.

**80% декларативно (YAML/TOML) / 20% Python** — через `call_function('module:fn')`
без обёрток в Action.

---

## Текущая фаза

**Закрытие блокеров (2026-12-30)**: исправлены и проверены на реальном
стеке (PostgreSQL/Redis/RabbitMQ, RLS-слушатель включён) шесть блокеров —
F-02/F-25 (RLS-слушатель: `text()` вместо `exec_driver_sql` с `%s`),
F-03 (bootstrap-admin), F-06 (advisory-ключ аудита в int64),
F-24 (хеширование пароля в службе пользователей), F-23 (вид заказа по `id`,
`unique()` на joined-коллекциях, подгрузка связей после сохранения).
Сквозная верификация: вход, первый администратор, user/create + вход
созданным, order create/update с файлами. Доказательства и коммиты —
`docs/analysis/2026-12-30-blocker-fixes.md`.

**Открыто (решения за владельцем)**: F-01 (старт в чистом окружении),
F-04, F-05 (тенант в JWT), F-07…F-22, F-26…F-30 и решения 1–17 из
`docs/analysis/2026-12-24-functional-readiness.md` и
`docs/analysis/2026-12-25-functional-readiness-recheck.md` — правки
только после выбора вариантов.

**Повторная проверка (2026-12-25)**: код не менялся, вердикт тот же. Новое:
на `master` вход по паролю даёт 500 (RLS-слушатель); `admin.invalidate_cache_by_pattern`
и `by_tag` ничего не удаляют; SAML-вход всегда 503, HITL-эндпоинты недостижимы
(суперпользователю 403). Документация
в точках входа приведена в соответствие с исполнением, четыре трудночитаемые
функции переработаны без изменения поведения; решения 12–17 —
`docs/analysis/2026-12-25-functional-readiness-recheck.md`.

**Повторная проверка готовности по коду (2026-12-24)**: вердикт («с оговорками»)
заменён проверкой исполнением; находки семи уровней и решения —
`docs/analysis/2026-12-24-production-readiness-re-check.md`;
что исполнено с проверки от 2026-12-16 — раздел 3.12
`docs/analysis/2026-12-16-production-readiness-review.md`.

Предыдущий снимок. **Release-RC hardening** (2026-12-01): вердикт — `BLOCKED` —
`docs/audit/2026-11-23-release-rc-hardening.md` (раздел 14: локальная финальная
серия зелёная на срезе `e6fe170d3`, теперь влитом в `master`; CI на этом SHA не существует,
Sign/Verify/Promote не выполнялись). Вердикт «ГОТОВ К ПРОДУ С ОГОВОРКАМИ»
(FINAL_REPORT v8, 2026-09-11) — исторический снимок; открытые позиции —
`docs/roadmap/PROD_READINESS_GAPS.md` (10 из 14 не закрыты). Оценка компонентов,
DSL и сравнение с интеграционными платформами —
`docs/analysis/2026-12-01-project-review.md`. Источник правды по roadmap —
`docs/roadmap/`; карта модулей — `docs/architecture/canonical-module-map.md`.

Исторические фазы (Sprint 35: SBOM+cosign/OWASP ZAP/chaos/hypothesis/pip-audit;
Sprint 171+: middleware/RPA/integration audits) — см. git-историю и
`docs/perf/PERF_REPORT_P.md`.

**Sprint 171 (S170+): M5 Middleware audit complete (commit 60f96f9).**
- 30+ ASGI middleware inventoried + centralization: INN validation (3→1),
  body-hash (4→1)
- D136 scaffolding: `make new-middleware NAME=foo [--layer 1-4]`
- 4 new helpers: `with_timeout`, `retry_async`, `StreamingBodyHasher`,
  `ObservabilityMiddleware` facade
- Все в `src/backend/core/utils/` + `src/backend/entrypoints/middlewares/`
- См. `docs/middleware/MIDDLEWARE.md`

**Sprint 171 (S170+): M6 RPA + Security complete (commit 0600ed3).**
- 4 new RPA DSL: `FileDeleteProcessor`, `FileListProcessor`,
  `FileWatchProcessor` (watchdog), `TerminalExecProcessor` (asyncio)
- Security: `RpaPolicyMiddleware` (deny-by-default для `/api/v1/rpa/*`)
- Performance: `cpu_bound.run_cpu_bound(use_process_pool=True)` для PDF/OCR/image
- 3-layer defense: HTTP role check + DSL capability + audit events
- Все в `src/backend/dsl/engine/processors/rpa/`,
  `src/backend/entrypoints/middlewares/rpa_policy.py`,
  `src/backend/core/utils/cpu_bound.py`
- См. `docs/rpa/RPA_GUIDE.md`

**Sprint 171 (S170+): M6.1 RPA re-review + settings audit (commit 2705bcd).**
- 5 more DSL: CsvRead, CsvWrite, EmailRead (IMAP), FtpUpload, HttpRequest (httpx)
- Domain re-review: no duplicates with Camel HTTP / marshal CSV / ScriptRunner
- Settings: 78 модулей pydantic-settings (≈100 классов) + hot-reload (watchfiles) verified
- YAML profiles: 6 файлов (base+dev+dev_light+staging+prod+mcp_clients) = 2293 строк (base.yml: 69 top-level keys)
- Constants: `src/backend/core/config/constants.py` (Constants dataclass + 7 re-exports)
- Consul: ConsulCertBackend + ConsulConfigSettingsSource (opt-in, file fallback)
- D-rules D155-D159 (config patterns)
- aiohttp → httpx (no new deps, better API)
- См. `docs/config/SETTINGS_GUIDE.md`

**Sprint 171 (S170+): M7 Integration Layer complete (commits 8038907-0ea7b28).**
- Unified middleware facades: `src/backend/core/api/__init__.py` (D160)
  - 52 public names (по `__all__`; resilience: Bulkhead, CircuitBreaker, RateLimiter, with_retry)
  - Replaces 40+ unique facade imports
  - 8/8 tests pass
  - (P1-4 cycle 241 → Sprint 18): `core/facades.py` существует как backward-compat shim (4 LOC re-export из `core/api/__init__.py`).
    Рекомендуется использовать `core.api` напрямую.
- Per-route policies: `policy_mixin.py` (8 types, already exists)
  - cache/CB/rate_limit/timeout/retry/bulkhead/adaptive_timeout/idempotency
- Multi-protocol: 17 пакетов entrypoints (api/REST, soap, graphql, grpc, asyncapi, websocket, sse, mcp, mqtt, http3, cdc, email, filewatcher, scheduler, stream, webhook, express); статусы — `docs/analysis/2026-12-01-project-review.md`, 3.3
- Entity CRUD: 5 methods (entity_create/get/update/list/delete)
- Call types: 6 (sync/async/deferred/background/distributed/multithreaded)
- Directory scan DSL: `DirectoryScanProcessor` (D166) — recursive + filters
- AI Agent Guide: `docs/ai/AGENT_GUIDE.md` (9 sections)
  - policies/masking/workflow/prompts/memory/RLM/decision matrix/testing
- Integration Layer Guide: `docs/integration/INTEGRATION_GUIDE.md`
- D-rules D160-D166 (integration patterns)
- См. `docs/integration/INTEGRATION_GUIDE.md` + `docs/ai/AGENT_GUIDE.md`

---

## Что читать сначала

1. `CLAUDE.md` — полные правила (читай при любой неоднозначности);
2. `docs/roadmap/FINAL_REPORT.md` + `docs/roadmap/PROD_READINESS_GAPS.md` — текущий roadmap и архитектурные решения;
3. `graphify-out/...` (если есть) — индекс кода;
4. `ARCHITECTURE.md`;
5. `.claude/DECISIONS.md`, `.claude/KNOWN_ISSUES.md`.

**Не читай весь репозиторий без необходимости.** Связи — через
`graphify query/path/explain`.

---

## Архитектура — слои и их границы

```
src/frontend/streamlit_app/  ─►  src/backend/entrypoints/  ─►  src/backend/services/
        │                              (REST/SOAP/gRPC/         (core[5-7],
        │                               GraphQL/WS/SSE/          ai, integrations,
        │                               MQTT/MCP/CDC/...)       ops, execution,
        │                                                        plugins, ...)
        │                                                        │
        ▼                                                        ▼
    public API only                                     src/backend/core/ (Protocols,
                                                         interfaces, di, tenancy,
                                                         plugin_runtime, auth, ai,
                                                         net[WAF], messaging, scaling)
                                                                ▲
                                                                │ контракты
                                                                ▼
                                                 src/backend/infrastructure/ (db, cache,
                                                         storage, messaging, search,
                                                         audit, sources, sinks, repos,
                                                         resilience, observability,
                                                         secrets[Vault],
                                                         workflow[Temporal+Lite])
                                                                ▲
                                                                │ (через registries)
                                                                ▼
                                                 src/backend/dsl/ (route/, workflow/,
                                                         service/, contracts/, engine,
                                                         blueprints/[19 YAML-blueprints + 8 макросов])
```

**Бизнес-логика** — `extensions/<name>/` (отдельные плагины с `plugin.toml`).
Импортирует ТОЛЬКО `src.backend.core.*` + capability-checked фасады.
Прямой импорт из `infrastructure/*` / `services/*` запрещён.

**`routes/<name>/`** — DSL-routes как «лёгкие плагины» (V11.1a).

**`testkit.*`** — тестовые утилиты (пакет в корне репозитория; в venv
устанавливается как `testkit`, дублируется в `src/testkit`).

**Лёгкие routes** — `route.toml` + `*.dsl.yaml` (steps[] любых типов).

### Капитальные элементы V22
- `BasePlugin` (core/interfaces/plugin.py) + `PluginLoader` (services/plugins/loader/)
  + manifest/semver/compat (core/plugin_runtime/) — discovery + lifecycle
  + capability-gate (по умолчанию `v11.plugin_loader_enabled: false`);
- `RouteBuilder` (dsl/builders/base/) — Camel-style fluent:
  `.crud_*`, `.proxy()`, `.call_function()`, `.invoke_workflow()`,
  `.get_setting()`, `.validate_response()`, `.db_call_procedure()`;
- `WorkflowBuilder + Workflow DSL` — Temporal-шаги декларативно;
- `ActionDispatcher + ActionHandlerRegistry` — Service Activator + 6 invoke modes;
- `ProcessorRegistry` (R1) — `@processor` декоратор для плагинов;
- `Schema-registry` (R1, RAM) — JSON-Schema каталог для LSP/docs/AsyncAPI;
- `ResilienceCoordinator + BreakerPolicy` (R6) — устойчивость;
- `ServiceDSLRegistry` + `@service_dsl(crud=True)` — авто-CRUD;
- `AIToolAdapter` + `AIWorkspaceManager` (R4) — AI Safety.

---

## Правила работы

### Запрещено
- Читать `.env`, `.env.*`, `secrets/**`, `*.pem`, `*.key`, `*secret*`, `*token*`
  (закреплено permission rules в `.kimi-code/config.toml`);
- `git push`, `make push`, `make ship`, `make ship-release`,
  `make clean-all`, `rm -rf`, `pip install`, `poetry add`, `poetry remove` —
  всё под deny;
- Импорт `extensions/*` → `infrastructure/*` / `services/*` напрямую;
- Бизнес-логика вне `extensions/<name>/`;
- Изменения в lock-файлах без явного согласования (Sprint 36);
- Force-push, reset --hard, чистые merge-коммиты;
- Secrets в коде, логах, коммитах (только через Vault);
- PII в логах (`detect-secrets` в CI).
- Координаты процесса в комментариях и docstring (номера спринтов, волн, циклов,
  задач, `S.. W..`, `[wave:…]`, дефисные идентификаторы находок `S-30`/`S-L7-5`,
  `ITER N`, «раунд N») — история живёт в git, не в коде (D281; рэтчет —
  `tests/unit/test_history_marker_ratchet.py`; строгие правила — вне `tests/`);

### Обязательно
- Type hints везде (Python 3.14+ синтаксис: `int | str`, generic `class Foo[T]`);
- Async-first (FastAPI/Temporal). Никаких blocking I/O в async-контексте;
- Pydantic модели для DTO/схем (`BaseModel`, `ConfigDict`, `Field`);
- Тесты pytest с markers (`@pytest.mark.unit`, `.integration`, `.asyncio`);
- `make lint && make type-check && make unit-tests` перед коммитом;
- `make format` (ruff) перед коммитом;
- Capability-checked фасады для cross-layer доступа;
- `graphify update .` после структурных изменений;
- Комментарий и docstring описывают текущее поведение: ссылки на ADR, D-AUDIT, TD и
  даты допустимы, координаты спринтов — нет (D281);
- Commit короткий, Russian-first, без эмодзи;
- Conventional prefix в коммите: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`,
  `test:`, `build:`, `ci:`, `perf:`;
- Атомарные коммиты (одна логическая правка = один коммит);
- После ff-merge ветки в `master` удалять дочернюю ветку и её worktree
  (`git worktree remove`, `git branch -d`); `git push` — только владелец.

### Рекомендуется
- 80% декларативно (DSL) / 20% Python;
- Изучить существующий паттерн перед добавлением нового модуля
  (`graphify query` / `codebase-map` skill);
- План → стоп → ревью → согласование → следующий шаг;
- Финал работы — список задач (НЕ выдуманные улучшения).

### Стиль ответов
- Russian first, English second;
- Кратко, по делу, без воды;
- Варианты A/B/C/D вместо открытых вопросов;
- Без `emoji` в технических ответах без явной просьбы;
- Markdown только по делу.

---

## Ponytail mode (минимализм / YAGNI)

Активен по умолчанию для задач доработки кода. Правила взяты из
`.kimi-code/skills/ponytail/SKILL.md`. Приоритет: проектные архитектурные
ограничения (слоистость, фасады, async-first) остаются неприкосновенными.

**Лестница перед написанием кода:**

1. Нужно ли это вообще? (YAGNI) — спекулятивная потребность = пропустить.
2. Решает ли stdlib?
3. Решает ли уже установленная зависимость?
4. Можно ли сделать в одну строку?
5. Только потом — минимальный рабочий код.

**Правила:**

- Никаких ненужных абстракций: один implementation → не нужен интерфейс,
  один product → не нужна фабрика, неизменяемое значение → не нужен config.
- Никакого boilerplate/scaffolding "на потом".
- Deletion over addition. Boring over clever.
- Shortest working diff wins.
- Помечать намеренные упрощения комментарием `ponytail: ...`.
- Если shortcut имеет потолок (global lock, O(n²), naive heuristic) — комментарий
  должен называть предел и путь апгрейда.

**Уровни интенсивности:** `/skill:ponytail [lite|full|ultra]`.

**Не упрощать:** валидацию на границах доверия, обработку ошибок,
предотвращающую потерю данных, меры безопасности, accessibility, явно
запрошенный пользователем функционал, архитектурные правила проекта.

---

## Skills (slash-команды)

Kimi Code автоматически подхватывает:

**Из `.claude/skills/` (через `extra_skill_dirs`):**
- `codebase-map`, `plan-execute`, `verify-change`, `compact-session`,
  `connector-building`, `refactoring`, `workflow-engineering`,
  `feature-development`, `commit-work`, `research-current-tech`,
  `grill-me` (обязательно для размытых задач; user-invoked),
  `grilling` (model-invocable — агенты сами вызывают на размытых задачах).

**Обязательная ступень (размытая задача → grill-me / grilling):**
новая фича / архитектурное решение / дизайн / бизнес-логика с множеством
неопределённостей, противоречивыми требованиями или неявными допущениями —
прежде чем составлять план, вызвать `grilling` через Skill tool. Если
пользователь сам формулирует «сырую» идею — рекомендовать ему `/grill-me`.
Только когда дизайн уже сформулирован или задача механическая — переходить
сразу к `plan-execute`.

**Из `.kimi-code/skills/`:**
- `python-dev` — правила Python-разработки (этот проект);
- `code-review` — чеклист ревью изменений;
- `ponytail` — YAGNI / минимализм / "ленивый senior dev".

**Обязательная ступень (любая правка кода → ub-mode):**
скилл `ub-mode` (https://github.com/unclebob/ub-mode, установлен в Hermes как
`software-development/ub-mode`) обязателен перед первой правкой исходника:
First Make it Work → Then Make it Right → Follow Practice. Правило закреплено
в `~/.hermes/SOUL.md` (действует во всех профилях) и в описании скилла.

Quality-gate инструменты (в PATH, исходники `~/tools/unclebob/`):
`crapper` (CRAP < 10 на функцию, `--no-coverage` / `--changed`),
`dryer` (структурные дубликаты, порог 0.8), `mutator` (mutation testing).
Метрики пишутся в `.metrics/` (в .gitignore) — гейт гонять точечно по
изменённым модулям, а не по всему репозиторию.

Формат вызова: `/skill:<name> [аргументы]`.

---

## MCP-серверы

Подключены в `.kimi-code/mcp.json`:
- `filesystem` — навигация по проекту;
- `sequential-thinking` — пошаговое планирование;
- `memory` — заметки между сессиями;
- `duckduckgo-search` — поиск в интернете;
- `context7` — актуальная документация библиотек (нужен `CONTEXT7_API_KEY`);
- `codeclone` — поиск похожего кода;
- `mako-ai` — AI-ассистент.

---

## Полный контекст

Если раздел выше неполон или устарел — **читай `CLAUDE.md`**. Он синхронизирован
с `docs/roadmap/FINAL_REPORT.md` (V22 final, prod-readiness v8) и является source of truth для проекта.

---

## Текущая фаза (Sprint 171+ / B-series 2026-07-28)

### Sprint numbering map

| Обозначение | Что это | Период |
|---|---|---|
| Sprint 35 | SBOM+cosign/OWASP ZAP/chaos/hypothesis/pip-audit | 2026-07-31 → 2026-08-18 |
| Sprint 36 | Production Readiness (90%+) | 2026-08-18 → 2026-08-31 |
| Sprint 170+ / Sprint 171 | audit-waves M5/M6/M6.1/M7 (middleware, RPA, settings, integration) | 2026-08-25 → 2026-09-11 |
| B-series (B1..B7) | post-2026-07-28 hygiene (pre-existing commits, docstring gate, mkdocs, etc.) | 2026-09-... |
| FW7-series (FW7.1..FW7.83) | docstring ratchet (commit-range 360a57e6b..647b081be) | 2026-09-... |

### Аудит (завершён 2026-07-28)

8 параллельных subagent'ов + 3 deep-dive анализа (108 коммитов).
Полный отчёт: `docs/audit/principal-audit-2026-07-27/`.

### Backlog (B-series) — все задачи закрыты

| ID | Задача | Коммит | Статус |
|---|---|---|---|
| B1 | commit pre-existing modifications | `5c5aa64` | ✅ |
| B2 | mkdocs migration (M10.2) | `7499f0a` | ✅ |
| B3 | CB consolidation (FW6.1-FW6.3) | (pre-existing) | ✅ |
| B4 | docstring gate at 0 | `e2b1d133` | ✅ |
| B5 | admin-react stub removed (99MB) | `6f1df94a` | ✅ |
| B6 | test fix for pre-existing failure | `b082a7cc` | ✅ |
| B7 | update AGENTS.md (this section) | (this commit) | ✅ |

### Docstring ratchet (FW7-series)

| Step | Range | Δ | Baseline |
|---|---|---|---|
| FW7.1–FW7.79 | 79 per-file steps | -835 | 950 → 115 |
| FW7.80–FW7.82 | 3 big-batch steps | -107 | 115 → 8 |
| FW7.83 | final 8 (stub-comment fix) | -8 | 8 → 0 |

**Total: 108 commits, 954 → 0 missing docstrings (-100%)**.

Gate: `make check-docstrings MAX_ALLOWED=0` → exit 0.

> **Drift восстановлен (2026-09-24)**: рэтчет 250→231→176→147→110→90→57→42→26→0
> (построчные docstrings по файлам-лидерам, коммиты 360a57e6b…647b081be).
> Финальный прогон: `python tools/check_docstrings.py` → **exit 0, 0 missing**.
> Гейт: `make check-docstrings MAX_ALLOWED=0` — снова каноничен; новые модули
> писать сразу с docstrings (публичные API).

> **История — в git (D281, 2026-12-07)**: координаты спринтов/волн/циклов удалены из
> комментариев, docstring и пользовательских строк (логи, исключения, описания флагов
> и capability). Новые упоминания в комментариях и docstring ловит рэтчет
> `pytest tests/unit/test_history_marker_ratchet.py -q`. Ссылки на ADR, D-AUDIT, TD,
> даты и хеши коммитов остаются.
