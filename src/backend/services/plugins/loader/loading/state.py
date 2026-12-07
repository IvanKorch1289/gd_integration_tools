"""Реэкспорт типов состояния загрузчика плагинов.

:class:`LoadedPlugin` и :class:`PluginInventoryConflictError` объявлены в
``discovery.py``; отсюда их импортирует ``loading/__init__.py``.
"""

from __future__ import annotations

from src.backend.services.plugins.loader.discovery import (
    LoadedPlugin,
    PluginInventoryConflictError,
)

__all__ = ("LoadedPlugin", "PluginInventoryConflictError")
