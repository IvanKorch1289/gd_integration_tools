"""Admin plugins API endpoints (decomp from admin_plugins.py 514 LOC).

11 schemas + 13 funcs decomposed в 3 files:
- ``schemas.py``: 11 Pydantic schemas
- ``helpers.py``: 5 helpers
- ``endpoints.py``: 8 endpoint funcs

Backward-compat: ``from src.backend.entrypoints.api.v1.endpoints.admin_plugins import PluginSummary`` works.
"""

from __future__ import annotations

from src.backend.entrypoints.api.v1.endpoints.admin_plugins.endpoints import (
    diff_plugin_versions,
    get_dependency_graph,
    get_plugin_manifest,
    list_plugin_versions,
    list_plugins,
    rollback_plugin,
    router,
    scaffold_plugin_endpoint,
    toggle_plugin,
)
from src.backend.entrypoints.api.v1.endpoints.admin_plugins.helpers import (
    _check_flag_enabled,
    _get_plugin_registry,
    _get_version_service,
    _mock_manifest,
    _mock_plugins,
)
from src.backend.entrypoints.api.v1.endpoints.admin_plugins.schemas import (
    PluginDependencyGraph,
    PluginDiffResponse,
    PluginManifest,
    PluginRollbackRequest,
    PluginRollbackResponse,
    PluginScaffoldRequest,
    PluginScaffoldResponse,
    PluginSummary,
    PluginToggleRequest,
    PluginToggleResponse,
    PluginVersionsResponse,
)

__all__ = (
    "PluginDependencyGraph",
    "PluginDiffResponse",
    "PluginManifest",
    "PluginRollbackRequest",
    "PluginRollbackResponse",
    "PluginScaffoldRequest",
    "PluginScaffoldResponse",
    "PluginSummary",
    "PluginToggleRequest",
    "PluginToggleResponse",
    "PluginVersionsResponse",
    "_check_flag_enabled",
    "_get_plugin_registry",
    "_get_version_service",
    "_mock_manifest",
    "_mock_plugins",
    "diff_plugin_versions",
    "get_dependency_graph",
    "get_plugin_manifest",
    "list_plugin_versions",
    "list_plugins",
    "rollback_plugin",
    "router",
    "scaffold_plugin_endpoint",
    "toggle_plugin",
)
