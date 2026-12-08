"""Поведенческие тесты BankingScriptsMixin — кластер с нулевым покрытием.

Перед дедупликацией script_* (4 копии, различие — только язык) фиксируем
контракт builder-API: каждый шаг добавляет правильный процессор с переданными
параметрами. Сам ScriptRunnerProcessor покрыт своим файлом
(test_script_runner*.py).
"""

from __future__ import annotations

import pytest

from src.backend.dsl.builders.base import RouteBuilder
from src.backend.dsl.engine.processors.ai_banking import (
    AntiFraudScoreProcessor,
    AppealProcessorAI,
    CreditScoringRagProcessor,
    CustomerChatbotProcessor,
    FinDocOcrLlmProcessor,
    KycAmlVerifyProcessor,
    TransactionCategorizerProcessor,
)
from src.backend.dsl.engine.processors.script_runner import ScriptRunnerProcessor


def _builder() -> RouteBuilder:
    return RouteBuilder.from_("scripts.t", source="http:POST /t")


def _added(builder: RouteBuilder, cls: type) -> object:
    pipeline = builder.build()
    matches = [p for p in pipeline.processors if isinstance(p, cls)]
    assert len(matches) == 1, f"ожидали ровно один {cls.__name__}"
    return matches[0]


@pytest.mark.parametrize(
    ("method", "cls"),
    [
        ("kyc_aml_verify", KycAmlVerifyProcessor),
        ("antifraud_score", AntiFraudScoreProcessor),
        ("credit_scoring_rag", CreditScoringRagProcessor),
        ("customer_chatbot", CustomerChatbotProcessor),
        ("appeal_ai", AppealProcessorAI),
        ("tx_categorize", TransactionCategorizerProcessor),
        ("findoc_ocr_llm", FinDocOcrLlmProcessor),
    ],
)
@pytest.mark.unit
def test_banking_steps_add_their_processor(method: str, cls: type) -> None:
    """Каждый banking-шаг добавляет свой процессор с default-параметрами."""
    builder = getattr(_builder(), method)()
    assert isinstance(_added(builder, cls), cls)


@pytest.mark.unit
def test_banking_steps_forward_their_parameters() -> None:
    """Аргументы шага доходят до процессора (jurisdiction/model/product/...)."""
    proc = _added(_builder().kyc_aml_verify(jurisdiction="kz"), KycAmlVerifyProcessor)
    assert proc.jurisdiction == "kz"


@pytest.mark.parametrize(
    ("method", "language"),
    [
        ("script_python", "python"),
        ("script_node", "node"),
        ("script_ruby", "ruby"),
        ("script_shell", "shell"),
    ],
)
@pytest.mark.unit
def test_script_steps_add_runner_with_language(method: str, language: str) -> None:
    """script_* добавляет ScriptRunnerProcessor со своим языком и кодом."""
    proc = _added(
        getattr(_builder(), method)("print(1)", timeout_seconds=9.5, env={"X": "1"}),
        ScriptRunnerProcessor,
    )
    assert isinstance(proc, ScriptRunnerProcessor)
    assert proc._language == language
    assert proc._code == "print(1)"
    assert proc._timeout == 9.5
    assert proc._env == {"X": "1"}


@pytest.mark.unit
def test_script_steps_forward_allowed_languages() -> None:
    """allowed_languages передаётся в процессор (whitelist интерпретаторов)."""
    proc = _added(
        _builder().script_shell("echo hi", allowed_languages=["shell"]),
        ScriptRunnerProcessor,
    )
    assert proc._allowed == {"shell"}


@pytest.mark.unit
def test_script_steps_default_timeout() -> None:
    """Default timeout шага — 30 секунд (двойной предел ожидания)."""
    proc = _added(_builder().script_python("1"), ScriptRunnerProcessor)
    assert proc._timeout == 30.0
