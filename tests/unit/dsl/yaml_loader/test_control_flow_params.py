"""Характеризационные тесты материализации параметров control-flow шагов.

Закрепляют поведение :func:`_materialize_control_flow_params` по каждому
шагу: типы материализованных значений, значения, оставляемые без изменений,
тексты ошибок и неизменность исходных параметров.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.processors import ChoiceBranch, SagaStep
from src.backend.dsl.engine.processors.base import BaseProcessor
from src.backend.dsl.yaml_loader.control_flow import _materialize_control_flow_params

_LOG = {"log": {"level": "info", "message": "m"}}


def _materialize(proc_name: str, params: dict[str, Any]) -> dict[str, Any]:
    return _materialize_control_flow_params(
        RouteBuilder(route_id="test"), proc_name, params
    )


def _assert_processors(value: Any) -> None:
    assert isinstance(value, list)
    assert value
    assert all(isinstance(p, BaseProcessor) for p in value)


def test_do_try_materializes_three_processor_lists() -> None:
    params = {
        "try_processors": [_LOG],
        "catch_processors": [_LOG],
        "finally_processors": [_LOG],
    }
    result = _materialize("do_try", params)
    for key in ("try_processors", "catch_processors", "finally_processors"):
        _assert_processors(result[key])


def test_do_try_keeps_non_list_values() -> None:
    result = _materialize("do_try", {"try_processors": "not-a-list"})
    assert result == {"try_processors": "not-a-list"}


def test_retry_materializes_processors_list() -> None:
    result = _materialize("retry", {"max_attempts": 3, "processors": [_LOG]})
    assert result["max_attempts"] == 3
    _assert_processors(result["processors"])


def test_retry_keeps_non_list_processors() -> None:
    result = _materialize("retry", {"processors": {"log": {"message": "m"}}})
    assert result == {"processors": {"log": {"message": "m"}}}


def test_parallel_materializes_named_branches() -> None:
    result = _materialize("parallel", {"branches": {"left": [_LOG], "right": [_LOG]}})
    assert set(result["branches"]) == {"left", "right"}
    for procs in result["branches"].values():
        _assert_processors(procs)


def test_parallel_materializes_unnamed_branches() -> None:
    result = _materialize("parallel", {"branches": [_LOG, _LOG]})
    _assert_processors(result["branches"])


def test_parallel_strips_body_prefix_from_for_each() -> None:
    result = _materialize("parallel", {"branches": [_LOG], "for_each": "body.items"})
    assert result["for_each"] == "items"


@pytest.mark.parametrize(
    ("each", "expected"), [("data.items", "data.items"), ("body.", ""), (["a"], ["a"])]
)
def test_parallel_keeps_for_each_without_body_prefix(each: Any, expected: Any) -> None:
    result = _materialize("parallel", {"branches": [_LOG], "for_each": each})
    assert result["for_each"] == expected


def test_parallel_without_branches_key_keeps_params() -> None:
    params = {"for_each": "body.items"}
    assert _materialize("parallel", params) == params


def test_saga_materializes_steps() -> None:
    result = _materialize(
        "saga", {"steps": [{"forward": _LOG}, {"forward": _LOG, "compensate": _LOG}]}
    )
    steps = result["steps"]
    assert len(steps) == 2
    assert all(isinstance(s, SagaStep) for s in steps)
    assert all(isinstance(s.forward, BaseProcessor) for s in steps)
    assert steps[0].compensate is None
    assert isinstance(steps[1].compensate, BaseProcessor)


def test_saga_keeps_non_list_steps() -> None:
    result = _materialize("saga", {"steps": {"forward": _LOG}})
    assert result == {"steps": {"forward": _LOG}}


def test_saga_rejects_non_mapping_step() -> None:
    with pytest.raises(ValueError, match="Saga step must be a mapping, got: 'bad'"):
        _materialize("saga", {"steps": ["bad"]})


@pytest.mark.parametrize("entry", [{}, {"forward": None}, {"compensate": _LOG}])
def test_saga_requires_forward(entry: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="Saga step missing 'forward'"):
        _materialize("saga", {"steps": [entry]})


@pytest.mark.parametrize(
    "entry",
    [
        {"expr": "body.kind == 'a'", "processors": [_LOG]},
        {"condition": "body.kind == 'a'", "steps": [_LOG]},
    ],
)
def test_choice_accepts_both_documented_forms(entry: dict[str, Any]) -> None:
    result = _materialize("choice", {"when": [entry]})
    branches = result["when"]
    assert len(branches) == 1
    branch = branches[0]
    assert isinstance(branch, ChoiceBranch)
    assert branch.expr == "body.kind == 'a'"
    _assert_processors(branch.processors)


@pytest.mark.parametrize(
    ("entry", "expected_count"),
    [
        ({"expr": "true", "processors": []}, 0),
        ({"expr": "true", "processors": [], "steps": [_LOG]}, 1),
    ],
)
def test_choice_empty_processors_list_falls_through_to_steps(
    entry: dict[str, Any], expected_count: int
) -> None:
    """Пустой ``processors`` — falsy: берётся ``steps``, а если его нет — пустой список."""
    result = _materialize("choice", {"when": [entry]})
    branch = result["when"][0]
    assert isinstance(branch, ChoiceBranch)
    assert len(branch.processors) == expected_count


def test_choice_keeps_empty_expr_without_fallback_to_condition() -> None:
    result = _materialize(
        "choice", {"when": [{"expr": "", "condition": "c", "processors": [_LOG]}]}
    )
    branch = result["when"][0]
    assert isinstance(branch, ChoiceBranch)
    assert branch.expr == ""


def test_choice_branch_without_processors_gets_empty_list() -> None:
    result = _materialize("choice", {"when": [{"expr": "true"}]})
    branch = result["when"][0]
    assert isinstance(branch, ChoiceBranch)
    assert branch.processors == []


def test_choice_materializes_otherwise() -> None:
    result = _materialize("choice", {"when": [{"expr": "true"}], "otherwise": [_LOG]})
    _assert_processors(result["otherwise"])


def test_choice_keeps_non_list_when_and_otherwise() -> None:
    params = {"when": "body.flag", "otherwise": "not-a-list"}
    assert _materialize("choice", params) == params


@pytest.mark.parametrize("entry", ["bad", {}, {"processors": [_LOG]}, {"expr": None}])
def test_choice_rejects_branch_without_expression(entry: Any) -> None:
    with pytest.raises(
        ValueError,
        match=r"Choice branch must be a mapping with 'expr' \(JMESPath\) or blueprint-form 'condition'",
    ):
        _materialize("choice", {"when": [entry]})


def test_unknown_processor_returns_equal_copy() -> None:
    params = {"processors": [_LOG]}
    result = _materialize("log", params)
    assert result == params
    assert result is not params


def test_source_params_are_not_mutated() -> None:
    params = {"steps": [{"forward": _LOG, "compensate": _LOG}], "extra": 1}
    snapshot = {
        "steps": [{"forward": dict(_LOG), "compensate": dict(_LOG)}],
        "extra": 1,
    }
    _materialize("saga", params)
    assert params == snapshot
