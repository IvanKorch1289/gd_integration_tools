"""Регрессионные тесты для pre-prod гейта №1 «coverage ≥50%».

``coverage.xml`` собирает прогон тестов. В окружении без прогона (ночная
проверка) отчёта нет — гейт обязан пропуститься с причиной, а не падать на
отсутствующем файле.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "checks"))

import pre_prod_check  # noqa: E402


def test_gate_skips_with_reason_when_report_is_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Без ``coverage.xml`` — SKIP с причиной, не FAIL."""
    monkeypatch.setattr(pre_prod_check, "ROOT", tmp_path)

    result = pre_prod_check._check_coverage()

    assert result.skipped is True
    assert result.ok is True
    assert "coverage.xml" in result.skip_reason


def test_gate_runs_make_target_when_report_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """С ``coverage.xml`` гейт запускает штатную цель make."""
    (tmp_path / "coverage.xml").write_text("<coverage/>", encoding="utf-8")
    monkeypatch.setattr(pre_prod_check, "ROOT", tmp_path)
    calls: list[tuple[str, str]] = []

    def fake_make_target(name: str, target: str) -> pre_prod_check.CheckResult:
        calls.append((name, target))
        return pre_prod_check._check_optional(name, "")

    monkeypatch.setattr(pre_prod_check, "_check_make_target", fake_make_target)

    pre_prod_check._check_coverage()

    assert calls == [("coverage", "coverage-gate-fast")]


def test_cli_flags_are_declared_and_used() -> None:
    """Флаги скрипта согласованы с кодом и с тем, как его вызывает CI.

    Флаг, который объявлен, но нигде не читается, обещает то, чего не делает:
    так работал ``--skip-optional``, передававшийся ночным workflow. Флаг,
    переданный в CI, но не объявленный парсером, ломает вызов.
    """
    import ast
    import re

    source = Path(pre_prod_check.__file__).read_text(encoding="utf-8")
    declared: dict[str, str] = {}
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "add_argument" or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            if first.value.startswith("--"):
                declared[first.value] = first.value[2:].replace("-", "_")

    unused = sorted(
        flag
        for flag, dest in declared.items()
        if not re.search(rf"args\.{dest}\b", source)
    )
    assert not unused, f"флаги объявлены, но не читаются: {unused}"

    for workflow in sorted(
        (pre_prod_check.ROOT / ".github" / "workflows").glob("*.yml")
    ):
        for line in workflow.read_text(encoding="utf-8").splitlines():
            if "pre_prod_check.py" in line and "run:" in line:
                passed = set(re.findall(r"--[a-z][a-z-]*", line))
                unknown = sorted(passed - declared.keys())
                assert not unknown, f"{workflow.name}: необъявленные флаги {unknown}"
