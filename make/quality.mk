##@ Quality
##@ Quality

lint: check-env ## Run soft lint; mypy and vulture are non-blocking
	@$(INFO) "Running soft lint..."
	@$(UV_RUN) ruff check $(SOURCE_DIR) $(RUFF_ARGS) || printf '%s\n' "Ruff found issues"
	@MYPY_USE_MYPYC=0 $(UV_RUN) python -X faulthandler -m mypy \
		--cache-dir=/dev/null -p src || printf '%s\n' "Mypy found issues or crashed"
	@$(UV_RUN) vulture $(SOURCE_DIR) --config pyproject.toml || printf '%s\n' "Vulture found possible dead code"
	@$(SUCCESS) "Soft lint complete!"

lint-strict: check-env format-check ## Run strict lint without mypy and vulture
	@$(INFO) "Running strict lint..."
	$(UV_RUN) ruff check $(SOURCE_DIR) $(RUFF_ARGS)
	@$(SUCCESS) "Strict lint passed!"

type-check: check-env ## Run non-blocking mypy type check
	@$(INFO) "Running mypy type check..."
	@MYPY_USE_MYPYC=0 $(UV_RUN) python -X faulthandler -m mypy \
		--cache-dir=/dev/null -p src || printf '%s\n' "Mypy found issues or crashed"
	@$(SUCCESS) "Type check finished!"

type-check-budget: check-env ## Sprint 10 K2: mypy budget gate (рэтчет от baseline)
	@$(INFO) "Running mypy budget gate (baseline из .baselines/mypy.json)..."
	@$(UV_RUN) python tools/checks/mypy_budget.py
	@$(SUCCESS) "Mypy budget OK"

http-contract-smoke: check-env ## HTTP-контракт на живом uvicorn (кэш/SSE/сжатие/tenant)
	@$(INFO) "Running HTTP contract smoke (live uvicorn)..."
	@$(UV_RUN) python tools/checks/http_contract_smoke.py
	@$(SUCCESS) "HTTP contract smoke OK"

skb-mock-e2e: check-env ## Бизнес-workflow СКБ на детерминированном mock'е (заказ→результат→документ)
	@$(INFO) "Running SKB mock E2E (create → poll → download)..."
	@$(UV_RUN) python tools/checks/skb_mock_e2e.py
	@$(SUCCESS) "SKB mock E2E OK"

release-evidence: check-env ## Машинный manifest о готовности (SHA, профиль, коды, артефакты, блокеры)
	@$(INFO) "Collecting release evidence manifest..."
	@$(UV_RUN) python tools/checks/release_evidence.py \
		--profile local \
		--scope "contract:tools/checks/http_contract_smoke.py" \
		--scope "business-workflow:tools/checks/skb_mock_e2e.py" \
		--command "http-contract-smoke:python tools/checks/http_contract_smoke.py" \
		--command "skb-mock-e2e:python tools/checks/skb_mock_e2e.py" \
		--out artifacts/release/evidence.json
	@$(SUCCESS) "Release evidence manifest written"

migration-preview: check-env ## Sprint 175+ W3: SQL migration preview (CRITICAL/HIGH detection)
	@$(INFO) "Running migration preview gate..."
	@$(UV_RUN) python -m src.backend.core.migration_preview.cli_main \
		--alembic-dir src/backend/infrastructure/database/migrations \
		--output /tmp/migration_preview.json
	@$(SUCCESS) "Migration preview OK"

migration-preview-strict: migration-preview ## S175+: STRICT mode (fail on CRITICAL ops)
	@$(UV_RUN) python -m src.backend.core.migration_preview.cli_main \
		--strict --alembic-dir src/backend/infrastructure/database/migrations \
		--output /tmp/migration_preview_strict.json

startup-time-gate: check-env ## Sprint 10 K2 W3: startup-time gate (<3s total, fail-on-regression)
	@$(INFO) "Running startup-time gate..."
	@$(UV_RUN) python tools/checks/startup_time.py
	@$(SUCCESS) "Startup-time gate OK"

doctor: check-env ## Sprint 10 K5 W1: comprehensive dev environment health check
	@$(INFO) "Running make doctor..."
	@$(UV_RUN) python tools/checks/doctor.py --quick
	@$(SUCCESS) "Doctor check finished"

dsl-complexity-check: check-env ## Sprint 10 K3 W2: DSL complexity budget (cyclomatic/nesting/steps)
	@$(INFO) "Running DSL complexity budget check..."
	@$(UV_RUN) python tools/checks/dsl_complexity.py routes/ extensions/ --strict
	@$(SUCCESS) "DSL complexity gate OK"

simulate: check-env ## Sprint 10 K5 W3: CLI dry-run route (ROUTE=<name|path>)
	@$(INFO) "DSL simulate $(ROUTE)..."
	@$(UV_RUN) python tools/dsl_simulate.py $(ROUTE)

plugin-dev: check-env ## Sprint 10 K5 W4: infra-only docker + hot-reload + tests (NAME=<ext>)
	@$(INFO) "Plugin-dev mode for $(NAME)..."
	@$(UV_RUN) python tools/plugin_dev.py --name $(NAME) \
		$(if $(AUTO_TEST),--auto-test,) \
		$(if $(NO_COMPOSE),--no-compose-up,)

type-check-strict: check-env ## Run strict mypy type check (fail-stop; mypy crash is NOT a pass)
	@$(INFO) "Running strict mypy type check..."
	@MYPY_USE_MYPYC=0 $(UV_RUN) python -X faulthandler -m mypy \
		--cache-dir=/dev/null -p src || ( \
		RET=$$?; \
		if [ $$RET -eq 2 ]; then \
			$(ERROR) "Mypy INTERNAL ERROR (crash) — проверка типов НЕ выполнена."; \
			$(WARN) "Это баг mypy, а не пропуск гейта: ранее здесь был `exit 0`,"; \
			$(WARN) "и `make ci` рапортовал успех при нуле выполненных проверках."; \
			$(WARN) "Обходной путь для разработки: `make type-check` (явно non-blocking)."; \
			exit 2; \
		else \
			exit $$RET; \
		fi )
	@$(SUCCESS) "Strict type check passed!"

# ADR-0295: строгий профиль — 9 отключённых в [tool.mypy] error codes
# включены обратно. Метрика Prod-Readiness №2 (budget ≤30).
MYPY_STRICT_CODES := no-untyped-def override arg-type assignment import-untyped union-attr var-annotated call-arg call-overload

type-check-strict-profile: check-env ## Strict-профиль ADR-0295 (9 кодов включены) — метрика №2
	@$(INFO) "Running mypy strict-profile (ADR-0295: +9 error codes)..."
	@MYPY_USE_MYPYC=0 $(UV_RUN) python -X faulthandler -m mypy \
		--cache-dir=.mypy_cache_strict \
		$(foreach CODE,$(MYPY_STRICT_CODES),--enable-error-code=$(CODE)) \
		-p src; \
	RET=$$?; \
	if [ $$RET -eq 2 ]; then \
		$(ERROR) "Mypy INTERNAL ERROR (crash) — strict-профиль НЕ выполнен."; \
		$(WARN) "Раньше здесь был `exit 0`: падение mypy выглядело как успех."; \
		exit 2; \
	fi; \
	exit $$RET

vulture-check: check-env ## Run informational dead code scan
	@$(INFO) "Running vulture dead code scan..."
	@$(UV_RUN) vulture $(SOURCE_DIR) --config pyproject.toml || printf '%s\n' "Vulture found possible dead code"
	@$(SUCCESS) "Vulture scan finished!"

vulture-gate: check-env ## Run strict dead code gate (CI-blocking)
	@$(INFO) "Running vulture dead code gate (min-confidence 80)..."
	@$(UV_RUN) vulture $(SOURCE_DIR) --min-confidence 80 --config pyproject.toml
	@$(SUCCESS) "Vulture gate passed!"

# P3 (cycle 13+22, production-grade plan): mutation testing wrapper.
# Wrapper scripts: tools/run_mutation_tests.sh (high-level) +
# tools/checks/run_mutmut.py (mutmut 3.x patcher for src. imports) +
# tools/checks/check_mutmut.py (CI gate, default threshold 55%).
# Scope: 4 modules (3 baseline + tenancy), см. pyproject.toml [tool.mutmut].
mutation: check-env ## Run mutation testing suite (S39 W4 baseline)
	@$(INFO) "Running mutation testing (scope = pyproject.toml [tool.mutmut].source_paths)..."
	@bash tools/run_mutation_tests.sh

mutation-quick: check-env ## Run mutation testing with --quick mode (single mutant per file)
	@$(INFO) "Running mutation testing in quick mode..."
	@bash tools/run_mutation_tests.sh --quick

mutation-gate: check-env ## CI gate: mutation score from baseline (.baselines/mutation.json), THRESHOLD overrides
	@$(INFO) "Running mutation gate..."
	@if [ -n "$${THRESHOLD:-}" ]; then \
		$(UV_RUN) python tools/checks/check_mutmut.py --threshold $${THRESHOLD}; \
	else \
		$(UV_RUN) python tools/checks/check_mutmut.py; \
	fi

check-docstrings: ##@ Quality Check for missing docstrings in public API
	@$(INFO) "Checking docstring coverage..."
	@$(UV_RUN) python tools/check_docstrings.py $(SOURCE_DIR) $(if $(SUMMARY),--summary,) $(if $(JSON),--json,) $(if $(MAX_ALLOWED),--max-allowed $(MAX_ALLOWED),)

check-docstrings-ratchet: ##@ Quality M10: docstring ratchet (no new missing). Set MAX_ALLOWED to current baseline.
	@$(WARN) "Run \`make check-docstrings MAX_ALLOWED=<N>\` to enforce. Current baseline: 0 missing in 0 files (B4: ratchet complete — gate strict at 0)."

refurb-check: check-env ## Check for modern Python idioms
	@$(INFO) "Running Refurb to modernize code..."
	@if $(UV_RUN) refurb --version >/dev/null 2>&1; then \
		$(UV_RUN) refurb $(SOURCE_DIR); \
	else \
		$(WARN) "Skipping refurb: install it with 'uv add --dev refurb'"; \
	fi

deps-check: check-env ## Check for unused dependencies with Creosote
	@$(INFO) "Checking dependencies..."
	@if $(UV_RUN) creosote --version >/dev/null 2>&1; then \
		$(UV_RUN) creosote --include-deferred -p $(SOURCE_DIR) \
			$(shell [ -f tools/checks/creosote_allowlist.txt ] && \
				awk '!/^#/ && NF {printf " --exclude-dep %s", $$1}' \
					tools/checks/creosote_allowlist.txt) \
			|| printf '%s\n' "Creosote found unused dependencies"; \
	else \
		$(WARN) "Skipping creosote: install it with 'uv add --dev creosote'"; \
	fi
	@$(SUCCESS) "Dependencies check complete!"

deps-declared: check-env ## Wave 13 Q8: гейт объявленных зависимостей (AST vs pyproject)
	@$(INFO) "Checking declared dependencies..."
	@$(UV_RUN) python tools/check_declared_dependencies.py
	@$(SUCCESS) "Declared dependencies check passed!"

deps-declared-update: check-env ## Обновить baseline необъявленных зависимостей
	@$(INFO) "Updating declared-dependencies allowlist..."
	@$(UV_RUN) python tools/check_declared_dependencies.py --update-allowlist

check-decorative-capabilities: check-env ## Wave 13 Q15: гейт декоративных capability-деклараций процессоров
	@$(INFO) "Checking decorative processor capabilities..."
	@$(UV_RUN) python tools/check_decorative_capabilities.py --ci
	@$(SUCCESS) "Decorative capabilities check passed!"

check-dsn-drivers: check-env ## Wave 13 Q9/Q2: гейт объявления DSN-драйверов (блокирующий scope)
	@$(INFO) "Checking DSN driver declarations..."
	@$(UV_RUN) python tools/check_dsn_drivers.py --ci --scope declarations
	@$(SUCCESS) "DSN driver declarations check passed!"

check-dsn-drivers-all: check-env ## Wave 13 Q9: полная проверка доступности DSN-драйверов (требует extras, не блокирует)
	@$(INFO) "Checking DSN driver availability..."
	@$(UV_RUN) python tools/check_dsn_drivers.py --ci --scope availability

check-config-audit: check-env ## Wave 13 Q16: гейт orphan-ключей YAML (опечатки = тихая потеря настройки)
	@$(INFO) "Checking config audit (orphan YAML keys ↔ settings models)..."
	@$(UV_RUN) python tools/config_audit.py --scope orphans
	@$(SUCCESS) "Config audit check passed!"

check-config-audit-missing: check-env ## ADR-0373: гейт недокументированных секретов (scope missing)
	@$(INFO) "Checking config audit (missing secrets ↔ .env.example)..."
	@$(UV_RUN) python tools/config_audit.py --scope missing
	@$(SUCCESS) "Config audit (missing secrets) check passed!"

check-env-example: check-env ## ADR-0373: .env.example — только секреты с пустыми значениями
	@$(INFO) "Checking .env.example (secrets-only rule)..."
	@$(UV_RUN) python tools/check_env_example.py --secrets-only
	@$(SUCCESS) "Env example check passed!"

check-config-audit-full: check-env ## Wave 13 Q16: полный аудит конфига (включая missing-secret, не блокирует)
	@$(INFO) "Checking full config audit (orphans + missing)..."
	@$(UV_RUN) python tools/config_audit.py --scope all

check-config-audit-update: check-env ## Обновить baseline рассинхронизации конфигурации
	@$(INFO) "Updating config-audit allowlist..."
	@$(UV_RUN) python tools/config_audit.py --update-allowlist

deps-check-strict: check-env ## Strict dependency check with Creosote
	@$(INFO) "Running strict dependency checks..."
	@if $(UV_RUN) creosote --version >/dev/null 2>&1; then \
		$(UV_RUN) creosote --include-deferred -p $(SOURCE_DIR) \
			$(shell [ -f tools/checks/creosote_allowlist.txt ] && \
				awk '!/^#/ && NF {printf " --exclude-dep %s", $$1}' \
					tools/checks/creosote_allowlist.txt); \
	else \
		$(ERROR) "creosote is not installed in uv env"; \
		printf '%s\n' "Run: uv add --dev creosote"; \
		exit 1; \
	fi
	@$(SUCCESS) "Strict dependency checks passed!"

secrets-check: check-env ## Scan source code for secrets using detect-secrets
	@$(INFO) "Scanning for secrets..."
	@if $(UV_RUN) detect-secrets --version >/dev/null 2>&1; then \
		$(UV_RUN) detect-secrets scan $(SOURCE_DIR) \
			--exclude-files '.*migrations/versions/.*\.py$$'; \
	else \
		$(WARN) "Skipping detect-secrets: install it with 'uv add --dev detect-secrets'"; \
	fi
	@$(SUCCESS) "Secrets check completed!"

audit: ## Run security and dependency audit
	@$(MAKE) secrets-check
	@$(MAKE) deps-check
	@$(SUCCESS) "Full security audit completed!"

pii-audit-smoke: check-env ## S24 W1: PII detector smoke audit (10-doc mini gold-set; precision/recall)
	@$(INFO) "Running pii-audit-smoke (10-doc mini gold-set)..."
	@$(UV_RUN) python tools/checks/pii_audit.py --mode smoke --threshold 0.85 \
		|| $(WARN) "[pii-audit-smoke] precision/recall below threshold (smoke target 0.85)"

pii-audit: check-env ## S24 W1: PII detector full CI-gate (1000-doc hybrid ru-gold-set; DoD-2 precision/recall >= 0.9)
	@$(INFO) "Running pii-audit (1000-doc hybrid ru-gold-set; ADR-NEW-16 DoD-2)..."
	@mkdir -p dist
	@$(UV_RUN) python tools/checks/pii_audit.py --mode full --threshold 0.9 \
		--report dist/pii-audit-report.json \
		&& $(SUCCESS) "[pii-audit] precision/recall >= 0.9 на hybrid gold-set"

pii-bootstrap: check-env ## S24 W1: Download spaCy ru_core_news_lg weights (~1.5GB)
	@$(INFO) "Downloading spaCy ru_core_news_lg..."
	@$(UV_RUN) python -m spacy download ru_core_news_lg
	@$(SUCCESS) "spaCy ru_core_news_lg installed"

ai-rag-eval: check-env ## Wave 6 GAP-AI: RAGAS evaluation (faithfulness/answer_relevancy/context_precision)
	@$(INFO) "Running RAGAS evaluation (banking samples)..."
	@$(UV_RUN) python -m tools.checks.ragas_runner --dataset banking \
		&& $(SUCCESS) "[ai-rag-eval] metrics >= thresholds" \
		|| $(WARN) "[ai-rag-eval] metrics below threshold (см. artifacts/ragas/)"

ai-rag-eval-strict: check-env ## Wave 6 GAP-AI: RAGAS evaluation как blocking-gate (exit 1 при провале метрик)
	@$(INFO) "Running RAGAS evaluation strict (CI gate)..."
	@mkdir -p artifacts/ragas
	@$(UV_RUN) python -m tools.checks.ragas_runner --dataset banking
	@$(SUCCESS) "[ai-rag-eval-strict] все метрики выше порога"

check-hardcoded-prompts: check-env ## Wave 13 GAP-AI: скан hardcoded LLM-prompts (warn-only)
	@$(INFO) "Running check-hardcoded-prompts (services/ai, min-length=50)..."
	@$(UV_RUN) python -m tools.checks.check_hardcoded_prompts \
		--root src/backend/services/ai \
		--allowlist tools/checks/prompt_allowlist.txt

check-hardcoded-prompts-strict: check-env ## Wave 13 GAP-AI: blocking-gate hardcoded prompts (exit=1 при findings)
	@$(INFO) "Running check-hardcoded-prompts --strict (CI gate)..."
	@$(UV_RUN) python -m tools.checks.check_hardcoded_prompts \
		--root src/backend/services/ai \
		--root src/backend/core/ai \
		--allowlist tools/checks/prompt_allowlist.txt \
		--strict

api-fuzz: check-env ## schemathesis API fuzzing через tools/api_fuzz_runner.py (цель неблокирующая; блокирующий гейт — workflow api-fuzz)
	@$(INFO) "Running api-fuzz (schemathesis property-based testing)..."
	@mkdir -p dist
	@$(UV_RUN) python tools/api_fuzz_runner.py \
		--openapi http://$(UVICORN_HOST):$(UVICORN_PORT)/openapi.json \
		--report dist/schemathesis-report.json \
		|| $(WARN) "[api-fuzz] нарушения или ошибка запуска — отчёт в dist/schemathesis-report.json (цель неблокирующая)"

# P1 S172 W2: Architecture ratchet — архитектурный запрет на прямые
# импорты src.backend.* из src/frontend/*. Включает:
# 1. Frontend layer boundary (test_layer_boundary.py): проверка facade-only.
# 2. api_clients/ boundary (test_arch_ratchet.py): thin-client boundary.
# При нарушении — exit 1 (CI-blocking).
arch-ratchet: check-env ## P1 S172 W2: architecture ratchet (frontend layer + api_clients boundary)
	@$(INFO) "Running frontend architecture ratchet..."
	@$(UV_RUN) pytest tests/unit/frontend/test_layer_boundary.py tests/unit/frontend/test_arch_ratchet.py -q --no-header
	@$(SUCCESS) "Architecture ratchet passed!"



check-no-duplicate-scripts: ## S64 org-2: fail if scripts/ and tools/ have duplicate file names
	@$(UV_RUN) python tools/checks/no_duplicate_scripts.py

# Cycle 163 cache audit (ADR-0352 Stage 1): CI guard предотвращает несанкционированные
# определения class UnifiedCacheFacade, потерянные re-exports в cache.__init__,
# дублирование module-level cache_settings singleton. См. docs/adr/0352.
check-cache-facade-uniqueness: ## Cycle 163 / ADR-0352: cache facade uniqueness guard
	@$(INFO) "Checking cache facade uniqueness (ADR-0352 Stage 1)..."
	@$(UV_RUN) python tools/checks/check_cache_facade_uniqueness.py --strict
	@$(SUCCESS) "Cache facade uniqueness verified!"

check-cache-facade-uniqueness-json: ## Cycle 163 / ADR-0352: cache facade check (machine-readable JSON)
	@$(UV_RUN) python tools/checks/check_cache_facade_uniqueness.py --json

alembic-drift: check-env ## Cycle-15 (D-AUDIT-1504): Alembic schema drift detection gate (--metadata-only offline mode)
	@$(UV_RUN) python -m tools.check_alembic_drift --metadata-only

alembic-drift-db: check-env ## Cycle-15 (D-AUDIT-1504): Alembic drift check vs live DB (DATABASE_URL required)
	@$(UV_RUN) python -m tools.check_alembic_drift

alembic-drift-suggest: check-env ## Cycle-15 (D-AUDIT-1504): generate migration draft from drift (developer-only, non-CI)
	@$(UV_RUN) python -m tools.check_alembic_drift --suggest-fix

# ============================================================================
# Audit 2026-09-21: tools/checks/*.py — release-ready automated gates
# ============================================================================

scan-isolated: check-env ## Audit 2026-09-21: runtime reachability gate для core/ modules (--strict = exit 1 if isolated)
	@$(INFO) "Scanning core/ modules for isolation..."
	@$(UV_RUN) python tools/checks/scan_isolated_modules.py --strict
	@$(SUCCESS) "No isolated core/ modules!"

feature-inventory: check-env ## Audit 2026-09-21: regenerate docs/FEATURE_INVENTORY.md из scan results
	@$(INFO) "Regenerating FEATURE_INVENTORY.md..."
	@$(UV_RUN) python tools/checks/generate_feature_inventory.py
	@$(SUCCESS) "FEATURE_INVENTORY.md regenerated"

regen-status: check-env ## Audit 2026-09-21: regenerate docs/CURRENT_STATUS.md из real gate results
	@$(INFO) "Regenerating CURRENT_STATUS.md..."
	@$(UV_RUN) python tools/checks/generate_current_status.py
	@$(SUCCESS) "CURRENT_STATUS.md regenerated"

check-graphify: check-env ## Audit 2026-09-21: graphify CLI + pinned version + manifest freshness
	@$(INFO) "Checking graphify version..."
	@$(UV_RUN) python tools/checks/check_graphify_pinned.py --strict
	@$(SUCCESS) "Graphify version OK!"

# ============================================================================
# Audit 2026-09-22: production readiness verification tools
# ============================================================================

check-migrations: check-env ## Audit 2026-09-22: alembic heads + SQLite/PG DDL compatibility
	@$(INFO) "Checking alembic migrations..."
	@$(UV_RUN) python tools/checks/check_alembic_migrations.py

check-tenant-isolation: check-env ## Audit 2026-09-22: cross-tenant security check (--strict = exit 1)
	@$(INFO) "Checking tenant isolation..."
	@$(UV_RUN) python tools/checks/check_tenant_isolation.py --strict
	@$(UV_RUN) python tools/checks/check_no_new_optional_tenant.py --strict
	@$(SUCCESS) "No cross-tenant access patterns detected!"

check-object-auth: check-env ## Audit 2026-09-22: object-level authorization matrix
	@$(INFO) "Checking object authorization coverage..."
	@$(UV_RUN) python tools/checks/check_object_authorization.py

check-cancellation: check-env ## Audit 2026-09-22: cancellation/backpressure contract
	@$(INFO) "Checking cancellation contract..."
	@$(UV_RUN) python tools/checks/check_cancellation_contract.py

check-deadline-propagation: check-env ## Sprint 12 (ADR-0305): deadline propagation completeness (human-readable)
	@$(INFO) "Checking deadline propagation (ADR-0305)..."
	@$(UV_RUN) python tools/checks/check_deadline_propagation.py

check-deadline-propagation-strict: check-env ## Sprint 12 (ADR-0305): blocking gate (exit 1 при LEGACY/PARTIAL)
	@$(INFO) "Checking deadline propagation (ADR-0305) — strict..."
	@$(UV_RUN) python tools/checks/check_deadline_propagation.py --strict

check-deadline-propagation-json: check-env ## Sprint 12 (ADR-0305): machine-readable JSON для CI integration
	@$(INFO) "Checking deadline propagation (ADR-0305) — JSON..."
	@$(UV_RUN) python tools/checks/check_deadline_propagation.py --json

check-privacy-lifecycle: check-env ## Audit 2026-09-22: privacy lifecycle coverage (DeleteDataSubject)
	@$(INFO) "Checking privacy lifecycle..."
	@$(UV_RUN) python tools/checks/check_privacy_lifecycle.py

check-release-gate: check-env ## Audit 2026-10-01 (F-Z): release-gate.yml не падает гарантированно
	@$(INFO) "Checking release-gate consistency..."
	@$(UV_RUN) python tools/checks/check_release_gate.py

audit-2026-09-22: check-env ## Audit 2026-09-22: run all new production readiness gates
	@$(INFO) "Running all audit-2026-09-22 gates..."
	@$(UV_RUN) python tools/checks/check_alembic_migrations.py
	@$(UV_RUN) python tools/checks/check_tenant_isolation.py --strict
	@$(UV_RUN) python tools/checks/check_object_authorization.py
	@$(UV_RUN) python tools/checks/check_canonical_errors.py
	@$(UV_RUN) python tools/checks/check_cancellation_contract.py
	@$(UV_RUN) python tools/checks/check_privacy_lifecycle.py
	@$(UV_RUN) python tools/checks/check_deadline_propagation.py --strict
	@$(SUCCESS) "All audit gates complete!"

# ADR-0453: покрытие по группам (dev-box OOM на монолитном прогоне).
coverage-grouped: check-env ## Покрытие по группам + coverage combine
	@$(INFO) "Running grouped coverage (ADR-0453)..."
	@$(UV_RUN) bash tools/run_coverage_grouped.sh --out coverage.xml
	@$(UV_RUN) python -m coverage report | tail -20
	@$(SUCCESS) "Grouped coverage report ready"
