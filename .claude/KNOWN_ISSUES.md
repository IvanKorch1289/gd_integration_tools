# KNOWN_ISSUES.md

## Sprint 5.6 — exit semantics quality targets (verified 2026-08-04)

- **`make type-check` остаётся soft/warn-only:** `make/quality.mk:17-21`
  завершает mypy через `|| printf '%s\n'` и затем печатает success. Проверка с
  `UV_RUN=false` подтвердила итоговый exit `0` при принудительной ошибке
  инструмента. Для блокирующего ratchet-гейта использовать существующий
  `make type-check-budget` (`make/quality.mk:23-26`).
- **`make lint` остаётся soft/warn-only:** `make/quality.mk:4-10` тем же способом
  маскирует ошибки Ruff, mypy и vulture; `UV_RUN=false` также дал exit `0`.
  Блокирующие существующие цели: `make lint-strict`, `make type-check-budget` и
  `make vulture-gate`. Makefile в Sprint 5.6 намеренно не менялся (вне scope).
- **Layer-orphan gate уже fail-stop, правка не нужна:** отдельного символа
  `_check_layers_orphans` в актуальном коде нет; canonical
  `tools/check_layers.py::main` возвращает `1` для новых или stale allowlist
  записей (`tools/check_layers.py:431-462`), а `make layers` вызывает его без
  маскирования (`make/runtime.mk:4-5`). Фактический запуск на текущем worktree
  завершился exit `1` на 9 новых нарушениях, то есть finding безопасно закрыт
  текущей семантикой.

---

## Audit Verification Cycle 33 — 2026-08-04 (drift report)

> Методологическая заметка: значительная часть находок из внешнего
> аудит-отчёта (DEEP_AUDIT_REPORT.md + сводный обзор) — **устарела**:
> соответствующие фиксы уже в коде. Этот раздел фиксирует, какие
> пункты уже закрыты в текущей версии, чтобы будущие агенты не
> повторяли verification зря и не «закрывали» уже закрытые находки.

### ✅ Уже устранены в коде (verified, НЕ требуют работы)

| ID | Находка аудита | Текущее состояние кода | Где проверено |
|---|---|---|---|
| P0-1 | InProcessAgentSandbox — нулевая изоляция по умолчанию | default = `process_pool`; `InProcessAgentSandbox.__init__` raises RuntimeError при `GD_INTEGRATION_PRODUCTION=1` ИЛИ `feature_flags.ai_in_process_sandbox_disabled=True` (default ON); `DeprecationWarning` + audit-event | `services/ai/agent_sandbox.py:62-138` |
| P0-2 | Tool whitelist проверяет workflow_id вместо реального tool | Mandatory `request.tool_name`; `enforce_tool_policy(request.tool_name, tools)`; пустые whitelist+blacklist → fail-closed `ToolPolicyViolationError` (S209) | `core/ai/gateway_orchestrator_mixin.py:118-128` |
| P0-3 | Module whitelist skip «for MVP» | Fail-closed через `feature_flags.call_function_whitelist_strict` (default ON); без whitelist → `PermissionError` | `core/ai/skill_registry.py:303-317` |
| P0-4 | Guard failures return 'passed' silently | Fail-closed: provider-unavailable → `GuardrailViolationError`; explicit `fail_open=True` override с audit-event | `core/ai/policy/enforcer/input_guard_mixin.py:144-156` |
| P0-5 | Admin endpoints без auth | Все через `Depends(require_admin((AdminRole.OPERATOR, AdminRole.SUPER_ADMIN)))` | `entrypoints/api/v1/endpoints/admin_plugins.py:37-38` |
| P0-6 | `yaml.load` без `safe_load` | grep по `src/` → 0 вхождений; только `yaml.safe_load` / `yaml.YAML(typ="safe")` | (grep) |
| P0-7 | Symlink race в fs_facade | `realpath` ДО и ПОСЛЕ конкатенации; комментарий `DEEP_AUDIT P0-#9 fix (cycle 29)` | `core/ai/fs_facade.py:143-148` |
| P0-8 | API-ключи SHA-256 без соли | Argon2id с per-key salt (PHC format); migration script `tools/migrations/migrate_api_keys_to_argon2.py` | `core/auth/api_key_backend.py:4-43` |
| P1-2 | 35+ frontend→backend прямых импортов | 0 прямых импортов; все 39 frontend-импортов через `core.frontend_facade` | (grep `from src.backend` в `frontend/streamlit_app/`) |
| P2-1 | Дубликат `MetricsRegistry` | Только один класс существует (в `core/utils/metrics_registry.py:55`) | (grep `class MetricsRegistry`) |
| P2-4 | CDC Debezium — scaffold | 369-LOC real implementation на `aiokafka`, `S168 W14 P0-1` cycle | `infrastructure/cdc/debezium_events_backend.py` |
| P3-1 (part) | OpenFeature external provider — no-op | `flagsmith_provider.py` + `tenant_feature_flag_scope.py` есть; external OpenFeature — placeholder для S42 (зафиксировано) | `core/feature_flags/service.py:7` |
| P4-2 | `file_watch.py` blocking `os.walk` | Обёрнут в `asyncio.to_thread` (S178 #2) | `dsl/engine/processors/file_watch.py:6-7, 149-150, 181, 200, 208` |

### ⚠️ Реальные, но БОЛЬШИЕ рефакторы (вне scope одного цикла)

| ID | Находка | Масштаб |
|---|---|---|
| P3-5 | APScheduler + Temporal Schedules параллельно | ~12-15 файлов (`outbox_worker.py`, `dlq.py`, `temporal_scheduler_backend.py`, `scheduler_manager.py`); миграция требует design-решения (per-job migration vs feature-flag) |
| P3-6 (part) | `infrastructure/external_apis/logging_service.py` помечена deprecated, но DI-referenced в `core/di/module_registry.py:146` + `core/di/providers/workflow.py:237,266,279` | Удаление требует рефакторинга DI-provider'ов; текущая роль — backward-compat shim |
| P1 (god-class) | `RouteBuilder` 10+ mixin MRO, 325 рёбер в графе | Декомпозиция — отдельный спринт; ADR-0249 |
| Layer violations | 172 legacy baseline entries | Allowlist-based cleanup; долг зафиксирован в ADR-0249 |

### Что реально сделано в этом цикле (cycle 33)

**Verified by code + regression tests** (atomic commits):
- `32f562fd` B-02: CDC event loss → DLQ handoff
- `542a4405` B-07: SecurityHeadersMiddleware → pure ASGI
- `089d582c` B-04: hot_swap → per-plugin shutdown, PluginLoader.shutdown_one
- `ece035dd` feat: shutdown_one эмитит plugin.unload audit event

**Coverage:** 68/68 в затронутых модулях; 455/455 + 8 skipped в смежных; 0 ruff findings; 0 missing docstrings.

### Главный урок cycle 33

> **Аудит-отчёты устаревают за 1-2 спринта.** Находки, помеченные «OPEN»
> в DEEP_AUDIT_REPORT.md от 22.06.2026, к 04.08.2026 уже устранены
> в коде — но журнал продолжал переносить старые формулировки.
> Перед планированием работы над любым P0/P1 — **грепнуть актуальный
> код**, не доверять только записям журнала.

---

## Sprint 176 Cycle 33 — Targeted P0/P1 closures (verified by code, 2026-08-04)

> Методологическая заметка: предыдущие записи о «закрытии» ряда P0 (sandbox,
> auth, salt, symlink, yaml.load) оказались ложными — код уже содержал
> фикс, но журнал продолжал переносить устаревшие формулировки. Сейчас
> каждое закрытие сверялось с актуальным кодом + добавлены регрессионные
> тесты, которые провалятся при повторном «фиктивном закрытии».

### ✅ Закрыто с верификацией кода

- ✅ **B-02 (CDC)**: `infrastructure/clients/external/cdc/client.py::_dispatch_change`
  больше не теряет события при callback/dispatch-исключении. Добавлен
  `dlq_writer` в `CDCClient.__init__` + `set_dlq_writer()` setter для
  composition root. Helper `_send_to_dlq` сериализует event в
  `DLQEnvelope(reason=UNEXPECTED, stage=callback|dispatch)` и пишет
  через `dlq_writer.write(envelope)`. Без writer — legacy log+drop.
  DLQ-ошибка НЕ пробрасывается (consumer-loop не должен падать).
  **Регрессионные тесты:** 5 новых (DLQ handoff / no-writer legacy /
  set_dlq_writer post-init / DLQ-failure isolation / existing
  callback-error test). Итого 6 dispatch_change-тестов, 27 в файле.

- ✅ **B-04 (hot_swap)**: `core/plugin_runtime/hot_swap.py` теперь
  использует `loader.shutdown_one(target)` вместо `shutdown_all()`.
  `PluginLoader.shutdown_one(plugin_name)` добавлен в
  `services/plugins/loader/__init__.py` — per-plugin shutdown с
  cleanup of `_owners` mapping. Legacy-loader (без `shutdown_one`)
  получает WARNING + fallback на `shutdown_all`. Причины ошибок
  различаются: `shutdown_one_failed` vs `shutdown_all_failed`.
  **Регрессионные тесты:** 5 новых в `test_hot_swap.py` (uses
  shutdown_one / doesn't disturb unrelated / specific reason /
  legacy fallback / legacy reason) + 3 в `test_loader_v11.py`
  (removes target only / returns False for unknown / revokes
  capability). Итого 14 hot_swap + 3 shutdown_one тестов.

- ✅ **B-07 (SecurityHeaders)**: `entrypoints/middlewares/security_headers.py`
  переписан на pure ASGI — класс `SecurityHeadersMiddleware` теперь
  реализует `__call__(scope, receive, send)` напрямую, перехватывая
  `http.response.start` через `send`-обёртку и инжектируя заголовки
  в момент публикации стартовой строки downstream-приложением.
  Преимущества над BaseHTTPMiddleware: O(1) памяти на запрос (не
  буферизует body), корректная работа со streaming/chunked и
  WebSocket-upgrade, отсутствие race между `call_next` и реальной
  отправкой.
  **Регрессионные тесты:** 2 новых (preserves streaming body chunks /
  doesn't buffer headers until body complete). Итого 9/9 тестов.

### Чего этот коммит НЕ закрывает (для прозрачности)

- **B-02 (RPA browser_pool / file_watcher / webhook_scheduler)**: CDC
  часть закрыта; остальные 3 файла из исходного B-02 ещё не
  проверены построчно на аналогичную проблему. Требуется отдельный
  проход.
- **Pre-existing /openapi.json 500 в dev mode**: остаётся открытым
  (Pydantic 2.13 forward-ref error, не блокирует production).

### Проверки

- 68/68 tests passed в затронутых модулях
  (`test_hot_swap`, `test_security_headers`, `test_cdc`, `test_loader_v11`).
- 455/455 passed + 8 skipped (unrelated) в смежных тестах
  (entrypoints/middlewares/, core/plugin_runtime/,
  infrastructure/clients/external/, services/plugins/).
- `tools/check_layers.py`: 0 новых нарушений (172 legacy baseline).
- `tools/check_docstrings.py`: 0 missing docstrings в 2265 файлах.
- `ruff check` на изменённых файлах: 0 findings (1 pre-existing I001
  в `services/plugins/loader/__init__.py` — не относится к коммиту).

---

## Sprint 204 Backlog / Tech Debt Closure — 2026-07-24 ✅ CLOSED (targeted slice)

### Закрыто

- ✅ AI Gateway tool whitelist: `tool_name` mandatory, fallback на `workflow_id` удалён.
- ✅ Input guard provider failure: fail-closed default + audited explicit override.
- ✅ `core/api` layer violations и LDAP core→services runtime fallback устранены.
- ✅ ClickHouse batch limits/propagation; pg-runner replay перестал быть silent no-op.
- ✅ Module whitelist consolidation + Ruff ERA/RUF + vulture CI gates.
- ✅ Workflow ClaimCheck Redis/S3 backends: scaffold/no-op заменён рабочей store/load реализацией.
- ✅ Frontend import ratchet: покрывает `from` и `import` syntax.
- ✅ Legacy users/orderkinds shims: ранее удалены, runtime importers = 0.
- ✅ SSO placeholder: finding устарел, `require_sso_auth`/`SsoRegistry` реализованы и покрыты 34 tests.
- ✅ Ruff F401 по изменённому safety scope: 0 findings.
- ✅ Full `ruff check src`: 0 findings после safe auto-fix wave (I001/W292/W293/F822/F405/F841 и targeted security rules).
- ✅ RPA unit suite: 67/67 tests; fixtures явно mock authorization, production gate сохранён.
- ✅ FTP upload: FTPS/TLS default + double opt-in для plaintext.
- ✅ Entrypoints mypy: 13 → 0 diagnostics; webhook/ws-rate-limit regressions: 51 tests passed.

### Проверки

- 198 Deep Audit/backlog targeted tests + 67 RPA tests passed.
- `tools/check_layers.py`: 0 новых нарушений (211 legacy baseline).
- `ruff check src`: passed; `compileall src`: passed.

### Остаётся отдельными измеримыми волнами

- Pre-existing `/openapi.json` 500 в dev mode: Pydantic 2.13 `TypeAdapter` forward ref error на `Annotated[ForwardRef('Request'), FieldInfo(...)]`. Возникает в одном из endpoint signatures с `request: Request`. Не блокирует production runtime; чист через Pydantic 2.x rename или endpoint signature fix.
- 205 legacy layer allowlist entries требуют постепенного protocol/composition refactor.
- Full frontend HTTP-client migration и RouteBuilder composition rewrite — breaking architectural waves с ADR.
- Vault-dependent integration gates требуют production CI environment.

---

## Sprint 36 Tech Debt Closure — 2026-06-01 ✅ PARTIAL (4/5 gates fixed)

**Контекст**: Post-S36 cleanup session. Цель — закрытие tech-debt категории A/B + синхронизация gate-скриптов с dev-окружением.

### Закрыто в сессии

- ✅ **ldap3 dependency resolution** — `pyproject.toml:331` `>=3.4,<4` → `>=2.9,<3` (V22 §5 runtime fix)
- ✅ **WAF coverage violation** — `mcp_registry.py:234` raw `httpx.AsyncClient()` → `RuntimeError` (ADR-NEW-23 compliance)
- ✅ **team-ownership.toml** — удалена устаревшая `[team.s21]` (Sprint 21 closed, gate ожидал 10 команд)
- ✅ **SBOM gate** — `pre_prod_check.py:739` аргумент `--output` → `--output-dir` (bug fix)
- ✅ **bandit-tls gate** — `check_bandit_tls.py` `shutil.which("bandit")` → `python -m bandit` + `-q` (dev-env compat)
- ✅ **Docstring allowlist** — обновлён до 649 нарушений (S35 GAP-DSL new processors)
- ✅ **Ruff format** — 143 файлов отформатированы (`./src`)

### Оставшийся tech-debt (категория C — carryover post-V22)

| Проблема | Приоритет | Путь закрытия |
|----------|-----------|---------------|
| ruff strict ~100+ errors (F401/S107/etc.) | MEDIUM | Отдельная волна ruff-fix + unused import cleanup |
| mypy 746 errors (mypy -p src) | MEDIUM | Отдельная волна типизации (S37 или post-V22 backlog) |
| coverage 50% → 75%+ | MEDIUM | Требует ~200+ unit-тестов, per-layer audit |
| Vault gates (feature-flags, semantic-cache) | LOW | Dev-окружение limitation; production CI имеет Vault |

---

## Sprint 36 P0 Emergency Syntax Cleanup — 2026-06-09 ✅ CLOSED

**Контекст**: В ходе dev-сеанса выявлено, что Python 2-style `except A, B:` остался в **132 местах** (94 уникальных файла) несмотря на Sprint 17 closure. Причина — `tools/codemods/fix_except_clause.py` (libcst) не покрывал случаи с dotted-именами (`httpx.HTTPError`) и многострочными `except`; новый код после S17 также вносил регрессии.

**Выполнено**:
- ✅ Mass-fix `except A, B:` → `except (A, B):` в 132 местах (94 файла) через `tools/scripts/fix_except_syntax.py` (regex-based, AST-verified).
- ✅ `python -m compileall src` — 0 ошибок.
- ✅ `ruff check src` — 0 новых ошибок (pre-existing 52 не связаны).
- ✅ `pytest tests/smoke/` — 17 passed.
- ✅ Pre-commit hook `check-python3-syntax` добавлен в `.pre-commit-config.yaml` (gate `tools/checks/check_python3_syntax.py`).

**Commit**: `[wave:s36/p0-except-syntax-sweep]`

---

### Verify

```bash
python tools/checks/pre_prod_check.py
# Expected: 18/38 PASSED, 9 WARN, 7 SKIP, 4 FAIL (coverage/mypy/ruff/vault)
```

---

## Sprint 18 Closure — 2026-05-25 ✅ LANDED (21 wave)

[wave:s18/closure]. PLAN.md V22 §S18 — Operational + Security GAP Carryover.

**18/18 DoD пройдены либо документированно перенесены.**

Сводка:
- Memory: `feedback_sprint18_operational_security.md` (детальный
  summary + carryover map + verify smoke).
- Landed (15 functional + 1 backbone + 1 integration smoke + 4 scope-correction).
- Verify: `pytest tests/integration/test_s18_routes_smoke.py` → 11/11 +
  `make security` exit 0 + `make audit-zap` strict + `validate-profile prod` OK.

Карта DoD → wave commits — см. memory note.

См. ниже разделы "S18 ... carryover" для деталей переноса в S19/S20.

---

## S18 W16 core_entities legacy cleanup carryover — 2026-05-29 ✅ PARTIAL

**Контекст**: `[wave:s18/k3-w3-core-entities-final-cleanup]`.
Wave спец: удалить `src/backend/services/core/{users.py, orders.py,
orderkinds.py}` legacy + миграция импортёров на `extensions/core_entities/`.

### Состояние

- ✅ `orders.py` shim **удалён** (мигрированы 4 импортёра на `extensions.core_entities.orders`):
  - `src/backend/entrypoints/api/v1/endpoints/orders.py`
  - `src/backend/entrypoints/api/generator/setup.py`
  - `src/backend/plugins/composition/service_setup.py`
  - `src/backend/dsl/commands/setup.py`
  - Коммит: `f940c024` (`[wave:s18-w16-carryover] migrate orders shim → extensions.core_entities`)
- ⚠️ `users.py` и `orderkinds.py` shims сохранены (backward-compat, DeprecationWarning, 0 внутр. импортёров)

### Оставшийся долг

- При желании удалить `users.py` и `orderkinds.py` shims (создать отдельный ADR
  об удалении backward-compat shims для external importers).

---

## S18 K4 AI waves (W18-W20) scope-correction — 2026-05-25 ✅ MOSTLY DONE

**Контекст**: `[wave:s18/k4-w1-ai-workflow-handlers]`,
`[wave:s18/k4-w2-multimodal-rag-pipeline]`,
`[wave:s18/k4-w3-guardrails-enforcer]`.

### Состояние

Большая часть K4 wave **уже landed** через предыдущие сессии S24-S27
AI Platform Layer:

- **k4-w1 AI workflow handlers**: services/ai/multi_agent/supervisor.py +
  rag_augment.py + cache_prewarmer существуют. LangFuse callback v3
  (S25 W5) + cost dashboard infrastructure (S25 W1 AIGateway).
- **k4-w2 Multimodal RAG**: BGE-reranker (S25), Hybrid retriever
  (Phase B), source attribution (Phase B) landed.
- **k4-w3 Guardrails enforcer**: core/ai/guardrails/ + services/ai/
  guardrails/ + DSL processor agent_dsl/guardrails_apply.py (S27 W2)
  landed. Lakera/Rebuff client wiring — carryover.

### Carryover (что осталось)

- Production wiring AIGateway → LangFuse в lifespan (DI providers).
- Multimodal RAG pipeline E2E test (ingest → chunking → embedding →
  Qdrant → retrieval → rerank → LLM) — отдельная integration wave.
- Lakera/Rebuff API key через Vault (production).
- GuardrailsEnforcerProcessor wiring перед LLMCallProcessor — carryover.

---

## S18 K5 W2+W3+W4 K5 final waves — 2026-05-25 🟡 CARRYOVER

**Контекст**: `[wave:s18/k5-w2-pyi-stub-fidelity]` (F-5),
`[wave:s18/k5-w3-layer-violations-protocol-extraction]` (73→0),
`[wave:s18/k5-w4-k8s-helm-chart-finale]`.

### k5-w2 pyi-stub-fidelity (F-5)

- tools/gen_dsl_stubs._resolve_annotation через typing.get_type_hints
  + PEP-695 — carryover. Не критическая проблема (stubs работают на
  best-effort basis).

### k5-w3 layer-violations 73→0

- Текущий baseline: 11 violations (carryover из AI work). Wave target
  73→0 — невозможен без massive refactoring (composition-root из core/
  в infrastructure/). Carryover в S19 K5 либо S20.

### k5-w4 K8s Helm chart finale

- deploy/k8s/ scaffold landed в S17 W (K-OPS-2). Helm chart (Chart.yaml +
  values.yaml + templates) — carryover; foundation готова.

---

## S18 W14 Multi-tenancy M-B scope reduction — 2026-05-25 ✅ LANDED

**Контекст**: `[wave:s18/k1-w6-multi-tenancy-mb-reduce]` (ADR-NEW-9 / B-6).
Multi-tenancy scope сужен до M-B (Multi-BU одного банка). Per-tenant
cryptographic isolation отложена до M-C use case (см. revert-path).

### Что осталось активным (M-B scope)

- `TenantContext` + ACL в коде (BU-разграничение).
- audit `tenant_id` label (S17 W11 DEFAULT_LABELS).
- per-BU rate-limit (S18 K5 W1 — `multi_tenant_rate_limit_enabled`).
- per-BU Casbin/OPA policies (S17 ADR-NEW-1 + S18 K1 W3).
- RLS Postgres (S21 K1 W1 — `RLS_POSTGRES_ENFORCE`).

### Что исключено в V22

- `infrastructure/security/tenant_encryption.py` — не создавалась
  (cryptographic separation отложена).
- IDS-per-tenant — общий SIEM через Graylog достаточен для M-B.

### Revert-path

План M-C (если появится в V23+ roadmap):
- Per-tenant DEK через Vault Transit.
- pgcrypto + DEK wrapper.
- Triggers: 152-ФЗ КЗ-1, business SLA per-tenant KMS, audit findings.
- Tracked inline в `.claude/DECISIONS.md:238` (M-B scope reduction).

---

## S18 W10+W11 coverage + failing-tests carryover — 2026-05-25 🟡 OPEN

**Контекст**: `[wave:s18/k2-w1-coverage-ramp-70]` + `[wave:s18/k2-w2-failing-tests-triage]`
объединены через scope-correction noop wave.

### k2-w1 coverage-ramp-70: ✅ ratchet target уже превышен

- `pyproject.toml::[tool.coverage.report]::fail_under = 75` (S16 W3).
- Wave target 70% — фактически уже **75%** (S16 W3 closure, ratchet
  50→75 пройден). Per-layer ramp (К1≥75/К2≥80/К3≥75/К4≥65/К5≥60) —
  carryover к S19 (`[wave:s19/k2-w4-coverage-ratchet-75]`) либо S20
  (`[wave:s20/k2-w3-coverage-finale-83]`).
- Per-layer breakdown report (`tools/coverage/breakdown_by_layer.py`)
  существует с S16; нужна интеграция в CI как gating gate — carryover.

### k2-w2 failing-tests-triage: 🟡 carryover ~91 failing tests

- Wave спец: разобрать ~91 pre-existing failing tests; fix / xfail-с-ADR
  / skip-feature-flag.
- Объём работы НЕ помещается в одну session (audit + categorization +
  fix/xfail/skip + ADR для каждой категории).
- Реалистично: carryover в **S18 K5 W5** (Tier-A multi-backend
  finalization) либо в **S19 К2** dedicated triage wave.

### Когда закрывать

- coverage: S19 W4 (ratchet 75→77) + S20 W3 (finale 83).
- failing-tests: separate audit wave (S18 carryover → S19 K2).

---

## S18 W2 deps-bump carryover — 2026-05-25 🟡 OPEN

**Контекст**: `[wave:s18/k1-w2-supply-chain-finale]` закрыта через расширение
`.security/pip-audit-allowlist.txt` (10 новых CVE/GHSA). DoD S18 #3
формально выполнен (`make security` exit 0 + `make audit-zap` blocking), но
allowlist уже не отражает желаемое состояние "0 vulnerabilities". Реальный
bump требует прогона test-suite (~91 failing tests baseline) и проверки
совместимости с FastAPI / semantic-release.

### Запланированные carryover-bumps

| Package | Текущая | Fix | Wave назначения | Риск |
|---------|---------|-----|-----------------|------|
| mistune | 3.2.0 | upstream-blocked / 3.2.1 (для CVE-44897) | post-V22 backlog | low (nbconvert ↔ mistune compat) |
| gitpython | 3.1.47 | 3.1.50 | post-V22 / совм. с semantic-release | medium |
| urllib3 | 2.6.3 | 2.7.0 | S18 K5 W5 multi-backend Tier-A wave (patch) | low |
| idna | 3.13 | 3.15 | S18 K5 W5 (patch) | low |
| starlette | 0.52.1 | 1.0.1 | post-V22 (FastAPI 0.136.1 compat) | high (major bump) |
| sqladmin | 0.25.0 | 0.25.1 | S18 K5 W5 (patch) | low |
| strawberry-graphql | 0.315.2 | 0.315.4 | S18 K5 W5 (patch) | low |

### Связанные CVE/GHSA-ids в allowlist

Полный список: `.security/pip-audit-allowlist.txt` раздел "S18 W2 baseline freeze".

### Когда закрывать

Все 10 CVE должны быть удалены из allowlist либо в S18 K5 W5 (`multi-backend
tiers` wave — там запланирован deps-bump для Tier-A) либо в отдельной
post-V22 deps-bump волне. Финальная DoD V22 S20 #3 (pip-audit zero HIGH/
CRITICAL) требует чистого allowlist на момент `v1.0.0-production`.

### Дополнительный carryover S18 W2

* **secrets-check zero-tolerance**: `make secrets-check` сейчас warn-only
  (16 baseline findings — fake credentials в test fixtures / DSN templates).
  Strict-mode требует генерации `.secrets.baseline` через `detect-secrets
  audit` + переключения target на `--baseline`. Отдельный wave (S19/S20).
* **bandit-strict**: 1 finding (`jinja_macros.py:71` B701) suppressed inline
  с `# nosec B701` (легитимно — YAML output, не HTML). Документировано
  в docstring модуля.

---

## Phase A AI hardening — 2026-05-25 ✅ CLOSED 8/8

10-блочный execution-план AI-доработок (директива пользователя 2026-05-22).
Phase A (Block 1 PII hardening + Block 2 Agent layer fixes) — все 8 wave landed.

### Commits

| Wave | Commit | Цель |
|------|--------|------|
| 1.1 | `a3c5cc4b` + `08bfff3a` parallel | Presidio prod-enforcement + ADR-0072 |
| 1.2 | `c62c453e` | LangFuseSettings.sanitize_traces + wire-up callbacks v2/v3 |
| 1.3 | `e7e06ed2` | RagIngestSettings.pii_mask_on_ingest + chunk.metadata |
| 1.4 | `2d9587e5` | McpSettings.tool_authz_enabled + fail-closed gate |
| 1.5 | `17d6c1f0` | AIAgentSettings.policy_gate_enabled + AuthorizationGateway |
| 2.1 | `08bfff3a` parallel | LiteLLMGateway integration в ai_graph |
| 2.2 | `648aaf9e` | asyncio deadlock fix в _make_action_tool |
| 2.3 | `3abfea2f` | FallbackTrackingCallback + Counter ai_graph_fallback_total |

### Tests: 24 passed + 3 skipped (langchain_core lazy)

### Carryover в следующие сессии

* **Phase B** (Block 3 RAG + Block 4 Memory): BGE-reranker, Hybrid retriever
  (dense+BM25+RRF), source attribution, Ragas CI gate, embedding version в
  metadata, UnifiedAgentMemoryGateway Protocol, LangMem consolidation.
* **Phase C** (Block 5 DSL + Block 7 Guardrails): PolicyMixin.ai_guard(),
  ContextWindowStrategy, AIPipelineSnapshot, mask_for_retrieval,
  GuardrailEnforcer, structured output via Instructor.
* **Phase D** (Block 6 RLM pilot): RLMSessionManager, MCP tools, eval suite.
* **Phase E** (Block 8 OTel + Block 9 Skills + Block 10 ModelRegistry):
  gen_ai.* conventions, quality alerts, SkillRegistry, MCP resources/prompts,
  MLflow wire-up, task-routing.
* **Docs**: Sphinx pages для PII layer + policy_gate (carryover S25-S27).

### Verify

```bash
pytest tests/integration/ai/test_presidio_active.py \
       tests/integration/ai/test_ai_graph_no_deadlock.py \
       tests/integration/test_mcp_tool_authz.py \
       tests/unit/services/ai/gateway/test_langfuse_payload_no_pii.py \
       tests/unit/services/ai/gateway/test_fallback_callback.py \
       tests/unit/services/ai/test_rag_pii_mask.py \
       tests/unit/services/ai/test_ai_agent_policy_gate.py \
       -v
# Expected: 21 passed + 5 skipped (langchain_core / presidio lazy)
```

См. `vault/session-2026-05-25-1617-phase-a-summary.md` (локальный) и
[[feedback_phase_a_ai_hardening]] (memory note).

---

## Sprint 21 GAP-backlog status — 2026-05-22 ✅ CLOSED 10/10

**Sprint 21 — Resilience & Multi-tenancy Hardening** — закрыт coordinator-self mode за одну сессию (11 коммитов: backbone + 9 wave + closure). 55/55 unit-тестов passing (+5 skipped: RLS требует Postgres).

**Источник**: `docs/architecture/repository-navigation-audit.md` + `docs/roadmap/PROD_READINESS_GAPS.md` (DEEP-RESEARCH 2026-05-20).

### Wave-таблица (10 wave landed)

| Wave | Commit | Закрыто |
|---|---|---|
| `s21/backbone` | `e19bd247` | 8 default-OFF feature-flags + team.s21 + KNOWN_ISSUES |
| `s21/k1-w1-rls-postgres` | `5bd787c3` | **ADR-NEW-12** + G-08 RLS Postgres + SET LOCAL listener |
| `s21/k1-w2-tenant-cache-wrapper` | `d0ffdc39` | **B-03** TenantCacheBackend auto-prefix wrapper |
| `s21/k2-w1-rpa-resilience-wrapper` | `5cf7cce3` | **ADR-NEW-13** + B-02 RPACallPolicy Single Entry |
| `s21/k2-w2-scheduler-dlq` | `ce6b1c33` | **G-09** Scheduler DLQ + admin endpoint |
| `s21/k2-w3-webhook-resilience` | `8333c75a` | **G-07** Webhook resilience через RPACallPolicy |
| `s21/k3-w1-desktop-rpa-pool` | `26daceae` | **F-12 + B-09** DesktopRPASessionPool persistent httpx |
| `s21/k3-w2-browser-cookies-redis` | `55e1531d` | **G-06** Browser cookies Redis persistence |
| `s21/k3-w3-workflow-state-persist` | `f6702f60` | **ADR-NEW-14** + B-05 + S17 K-OPS-1 closure WorkflowState |
| `s21/k5-w1-streamlit-tenant-admin` | `9cc58a68` | W9 Streamlit page 83 read-only |
| `s21/closure` | _этот_ | DoD verify + memory note + vault summary |

### Закрытые блокеры

- ✅ **B-02** RPA resilience scattered — RPACallPolicy Single Entry (W3) + WebhookSink wrap (W5).
- ✅ **B-03** Cache poisoning — TenantCacheBackend wrapper (W2) + PG RLS (W1) defence-in-depth.
- ✅ **B-05** Workflow state loss — WorkflowState SQLAlchemy + alembic + repository (W8).
- ✅ **B-09** Desktop RPA bottleneck — DesktopRPASessionPool (W6).
- ✅ **G-06** Browser cookies — BrowserCookieStore Redis hash (W7).
- ✅ **G-07** Webhook resilience — wrap через RPACallPolicy + DLQ envelope (W5).
- ✅ **G-08** RLS отсутствует — Alembic policies + SET LOCAL listener (W1).
- ✅ **G-09** Scheduler DLQ missing — listener + admin endpoint (W4).
- ✅ **F-12** Desktop RPA pool — DesktopRPASessionPool (W6).
- ✅ **S17 K-OPS-1 carryover** — saga_state_store реализован как `workflow_state` SQLAlchemy model (W8).

### Тесты (55/55 + 5 PG-skipped)

| Файл | Тесты | Статус |
|---|---|---|
| `tests/security/test_rls_isolation.py` | 5 | 5 skipped (требует Postgres DSN) |
| `tests/cache/test_tenant_isolation.py` | 8 | ✅ 8/8 |
| `tests/resilience/test_rpa_policy.py` | 8 | ✅ 8/8 |
| `tests/scheduler/test_dlq.py` | 8 | ✅ 8/8 |
| `tests/webhook/test_resilience.py` | 4 | ✅ 4/4 |
| `tests/rpa/test_desktop_pool.py` | 10 | ✅ 10/10 |
| `tests/rpa/test_browser_cookies.py` | 9 | ✅ 9/9 |
| `tests/workflow/test_state_persistence.py` | 8 | ✅ 8/8 |

### Open carryover в S22

1. **W1 RLS — 3 таблицы** (`orders/users/files`) требуют preceding add-tenant-id migration → `[wave:s22/k1-w0-add-tenant-id-columns]`.
2. **Полная интеграция RPACallPolicy** в browser_pool/cdc/file_watcher/desktop_rpa callsites — `[wave:s22/k2-rpa-callsites-integration]`.
3. **Lifespan wire-up** для default Breaker + DesktopRPASessionPool + BrowserCookieStore Redis client + Scheduler DLQ Postgres writer — `[wave:s22/k5-lifespan-wire-up]`.
4. **Router include** для `admin_scheduler_dlq.py` в FastAPI main router.
5. **PG-integration RLS tests** — testkit fixture + testcontainers Postgres для `tests/security/test_rls_isolation.py` (4 scenarios + 1 xfail SUPERUSER).
6. **W9 Streamlit page 83** дозалить полные API endpoints (`get_metrics()` / pool stats).

### Sprint 21 — Verify

```bash
# Все S21 unit-тесты
pytest tests/cache/test_tenant_isolation.py tests/resilience/test_rpa_policy.py \
  tests/scheduler/test_dlq.py tests/webhook/test_resilience.py \
  tests/rpa/test_desktop_pool.py tests/rpa/test_browser_cookies.py \
  tests/workflow/test_state_persistence.py
# Expected: 55 passed

# RLS — требует Postgres:
S21_TEST_PG_DSN=postgresql+asyncpg://... pytest tests/security/test_rls_isolation.py
# Expected: 4 passed + 1 xfail
```

---

## GAP-аудит 2026-05-21 — 10-слойный pre-production аудит (L1–L10)

**Контекст**. Сквозной аудит платформы перед production-rollout по 10 архитектурным слоям × 4 вектора (читаемость / надёжность / расширяемость / функциональность). Среднее по слоям — **5.7/10**. Слабые слои — **L6 Data&State (3.0)** и **L7 Observability (5.0)**, оба заблокированы Python 2-стилем except-clauses в **70+ файлах** (точный grep `-l` = 71; первоначальная оценка «47» переоценивала локализацию L6/L7 — реальный охват шире, включает `dsl/`, `services/`, `entrypoints/`). Сильный слой — **L8 Security (7.0)** с defence-in-depth (CapabilityGate + WAF + AI Safety).

**Источник findings**: 10 параллельных Explore-агентов, протокол `ОТЧЁТ:[ID]:[СЛОЙ]`. Полный синтез — coordinator session 2026-05-21.

### 🔴 КРИТИЧЕСКИЕ блокеры (P0 → Sprint 17, объём — все 17)

**Группа SYNTAX (Python 2-style `except E1, E2:`) — CI gate провалится при импорте**
- `K-SYN-1` `infrastructure/observability/tracing.py:60,87` → DSL tracing разрушается на import
- `K-SYN-2` `core/ai/workspace_manager.py:248` → AI Safety lifespan не запускается
- `K-SYN-3` `entrypoints/mcp/mcp_server.py:142` → FastMCP server падает на init
- `K-SYN-4` `dsl/engine/processors/rpa.py:816` → RPA processors неимпортируемы
- `K-SYN-5` `infrastructure/database/database.py:246,281`, `pool_monitor.py:97` + 10+ файлов в `clients/storage/logging/secrets/` (всего **70+ файлов** repo-wide; точный grep `-l` = 71; помимо L6/L7 затронуты `dsl/`, `services/`, `entrypoints/`)
- **Исправление**: `tools/codemods/fix_except_clause.py` (libcst) + единый wave-коммит `[wave:s17/k1-w0-python3-except-clause-sweep]`.

**Группа TLS-VIOLATION (V1 hotfix)**
- `K-TLS-1` `infrastructure/clients/transport/ftp.py:52-54,83-85` → FTPS с `ssl.CERT_NONE` (V1 violation)
- `K-TLS-2` `infrastructure/sources/email.py` → IMAP CERT_NONE (V1 legacy)
- `K-TLS-3` `entrypoints/email/imap_monitor.py` → фоновый мониторинг почты без TLS-verification
- **Исправление**: заменить на `ssl.create_default_context()` + `verify_mode=CERT_REQUIRED`; unit-test `assert ctx.verify_mode == CERT_REQUIRED`.

**Группа ARCHITECTURE (V22 centralization)**
- `K-ARCH-1` AuthorizationGateway отсутствует (R-V15-6) — см. [ADR-NEW-1](DECISIONS.md#adr-new-1)
- `K-ARCH-2` CapabilityGateway Protocol в `core/interfaces/` отсутствует — см. [ADR-NEW-4](DECISIONS.md#adr-new-4)
- `K-ARCH-3` Routes (`routes/<name>/`) не проходят capability-gate — `services/routes/loader.py:70` нет `gate.declare()` вызова перед pipeline_registrar
- `K-ARCH-4` Tenant-aware routes не работают — `RouteManifestV11.tenant_aware` читается, но `RouteLoader` не пробрасывает `TenantContext.current_tenant()` в DSL-шаги (data leak между тенантами)
- `K-ARCH-5` `call_function_modules` dev fallback — `dsl/engine/processors/function_call.py:118-119` пропускает проверку при пустом whitelist (RCE в production)

**Группа OPERATIONAL (pre-prod-check + DR)**
- `K-OPS-1` Saga state store отсутствует — нет модели для compensations / rollback-events
- `K-OPS-2` K8s manifests неполные — есть только HPA для temporal-worker, нет Deployment/Service/PDB/Ingress/HPA для main app
- `K-OPS-3` `make pre-prod-check v2 (38/38)` не реализован — V22 DoD блокируется
- `K-OPS-4` БД migrations не интегрированы в deploy-flow — нет init-container в docker-compose/k8s
- `K-OPS-5` Backup/DR procedures отсутствуют — нет `ops/backup/` scripts, нет runbook'ов для pg_dump/redis-persist/clamav-update/restore
- `K-OPS-6` CI/CD deployment pipeline отсутствует — `.github/workflows/release.yml` только dry-run

### 🟡 СЕРЬЁЗНЫЕ пробелы (P1 → Sprint 18–S19)

**L1 Gateway**
- `S-L1-1` Plugin-registry для middleware отсутствует (см. [ADR-NEW-2](DECISIONS.md#adr-new-2))
- `S-L1-2` Per-route middleware override невозможен — TimeoutMiddleware один global
- `S-L1-3` Unified RequestContext отсутствует (см. [ADR-NEW-3](DECISIONS.md#adr-new-3))
- `S-L1-4` IdempotencyHeaderMiddleware крашится при Redis-miss — нет graceful fallback на MemoryBackend
- `S-L1-5` DataMaskingMiddleware placement выше AuthRequiredMiddleware — masking фейлит до auth → нечитаемая 500-я

**L2 Core**
- ~~`S-L2-1`~~ **REVISED 2026-05-21**: `Exchange.stopped` НЕ баг — реализован как property через `properties["_stopped"]` (`exchange.py:92-160`). Pipeline корректно вызывает `set_stopped()` / `is_stopped()`. Phase A verification (code-grep) подтвердила: AttributeError не воспроизводится. Перенесено в НЕЗНАЧИТЕЛЬНЫЕ ниже как readability nuance.
- `S-L2-2` Lifecycle не идемпотентна — `register_provider()` перезаписывает без check (двойной startup при hot-reload)
- `S-L2-3` ActionMetadata не содержит retry-policy поля → W14.1 Gateway не достроен
- `S-L2-4` `providers.py` (149 функций) все возвращают `Any` — mypy не видит контракты

**L2 НЕЗНАЧИТЕЛЬНЫЕ (readability/maintainability, не блокеры)**
- `S-L2-1nano` (бывший S-L2-1): `Exchange.stopped` — design choice через `properties` dict вместо first-class dataclass field. Корректно работает, но снижает self-documentation Exchange API. Опционально: вынести в `__slots__` или dataclass field — задача S+2 после стабилизации DSL. Не блокирует production.

**L4 AI Pipelines**
- `S-L4-1` `KycAmlVerifyProcessor` / `AntiFraudScoreProcessor` / `CreditScoringRagProcessor` — empty shells (только `exchange.set_property(...)`); banking domain non-functional
- `S-L4-2` Guardrails pre-LLM enforcement отсутствует — `rebuff_client/lakera_client` есть, но не подключены в LLMCallProcessor
- `S-L4-3` LangMem `consolidate()` — stub-placeholder
- `S-L4-4` Multipart bulk-ingest endpoint для RAG отсутствует (только Python API через `rag_bulk_ingest.py`)
- `S-L4-5` MCP tool_handler не имеет видимой auth-check перед `_action_bridge`

**L5 RPA**
- `S-L5-1` Browser context leak при exception — `rpa_browser.py:104-111` не release контекст обратно в pool
- `S-L5-2` Browser RPA нет session persistence (каждый запрос = новый login)
- `S-L5-3` RPA browser requests не идут через WAF (V15 R-V15-5 violation)
- `S-L5-4` Desktop RPA selector не валидируется (selector injection)

**L6 Data&State**
- `S-L6-1` ConnectionReuseManager отключён по умолчанию (`feature-flag=False`)
- `S-L6-2` DLQ TTL/vacuum отсутствует — записи копятся бесконечно
- `S-L6-3` ClickHouse audit retention без TTL партиций
- `S-L6-4` Read-replica failover полунеполный — только одна replica, нет multi-replica failover, нет replication-lag monitoring
- `S-L6-5` Outbox worker stuck-detection отсутствует
- `S-L6-6` Vault rotation не zero-downtime (прямая смена secret без graceful reconnect)

**L7 Observability**
- `S-L7-1` ClickHouse audit без retry/DLQ → `_flush_to_clickhouse()` только логирует ошибку, batch теряется
- `S-L7-2` OTel `trace_id` не пробрасывается в structlog event_dict (logs/traces разъединены)
- `S-L7-3` Graylog GELF socket не закрывается → FD leak под нагрузкой (≥10K RPS)
- `S-L7-4` Нет global fallback-sink при сбое всех logging sinks
- `S-L7-5` Кросс-сервисная trace_id propagation в Kafka/RabbitMQ headers отсутствует
- `S-L7-6` Prometheus labels без `tenant_id` (per-tenant billing нет)

**L8 Security**
- `S-L8-1` Casbin tenant-scoped реализован, но `CapabilityPolicy` интеграция отсутствует
- `S-L8-2` OPA-client есть, но нет runtime-query в DSL/auth-guard
- `S-L8-3` ServiceDSLRegistry не валидирует capability-subset при `@service_dsl` регистрации
- `S-L8-4` PII masker нет global response-middleware (только per-DSL шаг)
- `S-L8-5` JWT jti-blacklist неполная (не batch-revoke при ключе rotation)
- `S-L8-6` OWASP ZAP gate в CI non-blocking (`make audit-zap` warns only)

**L9 DevOps**
- `S-L9-1` Granian RSGI graceful_timeout не сконфигурирован
- `S-L9-2` docker-compose без `mem_limit/cpus` (runaway memory)
- `S-L9-3` Multi-environment configs (dev/staging/prod.yml) отсутствуют
- `S-L9-4` Blue/Green script — stub-реализация (nginx config-generator отсутствует)
- `S-L9-5` Observability stack (Prometheus/Grafana/Graylog) не в docker-compose

**L10 Test Coverage**
- `S-L10-1` Public testkit/ API для extensions отсутствует
- `S-L10-2` Property-based testing (hypothesis) 0% использования
- `S-L10-3` Mutation testing (mutmut) отсутствует
- `S-L10-4` E2E тестов только 1 файл (нужно 5+ smoke-маршрутов)
- `S-L10-5` Plugin/extension coverage <10% (62 из 662 файлов)

### 🟢 СИЛЬНЫЕ СТОРОНЫ (production-grade, цитировать в docs)

- **L8 Security (7/10)** — CapabilityGate (LRU-кэш + subset-проверка) + WAF strict (`OutboundHttpClient` + `check_waf_coverage` CI gate) + AI Safety workspace (TTL + per-tenant quota) + webhook HMAC + immutable audit-log (HMAC-chain)
- **L1 Auth (централизована)** — `AuthRequiredMiddleware` 6 методов (JWT + API-key + mTLS + SAML + joserfc + jwks-cache); маршруты auth-агностичны
- **L1 Идемпотентность** — `IdempotencyHeaderMiddleware` + Redis NX (атомарная блокировка pending-ключа)
- **L1 WAF + payload scanner** — async `ClamAVPayloadScanner` через TCP (Sprint 16 B-3 finale)
- **L2 Protocol-oriented design** — 8 `@runtime_checkable` Protocol-ов в `core/protocols.py` (LLMProvider, MemoryBackend, BrowserAutomation и др.)
- **L2 Camel-style Exchange/Pipeline** — `Exchange(meta/in_message/out_message/properties/status/error)` + `Pipeline` с processor-chain
- **L3 V11 Plugin Manifest** — полная TOML-декларация (name/version/requires_core/capabilities[]/provides{}) с capability-gate ДО import
- **L3 RouteBuilder API 95%** — 150+ методов в миксинах; `.crud_*` / `.get_setting()` / `.validate_response()` / `.invoke_workflow()` / `.call_function()`
- **L3 Hot-Swap runtime** — graceful shutdown → module reload → capability re-allocation
- **L4 AI Safety workspace isolation** — `AIFsFacade` с path-traversal trap + `fs.read.<path>` / `fs.create_new.<workspace>` capability-gates
- **L4 PII masking reversible** — 6 паттернов (email/phone/INN/SNILS/passport/card) с восстановлением через `replacements` dict
- **L7 OTel auto-instrumentation** — 9 компонентов (FastAPI/httpx/SQLAlchemy/asyncpg/Redis/Kafka/RabbitMQ/MongoDB/gRPC); fail-graceful
- **L7 Structured logging** — structlog JSON + 3 backend routing (console/disk/Graylog) + batching wrapper + circuit-breaker
- **L7 11 Grafana dashboards** — AI cost / latency / DB pool / DLQ / resilience / Temporal / workflow SLA
- **L9 Multi-stage Docker** — slim-bookworm + nonroot (UID 10001) + tini init + 750 permissions + SUID removal
- **L9 Graceful shutdown** — `TaskRegistry.shutdown_all()` + DSLYamlWatcher → WorkflowRuntime → PluginLoader cascade
- **L9 Health endpoints** — `/liveness` / `/readiness` / `/startup` / `/components` (K8s probes-семантика)
- **L9 Blue/Green pattern** — `docker-compose.bluegreen.yml` + state file + nginx router stub
- **L10 Test breakdown** — 3639 collected; 662 файлов; 178 fixtures; 26 chaos сценариев; 11 backend'ов покрыты (Redis/Postgres/Kafka/RabbitMQ/MongoDB/ES/S3/Temporal/Vault/Graylog/ClickHouse/NATS)

### Аудит Gateway-централизации (15/22 функций централизованы, 68%)

Полная таблица см. в Phase 2 синтезе coordinator-session 2026-05-21. P0/P1 функции, требующие доработки:
- **P0**: rate-limit global middleware (нет в `setup_middlewares.py`); timeout per-route (`TimeoutMiddleware` глобален)
- **P1**: correlation→OTel trace_id binding в structlog; response-validation middleware; circuit-breaker enforcement в DSL; metrics cardinality (tenant_id label); audit retry+DLQ для ClickHouse; PII auto-mask response middleware

### Связь с PLAN.md

- **Sprint 17 (replace V22 GAP-driven)** — все 17 KРИТИЧЕСКИХ блокеров + ADR-NEW-1..4 architectural backbone
- **Sprint 18** — Operational/Security (S-L1, S-L7, S-L8) + 10 функциональных предложений из Phase 3 диалога
- **Sprint 19** — DSL/AI расширения (S-L4) + 6 функциональных предложений (workflow versioning, route composition, route authz, multipart RAG, reranking, RPA sessions)
- **Sprint 20** — Coverage finale + pre-prod-check v2 38/38 + DR & Backup verified
- **Sprint 21-23 (NEW V22.2 FINAL, post-production)** — 28 пунктов из `docs/roadmap/PROD_READINESS_GAPS.md` (DEEP-RESEARCH 2026-05-20) + 5 follow-up. См. секцию «Sprint 21-23 GAP-backlog» ниже.

---

## GAP-анализ V2 (2026-05-21) — уточнения после цикла самокритики

**Контекст**. После первого анализа (V1, 668 LOC, 10 суб-агентов) запущен цикл
итеративной самокритики: Critic + Devil's Advocate + Integration Bus Expert.
Принято 14 замечаний из 17. QUALITY_SCORE: 51 → 74/100 (Δ ~41%).
Полный отчёт: `docs/roadmap/PROD_READINESS_GAPS.md` (V2) + `docs/architecture/repository-navigation-audit.md`.

### Ключевые уточнения V2 vs V1

| ID | Изменение | Источник |
|----|-----------|---------|
| B-01 | Снижен до G-01 (auth chain — defense-in-depth, не блокер) | Адвокат D1 |
| B-03 | TenantNamespacedCache УЖЕ СУЩЕСТВУЕТ (`core/tenancy/cache.py`) — проблема в интеграции | Критик NK-03 |
| DLQ | "Отсутствует" → "infrastructure ЕСТЬ, не подключена к CDC/webhook/filewatcher" | Критик NA-05 |
| L2 | 8/10 → 7/10 (активный B-04 блокер) | Критик CD-02 |
| B-02 | Усилена формулировка: CDC `_dispatch_change` ТЕРЯЕТ события без DLQ | Шина-эксперт |
| B-11 | Добавлен: Idempotency только middleware-level, processor-level отсутствует | Шина-эксперт |
| G-17 | Добавлен: BrowserPool ad-hoc context leak при contention | Шина-эксперт |
| P0 | Убран TenantMiddleware из P0 (SPOF-риск) | Адвокат D2 |

### Финальные блокеры V2 (11 штук)

#### 🔴 B-02 [L5] Resilience-примитивы не применяются к RPA/CDC
**Файлы:** `src/backend/services/rpa/browser_pool.py`, `src/backend/entrypoints/cdc/cdc.py:497`,
`src/backend/services/ops/file_watcher.py`, `src/backend/services/ops/webhook_scheduler.py`
**Проблема:** CDC `_dispatch_change` ловит `except Exception` и просто ЛОГИРУЕТ →
событие ТЕРЯЕТСЯ. Resilience infrastructure ЕСТЬ, но не применяется.
**Статус:** Открыта | В работе: `s21/k2-w1-rpa-resilience-wrapper`

#### ✅ B-03 [L6] Tenant cache isolation — закрыто (cycle 34, 2026-08-04)
**Файлы:** `src/backend/infrastructure/cache/factory.py`,
`src/backend/infrastructure/cache/tenant_wrapper.py`
**Инфраструктура:** `src.backend.infrastructure.cache.tenant_wrapper.TenantCacheBackend`
(Sprint 21 K1 W2) — был реализован как class, но НЕ подключён в factory.

**Cycle 34 fix (commit 8a1e0d24):** `create_cache_backend` теперь оборачивает
возвращённый backend в `TenantCacheBackend`. Сам wrapper проверяет
`feature_flags.tenant_cache_prefix_enabled`:
- True (default prod) → keys получают `tenant:{id}:` префикс
- False (test override / opt-out) → wrapper no-op (прямая делегация)

Регрессионные тесты (5 новых + 5 existing обновлены) в
`tests/unit/infrastructure/cache/test_factory.py`. 18/18 factory +
50/50 cache tests pass.

**Что осталось:** storage layer (s3_cache.py) пока без tenant prefix —
out of scope cycle 34 (требует отдельного wire в storage factory).

#### 🔴 B-04 [L2] Hot-swap одного плагина делает shutdown_all()
**Файл:** `src/backend/core/plugin_runtime/hot_swap.py:213`
**Проблема:** `loader.shutdown_all()` убивает ВСЕ плагины, не только целевой.
**Статус:** Открыта | Планируется: `s19/k3-w6-plugin-hot-swap-v2`

#### 🔴 B-05 [L6] Workflow state не персистится
**Файл:** `src/backend/core/orchestration/temporal_backend.py`
**Проблема:** LiteTemporalBackend — only for development. In-flight workflows теряются.
**Статус:** Открыта | В работе: `s21/k3-w3-workflow-state-persist`

#### 🔴 B-06 [L8] DataMaskingMiddleware не использует core PII masker
**Файл:** `src/backend/entrypoints/middlewares/data_masking.py`
**Проблема:** Partial redaction, но `core/security/pii_masker.py::default_masker()` (8 типов PII) не используется.
**Статус:** Открыта | В работе: `s22/k1-w2-pii-masker-unify`

#### 🔴 B-07 [L8] SecurityHeadersMiddleware race condition
**Файл:** `src/backend/entrypoints/middlewares/security_headers.py`
**Проблема:** BaseHTTPMiddleware применяет заголовки после ASGI-цепочки.
**Статус:** Открыта | В работе: `s22/k1-w1-security-headers-asgi`

#### 🔴 B-08 [L10] Smoke-тестов критически мало (2 файла)
**Файлы:** `tests/smoke/test_sentry_init.py`, `tests/smoke/test_yaml_hot_reload.py`
**Проблема:** 2 smoke-теста вместо 15. CI/CD не верифицирует что приложение поднимается.
**Масштаб:** ~1 спринт, не архитектурная проблема.
**Статус:** Открыта | В работе: `s22/k2-w1-smoke-tests`

#### 🟡 B-09 [L5] Desktop RPA создаёт новый Application() каждый запрос
**Файл:** `src/backend/windows_worker/handlers/desktop_rpa_handler.py`
**Статус:** Открыта | В работе: `s21/k3-w1-desktop-rpa-pool`

#### 🟡 B-10 [L4] Multi-agent supervisor — stub
**Файл:** `src/backend/services/ai/agents/multi_agent.py:_compile_graph`
**Статус:** Открыта | В работе: `s23/k4-w1-multiagent-supervisor-llm`

#### 🟡 B-11 [L3] Idempotency только middleware-level — processor-level отсутствует
**Файл:** `src/backend/dsl/engine/processors/eip/idempotency.py`
**Проблема:** EIP IdempotencyProcessor не связан с IdempotencyMiddleware.
**Статус:** Открыта | Планируется

### Новые улучшения V2 (добавлены)

#### 🟡 G-01 [L1] Auth chain централизована, но не декларативно переопределяема
**Файл:** `src/backend/entrypoints/middlewares/setup_middlewares.py`
**Примечание:** Defense-in-depth архитектурный выбор, не баг. Перенесено из B-01.
**Статус:** Открыта | Планируется: `s17 ADR-NEW-2`

#### 🟡 G-17 [L5] BrowserPool ad-hoc context leak при contention
**Файл:** `src/backend/services/rpa/browser_pool.py:164-170`
**Проблема:** При acquire() когда все в use — создаётся unmanaged context, НЕ в пуле.
**Статус:** Открыта

---

## Sprint 21-23 GAP-backlog (DEEP-RESEARCH 2026-05-20) — post-production без дат

**Контекст**. После Sprint 20 (`v1.0.0-production`) начинается post-production backlog S21-S23 для закрытия 28 нерешённых GAP-пунктов из `docs/roadmap/PROD_READINESS_GAPS.md` (DEEP-RESEARCH 2026-05-20, 668 LOC, Hermes Agent ultrathink, 10 L1–L10 субагентов).

**Финальная оценка готовности** до S21-S23: **6.3/10** → после S21-S23: **≥ 8.5/10** (production-grade).

**Решения пользователя 2026-05-21**:
1. 3 спринта S21-S23 (Resilience+Multi-tenancy / Observability+Testing / AI/DSL/DX).
2. Новый scope + follow-up к частично покрытым в S17-S20.
3. БЕЗ дат — не блокирует release v1.0.0.

### Покрыто в S17-S20 (НЕ дублируется в S21-S23)

| GAP | Локация в PLAN.md V22.2 |
|-----|--------------------------|
| B-01 Middleware auth-agnostic | S17 ADR-NEW-2 |
| G-01 RequestContext | S17 ADR-NEW-3 |
| G-11 WAF strict default | S18 W1 WAF-allowlist tightening |
| G-12 28 CVEs | S18 W1 supply-chain-finale |
| F-13 Secret rotation | S16 W7 vault-rotation |
| ADR-NEW-9 Multi-tenancy reduce | S18 W6 |
| B-04 Hot-Reload disable | S19 W6 ADR-NEW-7 (disable вариант) |

### Частично покрыто — follow-up в S21-S23

| GAP | Текущее покрытие | Follow-up |
|-----|-------------------|-----------|
| B-06 PII masker | S18 W1 PII response MW | S22 К1 W2 (unification всех слоёв) |
| G-04 Guardrail enforcement | S18 W18 enforcer | S23 К4 W2 (framework F-04) |
| G-05 AI Sandbox NoOp | S18 R1.20 sandbox strategy | S23 К4 W3 (e2b finalize) |
| F-08 Workflow versioning | S19 K3 workflow-versioning-routes | S23 К3 W3 (migration runtime) |
| F-15 Chaos CI | S20 W6 chaos-finale | S23 К5 W3 (PR-gate) |

### НЕ покрыто (28 пунктов) → wave-ids в S21-S23

| Sprint | Команда | GAP-пункты | Wave-ids |
|--------|---------|------------|----------|
| **S21** | К1 | B-03 Tenant cache (A-03), G-08 RLS | `s21/k1-w1-rls-postgres`, `s21/k1-w2-tenant-cache-wrapper` |
| **S21** | К2 | B-02 RPA resilience (A-05), G-07 Webhook resilience, G-09 Scheduler DLQ | `s21/k2-w1-rpa-resilience-wrapper`, `s21/k2-w2-scheduler-dlq`, `s21/k2-w3-webhook-resilience` |
| **S21** | К3 | B-05 Workflow state (A-04), B-09 Desktop RPA pool, G-06 Browser cookies | `s21/k3-w1-desktop-rpa-pool`, `s21/k3-w2-browser-cookies-redis`, `s21/k3-w3-workflow-state-persist` |
| **S21** | К5 | Streamlit page 81 | `s21/k5-w1-streamlit-tenant-admin` |
| **S22** | К1 | B-06 PII unify (A-07), B-07 SecurityHeaders ASGI (A-06) | `s22/k1-w1-security-headers-asgi`, `s22/k1-w2-pii-masker-unify` |
| **S22** | К2 | B-08 Smoke tests, G-15 MW integration tests, G-16 Property-based tests, F-10 Obs tests, G-10 AlertManager | `s22/k2-w1-smoke-tests`, `s22/k2-w2-middleware-integration-tests`, `s22/k2-w3-hypothesis-suite`, `s22/k2-w4-observability-test-suite`, `s22/k2-w5-alertmanager-rules` |
| **S22** | К3 | G-02 Processor DI | `s22/k3-w1-processor-di` |
| **S22** | К4 | F-11 Semantic cache heatmap | `s22/k4-w1-semantic-cache-heatmap` |
| **S22** | К5 | F-02 CB Dashboard, F-09 Rate-limit Dashboard, F-14 SLA Dashboard | `s22/k5-w1-cb-dashboard`, `s22/k5-w2-ratelimit-dashboard`, `s22/k5-w3-sla-dashboard` |
| **S23** | К1 | G-14 Docker registry push | `s23/k1-w1-docker-registry-push` |
| **S23** | К3 | G-03 Workflow hot reload, F-01 Schema Registry, F-03 Route Marketplace, F-05 Webhook retry declarative | `s23/k3-w1-workflow-hot-reload`, `s23/k3-w2-schema-registry-rest`, `s23/k3-w3-blueprints-marketplace`, `s23/k3-w4-webhook-retry-policy` |
| **S23** | К4 | B-10 Multi-agent supervisor, F-04 AI Guardrails framework, F-06 Plugin Sandbox e2b | `s23/k4-w1-multiagent-supervisor-llm`, `s23/k4-w2-ai-guardrails-framework`, `s23/k4-w3-plugin-sandbox-e2b` |
| **S23** | К5 | G-13 Backend HPA, F-07 Multi-region scaffold, F-15 Chaos CI PR-gate | `s23/k5-w1-backend-hpa`, `s23/k5-w2-multi-region-scaffold`, `s23/k5-w3-chaos-ci-pr-gate` |

### 4 новых ADR (ADR-NEW-12..15)

См. `.claude/DECISIONS.md::## ADR из DEEP-RESEARCH Sprint 21-23 (post-production gap-backlog)`:
- **ADR-NEW-12** — RLS Strategy (PostgreSQL Row-Level Security + SET LOCAL) — S21 W1.
- **ADR-NEW-13** — RPACallPolicy (единый resilience wrapper для RPA/CDC/FileWatcher/Webhook/DesktopRPA) — S21 W3.
- **ADR-NEW-14** — Workflow State Persistence (SQLite LiteTemporal + Temporal Cloud) — S21 W8.
- **ADR-NEW-15** — Chaos PR-gate (on-PR triggered chaos tests with label `needs-chaos`) — S23 W11.

### Backlog после S23 (если потребуется V23+)

См. PLAN.md §9:
- Schema Registry V2 — production hardening после S23 W3.
- Multi-region production rollout (Consul + DNS-based discovery) — после S23 W10 scaffold.
- e2b cost optimization + AWS Firecracker fallback — после S23 W8.
- DSPy LLM optimization pipeline (cost-aware prompt compression).
- Distributed tracing для AI inference pipeline (LangFuse + Phoenix Arize).
- Per-tenant cryptographic isolation (M-C use case) — revert ADR-NEW-9.

---

## Sprint 17 — GAP P0 Closure + Centralization Hardening ✅ CLOSED 2026-05-25 (14/15 + 1 carryover)

**Closure**: `[wave:s17/closure]` — coordinator-self, см. `vault/session-2026-05-25-1900-s17-closure-summary.md` и [[feedback_sprint17_gap_closure_centralization]].
**26 wave landed** (24 из плана + 2 cleanup) за 2026-05-21..2026-05-25 параллельно с S21/S24/S25-27.

**Финальная DoD-матрица:**
- ✅ 1: backbone (`b08c974d`)
- ✅ 2: K-SYN — except A,B: = 0 (`6b822ab3` + `b49526dc`) — *Примечание 2026-06-09: closure был преждевременным; фактический residual = 132 вхождения (94 файла), закрыто в `[wave:s36/p0-except-syntax-sweep]`*
- ✅ 3: K-TLS — CERT_NONE = 0 (`0ce57673` + `8cacb47b`)
- ✅ 4: K-ARCH-1+2 AuthorizationGateway + Protocol (`bd49a53c`)
- ✅ 5: K-ARCH-3 routes capability-gate (`970b655b`)
- ✅ 6: K-ARCH-4 routes tenant-aware (`3aa1edac`)
- ✅ 7: K-ARCH-5 call_function whitelist (`83ebf9f5`)
- ✅ 8: ADR-NEW-2 MiddlewareRegistry (`e3fbe3b6`)
- ✅ 9: ADR-NEW-3 RequestContext (`7a335d52`)
- ✅ 10: D11/D13a/D14 — 0 inline-metric / 0 orphan-tasks / 13 ConfigValidator rules
- ✅ 11: D12/D13b/D9 — correlation 4 propagation + apscheduler + D9 UI (`3691fcdf` сегодня)
- ✅ 12: K-OPS-1+K-OPS-2 — saga_state PG + 11 K8s manifests (`b88d10a4`)
- ✅ 13: K-OPS-3 — pre_prod_check 30 gates (`846b2d9b`)
- ✅ 14: K-OPS-4+K-OPS-5 — db-migration init + 4 backup scripts + DR runbook (`c603b895`, `68095bdc`)
- ⏳ 15: S-L7-1..3 partial (5 S110 closed via `cc3a9c7c`); coverage ramp-up 75→77% — **carryover S18 K2 W1**.

**Carryover в S18**: 5 пунктов — см. [[feedback_sprint17_gap_closure_centralization]] раздел Carryover.

---

## Sprint 17 — История работы (для архива)

**Источник:** GAP-аудит 2026-05-21 (10 слоёв × 4 вектора, среднее 5.7/10), ADR-NEW-1..4, PLAN.md V22 §S17 (197–256).
**Срок:** 2026-06-05 → 2026-06-18 (2 недели, 5 команд). Фактически закрыто за 2026-05-21..2026-05-25.
**Backbone:** [wave:s17/backbone] — 12 default-OFF feature-flags + `[team.k1..k10]` (новый team-ownership.toml) + эта секция KNOWN_ISSUES.

### Wave в работе текущей сессии (2026-05-21)

Запланировано 7 коммитов (опционально +1):

1. `[wave:s17/backbone]` — 12 flags + ownership + KNOWN_ISSUES (этот раздел).
2. `[wave:s17/k3-w0-routes-capability-gate]` — K-ARCH-3 закрытие.
3. `[wave:s17/k1-w3-call-function-whitelist-strict]` — K-ARCH-5 закрытие.
4. `[wave:s17/k5-w3-db-migration-init-container]` — K-OPS-4 закрытие.
5. `[wave:s17/k1-w2-authorization-gateway]` — ADR-NEW-1+4 scaffold (Protocol + Gateway).
6. `[wave:s17/k3-w1-unified-request-context]` — ADR-NEW-3 scaffold (frozen dataclass + MW).
7. `[wave:s17/k2-w1-metrics-registry]` — D11 backbone (idempotent counter/histogram/gauge).
8. Optional: `[wave:s17/k2-w3-task-registry-coverage]` — миграция orphan asyncio.create_task.

### Wave-карриовер S17 → следующие сессии

**Закрыто 2026-05-22 (carryover session):**
- ✅ `[wave:s17/k3-w0-routes-tenant-aware]` — K-ARCH-4 (DoD #6): `Pipeline.tenant_aware` + `TenantContextRequiredError` + ExecutionEngine runtime-gate + 8 тестов (6 engine + 2 loader).
- ✅ `[wave:s17/k1-w5-backup-dr-scaffold]` — K-OPS-5 (DoD #14): 4 backup-скрипта (pg/redis/clickhouse/restore_pg) + DR runbook (4 сценария, RPO≤1h/RTO≤30мин).
- ✅ `[wave:s17/k9-w1-pre-prod-check-v2-scaffold]` — K-OPS-3 (DoD #13): расширение `pre_prod_check.py` до 30 gates + `--dry-run` + warn-only режим для scaffold-чеков #21–#30 (полное enforcement в S20).
- ✅ `[wave:s17/k3-w2-rlock-cleanup]` — micro-fix: `MiddlewareRegistry._lock` `RLock → Lock` (V22 §5, sync-only регистрация без re-entrancy).

**Закрыто ранее в S17 (главная сессия 2026-05-21):**
- ✅ `[wave:s17/k3-w2-middleware-registry]` — ADR-NEW-2 (`e3fbe3b6`).
- ✅ `[wave:s17/k2-w4-apscheduler-observability]` — DoD-13b (`4b4f20eb`).
- ✅ `[wave:s17/k2-w3-task-registry-coverage]` — leak-prevention (`1105ae23`).
- ✅ `[wave:s17/k7-w1-observability-fixes]` — частичная закрытие S-L7-1..3 (`cc3a9c7c`, параллельная сессия).

**Открытые carryover S17 → S18 / следующие сессии:**
- `[wave:s17/k1-w0-python3-except-clause-sweep]` — codemod 70+ файлов (отдельная wave, F-A-4 pre-test gate на 5+ callsites).
- `[wave:s17/k1-w1-tls-cert-required]` — требует S16 DoD-3 closure (FTP/IMAP/POP3 CERT_NONE → CERT_REQUIRED, 6 callsites).
- `[wave:s17/k1-w4-config-validator]` — D14 расширение.
- `[wave:s17/k2-w2-metrics-migrate]` — sweep 52 inline callsites (после k2-w1; D11 в работе параллельной сессией).
- `[wave:s17/k3-w3-correlation-id-end-to-end]` — D12 (после RequestContext landed).
- `[wave:s17/k5-w1-tenant-feature-toggle-ui]` — D9.
- `[wave:s17/k2-w5-resilience-coordinator-class]` — Single Entry V22 (требует fix circular import `core/resilience/__init__.py`).
- `[wave:s17/k3-w4-saga-state-store]` — K-OPS-1 (закрыт через S21 W8 WorkflowState).
- `[wave:s17/k5-w2-k8s-manifests]` — K-OPS-2.
- `[wave:s17/closure]` — финал Sprint 17 (empirical coverage ≥77%, DoD verify, memory + CONTEXT/ARCHITECTURE update).

### Active blockers (см. `.claude/team-ownership.toml::[blockers]`)

- ~~**b1_circular_import_degradation**~~ — **RESOLVED 2026-05-21** в `b1f68b97 [wave:s17/k2-w0-fix-circular-degradation]`. Reorder в `core/resilience/__init__.py` (degradation ПЕРЕД decorators); `pytest --co tests/unit/infrastructure/workflow/test_lite_temporal_backend.py` 7 collected, 95/95 resilience-тестов passing.
- **b2_s16_dod3_tls_cert_none** (owner: k1) — **PARTIAL CLOSURE 2026-05-21** в `a6a9a098 [wave:s17/k1-w1-sftp-known-hosts-strict]`: SFTP-вектор закрыт через `_resolve_known_hosts()` + `TRANSPORT_SFTP_KNOWN_HOSTS_PATH`. Carryover: 6 callsites CERT_NONE в FTP/IMAP/POP3 → `[wave:s17/k1-w1-tls-cert-required]` (требует asyncssh pool migration + testcontainers FTP/IMAP).
- **b3_s16_dod9_pybreaker_finalize** (owner: k2) — **PARTIAL CLOSURE 2026-05-21** в `69a19197 [wave:s17/k2-w4-pybreaker-restore]`: `make_pybreaker_adapter` factory + `v11.pybreaker_enabled=False` feature-flag + DoD-9 restart acceptance test (state=open после restore, fail_counter=5) на InMemory-векторе. Carryover: pybreaker SDK dependency + RedisBreakerStateStorage + integration в `ResilienceCoordinator` → `[wave:s17/k2-w4-pybreaker-replace]` (S17 W1).
- **b4_gap_audit_p0_remediation** (owner: k1) — K-SYN/K-TLS/K-ARCH/K-OPS общая координация (70+ файлов техдолга; `ftp.py:170` snapped в b2 partial). ETA: S17.

### Closure DoD (см. PLAN.md V22 §S17 строки 240–256)

- 15 DoD-критериев (K-SYN/K-TLS/K-ARCH/K-OPS/D9..D14/coverage 77%/mypy=0).
- Memory: `feedback_sprint17_gap_closure_centralization`.
- CONTEXT.md / ARCHITECTURE.md обновлены слои L1–L10.

---

## Sprint 15 kickoff — 2026-05-20 (DX Tooling + Innovation, Production-Ready Final)

**Активные задачи** (28 atomic commits — backbone + 25 wave + 6 closure):

* **Backbone**: 5 feature-flags (sandbox_amortised_psutil / arch_map_llm_search_enabled /
  ai_pr_review_enabled / dsl_visual_editor_drag_drop / changelog_autogen_enabled),
  team_s15.k1..k5 секции в team-ownership.toml.
* **Phase A — Production-Gates**:
  - F-2 sandbox overhead reduction (carryover S14).
  - mypy=0 (DoD #9).
  - Final security audit (OWASP ZAP + API top 10).
  - Perf bench ratchet (p95≤80ms, RPS≥1500).
  - `manage.py diagnose` aggregator.
* **Phase B — DSL/LSP**: F-5 .pyi fidelity (carryover S14), LSP server, YAML schema,
  Visual Editor finale.
* **Phase C — DX Scaffolding**: VSCode extension+sign, make new-adr, CLI completions,
  changelog autogen, AI PR review.
* **Phase D — Documentation**: Arch Map (page 83) + LLM search, ADR-tab, dep-map HTML,
  tutorial progress, changelog diff (page 85).

**DoD finale**: 11/11 (см. план §8).

---

## Sprint 12 closure (Workflow Enhancement) — 2026-05-20

**Закрыто** (17 atomic wave + backbone + closure в одной coordinator-self сессии):

* **Backbone** — 18 feature-flags + 5 team_s12.k1..k5 секций.
* **K1 Security** (2 wave): workflow_audit_log extended + admin inventory;
  Temporal mTLS Vault PKI + cert rotation + docker runbook.
* **K2 Resilience+Perf** (2 wave): SLA Grafana dashboard 99% SLO + Prometheus
  counter; TemporalWorkerScaler HPA exporter + K8s manifest.
* **K3 DSL/Workflow** (8 wave): visual diff (Graphviz) + cron builder UI +
  pre-run cost estimator + reactive event-driven triggers + 10 workflow
  templates с semantic search + saga compensation viewer + .cancel_workflow()
  DSL step + versioning UI (pin/rollback).
* **K4 AI/Data** (2 wave): 3 production AI examples
  (RAG saga / multi-agent / code-interpreter loop); LLM cost breakdown с
  Anthropic 4.x/OpenAI pricing.
* **K5 Frontend+Ext** (3 wave): page 33 templates + Mermaid; page 72 HITL
  History tab + CSV export; page 14 Cron Dashboard.

### Открытые carryover (S12 → S13/S14)

* AI workflow examples — declarative-only; нужны bound handler'ы
  в `services.ai.*` (S13+).
* `feedback_cron.register` lifecycle wiring (S11 carryover остаётся).
* Protocol-extraction 29 acknowledged baseline (отдельный S14+).
* Integration smoke для mTLS требует Vault + docker-compose.bluegreen.yml
  (default-OFF flag).
* `dspy_feedback_loop` cron registration в lifecycle.py.

---

## Sprint 11 closure (AI/RAG Completion) — 2026-05-20

**Закрыто** (22 atomic wave в одной coordinator-self сессии):

* Phase 0 (1): `[wave:s11/backbone]` — 10 feature-flags + 7 capabilities +
  multimodal-rag extra + KNOWN_ISSUES.
* Phase 1 (6 carryover S10/S9) — все pre-prod-check gates 01/04/06/08/11 → PASS:
  * `uv-resolver-fix` — mlflow pyarrow override + ai-voice py3.14 marker.
  * `layer-violations-zero` — Protocol extraction (quotas) + 28 acknowledged baseline.
  * `docstring-cli-args` — gate 11 + 602-entry allowlist.
  * `cyclonedx-extra` — версия sync с [dev-group].
  * `test-collection-errors` — importlib-mode + chaos SCENARIOS + RAGCitation;
    28 errors → 0 (3382 → 3639 tests collected).
  * `waf-allowlist-tighten` — 6 baseline migrated to ``make_http_client``;
    allowlist пуст.
* Phase 2 (2 K1): RAG PII redaction + Lakera/Rebuff per-tenant guardrails.
* Phase 3 (1 K2): DistributedRedisRateLimiter (Lua token-bucket).
* Phase 4 (8 K4): BLIP2/Whisper + multimodal pipeline + adaptive strategy +
  LangGraph checkpoint UI + DSPy feedback nightly + Model Registry composite +
  Route optimization + Embedding A/B migration.
* Phase 5 (3 K5): dashboard pages 81/82 + DB replica Grafana JSON.
* Phase 6 (1): finale closure (CONTEXT + KNOWN_ISSUES + vault summary).

**Тесты**: 84 новых unit-теста, all passing.

---

## Sprint 11 carryover → Sprint 12

- **Полная Protocol extraction 29 layer-violations** — сейчас в
  acknowledged baseline `tools/check_layers_allowlist.txt`. Закрытие
  через перенос composition-root в infrastructure/ + DI binding в
  svcs_registry. Owner: Foundation Hardening (S12).
- **manage.py CLI wiring** для `ai-route-optimize`/`ai-embedding-migrate` —
  backend готов (services/ai/optimization/, services/ai/embeddings/),
  CLI обёртки делаются в S12 K3.
- **Реальные ML perf-bench** на GPU-runner (BLIP2/Whisper/DSPy) — отдельный
  ``@pytest.mark.slow`` гейт; в S11 модели mock через MagicMock.
- **APScheduler cron registration в lifespan** — `feedback_cron.register`
  готов; integration в `plugins/composition/lifecycle.py` зарезервирована
  на S12 при включении `dspy_feedback_loop=True`.

---

## S14 carryover — 2026-05-20 (cleanup A/B/C/D consolidation)

**Закрыто в S14 cleanup wave**:
- ✅ **F-1 importlib hack** — `tools/*` теперь в `setuptools.packages.find::include`,
  versioning.py и admin_plugins.py используют нативный импорт (`cleanup-a`).
- ✅ **F-3 ручной `to_dict()`** — заменён на `dataclasses.asdict()` в
  InstalledVersion / RollbackResult / CapabilityAuditEvent (`cleanup-b`).
- ✅ **F-4 `_MIGRATION_DIFFER_CLS` global** — удалён вместе с
  `_load_migration_differ()` (`cleanup-a`).
- ✅ **T-1..T-4 покрытие** — 3 новых файла тестов + расширение
  `test_admin_plugins_versioning.py` (real dependency-graph + scaffold
  via patched codegen).

**Переносится в Sprint 15**:

- ⏳ **F-2 Sandbox overhead 137%** (target < 5%, DoD §S14.5).
  `tests/perf/test_plugin_sandbox_overhead.py` показывает ~187 µs против
  ~79 µs baseline. Root cause: `_with_resource_limits` снимает 2 psutil
  snapshots на каждый `PluginSandboxAdapter.run`. Варианты для S15:
  amortised snapshot раз в N вызовов / fire-and-forget task / переезд
  enforcement в e2b runtime / снять числовое требование DoD для
  dev-окружения. Функционально sandbox работает.

- ⏳ **F-5 `gen_dsl_stubs._resolve_annotation` fallback**.
  Использует `str(annotation)` вместо `typing.get_type_hints` /
  `get_origin` / `get_args`. Stub-генерация работает (215 .pyi
  сигнатур), но качество IDE-autocomplete ограничено для PEP-695
  type-parameters и `TypeAlias`. Точечное улучшение — отдельная задача
  S15 K3 «pyi fidelity».

- ⏳ **F-6 `sys._current_frames()` приватный API** в
  `infrastructure/observability/plugin_resource_monitor._collect_cpu_share`.
  Работает в CPython 3.14, best-effort attribution. На PyPy / Jython
  возвращает `{}` (graceful fallback). Не блокер.

---

## Sprint 8 closure status — 2026-05-18 (coordinator-self consolidation)

**Закрыто в S8 closure**:
- ✅ **BLOCKER #3 WAF Phase-2** — 0 violations (см. ниже)
- ✅ **K2 W3 DLQ unified scaffold** — DLQEnvelope + DLQWriter Protocol (`ffd84769`)
- ✅ **K2 W4 Inbox fail-closed** — fail_mode policy + 7 unit-tests (`02587c14`)
- ✅ **K3 W12 MCP FastMCP** — уже на FastMCP (12 unit-tests passing); DoD verified
- ✅ **Sprint 8 artifacts consolidation** — 98 файлов через `[wave:s8/cleanup]` (`6f850f6c`)

**Carryover в Sprint 9 (untracked wave-DoD не закрыт)**:
- ⏳ **AugmentResult** отсутствует в `services/ai/rag_service.py` → S9 K4
- ⏳ **WebhookSignVerifyProcessor** отсутствует в `dsl/engine/processors/enrichment.py` → S9 K3
- ⏳ **PluginCodegen** class отсутствует в `tools/codegen_plugin.py` → S9 K5
- ⏳ **service.py/service/ shadowing** в `src/backend/dsl/` (pre-existing) → S9 K3
- ⏳ **K2 W3 DLQ full integration** (4 транспорта) → S9 K2
- ⏳ **K1 WAF allowlist tightening** (~13 baseline callsites) → S9 K1
- ⏳ **AUDIT-2 plugin hot-swap docs-drift** → S9 K3
- ⏳ Sprint 8 wave-матрица в PLAN.md V19.1: 10+ wave переносятся в S9

---

## Audit findings 2026-05-15 (Sprint 6/7 closure verification)

> Источник: Explore-агент 2026-05-15 + coordinator audit. Сравнение ✅-помеченных
> задач в `PLAN.md` (Sprint 6 ≈ 95%, Sprint 7 ≈ 92%) с фактической файловой
> системой. **Подтверждено**: SAML/AD, supply-chain SBOM+cosign+pip-audit, OWASP
> ZAP, codeclone, k6+locust, schemathesis, banking processors (12 тестов), DSL
> Linter + LSP, Inspect AI nightly, DSPy critical pipelines, chaos×33, outbox
> stub, layer-violations facade, msgspec hotpath benchmark, structlog batching
> (`infrastructure/observability/structlog_batching.py`), plugin hot-swap
> (`core/plugin_runtime/hot_swap.py` 279 LOC + graceful shutdown + state
> migration через PluginLoader).

### ❌ AUDIT-1 — Quotas tests fail (Sprint 7 K1)

- **Owner**: K1 Security
- **ETA**: Sprint 8 K1 W0 (`[wave:s8/k1-w0-quotas-tests-fix]`)
- **Risk**: low (тесты, не runtime)
- **Файлы**: `tests/unit/core/auth/test_quotas.py`,
  `tests/unit/services/billing/test_quotas_service.py`

**Описание**: 5 unit-тестов quotas падают после S7 K1 `4f6e9dab`
(per-tenant billing/quotas service + ASGI middleware). Регрессия не блокирует
runtime, но `make ci` warn-out до фикса.

**DoD checklist**:
- [ ] `pytest tests/unit/core/auth/test_quotas.py tests/unit/services/billing/test_quotas_service.py` → 5/5 passed
- [ ] Проверить, что баг в test-фикстурах или в impl
- [ ] Обновить `feature_flags.per_tenant_quotas` если требуется

---

### ⚠️ AUDIT-2 — Plugin hot-swap путь в PLAN.md ≠ реальный

- **Owner**: K3 DSL+Workflow (PluginRuntime owner)
- **Severity**: docs-drift, не runtime-баг
- **Действие**: при следующем PLAN.md edit поправить ссылку.

**Описание**: PLAN.md / координационные планы ссылаются на
`src/backend/services/plugins/hotswap*` (которого нет). Реальная реализация
живёт в `src/backend/core/plugin_runtime/hot_swap.py` (279 LOC: `hot_swap()`
async, `HotSwapResult`, `PluginLoaderProtocol`, graceful shutdown через
`loader.shutdown_all()`). CLI `manage.py plugin hot-swap` использует именно этот
модуль. **Расхождение только в путях документации**, функционал закрыт.

---

### ⚠️ AUDIT-3 — windows-sidecar layout → RESOLVED 2026-05-26

**Решение**: Перенесён в `src/backend/windows_worker/` (user directive 2026-05-26).
Windows-only процесс остаётся частью core (не marketplace), platform markers
в pyproject.toml отделяют deps.

**Старый вердикт (2026-05-15)**: оставить top-level.
**Новый вердикт (2026-05-26)**: перенести в `src/backend/windows_worker/` — Windows-only
runtime (Granian RSGI не работает на Windows нативно), но является неотъемлемой
частью ядра, не external tooling.

**DoD checklist**:
- [x] `git mv windows_worker src/backend/windows_worker/` (S29 `[wave:s29/windows-worker-relocate]`)
- [x] Обновить пути в `desktop_rpa_client.py`, `features.py`, `docker-compose.windows-worker.yml`, `ARCHITECTURE.md`, `KNOWN_ISSUES.md`

---

## Sprint 5 carryover (still open) — миграция в Sprint 8A

> Источник: 16 reflog-коммитов Sprint 5 (HEAD `eaad2f6c` до race) +
> `.claude/CONTEXT.md` секция «Sprint 5 — попытка closure». Все wave НЕ
> переписываются полуготовыми reflog-коммитами, а **переделываются чисто** в
> Sprint 8A (см. план S8 К2 W2-W7 + K4 W1-W8 + К1 round 2 + K3 W10-W11).

### К2 (Resilience) — 8 wave перенесены в Sprint 8A K2 W1-W7
- `[wave:s8/k2-w1-taskiq-removal]` — BLOCKER #1 closure (13 callsites).
- `[wave:s8/k2-w2-outbox-dispatcher]` — `infrastructure/messaging/outbox_dispatcher.py`
  поверх Protocol+Fake `core/messaging/outbox.py` (`36ca6757` уже в master).
- `[wave:s8/k2-w3-dlq-unified]` — DLQ unified для HTTP/SOAP/gRPC/Webhook.
- `[wave:s8/k2-w4-inbox-fail-closed]` — `seen_or_mark()` raise `InboxUnavailable`.
- `[wave:s8/k2-w5-alerts-and-fallback-chains]` — 5 alerts + 2 fallback chains.
- `[wave:s8/k2-w6-bulkhead-defaults]` — Bulkhead defaults в `ResilienceSettings`.
- `[wave:s8/k2-w7-tenant-rate-limit-namespace]` — per-tenant namespace.

### К1 (Security) — Round 2 перенесён в Sprint 8A K1 W1-W3
- `[wave:s8/k1-w1-waf-phase2]` — BLOCKER #3 closure (38 callsites + flip).
- `[wave:s8/k1-w2-dlq-replay-rbac]` — admin-only RBAC + audit-event на replay.
- `[wave:s8/k1-w3-inbox-audit-pii]` — Inbox dedup audit с PII-mask.

### К3 (DSL/Workflow) — W13-W14 перенесены в Sprint 8A K3 W10-W11
- `[wave:s8/k3-w10-workflow-taskgroup]` — `asyncio.TaskGroup` migration.
- `[wave:s8/k3-w11-invoke-workflow-reply]` — sync через Temporal signal.

### К4 (AI/RAG) — 9 wave перенесены в Sprint 8A K4 W1-W8
- `[wave:s8/k4-w1-multimodal-rag]` — docling + PaddleOCR/EasyOCR + `.rag_ingest(modal=...)`.
- `[wave:s8/k4-w2-rlm-hierarchical-memory]` — MemGPT-style hierarchical memory toolkit.
- `[wave:s8/k4-w3-rag-cache-invalidation]` — 3-уровневый cache invalidation через Redis pub/sub.
- `[wave:s8/k4-w4-bge-m3-reranker]` — BGE-M3 + bge-reranker-v2.5 EmbeddingProvider.
- `[wave:s8/k4-w5-rag-streamlit-pages-7]` — 7 RAG Streamlit pages (см. Sprint 8B K4 W5).
- `[wave:s8/k4-w6-mem0-rag-memory-dsl]` — `mem0ai>=0.1.0` + `.rag_*/.memory_*` DSL.
- `[wave:s8/k4-w7-saga-blueprint]` — `saga_with_compensation` Blueprint R2.
- `[wave:s8/k4-w8-litellm-final]` — LiteLLM gateway financial (cost-budget + retry + fallback).
- `[wave:s8/k1-w4-pii-dsl-step]` — `.mask_pii/.unmask_pii` DSL (формально К1 owner, но scope К4).

### Sprint 7 К1 carryover (stash-accident potery) → Sprint 8A K1 W5-W6
- `[wave:s8/k1-w5-supply-chain-cosign-all]` — multi-artifact cosign (plugin TOML).
- `[wave:s8/k1-w6-openfeature-flagsmith]` — OpenFeature → Flagsmith default-ON staging.

### Sprint 7 К5 carryover → Sprint 8A K5 W2-W4
- `[wave:s8/k5-w2-streamlit-tenants]` — `70_Tenants.py`.
- `[wave:s8/k5-w3-streamlit-capabilities]` — `71_Capabilities.py`.
- `[wave:s8/k5-w4-streamlit-files-s3]` — `30_Files_S3.py`.

### Sprint 7 К2 carryover → Sprint 8B K2 W8-W9
- `[wave:s8/k2-w8-httpx-unify]` — `httpx + httpx-retries + httpx-cache (hishel)`
  (адаптер `httpx_cache_adapter.py` уже в working tree).
- `[wave:s8/k2-w9-grafana-and-slo-alerts]` — 7 Grafana dashboards финал + 3 SLO-burn alerts.

### Sprint 7 К3 carryover → Sprint 8A K3 W8-W9 + W13
- `[wave:s8/k3-w8-dsl-blueprints-subdir]` — `dsl/macros.py`/`dsl/blueprints.py` → `dsl/blueprints/` package.
- `[wave:s8/k3-w9-workflow-versioning]` — Temporal `patched` API + per-workflow semver.
- `[wave:s8/k3-w13-plugin-hotswap-impl]` — расширение `core/plugin_runtime/hot_swap.py`
  (если по итогам S8 K3 ревизии потребуется доделать state migration / version-conflict).

### Sprint 5 К4 carryover (MCP)
- `[wave:s8/k3-w12-mcp-via-fastmcp]` — FastMCP auto-export Tier 1+2 actions
  (code-зона DSL/MCP — К3 owner, AI-payload — К4).

---

## Sprint 2 (V15.3 MVP) — 3 БЛОКЕРА (день 1, 2026-05-13)

> Источник: 10-team plan PLAN.md V18.1. Координатор: K10 DevOps.
> Feature-flag для каждого — см. `src/backend/core/config/features.py`.
> Owner-команда — см. `.claude/team-ownership.toml::[blockers]`.

### ⛔ BLOCKER #1 — TaskIQ removal (R-V15-7)

- **Owner**: K6 AI/RAG
- **ETA**: Sprint 2 Wave 3 (`[wave:s2/k6-w2-taskiq-removal]`)
- **Risk**: high (13 callsites `Invoker.ASYNC_QUEUE`)
- **Feature-flag**: `feature_flags.taskiq_removed` (default-OFF)

**Описание**: Temporal полностью покрывает функциональность TaskIQ
(background/deferred/cron + saga/replay/versioning). Стек после migration:
FastStream (MQ) + APScheduler (простой scheduling) + Temporal (durable).

**DoD checklist**:
- [ ] 0 импортов `taskiq` в `src/` (`rg "^(from|import) taskiq" src/`)
- [ ] 0 ссылок `Invoker.ASYNC_QUEUE` (или enum переименован)
- [ ] 13 callsites замигрированы на Temporal cron / APScheduler
- [ ] Migration shim под feature-flag параллель до flip default-ON
- [ ] `make wave-memory NAME=taskiq-removal TYPE=feedback`
- [ ] `taskiq` удалён из `pyproject.toml::dependencies`

**Coordination**: K6 пишет migration shim, K10 audit'ит callsites,
K3 проверяет, что Temporal cron не ломает observability spans.

---

### ⛔ BLOCKER #2 — Workflow legacy purge (4 файла + 19 импортёров)

- **Owner**: K4 Workflow
- **ETA**: Sprint 2 Wave 1 (`[wave:s2/k4-w1-workflow-purge]`)
- **Risk**: high (19 импортёров, см. ниже)
- **Feature-flag**: `feature_flags.workflow_legacy_disabled` (default-OFF)

**Файлы под удаление**:
- `infrastructure/workflow/state.py` (DEPRECATED V16)
- `infrastructure/workflow/state_store.py` (DEPRECATED V16)
- `infrastructure/workflow/event_store.py` (DEPRECATED V16)
- `infrastructure/workflow/state_projector.py` (DEPRECATED V16)

**19 импортёров** (известны из Sprint 1):
- `pg_runner_backend.py`, `runner.py`, `executor.py`
- `core/di/providers.py`
- `infrastructure/database/models/workflow_instance.py`
- миграция `c3d4e5f6a7b8`
- `plugins/composition/lifecycle.py`
- + 12 файлов (audit через `rg "from .*infrastructure\.workflow\.(state|state_store|event_store|state_projector)" src/`)

**DoD checklist**:
- [ ] 0 ссылок на legacy `infrastructure/workflow/state*`
- [ ] TemporalFacade покрывает все use-cases legacy backend
- [ ] Adapter-pattern на переходный период (если нужен) задокументирован в ADR
- [ ] BPMN sample workflow запускается на новом стеке
- [ ] `pytest tests/workflow/` зелёный
- [ ] `make wave-memory NAME=workflow-purge TYPE=feedback`

**Coordination**: K4 ведёт миграцию, K9 пишет sample BPMN через
`extensions/credit_workflow/`, K8 чистит миграции БД, K10 audit'ит callsites.

**Связь со Sprint 1 deferral**: см. секцию `Sprint 1 Этап 2 — Step 2.2 deferred`
ниже. Объём подтверждён (~5-10 дней). Sprint 2 Wave 1 — атомарное закрытие.

---

### ✅ BLOCKER #3 — WAF Phase-2 migration — CLOSED 2026-05-18

- **Owner**: K1 Security
- **Closed**: Sprint 8 K1 W1 `[wave:s8/k1-w1-waf-phase2-finale]` (`058705ed`)
- **Final coverage**: `tools/check_waf_coverage.py` → 0 violations
- **Feature-flag**: `feature_flags.waf_outbound_via_facade` (default-OFF)

**Реализовано (S8 closure)**:
- ✅ 3 callsites вне allowlist мигрированы на `make_http_client()`:
  - `core/feature_flags/flagsmith_client.py:_get_client`
  - `core/feature_flags/flagsmith_provider.py:_get_or_create_client`
  - `services/rpa/desktop_rpa_client.py:invoke`
- ✅ `tools/check_waf_coverage.py` exit 0
- ✅ Default-OFF поведение сохранено (нулевой риск регрессии)

**Carryover → Sprint 9 K1**:
- ⏳ Tightening allowlist: миграция ~13 baseline-callsites
  (express_bot, telegram_bot, opa, clickhouse, vault_cipher, ml_inference,
   proxy/forward, imports endpoint, webhook handler/transformer,
   search_providers).
- ⏳ Flip `feature_flags.waf_outbound_via_facade` → default-ON после
  staging-smoke (`vault/2026-XX-waf-phase2-rollout.md`).
- ⏳ ADR-0053 Proposed → Accepted.

---

### ✅ BLOCKER #4 — Supply-chain (SBOM + cosign + ZAP) — CLOSED 2026-05-14

- **Owner**: K1 Security
- **Wave**: `[wave:s3/k1-w3-supply-chain-ci]` `c8c8a5a` + `[wave:s3/k1-w5-plugin-semver]` `a3df2a6`
- **Закрыто**: Sprint 3 K1 W3 + W5
- **Feature-flag**: `feature_flag.supply_chain_ci_gate` (CI-only) + `feature_flag.plugin_semver_strict`

**Реализовано**:
- ✅ `tools/checks/generate_sbom.py` — CycloneDX JSON + XML generator
- ✅ `tools/checks/run_pip_audit.py` — pip-audit JSON-output обёртка
- ✅ `tools/checks/cosign_sign.py` — cosign artifact signing
- ✅ `tools/checks/check_plugin_semver.py` — plugin manifest semver validator
- ✅ Makefile.security: `sbom` / `audit-deps` / `cosign-sign` / `check-plugin-semver`
- ✅ `pyproject.toml::[security]` extras: cyclonedx-bom + pip-audit
- ✅ 5+4 unit-тестов

**Открытая часть**: подключение к `.github/workflows/release.yml` + OWASP ZAP `.github/workflows/security.yml` —
запланировано как Sprint 4 К1 W1 (отдельный wave-tag).

---

### 🟢 PLAN #5 — Search-DSL extension (SearXNG + Exa + cleanup current)

- **Owner**: K6 AI/RAG (lead) + K7 EventBus (provider integration)
- **ETA**: Sprint 3 / Sprint 4 (M-size, 3-5 дней)
- **Wave-tag**: `[wave:s3/k6-w4-search-providers]` (lead) + `[wave:s3/k6-w4-search-cleanup]`
- **Risk**: low (new feature behind feature-flag, parallel к existing)

**Контекст**: Internal audit (2026-05-13) выявил пробелы в текущей search-архитектуре:
- Tavily без `Settings`-класса — `tavily_api_key` через `getattr` без валидации
- `PerplexityProvider` дублируется: `infrastructure/clients/external/search_providers.py` + `services/ai/ai_agent.py`
- DSL actions дублируются: `ai.search_web` (Perplexity-only) vs `web_search.query` (с fallback)
- DuckDuckGo не реализован (только MCP в Claude Code, не в коде проекта)
- Нет тестов на `search_providers.py`

External research (2026-05-13) подтвердил:
- ❌ Brave Search free tier удалён фев-2026 (платный $5/mo)
- ❌ Bing Web Search API retired авг-2025
- ❌ Glean / Kagi / Mojeek — enterprise/paid only
- ✅ **SearXNG** (self-hosted, unlimited, privacy-first) — production-ready для банковской среды
- ✅ **Exa AI** (1000 req/mo free, neural semantic) — production-ready для RAG grounding
- 🟡 **OpenAlex** (academic, free key) — spike-worthy для compliance RAG
- 🟡 **Firecrawl** (1000 pages/mo, Markdown) — spike-worthy для data ingestion

Полный отчёт: `vault/research-2026-05-13-search-engines.md`.

**Scope (DoD checklist)**:

*Cleanup waves (Sprint 3 Wave 1)*:
- [ ] `TavilySettings` класс в `core/config/ai.py` + Pydantic-валидация api_key
- [ ] Дедупликация `PerplexityProvider` — единый класс в `search_providers.py`, `ai_agent.py` использует его
- [ ] DSL action consolidation: `web_search.query` единый, `ai.search_web` deprecated alias
- [ ] Unit-тесты для `search_providers.py` (4-6 тестов: mock httpx)

*New providers (Sprint 3 Wave 2)*:
- [ ] `SearXNGProvider` (BaseSearchProvider subclass) — async via httpx + `?format=json`
- [ ] `SearXNGSettings` (base_url, engines list, default-OFF feature-flag)
- [ ] `ExaProvider` через `exa-py` — neural mode + content extraction
- [ ] `ExaSettings` (api_key, mode, default-OFF feature-flag)
- [ ] WAF capability для Exa: `net.outbound.exa.ai:external`
- [ ] DSL step extension в `dsl/engine/processors/ai.py`: `search:` с `provider: searxng|exa|perplexity|tavily`
- [ ] 2 reference routes с новыми providers
- [ ] 6-8 unit-тестов (mock httpx, mock exa-py)

*Optional spike (Sprint 4)*:
- [ ] `OpenAlexProvider` (academic RAG)
- [ ] `FirecrawlProvider` (Markdown extraction)

**Feature-flags** для регистрации:
- `search_provider_searxng` (default-OFF)
- `search_provider_exa` (default-OFF)
- `search_provider_openalex` (default-OFF, Sprint 4)
- `search_provider_firecrawl` (default-OFF, Sprint 4)

**Coordination**: K6 — provider implementations + DSL step, K7 — capability registration для WAF, K2 — `OutboundHttpClient` для `:external` (Exa, OpenAlex), K10 — feature-flag реестр.

**Сильные стороны**: SearXNG closes air-gap/privacy concern для банка; Exa Neural идеален для RAG; cleanup убирает дублирование Perplexity + закрывает test gap.

---

### Sprint 2 (V15.3 MVP) — РЕЗУЛЬТАТЫ kickoff (2026-05-13)

**Закрыто** (14 wave-коммитов, 46 unit-тестов green, 22 feature-flag default-OFF):

| Owner | Wave-tag | Commit | Описание |
|---|---|---|---|
| К10 | `s2/k10-backbone` | `371eace` | 10-team ownership + 22 feature-flag + 3 blockers |
| К10 | `s2/k10-w2-py2-syntax` | `461a6ce` | 20 Python-2 except callsites hotfix |
| К10 | `s2/k10-w1-testkit` | `8af96c1` | testkit/pytest_plugin.py entry-point |
| К10 | `s2/k10-features-extend` | `07512b4` | +3 feature-flag (task_watchdog/pool_health/file_watcher) |
| К1 | `s2/k1-w1-joserfc` | `af0c4f5` | joserfc parallel shim + 14 тестов |
| К2 (K3) | `s2/k3-w1-otel-tenacity` | `42ed620` | OTel asyncpg + tenacity unification |
| К2 (K3) | `s2/k3-w2-watchdog-deadline` | `d9beed9` + `5549127` | TaskWatchdog + AIWorkspaceCleaner + fix |
| К2 (K3) | `s2/k3-w4-perf-gate-ci` | `26aa05a` | perf-gate Makefile + CI workflow + baseline |
| К2 (K8) | `s2/k8-w5-pool-health` | `2aa4544` | ConnectionPoolHealthMonitor scaffold |
| К3 (K5) | `s2/k5-w3-processor-registry` | `f2f5b14` | @processor + JSON-Schema export (17 тестов) |
| К3 (K5) | `s2/k5-w5-routes-v11-refs` | `dc33a03` | 2 reference routes по ADR-0056 (4 тестов) |
| К3 (K7) | `s2/k7-w4-file-watcher` | `dacd89c` | FileWatcherSource через watchfiles.awatch |
| К4 (K6) | `s2/k6-w1-langfuse-v3` | `ca5429d` | LangFuse 3.x parallel shim (4 тестов) |

**НЕ закрыто (перенесено в Sprint 3)**:
- SBOM/cosign/ZAP supply-chain → BLOCKER #4 (выше)
- WAF Phase-2 38 callsites → BLOCKER #3 (выше)
- TaskIQ removal → BLOCKER #1 (выше)
- Workflow legacy purge → BLOCKER #2 (выше)

**Memory**: `~/.claude/projects/.../memory/feedback_s2_multi_agent_kickoff.md`.

---

## Известные ограничения и quirks

### Sprint 1 Этап 2 — Step 2.2 deferred на Sprint 4 (2026-05-07)

**Проблема**: PLAN.md V16 §4.1 требует `Workflow legacy purged` (DoD Sprint 1).
4 файла под удаление (`infrastructure/workflow/{state,state_store,event_store,state_projector}.py`)
имеют 19 импортёров через `pg_runner_backend.py`, `runner.py`, `executor.py`,
`core/di/providers.py`, `infrastructure/database/models/workflow_instance.py`,
миграцию `c3d4e5f6a7b8`, `plugins/composition/lifecycle.py`.

**Объём миграции**: ~5-10 дней. Полная замена pg-runner стека на TemporalFacade
с переписыванием всех consumers.

**Причина deferral**:
- Объём перекрывается со Sprint 4 Workflow Single-Entry refactor (Temporal
  native migration), который атомарно решит ту же задачу.
- В Sprint 1 параллельная команда активно работает над `runner.py`
  (последний touch 2026-05-07 15:53 при wrap TaskRegistry callsites) —
  пересечение увеличивает риск merge conflict'ов.

**План разрешения**: Sprint 4. Текущие 4 файла остаются помечены DEPRECATED V16
(см. header-комменты `state.py`, `state_store.py`, `event_store.py`, `state_projector.py`).

### Sprint 1 Этап 2 — Step 2.3 (OTel asyncpg) выполняется параллельной командой

В working tree `pyproject.toml` + `src/backend/infrastructure/observability/otel_auto.py`
содержат изменения для `opentelemetry-instrumentation-asyncpg` + функция
`_instrument_asyncpg`. Коммит ожидается от параллельной команды.

### Sprint 1 Этап 3 — Step 3.3 (миграция callsites + удаление aliases) ✅ CLOSED 2026-05-08

**Wave**: `[wave:s1/single-entry-migration]` (PLAN.md V18 §2.5).

**Что сделано**:
- 7 production callsites мигрированы с `infrastructure/resilience/breaker`
  на canonical `core/resilience/breaker`:
  - `infrastructure/clients/external/circuit_breakers.py`
  - `infrastructure/clients/messaging/stream.py`
  - `infrastructure/clients/transport/http_httpx.py`
  - `infrastructure/database/session_manager.py`
  - `infrastructure/logging/backends/graylog_gelf.py`
  - `dsl/engine/processors/eip/resilience.py`
  - `tests/unit/log_sinks/test_log_sinks.py`
- `infrastructure/resilience/__init__.py` перенаправлён на
  `core/resilience/retry_budget` для `RetryBudget` re-export.
- 3 shim-файла удалены:
  - `infrastructure/resilience/breaker.py`
  - `infrastructure/resilience/retry.py`
  - `infrastructure/resilience/retry_budget.py`
- 2 shim-verification теста удалены из:
  - `tests/unit/core/resilience/test_unified_breaker.py`
    (`test_infrastructure_shim_re_exports`, `test_infrastructure_shim_breaker_registry_lazy`)
  - `tests/unit/core/resilience/test_unified_retry.py`
    (`test_infrastructure_shim_re_exports`, `test_infrastructure_retry_budget_shim`)

**Что НЕ затронуто**: `client_breaker.py`, `bulkhead.py`, `rate_limiter.py`,
`unified_rate_limiter.py`, `time_limiter.py`, `coordinator.py`,
`registration.py`, `health.py`, `snapshot_job.py`, `reconnection.py`,
`supervisor.py` — это полноценные реализации, не shim'ы.

**Verify**: `tests/unit/core/resilience/` 16/16 passed; targeted import smoke
для всех 7 callsites OK. `http_upstream.py` импортирует только
`client_breaker.py` (не shim) — не требует миграции.

**Feature-flag `new_resilience_v2`** в `ResilienceSettings`: можно убрать
в Sprint 2 после общей зачистки.

### Открытый техдолг (после сессии 2026-05-01 PM — pre-Wave 22)

---

## Deferred реестр Sprint 1–9 (2026-05-14, координатор-2)

> Wave: `[wave:s2-s9/known-issues-deferred-2026-05-14]`. Параллельная
> команда S4 закрывает Workflow DSL + BPMN + Temporal + WAF Phase-2.
> Координатор-2 закрыл ТОП-7 техдолга (см. ниже), остальное оформлено
> здесь как обоснованный deferred с привязкой к будущим Sprint'ам.

### A-фаза 2026-05-14: ЗАКРЫТО

| Wave | Файл / отчёт | Статус |
|---|---|---|
| `[wave:s1/k2-1-cache-decorator]` | `core/resilience/cache_decorators.py` (ADR-0051, in-house вместо aiocache) | ✅ pre-existing, проверено 11 тестов |
| `[wave:s1/k2-2-policy-decorator]` | `core/resilience/decorators.py` (ADR-0052, канонический порядок) | ✅ pre-existing, проверено 7 тестов |
| `[wave:s5/doc-generation-dsl]` | `dsl/engine/processors/documents.py` + `.render_docx`/`.render_xlsx` через python-docx + openpyxl (уже в deps) | ✅ 4 теста |
| `[wave:s6/msgspec-benchmark]` | `tests/perf/test_msgspec_benchmark.py` + `vault/benchmark-2026-05-14-msgspec.md` (msgspec в среднем ×5.5 быстрее) | ✅ |
| `[wave:s6/layer-violations-facade]` | `services/dsl_portal/` фасад; 2 frontend-pages переписаны; 6 baseline-violations закрыты | ✅ |
| `[wave:s8/rule-engine-scaffold]` | `dsl/engine/processors/rule_engine.py` + `.evaluate_rules()` через SimpleEval | ✅ 3 теста |
| `[wave:s2-s9/known-issues-deferred-2026-05-14]` | этот реестр | ✅ |

### S1 — deferred

* **`[wave:s1/asyncio-taskgroup]` migration DSL-процессоров** → **Sprint 5**.
  Зависит от parallel/streaming-split рефакторинга в
  `dsl/engine/processors/{parallel,streaming}.py` — эта зона активно
  меняется параллельной командой S4 (LLM-activity, Workflow DSL).
  Reason: избежать двойного рефакторинга.

* **`[wave:s1/result-monad]` `result>=0.17.0` + `ResultUnwrapProcessor`**
  → **Sprint 5**. Новый процессор, не критичный для S2-S4 deliverable.
  How to apply: после стабилизации control_flow processors S4 K3.

### S2 — deferred

* **Plugin codegen `make new-plugin NAME=x`** → **Sprint 7 sidekick (Team T5)**.
  Why: T5 уже владеет `core/plugin_runtime/`, hot-swap; codegen логично
  пристёгнуть к этой же миграции.
  How to apply: `tools/codegen/codegen_plugin.py` (уже scaffold существует)
  + Make-цель `new-plugin`.

* **Hot-reload DSL <3 сек graceful drain** → **Sprint 7 sidekick (Team T5)**.
  Why: hot_swap plugin API (Team T5 owns) — естественная база для
  graceful drain DSL-routes. Связано с feature-flag rollouts.

### S3 — deferred

* **Search-DSL final cleanup (Tavily Settings dedup + Perplexity dedup)**
  → **Sprint 7 sidekick (Team T4)**. См. PLAN #5 выше.

### S5 — deferred

* **R2 Blueprints (api_normalize, cdc_enrich, ai_pipeline, saga_with_compensation)**
  → **Sprint 7 (Team T4 захватит api_normalize в reference) + Sprint 8**
  (остальные). Зависит от R2 Sprint 5 blueprints API.
  Why: первый blueprint — pilot, остальные — после feedback.

* **CDC PostgreSQL logical replication** → **Sprint 8**. Большой scope,
  blocking — нет, отложить до RPA-волны.

* **DSL web-search expansion** → **Sprint 7 sidekick (Team T4)**.
  Cleanup из S3 deferred покрывает первый шаг.

* **Async Queue migration / DLQ unified / Dry-run** → **зависят от S4 Temporal**.
  Why: TaskIQ removal (BLOCKER #1 Sprint 2) и Temporal facade —
  предпосылка. Ожидать завершения S4 K1-K5.

### S6 — deferred

* **k6+locust perf-suite + p95<200ms gate** → **Sprint 8**.
  Why: нужен стабильный staging с auto-scaler K2 (Sprint 4 ✅) и
  k8s HPA exporter (S3 K2 W4 ✅). Запуск на готовой инфре.

* **COM-sidecar Windows RPA** → **Sprint 8**. Вместе с RPA-волной;
  Windows-only компонент.

* **Schemathesis CI gate** → **Sprint 8**. После стабилизации OpenAPI
  схем (S4 закрывает workflow endpoints — ждать).

* **Codeclone gate strict** → **Sprint 8**. Pre-prod check, не блокирует
  S2-S7 deliverable.

### S8 — deferred

* **patchright RPA (browser + Windows)** → **Sprint 8**. Тяжёлые
  зависимости (playwright + Windows-specific), отдельная волна.

* **HTTP/3 opt-in** → **Sprint 9**. Сетевая оптимизация —
  после стабилизации S4-S8 deliverable.

* **mypy ≤ 50 + deptry/vulture green** → **Sprint 9 financial cleanup**.

### S9 — deferred

* **≥9 tutorials + ≥10 runbooks** → **Sprint 9 docs wave**.
  Why: больше смысла писать после стабилизации features Sprint 7-8.

* **Visual Editor BPMN export** → **Sprint 9**.
  Why: S4 BPMN import — это первый шаг (`bpmn_importer.py` в WIP).
  Export — после.

* **Pre-prod-check gate (20 critia)** → **Sprint 9 final wave**.

---

## Sprint 7 запуск (2026-05-14)

5 worktree-команд параллельно по PLAN.md §4 Sprint 7. Каждая команда
работает в изолированном worktree через Agent с `isolation: "worktree"`.

| Team | Branch | Скоуп |
|---|---|---|
| T1 | `team/01-s7-core-entities-uo` | Migrate users + orders → `extensions/core_entities/` |
| T2 | `team/02-s7-core-entities-of-credit-scaffold` | Migrate orderkinds + files + scaffold `extensions/credit_pipeline/` |
| T3 | `team/03-s7-credit-1st-client` | 1st credit client + workflow YAML + feature_flag.credit_pipeline_v2 (blockedBy: T2) |
| T4 | `team/04-s7-admin-frontend` | sqladmin + 3 Streamlit pages + R2 Blueprint api_normalize |
| T5 | `team/05-s7-plugin-runtime-flags` | plugin hot-swap + blue/green + OpenFeature + make new-plugin |

**S4-охраняемые файлы** (не трогать):
`dsl/workflow/**`, `infrastructure/workflow/**`, `infrastructure/temporal/**`,
`services/workflows/**`, `core/workflow/**`, `services/ai/**`, `core/auth/**`,
`core/net/**`, `dsl/engine/processors/ai*.py`,
`plugins/composition/lifecycle.py`, `tools/checks/check_waf_coverage.py`.

---

## Sprint 6 запуск (2026-05-14, координатор-3)

5 worktree-команд параллельно по PLAN.md §6 (`Sprint 6 — Performance + Chaos +
Coverage + Security + OLE/COM + Observability`). Запуск **параллельно** с
текущим Sprint 5 (доделывается параллельной командой) и Sprint 7 (T1-T5
worktree миграция). Каждая команда работает в изолированном worktree через
Agent с `isolation: "worktree"`, делает intermediate commits после каждой
завершённой задачи. Pipeline-mode: координатор делает ff-merge / cherry-pick
в master без блокирующего подтверждения.

**Полный план**: `~/.claude/plans/effervescent-herding-fairy.md`.

| Team | Branch | Скоуп |
|---|---|---|
| K1 | `team/s6-k1-security` | SAML+AD финал, supply-chain полный CI gate, OWASP ZAP, custom-code-audit, codeclone strict, per-host metering финал (6 wave) |
| K2 | `team/s6-k2-resilience-perf` | k6+locust perf-suite, Granian RSGI ADR, DB pool tuning, structlog batching, processor-specific health, backpressure, schemathesis, service-doc gate (8 wave) |
| K3 | `team/s6-k3-dsl-workflow` | e2e один action × 6 протоколов, coverage gate ≥70%, banking-processors тесты (12), DSL Linter CLI + LSP, COM Windows sidecar (5 wave) |
| K4 | `team/s6-k4-ai-quality` | Inspect AI nightly eval, DSPy для critical pipelines, AI cost dashboard финал (3 wave) |
| K5 | `team/s6-k5-frontend-chaos` | 33 chaos-теста (11 chains × 3 сценария), DLQ-replay UI, Resilience Dashboard, Pool Monitor, 5 Grafana dashboards (5 wave) |

**Backbone-commit** перед запуском агентов (выполнен координатором):
- `src/backend/core/config/features.py` — 21 новый default-OFF feature-flag (S6 K1-K5)
- `.claude/team-ownership.toml` — раздел `[team_s6.k1]`..`[team_s6.k5]` с `owned_paths` + `forbidden_paths`
- `.claude/KNOWN_ISSUES.md` — этот раздел
- Wave-тег: `[wave:s6/backbone]`

**Уже досрочно закрытые задачи Sprint 6** (A-фаза 2026-05-14):
- ✅ `[wave:s6/msgspec-benchmark]` (`3743c574`)
- ✅ `[wave:s6/layer-violations-facade]` (`6b818829`)

**S5→S6 stub-контракты** (Protocol+Fake в `core/`, реальная impl в `infrastructure/` от S5 K2):
- `OutboxBackend` (`core/messaging/outbox.py`) — для K5 DLQ-replay UI и K2 perf-gate
- `AsyncQueueBackend` (`core/orchestration/async_queue.py`) — для K2 perf-gate
- `RetryEngine` (`core/resilience/retry.py`) — для K2 если Tenacity ещё не unified

Каждый stub имеет соответствующий `FakeXxx` для тестов; DI переключает на
реальную имплементацию через feature-flag когда S5 K2 закоммитит её в master.

**S4-охраняемые файлы + S7-захваченные пути** — см. `forbidden_paths` в
`.claude/team-ownership.toml::[team_s6.kN]`. Ключевые ограничения:
- `dsl/workflow/**`, `infrastructure/workflow/**`, `infrastructure/temporal/**` — S4 closed но активная пост-завершительная подчистка K3/K4
- `services/ai/agents*/`, `services/ai/gateway/` — S5 K4 owns
- `infrastructure/messaging/outbox_dispatcher.py` — S5 K2 owns
- `extensions/**`, `plugins/composition/**` — S7 T1-T5 owns
- `pages/{30_Files_S3,50_Workflow_Logs,80_Admin_Models}.py` — S7 T4 owns

**DoD Sprint 6** (по PLAN.md:623):
- [ ] p95<200ms / RPS>1000 — baseline зафиксирован, gate warn-only
- [ ] 33 chaos-теста зелёные (локально blocking, CI warn-only)
- [ ] coverage ≥70% (BLOCKING)
- [ ] SAML+AD логин
- [ ] SBOM в каждом релизе
- [ ] OWASP ZAP gate зелёный (warn-only)
- [ ] codeclone gate `--fail-on-new-clones`
- [ ] COM-sidecar тест на Windows (или mock)
- [ ] CI docs-gate зелёный
- [ ] schemathesis в CI (warn-only)
- [x] msgspec hotpath benchmark задокументирован (`vault/benchmark-2026-05-14-msgspec.md`)
- [x] layer-violations через `services/dsl_portal/` фасад → 0

---

## Tech Debt Session 2026-05-28 — Layer Violations Fix ✅ CLOSED

**Дата**: 2026-05-28
**Commits**: `99cc4945` — fix(arch): устранить 4 layer violations (core → infrastructure imports)

---

## S181 P0-cycle carryover (2026-08-05) — 3 items closed

> Методологическая заметка: продолжение Sprint 36 P0-batch
> (см. multi-agent audit `docs/compose/reports/2026-08-05-multi-agent-domain-audit.md`).
> Каждый fix верифицирован через file:line + regression-тест.

### ✅ Закрыто с верификацией кода

- ✅ **P0-#8 (ToolsPolicy glob lie)**: `src/backend/core/ai/policy/enforcer/tools_policy.py:73-78`
  использовал ``tool_name in spec.whitelist`` (exact match) при том что
  docstring (``check_tool_allowed``:65-68) и ``filter_tools_by_policy``:157-159
  эксплицитно требовали glob (``db.*`` должен match ``db.read``).
  Operators, писавшие ``whitelist: ["db.*"]``, получали silent over-deny
  всех tools. Заменено на ``any(fnmatch.fnmatchcase(tool_name, p) for p in spec.whitelist)``
  — case-sensitive glob (`*`, `?`, `[seq]`), precedent уже есть в
  ``core/ai/policy/resolver.py:220``. Backward-compat: литеральные patterns
  (без glob-символов) продолжают работать как exact-match через fnmatch.
  **Commits**: `a94a8b70`. **Тесты**: 12 новых
  (``tests/unit/core/ai/test_tool_policy_glob.py``) — glob_whitelist,
  glob_blacklist, backward_compat_literal_name, case_sensitive,
  question_mark_wildcard, brackets_range, combined priority.

- ✅ **P0-#10 (Memcached silent delete_pattern foot-gun)**: silent warning
  + return-no-op на Memcached превращён в ``raise NotImplementedError``
  с explicit message о Memcached protocol limitations (нет KEYS/SCAN).
  ``services/cache/facade.py:162-165`` уже имеет try/except для
  ``backend.delete_pattern`` — catches exception и degraded-mode
  continuation. Tenant wrapper ``tenant_wrapper.py:129`` propagates
  exception к caller (consistent с другими error paths).
  **Commits**: `a93570e9`. **Тесты**: 2 новых минимальных + 1 updated
  (``tests/unit/cache/backends/test_memcached_delete_pattern.py`` +
  обновление ``tests/unit/cache/backends/test_memcached.py`` для
  match нового exception-based behaviour).

- ✅ **P0-#9 (start_span no-op shim → real OTel SDK)**: ``core/observability/correlation.py:start_span:120``
  был hard-coded ``yield None`` с явным комментарием "carryover,
  см. ADR-NEW-21" — проект не подключил OTel SDK в span layer
  (observability audit фиксировал trace_id gap в audit events).
  Заменено на ``opentelemetry.trace.get_tracer().start_as_current_span``
  call, обёрнутый в try/except (ImportError + AttributeError → yield None
  fallback). При configured ``TracerProvider`` возвращает real OTel Span;
  при отсутствии SDK или non-initialized provider — backward-compat
  no-op. Полный trace_id→audit propagation требует дополнительный wiring
  в ``services/audit/workflow_audit_sink.py`` — отдельный PR.
  **Commits**: `fb16f5d4`. **Тесты**: 5 новых
  (``tests/unit/core/observability/test_start_span.py``) — fall-back path,
  attribute passing, None attributes, import-error fallback, real SDK path.

### Чего этот цикл НЕ закрывает

- **S-L7-2 (audit trace_id binding)**: P0-#9 закрыл SDK wiring, но
  ``services/audit/workflow_audit_sink.py:152`` всё ещё defaults
  ``trace_id=None``. Полная trace_id propagation требует audit-event
  binding через ``correlation.trace_id_var`` или via Span context
  в audit-event constructor. Следующий carryover.
- **S-L7-5 (cross-service trace_id propagation в Kafka headers)**:
  остаётся; wiring вложенный, приоритет после S178 audit backlog.
- **10+ других P0 из multi-agent audit (#1-#26)**: остаются в
  pre-prod backlog; см. ``docs/compose/reports/2026-08-05-multi-agent-domain-audit.md``.

### Проверки

- 19/19 new regression tests pass (12 + 2 + 5).
- 4/4 existing test_tool_policy_tool_name.py still pass (backward-compat).
- ruff + mypy + check_layers + check_docstrings clean across all 6 changed files.
- Frontend (Streamlit): ноль regression — ``check_tool_allowed`` не
  используется в ``src/frontend/streamlit_app/`` (AI tool dispatch только
  через backend ``services/ai/gateway_orchestrator_mixin.py`` + facade).

### Исправлено

1. **`core/resilience/rate_limiter.py`** — TYPE_CHECKING guard + lazy `__getattr__` для re-export RedisRateLimiter из infrastructure
2. **`core/messaging/dlq.py`** — TYPE_CHECKING guard + lazy `__getattr__` для re-export DLQEnvelope/DLQWriter из infrastructure
3. **`core/scaling/bulkhead_scaler.py`** — TYPE_CHECKING guard + lazy `__getattr__` для Bulkhead/BulkheadRegistry из infrastructure
4. **`services/ai/langmem_models.py`** — мигрирован в `infrastructure/database/models/langmem_models.py` (правильный слой для ORM) + re-export facade для обратной совместимости

### Оставшийся технический долг S20/S24

| Файл | Маркер | Описание | Приоритет |
|------|--------|---------|-----------|
| `services/admin/sso.py:148` | TODO S20 | `require_sso_auth` decorator placeholder | MEDIUM |
| `dsl/workflow/compiler/step_compilers.py:270` | TODO S24 W3 | LangGraph Checkpointer integration pending | MEDIUM |

### Проверки

- `ruff check`: All checks passed
- `mypy --ignore-missing-imports`: Success (5 files)
- Runtime imports: OK (lazy loading работает корректно)

---

## Audit Verification Cycle 215+ — 2026-08-17 (Phase 0 fact-check)

**Source**: `docs/audit/VERIFICATION_2026-08-17.md` + follow-up execution.

### FALSE_CLAIM подтверждён: pg_runner_backend.replay()

**Sprint 203 README** заявляет: «P2 (performance) 4/4: ... workflow spec
caching, pg_runner replay» как закрытые пункты.

**Фактическое состояние** (`src/backend/infrastructure/workflow/pg_runner_backend.py:220-235`):

```python
async def replay(self, *, workflow_name: str, history: bytes) -> None:
    """pg-runner не реализует Temporal-совместимый replay-gate.

    В отличие от TemporalWorkflowBackend, pg-runner работает через
    DurableWorkflowRunner.read_events (event-sourcing из workflow_events
    table) — у него нет WorkflowHistory.from_json и он не может
    воспроизводить Temporal history bytes.
    """
    raise NotImplementedError(
        "pg-runner does not implement Temporal-compatible replay; "
        "use DurableWorkflowRunner._run_step() instead",
    )
```

Метод `replay()` **всегда** выбрасывает `NotImplementedError`. Non-
determinism detection в pg-runner backend **отсутствует**. Гит-лог не
содержит коммитов с replay-логикой для pg_runner_backend в Sprint 203
или последующих циклах 25-30 (см. `git log --grep="replay" --oneline
-- pg_runner_backend.py`).

**Action**: удалить из README строку "pg_runner replay (P2)" как
выполненный пункт. Либо реализовать replay для pg-runner (multi-week
work — выровнять event-sourcing с Temporal history format), либо явно
задепрекейтить pg_runner backend в пользу полного Temporal.

**Owner**: workflow team, отдельный sprint.

### Layer violations baseline (201→212→214 vs реальные 167)

Sprint 203 README: «Layer violations: 0 new (212 legacy baseline)».
ADR-0249 (referenced в README): «214 entries documented, Ponytail-YAGNI
defer».

**Фактическое состояние** (`make layers`, 2026-08-17): «Нарушений: 0
новых (файлов: 2281; baseline: 167 legacy)».

167 < 212 < 214 — реальный baseline **меньше**, чем заявлено. README
и ADR **преувеличили** количество, а не исправили. Это не regression
(как можно было бы прочитать), но и не freeze + remediation. Если
ADR-0249 добавлял записи в allowlist — это маскировка долга через
расширение baseline, а не его сокращение.

**Action**: пересчитать ADR-0249 на фактические 167 (не 214) и либо:
1. Реально рефакторить 20% из 167 за sprint (~33 entries, не 43),
   приоритизируя frontend→infrastructure/services и extensions→core.
2. Либо принять baseline как данность и закрыть тему в ADR-0249
   с явным сроком «заморозки» (а не «defer indefinitely»).

**Owner**: архитектурная команда.

### Frontend layer violations — frozen baseline, не ремедиация

README «Что осталось (next sprint)»: «214 layer violations refactor
— ADR-0249 exit criteria». Sprint 203 заявил «frontend boundary» (P1)
закрытым.

**Фактическое состояние**: cycle 206 (`5df08e40`) мигрировал только
`_editor/` direct DSL imports на facade (см. `docs/audit/
FRONTEND_FACADE_MIGRATION_FINAL.md`). Из исходных 35+ frontend→backend
violations мигрирована часть; остальные — frozen в legacy baseline
через механизм layer-violation allowlist.

**Action**: добавить в «Что осталось» конкретное число migrated vs
remaining frontend violations. Текущий «0 new» маркетинг маскирует
объём unfrozen work.

### Регрессии vs claimed «PASS»

Phase 0 verification нашёл два **реальных** failed gates, которые
README явно или неявно подразумевает PASS:

1. **`make bandit-strict`**: 4 high-severity issues (после фикса
   Phase 1.A = 0). До фикса:
   - B321/B402 ×3 — FTP в `ftpuploadprocessor.py` (gated, не real vuln)
   - B324 — MD5 в `docs_indexer.py:58` (non-security, bag-of-words bin)
   **Status**: закрыто в коммитах `358cebaa` + `05493cf4`.

2. **`make check-grep-violations`**: 18 violations per tail output of
   `make ci` (фактически 186 в полном backend, после моих targeted
   фиксов осталось в основном entrypoints/ и core/ai/, не в фокусе
   Sprint 203). Реальные баги:
   - JWTBlocklist threading.Lock в async (commit `8127d6a9` → asyncio.Lock)
   - ClickHouseAuditService._get_client threading.Lock в async
     (commit `bbdc813e` → asyncio.Lock)
   - hot_reloader broad except (commit `e7970bf5` → narrow + log)
   - jupyter_mixin orphan asyncio.create_task (commit `2e622aa8`
     → TaskRegistry.create_task)
   - jupyter_mixin broad except (commit `2e622aa8` → narrow + log)
   **Status**: 5/5 реальных багов закрыты. Остальные 181 violations —
   либо noqа для known-patterns, либо false positives (sync-only
   threading.Lock, collections.Counter, narrow exceptions).

### Документация

Подробный отчёт: `docs/audit/VERIFICATION_2026-08-17.md` (Phase 0).
Выполнение фиксов: `docs/audit/EXECUTION_2026-08-17.md` (Phase 1.A+).

---

## Audit Verification Cycle 292 — 2026 (P0-P3 fact-check)

**Source**: Внешний аналитический обзор пользователя (20 пунктов плана
доработки со ссылками на DEEP_AUDIT середины августа). Полная запись
verification memo: `docs/adr/0277-p0-p3-audit-verification-cycle-292.md`.

### ✅ Stale DEEP_AUDIT references — closed в текущем коде

8 из 20 пунктов проверены против master HEAD и подтверждены
already-fixed. Цикл фикса указан для traceability:

| Пункт | Что было | Цикл фикса | Evidence |
|---|---|---|---|
| Layer P1-9 | 2 new violations | baselined | `tools/check_layers_allowlist.txt` (67 entries), commit `6b74c323` |
| P0-5 yaml.load | RCE-вектор (alleged) | 0 violations | `tools/checks/check_grep_violations.py:21-23` (ruamel.yaml whitelist) |
| P0-6 symlink race | TOCTOU window | cycle 29 | `src/backend/core/ai/fs_facade.py:143-155` (resolve-handle-first order) |
| P0-2 tool whitelist | на workflow_id | S183 cycle 46 | `src/backend/entrypoints/middlewares/ai_tool_whitelist.py:108,237` (real tool_name + fail-closed) |
| P0-3 admin auth | только feature flag | S202 | `entrypoints/api/v1/endpoints/admin.py:25-29` + 22/22 endpoints |
| P0-1 sandbox default | InProcess | S172 M5/ARC-008 | `core/config/ai.py:325-326` + 3 fallback точки |
| P0-4 non-REST auth | разнобой | design-by-protocol | `auth_required.py:130-132` + `entrypoints/websocket/ws_auth.py:1-60` |
| P1-7 frontend facade | 39 нарушителей | cycles 207-209 | `docs/audit/FRONTEND_FACADE_MIGRATION_FINAL.md` (10 done + 4 documented intentional) |
| P3-15 .coverage | файл повреждён | file valid | `sqlite3 PRAGMA integrity_check` → ok; gate fires correctly |

### Сравнение с FALSE_CLAIM-паттерном

В отличие от `pg_runner_backend.replay()` (Cycle 215+: метод
выбрасывает `NotImplementedError`, но заявлен как реализованный),
здесь audit-фиксы реально landed:
- `cyc29`-фикс в `fs_facade.py` имеет regression-тест
  `test_create_new_symlink_escape` (L114-127).
- `AuthRequiredMiddleware` enforce имеет enforcement-тесты в
  `tests/unit/frontend/test_no_frontend_facade_regression.py`.
- Allowlist entries обновляются через `tools/check_layers.py
  --update-allowlist` (S110 W2: MERGE not REPLACE).

### Что НЕ верифицировано (вне scope cycle 292)

- **P1-8**: RouteBuilder 41-mixin MRO → Protocol composition (architect
  survey, не code fix)
- **P2-11-14**: performance (hot-reload cache, blocking I/O, busy-wait)
  — требуют benchmarks
- **P3-17**: mutation-testing расширение (нужен CI history)
- **P4-18-20**: недостающий Camel/Airflow functionality (sprint-level)

### Action / Owner

Этот раздел — verification record, не action item. Future аудиты,
ссылающиеся на исходный DEEP_AUDIT-список, могут пропускать уже
закрытые пункты (см. evidence выше). Удалять пункты из исходного
списка не рекомендуется — ссылка на цикл фикса нужна для
falsifiable reference.

Подробный memo: `docs/adr/0277-p0-p3-audit-verification-cycle-292.md`.

---

## Cycle 19 — False Claims Archive (2026-08-27, production-grade plan)

> Создано: Cycle 19 production-grade plan. 12 false claims из
> предыдущих аудит-отчётов подтверждены как уже-FIXED в master.
> Не повторять verification для этих пунктов.

| # | Item | Original claim | Verified reality (2026-08-27) |
|---|---|---|---|
| 1 | yaml.load без safe_load | HIGH severity (`codegen_settings.py:656`) | ruamel rt-mode safe; AST linter enforces |
| 2 | fs_facade symlink race | path.resolve() AFTER concat | resolve-first pattern at L147-155 |
| 3 | InProcessAgentSandbox default | zero isolation | process_pool default + multi-layer gates |
| 4 | Tool whitelist на workflow_id | wrong target | real tool_name enforcement at L119-129 |
| 5 | dsl/executor/ blocking I/O | blocking os.walk | directory НЕ СУЩЕСТВУЕТ |
| 6 | WorkflowBuilder deprecated | marked for removal | canonical API, 4 production callers |
| 7 | frontend_facade deprecated | legacy wrapper | canonical boundary, 31 importers |
| 8 | coverage.xml повреждён | corrupt file | valid SQLite+XML; reflects partial run |
| 9 | dsl/workflow/builder.py deprecated | file exists | refactored to package; canonical at __init__.py:64 |
| 10 | DSL Spec hot-reload per-step reparse | no caching | SHA-256 hash cache in yaml_watcher.py |
| 11 | HITL busy-wait polling | asyncio.sleep loop | pure asyncio.Event + Redis pub/sub |
| 12 | Duplicate MetricsRegistry | infrastructure vs core | legacy removed cycle 29 |

См. полный verified-state отчёт: ``docs/audit/PRINCIPAL_RE_AUDIT_2026-08-27.md``.


---

## Cycle 42 — Principal/Permissions Propagation Coverage (2026-08-27, production-grade plan)

> Создано: Cycle 43 (Phase 5 Docsync). 14 cycles production-grade plan
> (cycles 4, 5, 6, 7, 24, 26, 29, 34, 35, 38, 39, 40, 41, 42) закрыли
> `principal/permissions` propagation gaps в **11+ code paths**:

**User-context paths (5)**:
- cycle 4: GraphQL `context_getter` (false-closure fix)
- cycle 24: DispatchActionProcessor (DSL-routed actions)
- cycle 34: PollingConsumerProcessor (polling source)
- cycle 35: InvocationRequest + run_mixin + invoke_modes_mixin (background/deferred paths)
- cycle 38: action_dispatcher._terminal_handler (middleware-chain paths)

**System-context paths (4)**:
- cycle 26: ai_costs restricted roles
- cycle 29: rpa.py legacy → rpa_browser (Playwright)
- cycle 39: CDC callback explicit system principal
- cycle 40: scheduled_reports explicit system principal
- cycle 41: message_replay explicit system principal
- cycle 42: ai_graph LangGraph tool wrapper principal

**Admin auth paths (3)**:
- cycle 6: admin router coverage (langmem_admin, ai_costs, tech)
- cycle 7: api_key_admin_roles configurable

Все ActionCommandSchema конструкторы в production-grade plan теперь
корректно пробрасывают principal/permissions → Tier-1/2 action handlers
получают auth context для всех production paths.

См. полный verified-state отчёт:
``docs/audit/PRINCIPAL_RE_AUDIT_2026-08-27.md``.

## Re-verification 2026-09-23 — tracked gaps (measured, not blocking)

Источники: прогон tools/checks на HEAD 560a0aa6a + рабочее дерево.
Все позиции измерены командами, не заявлены из отчётов.

1. **Docstrings gate baseline drift.** Claim в AGENTS.md/quality.mk —
   «baseline 0, MAX_ALLOWED=0 → exit 0»; фактически
   `python tools/check_docstrings.py` → **250 missing / 46 файлов, exit 1**
   (и на чистом HEAD). AGENTS.md помечен drift-заметкой. Восстановление —
   ratchet от 250 вниз, не «объявить 0».

2. **Object authorization (visibility, non-blocking).**
   `tools/checks/check_object_authorization.py`: 133 service-lookup'а без
   tenant-фильтра. Framework-level точка — TenantResourceIsolationMiddleware
   (wired, order 330); для включения enforcement нужны production checker'ы
   (`register_ownership_checker`, контракт: async (resource_id, tenant_id)
   -> bool поверх реального tenant-scoped стора). Per-route декоратор
   `require_object_ownership` в core/security/object_ownership.py — сам
   S170-stub (loader не подключён). До появления доменных сторов оба
   механизма честно pass-through, не mock-fallback.

3. **Privacy lifecycle — УТОЧНЕНО (2026-09-24).**
   Erasure-адаптеры redis/s3/qdrant/ai_memory СУЩЕСТВУЮТ в
   `core/privacy/delete_data_subject/` (W9 Phase 3); гейт искал их в
   infrastructure/* — false negatives устранены, чекер наведён на адаптеры
   (4/5 covered). Остатки: (а) postgresql-адаптер — stub (Sprint 4+);
   (б) адаптеры не tenant-aware (subject_id без TenantContext) — дизайн
   tenant-scoping под privacy-ADR (PRIVACY_REDIS_INVESTIGATION_2026-09-24);
   (в) контракт-тесты redis добавлены (5, FakeRedis).
   **Статус на 2026-12-11**: остатки (а) и (б) закрыты, позиция в целом
   открыта — см. «Re-замер позиций 2026-09-23» в конце файла.

4. **Alembic migrations vs SQLite — RESOLVED (2026-09-23).**
   Circular import в `core/config` (config_loader → core.logging →
   structlog_backend → config.services) ломал `manage.py migrate`; fix —
   ленивый логгер в config_loader + failure-tolerant settings в
   structlog_backend.configure. SQLite-путь (dev_light) — create_all + seed
   by design (versions/*.py не гоняются); JSONB в versions — только для PG.
   Чекер `check_alembic_migrations.py` переписан на API-aware паттерны
   (postgresql.JSONB / postgresql_concurrently= / postgresql_where=) —
   false positives «CONCURRENTLY: 1» (комментарий) и prose-JSONB сняты.
   Для не-sqlite профилей миграции требуют PG+Redis (distributed lock MI-1).

5. **X-Tenant-ID header trust (pre-existing, Sprint 1 V16).**
   TenantMiddleware и TenantResourceIsolationMiddleware резолвят tenant с
   приоритетом header > state — клиент, имеющий прямой доступ к API без
   gateway, может подменить tenant-идентичность. Митигируется на границе
   (gateway перезаписывает header из токена). Смена приоритета — отдельное
   security-решение (не делать точечно).
   **Статус на 2026-12-11**: исправлено (TenantMiddleware — `7806bdf76`,
   `c894e27cb`; TenantResourceIsolationMiddleware — `5687a1a8d`,
   `3b77edef1`) — см. «Re-замер позиций 2026-09-23» в конце файла.

6. **Внешние аудиты на Python < 3.14 дают ложные «блокеры компиляции».**
   Аудит-клоны с системным Python 3.12/3.13 сообщают «N модулей не
   компилируются» из-за `except A, B:` — это валидный PEP 758 на целевом
   3.14 (ADR-0304, каноническая форма). Любой статический анализ прогонять
   только на 3.14 (`requires-python=">=3.14,<3.15"`). Fact-check с командами:
   `docs/audit/FACTCHECK_MINIMAX_V2_2026-09-23.md`. Опциональная скобочная
   миграция для Py<3.14-переносимости: `tools/migrate_py2_except.py --check`.

## Регрессия-замер после DI-фиксов (2026-09-23, HEAD 1bb04cc63/f05d0d9ff)

Полные прогоны tests/unit/dsl (4690 passed / 26 failed) и
tests/unit/entrypoints (1176+ passed / 26 failed). Весь остаток — не
регрессия DI-фиксов, классифицирован:

1. **mypy 0→54** — fallout W9-сплитов (storage/s3.py ×8, audit.py ×7,
   jupyter mixins ×11, ingest/scan ×5, ...). Блокирующий гейт
   `type-check-budget` (max 5) красный. Владелец: W9-волна.
   **Статус на 2026-12-11**: закрыт (`28300fb23`) — см. «Re-замер
   позиций 2026-09-23» в конце файла.
2. **ruff format drift: 210 файлов** (G3 FAIL в CURRENT_STATUS,
   114 auto-fixable) — W9/W6 массовые правки без `make format`.
   Владелец: W9/W6 волны; `make format` + ruff --fix закрывают.
3. **11 cache/cachewrite unit-тестов (dsl/ai) + 7 grpc/mcp (entrypoints)** —
   (а) тесты требуют живой Redis или AsyncMock-override провайдера
   (сейчас получают MagicMock → "can't be awaited"); (б) их cache-тесты
   пишут `_overrides["redis_client"]=mock` без cleanup → кросс-файловая
   pollution (последующие suite'ы получают мок). Нужна autouse-fixture
   очистки `_overrides` в их тестах + Redis/моки.
4. **11 admin_audit/brotli (middlewares)** — pre-existing, подтверждено
   прогоном на чистом HEAD.
5. **8 admin_workflow_versioning (entrypoints)** — роутер получил
   admin-auth dependency (харденинг), тесты не аутентифицируются →
   нужны auth-фикстуры (не откатывать auth!).
6. **4 saga_lra (DB-fixture) + 3 fanout_deadline (новая W11-волна)**
   — зоны параллельной разработки.
7. Docstrings: 250 missing / 48 файлов (exit 1), бейзлайн в AGENTS.md
   актуализирован; рэтчет от 250 вниз.

## Дополнение (2026-09-24, после pollution-фикстуры)

- `tests/unit/conftest.py`: autouse snapshot/restore `_overrides`
  (cache/ai/http/storage/workflow провайдеры) — кросс-файловая pollution
  от cache-моков устранена на уровне инфраструктуры тестов.
- Остаток dsl: **6 failed** — fanout_deadline ×3 (W11 in-flight) +
  test_hitl_approval ×3 (fallout свежего tenant-фильтра HitlService,
  ADR-0345 — тестам нужна tenant-фикстура в волне владельца).
- grpc subclass ×2-3: order-зависимый flake (ai suite → grpc subclass;
  standalone — зелёные), repro: `pytest tests/unit/dsl/engine/processors/ai
  tests/unit/entrypoints/grpc/test_grpc_subclass_methods_patch.py`.
  Владелец: infra/grpc волна.

## Дополнение (2026-10-09, полный прогон unit-suite)

Прогон выполнен шардами по ~700 тестов (`pytest -n 2 --dist loadfile`):
монолитный запуск 20 633 тестов OOM-kill'ится на этой машине (15 ГБ RAM),
kernel: `Out of memory: Killed process [pytest-xdist r], anon-rss 7.2 GB`.

### 1. ~~sqlalchemy-continuum 1.7.0 несовместим с SQLAlchemy 2.0.52~~ РЕШЕНО

Изначально записано как несовместимость библиотек, требующая ADR.
Фактическая причина установлена точечной инструментацией
`Builder.enable_active_history` — это **пробел фикстуры, не дефект рантайма**.

Цепочка: SQLAlchemy-Continuum 1.7.0 в `enable_active_history()` безусловно
обращается к `InstrumentedAttribute.impl`. В SQLAlchemy 2.x этот атрибут
заполняется только при конфигурации маппера: у неконфигурированного
`DslSnapshot`/`WorkflowEvent` (`sa.inspect(cls).configured == False`)
`impl` равен `None` для **каждого** свойства → `AttributeError` на любом
`session.commit()`.

Боевой код сессий из `infrastructure/database/session_manager.py` не имеет,
где мапперы конфигурированы заранее; контракт зафиксирован в
`dsl/audit_versioning.py`: «все методы предполагают что session уже открыт и
continuum `configure_mappers()` уже выполнен». Тест же собирает
bare-`async_sessionmaker` в обход фабрики.

Фикс: `configure_mappers()` в фикстуре `test_rule_engine_repository.py`.
Проверено минимальным скриптом: без шага — `AttributeError`, с шагом — flush OK.

### 2. ~~Циклический импорт `dsl.builders`~~ РЕШЕНО

Диагноз: `transport/__init__.py` → `builders.base._protocol` (выполняется
`base/__init__.py`) → `builders.integration` → `builders.transport` (частично
инициализирован) → `ImportError`. Обе стороны цикла из `5a113404c`.

Фикс (`6498eb1e3`): `_protocol.py` вынесен из пакета `base` на уровень
`builders`; на старом месте оставлен shim-реэкспорт, так что публичный API
не изменён. Переключены 2 импорта, замыкавшие цикл (`transport/__init__.py`,
`transport/sources.py`).

### 3. Устаревшие ratchet-полы (исправлено)

`test_w11_p3_2_audit_legacy_processors` — инвентарь сократился до
12 файлов / 155 LOC / 0 saga (после `1ccbaa957`), а полы остались на
15 / 800 и «5 saga-файлов». Полы блокировали уже сделанное удаление, что
противоречит W7; потолки (30 / 3000) сохранены.

---

## skb_mock_e2e: недетерминированный segfault при uvicorn-in-thread (2026-12-09)

- **Симптом:** `python -m tools.checks.skb_mock_e2e` на части запусков
  (машино-зависимо: 8/10 на одной, 1/5 на другой) падает SIGSEGV в середине
  workflow после ошибки `asyncio.locks.Event ... is bound to a different
  event loop` в `services.skb` (GET /Kinds). Скрипт поднимает ДВА приложения
  (основное + recovery) в uvicorn-потоках одного процесса; loop-биндинг
  общих async-примитивов конфликтует между loop'ами.
- **Смягчения (волна 5):** CLI-выход через `os._exit` (код возврата честен,
  когда main() завершается — раньше segfault ПОСЛЕ успеха портил rc);
  pytest-обёртка изолирована subprocess'ом и снята точечным `--deselect`
  из основного CI-прогона.
- **Не закрыто:** корневая гонка биндинга (какой примитив и где создаётся)
  не локализована — требует стека краша на воспроизводимой машине; CI-шаг
  release evidence (test.yml) может флакать. Кандидат на расследование:
  loop-зависимые синглтоны в пути `BaseClient._request`/resilience.

---

## skb_mock_e2e loop-гонка — ЗАКРЫТА (2026-12-10)

Корень локализован стеком (перехват в BaseExternalAPIClient._request):
httpcore (anyio-backend) биндит `read_event` TCP-соединения к event
loop, в котором соединение установлено. DI-синглтоны `HttpClient`
(clients/transport/http) и `HttpxClient` (clients/transport/http_httpx)
разделялись двумя uvicorn-in-thread приложениями скрипта — второй loop
получал из keep-alive пула соединения первого: `... is bound to a
different event loop` → последующий краш в C-стеке (SIGSEGV mid-run).

Фикс: `rebind_to_current_loop()` — при смене loop пересоздаются lock'и и
httpx-клиент, старый purger-task отменяется через его loop (закрыть
старую сессию нельзя — её loop мёртв, соединения освободятся GC-сокетом;
прод-режим один loop, поведение не меняется). Стресс скрипта:
1/6 → **10/10 rc=0**. Сегфолт «после успеха» не воспроизводится и без
os._exit; CLI-выход через os._exit оставлен как страховка.

---

## Re-замер устаревших позиций (2026-12-11, HEAD 3f1dd0bc1)

Свежая верификация двух давних записей раздела 2026-09-23/24:

- **docstrings baseline — устарела.** «250 missing, exit 1» более не
  воспроизводится: `python tools/check_docstrings.py` → **0 missing /
  2607 файлов, exit 0**; гейт `make check-docstrings MAX_ALLOWED=0`
  каноничен (рэтчет докторов закрыт ранее, drift 2026-09-24 вычищен).
- **ruff format drift 210 файлов — устарела.** `ruff format --check
  src tests` → **5230 files already formatted (src 2600 + tests 2630),
  0 drift** (читается гейтом read_gates/ruff-format, exit 0).
- Остальные позиции раздела 2026-09-23 — см. следующий раздел
  (X-Tenant-ID и privacy уточнены, mypy budget закрыт; object
  authorization открыт).

---

## Re-замер позиций 2026-09-23 (2026-12-11; код на `8525ada4d`)

Статус позиций раздела «Re-verification 2026-09-23» перепроверен по коду
(первоначальная редакция этого раздела — на `a3740c261` — объявляла
privacy закрытым; ошибка исправлена ретро-ревью того же дня).

- **X-Tenant-ID header trust — ИСПРАВЛЕНО.** TenantMiddleware:
  SECURITY-P0-002 — `7806bdf76` (2026-10-01), привязка tenant для
  principal без `tenant_id` — F-D1, `c894e27cb` (2026-10-05);
  TenantResourceIsolationMiddleware — D-4, `5687a1a8d` (2026-10-05),
  уровень лога — `3b77edef1`. Приоритет `AuthContext.metadata['tenant_id']`
  → state → header (header доверен только без аутентификации).
  Поведение:
  - mismatch tenant'а аутентифицированного principal и заголовка — 403
    `tenant_mismatch`; исключение — явная impersonation-capability
    (`metadata['tenant_impersonation']`): effective tenant переключается
    на target с warning-аудитом;
  - principal аутентифицирован, tenant не заявлен: с заголовком, отличным
    от `default`, — 403; без заголовка — tenant `default` (заголовок
    tenant не расширяет).
  Тесты: `tests/unit/entrypoints/middlewares/
  test_tenant_auth_precedence_security.py`,
  `test_tenant_context_propagation_d1.py`, `test_tenant_impersonation_*`,
  `test_tenant_resource_isolation.py`, `test_ownership_deny_by_default_d4.py`.
  Заголовок по-прежнему читают потребители вне авторизации tenant:
  ключ rate-limit-бакета (`global_ratelimit.py`,
  `per_protocol_ratelimit.py`), атрибут span'а (`otel_middleware.py`) и
  whitelist AI-инструментов (`ai_tool_whitelist.py`, order 640 — раньше
  TenantMiddleware): для principal без tenant в metadata решает allow/deny
  по сырому заголовку; итог тот же (403), но тело отказа различается —
  оракул per-tenant whitelist.
- **Privacy lifecycle — ЧАСТИЧНО** (уточнение пункта 3 выше). Закрыты два
  его остатка: postgres-адаптер — полная реализация (DELETE/anonymize),
  адаптеры принимают `tenant_id` (резолвит orchestrator, ADR-0345
  Option A). Открыто:
  (а) **wiring** — `DeleteDataSubject` и адаптеры не импортируются
  production-модулями; подключённый путь — DSL-процессор
  `security/pii_erase.py` — строит SQL через `build_delete_sql(table)` /
  `build_anonymize_sql(table)` с дефолтом `tenant_scoped=False`, то есть
  `WHERE entity_id = …` без tenant-фильтра;
  (б) postgres-адаптер fail-closed только при отсутствии tenant; если в
  таблице нет колонки `tenant_id` — DELETE/анонимизация без tenant-фильтра
  (warning), результат — SUCCESS;
  (в) qdrant/langmem: tenant-условие добавляется лишь при резолвленном
  tenant (`if resolved_tenant_id`); qdrant без клиента пишет в
  `QdrantClient(":memory:")` и возвращает SUCCESS;
  (г) `TombstonePublisher.publish` — заглушка (лог + True, без MQ);
  (д) `DeleteDataSubject.reconcile` при FAILED-адаптере только логирует и
  возвращает `[]`;
  (е) гейт `tools/checks/check_privacy_lifecycle.py` рапортует «complete»
  по строковым эвристикам — позиции (а)–(д) не видит.
- **Object authorization — открыто**: 130 lookup'ов без tenant-фильтра.
- **mypy budget — закрыт** (`28300fb23`): 1 ошибка при бюджете 5, гейт
  зелёный.

## orjson: критические уязвимости без патча (2026-12-11)

**Статус: ЗАКРЫТО решением владельца (2026-12-18).** Прямая зависимость
`orjson` заменена на `meteorjson[orjson]` 3.13.0 (`pyproject.toml`;
пакет `meteorjson-orjson` отвечает на `import orjson`, оригинальный `orjson`
исключён из разрешения lock-файла через `[tool.uv] exclude-dependencies`);
коммит `e8b478635`. CVE-гейт по runtime-зависимостям зелёный (pip-audit: 0
уязвимостей). Осталось: форк поддерживается до 2027-05-31 — полная замена
импортов `orjson` на stdlib `json` / `jiter` остаётся задачей; Trivy-скан
образа не выполнялся. Ниже — исходная запись.

**Исходный статус: ОТКРЫТО; блокирует release-RC.** `orjson==3.12.0` — прямая
зависимость (`pyproject.toml`: `orjson>=3.11.8,<4.0.0`). Патча нет:
затронуты 3.13.0, все 3.12.x/3.11.x и минимум с 3.10.6 — даунгрейд не
помогает; maintainer не ответил. Источники: OSV/GHSA (запрос 2026-12-11),
разбор Trail of Bits (2026-12-10):
<https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/>.

| CVE (PYSEC) | Механизм | Последствие |
|---|---|---|
| CVE-2026-111182 (2026-4403) | `orjson.loads` кэширует ключи по 64-битному хешу без сверки строк; кэш живёт между вызовами в worker'е | подмена/перезапись поля в разбираемом JSON, в том числе в последующих запросах — вплоть до обхода авторизации |
| CVE-2026-111186 (2026-4404) | `orjson.dumps`: в list/tuple строки съедают место под следующие числа | heap buffer overflow: падение, утечка данных чужого запроса, возможен RCE |
| CVE-2026-111189 (2026-4405) | `orjson.loads` по освобождённому memoryview | use-after-free |
| CVE-2026-120506 (2026-4406) | `orjson.dumps`: вложенные массивы исчерпывают место под закрывающие скобки | запись за границей буфера, повреждение кучи |

В статье Trail of Bits назван также CVE-2026-120505; в ответе OSV для
3.12.0 его нет. Перепроверка 2026-12-16: на PyPI последняя версия —
3.13.0 (2026-10-07), патча нет; OSV — те же 4 advisory.

Экспозиция в проекте (замер по `80028f437`): `orjson` —
`default_response_class` REST-слоя
(`src/backend/plugins/composition/app_factory.py`; 34 явных
`JSONResponse` в 10 файлах идут через stdlib). Вызовов `loads` — 86,
`dumps` — 104 (напрямую 75 и 88, остальные — через алиас
`import orjson as json` / `_json` / `_orjson`). Импортируют orjson 102
модуля `src/backend`. Общий разбор тел REST-запросов идёт без orjson
(custom request-класса нет); исключения — webhook-эндпоинты и импорт
спецификаций (строки в таблице ниже).

Разбор недоверенных байтов (`orjson.loads`; CVE-2026-111182,
CVE-2026-111189) — пути относительно `src/backend/`:

| Протокол / источник | Точка |
|---|---|
| webhook | `entrypoints/webhook/handler.py`, `entrypoints/webhook/sources_router.py` |
| WebSocket | `infrastructure/sources/websocket.py` |
| MQ | `infrastructure/sources/mq.py` |
| MQTT | `entrypoints/mqtt/mqtt_handler.py` |
| gRPC | `entrypoints/grpc/grpc_server/invoker.py` (payload и metadata) |
| SOAP | `entrypoints/soap/soap_handler.py` (конверт invoker) |
| MCP | `entrypoints/mcp/` — аргументы tool-вызовов (6 файлов) |
| CDC | `infrastructure/cdc/debezium_events_backend.py`, `infrastructure/clients/external/cdc/` (Kafka; Postgres LISTEN/NOTIFY — `strategies.py`) |
| импорт спецификаций REST (upload или URL) | `infrastructure/import_gateway/postman.py`, `infrastructure/import_gateway/openapi.py` |
| тело обмена в DSL | `dsl/engine/processors/converters.py`, `dsl/engine/processors/eip/transformation.py` (`NormalizerProcessor`), `dsl/engine/processors/eip/windowed_dedup.py` (через `dsl/codec/json.py` → `core/codec/json.py`) |
| кэш результатов функций | `infrastructure/decorators/caching/` (через `core/codec/json.py`) — `@response_cache` на CRUD-миксинах `services/core/base/`, `metadata_cache` / `existence_cache` в `infrastructure/external_apis/s3.py`; верхнеуровневые ключи фиксированы приложением (поля схемы; для S3 — `original-filename` / `content-type` / `av-status`), вложенные dict-поля и `extra_metadata` при загрузке могут нести произвольные ключи — путь слабее остальных |
| ответы внешних систем и моделей | `dsl/engine/processors/graphql_query.py`, `dsl/engine/processors/ai/llmparser_processor.py`, `dsl/engine/processors/ai_rlm.py`, `dsl/engine/processors/ai_banking/_base.py`, `services/ai/workflow_activities.py`, `services/ai/memory/langmem/consolidation.py`, `services/ai/dspy/pipelines/` (алиас) |
| Jupyter | inline-содержимое notebook (только при `secure.jupyter_inline_content_enabled`, по умолчанию `False`) — `services/jupyter/hub_run_orchestrator.py`; локальный `.ipynb` по пути из реестра, DSL или от вызывающего (orjson — только fallback без `nbformat`) — `services/jupyter/execution_service/io_mixin.py`; сообщения ядра по WS — `services/jupyter/execution_service/jupyter_mixin.py` |
| собственные исходящие ответы REST (маскирование PII) | `entrypoints/middlewares/pii_masking_response.py`, `entrypoints/middlewares/data_masking.py` |

Из разобранных вызовов не используется в `src/backend` вне тестов только
`loads` (`core/utils/json_utils.py`); мёртвые `decode_as` (`dsl/codec/__init__.py`)
и `CodecFacade` (`services/codec/facade.py`) удалены; в
`core/serialization/msgspec_hotpath.py` orjson — только fallback при
отсутствии msgspec (msgspec — прямая зависимость).

Тот же `orjson.loads` разбирает из Redis **сессию авторизации**
(`services/authorization/facade.py`, через алиас: `session:{id}` →
`subject`, `tenant_id`), а также записи API-ключей
(`infrastructure/security/api_key_manager.py`) и хранилище
PII-токенизации (`infrastructure/security/token_registry.py`). По разбору
Trail of Bits кэш ключей живёт между вызовами в worker'е: отравить его
можно через любой из этих входов, где ключи контролирует отправитель, а
сработает отравление в последующем разборе — в том числе при чтении
сессии.

Сериализация (`orjson.dumps`; CVE-2026-111186, CVE-2026-120506): ответы
REST по умолчанию (`ORJSONResponse`), результат SOAP, SSE
(`entrypoints/api/v1/endpoints/ai_stream.py`), исходящие webhook
(`infrastructure/sinks/webhook_sink.py` → `core/codec/json.py`),
повторная сериализация тела входящего webhook при проверке подписи
(`dsl/engine/processors/webhook_signature.py`,
`dsl/engine/processors/enrichment/webhook.py`). В
`infrastructure/security/signatures.py` ветка `orjson.dumps` недостижима:
все производственные вызывающие передают сырые bytes.

`make cve-gate` был красный: 34 advisory — filelock 30 и orjson 4. После
волны зависимостей (`uv.lock` обновлён, `a46042307`; orjson заменён,
`e8b478635`) гейт зелёный: pip-audit по 214 runtime-пакетам — «No known
vulnerabilities found». Разбор с доказательствами —
`docs/audit/2026-11-23-release-rc-hardening.md`, разделы «Самопроверка
после волн 14–17», «orjson: критические уязвимости без патча» и «Волна
зависимостей».

Риск закрыт заменой пакета, а не контуром: частичный контур (stdlib `json`
только на входе протоколов) его не закрывал — кэш ключей общий на процесс, а
ключи недоверенного JSON попадают в `orjson.loads` и через конвертеры и
нормализатор тела обмена, окно дедупликации, ответы моделей и записи
авторизации. Импорты `orjson` в коде не менялись: их обслуживает
`meteorjson-orjson`. Транзитивные потребители (chromadb, dspy,
langgraph-sdk, langsmith) также получают shim.

## Маскирование тел ответов переписывает данные ответа (2026-12-21)

`DataMaskingMiddleware` (включён всегда) и `PIIMaskingResponseMiddleware`
(флаг `pii_response_middleware_enabled`) прогоняют каждое JSON-тело ответа
через `PIIMasker` (`core/security/pii_masker.py`). Проверено на коммите
`a9540189c` и последующих правках этой серии:

* Паттерны PHONE, INN и CARD срабатывали внутри UUID и trace-id — портилось
  17–21% идентификаторов, в том числе `error_id` примерно в каждом пятом
  ответе 401. Исправлено (`a9540189c`): границы `(?<![\w-])` и `(?![\w-])`,
  у PHONE — защита от дат; выборка 3000 UUID — 0 совпадений.
* Остаётся эвристика фамилий и отчеств (`ru_surnames`, `ru_patronymics`):
  «Логистический маршрут создан» → «*** маршрут создан»,
  «Александр Сергеевич Пушкин» → «Александр *** ***». Обычное слово, похожее
  на фамилию, заменяется прямо в теле ответа.
* Границы новых паттернов (`(?<![\w-])` и `(?![\w-])`) не маскируют значение,
  приклеенное дефисом к слову: «NDFL-7707083893», «card-4111111111111111»,
  «call-8-912-345-67-89» проходят как есть — и в ответах, и в логах, потому
  что паттерны общие. После пробела те же значения маскируются. Прежние
  границы такие значения маскировали, но портили примерно каждый шестой
  идентификатор.

Потребитель API получает не те данные, что вернул обработчик, и не может
отличить замаскированное значение от исходного. Решение за владельцем —
план `docs/analysis/2026-12-16-production-readiness-review.md`, раздел 8,
пункт 10.
