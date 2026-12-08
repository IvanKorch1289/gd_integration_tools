"""AI namespace MCP tools (ADR-0070 §1).

AI namespace содержит все actions с prefix ``ai.``, ``ml.``, ``rag.``, ``embed.``.
Owner: AI Platform Team.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.entrypoints.mcp.namespaces._common import (
    register_namespaced_tools,
    register_one_namespaced_tool,
)

if TYPE_CHECKING:
    from fastmcp import FastMCP

AI_ACTION_PREFIXES = ("ai.", "ml.", "rag.", "embed.")


def register_ai_tools(mcp: FastMCP) -> None:
    """Регистрирует все AI/ML/RAG actions как MCP tools в namespace.

    Args:
        mcp: Экземпляр FastMCP.

    """
    register_namespaced_tools(
        mcp, prefixes=AI_ACTION_PREFIXES, register_one=_register_ai_tool
    )


def _register_ai_tool(mcp: FastMCP, action_name: str) -> None:
    """Регистрирует один AI/ML action как MCP tool."""
    # label "AI" не выводится из "ai".capitalize(); None-результат dispatch
    # (например, пустой LLM-ответ) возвращается как явная ошибка.
    register_one_namespaced_tool(
        mcp, action_name, namespace="ai", label="AI", null_is_error=True
    )
