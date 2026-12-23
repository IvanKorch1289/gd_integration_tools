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
