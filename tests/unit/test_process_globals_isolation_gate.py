"""Гейт изоляции process-global состояния между unit-тестами.

Диагностика полного единого прогона ``tests/unit`` (2026-11-30, плагин с
transition-логом) нашла: тест, останавливающий ``PluginResourceMonitor``,
оставлял включённым ``tracemalloc`` — состояние всего процесса. Та же
чисто-Python работа, тяжёлая по аллокациям, стоила основному потоку после
него ~8 с вместо ~0,45 с CPU (18x), и ``tools/check_layers`` не укладывался
в таймаут 300 с. Воспроизводилось только в одном процессе: под xdist файлы
распределены по воркерам, и загрязнитель с жертвой не встречаются.

Защита живёт в ``tests/unit/conftest.py`` (``ProcessGlobals`` +
``_restore_process_globals``): состояние восстанавливается после каждого
теста, загрязнитель получает явную ошибку. Здесь проверяются сами помощники
и сквозное поведение через подпроцесс.
"""

from __future__ import annotations

import dataclasses
import gc
import os
import subprocess
import sys
import tracemalloc
from pathlib import Path

import pytest

from tests.unit.conftest import ProcessGlobals

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]


def test_leaks_reports_changed_fields_only() -> None:
    """Утечка — имена только изменившихся параметров; снимок с самим собой — пусто."""
    before = ProcessGlobals.capture()
    after = dataclasses.replace(before, gc_threshold=(1, 1, 1), switch_interval=0.5)
    assert before.leaks(after) == ["gc_threshold", "switch_interval"]
    assert before.leaks(before) == []


def test_restore_returns_to_snapshot() -> None:
    """Восстановление возвращает ровно снимок: пороги GC, режим GC, tracemalloc, GIL-интервал."""
    snapshot = ProcessGlobals.capture()
    try:
        gc.set_threshold(7, 7, 7)
        gc.disable()
        tracemalloc.start()
        sys.setswitchinterval(0.123)
        assert snapshot.leaks(ProcessGlobals.capture()), (
            "проба обязана менять состояние"
        )
        snapshot.restore()
        assert ProcessGlobals.capture() == snapshot
    finally:
        snapshot.restore()


def test_tracemalloc_leak_is_flagged_and_victim_stays_clean(tmp_path: Path) -> None:
    """Сквозная проверка: загрязнитель получает ошибку, жертва проходит.

    Во временном модуле фиксированный порядок: первый тест включает
    ``tracemalloc``, второй проверяет, что трассировка выключена. Запускается
    отдельный pytest с ``tests/unit/conftest.py`` в роли плагина.

    Args:
        tmp_path: Временный каталог pytest.
    """
    module = tmp_path / "test_process_globals_leak_sample.py"
    module.write_text(
        "import tracemalloc\n"
        "def test_a_leaks():\n"
        "    tracemalloc.start()\n"
        "def test_b_victim():\n"
        "    assert not tracemalloc.is_tracing()\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    # Иначе дочерний pytest стартует с включённой трассировкой и проба теряет смысл.
    env.pop("PYTHONTRACEMALLOC", None)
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
    # ASCII-фрагмент сообщения защиты (не зависит от локали дочернего процесса).
    assert ": tracemalloc" in output, output[-2000:]
    assert "test_b_victim" not in {
        line.split("::")[-1].split(" ")[0]
        for line in output.splitlines()
        if line.startswith(("FAILED", "ERROR"))
    }, f"жертва не должна падать из-за чужой утечки:\n{output[-2000:]}"
    assert any(
        line.startswith("ERROR") and "test_a_leaks" in line
        for line in output.splitlines()
    ), f"загрязнитель обязан получить ошибку:\n{output[-2000:]}"
