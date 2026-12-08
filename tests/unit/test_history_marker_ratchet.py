"""Рэтчет: координаты спринтов/волн/циклов в комментариях и docstring не возвращаются.

История изменений живёт в git; комментарий и docstring описывают текущее поведение
кода (правило D281 в ``CLAUDE.md``). Тест считает «координаты процесса» — номера
спринтов, волн и циклов, ссылки на файл плана, метки волны, идентификаторы
находок вида ``S-30``/``S-L7-5``/``W-3``/``M-1``, метки ``ITER N`` — только в
комментариях и docstring (включая docstrings-атрибуты). Строковые литералы
(сообщения логов, OpenAPI-summary, тексты предупреждений) не считаются: их
правят отдельно, с прогоном тестов.

Два набора правил:

* базовый — для всего дерева (включая ``tests/``);
* строгий (дефисные идентификаторы находок, Wave-метки с буквами, ``ITER N``,
  «раунд N», «№» после спринт/волна/цикл) — только для кода вне ``tests/``:
  в тестах координаты — самоссылочные якоря регрессий, их чистка — отдельная
  волна.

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
# Строгие правила не действуют в tests/ (см. docstring модуля).
STRICT_SKIP_PARTS: frozenset[str] = frozenset({"tests"})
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
    r"|\b[SMW]-L?\d{1,3}\b|\bITER\s+\d|раунд|№\s*\d"
)

# Каждое правило — самостоятельная координата процесса. Индексы строгих правил
# перечислены в _STRICT_RULE_IDX (действуют вне tests/).
_MARKER_RXS = tuple(
    re.compile(x)
    for x in (
        r"(?<![\w-])[Ss]prints?\s+S?\d",  # «Sprint 171», «sprint 3»
        r"(?<![\w-])[Cc]ycles?\s*[-/–]\s*\d|(?<![\w-])[Cc]ycles?\s+\d",  # «cycle-33», «Cycle 79»
        r"(?<![\w-])[Ww]aves?\s+(?:[A-Z]+(?:-?[\d.]+)*[a-z]*|\d)",  # «Wave 2.1», «Wave S26», «Wave R1.2a»
        r"\[wave:[^\]]*\]|\bwave:[a-z0-9][\w\-/.]*",  # теги волны
        r"\b[Сс]принт\w*\s+[-]?№?\s*\d|\b[Вв]олн[аыуое]\s+[-]?№?\s*\d|\b[Цц]икл\w*\s+[-]?№?\s*\d",  # «спринт 5», «волна 36», «спринт №5»
        r"(?<![\w./-])\bS\d{1,3}\s+[KMW]\d{1,3}(?!\d)",  # «S64 W3», «S171 M16», «S85 W2»
        r"(?<![\w./-])\b[KM]\d{1,3}\s+W\d{1,3}(?![\dA-Za-z_])",  # «K3 W11», «M1 W17»
        r"(?<![\w./-])W\d{1,2}(?![\w])",  # одиночная «W23», «W5/W6/W8» (W001 — код линтера, не считается)
        r"(?i)\bPLAN\.md|Roadmap\s+V\d",  # ссылки на план и версии roadmap
        r"(?<![\w-])(?:Task\s+\d|Item\s+\d)",  # «Task 5», «Item 5» (не «Effective Java item 83»)
        r"(?<![\w-])P[0-3]-\d|(?<![\w-])P[0-3]\s+#\d",  # «P0-2», «P1-14», «P0 #5»
        r"(?<![\w-])M\d-#\d+|K-OPS",  # «M1-#9», «K-OPS-3»
        # ── строгие правила (вне tests/) ──
        r"(?<![\w./-])[SW]-L?\d{1,3}(?:-\d{1,3})?(?![\w-])",  # «S-30», «S-L7-5», «W-3» (идентификаторы находок)
        r"(?<![\w./-])M-\d{1,3}(?![\w-])",  # «M-1», «M-9»
        r"\bpre-[Ww]ave\s+\d|\b[Рр]аунд\w*\s+[-]?№?\s*\d",  # «pre-Wave 9», «раунд 2»
        r"\bITER\s+\d",  # «ITER 15»
    )
)

# Индексы правил из _MARKER_RXS, действующие только вне tests/.
_STRICT_RULE_IDX: frozenset[int] = frozenset({12, 13, 14, 15})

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
    """Диапазоны строк строковых-выражений: docstrings модулей, классов, функций и атрибутов."""
    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            spans.append((node.value.lineno, node.value.end_lineno))
    return spans


# Индекс правила «Task N / Item N»: номера шагов внутри ADR — ссылки на документ, не координаты.
_TASK_ITEM_RULE = 9


def _is_marker(text: str, strict: bool = True) -> bool:
    """Есть ли в строке комментария или docstring координата процесса."""
    for i, rx in enumerate(_MARKER_RXS):
        if i in _STRICT_RULE_IDX and not strict:
            continue
        if i == _TASK_ITEM_RULE and "ADR-" in text:
            continue
        if rx.search(text):
            return True
    return False


def _count_in_file(path: Path) -> tuple[list[tuple[int, str]], str | None]:
    """Координаты процесса в комментариях и docstring одного файла: (попадания, ошибка разбора)."""
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [], f"read: {exc}"
    if not _PREFILTER_RX.search(source):
        return [], None
    rel = path.relative_to(REPO_ROOT).as_posix()
    if rel in _ALLOWLIST_FILES:
        return [], None
    strict = not (STRICT_SKIP_PARTS & set(path.relative_to(REPO_ROOT).parts))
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
    except (SyntaxError, tokenize.TokenError, ValueError) as exc:
        return [], f"parse: {exc}"
    return (
        [
            (lineno, text.strip()[:140])
            for lineno, text in targets
            if _is_marker(text, strict)
        ],
        None,
    )


def _collect() -> tuple[dict[str, list[tuple[int, str]]], list[str]]:
    result: dict[str, list[tuple[int, str]]] = defaultdict(list)
    errors: list[str] = []
    for path in _iter_python_files():
        hits, error = _count_in_file(path)
        if error:
            errors.append(f"{path.relative_to(REPO_ROOT)}: {error}")
        if hits:
            result[path.relative_to(REPO_ROOT).as_posix()] = hits
    return result, errors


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
        # строгие правила
        ("# (S-30, Q18): allowlist-валидация", True),
        ("# S-L7-5: inject W3C TraceContext", True),
        ("# W-3: cost telemetry — sensitive", True),
        ("# M-1 dedup: skip revalidation", True),
        ("подготовка (pre-Wave 9)", True),
        ("по решению (grilling, раунд 2)", True),
        ("# ITER 15: DSL-2 fix", True),
        ("использовать connection pool (Wave R2)", True),
        ("К5 (Wave K5/docs-tenants-caps)", True),
        ("Wave OP-3 / ADR-0296", True),
        ("в Wave R1.2a-импл", True),
        # не координаты
        ("# ADR-0355: shim остаётся до миграции callers", False),
        ("# D-AUDIT-602: RCE fix, 2026-07-16", False),
        ('"""Cache domain primitives (ADR-0352)."""', False),
        ("# sprint health check без номера", False),
        ("# волны нагрузки не считаются", False),
        ("# W001 — код линтера ruff", False),
        ("# КД №12345/2024 — номер документа", False),
        ("# приоритет №2 в списке", False),
    ],
)
def test_marker_rules(text: str, expected: bool) -> None:
    """Правила распознавания находят координаты и не трогают ссылки на документы."""
    assert _is_marker(text, strict=True) is expected


@pytest.mark.unit
def test_strict_rules_relaxed_for_tests() -> None:
    """В tests/ действуют только базовые правила: координаты-якоря регрессий разрешены."""
    assert _is_marker("# S-30: allowlist", strict=False) is False
    assert _is_marker("# Sprint 5 anchor", strict=False) is True


@pytest.mark.unit
def test_history_markers_do_not_grow() -> None:
    """Число координат процесса в комментариях и docstring не превышает рэтчет."""
    found, errors = _collect()
    if errors:
        lines = ["файлы не разобраны (SyntaxError/TokenError недопустимы):", *errors]
        pytest.fail("\n".join(lines[:40]))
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
