"""Гейт изоляции окружения процесса между unit-тестами.

Полный перемешанный прогон с диагностическим плагином (2026-11-30, seed 202)
нашёл 12 тестов, которые оставляют изменённым ``os.environ`` даже после всех
teardown. Типовая схема: фикстура делает ``monkeypatch.delenv`` по
отсутствующему ключу (такая операция не запоминается), а тест пишет в
``os.environ`` напрямую. Поэтому первый пишущий тест класса оставляет своё
значение навсегда: ``test_profile_focused`` — ``APP_PROFILE=prod``, чем
объясняется кластер «prod-значения настроек» и падения подпроцессов гейта
pollution-пар.

Защита живёт в ``tests/unit/conftest.py``: окружение восстанавливается
после каждого теста, а тест-загрязнитель получает явную ошибку. Здесь
проверяются сами помощники и сквозное поведение через подпроцесс.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit.conftest import (
    ENV_LEAK_ALLOWLIST,
    ENV_LIBRARY_OWNED_KEYS,
    env_leaks,
    restore_environ,
)

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]


def test_env_leaks_reports_added_removed_and_changed() -> None:
    """Помощник видит добавленные, удалённые и изменённые ключи."""
    before = {"A": "1", "B": "2", "C": "3"}
    after = {"A": "1", "B": "changed", "D": "new"}
    assert env_leaks(before, after) == ["B", "C", "D"]


def test_env_leaks_ignores_allowlist_and_identical() -> None:
    """Служебные ключи не считаются утечкой; идентичные окружения — пусто."""
    assert ENV_LEAK_ALLOWLIST >= {"PYTEST_CURRENT_TEST"}
    before = {"PYTEST_CURRENT_TEST": "a", "X": "1"}
    after = {"PYTEST_CURRENT_TEST": "b", "X": "1"}
    assert env_leaks(before, after) == []


def test_env_leaks_ignores_library_owned_keys() -> None:
    """Ключи, выставляемые самими библиотеками при импорте, — не утечка.

    Полный обычный прогон с первой версией защиты дал 32 ложные ошибки на
    ``KMP_INIT_AT_FORK``, ``KMP_DUPLICATE_LIB_OK`` (Intel OpenMP / torch),
    ``TORCHINDUCTOR_CACHE_DIR`` (torch) и ``MPLBACKEND`` (matplotlib): их
    выставляет нативное расширение при первом импорте, а не тест.
    """
    assert ENV_LIBRARY_OWNED_KEYS >= {
        "_RJEM_MALLOC_CONF",
        "KMP_DUPLICATE_LIB_OK",
        "KMP_INIT_AT_FORK",
        "TORCHINDUCTOR_CACHE_DIR",
        "MPLBACKEND",
    }
    assert not ENV_LIBRARY_OWNED_KEYS & ENV_LEAK_ALLOWLIST
    before = {"X": "1"}
    after = {"X": "1", "KMP_DUPLICATE_LIB_OK": "TRUE", "MPLBACKEND": "Agg"}
    assert env_leaks(before, after) == []


def test_restore_environ_keeps_library_owned_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ключи библиотек восстановлением не трогаются: библиотека выставила их для себя."""
    monkeypatch.setenv("GD_ENV_RESTORE_PROBE", "original")
    snapshot = dict(os.environ)
    for key in ENV_LIBRARY_OWNED_KEYS:
        os.environ.pop(key, None)
    os.environ["GD_ENV_RESTORE_PROBE"] = "changed-by-test"
    os.environ["TORCHINDUCTOR_CACHE_DIR"] = "/tmp/owned-by-torch"
    try:
        restore_environ(snapshot)
        assert os.environ.get("GD_ENV_RESTORE_PROBE") == "original"
        assert os.environ.get("TORCHINDUCTOR_CACHE_DIR") == "/tmp/owned-by-torch"
    finally:
        for key in ENV_LIBRARY_OWNED_KEYS:
            os.environ.pop(key, None)
        for key, value in snapshot.items():
            os.environ[key] = value


def test_restore_environ_returns_to_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    """Восстановление возвращает ровно снимок: удаляет лишнее, возвращает прежнее."""
    monkeypatch.setenv("GD_ENV_RESTORE_PROBE", "original")
    snapshot = dict(os.environ)
    os.environ["GD_ENV_RESTORE_PROBE"] = "changed-by-test"
    os.environ["GD_ENV_RESTORE_EXTRA"] = "extra"
    restore_environ(snapshot)
    assert os.environ.get("GD_ENV_RESTORE_PROBE") == "original"
    assert "GD_ENV_RESTORE_EXTRA" not in os.environ


def test_leaking_test_is_flagged_and_victim_stays_clean(tmp_path: Path) -> None:
    """Сквозная проверка: загрязнитель получает ошибку, жертва проходит.

    Во временном модуле фиксированный порядок: первый тест пишет в
    ``os.environ`` напрямую, второй проверяет, что ключа нет. Запускается
    отдельный pytest с ``tests/unit/conftest.py`` в роли плагина.

    Args:
        tmp_path: Временный каталог pytest.
    """
    module = tmp_path / "test_env_leak_sample.py"
    module.write_text(
        "import os\n"
        "def test_a_leaks():\n"
        "    os.environ['GD_ENV_LEAK_PROBE'] = 'leaked'\n"
        "def test_b_victim():\n"
        "    assert 'GD_ENV_LEAK_PROBE' not in os.environ\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    proc = subprocess.run(  # noqa: S603 — фиксированная команда
        [
            sys.executable,
            "-m",
            "pytest",
            str(module),
            "-q",
            "-p",
            "tests.unit.conftest",
            "-p",
            "no:randomly",
            "-p",
            "no:cacheprovider",
            "--rootdir",
            str(PROJECT_ROOT),
            "-k",
            "test_a_leaks or test_b_victim",
        ],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    output = proc.stdout + proc.stderr
    assert "GD_ENV_LEAK_PROBE" in output, output[-2000:]
    assert "test_b_victim" not in {
        line.split("::")[-1].split(" ")[0]
        for line in output.splitlines()
        if line.startswith(("FAILED", "ERROR"))
    }, f"жертва не должна падать из-за чужой утечки:\n{output[-2000:]}"
    assert any(
        line.startswith("ERROR") and "test_a_leaks" in line
        for line in output.splitlines()
    ), f"загрязнитель обязан получить ошибку:\n{output[-2000:]}"
