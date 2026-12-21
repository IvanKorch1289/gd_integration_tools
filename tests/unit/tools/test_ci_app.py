"""Тесты ``tools/checks/ci_app.py`` — запуск «приложения» на подменном сервере.

Подменный сервер — ``http.server`` в отдельном процессе: отвечает 200 на
``/health/live``. Проверяются ожидание готовности, отказ при занятом порту,
снятие процесса по pid-файлу (в том числе двух экземпляров на разных портах),
код команды в режиме ``run`` и fail-fast, когда сервер так и не стал готов.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from tools.checks import ci_app

pytestmark = pytest.mark.unit

READY_SERVER = (
    "import http.server, sys\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def do_GET(self):\n"
    "        self.send_response(200 if self.path == '/health/live' else 404)\n"
    "        self.end_headers()\n"
    "    def log_message(self, *a):\n"
    "        pass\n"
    "http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()\n"
)
SILENT_SERVER = "import time\ntime.sleep(60)\n"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_start_waits_for_readiness(tmp_path: Path) -> None:
    """start возвращает 0 только после ответа /health/live и оставляет pid-файл."""
    port = _free_port()
    try:
        code = ci_app.start(
            port, tmp_path, command=["-c", READY_SERVER, str(port)], timeout=20
        )

        assert code == 0
        assert ci_app._is_ready(port)
        assert ci_app._pid_path(tmp_path, port).exists()
    finally:
        ci_app.stop(port, tmp_path)


def test_start_refuses_busy_port(tmp_path: Path) -> None:
    """Порт уже отвечает — «готовность» могла бы подтвердить чужой сервер; это ошибка."""
    port = _free_port()
    try:
        ci_app.start(
            port, tmp_path, command=["-c", READY_SERVER, str(port)], timeout=20
        )

        assert (
            ci_app.start(port, tmp_path, command=["-c", READY_SERVER, str(port)]) == 2
        )
    finally:
        ci_app.stop(port, tmp_path)


def test_start_fails_when_server_never_ready(tmp_path: Path) -> None:
    """Сервер без /health/live — exit 2, процесс снят, pid-файл удалён."""
    port = _free_port()
    try:
        code = ci_app.start(port, tmp_path, command=["-c", SILENT_SERVER], timeout=2)
    finally:
        ci_app.stop(port, tmp_path)

    assert code == 2
    assert not ci_app._pid_path(tmp_path, port).exists()


def test_stop_terminates_started_server(tmp_path: Path) -> None:
    """stop снимает процесс, оставленный start в другом вызове (по pid-файлу)."""
    port = _free_port()
    ci_app.start(port, tmp_path, command=["-c", READY_SERVER, str(port)], timeout=20)

    assert ci_app.stop(port, tmp_path) == 0
    assert not ci_app._is_ready(port)
    assert not ci_app._pid_path(tmp_path, port).exists()


def test_stop_without_pid_file_is_noop(tmp_path: Path) -> None:
    """stop без запущенного приложения — 0, без ошибок."""
    assert ci_app.stop(8000, tmp_path) == 0


def test_stop_survives_server_exit_before_kill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Сервер завершился между проверкой «жив» и SIGKILL — stop не падает."""
    port = 8000
    ci_app._pid_path(tmp_path, port).write_text(str(2**22 + 1), encoding="utf-8")
    signals: list[int] = []

    def fake_killpg(pid: int, sig: int) -> None:
        signals.append(sig)
        if sig == signal.SIGKILL:
            raise ProcessLookupError

    monkeypatch.setattr(ci_app.os, "killpg", fake_killpg)
    monkeypatch.setattr(ci_app, "_alive", lambda pid: True)
    monkeypatch.setattr(ci_app, "STOP_TIMEOUT", 0.01)

    assert ci_app.stop(port, tmp_path) == 0
    assert signals == [signal.SIGTERM, signal.SIGKILL]
    assert not ci_app._pid_path(tmp_path, port).exists()


@pytest.mark.parametrize("stale_pid", ["not-a-number", "0", "1", "-5"])
def test_stop_removes_invalid_pid_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale_pid: str
) -> None:
    """Недопустимый pid-файл — 0, файл удалён, сигналы не отправляются.

    ``killpg(0)`` адресовал бы группу самого ``stop``: шаг CI снял бы сам себя.
    """
    port = 8000
    ci_app._pid_path(tmp_path, port).write_text(stale_pid, encoding="utf-8")
    signals: list[int] = []
    monkeypatch.setattr(ci_app.os, "killpg", lambda pid, sig: signals.append(sig))

    assert ci_app.stop(port, tmp_path) == 0
    assert signals == []
    assert not ci_app._pid_path(tmp_path, port).exists()


def test_stop_does_not_touch_unreachable_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Pid-файл указывает на чужую группу процессов — файл удалён, никто не тронут."""

    def foreign_killpg(pid: int, sig: int) -> None:
        raise PermissionError

    port = 8000
    ci_app._pid_path(tmp_path, port).write_text(str(2**22 + 1), encoding="utf-8")
    monkeypatch.setattr(ci_app.os, "killpg", foreign_killpg)

    assert ci_app.stop(port, tmp_path) == 0
    assert not ci_app._pid_path(tmp_path, port).exists()
    assert "недоступна" in capsys.readouterr().out


def test_stop_reaps_exited_child_when_group_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Дочерний процесс вышел, группы нет: stop забирает его, не оставляя zombie."""

    def gone_killpg(pid: int, sig: int) -> None:
        raise ProcessLookupError

    child = subprocess.Popen([sys.executable, "-c", "pass"])
    # Дождаться выхода, не забирая процесс: WNOWAIT оставляет его zombie.
    os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
    assert child.returncode is None
    monkeypatch.setattr(ci_app.os, "killpg", gone_killpg)

    assert ci_app.stop(8000, tmp_path, child) == 0
    assert child.returncode == 0


def test_run_stops_own_process_without_pid_file(tmp_path: Path) -> None:
    """run снимает свой процесс, даже если pid-файл удалён во время команды."""
    port = _free_port()
    pid_file = str(ci_app._pid_path(tmp_path, port))
    command = [sys.executable, "-c", f"import os; os.remove({pid_file!r})"]
    original = ci_app.SERVER_COMMAND
    ci_app.SERVER_COMMAND = ("-c", READY_SERVER, str(port))
    try:
        assert ci_app.run(port, tmp_path, command) == 0
    finally:
        ci_app.SERVER_COMMAND = original
        ci_app.stop(port, tmp_path)

    assert not ci_app._is_ready(port)


def test_instances_on_different_ports_do_not_interfere(tmp_path: Path) -> None:
    """stop одного экземпляра не трогает другой: pid-файлы именуются по порту."""
    first = _free_port()
    second = _free_port()
    while second == first:
        second = _free_port()
    try:
        for port in (first, second):
            assert (
                ci_app.start(
                    port, tmp_path, command=["-c", READY_SERVER, str(port)], timeout=20
                )
                == 0
            )

        assert ci_app.stop(first, tmp_path) == 0
        assert not ci_app._is_ready(first)
        assert ci_app._is_ready(second)
        assert not ci_app._pid_path(tmp_path, first).exists()
        assert ci_app._pid_path(tmp_path, second).exists()
    finally:
        ci_app.stop(first, tmp_path)
        ci_app.stop(second, tmp_path)


def test_run_returns_command_exit_code(tmp_path: Path) -> None:
    """run возвращает код команды как есть; после команды «приложение» снято."""
    port = _free_port()
    command = [sys.executable, "-c", "raise SystemExit(7)"]
    original = ci_app.SERVER_COMMAND
    ci_app.SERVER_COMMAND = ("-c", READY_SERVER, str(port))
    try:
        assert ci_app.run(port, tmp_path, command) == 7
    finally:
        ci_app.SERVER_COMMAND = original
        ci_app.stop(port, tmp_path)

    assert not ci_app._is_ready(port)


def test_cli_accepts_options_after_subcommand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Опции — у подкоманды; в run они не попадают в команду за ``--``."""
    calls: list[tuple[object, ...]] = []

    def fake_run(port: int, state_dir: Path, command: Sequence[str]) -> int:
        calls.append(("run", port, state_dir, tuple(command)))
        return 0

    def fake_stop(port: int, state_dir: Path, process: None = None) -> int:
        calls.append(("stop", port, state_dir))
        return 0

    monkeypatch.setattr(ci_app, "run", fake_run)
    monkeypatch.setattr(ci_app, "stop", fake_stop)

    code = ci_app.main(
        [
            "run",
            "--port",
            "8123",
            "--state-dir",
            str(tmp_path),
            "--",
            "k6",
            "run",
            "-e",
            "A=1",
        ]
    )

    assert ci_app.main(["stop", "--port", "8123", "--state-dir", str(tmp_path)]) == 0
    assert code == 0
    assert calls == [
        ("run", 8123, tmp_path, ("k6", "run", "-e", "A=1")),
        ("stop", 8123, tmp_path),
    ]


def test_placeholder_env_is_shared_with_tests() -> None:
    """Набор фиктивных значений один: tests/conftest.py импортирует PLACEHOLDER_ENV."""
    conftest = Path(__file__).resolve().parents[3] / "tests" / "conftest.py"
    source = conftest.read_text(encoding="utf-8")

    assert "from tools.checks.ci_app import PLACEHOLDER_ENV" in source
    assert ci_app.PLACEHOLDER_ENV["VAULT_ENABLED"] == "false"
