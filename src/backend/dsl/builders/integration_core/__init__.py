"""IntegrationCoreMixin package (decomp from integration_core.py 498 LOC).

15 methods decomposed в 4 mixin files:
- ``core_mixin.py`` (3): dispatch_action, invoke, to_route
- ``workflow_mixin.py`` (3): invoke_workflow, cancel_workflow, audit
- ``utils_mixin.py`` (7): scan_file, call_function, get_setting, validate_response, evaluate_rules, render_docx, render_xlsx
- ``ai_mixin.py`` (2): llm_structured, ml_predict

No core methods (all 15 are public).

Backward-compat: ``from src.backend.dsl.builders.integration_core import IntegrationCoreMixin`` works.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

if TYPE_CHECKING:
    pass
from typing import TYPE_CHECKING as TYPE_CHECKING

if TYPE_CHECKING:
    pass
from src.backend.dsl.builders.integration_core.ai_mixin import (
    AiOpsMixin,  # MRO as AiOpsMixin  # MRO
)
from src.backend.dsl.builders.integration_core.core_mixin import (
    CoreDispatchMixin,  # MRO
)
from src.backend.dsl.builders.integration_core.utils_mixin import UtilsMixin  # MRO
from src.backend.dsl.builders.integration_core.workflow_mixin import (
    WorkflowOpsMixin,  # MRO
)

__all__ = ("IntegrationCoreMixin",)


class IntegrationCoreMixin(CoreDispatchMixin, WorkflowOpsMixin, UtilsMixin, AiOpsMixin):
    """Integration core mixin (4 mixins = 15 methods)."""

    __slots__ = ()
