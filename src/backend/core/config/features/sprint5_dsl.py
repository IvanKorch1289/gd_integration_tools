"""Флаги функциональности: DSL-процессоры и workflow.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint5DSLFlags`` входит в :class:`FeatureFlags` через множественное наследование.

DSL+Workflow:
- ``proc_html_template``
- ``proc_jsonpath``
- ``proc_jq``
- ``proc_regex_extractor``
- ``proc_webhook_signature``
- ``proc_zip_archive``
- ``proc_pdf_template``
- ``proc_ldap_query``
- ``proc_webdav``
- ``proc_ics_calendar``
- ``proc_unit_conversion``
- ``proc_geo``
- ``proc_rate_convert``
- ``db_call_procedure_enabled``
- ``policy_chainable_enabled``
- ``web_search_enabled``
- ``workflow_step_log_enabled``
- ``workflow_dryrun_enabled``
- ``cdc_postgres_enabled``
- ``result_unwrap_processor``
- ``blueprint_cdc_enrich``
- ``blueprint_ai_pipeline``
- ``blueprint_saga_compensation``
- ``taskgroup_processors``
- ``invoke_workflow_reply_enabled``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint5DSLFlags(BaseSettings):
    """DSL-процессоры и workflow — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── К3 DSL+Workflow ───────────────────────────────────────
    proc_html_template: bool = Field(
        default=True,
        title="HtmlTemplateProcessor (Jinja2 HTML rendering)",
        description=(
            "Активирует регистрацию HtmlTemplateProcessor в ProcessorRegistry."
        ),
    )

    proc_jsonpath: bool = Field(
        default=True,
        title="JsonPathProcessor (jsonpath-ng query)",
        description=("Активирует JsonPathProcessor для извлечения поля по JsonPath."),
    )

    proc_jq: bool = Field(
        default=True,
        title="JqProcessor (jmespath query)",
        description=("Активирует JqProcessor для трансформации JSON через JMESPath."),
    )

    proc_regex_extractor: bool = Field(
        default=True,
        title="RegexExtractorProcessor (re.findall)",
        description=("Активирует RegexExtractorProcessor (regex named-groups)."),
    )

    proc_webhook_signature: bool = Field(
        default=True,
        title="WebhookSignatureProcessor (standardwebhooks HMAC verify)",
        description=(
            "Активирует WebhookSignatureProcessor — HMAC-SHA256 / JWS verify "
            "входящих webhooks (Stripe-style standardwebhooks)."
        ),
    )

    proc_zip_archive: bool = Field(
        default=True,
        title="ZipArchiveProcessor (stdlib zipfile pack/unpack)",
        description=("Активирует ZipArchiveProcessor — pack/unpack ZIP-архивов."),
    )

    proc_pdf_template: bool = Field(
        default=True,
        title="PdfTemplateProcessor (reportlab PDF rendering)",
        description=("Активирует PdfTemplateProcessor — генерация PDF из шаблона."),
    )

    proc_ldap_query: bool = Field(
        default=True,
        title="LdapQueryProcessor (ldap3 search)",
        description=("Активирует LdapQueryProcessor — async LDAP search через ldap3."),
    )

    proc_webdav: bool = Field(
        default=True,
        title="WebDavProcessor (webdav4 upload/download)",
        description=("Активирует WebDavProcessor — file операции через WebDAV."),
    )

    proc_ics_calendar: bool = Field(
        default=True,
        title="IcsCalendarProcessor (ics.py calendar parse/render)",
        description=("Активирует IcsCalendarProcessor — iCalendar parsing/rendering."),
    )

    proc_unit_conversion: bool = Field(
        default=True,
        title="UnitConversionProcessor (pint quantity convert)",
        description=(
            "Активирует UnitConversionProcessor — pint-based unit conversion."
        ),
    )

    proc_geo: bool = Field(
        default=True,
        title="GeoProcessor (geopy distance/geocoding)",
        description=(
            "Активирует GeoProcessor — distance calc + geocoding (sync via thread)."
        ),
    )

    proc_rate_convert: bool = Field(
        default=True,
        title="RateConvertProcessor (currency rates через WAF httpx)",
        description=(
            "Активирует RateConvertProcessor — currency rates через "
            "OutboundHttpClient (WAF). default-OFF до интеграции с rate-provider."
        ),
    )

    db_call_procedure_enabled: bool = Field(
        default=False,
        title="DSL .db_call_procedure(name, params, schema)",
        description=(
            "Активирует RouteBuilder .db_call_procedure() builder method + "
            "DbCallProcedureProcessor (asyncpg execute SP). "
            "default-OFF (ADR-0380): вызов stored procedure — исполняемый "
            "код в БД, включается только явным решением. "
            "Включение (ADR-0389): features.db_call_procedure_enabled: true в "
            "overlay'е профиля либо env FEATURE_DB_CALL_PROCEDURE_ENABLED=true. "
            "Требования: в секции external_databases профиля объявлено "
            "подключение с профилем и схемой (schema:) — из неё берётся "
            "схема вызова по умолчанию; процедура должна существовать в этой "
            "схеме. Пока флаг выключен, шаг пропускается (skipped), причина — "
            "в exchange.properties['db_call_procedure_skip_reason']. "
            "manage.py validate-profile даёт WARNING "
            "(feature_flag.db_call_procedure_disabled), если в профиле есть "
            "внешняя БД, а флаг выключен."
        ),
    )

    policy_chainable_enabled: bool = Field(
        default=True,
        title=".policy.cache().policy.circuit_breaker() chainable",
        description=(
            "Активирует chainable .policy.* API в RouteBuilder — composable "
            "policies через ResilienceCoordinator."
        ),
    )

    web_search_enabled: bool = Field(
        default=True,
        title=".web_search(engine, query, max_results) builder",
        description=(
            "Активирует RouteBuilder .web_search() поверх Tavily/Perplexity/SearXNG."
        ),
    )

    workflow_step_log_enabled: bool = Field(
        default=True,
        title="StepAuditMiddleware → ClickHouse workflow_step_log",
        description=(
            "Активирует StepAuditMiddleware — запись step-execution в ClickHouse "
            "workflow_step_log + OTel custom span attributes."
        ),
    )

    workflow_dryrun_enabled: bool = Field(
        default=True,
        title="manage.py workflow dryrun (record/replay)",
        description=("Активирует manage.py workflow dryrun subcommand + JSON-отчёт."),
    )

    cdc_postgres_enabled: bool = Field(
        default=True,
        title="CDC Postgres logical replication (psycopg3+pgoutput)",
        description=(
            "Активирует CdcPostgresLogicalSource + RouteBuilder .from_cdc(). "
            "default=ON (P4-D reconciliation). Требует pre-provisioned "
            "replication slot + publication в postgres (иначе runtime error "
            "от CDCSource). mode='full' = marker-only (см. P4-D doc fix)."
        ),
    )

    result_unwrap_processor: bool = Field(
        default=True,
        title="ResultUnwrapProcessor (result>=0.17 monad)",
        description=("Активирует ResultUnwrapProcessor — Ok/Err handling в pipeline."),
    )

    blueprint_cdc_enrich: bool = Field(
        default=True,
        title="Blueprint macro cdc_enrich (auto-add CDC headers to JSON)",
        description=(
            "При True blueprint macro `cdc_enrich` автоматически добавляет CDC headers "
            "(_cdc_op, _cdc_ts, _cdc_source) в JSON payload при route publish. "
            "Используется в banking/credit/loan routes для audit traceability. "
            "default-OFF до 100% CDC header coverage в credit_check_demo route."
        ),
    )

    blueprint_ai_pipeline: bool = Field(
        default=True,
        title="Blueprint macro ai_pipeline (LLM call → RAG → structured output)",
        description=(
            "При True blueprint macro `ai_pipeline` предоставляет high-level DSL "
            "для: LLM call (с tool-binding) → RAG retrieval (с metadata filters) → "
            "structured output (Pydantic schema). Используется в credit_check_demo "
            "и fraud_detection_demo. default-OFF до 5+ reference routes + RAGAS "
            "eval shows +5% faithfulness на 200 gold-set."
        ),
    )

    blueprint_saga_compensation: bool = Field(
        default=True,
        title="Blueprint saga_with_compensation",
        description=(
            "Активирует blueprint saga_with_compensation (steps + compensate stages)."
        ),
    )

    taskgroup_processors: bool = Field(
        default=True,
        title="asyncio.TaskGroup migration в parallel/streaming/batch",
        description=(
            "Активирует TaskGroup-based реализацию в processors. "
            "default-OFF до перформанс-baseline diff."
        ),
    )

    invoke_workflow_reply_enabled: bool = Field(
        default=True,
        title=".invoke_workflow reply-channels (correlation_id routing)",
        description=(
            "Активирует reply-channel routing через correlation_id для "
            "async-api/signal modes invoke_workflow."
        ),
    )

    # Routes/* feature flags declared.
    # DSL-3 audit: these are referenced in YAML routes (route.toml + *.dsl.yaml)
    # but missing from config — env-override не действует, fallback на YAML default.
    demo_routes_enabled: bool = Field(
        default=True,
        title="DSL-3 fix: routes/echo_demo + routes/composition_demo enabled",
        description="Включает demo-маршруты routes/echo_demo и routes/composition_demo.",
    )
    external_health_proxy_enabled: bool = Field(
        default=False,
        title="DSL-3 fix: routes/health_proxy_demo gate",
        description="Включает маршрут routes/health_proxy_demo.",
    )
    osint_agent_enabled: bool = Field(
        default=False,
        title="DSL-3 fix: routes/osint_agent gate",
        description="Включает маршрут routes/osint_agent.",
    )
    hello_route_enabled: bool = Field(
        default=False,
        title="DSL-3 fix: routes/hello_route gate",
        description="Включает маршрут routes/hello_route.",
    )
    test_route_w1_enabled: bool = Field(
        default=False,
        title="DSL-3 fix: routes/test_route_w1 gate",
        description="Включает маршрут routes/test_route_w1.",
    )


__all__ = ("Sprint5DSLFlags",)
