"""Проверка инвентаря перед загрузкой плагина: коллизии ``provides`` и владельцы имён.

:class:`ValidationMixin` для :class:`PluginLoader`. Общие типы
:class:`LoadedPlugin` и :class:`PluginInventoryConflictError` объявлены в
``discovery.py`` и реэкспортированы здесь для совместимости.
"""

from __future__ import annotations

from src.backend.core.plugin_runtime.manifest_toml import PluginManifest
from src.backend.services.plugins.loader.discovery import (
    LoadedPlugin,
    PluginInventoryConflictError,
)

__all__ = ("LoadedPlugin", "PluginInventoryConflictError", "ValidationMixin")


class ValidationMixin:
    """Не даёт двум плагинам предоставить действие, репозиторий или схему с одним именем."""

    # State attrs (declared on PluginLoader; mypy needs hint)
    _owners: dict[str, dict[str, str]]
    _loaded: dict[str, LoadedPlugin]
    _loaded_failed: list[LoadedPlugin]
    _loaded_skipped: list[LoadedPlugin]

    __slots__ = ()

    # --- plugin validation (inventory collision check + owner recording) ---

    def _check_inventory_collisions(self, manifest: PluginManifest) -> None:
        """Гарантирует, что provides не конфликтует с уже загруженными."""
        for kind, names in (
            ("actions", manifest.provides.actions),
            ("repositories", manifest.provides.repositories),
            ("processors", manifest.provides.processors),
            ("sources", manifest.provides.sources),
            ("sinks", manifest.provides.sinks),
            ("schemas", manifest.provides.schemas),
        ):
            for name in names:
                owner = self._owners[kind].get(name)
                if owner is not None and owner != manifest.name:
                    raise PluginInventoryConflictError(
                        plugin=manifest.name, kind=kind, name=name, owner=owner
                    )
        return

    def _record_owners(self, manifest: PluginManifest) -> None:
        """Запоминает имена из provides, чтобы детектить коллизии в будущем."""
        for kind, names in (
            ("actions", manifest.provides.actions),
            ("repositories", manifest.provides.repositories),
            ("processors", manifest.provides.processors),
            ("sources", manifest.provides.sources),
            ("sinks", manifest.provides.sinks),
            ("schemas", manifest.provides.schemas),
        ):
            for name in names:
                self._owners[kind][name] = manifest.name
        return
