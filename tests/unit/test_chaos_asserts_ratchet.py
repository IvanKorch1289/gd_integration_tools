"""Рэтчет: в chaos-тестах assert не соединяет условия через ``or``.

Дизъюнкция внутри assert скрывает отсутствие результата: ``X or not X``
истинно всегда, а ``elapsed < 0 or elapsed >= 400`` пропускает неудачный
замер. Условия проверки записываются отдельными assert.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CHAOS_DIR = Path(__file__).resolve().parents[1] / "chaos"


def _disjunctive_asserts(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
        and isinstance(node.test, ast.BoolOp)
        and isinstance(node.test.op, ast.Or)
    ]


@pytest.mark.parametrize(
    "path", sorted(CHAOS_DIR.glob("*.py")), ids=lambda path: path.name
)
def test_no_disjunction_in_asserts(path: Path) -> None:
    assert _disjunctive_asserts(path) == [], f"{path.name}: assert с or"
