"""Пакет переэкспортирует процессоры управления потоком выполнения DSL-маршрута.
- ``choice.py``: ChoiceBranch, ChoiceProcessor и нормализация веток
- ``flow.py``: TryCatchProcessor, RetryProcessor и маркер _RetryAbort
- ``parallel.py``: PipelineRefProcessor, ParallelProcessor
- ``saga.py``: SagaStep, SagaProcessor и хелперы сериализации и аудита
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
