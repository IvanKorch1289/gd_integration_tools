"""Модуль содержит общий хелпер регистрации стандартных CRUD-actions сервиса.
``_register_crud_actions(prefix, service_getter)`` регистрирует в
``action_handler_registry`` действие ``<prefix>.<method>`` для каждого
метода из ``_CRUD_METHODS`` (add, get, update, delete, list) модуля
``service_dsl``; сервис получается лениво через ``service_getter``.
Вызывается из ``registers_domains.py`` (orders, files, users, orderkinds).
"""

from __future__ import annotations

from collections.abc import Callable

from src.backend.dsl.commands.registry import action_handler_registry
from src.backend.dsl.service_dsl import _CRUD_METHODS


def _register_crud_actions(prefix: str, service_getter: Callable) -> None:
    """Регистрирует стандартные CRUD-actions для сервиса на базе BaseService."""
    for method in _CRUD_METHODS:
        action_handler_registry.register(
            action=f"{prefix}.{method}",
            service_getter=service_getter,
            service_method=method,
        )
