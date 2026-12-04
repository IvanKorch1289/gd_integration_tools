"""Wiki — full-text поиск по docs/ через Whoosh-reloaded."""

from __future__ import annotations

from src.backend.services.wiki.whoosh_index import Hit, WhooshIndex, get_wiki_index

__all__ = ("Hit", "WhooshIndex", "get_wiki_index")
