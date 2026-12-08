"""Общие хелперы регистрации action-обработчиков.

``_register_crud_actions(prefix, service_getter)`` регистрирует в
``action_handler_registry`` действие ``<prefix>.<method>`` для каждого
метода из ``_CRUD_METHODS`` (add, get, update, delete, list) модуля
``service_dsl``; сервис получается лениво через ``service_getter``.
Вызывается из ``registers_domains.py`` (orders, files, users, orderkinds).

``_register_service_actions(service_getter, actions)`` регистрирует пары
``(action, service_method)`` одного сервиса одним ``register_many``;
вызывается из ``registers_workflow.py`` и ``registers_integrations.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.backend.dsl.commands.registry import ActionHandlerSpec, action_handler_registry
from src.backend.dsl.service_dsl import _CRUD_METHODS


def _register_crud_actions(prefix: str, service_getter: Callable) -> None:
    """Регистрирует стандартные CRUD-actions для сервиса на базе BaseService."""
    for method in _CRUD_METHODS:
        action_handler_registry.register(
            action=f"{prefix}.{method}",
            service_getter=service_getter,
            service_method=method,
        )


def _register_service_actions(
    service_getter: Callable[[], Any], actions: tuple[tuple[str, str], ...]
) -> None:
    """Регистрирует пары ``(action, service_method)`` одного сервиса."""
    action_handler_registry.register_many(
        [
            ActionHandlerSpec(
                action=action, service_getter=service_getter, service_method=method
            )
            for action, method in actions
        ]
    )
