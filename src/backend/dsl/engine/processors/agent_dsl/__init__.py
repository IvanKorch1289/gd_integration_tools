"""DSL-процессоры Agent DSL.

Декларативная агентика поверх :class:`AIGateway` (ADR-NEW-19):

* :class:`AgentRunProcessor` — вызов AIGateway.invoke;
* :class:`AgentBranchProcessor` — verdict-based routing;
* :class:`AgentLoopProcessor` — повтор до stop_condition / max_iterations;
* :class:`AgentParallelProcessor` — fan-out агентов через TaskGroup;
* :class:`AgentGraphProcessor` — LangGraph execution as DSL step.
  Supervisor mode (LLM-driven multi-agent handoff) и ReAct mode.
* :class:`PlanExecuteProcessor` — Plan-and-Execute с verification + replan;
* :class:`ReflectionLoopProcessor` — Generate → Reflect → Refine loop;
* :class:`GuardrailsApplyProcessor` — Llama Guard input/output;
* :class:`PIIMaskProcessor` / :class:`PIIUnmaskProcessor` — reversible PII
  (ADR-NEW-21);
* :class:`SkillInvokeProcessor` — TOML-skill invoke с capability gate;
* :class:`MemoryRecallProcessor` / :class:`MemoryStoreProcessor` — RAG
  / agent memory через :class:`MemoryProtocol`.
* :class:`MCPToolProcessor` — вызов MCP tool через FastMCP.

Все процессоры наследуются от :class:`BaseAIProcessor` (см. :mod:`._base`),
который инкапсулирует feature-flag + capability-gate + audit-event
boilerplate.

Feature-flag
------------
Все процессоры активируются только при
:data:`feature_flags.ai_agent_dsl_enabled = True` (default-OFF до S27 closure).

См. также
---------
* :mod:`src.backend.dsl.builders.agent_dsl` — fluent Builder mixin.
* docs/adr/0070-agent-dsl-processors.md.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.agent_dsl.agent_branch import (
    AgentBranchProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.agent_graph import (
    AgentGraphProcessor as AgentGraphProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.agent_loop import (
    AgentLoopProcessor as AgentLoopProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.agent_parallel import (
    AgentParallelProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.agent_run import (
    AgentRunProcessor as AgentRunProcessor,
)

# export agent_security_check processor
from src.backend.dsl.engine.processors.agent_dsl.agent_security_check import (
    AgentSecurityCheckProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.ai_tool_dispatch import (
    AIToolDispatchProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.guardrails_apply import (
    GuardrailsApplyProcessor,
)

# export LangGraphAgentProcessor (был orphaned — не в __all__)
from src.backend.dsl.engine.processors.agent_dsl.langgraph_agent import (
    LangGraphAgentProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.mcp_tool import (
    MCPToolProcessor as MCPToolProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.memory_recall import (
    MemoryRecallProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.memory_store import (
    MemoryStoreProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.pii_mask import (
    PIIMaskProcessor as PIIMaskProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.pii_unmask import (
    PIIUnmaskProcessor as PIIUnmaskProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.plan_execute import (
    PlanExecuteProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.reflection_loop import (
    ReflectionLoopProcessor,
)
from src.backend.dsl.engine.processors.agent_dsl.skill_invoke import (
    SkillInvokeProcessor,
)

__all__: tuple[str, ...] = (
    "AIToolDispatchProcessor",
    "AgentBranchProcessor",
    "AgentGraphProcessor",
    "AgentLoopProcessor",
    "AgentParallelProcessor",
    "AgentRunProcessor",
    "AgentSecurityCheckProcessor",
    "GuardrailsApplyProcessor",
    "LangGraphAgentProcessor",
    "MCPToolProcessor",
    "MemoryRecallProcessor",
    "MemoryStoreProcessor",
    "PIIMaskProcessor",
    "PIIUnmaskProcessor",
    "PlanExecuteProcessor",
    "ReflectionLoopProcessor",
    "SkillInvokeProcessor",
)
