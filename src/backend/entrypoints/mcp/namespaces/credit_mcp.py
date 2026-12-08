"""Credit namespace MCP tools (ADR-0070 §1).

Credit namespace содержит все actions с prefix ``credit.``.

Owner: Credit Platform Team.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.entrypoints.mcp.namespaces._common import (
    register_namespaced_tools,
    register_one_namespaced_tool,
)

if TYPE_CHECKING:
    from fastmcp import FastMCP


def register_credit_tools(mcp: FastMCP) -> None:
    """Регистрирует все credit.* actions как MCP tools в namespace.

    Args:
        mcp: Экземпляр FastMCP.

    """
    register_namespaced_tools(
        mcp, prefixes=("credit.",), register_one=_register_credit_tool
    )


def _register_credit_tool(mcp: FastMCP, action_name: str) -> None:
    """Регистрирует один credit action как MCP tool."""
    register_one_namespaced_tool(mcp, action_name, namespace="credit")
