"""AIPolicyEnforcer package.

1 god-class (12 methods) -> 4 mixins + 1 core:
- ``input_guard_mixin.py`` (3): guard_input, _guard_input_one, _guard_input_lakera
- ``output_guard_mixin.py`` (2): guard_output, _guard_output_one
- ``handle_mixin.py`` (2): _handle_guard_block, _publish_dlq
- ``sanitize_mixin.py`` (2): sanitize_input, sanitize_output

Core (1) remains in __init__.py: __init__.

(2026-07-16): Removed Rebuff, llm_guard, nemo-fallback methods per
research/agent-framework/REPORT.md F4.1, F4.2.

Backward-compat: ``from src.backend.core.ai.policy.enforcer import AIPolicyEnforcer`` works.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING
from typing import Any as Any

if TYPE_CHECKING:
    pass

from typing import TYPE_CHECKING as TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.backend.core.ai.policy.spec import ToolsSpec
    from src.backend.core.messaging.dlq import DLQWriter
from src.backend.core.ai.policy.enforcer.handle_mixin import (
    HandleMixin,  # MRO as HandleMixin # MRO
)
from src.backend.core.ai.policy.enforcer.input_guard_mixin import InputGuardMixin  # MRO
from src.backend.core.ai.policy.enforcer.output_guard_mixin import (
    OutputGuardMixin,  # MRO
)
from src.backend.core.ai.policy.enforcer.sanitize_mixin import SanitizeMixin  # MRO
from src.backend.core.ai.policy.enforcer.tools_policy import (
    ToolPolicyViolationError,
    check_tool_allowed,
    enforce_tool_policy,
    filter_tools_by_policy,
)

__all__ = (
    "AIPolicyEnforcer",
    "ToolPolicyViolationError",
    "check_tool_allowed",
    "enforce_tool_policy",
    "filter_tools_by_policy",
)


class AIPolicyEnforcer(InputGuardMixin, OutputGuardMixin, HandleMixin, SanitizeMixin):
    """AI policy enforcer (4 mixins = 11 methods + 1 core)."""

    # S76 W4 fix: removed `__slots__ = ()` (S67 W2 decomp forgot про
    # instance attrs `_pii_tokenizer` etc). Same pattern as
    # NotebookExecutionService fix — decomp bug recurring.
    def __init__(
        self,
        *,
        pii_tokenizer: object | None = None,
        nemo_runtime: object | None = None,
        llama_guard_runtime: object | None = None,
        dlq_writer: DLQWriter | None = None,
        # ``llm_guard_client`` archived (upstream gone 2026-07-16).
        # Accepted via **kwargs for backward-compat with stale tests
        # (out-of-scope cleanup tracked separately).
        **kwargs: Any,
    ) -> None:
        # ponytail: ignore archived kwargs (llm_guard_client, etc.) silently
        del kwargs
        self._pii_tokenizer = pii_tokenizer
        self._nemo_runtime = nemo_runtime
        self._llama_guard_runtime = llama_guard_runtime
        self._dlq_writer = dlq_writer

    def filter_tools(self, tool_names: Iterable[str], spec: ToolsSpec) -> list[str]:
        """pre-init filter tool list per AIPolicySpec.tools.

        Convenience method wrapping
        :func:`filter_tools_by_policy` для caller ergonomics.

        Args:
            tool_names: all available tool names.
            spec: AIPolicySpec.tools section (whitelist/blacklist +
                on_violation).

        Returns:
            Filtered list (allowed tools only). Original order preserved.

        **Use case** (FINAL_REPORT_V2 P0-B): caller имеет
        ``agent = PydanticAI(tools=[...all_tools])`` initialization.
        Перед init: ``agent = PydanticAI(tools=enforcer.filter_tools(
        all_tools, current_policy.tools))``. Pre-init filter
        гарантирует agent НИКОГДА не имеет disallowed tools в своём
        toolset (fail-closed defense-in-depth).

        **Note**: per-invoke enforcement (W3 stub) ещё не integrated
        в PydanticAI tool dispatch — caller должен либо
        pre-init filter (W3 approach) либо per-invoke check (W3 stub
        → call ``enforce_tool_policy(tool_name, spec)`` перед dispatch).

        """
        return filter_tools_by_policy(tool_names, spec)
