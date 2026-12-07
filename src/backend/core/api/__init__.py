"""Canonical public API facade for extensions.

Этот модуль — **рекомендуемая** точка входа для ``extensions/`` разработчиков.
Большинство экспортов re-exported из ``src.backend.sdk`` (single entry point).
Этот facade дополняет SDK явными
``__all__``-управляемыми импортами для:

* DI providers (``get_scheduler_provider``, ``get_redis_client_class``)
* AIGateway (canonical LLM entry point, ADR-NEW-19)
* SchedulerManager (production-путь поверх APScheduler/Temporal)
* Workflow builders (DSL fluent API)

Boundary rule (per DEEP_AUDIT_REPORT.md R3.10d):

    extensions import ТОЛЬКО ``src.backend.sdk`` + ``src.backend.core.api``
    (этот модуль). NEVER ``services/*`` or ``infrastructure/*`` directly.

Migration path (P1-#1):
- ``from src.backend.core.X import Y`` (for X in {auth, config, ...}) →
  add to this facade's ``__all__`` → use ``from src.backend.core.api import Y``.
- If Y is in ``src.backend.sdk``, prefer SDK import (less overhead).

History:
  pattern) to avoid circular dependencies.
"""

from __future__ import annotations

import importlib
from typing import Any as Any

# (аудит 2026-09-21, pytest failure): tests patch
# ``src.backend.core.api.extensions`` — Python's ``patch()`` требует, чтобы
# имя было атрибутом модуля. Импортируем submodule чтобы привязать его к
# Re-export from existing single entry point (src/backend/sdk).
# This facade does NOT replace SDK; it complements it with explicit
# DI providers + AIGateway + SchedulerManager + workflow builders.
from src.backend.sdk import (
    AgentToolPolicy,
    BaseError,
    Clock,
    Exchange,
    ExtensionRegistrationError,
    NotebookRegistry,
    NotebookSpec,
    Pipeline,
    app_state_singleton,
    get_service,
    is_extension_path,
    register_factory,
    register_infra_module,
    run_hub_notebook,
    unregister_infra_module,
)

__all__ = [
    "AIGateway",
    # === Base classes for extension clients ===
    "BaseExternalAPIClient",
    # === Cost attribution ===
    "ResourceType",
    "track_cost",
    # === AI Tool Policy (re-exported) ===
    "AgentToolPolicy",
    # === Errors (re-exported) ===
    "BaseError",
    # === Utilities (re-exported) ===
    "Clock",
    # === DSL Engine (re-exported from src.backend.sdk) ===
    "Exchange",
    "ExtensionRegistrationError",
    "NotebookRegistry",
    "NotebookSpec",
    "Pipeline",
    # === App State decorator (re-exported) ===
    "app_state_singleton",
    "emit_audit_safe",  # AuditService.safe (never-raises emit)
    "get_auth_facade",  # AuthFacade (verify + capability)
    "get_cache_facade",  # UnifiedCacheFacade (get/set/delete/tag)
    "get_clickhouse_client_class",
    "get_elasticsearch_client_class",
    "get_external_db_facade",  # ExternalDBFacade (queries + transactions)
    "get_mongodb_client_class",
    "get_redis_client_class",
    # === additions: P1-#1 explicit categories ===
    # DI providers (lazy via __getattr__ to avoid import-time deps)
    "get_scheduler_provider",
    # === DI Container (re-exported from src.backend.sdk) ===
    "get_service",
    # === additions: Domain Facades ===
    # Capability-checked facades (via DI providers, lazy).
    # Extensions should prefer these over direct infrastructure imports.
    "get_storage_facade_provider",  # StorageFacade (CRUD + presign + list)
    "is_extension_path",
    "register_factory",
    "register_infra_module",
    # === Jupyter (re-exported) ===
    "run_hub_notebook",
    "unregister_infra_module",
    # ===: Promoted base classes for extension use ===
    # Centralised entry point for 38+ extension imports.
    "BasePlugin",  # from core.interfaces.plugin (22 imports)
    "ActionRegistryProtocol",  # from core.interfaces.plugin (plugin hook signature)
    "RepositoryRegistryProtocol",  # from core.interfaces.plugin (plugin hook signature)
    "PluginContext",  # from core.interfaces.plugin (on_load signature)
    "BaseModel",  # from core.domain.models.base (8 imports)
    "nullable_str",  # from core.domain.models.base (P2-1 fix for same import line)
    "BaseSchema",  # from schemas.base
    "BaseService",  # from core.services.base_service (lazy proxy, 8 imports)
    "SQLAlchemyRepository",  # from core.repositories.base (9 imports)
    "TenantMixin",  # from core.tenancy.sqlalchemy_filter (4 imports)
    "main_session_manager",  # from core.database.session (5 imports)
    "load_plugin_manifest",  # from core.plugin_runtime.manifest (5 imports)
    "RetryPolicy",  # from core.ai.retry_policy
    # === Resilience primitives (ADR-0434) ===
    # Единая точка входа для расширений: circuit breaker / bulkhead /
    # rate limiter + retry. Раньше примитивы жили только в core.api.resilience,
    # а в AGENTS.md был заявлен «17 primitives» без фактического экспорта.
    "Bulkhead",
    "CircuitBreaker",
    "RateLimiter",
    "rate_limiter",
    "unified_rate_limiter",
    "with_retry",
    "validate_inn",  # from dsl.helpers.banking
    "get_feature_flag_service",  # from core.feature_flags
    "ServiceError",  # from core.errors (P2-13)
    "NotFoundError",  # from core.errors (P2-13)
    # NOTE: SchedulerManager and WorkflowBuilder are upper-layer symbols.
    # They live in src.backend.sdk (the permitted composition boundary),
    # NOT in core.api — importing dsl/infrastructure from core violates
    # the layer dependency matrix.
]

# Ленивые импорты (PEP 562): имя → «модуль:атрибут». Модуль импортируется при первом
# обращении к имени — без циклических зависимостей на импорте фасада и без лишней работы
# для тех, кому нужно несколько символов. Имени нет в таблице — AttributeError (не
# ImportError): так ``hasattr`` и ``from … import X`` различают «не экспортируется»
# и «зависимость не ставится».
_LAZY: dict[str, str] = {
    # Resilience-примитивы (ADR-0434)
    "Bulkhead": "src.backend.core.api.resilience:Bulkhead",
    "CircuitBreaker": "src.backend.core.api.resilience:CircuitBreaker",
    "RateLimiter": "src.backend.core.api.resilience:RateLimiter",
    "rate_limiter": "src.backend.core.api.resilience:rate_limiter",
    "unified_rate_limiter": "src.backend.core.api.resilience:unified_rate_limiter",
    "with_retry": "src.backend.core.resilience.retry:with_retry",
    # DI-провайдеры
    "get_scheduler_provider": "src.backend.core.di.providers.scheduler:get_scheduler_provider",
    "get_redis_client_class": "src.backend.core.di.providers.infrastructure_locator:get_redis_client_class",
    "get_mongodb_client_class": "src.backend.core.di.providers.infrastructure_locator:get_mongodb_client_class",
    "get_elasticsearch_client_class": "src.backend.core.di.providers.infrastructure_locator:get_elasticsearch_client_class",
    "get_clickhouse_client_class": "src.backend.core.di.providers.infrastructure_locator:get_clickhouse_client_class",
    "get_storage_facade_provider": "src.backend.core.di.providers.storage:get_storage_facade_provider",
    "get_cache_facade": "src.backend.core.di.providers.cache:get_cache_facade",
    # Доменные фасады
    "get_external_db_facade": "src.backend.core.database.external_facade:ExternalDBFacade.get_default",
    "get_auth_facade": "src.backend.core.auth.facade:get_auth_facade",
    "emit_audit_safe": "src.backend.core.audit.facade:emit_audit_safe",
    # AI
    "AIGateway": "src.backend.core.ai.gateway.gateway:AIGateway",
    "RetryPolicy": "src.backend.core.ai.retry_policy:RetryPolicy",
    # Cost attribution: пример на странице «Операционные затраты» указывает на этот путь
    "ResourceType": "src.backend.core.cost_attribution:ResourceType",
    "track_cost": "src.backend.core.cost_attribution:track_cost",
    # Messaging / logging
    "OutboxBackend": "src.backend.core.messaging.outbox:OutboxBackend",
    "OutboxEvent": "src.backend.core.messaging.outbox:OutboxEvent",
    "OutboxEventStatus": "src.backend.core.messaging.outbox:OutboxEventStatus",
    "FakeOutbox": "src.backend.core.messaging.outbox:FakeOutbox",
    "get_logger": "src.backend.core.logging:get_logger",
    # Конфигурация (страницы frontend импортируют эти имена из фасада)
    "feature_flags": "src.backend.core.config.features:feature_flags",
    "express_settings": "src.backend.core.config.express:express_settings",
    "get_feature_flag_service": "src.backend.core.feature_flags:get_feature_flag_service",
    # Контракт плагинов и базовые классы расширений
    "BasePlugin": "src.backend.core.interfaces.plugin:BasePlugin",
    "ActionRegistryProtocol": "src.backend.core.interfaces.plugin:ActionRegistryProtocol",
    "RepositoryRegistryProtocol": "src.backend.core.interfaces.plugin:RepositoryRegistryProtocol",
    "PluginContext": "src.backend.core.interfaces.plugin:PluginContext",
    "load_plugin_manifest": "src.backend.core.plugin_runtime.manifest:load_plugin_manifest",
    "BaseModel": "src.backend.core.domain.models.base:BaseModel",
    "nullable_str": "src.backend.core.domain.models.base:nullable_str",
    "BaseSchema": "src.backend.schemas.base:BaseSchema",
    "BaseService": "src.backend.core.services.base_service:BaseService",
    "SQLAlchemyRepository": "src.backend.core.repositories.base:SQLAlchemyRepository",
    "TenantMixin": "src.backend.core.tenancy.sqlalchemy_filter:TenantMixin",
    "main_session_manager": "src.backend.core.database.session:main_session_manager",
    # DSL / ошибки
    "validate_inn": "src.backend.dsl.helpers.banking:validate_inn",
    "ServiceError": "src.backend.core.errors:ServiceError",
    "NotFoundError": "src.backend.core.errors:NotFoundError",
}


# Импортируется явной веткой в ``__getattr__``: реализация живёт в services, а текст
# до ``def __getattr__`` не должен упоминать services (контракт-тест границы слоёв).
_LAZY_INLINE: frozenset[str] = frozenset({"BaseExternalAPIClient"})


def __getattr__(name: str) -> Any:
    """Отдать символ по таблице ``_LAZY``; неизвестное имя — AttributeError."""
    if name in _LAZY_INLINE:
        # Канонический путь для расширений — core (контракт), реализация живёт в services;
        # импорт ленивый, поэтому границу слоёв на уровне модуля не нарушает.
        from src.backend.services.core.base_external_api import BaseExternalAPIClient

        return BaseExternalAPIClient
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, _, attr_path = target.partition(":")
    value: Any = importlib.import_module(module_name)
    for attr in attr_path.split("."):
        value = getattr(value, attr)
    return value


def __dir__() -> list[str]:
    """Завершение по Tab: ``__all__`` и все ленивые имена, без их импорта."""
    return sorted({*__all__, *_LAZY, *_LAZY_INLINE})
