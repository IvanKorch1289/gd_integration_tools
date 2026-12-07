"""Пакет предоставляет :class:`IntegrationCoreMixin` — базовые шаги интеграции.
Миксин объединяет ``CoreDispatchMixin`` (``dispatch_action``, ``invoke``,
``to_route``), ``WorkflowOpsMixin`` (``invoke_workflow``, ``cancel_workflow``,
``audit``, ``sub_workflow``, ``cron_schedule``), ``UtilsMixin``
(``call_function``, ``get_setting``, ``validate_response`` и др.) и
``AiOpsMixin`` (``llm_structured``, ``ml_predict``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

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
