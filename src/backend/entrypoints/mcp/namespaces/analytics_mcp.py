"""Analytics namespace MCP tools (ADR-0070 §1).

Analytics namespace содержит все actions с prefix ``analytics.`` и ``metrics.``.

Owner: Analytics Platform Team.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.entrypoints.mcp.namespaces._common import (
    register_namespaced_tools,
    register_one_namespaced_tool,
)

if TYPE_CHECKING:
    from fastmcp import FastMCP


def register_analytics_tools(mcp: FastMCP) -> None:
    """Регистрирует analytics.* и metrics.* actions как MCP tools.

    Args:
        mcp: Экземпляр FastMCP.

    """
    register_namespaced_tools(
        mcp, prefixes=("analytics.", "metrics."), register_one=_register_analytics_tool
    )


def _register_analytics_tool(mcp: FastMCP, action_name: str) -> None:
    """Регистрирует один analytics/metrics action как MCP tool."""
    register_one_namespaced_tool(mcp, action_name, namespace="analytics")
