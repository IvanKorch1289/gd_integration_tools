"""Пакет переэкспортирует EIP-процессоры для работы с коллекциями в DSL.
``collect.py``: CollectProcessor, FindAllProcessor, GroupByProcessor.
``partition.py``: PartitionProcessor, OrElseProcessor, FlattenProcessor
и UniqueProcessor. ``set_ops.py``: IntersectProcessor, DiffProcessor.
``aggregators.py``: SumByProcessor, MaxByProcessor, MinByProcessor
и SortByProcessor.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.eip.collection.aggregators import (
    MaxByProcessor,
    MinByProcessor,
    SortByProcessor,
    SumByProcessor,
)
from src.backend.dsl.engine.processors.eip.collection.collect import (
    CollectProcessor,
    FindAllProcessor,
    GroupByProcessor,
    _resolve_field,
)
from src.backend.dsl.engine.processors.eip.collection.partition import (
    FlattenProcessor,
    OrElseProcessor,
    PartitionProcessor,
    UniqueProcessor,
)
from src.backend.dsl.engine.processors.eip.collection.set_ops import (
    DiffProcessor,
    IntersectProcessor,
)

__all__ = (
    "CollectProcessor",
    "DiffProcessor",
    "FindAllProcessor",
    "FlattenProcessor",
    "GroupByProcessor",
    "IntersectProcessor",
    "MaxByProcessor",
    "MinByProcessor",
    "OrElseProcessor",
    "PartitionProcessor",
    "SortByProcessor",
    "SumByProcessor",
    "UniqueProcessor",
    "_resolve_field",
)
