"""Workflow spec package (decomp from spec.py 636 LOC).

15 Pydantic schemas decomposed в 4 files (per declaration category):
- ``policies.py``: RetryPolicy, SlaPolicy, MemoryScope
- ``activity_declarations.py``: ActivityDeclaration, SagaDeclaration, PauseDeclaration, ResumeDeclaration, SignalWaitDeclaration, SleepDeclaration
- ``advanced_declarations.py``: SensorDeclaration, AgentInvokeDeclaration, ReflectDeclaration, CheckpointDeclaration, GuardrailDeclaration, EscalateDeclaration
- ``workflow.py``: WorkflowDeclaration

Backward-compat: ``from src.backend.dsl.workflow.spec import WorkflowDeclaration`` works.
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
    ContinueAsNewDeclaration,  # P1-W1 fix (audit 2026-08-18)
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
