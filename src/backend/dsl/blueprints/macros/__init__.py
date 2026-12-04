"""DSL blueprint macros package (decomp from macros.py 458 LOC).

8 top-level macro blueprint funcs -> 8 files (per-macro file split):
- etl_pipeline, webhook_relay, ai_qa_pipeline, safe_action
- crud_with_audit, scrape_and_store, format_bridge, polling_etl

Backward-compat: ``from src.backend.dsl.blueprints.macros import etl_pipeline`` works.
"""

from __future__ import annotations

from src.backend.dsl.blueprints.macros.ai_qa_pipeline import ai_qa_pipeline
from src.backend.dsl.blueprints.macros.crud_with_audit import crud_with_audit
from src.backend.dsl.blueprints.macros.etl_pipeline import etl_pipeline
from src.backend.dsl.blueprints.macros.format_bridge import format_bridge
from src.backend.dsl.blueprints.macros.polling_etl import polling_etl
from src.backend.dsl.blueprints.macros.safe_action import safe_action
from src.backend.dsl.blueprints.macros.scrape_and_store import scrape_and_store
from src.backend.dsl.blueprints.macros.webhook_relay import webhook_relay

__all__ = (
    "ai_qa_pipeline",
    "crud_with_audit",
    "etl_pipeline",
    "format_bridge",
    "polling_etl",
    "safe_action",
    "scrape_and_store",
    "webhook_relay",
)
