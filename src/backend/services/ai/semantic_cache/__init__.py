"""Semantic cache package (decomp from semantic_cache.py 461 LOC).

2 classes + 2 funcs -> 3 files (per-class):
- ``semantic_cache.py``: SemanticCache (8 methods)
- ``l3_cache.py``: L3RetrievalGraphCache (10 methods)
- ``helpers.py``: 2 module-level funcs

Backward-compat: ``from src.backend.services.ai.semantic_cache import SemanticCache`` works.
"""

from __future__ import annotations

from src.backend.services.ai.semantic_cache.helpers import (
    get_l3_retrieval_cache,
    get_semantic_cache,
)
from src.backend.services.ai.semantic_cache.l3_cache import (
    RAG_CACHE_INVALIDATE_CHANNEL,
    L3RetrievalGraphCache,
)
from src.backend.services.ai.semantic_cache.semantic_cache import SemanticCache

__all__ = (
    "RAG_CACHE_INVALIDATE_CHANNEL",
    "L3RetrievalGraphCache",
    "SemanticCache",
    "get_l3_retrieval_cache",
    "get_semantic_cache",
)
