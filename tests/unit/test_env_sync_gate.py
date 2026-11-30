"""Гейт: unit-тесты не запускают синхронизацию окружения в подпроцессе.

Зачем
-----
``uv run`` перед командой синхронизирует окружение проекта: пересобирает
editable-установку проекта (пути в ``.venv``), при устаревшем lock-файле
переписывает ``uv.lock``, при холодном кэше ходит в сеть. Юнит-тест с таким
вызовом — побочный эффект на окружение разработчика.

Инцидент 2026-11-30: прогон unit-набора из отдельного worktree, где
``.venv`` — ссылка на общий venv, через ``make layers`` (→ ``uv run``)
переустановил editable основного venv на временный каталог worktree. В
обычном checkout тот же вызов невидим (переустанавливается тот же путь),
поэтому дефект долго оставался незаметным.

Что считается нарушением
------------------------
Первый аргумент вызова подпроцесса (``subprocess.run`` / ``Popen`` /
``check_call`` / ``check_output`` / ``call``, ``os.system``,
``create_subprocess_exec`` / ``create_subprocess_shell``) — команда,
начинающаяся с ``make`` (цель может содержать ``uv run``), ``uv run`` или
``uv sync``; в виде списка, кортежа или строки (``shell=True``). Прямой
вызов инструмента через ``sys.executable`` нарушением не является: ему
синхронизация не нужна. Сравнения списков команд в ``assert`` гейт не
затрагивает — это не вызовы подпроцесса.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

#: Каталог unit-тестов (сам гейт лежит в нём: tests/unit/test_env_sync_gate.py).
UNIT_ROOT: Path = Path(__file__).resolve().parent

#: Имена функций, порождающих процесс.
_PROCESS_FUNCS: frozenset[str] = frozenset(
    {
        "run",
        "Popen",
        "check_call",
        "check_output",
        "call",
        "system",
        "create_subprocess_exec",
        "create_subprocess_shell",
    }
)

#: Начала команд, синхронизирующих окружение.
_SYNC_PREFIXES: tuple[tuple[str, ...], ...] = (("make",), ("uv", "run"), ("uv", "sync"))


def _command_words(node: ast.expr) -> tuple[str, ...]:
    """Первые слова команды из первого аргумента вызова подпроцесса.

    Args:
        node: Первый позиционный аргумент вызова.

    Returns:
        До двух первых слов команды (пустой кортеж — аргумент не литерал).
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return tuple(node.value.split()[:2])
    if isinstance(node, ast.List | ast.Tuple) and node.elts:
        words: list[str] = []
        for element in node.elts[:2]:
            if not (
                isinstance(element, ast.Constant) and isinstance(element.value, str)
            ):
                break
            words.append(element.value)
        return tuple(words)
    return ()


def _syncs_environment(words: tuple[str, ...]) -> bool:
    """Начинается ли команда с ``make`` / ``uv run`` / ``uv sync``.

    Args:
        words: Первые слова команды.

    Returns:
        ``True``, если команда синхронизирует окружение.
    """
    return any(words[: len(prefix)] == prefix for prefix in _SYNC_PREFIXES)


def _display_path(path: Path) -> Path:
    """Путь для отчёта: относительно ``tests/unit``, если файл там лежит.

    Args:
        path: Путь к тестовому модулю.

    Returns:
        Относительный или исходный путь.
    """
    try:
        return path.relative_to(UNIT_ROOT)
    except ValueError:
        return path


def _violations(path: Path) -> Iterator[str]:
    """Найти в тестовом модуле вызовы подпроцесса с синхронизацией окружения.

    Args:
        path: Путь к тестовому модулю.

    Yields:
        Описание нарушения: ``файл:строка 'команда'``.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in _PROCESS_FUNCS:
            continue
        words = _command_words(node.args[0])
        if _syncs_environment(words):
            yield f"{_display_path(path)}:{node.lineno} {' '.join(words)!r}"


def test_unit_tests_do_not_sync_environment() -> None:
    """Ни один unit-тест не запускает make / uv run / uv sync в подпроцессе."""
    violations = [
        violation
        for path in sorted(UNIT_ROOT.rglob("*.py"))
        if "__pycache__" not in path.parts
        for violation in _violations(path)
    ]
    assert violations == [], (
        "unit-тест синхронизирует окружение проекта (побочный эффект на venv "
        "разработчика; вызывайте инструмент напрямую через sys.executable):\n"
        + "\n".join(violations)
    )


def test_gate_detects_sync_commands(tmp_path: Path) -> None:
    """Гейт находит make / uv run / uv sync и не реагирует на прямой вызов.

    Args:
        tmp_path: Временный каталог pytest.
    """
    module = tmp_path / "sample_test.py"
    module.write_text(
        "import subprocess, sys\n"
        "subprocess.run(['make', 'layers'])\n"  # нарушение, строка 2
        "subprocess.Popen(['uv', 'run', 'python', 'x.py'])\n"  # строка 3
        "subprocess.check_output('uv sync --all-extras', shell=True)\n"  # строка 4
        "subprocess.run([sys.executable, 'x.py'])\n"  # не нарушение
        "assert commands == [['uv', 'sync']]\n",  # сравнение, не вызов
        encoding="utf-8",
    )
    violations = list(_violations(module))
    assert [item.split(":")[1].split(" ")[0] for item in violations] == ["2", "3", "4"]
    assert all("sys.executable" not in item for item in violations)
