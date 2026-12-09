"""Детерминированный mock-E2E бизнес-workflow'а СКБ (аудит 2026-11-20).

Обёртка над ``tools/checks/skb_mock_e2e.py``: скрипт поднимает mock внешнего
сервиса СКБ и приложение с реальным SKB-роутером, после чего прогоняет
workflow «создать заказ → получить id → дождаться результата → скачать
документ» и проверяет идемпотентность и recovery.

Скрипт запускается в ДОЧЕРНЕМ процессе (``sys.executable -m``):
uvicorn-in-thread оставляет спящие anyio/tenacity worker-потоки, которые на
CPython 3.14 недетерминированно роняли интерпретатор ПРИ ВЫХОДЕ (segfault
после успешного workflow, rc=139) — изоляция процесса защищает pytest-сессию;
сам скрипт выходит через os._exit с честным кодом.

Тест падает, если workflow не пройден, — то есть это блокирующая
проверка целостности бизнес-пути, а не «зелёный фон».
"""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = [pytest.mark.smoke, pytest.mark.integration]


class TestSkbMockE2E:
    """Бизнес-workflow СКБ на детерминированном mock'е."""

    def test_business_workflow_passes(self) -> None:
        """Полный workflow проходит: заказ → результат → документ."""
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "tools.checks.skb_mock_e2e"],
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            pytest.fail(
                f"skb_mock_e2e timeout 180s: stdout={exc.stdout!r} stderr={exc.stderr!r}"
            )
        assert proc.returncode == 0, (
            f"skb_mock_e2e exit {proc.returncode}:\n"
            f"--- stdout ---\n{proc.stdout[-2000:]}\n"
            f"--- stderr ---\n{proc.stderr[-2000:]}"
        )
        assert "Workflow пройден полностью" in proc.stdout
