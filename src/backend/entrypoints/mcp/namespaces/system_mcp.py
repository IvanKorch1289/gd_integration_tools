"""System namespace MCP tools (ADR-0070 §1).

System namespace содержит actions с prefix ``system.``, ``tech.``, ``health.``, ``admin.``.
Это public namespace по умолчанию (доступен без tenant_id).

Owner: Platform/Infrastructure Team.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.entrypoints.mcp.namespaces._common import (
    register_namespaced_tools,
    register_one_namespaced_tool,
)

if TYPE_CHECKING:
    from fastmcp import FastMCP

SYSTEM_PREFIXES = ("system.", "tech.", "health.", "admin.")


def register_system_tools(mcp: FastMCP) -> None:
    """Регистрирует system.*, tech.*, health.*, admin.* actions как MCP tools.

    Args:
        mcp: Экземпляр FastMCP.

    """
    register_namespaced_tools(
        mcp, prefixes=SYSTEM_PREFIXES, register_one=_register_system_tool
    )


def _register_system_tool(mcp: FastMCP, action_name: str) -> None:
    """Регистрирует один system/action как MCP tool."""
    register_one_namespaced_tool(mcp, action_name, namespace="system")
