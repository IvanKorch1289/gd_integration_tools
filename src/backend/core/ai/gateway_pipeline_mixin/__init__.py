"""Пакет объединяет шаги конвейера AI-запроса в :class:`PipelineStepsMixin`.
Миксин встраивается в ``AIGateway`` (``core/ai/gateway``) и сам состояния не
хранит: зависимости фасада (``_policy_resolver`` и др.) только объявлены в
``__slots__``. Шаги лежат в ``policy_mixin`` (политика, capability-check),
``input_mixin``/``output_mixin`` (санитизация и guard'ы входа и выхода),
``llm_mixin`` (промпт и вызов LLM), ``observability_mixin`` (audit, cost).
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

from src.backend.core.ai.gateway_pipeline_mixin.input_mixin import InputMixin  # MRO
from src.backend.core.ai.gateway_pipeline_mixin.llm_mixin import (
    LlmInvocationMixin,  # MRO
)
from src.backend.core.ai.gateway_pipeline_mixin.observability_mixin import (
    ObservabilityMixin,  # MRO
)
from src.backend.core.ai.gateway_pipeline_mixin.output_mixin import OutputMixin  # MRO
from src.backend.core.ai.gateway_pipeline_mixin.policy_mixin import PolicyMixin  # MRO

__all__ = ("PipelineStepsMixin",)


class PipelineStepsMixin(
    PolicyMixin, InputMixin, LlmInvocationMixin, OutputMixin, ObservabilityMixin
):
    """AI Gateway Pipeline Steps (5 mixins = 15 methods)."""

    # Declared so tests can instantiate PipelineStepsMixin()
    # directly and set facade-provided attrs (mixin files use
    # __slots__ = () which forbids instance attrs by default).
    __slots__ = (
        "_audit_service",
        "_capability_gate",
        "_cost_tracker",
        "_llm_gateway",
        "_policy_enforcer",
        "_policy_resolver",
        "_sanitizer",
    )
