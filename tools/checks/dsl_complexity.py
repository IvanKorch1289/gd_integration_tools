"""DSL complexity budget gate (S10 K3 W2, DSL-1.3).

Анализирует DSL YAML routes и валидирует, что:

* cyclomatic complexity ≤ ``MAX_CYCLOMATIC`` (default 50);
* maximum nesting depth ≤ ``MAX_NESTING`` (default 5);
* steps count ≤ ``MAX_STEPS`` (default 50).

Cyclomatic complexity считается как 1 + число decision points:
``choice``, ``switch``, ``do_try``, ``retry``, ``parallel``/``fork_join``/
``multicast``, ``saga``, ``loop``/``for_each``, ``circuit_breaker``/``timeout``,
``ab_test``, ``agent_branch``, ``agent_loop``, ``feature_flag_branch`` — каждое
разветвление даёт 1, многоветочные (``choice``/``switch``/``agent_branch``)
ещё по 1 за каждую ветку сверх первой. Запись saga (``{forward, compensate}``)
— контейнер: шагами считаются её ``forward``/``compensate``.

Имена конструкций и параметров с вложенными шагами взяты из сигнатур
``RouteBuilder`` (аннотации ``list[BaseProcessor]``, ``dict[str, list[...]]``,
``list[list[...]]``) — тех же, по которым YAML-loader определяет вложенные
списки процессоров (``src/backend/dsl/yaml_loader/build.py``).

Запуск:

.. code-block:: bash

    python tools/checks/dsl_complexity.py routes/
    python tools/checks/dsl_complexity.py routes/my_route/main.dsl.yaml --json
    python tools/checks/dsl_complexity.py routes/ --max-cyclomatic 30 --strict
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

__all__ = (
    "MAX_CYCLOMATIC",
    "MAX_NESTING",
    "MAX_STEPS",
    "ComplexityReport",
    "analyze_yaml",
    "main",
)

MAX_CYCLOMATIC = 50
MAX_NESTING = 5
MAX_STEPS = 50

# Параметры шагов, значением которых идёт список вложенных шагов. Имена — из
# сигнатур RouteBuilder с аннотацией ``list[BaseProcessor]``: тот же источник,
# по которому YAML-loader находит вложенные списки
# (``src/backend/dsl/yaml_loader/build.py::_nested_param_kinds``).
# ``when`` сюда не входит: это список веток (словарей), а не шагов.
_NESTED_STEP_LIST_KEYS: frozenset[str] = frozenset(
    {
        "steps",
        "processors",
        "try_processors",
        "catch_processors",
        "finally_processors",
        "fallback_processors",
        "tap_processors",
        "request_info_processors",
        "variant_a",
        "variant_b",
        "otherwise",
    }
)
# Параметры, значением которых идёт один вложенный шаг (saga).
_NESTED_STEP_SINGLE_KEYS: frozenset[str] = frozenset({"forward", "compensate"})
# Шаг → его параметры-контейнеры веток: ``dict[str, list[BaseProcessor]]``
# (parallel/fork_join: branches; switch: cases, default; agent_branch:
# branches, default) и ``list[list[BaseProcessor]]`` (multicast: branches).
_NESTED_STEP_MAP_KEYS: dict[str, tuple[str, ...]] = {
    "parallel": ("branches",),
    "fork_join": ("branches",),
    "multicast": ("branches",),
    "switch": ("cases", "default"),
    "agent_branch": ("branches", "default"),
}
# Конструкции, открывающие ветку (decision point).
_BRANCHING_KEYS: frozenset[str] = frozenset(
    {
        "choice",
        "do_try",
        "retry",
        "parallel",
        "fork_join",
        "multicast",
        "saga",
        "loop",
        "for_each",
        "switch",
        "circuit_breaker",
        "timeout",
        "ab_test",
        "agent_branch",
        "agent_loop",
        "feature_flag_branch",
    }
)
# Конструкции «одна из веток»: по 1 за каждую ветку сверх первой
# (``cases`` у switch, ``branches`` у agent_branch).
_CASE_MAP_KEYS: dict[str, str] = {"switch": "cases", "agent_branch": "branches"}
# Ключи, открывающие новый уровень вложенности: разветвления, контейнеры веток
# и списки вложенных шагов. Корневой ``steps`` маршрута уровнем не считается.
_NESTING_KEYS: frozenset[str] = frozenset(
    (_NESTED_STEP_LIST_KEYS - {"steps"})
    | _NESTED_STEP_SINGLE_KEYS
    | _BRANCHING_KEYS
    | {"branches", "cases", "when"}
)


@dataclass(slots=True)
class ComplexityReport:
    """Метрики complexity на один файл."""

    path: str
    cyclomatic: int
    nesting: int
    steps: int
    violations: list[str]

    @property
    def ok(self) -> bool:
        return not self.violations


def _is_step(value: Any) -> bool:
    """Спецификация шага: имя (str) либо ``{method: params}`` / словарь параметров."""
    return isinstance(value, (str, dict))


def _is_saga_entry(value: Any) -> bool:
    """Запись шага saga ``{name, forward, compensate}`` — контейнер, а не процессор.

    Шагами считаются её ``forward``/``compensate`` (``_NESTED_STEP_SINGLE_KEYS``).
    """
    return isinstance(value, dict) and ("forward" in value or "compensate" in value)


def _count_branch(value: Any) -> int:
    """Шаги одной ветки: список шагов, список списков либо один шаг."""
    if isinstance(value, list):
        inner_lists = [item for item in value if isinstance(item, list)]
        if inner_lists:
            return sum(
                sum(1 for step in branch if _is_step(step)) for branch in inner_lists
            )
        return sum(1 for step in value if _is_step(step))
    return 1 if _is_step(value) else 0


def _count_steps(node: Any) -> int:
    """Считает общее число вложенных шагов (спецификаций процессоров)."""
    if isinstance(node, dict):
        total = 0
        for key, value in node.items():
            if key in _NESTED_STEP_LIST_KEYS and isinstance(value, list):
                total += sum(
                    1 for step in value if _is_step(step) and not _is_saga_entry(step)
                )
            elif key in _NESTED_STEP_SINGLE_KEYS:
                total += _count_branch(value)
            elif key in _NESTED_STEP_MAP_KEYS and isinstance(value, dict):
                for container in _NESTED_STEP_MAP_KEYS[key]:
                    if container in value:
                        branches = value[container]
                        if isinstance(branches, dict):
                            total += sum(_count_branch(b) for b in branches.values())
                        else:
                            total += _count_branch(branches)
            total += _count_steps(value)
        return total
    if isinstance(node, list):
        return sum(_count_steps(item) for item in node)
    return 0


def _count_cyclomatic(node: Any) -> int:
    """Считает decision points (branching keys).

    Многоветочные конструкции дают 1 за саму конструкцию и по 1 за каждую
    ветку сверх первой: ``choice`` — по ``when``, ``switch`` — по ``cases``,
    ``agent_branch`` — по ``branches``.
    """
    score = 0
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _BRANCHING_KEYS:
                score += 1
                if key == "choice" and isinstance(value, dict):
                    cases = value.get("when")
                    if isinstance(cases, list):
                        score += max(0, len(cases) - 1)
                cases_key = _CASE_MAP_KEYS.get(key)
                if cases_key and isinstance(value, dict):
                    cases = value.get(cases_key)
                    if isinstance(cases, dict):
                        score += max(0, len(cases) - 1)
            score += _count_cyclomatic(value)
    elif isinstance(node, list):
        for item in node:
            score += _count_cyclomatic(item)
    return score


def _max_nesting(node: Any, depth: int = 0) -> int:
    """Считает max nesting depth."""
    if isinstance(node, dict):
        best = depth
        for key, value in node.items():
            new_depth = depth + 1 if key in _NESTING_KEYS else depth
            best = max(best, _max_nesting(value, new_depth))
        return best
    if isinstance(node, list):
        return max((_max_nesting(item, depth) for item in node), default=depth)
    return depth


def analyze_yaml(
    yaml_text: str,
    path: str = "<string>",
    *,
    max_cyclomatic: int = MAX_CYCLOMATIC,
    max_nesting: int = MAX_NESTING,
    max_steps: int = MAX_STEPS,
) -> ComplexityReport:
    """Парсит YAML и считает complexity-метрики."""
    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        return ComplexityReport(
            path=path,
            cyclomatic=0,
            nesting=0,
            steps=0,
            violations=[f"yaml-syntax: {exc}"],
        )

    cyclomatic = 1 + _count_cyclomatic(data)
    nesting = _max_nesting(data)
    steps = _count_steps(data)

    violations: list[str] = []
    if cyclomatic > max_cyclomatic:
        violations.append(f"cyclomatic={cyclomatic} > {max_cyclomatic}")
    if nesting > max_nesting:
        violations.append(f"nesting={nesting} > {max_nesting}")
    if steps > max_steps:
        violations.append(f"steps={steps} > {max_steps}")

    return ComplexityReport(
        path=path,
        cyclomatic=cyclomatic,
        nesting=nesting,
        steps=steps,
        violations=violations,
    )


def _iter_yaml_files(paths: list[Path]):
    for p in paths:
        if p.is_dir():
            yield from sorted(list(p.rglob("*.yaml")) + list(p.rglob("*.yml")))
        elif p.is_file() and p.suffix in {".yaml", ".yml"}:
            yield p


def main(argv: list[str] | None = None) -> int:
    """CLI entry-point."""
    parser = argparse.ArgumentParser(description="DSL complexity gate (S10 K3 W2)")
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--max-cyclomatic", type=int, default=MAX_CYCLOMATIC)
    parser.add_argument("--max-nesting", type=int, default=MAX_NESTING)
    parser.add_argument("--max-steps", type=int, default=MAX_STEPS)
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument(
        "--strict", action="store_true", help="exit code 1 если есть violations"
    )
    args = parser.parse_args(argv)

    reports: list[ComplexityReport] = []
    for yaml_file in _iter_yaml_files(args.paths):
        report = analyze_yaml(
            yaml_file.read_text(encoding="utf-8"),
            path=str(yaml_file),
            max_cyclomatic=args.max_cyclomatic,
            max_nesting=args.max_nesting,
            max_steps=args.max_steps,
        )
        reports.append(report)

    bad = [r for r in reports if not r.ok]

    if args.json:
        print(
            json.dumps(
                {
                    "total": len(reports),
                    "violations": len(bad),
                    "reports": [asdict(r) for r in reports],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        for r in reports:
            mark = "OK" if r.ok else "FAIL"
            print(
                f"[{mark}] {r.path}: cyclomatic={r.cyclomatic} "
                f"nesting={r.nesting} steps={r.steps}"
            )
            for v in r.violations:
                print(f"  - {v}")
        print(f"\nTotal: {len(reports)} files, {len(bad)} violations")

    if args.strict and bad:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
