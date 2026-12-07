"""Пакет содержит Python-макросы — готовые конвейеры DSL для типовых сценариев.
Каждый макрос — функция, которая строит ``Pipeline`` через
:class:`RouteBuilder``. ``etl_pipeline`` и ``polling_etl`` — ETL;
``webhook_relay`` — fan-out webhook; ``safe_action`` — действие с retry, timeout и DLQ;
``crud_with_audit`` — CRUD с аудитом; ``ai_qa_pipeline`` — RAG и ответ LLM;
``scrape_and_store`` — сбор данных с сайта; ``format_bridge`` — мост форматов.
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
