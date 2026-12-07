"""Содержит Pydantic-схемы декларативного workflow-DSL: шаги и политики.
policies.py — RetryPolicy, SlaPolicy, MemoryScope;
activity_declarations.py — шаги activity, call_function, saga, wait_signal,
sleep, pause, resume и is_call_function_ref; advanced_declarations.py —
sensor, agent_invoke, reflect, checkpoint, guardrail, escalate,
continue_as_new; workflow.py — WorkflowDeclaration и алиас WorkflowStep.
"""

from __future__ import annotations

from src.backend.dsl.workflow.spec.activity_declarations import (
    ActivityDeclaration,
    CallFunctionDeclaration,  # call_function-шаг (module:fn)
    PauseDeclaration,
    ResumeDeclaration,
    SagaDeclaration,
    SignalWaitDeclaration,
    SleepDeclaration,
    is_call_function_ref,  # call_function-ссылка (module:fn)
)
from src.backend.dsl.workflow.spec.advanced_declarations import (
    AgentInvokeDeclaration,
    CheckpointDeclaration,
    ContinueAsNewDeclaration,  #
    EscalateDeclaration,
    GuardrailDeclaration,
    ReflectDeclaration,
    SensorDeclaration,
)
from src.backend.dsl.workflow.spec.policies import MemoryScope, RetryPolicy, SlaPolicy
from src.backend.dsl.workflow.spec.workflow import WorkflowDeclaration, WorkflowStep

__all__ = (
    "ActivityDeclaration",
    "AgentInvokeDeclaration",
    "CallFunctionDeclaration",
    "CheckpointDeclaration",
    "ContinueAsNewDeclaration",
    "EscalateDeclaration",
    "GuardrailDeclaration",
    "MemoryScope",
    "PauseDeclaration",
    "ReflectDeclaration",
    "ResumeDeclaration",
    "RetryPolicy",
    "SagaDeclaration",
    "SensorDeclaration",
    "SignalWaitDeclaration",
    "SlaPolicy",
    "SleepDeclaration",
    "WorkflowDeclaration",
    "WorkflowStep",
    "is_call_function_ref",
)
