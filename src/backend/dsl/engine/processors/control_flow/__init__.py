"""Control-flow processors package (decomp from control_flow.py 628 LOC).

8 classes + 4 helpers decomposed в 4 files (per control-flow concept):
- ``choice.py``: ChoiceBranch, ChoiceProcessor, _normalize_choice_branches
- ``flow.py``: TryCatchProcessor, _RetryAbort, RetryProcessor
- ``parallel.py``: PipelineRefProcessor, ParallelProcessor
- ``saga.py``: SagaStep, SagaProcessor, _serialize_sub, _emit_saga_audit

Backward-compat: ``from src.backend.dsl.engine.processors.control_flow import ChoiceProcessor`` works.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.control_flow.choice import (
    ChoiceBranch,
    ChoiceProcessor,
    _normalize_choice_branches,
)
from src.backend.dsl.engine.processors.control_flow.flow import (
    RetryProcessor,
    TryCatchProcessor,
    _RetryAbort,
)
from src.backend.dsl.engine.processors.control_flow.parallel import (
    ParallelProcessor,
    PipelineRefProcessor,
)
from src.backend.dsl.engine.processors.control_flow.saga import (
    SagaProcessor,
    SagaStep,
    _emit_saga_audit,
    _serialize_sub,
)

__all__ = (
    "ChoiceBranch",
    "ChoiceProcessor",
    "ParallelProcessor",
    "PipelineRefProcessor",
    "RetryProcessor",
    "SagaProcessor",
    "SagaStep",
    "TryCatchProcessor",
    "_RetryAbort",
    "_emit_saga_audit",
    "_normalize_choice_branches",
    "_serialize_sub",
)
