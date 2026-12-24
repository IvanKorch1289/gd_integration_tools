"""Services startup phases.

Phases:

- :func:`phase_service_registration` — register_all_services

- :func:`phase_ai_gateway_singleton` — AIGateway composition

- :func:`phase_dsl_commands` — DSL commands/routes

- :func:`phase_watchers` — DSL YAML watcher

- :func:`phase_plugin_loader` — PluginLoader (in-tree + entry_points)

- :func:`phase_v11_loaders` — V11 plugin/route loaders + hot reload

- :func:`phase_outbox_dispatcher` — Outbox dispatcher + stuck monitor

- :func:`phase_workflow_runtime` — Workflow runtime startup

- :func:`phase_schema_registry` — ServiceSchemaRegistry populate

- :func:`phase_feature_flag_broadcaster` — Multi-replica feature flag broadcast

- :func:`phase_audit_hmac_verify` — periodic audit HMAC-chain verify (tamper detection)

"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger

if TYPE_CHECKING:
    from fastapi import FastAPI


_logger = get_logger("application.startup.services")


def _built_by_composition_root(app: FastAPI) -> bool:
    """Собрано ли приложение реальным composition root'ом.

    ``composition.di.register_app_state()`` выставляет маркер
    ``app.state._composition_root_ready``. Если его нет — приложение создано
    в обход composition root (минимальный ``FastAPI()`` в юнит-тестах,
    скрипты, инструменты). На такое приложение не распространяются
    инварианты composition root: иначе юнит-тесты, намеренно изолирующие
    внешние зависимости, падали бы на проверке, которая к их сценарию
    отношения не имеет.

    Args:
        app: Приложение FastAPI.

    Returns:
        ``True``, если composition root отработал; иначе ``False``.
    """
    return bool(getattr(app.state, "_composition_root_ready", False))


async def phase_service_registration(app: FastAPI) -> None:  # noqa: ARG001
    """register_all_services — registers all composition-root services."""

    from src.backend.plugins.composition.service_setup import register_all_services

    register_all_services()


async def phase_ai_safety_cleanup(app: FastAPI) -> None:
    """Запускает AI Safety cleanup-loop (R-V15-11: TTL + quota).

    (HIGH-10): ``stop_ai_safety`` был подключён в
    ``shutdown.py``, но ``start_ai_safety`` **не вызывался нигде** в
    production-коде — только из ``mutants/tests/``. В результате
    ``AIWorkspaceManager.cleanup_expired`` не запускался, и 7-дневный TTL
    для ``${AI_WORKSPACE}/<tenant>/<session>/`` не соблюдался: workspace'ы
    росли бесконечно.

    Fail-open по той же причине, что и у соседних optional-фаз: если AI не
    развёрнут, отсутствие cleanup не должно ронять старт приложения.

    Args:
        app: Приложение FastAPI.

    Returns:
        None.

    """
    try:
        from src.backend.plugins.composition.ai_safety_setup import start_ai_safety

        await start_ai_safety(app)
    except Exception as exc:
        _logger.warning(
            "AI safety cleanup-loop не запущен (R-V15-11 TTL не применяется): %s", exc
        )


async def phase_ai_gateway_singleton(app: FastAPI) -> None:
    """Проверяет наличие composition-singleton AIGateway.

    Раньше фаза импортировала ``register_ai_gateway_singleton`` из
    ``composition.workflow_setup`` — такой функции там нет (модуль
    экспортирует только ``_register_workflow_declarations_from_filesystem``,
    ``register_workflow_declarations`` и ``start_workflow_runtime``).
    Импорт падал, а ``except Exception`` превращал это в warning на каждом
    старте: фаза была no-op и ничего не проверяла.

    Теперь фаза **сообщает фактическое состояние** вместо фантомного
    импорта: singleton создаётся в ``composition.di.register_app_state()``,
    который вызывается из ``create_app()`` до lifespan-фаз.

    Фаза намеренно **не fail-closed**. Проверено: ``app.state.ai_gateway``
    не читается ни одним production-модулем (только упоминания в docstring'ах
    ``services/ai/gateway_adapter.py``). Значит его отсутствие — не
    рабочая ошибка, а состояние приложения, которое собиралось мимо
    composition root (например, минимальный ``FastAPI()`` в тестах).
    Поднимать по этому поводу ``RuntimeError`` означало бы запретить
    конструирование приложения без AI-gateway — это выход за рамки задачи
    и ломает валидные сценарии. Поэтому здесь честный WARNING.

    Fail-closed оставлен в :func:`phase_dsl_commands`: action-handler'ы
    реально читает ``_action_bridge`` при каждом запросе, поэтому их
    отсутствие — реальная поломка, а не декоративное состояние.

    Args:
        app: Приложение FastAPI с заполненным ``app.state``.

    Returns:
        None.

    """
    if not _built_by_composition_root(app):
        _logger.debug(
            "AIGateway composition singleton: приложение собрано в обход "
            "composition root — проверка пропущена."
        )
        return
    gateway = getattr(app.state, "ai_gateway", None)
    if gateway is None:
        _logger.warning(
            "AIGateway composition singleton отсутствует: register_app_state() "
            "не создал app.state.ai_gateway. Приложение продолжит работу "
            "(singleton нигде не читается), но composition root, вероятно, "
            "не был вызван."
        )
        return
    _logger.info("AIGateway composition singleton verified: %s", type(gateway).__name__)


async def phase_dsl_commands(app: FastAPI) -> None:  # noqa: ARG001
    """Проверяет регистрацию DSL action-handler'ов.

    Раньше фаза импортировала ``register_dsl_commands`` из
    ``composition.bootstrap`` — такого модуля в проекте нет, поэтому фаза
    всегда падала в ``except Exception`` и была no-op.

    Фактическая регистрация выполняется в ``app_factory`` через
    ``register_action_handlers()``, до lifespan-фаз. Фаза проверяет
    постусловие и падает fail-closed, если реестр пуст.

    Args:
        app: Приложение FastAPI.

    Returns:
        None.

    Raises:
        RuntimeError: Если в action-reестре нет ни одного handler'а.

    """
    if not _built_by_composition_root(app):
        _logger.debug(
            "DSL action-handler'ы: приложение собрано в обход composition "
            "root — проверка пропущена."
        )
        return
    from src.backend.dsl.commands.action_registry import action_handler_registry

    # ``_handlers`` — плоский dict[str, ActionHandlerSpec], поэтому считаем
    # записи, а не вложенные dict'ы.
    handlers = getattr(action_handler_registry, "_handlers", None)
    if not isinstance(handlers, dict):
        handlers = getattr(action_handler_registry, "handlers", None)
    count = len(handlers) if isinstance(handlers, dict) else 0
    if count == 0:
        msg = (
            "DSL action-handler'ы не зарегистрированы: action_handler_registry пуст. "
            "register_action_handlers() в app_factory не отработал."
        )
        _logger.error(msg)
        raise RuntimeError(msg)
    _logger.info("DSL commands verified: %d action-handler(s)", count)


async def phase_watchers(app: FastAPI) -> None:
    """DSL YAML watcher — hot-reload route definitions."""

    from src.backend.plugins.composition.lifecycle.watchers import (
        start_dsl_yaml_watcher,
    )

    await start_dsl_yaml_watcher(app)
    # Логируем успешный старт watcher'а для operational
    # observability (без этого нет visibility в "watcher up" events).
    _logger.info(
        "startup.phase.watchers.completed",
        extra={"phase": "watchers", "event": "startup.phase.watchers.completed"},
    )


async def phase_plugin_loader(app: FastAPI) -> None:
    """PluginLoader (configured extensions + entry_points)."""

    try:
        from src.backend.services.plugins import get_plugin_loader

        loader = get_plugin_loader()

        await loader.discover_and_load()

        app.state.plugin_loader = loader
        # Успешный load плагинов — критический checkpoint.
        # Раньше logging был только при исключении, успех был silent.
        _logger.info(
            "startup.phase.plugin_loader.completed",
            extra={
                "phase": "plugin_loader",
                "loader_type": type(loader).__name__,
                "event": "startup.phase.plugin_loader.completed",
            },
        )

    except Exception as exc:
        _logger.warning("Plugin loader bootstrap skipped: %s", exc)


async def phase_v11_loaders(app: FastAPI) -> None:
    """V11 loaders + hot reload."""

    from src.backend.plugins.composition.lifecycle.plugin_loader import (
        bootstrap_v11_plugin_loader,
        bootstrap_v11_route_loader,
        start_v11_hot_reload,
    )

    await bootstrap_v11_plugin_loader(app)

    await bootstrap_v11_route_loader(app)

    await start_v11_hot_reload(app)


async def phase_outbox_dispatcher(app: FastAPI) -> None:
    """Outbox dispatcher + stuck monitor (feature-flag-gated)."""

    from src.backend.plugins.composition.lifecycle.startup import (
        _register_outbox_dispatcher,
    )

    await _register_outbox_dispatcher(app)

    try:
        from src.backend.core.config.features import feature_flags
        from src.backend.infrastructure.messaging.outbox.stuck_monitor import (
            start_outbox_stuck_monitor,
        )

        if getattr(feature_flags, "stuck_monitor_enabled", False):
            threshold = int(
                getattr(feature_flags, "stuck_monitor_threshold_seconds", 300)
            )

            sample_interval = int(
                getattr(feature_flags, "stuck_monitor_sample_interval_seconds", 60)
            )

            await start_outbox_stuck_monitor(
                threshold_seconds=threshold, sample_interval_seconds=sample_interval
            )

            _logger.info(
                "OutboxStuckMonitor started (threshold=%ds, sample=%ds)",
                threshold,
                sample_interval,
            )

    except Exception as exc:
        _logger.warning("OutboxStuckMonitor registration skipped: %s", exc)


async def phase_workflow_runtime(app: FastAPI) -> None:
    """Workflow runtime startup."""

    try:
        from src.backend.plugins.composition.workflow_setup import (
            start_workflow_runtime,
        )

        await start_workflow_runtime(app)

    except Exception as wf_exc:
        _logger.warning("Workflow runtime startup skipped: %s", wf_exc)


async def phase_schema_registry(app: FastAPI) -> None:  # noqa: ARG001
    """ServiceSchemaRegistry populate (DSL Foundation, Step 6)."""

    try:
        from src.backend.services.schema_registry import (
            get_schema_registry,
            populate_from_actions,
            populate_from_manifests,
            populate_from_processor_registry,
            populate_from_routes,
        )

        schema_registry = get_schema_registry()

        populate_from_processor_registry(schema_registry)

        populate_from_routes(registry=schema_registry)

        populate_from_actions(schema_registry)

        populate_from_manifests(schema_registry)

        app.state.schema_registry = schema_registry

        _logger.info("ServiceSchemaRegistry заполнен: %s", schema_registry.summary())

    except Exception as sr_exc:
        _logger.warning("ServiceSchemaRegistry bootstrap skipped: %s", sr_exc)


async def phase_feature_flag_broadcaster(app: FastAPI) -> None:  # noqa: ARG001
    """FeatureFlag broadcaster (D9) — multi-replica."""

    try:
        from src.backend.core.feature_flags.redis_broadcaster import (
            maybe_start_broadcaster,
        )
        from src.backend.core.feature_flags.runtime_overrides import (
            get_runtime_overrides,
        )
        from src.backend.infrastructure.clients.storage.redis import get_redis_client

        redis_kv = getattr(get_redis_client(), "client", None)

        broadcaster = await maybe_start_broadcaster(
            redis_client=redis_kv, overrides=get_runtime_overrides()
        )

        if broadcaster is not None:
            app.state.feature_flag_broadcaster = broadcaster

            _logger.info(
                "FeatureFlagBroadcaster registered: replica_id=%s",
                broadcaster.replica_id,
            )

    except Exception as bcast_exc:
        _logger.warning(
            "FeatureFlagBroadcaster bootstrap skipped: %s "
            "(приложение продолжит без multi-replica propagation)",
            bcast_exc,
        )


async def phase_audit_hmac_verify(app: FastAPI) -> None:  # noqa: ARG001
    """Периодическая проверка HMAC-цепочки аудита (обнаружение подмены записей).

    Выполняется последней из фаз старта: цикл делает первую проверку сразу и
    нуждается в готовом пуле БД — запущенная раньше, она упала бы и следующая
    попытка состоялась бы только через интервал. Включается флагом
    ``feature_flags.audit_hmac_verify_enabled``; при выключенном флаге и при
    любой ошибке старт продолжается.
    """
    try:
        from src.backend.core.di.providers.db import get_main_session_manager_provider
        from src.backend.infrastructure.observability.audit_verify_lifecycle import (
            try_start_default,
        )

        session_factory = get_main_session_manager_provider().create_session
        started = await try_start_default(session_factory=session_factory)
    except Exception as audit_exc:
        _logger.warning(
            "Audit HMAC-chain verify scheduler bootstrap skipped: %s "
            "(приложение продолжит без periodic HMAC verify)",
            audit_exc,
        )
        return

    if started:
        _logger.info("Audit HMAC-chain verify scheduler started")


__all__ = (
    "phase_service_registration",
    "phase_ai_safety_cleanup",
    "phase_ai_gateway_singleton",
    "phase_dsl_commands",
    "phase_watchers",
    "phase_plugin_loader",
    "phase_v11_loaders",
    "phase_outbox_dispatcher",
    "phase_workflow_runtime",
    "phase_schema_registry",
    "phase_feature_flag_broadcaster",
    "phase_audit_hmac_verify",
)
