# Settings Guide (Sprint 171 — M6.1)

> **Конфигурация, hot-reload, secrets, constants.**
> 30+ pydantic-settings модулей + Consul integration + file fallback.

## Архитектура

```
Источники (по приоритету):
  init → env → Vault → Consul → YAML → .env → file-secrets
                    ↓
            ConfigLoader (pydantic-settings)
                    ↓
              @lru_cache singleton
                    ↓
        Hot-reload (watchfiles → on_reload → Settings.reload())
                    ↓
              Services consume
```

**Слои:**
1. **YAML profiles** — `config_profiles/{base,dev,dev_light,prod,staging}.yml` (2025 lines, 152 top-level keys)
2. **ConfigLoader** — loads + merges base + env-specific
3. **pydantic-settings** — 30+ typed `*Settings` classes (`BaseSettings`)
4. **Singleton** — `@lru_cache` for each settings class
5. **Hot-reload** — `src/backend/core/config/hot_reload.py` (watchfiles)
6. **Consul** — opt-in runtime-config source (fail-silent fallback)

## Settings classes (30+)

| Module | Class | Purpose |
|--------|-------|---------|
| `core/config/settings.py` | `Settings` | Top-level aggregator |
| `core/config/base/app_base.py` | `AppBaseSettings` | App defaults |
| `core/config/ai.py` | `AIProvidersSettings` | OpenAI/MiniMax/etc. |
| `core/config/database.py` | `DatabaseConnectionSettings` | SQLAlchemy |
| `core/config/clickhouse.py` | `ClickHouseSettings` | Analytics |
| `core/config/elasticsearch.py` | `ElasticsearchSettings` | Search |
| `core/config/influxdb.py` | `InfluxDBSettings` | Time-series |
| `core/config/mongo.py` | `MongoConnectionSettings` | NoSQL |
| `core/config/rag.py` | `RAGSettings` | RAG pipeline |
| `core/config/security.py` | `SecureSettings` | Auth/AuthZ |
| `core/config/services/cache.py`, `services/storage.py` | `CacheSettings`, `FileStorageSettings` | Caching + storage |
| `core/config/plugin_loader.py` | `PluginLoaderSettings` | Plugin discovery |
| `core/config/express.py` | `ExpressSettings` | API express |
| `core/config/lineage.py` | `LineageSettings` | Data lineage |
| `core/config/dsl.py` | `DSLSettings` | DSL routing |
| `core/config/cert_store.py` | `CertStoreSettings` | TLS certs |
| `core/config/external_apis/*.py` | `*APISettings` | External API configs |
| `core/config/consul_config.py` | `ConsulConfig` | Consul source |
| `core/config/workflow.py` | `WorkflowSettings` | Temporal/LiteTemporal |
| `core/config/http_base.py` | `HttpBaseSettings` | HTTP defaults |
| `core/config/constants.py` | `Constants` | Static constants |

## Constants (Ponytail)

`src/backend/core/config/constants.py` — `Constants` dataclass:
- `ROOT_DIR`, `MOSCOW_TZ`, `RETRY_EXCEPTIONS`, `CHECK_SERVICES_JOB`, `INITIAL_DELAY`
- Re-exports from `_resilience_consts.py`:
  - `DEFAULT_CB_FAILURE_THRESHOLD`, `DEFAULT_CB_FAST_FAILURE_THRESHOLD`
  - `DEFAULT_CB_RECOVERY_SECONDS`, `DEFAULT_CB_FAST_RECOVERY_SECONDS`
  - `DEFAULT_RETRY_MAX_ATTEMPTS`, `DEFAULT_RETRY_INITIAL_BACKOFF`
  - `DEFAULT_RETRY_BACKOFF_MULTIPLIER`, `DEFAULT_RETRY_JITTER`

**Ponytail rule**: параметры processors (timeout, max_iterations) имеют sensible defaults в kwarg, не магические числа из constants.

Значения, которые действительно требуют настройки (retry/CB-пороги,
интервалы), вынесены в YAML — см. «Константы как конфигурация (ADR-0375)».

## Приоритет источников (ADR-0372)

`BaseSettingsWithLoader.settings_customise_sources` — единственное место,
где задан порядок. **Выше = приоритетнее** (побеждает остальных):

| # | Источник | Что задаёт | Как включается |
|---|---|---|---|
| 1 | init-параметры | `Settings(...)` / `SomeSettings(value=...)` | всегда |
| 2 | env процесса | реальные переменные окружения | всегда |
| 3 | Vault (KV v2) | секреты (`vault.enabled: true`) | `vault.enabled` / `VAULT_ENABLED` |
| 4 | Consul KV | runtime-конфиг, префикс `runtime/{yaml_group}/` | `CONSUL_ENABLED=true` + `CONSUL_ADDR` |
| 5 | YAML | несекретная конфигурация | `config_profiles/base.yml` + overlay профиля |
| 6 | `.env` | **только секреты** (см. `.env.example`) | файл `<repo_root>/.env` |
| 7 | file-based secrets | docker/secrets-файлы | всегда |

**Что перекрывает что:**

| Источник | Перекрывается | Комментарий |
|---|---|---|
| env процесса | всё | в т.ч. переменные из `.env`, если значение отличается от файла |
| Vault | YAML, `.env`, file-secrets | секреты Vault важнее локального файла |
| Consul | YAML, `.env`, file-secrets | runtime-конфиг важнее статичного YAML |
| YAML | `.env`, file-secrets | несекретные значения живут только здесь |
| `.env` | file-secrets | заполняет лишь то, чего нет в YAML/Consul/Vault |

**Важно про `.env`:**

* `.env` — **отдельный источник с приоритетом №6**, а не подмена
  окружения: значения из файла не перебивают YAML/Vault/Consul.
  Значение из `.env`, совпадающее с реальной переменной окружения,
  считается реальной переменной (окружение приоритетнее файла).
* `.env` читается явно: `load_env_file()` /
  `ensure_env_file_loaded()` в `config_loader.py`; точка загрузки — **вход
  в цепочку источников** (`settings_customise_sources`), а не импорт
  модуля. CLI может вызвать `load_env_file()` раньше — вызов идемпотентный.
* Секреты в YAML быть не должно — гейт `tools/config_audit.py` и
  `tools/check_env_example.py --secrets-only`.

**Порядок загрузки в runtime:**

```
init → env → Vault → Consul → YAML → .env → file-secrets
```

**Fail-closed / fail-soft:**

* YAML — **fail-closed**: нет `config_profiles/{profile}.yml` → `RuntimeError`
  на старте (тихий откат на дефолты запрещён);
* Vault / Consul — **fail-soft**: недоступны → источник отдаёт `{}`,
  конфигурация собирается из остальных.

## Hot-reload (D-rule)

`src/backend/core/config/hot_reload.py`:
- `watchfiles.awatch` background task on `config_profiles/` (абсолютные
  пути от корня репозитория — не зависят от CWD)
- Debounce window 0.5s
- Валидация падает → старая версия остаётся
- Audit emit для всех reload events
- Feature-flag: `feature_flags.route_loader_hot_reload` (default OFF до staging)

**`Settings.reload()` (ADR-0372):** перечитывает все источники, сбрасывает
YAML-кэш и кэш секретов Vault, пересоздаёт вложенные `Settings` и
модульные синглтоны и обновляет их **in-place** (ссылки потребителей
не ломаются). Отчёт: `{"reloaded": [...], "failed": [...]}`.

**Честный отчёт:** `POST /api/v1/admin/config/reload` возвращает
`succeeded`/`failed`/`callbacks`/`ok`; отсутствие `settings.reload()` или
ошибка callback'а — это **ошибка** (`failed` непустой), а не «успех».

**Предел hot-reload: пулы БД не пересоздаются (ADR-0385, ADR-0400).**
SQLAlchemy
`engine`/`pool` печётся при создании (`DatabaseInitializer`,
`ExternalDatabaseRegistry`), поэтому изменение `database.*` /
`external_databases.*` в YAML **не применяется к живому пулу** — нужен
**рестарт процесса**. Hot-reload перечитывает настройки, но уже
созданный engine продолжает использовать старые `pool_size`,
`pool_timeout`, DSN и т.д. Операторам это фиксировано явно (ADR-0385),
чтобы правка YAML не выглядела применённой.

С ADR-0400 отчёт reload'а содержит поле `restart_required` со списком
секций (`database.*`, `external_databases.*`) и сопровождается
WARNING-логом — «молчаливый» reload без такого предупреждения больше не
возможен. Подробнее — [HOT_RELOAD.md](HOT_RELOAD.md).

## GraphQL-интроспекция (ADR-0400)

Ключ `graphql.enable_introspection` (секция `graphql` в
`config_profiles/*.yml`) теперь **подключён** к рантайму: раньше правило
срабатывало только по окружению, и конфиг был «не подключён» — значение
из профиля ни на что не влияло.

Интроспекция (`__schema` / `__type`) разрешена **только** при
одновременном выполнении **обоих** условий:

1. `graphql.enable_introspection == true`;
2. `app.environment == "development"`.

В staging/prod интроспекция запрещена независимо от флага
(`NoIntrospectionRule` в `src/backend/entrypoints/graphql/graphql_guards.py`).
Если конфиг недоступен — fail-closed (запрет).

Профильный гейт (`core/config/validator/profile_merge.py`) в
prod/staging поднимает **CRITICAL**, если
`graphql.enable_introspection: true` (`graphql.introspection_enabled_in_prod`).
В `config_profiles/prod.yml` ключ выключен явно.

> Ограничение: корневой `Settings` (`core/config/settings.py`) не отдаёт
> секцию `graphql` — `settings.graphql.enable_introspection` требует
> одной строки в корневом агрегаторе (вне зоны волны 20); сейчас
> используется модельный синглтон
> `core.config.services.graphql.graphql_settings`.

## Consul integration (D-rule)

**2 integration points:**
1. `ConsulCertBackend` (`src/backend/infrastructure/security/cert_store/backend_consul.py`)
   - Cert store: Consul KV v2 с `pem`, `fingerprint`, `expires_at`
   - History: single-element (Consul KV v2 не имеет native history)
   - Lazy import + fail-silent (если Consul недоступен)

2. `ConsulConfigSettingsSource` (`src/backend/core/config/config_loader.py`)
   - Hot-reload runtime-config из Consul KV
   - Opt-in через `CONSUL_ENABLED=true` + `CONSUL_ADDR`
   - Fail-silent: `load_data()` returns `{}` if unreachable
   - Prefix: `runtime/{yaml_group}/`
   - **Приоритет выше YAML** (ADR-0372) — иначе Consul-перекрывался YAML

**File fallback**: если Consul disabled/unavailable → YAML profiles + pydantic-settings defaults.

## YAML config profiles

`config_profiles/`:
- `base.yml` (994 lines, 69 top-level keys) — defaults для всех
- `dev.yml` (198 lines, 15 keys) — dev environment overrides
  - по исполнению (2026-12-24, F-01): `ssl_mode: "prefer"` ломает старт на базе без SSL — нужен `DB_SSL_MODE=disable`;
- `dev_light.yml` (226 lines, 23 keys) — sqlite/aiosqlite dev mode
- `staging.yml` (277 lines, 22 keys) — staging-specific
- `prod.yml` (330 lines, 23 keys) — production overrides

Обязательные без умолчаний (во всех профилях): `DADATA_API_KEY` (не менее
32 символов), `SKB_API_KEY`, адрес и учётные данные Mongo (`MONGO_*`) — без них
настройка не проходит валидацию, хотя интеграции необязательные; Mongo —
обязательная операция старта, `MONGO_ENABLED=false` её отключает (по исполнению
2026-12-24, F-01; пароль Mongo — не менее 8 символов).

**Inheritance**: env-specific profile накладывается поверх `base.yml`. Документировано в начале каждого профиля.

### Покрытие yaml-групп (ADR-0375)

Каждая из 70 yaml-групп (`yaml_group: ClassVar[str]`) обязана иметь
секцию в `base.yml` **или** быть перечислена в
`tests/unit/core/config/yaml_group_allowlist.txt` с явной причиной:

| Исключение | Причина |
|---|---|
| `features` | `profile-overlay-only` — 262 feature-флага задаются per-профиль |
| `workflow` | `runtime-only` — модель без полей (extension point) |

Секции в `base.yml` содержат **только несекретные поля**; значения равны
дефолтам моделей (поведение не меняется — параметр становится
конфигурируемым). Гейт: `tests/unit/core/config/test_yaml_group_coverage.py`
(плюс `tools/config_audit.py --scope orphans` → 0).

### Merged-валидация профиля (ADR-0375)

`python manage.py validate-profile <env>` валидирует **слиянный** конфиг
(`base.yml` + overlay), а не только overlay:

1. синтаксис overlay-файла;
2. merge base + overlay (`core/config/validator/profile_merge.py`);
3. prod-инварианты по merged-значениям;
4. `ConfigValidator` по merged-конфигу → CRITICAL = exit 1,
   WARNING = exit 1 при `--strict`;
5. секция `constants` — ограничения полей (`ge=0` / `gt=0`) → CRITICAL
   = exit 1 (ADR-0377);
6. секции БД — `database` (`DatabaseConnectionSettings`) и
   `external_databases` (`ExternalDatabasesSettings`) валидируются
   **моделями** (ADR-0385): `pool_size: 0`, `port: 99999`, опечатка в
   подключении (`sslmode` вместо `ssl_mode`) → CRITICAL = exit 1.

CLI не требует секретов: секции собираются через `model_construct`.

### Feature-флаг `db_call_procedure_enabled` (ADR-0389)

Флаг **выключен по умолчанию** (`default=False`, ADR-0380): вызов stored
procedure — исполняемый код в БД, поэтому включается только явным решением.

| Что | Как |
|---|---|
| Включить в профиле | `features: { db_call_procedure_enabled: true }` в overlay'е (`config_profiles/<env>.yml`) |
| Включить через env | `FEATURE_DB_CALL_PROCEDURE_ENABLED=true` (env приоритетнее YAML, ADR-0372) |
| Где живёт модель флага | `core/config/features/sprint5_dsl.py::Sprint5DSLFlags.db_call_procedure_enabled` |

Поведение шага `db_call_procedure` (`dsl/engine/processors/db_call_procedure.py`):

* флаг **выключен** → шаг пропускается (`skipped`), маршрут не падает;
  причина — в `exchange.properties["db_call_procedure_skip_reason"]` и в
  WARNING-логе `dsl.processors.db_call_procedure`;
* флаг **недоступен** (ошибка чтения) → `exchange.fail(...)` (fail-closed,
  ADR-0380);
* тексты обоих сообщений называют флаг и способ его включения.

**Требования к профилю внешней БД** (иначе шаг не дойдёт до БД):

* в секции `external_databases` профиля объявлено подключение
  (`connections[]`) с `profile_name`, `type`, `host`, `port` и **схемой**
  (`schema:` → `db_schema`); именно из неё берётся схема вызова по
  умолчанию (`schema` шага имеет приоритет);
* креды — через env `EXT_DB_<PROFILE>_USERNAME` / `EXT_DB_<PROFILE>_PASSWORD`
  или Vault (ADR-0385);
* процедура должна существовать в этой схеме; вызов уходит через
  `CALL`/`EXEC`/`BEGIN..END` по типу СУБД.

**Инвариант профиля:** если в профиле объявлены внешние БД, а флаг выключен —
`manage.py validate-profile <env>` даёт **WARNING**
(`feature_flag.db_call_procedure_disabled`), а не CRITICAL: внешняя БД может
быть и без вызовов процедур. WARNING виден до деплоя (exit 1 — только при
`--strict`).

### Профили без env-плейсхолдеров (ADR-0377)

**YAML-профили не поддерживают подстановку `${VAR:-default}`.** Загрузчик
(`core/config/config_loader.py`) читает YAML как есть, а Helm эти файлы не
шаблонизирует — плейсхолдер попадал в рантайм как есть:

* `policy.opa_url = "${OPA_URL:-http://opa:8181}"` → OPA-клиент получал
  невалидный URL, все решения становились `deny` (`opa_unavailable`);
* `policy.casbin_model_path = "${CASBIN_MODEL_PATH:-...}"` →
  `FileNotFoundError: '${CASBIN_MODEL_PATH:-/etc/casbin/model.conf}'`.

Правило: **в YAML — только литералы**, переопределение — через env
(приоритет env выше YAML, ADR-0372). Для policy-движков префикс —
`POLICY_` (`core/config/services/policy.py::PolicySettings`):

| YAML-ключ | env-переменная |
|---|---|
| `policy.opa_url` | `POLICY_OPA_URL` |
| `policy.opa_policy_name` | `POLICY_OPA_POLICY_NAME` |
| `policy.casbin_model_path` | `POLICY_CASBIN_MODEL_PATH` |
| `policy.casbin_policy_path` | `POLICY_CASBIN_POLICY_PATH` |
| `policy.engine_enabled` | `POLICY_ENGINE_ENABLED` |

Гейт: `tests/unit/core/config/test_profile_invariants.py` — в строковых
значениях всех YAML-профилей нет `${...}`.

### WAF allowlist и внешние интеграции (ADR-0377)

При `waf.strict=true` исходящий запрос к хосту вне `waf.allow_hosts`
блокируется (`core/net/waf.py` → `WafBypassError`). Поэтому в prod/staging
allowlist обязан содержать хосты внешних интеграций
(`src/backend/services/integrations/**`):

| Интеграция | YAML-ключ | Хост в allowlist |
|---|---|---|
| СКБ-Техно | `skb.prod_url` | `api.skb-techno.ru` |
| DaData | `dadata.base_url` | `suggestions.dadata.ru` |

Запросы этих интеграций идут **напрямую** (минуя WAF-шлюз
`http.waf_url`) — без allowlist'а они полностью не работали.
Webhook-relay (`services/integrations/webhook_relay.py`) в allowlist не
входит: цели задаются динамически, per-webhook.

Гейт: `test_profile_invariants.py` — allowlist prod/staging покрывает
хосты интеграций, и проба `WafPolicy.evaluate(url)` даёт `allowed`.

### Прод-значения: контракты (ADR-0407)

Четыре «прод-значения, оставленные осознанно»
(`docs/roadmap/OWNER_TASKS.md` § 3) переведены из комментариев в
**исполняемые проверки** `core/config/validator/profile_merge.py`: они
работают по merged-конфигу (`base.yml` + overlay) и видны в
`manage.py validate-profile <env>`.

| Контракт | Правило | Код нарушения (CRITICAL) |
|---|---|---|
| **HS256 в prod** | Симметричный алгоритм (`HS*`) — только при гарантированном источнике JWT-секрета: `security.secret_key` (YAML) / env `SEC_SECRET_KEY` / Vault (`vault.enabled` + `addr` + `secret_path`) | `security.jwt_symmetric_algorithm_without_secret` |
| **WAF allowlist** | В prod/staging при `waf.strict=true` allowlist обязан содержать хост каждой внешней интеграции (`skb.prod_url`, `dadata.base_url`) | `waf.allow_hosts_missing_integration_hosts` |
| **WAF loopback** | Loopback-хост в allowlist допустим только при включённой локальной зависимости. ADR-0412: в prod/staging sidecar'ы доступны по service-DNS (`clamd`, `otel-collector`), поэтому loopback-зависимости в проде нет и любая loopback-запись — CRITICAL | `waf.allow_hosts_loopback_without_local_dependency` |
| **AI-fallback** | В prod `ai_providers.fallback_chain` без провайдера с loopback-`base_url` (ADR-0412: дефолтный endpoint `open_webui` — service-DNS `http://open-webui:3000`; сам провайдер вне цепочки, пока сервис не развёрнут) | `ai_providers.fallback_chain_localhost` |
| **`replica_dsn`** | `null` = «реплика не развёрнута» — **допустимо**, CRITICAL-не считается. Непустое значение — только реальный (не loopback) хост реплики | `database.replica_dsn_invalid` |
| **Sidecar-DNS** | ADR-0412: в prod/staging хост включённого sidecar'а (`waf.clamav_host`, `app.opentelemetry_endpoint`) — не loopback | `waf.clamav_host_loopback_in_prod`, `app.opentelemetry_endpoint_loopback_in_prod` |

**Про JWT-секрет.** Env-имя канона — `SEC_SECRET_KEY` (env-префикс `SEC_`
модели `SecureSettings`), а не `JWT_SECRET_KEY`. В prod источник по
умолчанию — Vault (`vault.enabled` + `addr` + `secret_path`); если Vault
недоступен или не задан `VAULT_TOKEN`, секрет не приедет, и обязательное
поле `SecureSettings.secret_key` роняет старт процесса (`ValidationError`) —
fail-closed, а не старт без ключа подписи. Сам алгоритм остаётся HS256:
переход на RS256 — owner-задача (нужна RSA-keypair + JWKS/IdP, критерии —
в `docs/roadmap/OWNER_TASKS.md` § 3.1 и ADR-0407).

**Про `replica_dsn`.** Значение `null` — штатное состояние «реплики нет»:
read-роутинг выключен, весь трафик идёт на primary
(`SmartSessionManager`). Непустое значение — DSN реплики (например
`postgresql+asyncpg://user:pwd@pg-replica:5432/main_db`), и оно является
секретом: поле типизировано `SecretStr`, пароль в userinfo маскируется на
`***` в `model_dump()` / `model_dump_json()` (ADR-0378 / ADR-0381), рабочее
значение доступно только через `get_secret_value()`. YAML-профили не
поддерживают `${VAR:-default}` (ADR-0377) — значение задаётся литералом или
через env `DB_REPLICA_DSN`.

Гейт: `tests/unit/core/config/test_prod_values_contracts.py` — контракты
проверяются по merged-конфигу и по результату валидатора (не по наличию
строк в YAML); `manage.py validate-profile prod|staging` → 0 CRITICAL.

### JWT: алгоритм, ключи и режим (ADR-0411)

`security.algorithm` определяет **режим** подписи и проверки JWT. Режимы
взаимоисключающие — смешивать нельзя (иначе публичный ключ можно
использовать как HMAC-секрет, algorithm confusion).

| Режим | Алгоритмы | Ключ подписи (выпуск) | Ключ проверки | Настройки |
|---|---|---|---|---|
| **Симметричный** | `HS256`/`HS384`/`HS512` | `security.secret_key` | то же | `SEC_ALGORITHM`, `SEC_SECRET_KEY` |
| **Асимметричный** | `RS256`/`ES256` | `security.jwt_private_key_path` (PKCS#8 PEM) | `security.jwt_public_key_path` (SPKI PEM) **или** JWKS-endpoint | `SEC_ALGORITHM`, `SEC_JWT_PRIVATE_KEY_PATH`, `SEC_JWT_PUBLIC_KEY_PATH`, `SEC_JWKS_URL`, `SEC_JWT_KID` |

Правила рантайма (`core/di/providers/auth.py` → `core/auth/jwt_backend_class.py`):

* `HS*` — принимаются **только** HS-токены; JWKS и публичный ключ не
  подключаются, даже если `security.jwks_url` задан (раньше он молча
  добавлял `RS256` к allowlist — это и был путь к algorithm confusion);
* `RS*`/`ES*` — принимаются **только** асимметричные токены; shared secret
  не используется; HS-токен в RS-режиме отвергается с явной ошибкой
  («алгоритм не разрешён»), а не downgrade'ом;
* асимметричный режим без источника ключа (`jwks_url` **или**
  `jwt_public_key_path`) → backend не собирается (fail-closed);
* тип ключа сверяется с алгоритмом: RSA-ключ под `ES256` (и наоборот)
  отвергается до проверки подписи.

**Что должен задать владелец в prod (переход с HS256).** Два рабочих
варианта:

* **A. Внешний IdP (рекомендуется).** `security.algorithm=RS256`,
  `security.jwks_url=https://idp/.well-known/jwks.json` — сервис проверяет
  токены IdP по JWKS (кеш `security.jwks_cache_ttl`, таймаут
  `security.jwks_fetch_timeout`, stale-fallback при недоступности IdP).
  Собственные токены `POST /auth/login` подписываются приватным ключом
  (`security.jwt_private_key_path`) — он обязателен, иначе выпуск падает.
* **B. Собственный JWKS.** `security.algorithm=RS256`,
  `security.jwt_private_key_path` + `security.jwt_public_key_path`,
  `security.jwt_kid=<kid>`; JWKS публикуется наружу (файл `jwks.json` из
  утилиты ниже) — внешние потребители проверяют токены по нему.

**Что означает `security.algorithm` при смене.** Алгоритм — это **режим**, а
не только подпись: смена `HS256 → RS256` переводит и выпуск, и проверку.
Токены, выпущенные в старом режиме, в новом не проверяются (алгоритм не
в allowlist) — это осознанный отказ, а не поломка. Планировать переход
вместе с окном пересечения: держать старый режим, пока не истекут ранее
выданные токены (TTL = `security.token_lifetime`).

**Генерация ключевой пары** (без сети, идемпотентно по пути):

```bash
python -m src.backend.core.security.jwt_keys generate --out /etc/gd/keys
```

Файлы: `jwt_private.pem` (PKCS#8, права `0600`), `jwt_public.pem` (SPKI,
`0644`), `jwks.json` (JWKS-документ для публикации). Повторный запуск с
тем же `--out` **не перетирает** ключ (иначе все ранее выпущенные токены
перестают проверяться) — перевыпуск только с `--force`. `kid` —
детерминированный отпечаток публичного ключа (`sha256` от DER SPKI,
16 hex-символов), его можно задать явно через `--kid` или
`security.jwt_kid`.

**Ротация ключей и отзыв старого `kid`.**

1. Выпустить новую пару: `generate --out /etc/gd/keys/<new>` (старый каталог
   не трогаем).
2. Развернуть новую пару + обновить `security.jwt_private_key_path` /
   `security.jwt_public_key_path` (или `security.jwks_url`) — **новый
   `kid`** подставляется в заголовок выпускаемых токенов.
3. Опубликовать JWKS с **обоими** ключами (старый + новый) на время
   пересечения: иначе токены, выпущенные до ротации, перестанут
   проверяться.
4. Дождаться истечения TTL старых токенов (`security.token_lifetime`) плюс
   максимальный допуск часовых поясов.
5. Удалить старый ключ из JWKS (отзыв `kid`) — после этого токен со старым
   `kid` отвергается: «Ключ `<kid>` не найден в JWKS».

Гейт: `tests/unit/core/auth/test_jwt_asymmetric_mode.py`,
`tests/unit/core/auth/test_jwt_provider_modes.py`,
`tests/unit/core/security/test_jwt_keys.py`,
`tests/unit/entrypoints/api/v1/test_auth_login_rs256.py`.

### Sidecar-DNS и endpoint-контракты (ADR-0412)

В k8s `127.0.0.1` — это **сам pod**, а не соседний контейнер: sidecar
(ClamAV, OTel-collector), вынесенный в отдельный Deployment, по loopback
недоступен. Конфигурация с loopback-хостом при этом не падает — она молча
указывает на несуществующий сервис (AV-сканирование пропускается при
`fail_open=true`, телеметрия не уходит). Поэтому в prod/staging sidecar'ы и
внутренние endpoint'ы адресуются **по service-DNS** — именам их k8s-Service
(`deploy/k8s/service.yaml`).

| Endpoint | YAML-ключ | env-переопределение | service-DNS (ADR-0412) |
|---|---|---|---|
| ClamAV | `waf.clamav_host` | `WAF_CLAMAV_HOST` | `clamd` (порт 3310) |
| OpenTelemetry | `app.opentelemetry_endpoint` | `APP_OPENTELEMETRY_ENDPOINT` | `otel-collector` (4317/4318) |
| OpenWebUI | `open_webui.base_url` | `OPEN_WEBUI_BASE_URL` | `open-webui` (порт 3000) |

Значения по умолчанию заданы в `config_profiles/base.yml` и явно
продублированы в `prod.yml`/`staging.yml`; те же значения — в
`deploy/k8s/configmap.yaml`.

**Контракт валидатора.** В prod/staging (и только при включённой
зависимости) хост sidecar'а не должен быть loopback — иначе CRITICAL:

| Код нарушения (CRITICAL) | Когда |
|---|---|
| `waf.clamav_host_loopback_in_prod` | `waf.clamav_enabled=true` и `waf.clamav_host` — loopback-хост |
| `app.opentelemetry_endpoint_loopback_in_prod` | `app.opentelemetry_endpoint` задан и указывает на loopback |

Выключенный clamd (`waf.clamav_enabled=false`) и пустой OTel-эндпоинт
(телеметрия выключена) проверку не проходят: это не endpoint'ы.

**Локальный dev без sidecar'ов.** `config_profiles/base.yml` — общий дефолт
для всех профилей, поэтому локальный запуск без Kubernetes требует явного
переопределения: `waf.clamav_enabled: false` (или `WAF_CLAMAV_HOST=127.0.0.1`)
и `app.opentelemetry_endpoint: ""`.

**OpenWebUI: процедура включения.** Провайдер намеренно **не** входит в
`ai_providers.fallback_chain` prod/staging-профиля, пока сервис не
развёрнут: откат на несуществующий endpoint выглядит как «LLM отвечает»
(ADR-0407, CRITICAL `ai_providers.fallback_chain_localhost`). Чтобы
включить:

1. Развернуть OpenWebUI (Deployment) + Service `open-webui`
   (`deploy/k8s/service.yaml` — Service уже объявлен, нужен сам Deployment).
2. Проверить, что endpoint отвечает: `curl http://open-webui:3000/api/v1/config`
   из pod'а приложения.
3. Вернуть провайдера в цепочку: в `config_profiles/prod.yml` (и `staging.yml`)
   добавить `"open_webui"` в `ai_providers.fallback_chain`.
4. `python manage.py validate-profile prod` → 0 CRITICAL; гейт
   `tests/unit/core/config/test_adr0412_sidecar_dns.py` → зелёный.

**DSN read-реплики.** Значение остаётся `null` — это инфраструктурный факт
(«реплика не развёрнута»), а не незаполненное поле; валидатор трактует
`null` как допустимое значение (ADR-0407). Шаблон DSN задокументирован
в комментариях `config_profiles/{base,prod,staging}.yml` и в
`deploy/k8s/configmap.yaml` (закомментированным — DSN содержит пароль и
хранится в Secret/Vault):

```
postgresql+asyncpg://<user>:<pass>@<replica-host>:5432/<db>
```

YAML-профили не поддерживают `${VAR:-default}` (ADR-0377): значение
задаётся литералом в overlay'е профиля или через env `DB_REPLICA_DSN`.
Непустое значение — только реальный (не loopback) хост реплики, иначе
CRITICAL `database.replica_dsn_invalid`.

Гейт: `tests/unit/core/config/test_adr0412_sidecar_dns.py` (валидатор +
ключи «модель ↔ YAML») и
`tests/unit/core/config/test_adr0412_deploy_manifests.py` (Service для
sidecar'ов и значения в ConfigMap).

### Секция `constants` (ADR-0377)

Значения секции `constants` применяются к глобальному синглтону `consts`
при создании `ConstantsSettings` — невалидное значение роняет **старт**
процесса (`ValidationError`). Поэтому `validate-profile` проверяет секцию
явно (CRITICAL при нарушении ограничения), а валидация не трогает
рантайм-состояние: значения применяются к `consts` только при реальной
загрузке настроек, не в CLI-отчёте.

### Секция `granian` (ADR-0377)

`src/backend/core/scaling/granian_tuning.py` (`yaml_group="granian"`) живёт
вне каталога `core/config` — секция `granian:` в `base.yml` (ADR-0377)
возвращает эти 10 полей в зону yaml-конфигурации. Значения равны дефолтам
модели; env-префикс — `GRANIAN_`.

## Константы как конфигурация (ADR-0375)

`src/backend/core/config/constants_settings.py` — `ConstantsSettings`
(`yaml_group="constants"`): те же значения, что у `consts`
(`INITIAL_DELAY`, `RETRY_DELAY`, `MAX_RESULT_ATTEMPTS`, `DEFAULT_CB_*`,
`DEFAULT_RETRY_*`), но в секции `constants:` файла `base.yml`.

* значения YAML применяются к **инстансу** `consts` (мутация) — потребители
  `consts.X` видят новое значение без правки вызовов;
* hot-reload: `Settings.reload()` пересоздаёт модульный синглтон →
  `model_post_init` переприменяет значения → правка YAML меняет константы
  в рантайме;
* Consul для констант **не используется** (его роль — DSL-переменные и
  cert_store), секретов в группе нет.

Предел: значения, схваченные как default поля dataclass'а на импорте
(`BreakerConfig.failure_threshold = consts.DEFAULT_CB_FAILURE_THRESHOLD`),
обновляются только после перезапуска процесса.

## Секреты (ADR-0373 / ADR-0375)

Секретные поля конфигурации типизированы как `SecretStr`: значение
маскируется в `repr()` и в логах. Читателям, которым нужна строка,
помогает `core/config/secret.py::secret_value` (терпим к `SecretStr`,
`str`, `None`). Публичные контракты не сломаны: `AuthConfig.api_key`,
`redis_url`, HTTP-заголовки и параметры SDK остаются строками.

### env-ключи с наследованием (ADR-0385)

`tools/check_env_example.py` разрешает **наследование** полей (резолвер
`tools/config_audit.py::_resolve_fields`): креды, объявленные в mixin'ах
(`ConnectionMixin`) и базах (`BaseBotChannelSettings`), видны гейту под
env-префиксом класса-наследника:

| env-ключ | Источник поля |
|---|---|
| `AI_USERNAME` / `AI_PASSWORD` / `AI_API_KEY` | `ConnectionMixin` → `AIProvidersSettings` |
| `MINIMAX_USERNAME` / `MINIMAX_PASSWORD` | `ConnectionMixin` → `MiniMaxSettings` |
| `EXPRESS_SECRET_KEY` / `EXPRESS_SIGNATURE_SECRET` | `BaseBotChannelSettings` → `ExpressSettings` |
| `TELEGRAM_SECRET_KEY` / `TELEGRAM_SIGNATURE_SECRET` | `BaseBotChannelSettings` → `TelegramBotSettings` |

Все девять ключей описаны в `.env.example` пустыми значениями (ADR-0373:
в `.env` — только секреты).

### Внешние БД: DSN и креды (ADR-0385)

* `external_databases.connections[]` — модель с `extra="forbid"`:
  опечатка в ключе подключения отвергается валидацией, а не теряется
  молча;
* computed-поля `async_connection_url` / `sync_connection_url` маскируют
  пароль в `model_dump()` (`mask_url_password`) — `GET /api/v1/admin/config`
  больше не отдаёт пароль; сами атрибуты DSN остаются рабочими для
  SQLAlchemy;
* отсутствие кредов/драйвера **не роняет** `settings.model_dump()`
  (admin-эндпоинт отдавал 500): профиль деградирует с warning'ом, а
  `ExternalDatabasesSettings.get_profile()` по-прежнему падает с понятной
  ошибкой в точке использования.

### WAF-policy по умолчанию (ADR-0385)

`OutboundHttpClient` без явно переданной policy берёт её из
`waf_settings` (`allow_hosts` / `deny_hosts` / `strict` /
`max_payload_bytes`) — раньше подставлялась пустая permissive-policy, и
вызывающие вроде `make_http_client` обходили настройку WAF. Явная policy
всегда имеет приоритет.

## D-rules (Configuration)

- **D155**: `BaseSettings` pattern (pydantic-settings + @lru_cache)
- **D156**: Hot-reload via watchfiles (debounced, locked, audited)
- **D157**: Consul opt-in (CONSUL_ENABLED), file fallback, fail-silent
- **D158**: Constants dataclass — single source for static values

## See also

- `src/backend/core/config/` — all settings classes
- `src/backend/core/config/constants.py` — Constants + re-exports
- `src/backend/core/config/constants_settings.py` — константы из YAML (ADR-0375)
- `src/backend/core/config/secret.py` — извлечение значения секрета (ADR-0375)
- `src/backend/core/config/validator/profile_merge.py` — merged-валидация профиля (ADR-0375)
- `src/backend/core/config/hot_reload.py` — hot-reload mechanism
- `src/backend/core/config/config_loader.py` — multi-source loader
- `src/backend/core/scaling/granian_tuning.py` — Granian RSGI tuning (ADR-0059)
- `src/backend/infrastructure/security/cert_store/backend_consul.py` — Consul cert backend
- `docs/adr/0375-settings-coverage-merged-validation-constants-and-secret-typing.md`
- `docs/adr/0377-profile-placeholders-waf-allowlist-and-validation.md`
- `docs/adr/0389-db-call-procedure-flag-semantics.md` — семантика флага `db_call_procedure_enabled`
- `docs/adr/0407-production-values-contracts.md` — контракты прод-значений
  (HS256, WAF allow_hosts, AI-fallback, `replica_dsn`)
