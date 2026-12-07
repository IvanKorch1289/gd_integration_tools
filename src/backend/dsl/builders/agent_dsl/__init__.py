"""Пакет расширяет :class:`RouteBuilder` AI- и agent-шагами DSL.
:class:`AgentDSLMixin` объединяет ``OrchestrationMixin`` (``agent_run``,
``ai_invoke``, ``agent_branch``, ``agent_loop``, ``agent_parallel``,
``plan_execute``, ``reflection_loop_workflow``, ``hitl_approval``) и
``InfraMixin`` (``guardrails_apply``, ``pii_mask``/``pii_unmask``,
``agent_graph``, ``skill_invoke``, ``ai_memory_*``, ``mcp_tool``, ``ai_rpa``).
"""

from __future__ import annotations

from src.backend.dsl.builders.agent_dsl.infra import InfraMixin  # MRO composition
from src.backend.dsl.builders.agent_dsl.orchestration import (
    OrchestrationMixin,  # MRO composition
)


class AgentDSLMixin(OrchestrationMixin, InfraMixin):
    """MRO composition: OrchestrationMixin (8) + InfraMixin (9) = 17 methods."""

    __slots__ = ()


__all__ = ("AgentDSLMixin",)
