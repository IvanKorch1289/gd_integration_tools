"""Рэтчет: координаты спринтов/волн/циклов в комментариях и docstring не возвращаются.

История изменений живёт в git; комментарий и docstring описывают текущее поведение
кода (правило D281 в ``CLAUDE.md``). Тест считает «координаты процесса» — номера
спринтов, волн и циклов, ссылки на файл плана, метки волны — только в комментариях
и docstring. Строковые литералы (сообщения логов, OpenAPI-summary, тексты
предупреждений) не считаются: их правят отдельно, с прогоном тестов.

База рэтчета — 0: новое упоминание падает тестом. Убрать его можно, заменив
координату ссылкой на ADR, D-AUDIT, TD, дату или хеш коммита. При падении
выводятся файлы и строки.

Запуск: ``pytest tests/unit/test_history_marker_ratchet.py -q``.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import defaultdict
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Корни, где считаются координаты. deliverables/, migrations/ и protobuf/ —
# исторические артефакты и сгенерированный код, их не трогаем.
SCAN_ROOTS: tuple[str, ...] = (
    "src",
    "extensions",
    "routes",
    "testkit",
    "tools",
    "tests",
    "deploy",
)
EXCLUDED_PARTS: frozenset[str] = frozenset(
    {
        "migrations",
        "protobuf",
        "deliverables",
        "node_modules",
        ".venv",
        "__pycache__",
        "site-packages",
        "build",
        "dist",
    }
)

# Дорогой разбор (tokenize + ast) только для файлов, где есть хотя бы один кандидат.
_PREFILTER_RX = re.compile(
    r"(?i)sprint|\bcycles?\b|\bwaves?\b|wave:|спринт|волн[аыуое]\s|цикл|\b[SKM]\d+\s+[MW]\d|\bW\d{1,3}\b"
    r"|PLAN\.md|Roadmap\s+V|\bTask\s+\d|\bItem\s+\d|\bP[0-3]-\d|\bP[0-3]\s+#\d|\bM\d-#|K-OPS"
)

# Каждое правило — самостоятельная координата процесса.
_MARKER_RXS = tuple(
    re.compile(x)
    for x in (
        r"(?<![\w-])[Ss]prints?\s+S?\d",  # «Sprint 171», «sprint 3»
        r"(?<![\w-])[Cc]ycles?\s*[-/–]\s*\d|(?<![\w-])[Cc]ycles?\s+\d",  # «cycle-33», «Cycle 79»
        r"(?<![\w-])[Ww]aves?\s+(?:[A-Z](?:\.\d+)*\b|\d)",  # «Wave 2.1», «Wave S26»
        r"\[wave:[^\]]*\]|\bwave:[a-z0-9][\w\-/.]*",  # теги волны
        r"\b[Сс]принт\w*\s+\d|\b[Вв]олн[аыуое]\s+[-]?\d|\b[Цц]икл\w*\s+[-]?\d",  # «спринт 5», «волна 36»
        r"(?<![\w./-])\bS\d{1,3}\s+[KMW]\d{1,3}(?!\d)",  # «S64 W3», «S171 M16», «S85 W2»
        r"(?<![\w./-])\b[KM]\d{1,3}\s+W\d{1,3}(?![\dA-Za-z_])",  # «K3 W11», «M1 W17»
        r"(?<![\w./-])W\d{1,2}(?![\w])",  # одиночная «W23», «W5/W6/W8» (W001 — код линтера, не считается)
        r"(?i)\bPLAN\.md|Roadmap\s+V\d",  # ссылки на план и версии roadmap
        r"(?<![\w-])(?:Task\s+\d|Item\s+\d)",  # «Task 5», «Item 5» (не «Effective Java item 83»)
        r"(?<![\w-])P[0-3]-\d|(?<![\w-])P[0-3]\s+#\d",  # «P0-2», «P1-14», «P0 #5»
        r"(?<![\w-])M\d-#\d+|K-OPS",  # «M1-#9», «K-OPS-3»
    )
)

# Файлы, где координаты упомянуты как предмет или документация: этот тест (примеры
# правил), генератор ADR-wiki и тесты про отсутствующее имя файла плана.
_ALLOWLIST_FILES: frozenset[str] = frozenset(
    {
        "tests/unit/test_history_marker_ratchet.py",
        "tools/build_adr_wiki.py",
        "tests/unit/docs/test_adr_wiki_no_plan_ref.py",
        "tests/unit/docs/test_project_plan.py",
    }
)

# Верхняя граница: рэтчет уменьшается, рост — регресс. Обновляется только вниз.
BASELINE = 0


def _iter_python_files() -> list[Path]:
    files: list[Path] = []
    for root in SCAN_ROOTS:
        base = REPO_ROOT / root
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            if not EXCLUDED_PARTS.intersection(path.relative_to(REPO_ROOT).parts):
                files.append(path)
    return files


def _docstring_spans(tree: ast.AST) -> list[tuple[int, int]]:
    """Диапазоны строк docstring: (первая строка, последняя строка) для модуля, классов и функций."""
    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if (
            isinstance(
                node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
            )
            and node.body
        ):
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                spans.append((first.value.lineno, first.value.end_lineno))
    return spans


# Индекс правила «Task N / Item N»: номера шагов внутри ADR — ссылки на документ, не координаты.
_TASK_ITEM_RULE = 9


def _is_marker(text: str) -> bool:
    """Есть ли в строке комментария или docstring координата процесса."""
    for i, rx in enumerate(_MARKER_RXS):
        if i == _TASK_ITEM_RULE and "ADR-" in text:
            continue
        if rx.search(text):
            return True
    return False


def _count_in_file(path: Path) -> list[tuple[int, str]]:
    """Координаты процесса в комментариях и docstring одного файла: (строка, текст)."""
    try:
        source = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return []
    if not _PREFILTER_RX.search(source):
        return []
    if path.relative_to(REPO_ROOT).as_posix() in _ALLOWLIST_FILES:
        return []
    try:
        tree = ast.parse(source)
        doc_lines: set[int] = set()
        for a, b in _docstring_spans(tree):
            doc_lines.update(range(a, b + 1))
        targets: list[tuple[int, str]] = []
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                targets.append((tok.start[0], tok.string))
            elif tok.type == tokenize.STRING and tok.start[0] in doc_lines:
                offset = tok.start[0]
                for k, line in enumerate(tok.string.split("\n")):
                    targets.append((offset + k, line))
    except SyntaxError, tokenize.TokenError, ValueError:
        return []
    return [
        (lineno, text.strip()[:140]) for lineno, text in targets if _is_marker(text)
    ]


def _collect() -> dict[str, list[tuple[int, str]]]:
    result: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for path in _iter_python_files():
        hits = _count_in_file(path)
        if hits:
            result[path.relative_to(REPO_ROOT).as_posix()] = hits
    return result


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# Sprint 171: M5 middleware audit", True),
        ('"""Added in S64 W3."""', True),
        ("# see cycle-33 and Wave 2.1", True),
        ("# [wave:K3] label", True),
        ("# K3 W11: endpoint", True),
        ("# after W5 scaffold", True),
        ("# per PLAN.md V22 §5", True),
        ("# Task 5 of the migration", True),
        ("# (M1-#9) tracked", True),
        ("# ADR-0355: shim остаётся до миграции callers", False),
        ("# D-AUDIT-602: RCE fix, 2026-07-16", False),
        ('"""Cache domain primitives (ADR-0352)."""', False),
        ("# sprint health check без номера", False),
        ("# волны нагрузки не считаются", False),
    ],
)
def test_marker_rules(text: str, expected: bool) -> None:
    """Правила распознавания находят координаты и не трогают ссылки на документы."""
    assert _is_marker(text) is expected


@pytest.mark.unit
def test_history_markers_do_not_grow() -> None:
    """Число координат процесса в комментариях и docstring не превышает рэтчет."""
    found = _collect()
    total = sum(len(v) for v in found.values())
    if total <= BASELINE:
        return
    lines = [f"координат процесса: {total} > {BASELINE} (рэтчет). Упоминания:"]
    for name in sorted(found):
        for lineno, text in found[name]:
            lines.append(f"  {name}:{lineno}: {text}")
        if len(lines) > 60:
            break
    pytest.fail("\n".join(lines[:60]))
