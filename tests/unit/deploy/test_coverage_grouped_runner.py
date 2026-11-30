"""Контракт группового раннера coverage (``tools/run_coverage_grouped.sh``).

Раннер — источник правды о том, какие наборы тестов выполнялись в CI. Тесты
фиксируют свойства, от которых зависит честность отчёта
``coverage-groups.json``:

* падение одной группы не прячет остальные: каждая группа попадает в отчёт
  со своим статусом, код возврата агрегата — ненулевой;
* отчёт полон независимо от того, читает ли pytest унаследованный stdin
  (группы запускаются из цикла, чей stdin — канал плана);
* «пустой» прогон не считается покрытием: если частей покрытия нет, раннер
  завершается ненулевым кодом;
* ``--list-groups`` не запускает pytest.

Скрипт копируется во временное дерево с мини-раскладкой ``tests/``, вместо
интерпретатора подставляется фейк: ``-m pytest`` имитирует прогон группы (пишет
валидную часть coverage), остальное исполняет настоящий ``sys.executable``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
RUNNER_NAME: str = "run_coverage_grouped.sh"
RUNNER: Path = PROJECT_ROOT / "tools" / RUNNER_NAME

#: Мини-раскладка ``tests/`` временного дерева: каталог → тестовый модуль.
LAYOUT: tuple[tuple[str, str], ...] = (
    ("tests/alpha", "test_a.py"),
    ("tests/chaos", "test_d.py"),
    ("tests/unit/beta", "test_b.py"),
    ("tests/unit", "test_c.py"),
)

FAKE_PYTHON: str = """\
#!/usr/bin/env bash
# Фейковый интерпретатор: `-m pytest` имитирует прогон группы, остальное
# исполняет настоящий интерпретатор.
REAL={real}
# Под внешним pytest-cov (--cov) каждый подпроцесс получает COV_CORE_* и
# .pth-хук pytest-cov включает в нём свой трассировщик: «прогон» фейка
# измерялся чужим coverage, часть не записывалась, а combine отвечал
# «No data to combine» — тест был красным ровно в CI-режиме (--cov + xdist).
# Перехват снимается: фейк пишет свою часть покрытия сам. COVERAGE_RCFILE —
# тоже: с ним внутренние coverage-процессы берут конфиг проекта (source = src).
unset COV_CORE_SOURCE COV_CORE_CONFIG COV_CORE_DATAFILE
unset COVERAGE_PROCESS_START COVERAGE_PROCESS_CONFIG COVERAGE_RCFILE
if [[ "${{1:-}}" == "-m" && "${{2:-}}" == "pytest" ]]; then
    echo "$COVERAGE_FILE" >> "$CALLS_LOG"
    # Старый отчёт о статусе дожил до старта первой группы — раннер обязан
    # удалить его до запуска.
    [[ -e "$STATUS_OUT" ]] && touch "$STALE_LOG"
    cat > /dev/null  # имитация теста, читающего унаследованный stdin (fd 0)
    if [[ -z "${{FAKE_SKIP_COVERAGE:-}}" ]]; then
        "$REAL" -c 'import os, coverage; c = coverage.Coverage(data_file=os.environ["COVERAGE_FILE"]); c.start(); import sample_mod; c.stop(); c.save()'
    fi
    if [[ -n "$FAKE_FAIL_GROUP" && "$(basename "$COVERAGE_FILE")" == *"$FAKE_FAIL_GROUP" ]]; then
        exit 1
    fi
    exit 0
fi
exec "$REAL" "$@"
"""


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Any]:
    """Временное дерево: копия раннера, мини-раскладка tests/, фейковый интерпретатор."""
    (tmp_path / "tools").mkdir()
    shutil.copy2(RUNNER, tmp_path / "tools" / RUNNER_NAME)
    # Модуль, который «измеряет» фейковый прогон: без собственных данных
    # coverage xml отвечает «No data to report».
    (tmp_path / "sample_mod.py").write_text("VALUE: int = 1\n", encoding="utf-8")
    for suite, module in LAYOUT:
        (tmp_path / suite).mkdir(parents=True, exist_ok=True)
        (tmp_path / suite / module).write_text(
            "def test_placeholder() -> None:\n    pass\n", encoding="utf-8"
        )
    fake = tmp_path / "fake-python.sh"
    fake.write_text(FAKE_PYTHON.format(real=sys.executable), encoding="utf-8")
    fake.chmod(0o755)
    calls_log = tmp_path / "calls.log"
    return {
        "root": tmp_path,
        "runner": tmp_path / "tools" / RUNNER_NAME,
        "xml": tmp_path / "coverage.xml",
        "status": tmp_path / "status" / "coverage-groups.json",
        "env": {
            "PYTHON": str(fake),
            "COVERAGE_DIR": str(tmp_path / "parts"),
            "STATUS_OUT": str(tmp_path / "status" / "coverage-groups.json"),
            "CALLS_LOG": str(calls_log),
            "STALE_LOG": str(tmp_path / "stale-status-present"),
        },
    }


def _clean_env() -> dict[str, str]:
    """Окружение без унаследованных переменных внешнего pytest/coverage-прогона.

    Сам тест выполняется внутри группы внешнего раннера, который задаёт для
    pytest ``COVERAGE_FILE=<файл данных группы>``; pytest-cov добавляет
    ``COV_CORE_*`` и ``COVERAGE_RCFILE``. Внутренний раннер наследовал их, и
    его ``coverage combine`` отвечал «No data to combine» — тест был красным
    ровно в условиях CI (найдено полным прогоном исправленным раннером;
    без ``COVERAGE_FILE`` тот же тест под ``--cov`` зелёный). Данные внешней
    группы при этом не изменялись (проверено мутацией: файл-заглушка по
    пути ``COVERAGE_FILE`` оставлен как был).

    Returns:
        Копия окружения процесса без переменных coverage и pytest.
    """
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("COVERAGE_", "COV_CORE_", "PYTEST_"))
    }


def _run(
    repo: dict[str, Any], *extra: str, **env: str
) -> tuple[int, dict[str, Any] | None, str]:
    """Запустить раннер во временном дереве.

    Returns:
        Кортеж ``(код возврата, отчёт о статусе или None, объединённый вывод)``.
    """
    proc = subprocess.run(  # noqa: S603 — фиксированная команда
        ["bash", str(repo["runner"]), "--out", str(repo["xml"]), *extra],
        cwd=repo["root"],
        env={**_clean_env(), **repo["env"], **env},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    status: dict[str, Any] | None = None
    if repo["status"].is_file():
        status = json.loads(repo["status"].read_text(encoding="utf-8"))
    return proc.returncode, status, proc.stdout + proc.stderr


def _statuses(status: dict[str, Any]) -> dict[str, str]:
    """Имя группы → статус."""
    return {group["name"]: group["status"] for group in status["groups"]}


def test_failed_group_does_not_hide_the_rest(repo: dict[str, Any]) -> None:
    """Упавшая группа помечена failed, остальные всё равно выполнены, агрегат красный."""
    code, status, output = _run(repo, FAKE_FAIL_GROUP="unit_beta")
    assert status is not None, output
    assert _statuses(status) == {
        "top_alpha": "passed",
        "unit_beta": "failed",
        "unit_root_files": "passed",
    }
    failed = next(g for g in status["groups"] if g["name"] == "unit_beta")
    assert failed["exit_code"] == 1
    assert code == 1, output
    calls = Path(repo["env"]["CALLS_LOG"]).read_text(encoding="utf-8").splitlines()
    assert [line.rsplit(".", 1)[-1] for line in calls] == [
        "top_alpha",
        "unit_beta",
        "unit_root_files",
    ]


def test_report_is_complete_when_pytest_reads_stdin(repo: dict[str, Any]) -> None:
    """Все группы в отчёте, даже если pytest читает унаследованный stdin.

    Регрессия: группа запускалась из цикла ``while read … < <(plan_groups)``,
    и pytest, читающий fd 0, съедал оставшиеся строки плана — группы молча
    выпадали из отчёта (воспроизведение: 2 группы из 48).
    """
    code, status, output = _run(repo)
    assert status is not None, output
    assert _statuses(status) == {
        "top_alpha": "passed",
        "unit_beta": "passed",
        "unit_root_files": "passed",
    }
    assert status["summary"]["groups"] == 3
    assert status["summary"]["failed"] == 0
    assert code == 0, output
    assert repo["xml"].is_file(), output


def test_excluded_suites_are_reported_as_not_run(repo: dict[str, Any]) -> None:
    """Исключённый набор виден в отчёте как not_run, а не исчезает."""
    code, status, output = _run(repo)
    assert status is not None, output
    # excluded — статический список исключённых наборов самого раннера
    # (единственный источник правды), а не наблюдение по дереву.
    excluded = status["excluded"]
    assert {entry["status"] for entry in excluded} == {"not_run"}
    assert "tests/chaos" in {entry["path"] for entry in excluded}
    assert status["summary"]["not_run"] == len(excluded)


def test_missing_coverage_parts_fail_closed(repo: dict[str, Any]) -> None:
    """Нет частей покрытия → отчёт записан, код возврата ненулевой."""
    code, status, output = _run(repo, FAKE_SKIP_COVERAGE="1")
    assert status is not None, output
    assert status["coverage_combine_exit_code"] == 1
    assert code == 1, output
    assert not repo["xml"].exists()


def test_list_groups_runs_no_pytest(repo: dict[str, Any]) -> None:
    """Режим --list-groups выдаёт план и не вызывает pytest."""
    code, _, output = _run(repo, "--list-groups")
    assert code == 0, output
    assert not Path(repo["env"]["CALLS_LOG"]).exists(), output
    planned = [line for line in output.splitlines() if line.startswith("planned\t")]
    assert [line.split("\t")[1] for line in planned] == [
        "top_alpha",
        "unit_beta",
        "unit_root_files",
    ]
    assert "excluded\ttests/chaos" in output.splitlines()


def test_stale_status_is_removed_before_first_group(repo: dict[str, Any]) -> None:
    """Отчёт прошлого запуска удаляется до старта первой группы.

    Прерванный прогон (kill, таймаут job'а) не оставляет старый
    ``coverage-groups.json``, выглядящий свежим: consumer'ы (manifest
    готовности, загрузка артефакта с ``if: always()``) прочитали бы его как
    результат текущего запуска. Фейк отмечает, если файл существует на
    момент запуска группы.

    Args:
        repo: Временное дерево.
    """
    repo["status"].parent.mkdir(parents=True)
    repo["status"].write_text(
        '{"summary": {"groups": 1, "failed": 0}}', encoding="utf-8"
    )
    code, status, output = _run(repo)
    assert code == 0, output
    assert not Path(repo["env"]["STALE_LOG"]).exists(), (
        "старый отчёт о статусе дожил до запуска первой группы"
    )
    assert status is not None and status["summary"]["groups"] == 3
