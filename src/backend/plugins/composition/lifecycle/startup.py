"""Модуль отвечает за фазу startup lifespan'а FastAPI-приложения.
``run_startup`` по порядку выполняет фазы из ``STARTUP_PHASES`` (пакет
``startup_phases``: observability, infrastructure, extensions, services).
``_register_outbox_dispatcher`` реэкспортирован из ``outbox_setup.py``;
служебный ``_start_event_bus`` вызывается фазами.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger
from src.backend.plugins.composition.lifecycle.outbox_setup import (
    register_outbox_dispatcher as _register_outbox_dispatcher,
)

if TYPE_CHECKING:
    from fastapi import FastAPI

_logger = get_logger("application.startup")


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

__all__ = ("_register_outbox_dispatcher", "run_startup")


# ─────────────────────────────────────────────────────────────────────────────
# EventBus
# ─────────────────────────────────────────────────────────────────────────────


async def _start_event_bus(app: FastAPI) -> None:
    """Стартует EventBus при включённом флаге.

    ponytail: minimal wiring. Если Redis недоступен — log+continue,
    DSL-процессор fallback'ит на ``exchange.properties``.
    bus.start() обёрнут в asyncio.timeout(5) — FastStream Redis
    broker падает с TimeoutError (BaseException) при недоступном Redis,
    штатный except Exception не ловит. Ловим BaseException.
    """
    try:
        from src.backend.core.config.features import feature_flags
        from src.backend.core.config.settings import settings
        from src.backend.core.messaging.event_bus import get_event_bus

        if not feature_flags.eventbus_facade and not feature_flags.eventbus_dsl_enabled:
            return

        bus = get_event_bus()
        try:
            async with asyncio.timeout(5.0):
                await bus.start(settings.redis.redis_url)
        except TimeoutError:
            _logger.warning(
                "EventBus start timed out (Redis %s unavailable) — skipping",
                settings.redis.redis_url_masked,
            )
            return
        app.state.event_bus = bus
        _logger.info("EventBus started on %s", settings.redis.redis_url_masked)
    except (asyncio.CancelledError, KeyboardInterrupt):
        # отмена должна дойти до вызывающего lifecycle, иначе graceful
        # shutdown «пропускает» фазу и старт завершается мнимо успешно
        raise
    except BaseException as exc:
        _logger.warning("EventBus startup skipped: %s", exc)


# ─────────────────────────────────────────────────────────────────────────────
# Startup phase orchestrator
# ─────────────────────────────────────────────────────────────────────────────


async def run_startup(app: FastAPI, task_registry: object) -> None:
    r"""Thin orchestrator — iterates STARTUP_PHASES list.

    Фазы выделены в :mod:\ (observability/infrastructure/services).
    Каждая фаза — async def _phase_*(app: FastAPI) -> None.

    Same ordering, same error semantics as the original lifespan() try-block:
    hard errors propagate, optional subsystems log+continue.
    """
    from src.backend.plugins.composition.lifecycle.startup_phases import STARTUP_PHASES

    for phase in STARTUP_PHASES:
        await phase(app)

    # Final: log app ready.
    from src.backend.dsl.commands.registry import action_handler_registry
    from src.backend.dsl.registry import route_registry

    _logger.info(
        "Приложение успешно запущено: %d actions, %d DSL-маршрутов",
        len(action_handler_registry.list_actions()),
        len(route_registry.list_routes()),
    )
    # task_registry parameter reserved for future use.
    _ = task_registry
