"""Регресс-тест: help CLI устойчив к ANSI-подсветке (CI-окружение).

Контекст (CI run 45599302313, группа tests/unit/tools): в GitHub Actions
задана переменная ``GITHUB_ACTIONS``, и typer включает принудительный
терминал (``typer/rich_utils.py``: ``FORCE_TERMINAL=True``). Тогда rich
печатает ANSI-последовательности даже в pipe (защита «dumb-терминала»
опирается на ``TERM`` дочернего процесса, а в CI он не задан), а
ReprHighlighter разбивает имя флага на отдельные styled-спаны
(``--update-ratchet`` → ``-``/``-update``/``-ratchet``). Литеральной
подстроки ``--update-ratchet`` в выводе НЕТ — 17 тестов группы падали
именно на этом (а локально ``TERM=dumb`` → цвета нет → тесты проходили).

Тест воспроизводит CI-условие (GITHUB_ACTIONS=true, TERM не задан) и
доказывает, что после снятия ANSI точное имя флага в help присутствует.
Сеть не требуется.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.testkit.assertions import strip_ansi

_ROOT = Path(__file__).resolve().parents[3]

# CLI, в help которого есть флаг из списка CI-падений.
_CLI = "tools/check_coverage_gate.py"
_FLAG = "--update-ratchet"


def _ci_env() -> dict[str, str]:
    """Окружение дочернего процесса, эмулирующее CI GitHub Actions.

    Returns:
        Копия окружения с ``GITHUB_ACTIONS``/``CI`` и без ``TERM``
        (в CI дочерний процесс запускался без ``TERM``).
    """
    env = dict(os.environ)
    env["GITHUB_ACTIONS"] = "true"
    env["CI"] = "true"
    env.pop("TERM", None)
    return env


def test_subprocess_help_keeps_exact_flag_under_ci_env() -> None:
    """В CI-подобном окружении точное имя флага есть в help (после снятия ANSI)."""
    result = subprocess.run(
        [sys.executable, _CLI, "main", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        cwd=str(_ROOT),
        env=_ci_env(),
    )
    assert result.returncode == 0, f"stderr: {result.stderr[:500]}"
    # ANSI реально есть — иначе тест ничего не проверяет (вакуумный).
    assert "\x1b[" in result.stdout, (
        "Ожидались ANSI-последовательности в help (CI-режим rich). "
        "Если их нет — условие CI не воспроизведено, тест недействителен."
    )
    assert _FLAG in strip_ansi(result.stdout), (
        f"Флаг {_FLAG} отсутствует в help даже без ANSI. Got: {result.stdout[:500]}"
    )


def test_cli_runner_help_keeps_exact_flag_with_forced_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Внутри процесса (CliRunner) принудительный терминал — флаг тоже виден."""
    import typer.rich_utils

    # CI-эмуляция: rich вынужден печатать ANSI (иначе проверка неактивна).
    monkeypatch.setattr(typer.rich_utils, "FORCE_TERMINAL", True)
    # Защита rich «dumb-терминал» опирается на TERM — в CI он не задан.
    monkeypatch.delenv("TERM", raising=False)

    from typer.testing import CliRunner

    from tools.check_coverage_gate import app

    result = CliRunner().invoke(app, ["main", "--help"])
    assert result.exit_code == 0
    assert "\x1b[" in result.stdout, (
        "Ожидались ANSI-последовательности в help (CI-режим rich). "
        "Если их нет — условие CI не воспроизведено, тест недействителен."
    )
    assert _FLAG in strip_ansi(result.stdout), (
        f"Флаг {_FLAG} отсутствует в help даже без ANSI. Got: {result.stdout[:500]}"
    )


def test_strip_ansi_restores_split_flag_name() -> None:
    """Помощник склеивает флаг, разбитый rich на styled-спаны."""
    styled = "\x1b[1m-\x1b[0m\x1b[1m-update\x1b[0m\x1b[1m-ratchet\x1b[0m"
    assert _FLAG not in styled
    assert strip_ansi(styled) == _FLAG
