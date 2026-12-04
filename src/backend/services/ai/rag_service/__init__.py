"""RAGService package.

14 methods decomposed в 4 mixin files + state.py:
- ``ingest_mixin.py`` (5): _cache_key, chunk_text, _embed, ingest, _invalidate_namespace
- ``search_mixin.py`` (1): search
- ``augment_mixin.py`` (3): augment_prompt, augment_prompt_with_citations, augment
- ``collection_mixin.py`` (4): delete, delete_collection, get_collection_stats, count
- ``state.py``: RAGCitation

Core (1) остается в __init__.py: __init__.

Backward-compat: ``from src.backend.services.ai.rag_service import RAGService`` works.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING
from typing import Any as Any

from src.backend.core.di import app_state_singleton as app_state_singleton
from src.backend.core.interfaces.vector_store import BaseVectorStore as BaseVectorStore
from src.backend.services.ai.embedding_providers import (
    EmbeddingProvider,
    get_embedding_provider,
)

if TYPE_CHECKING:  # pragma: no cover
    from src.backend.core.cache.rag import (
        ThreeTierRagCache,  # noqa: F401 — тип в докстрингах
    )

from src.backend.services.ai.rag_service.augment_mixin import AugmentMixin  # MRO
from src.backend.services.ai.rag_service.collection_mixin import CollectionMixin  # MRO
from src.backend.services.ai.rag_service.ingest_mixin import (
    IngestMixin,  # MRO as IngestMixin # MRO
)
from src.backend.services.ai.rag_service.search_mixin import (
    SearchMixin,  # MRO
    _extract_source_id,
    _filter_by_embedding_version,
    _filter_chunks_by_tenant,
    _format_context_with_sources,
    _resolve_effective_tenant_id,
)
from src.backend.services.ai.rag_service.state import RAGCitation
from src.backend.services.ai.rag_types import AugmentResult, FreshnessLabel

__all__ = (
    "AugmentResult",
    "FreshnessLabel",
    "RAGCitation",
    "RAGService",
    "_extract_source_id",
    "_filter_by_embedding_version",
    "_filter_chunks_by_tenant",
    "_format_context_with_sources",
    "_resolve_effective_tenant_id",
)


@app_state_singleton("rag_service")
def get_rag_service() -> RAGService:
    """S124 W2: восстановлено (потеряно при S64 W4 decomp).

    Singleton-factory для RAGService через app_state_singleton.
    Используется lazy-импортом из hybrid_rag / semantic_cache /
    feedback_indexer / ai_agent.rag_mixin.
    """
    # default store — memory-backed vector store для non-request
    # контекстов (tests / DSL без зарегистрированного app.state).
    from src.backend.core.vector_store.memory import (  # type: ignore[import-not-found,import-untyped]
        InMemoryVectorStore,
    )

    return RAGService(store=InMemoryVectorStore())


class RAGService(IngestMixin, SearchMixin, AugmentMixin, CollectionMixin):
    """RAG service (4 mixins = 13 methods + 1 core)."""

    __slots__ = ("_cache", "_embedder", "_store")

    def __init__(
        self,
        store: BaseVectorStore,
        embedder: EmbeddingProvider | None = None,
        cache: Any = None,  # ThreeTierRagCache | None (lazy attr — mypy не видит __getattr__)
    ) -> None:
        self._store = store
        self._embedder = embedder or get_embedding_provider()
        self._cache = cache
