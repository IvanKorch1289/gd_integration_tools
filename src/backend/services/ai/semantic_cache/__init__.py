"""Пакет отвечает за кеширование ответов LLM и результатов RAG-поиска.

:class:`SemanticCache` (``semantic_cache.py``) ищет ответ LLM по точному
хешу запроса в Redis, затем по векторной близости через RAG-сервис.
:class:`L3RetrievalGraphCache` (``l3_cache.py``) — in-process кеш результатов
retrieval; ``get_semantic_cache`` и ``get_l3_retrieval_cache`` — фабрики.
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
