"""Поведенческие тесты шагов rerank и notify_cascade.

Оба builder-метода пересылали в процессоры kwargs, которых те не принимают
(``query_from``/``documents_from``/``result_property`` у RerankerProcessor,
``adapter_names`` у NotifyCascadeProcessor) — любой вызов шага падал
TypeError. Тесты фиксируют контракт «kwargs шага = kwargs процессора».
"""

from __future__ import annotations

from src.backend.dsl.builders.base import RouteBuilder
from src.backend.dsl.engine.processors.ai.reranker import RerankerProcessor
from src.backend.dsl.engine.processors.notify_cascade import NotifyCascadeProcessor


def _builder() -> RouteBuilder:
    return RouteBuilder.from_("steps.t", source="http:POST /t")


def test_rerank_builds_processor() -> None:
    """rerank конструирует RerankerProcessor с переданными параметрами."""
    builder = _builder().rerank(
        query_field="query",
        input_property="candidates",
        output_property="context_top",
        top_k=3,
    )
    proc = builder.build().processors[-1]
    assert isinstance(proc, RerankerProcessor)
    assert proc._query_field == "query"
    assert proc._input_property == "candidates"
    assert proc._output_property == "context_top"
    assert proc._top_k == 3


def test_notify_cascade_builds_processor() -> None:
    """notify_cascade конструирует NotifyCascadeProcessor с adapters."""
    adapter = object()  # процессор проверяет лишь непустоту списка
    builder = _builder().notify_cascade(
        adapters=[adapter], recipient_path="body.recipients", subject="Report"
    )
    proc = builder.build().processors[-1]
    assert isinstance(proc, NotifyCascadeProcessor)
    assert proc._recipient_path == "body.recipients"
    assert proc._subject == "Report"
