"""Объявляет миксин :class:`LoadingMixin` для загрузки плагина и его страниц.

``LoaderMixin`` (``loader_mixin.py``) читает ``plugin.toml``, выделяет
capabilities и создаёт экземпляр плагина; ``FrontendMixin``
(``frontend_mixin.py``) монтирует и снимает симлинки на страницы Streamlit.
Используется классом ``PluginLoader`` родительского пакета.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

from src.backend.services.plugins.loader.loading.frontend_mixin import (
    FrontendMixin,  # MRO
)
from src.backend.services.plugins.loader.loading.loader_mixin import LoaderMixin  # MRO
from src.backend.services.plugins.loader.loading.state import (
    LoadedPlugin,
    PluginInventoryConflictError,
)

__all__ = ("LoadedPlugin", "LoadingMixin", "PluginInventoryConflictError")


class LoadingMixin(LoaderMixin, FrontendMixin):
    """Plugin loading mixin (2 mixins = 5 methods, no core)."""

    __slots__ = ()
