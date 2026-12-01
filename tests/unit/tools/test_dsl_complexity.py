"""Unit-тесты для DSL complexity gate (S10 K3 W2)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def _load_module():
    path = (
        Path(__file__).resolve().parents[3] / "tools" / "checks" / "dsl_complexity.py"
    )
    spec = importlib.util.spec_from_file_location("_dsl_complexity_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load_module()


def test_simple_route_low_complexity() -> None:
    yaml_text = """
route_id: simple
source: { http: { method: GET, path: /x } }
steps:
  - call_function: { ref: m:f }
  - to: { response: { code: 200 } }
"""
    r = mod.analyze_yaml(yaml_text, "simple.yaml")
    assert r.ok
    assert r.cyclomatic == 1  # 1 + 0 decision points
    assert r.nesting == 0


def test_choice_branch_increments_cyclomatic() -> None:
    yaml_text = """
route_id: with_choice
source: { http: {} }
steps:
  - choice:
      when:
        - condition: a
          steps: []
        - condition: b
          steps: []
        - condition: c
          steps: []
      otherwise:
        steps: []
"""
    r = mod.analyze_yaml(yaml_text, "choice.yaml")
    # 1 (choice itself) + 2 (extra cases) = 3, +1 base = 4
    assert r.cyclomatic >= 4
    assert r.nesting >= 1


def test_too_many_steps_violates_budget() -> None:
    yaml_text = "route_id: x\nsource: {}\nsteps:\n" + "\n".join(
        f"  - call_function: {{ ref: m:f{i} }}" for i in range(51)
    )
    r = mod.analyze_yaml(yaml_text, "many.yaml", max_steps=50)
    assert not r.ok
    assert any("steps=51" in v for v in r.violations)


def test_deep_nesting_violates() -> None:
    yaml_text = """
route_id: deep
source: {}
steps:
  - choice:
      when:
        - condition: a
          steps:
            - choice:
                when:
                  - condition: b
                    steps:
                      - choice:
                          when:
                            - condition: c
                              steps:
                                - choice:
                                    when:
                                      - condition: d
                                        steps:
                                          - choice:
                                              when:
                                                - condition: e
                                                  steps: []
"""
    r = mod.analyze_yaml(yaml_text, "deep.yaml", max_nesting=5)
    assert r.nesting > 5
    assert any("nesting" in v for v in r.violations)


def test_yaml_syntax_error_returns_violation() -> None:
    # Использован незакрытый flow-tag — гарантированно YAMLError.
    r = mod.analyze_yaml("key: [1, 2, 3", "bad.yaml")
    assert not r.ok
    assert any("yaml-syntax" in v for v in r.violations)


def test_thresholds_constants() -> None:
    assert mod.MAX_CYCLOMATIC == 50
    assert mod.MAX_NESTING == 5
    assert mod.MAX_STEPS == 50


def test_do_try_nested_steps_are_counted() -> None:
    """``do_try`` — реальное имя шага (не ``try_catch``): ветки считаются."""
    yaml_text = """
route_id: with_try
source: {}
steps:
  - do_try:
      try_processors:
        - call_function: { ref: m:a }
        - call_function: { ref: m:b }
      catch_processors:
        - log: {}
      finally_processors:
        - audit: { action: x }
"""
    r = mod.analyze_yaml(yaml_text, "try.yaml")
    # do_try + 2 try + 1 catch + 1 finally = 5
    assert r.steps == 5
    # 1 (do_try — decision point) + 1 base = 2
    assert r.cyclomatic == 2
    # do_try → try_processors — два уровня вложенности
    assert r.nesting == 2


def test_retry_and_parallel_branches_are_counted() -> None:
    """``retry`` и ``fork_join``/``parallel`` — разветвления; ветки — шаги."""
    yaml_text = """
route_id: with_retry
source: {}
steps:
  - retry:
      max_attempts: 3
      processors:
        - http_call: { url: 'https://api.test' }
  - parallel:
      branches:
        a:
          - log: {}
        b:
          - log: {}
          - log: {}
"""
    r = mod.analyze_yaml(yaml_text, "retry.yaml")
    # retry + 1 processor + parallel + 3 шага веток = 6
    assert r.steps == 6
    # retry + parallel + 1 base = 3
    assert r.cyclomatic == 3


def test_choice_cyclomatic_is_exact_not_double_counted() -> None:
    """choice с 3 ветками: 1 (choice) + 2 (лишние ветки) + 1 base = 4 — без двойного счёта."""
    yaml_text = """
route_id: exact
source: {}
steps:
  - choice:
      when:
        - condition: a
          steps: []
        - condition: b
          steps: []
        - condition: c
          steps: []
"""
    r = mod.analyze_yaml(yaml_text, "exact.yaml")
    assert r.cyclomatic == 4


def test_switch_cases_and_default_are_counted() -> None:
    """switch: cases (dict веток) и default — вложенные шаги; switch — decision point."""
    yaml_text = """
route_id: with_switch
source: {}
steps:
  - switch:
      field: status
      cases:
        ok:
          - log: {}
        error:
          - log: {}
          - audit: { action: x }
      default:
        - log: {}
"""
    r = mod.analyze_yaml(yaml_text, "switch.yaml")
    # switch + 4 шага веток = 5
    assert r.steps == 5
    # base 1 + switch 1 + (2 cases - 1) = 3 (default отдельным decision не считается)
    assert r.cyclomatic == 3
    # switch → cases → шаг
    assert r.nesting == 2


def test_fallback_tap_variants_and_saga_parts_are_counted() -> None:
    """fallback_processors, tap_processors, variant_a/b, forward/compensate — вложенные шаги."""
    yaml_text = """
route_id: misc
source: {}
steps:
  - circuit_breaker:
      processors:
        - http_call: { url: 'https://api.test' }
      fallback_processors:
        - log: {}
  - wire_tap:
      tap_processors:
        - log: {}
  - ab_test:
      variant_a:
        - log: {}
      variant_b:
        - audit: { action: y }
  - saga:
      steps:
        - forward:
            call_function: { ref: m:a }
          compensate:
            call_function: { ref: m:b }
"""
    r = mod.analyze_yaml(yaml_text, "misc.yaml")
    # circuit_breaker+1+1 = 3; wire_tap+1 = 2; ab_test+2 = 3;
    # saga+forward+compensate = 3 (запись saga — контейнер, а не процессор)
    assert r.steps == 11
    # base 1 + circuit_breaker 1 + saga 1 + ab_test 1
    assert r.cyclomatic == 4


def test_saga_entry_is_a_container_not_a_step() -> None:
    """Запись ``{forward, compensate}`` сама шагом не считается — только её части.

    До правки гейт завышал число шагов на одну запись saga
    (``saga_with_compensation``: 8 процессоров → 11).
    """
    yaml_text = """
route_id: saga
source: {}
steps:
  - saga:
      name: s
      steps:
        - name: first
          forward: { log: {} }
        - name: second
          forward: { log: {} }
          compensate: { log: {} }
"""
    r = mod.analyze_yaml(yaml_text, "saga.yaml")
    assert r.steps == 4  # сам saga + 3 процессора (было 6)
    assert r.cyclomatic == 2  # base 1 + saga


def test_agent_constructs_and_feature_flag_branch_are_decisions() -> None:
    """agent_branch — как switch; agent_loop, feature_flag_branch — ветвления."""
    yaml_text = """
route_id: agents
source: {}
steps:
  - agent_branch:
      source_property: agent_result.structured.verdict
      branches:
        approve:
          - log: {}
          - log: {}
        reject:
          - log: {}
      default:
        - log: {}
  - agent_loop:
      processors:
        - log: {}
        - log: {}
  - feature_flag_branch:
      flag: new_pipeline
      processors:
        - log: {}
"""
    r = mod.analyze_yaml(yaml_text, "agents.yaml")
    assert r.steps == 10  # 3 контейнера + 7 процессоров
    # base 1 + agent_branch (1 + 1 лишняя ветка) + agent_loop + feature_flag_branch
    assert r.cyclomatic == 5


def test_multicast_list_of_lists_branches_are_counted() -> None:
    """multicast: branches — список списков шагов."""
    yaml_text = """
route_id: multi
source: {}
steps:
  - multicast:
      branches:
        - - log: {}
        - - log: {}
          - log: {}
"""
    r = mod.analyze_yaml(yaml_text, "multi.yaml")
    assert r.steps == 4
    assert r.cyclomatic == 2


def test_scalar_lists_are_not_steps() -> None:
    """Списки скаляров в параметрах шагов шагами не считаются."""
    yaml_text = """
route_id: scalars
source: {}
steps:
  - call_function:
      ref: m:f
      tags: [a, b, c]
      allowed_tools:
        - search
        - http
"""
    r = mod.analyze_yaml(yaml_text, "scalars.yaml")
    assert r.steps == 1
