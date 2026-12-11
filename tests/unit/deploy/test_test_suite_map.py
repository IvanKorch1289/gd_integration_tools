"""Тесты гейта карты test-suites → workflow.

Проверяется ``tools/checks/check_test_suite_map.py`` — гейт, который не даёт
карте ``config/test_suites.yml`` разъехаться с реальностью:

* валидная карта репозитория → ноль нарушений (и exit 0 у CLI);
* пропущенный каталог ``tests/<subdir>/`` → нарушение (и non-zero exit);
* ``status: not_run`` без причины → нарушение (и non-zero exit);
* адрес выполнения, ссылающийся на несуществующий файл, → нарушение.

Карта и план групп читаются из репозитория, поэтому тесты проверяют
фактическое состояние дерева, а не замороженный снимок.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.checks.check_test_suite_map import (
    MAIN_RUNNER,
    check_map,
    discover_suites,
    load_map,
    runner_plan,
)

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
MAP_PATH: Path = PROJECT_ROOT / "config" / "test_suites.yml"
CHECKER_PATH: Path = PROJECT_ROOT / "tools" / "checks" / "check_test_suite_map.py"


@pytest.fixture(scope="module")
def plan() -> tuple[dict[str, str], set[str]]:
    """План групп основного раннера: (имя группы → путь, исключённые наборы)."""
    return runner_plan(PROJECT_ROOT / MAIN_RUNNER, PROJECT_ROOT)


@pytest.fixture
def map_data() -> dict[str, Any]:
    """Копия карты репозитория (для мутаций в отдельных тестах)."""
    return copy.deepcopy(load_map(MAP_PATH))


def _issues(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> list[str]:
    """Нарушения для изменённой карты."""
    planned, excluded = plan
    suites = discover_suites(PROJECT_ROOT / "tests")
    return check_map(map_data, suites, planned, excluded, PROJECT_ROOT)


def test_repo_map_has_no_violations(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> None:
    """Карта репозитория согласована с деревом tests/ и планом раннера."""
    assert _issues(map_data, plan) == []


def test_every_tests_directory_is_described() -> None:
    """Каждый каталог tests/<subdir>/ присутствует в карте."""
    entries = load_map(MAP_PATH)["suites"]
    suites = discover_suites(PROJECT_ROOT / "tests")
    assert suites - set(entries) == set()


def test_missing_suite_is_reported(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> None:
    """Пропущенный каталог → нарушение «не покрыт картой»."""
    del map_data["suites"]["tests/e2e"]
    issues = _issues(map_data, plan)
    assert any("tests/e2e" in issue and "не покрыт" in issue for issue in issues)


def test_not_run_without_reason_is_reported(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> None:
    """not_run без причины → нарушение."""
    # tests/smoke в базовой карте status=run — reason не проверяется;
    # мутация обязана перевести suite в not_run, чтобы детект был честным
    map_data["suites"]["tests/smoke"]["status"] = "not_run"
    map_data["suites"]["tests/smoke"]["reason"] = "   "
    issues = _issues(map_data, plan)
    assert any("tests/smoke" in issue and "причина" in issue for issue in issues)


def test_unknown_execution_file_is_reported(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> None:
    """Адрес выполнения на несуществующий файл → нарушение."""
    map_data["suites"]["tests/chaos"]["executions"][0]["file"] = (
        ".github/workflows/nope.yml"
    )
    issues = _issues(map_data, plan)
    assert any("tests/chaos" in issue and "nope.yml" in issue for issue in issues)


def test_run_without_execution_is_reported(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]]
) -> None:
    """run без адреса выполнения → нарушение."""
    map_data["suites"]["tests/core"]["executions"] = []
    issues = _issues(map_data, plan)
    assert any("tests/core" in issue and "executions" in issue for issue in issues)


def _write_map(tmp_path: Path, map_data: dict[str, Any]) -> Path:
    """Записать карту во временный файл."""
    path = tmp_path / "test_suites.yml"
    path.write_text(
        yaml.safe_dump(map_data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def _run_cli(map_path: Path) -> subprocess.CompletedProcess[str]:
    """Запустить гейт как CLI (код возврата — подлежащая проверке величина)."""
    return subprocess.run(  # noqa: S603 — фиксированная команда
        [sys.executable, str(CHECKER_PATH), "--map", str(map_path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_cli_accepts_valid_map(map_data: dict[str, Any], tmp_path: Path) -> None:
    """Валидная карта → exit 0."""
    proc = _run_cli(_write_map(tmp_path, map_data))
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_cli_rejects_missing_suite(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]], tmp_path: Path
) -> None:
    """Пропущенный каталог → non-zero exit."""
    del map_data["suites"]["tests/e2e"]
    proc = _run_cli(_write_map(tmp_path, map_data))
    assert proc.returncode != 0
    assert "tests/e2e" in proc.stderr


def test_cli_rejects_not_run_without_reason(
    map_data: dict[str, Any], plan: tuple[dict[str, str], set[str]], tmp_path: Path
) -> None:
    """not_run без причины → non-zero exit."""
    map_data["suites"]["tests/smoke"]["status"] = "not_run"
    map_data["suites"]["tests/smoke"]["reason"] = ""
    proc = _run_cli(_write_map(tmp_path, map_data))
    assert proc.returncode != 0
    assert "tests/smoke" in proc.stderr
