#!/usr/bin/env python3
"""Живое приложение в CI: профиль dev_light без внешних сервисов и debug-режима.

Зачем
-----
В чистом checkout приложение не стартует: часть настроек не имеет значений
по умолчанию (ключи внешних API, учётные данные БД). ``tests/conftest.py``
подставляет фиктивные значения из ``PLACEHOLDER_ENV``; шагам workflow, которым
нужен работающий сервер (perf, ZAP, api-fuzz), нужен он же плюс процесс.
Готовность — ответ 200 на ``/health/live``.

Интерфейс
---------
    python tools/checks/ci_app.py start [--port 8000] [--state-dir КАТ]
    python tools/checks/ci_app.py stop [--port 8000] [--state-dir КАТ]
    python tools/checks/ci_app.py run [--port 8000] [--state-dir КАТ] -- <команда...>

``start`` поднимает приложение в фоне и завершается, когда оно готово;
``stop`` снимает его по pid-файлу. ``run`` поднимает приложение, выполняет
команду и в любом случае снимает приложение. Опции пишутся после подкоманды;
в ``run`` — до ``--``, иначе они уйдут в команду.

Файлы состояния именуются по порту (``ci_app-<порт>.pid``, ``ci_app-<порт>.log``)
и лежат в ``--state-dir`` (по умолчанию ``$RUNNER_TEMP``, иначе системный tmp):
экземпляры на разных портах одного хоста не видят чужие pid-файлы.

Exit-коды: 0 — успех; 1 — команда ``run`` вернула ошибку; 2 — приложение
не поднялось (или порт уже занят).
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
STARTUP_TIMEOUT = 180.0
STOP_TIMEOUT = 10.0

#: Значения, без которых настройки приложения не собираются. Те же, что в тестах;
#: фиктивные, сетевых обращений не вызывают.
PLACEHOLDER_ENV: dict[str, str] = {
    "DB_USERNAME": "test_user",
    "DB_PASSWORD": "test_password_1234",
    "DB_HOST": "localhost",
    "DB_PORT": "5432",
    "DB_NAME": "test_db",
    "MONGO_URI": "mongodb://test_user:***@localhost:27017/test",
    "MONGO_USERNAME": "test_user",
    "MONGO_PASSWORD": "test_password_1234",
    "MONGO_HOST": "localhost",
    "MONGO_PORT": "27017",
    "MONGO_NAME": "test_db",
    "VAULT_ENABLED": "false",
    "LITELLM_ENABLED": "false",
    "DADATA_API_KEY": "test_dadata_api_key_with_32_chars_xx",
    "SKB_API_KEY": "test_skb_api_key_with_32_chars_xxxxxx",
    "SEC_SECRET_KEY": "test_secure_secret_key_with_sufficient_length_xxxxx",
    "SEC_API_KEY": "test_secure_api_key_with_sufficient_length_xxxxxx",
}

#: Команда сервера — та же, что у ``manage.py run``.
SERVER_COMMAND: tuple[str, ...] = ("-m", "src.backend.main")


def default_state_dir() -> Path:
    """Каталог состояния: ``$RUNNER_TEMP`` раннера или системный tmp."""
    return Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir())


def _is_ready(port: int) -> bool:
    try:
        with urllib.request.urlopen(  # noqa: S310 — локальный http smoke-сервера
            f"http://{HOST}:{port}/health/live", timeout=2
        ) as response:
            return response.status == 200
    except OSError:
        return False


def _alive(pid: int) -> bool:
    """Жив ли процесс; дочерний зомби (завершился, ждёт ``wait``) — не жив."""
    try:
        return os.waitpid(pid, os.WNOHANG) == (0, 0)
    except OSError:
        # Не наш дочерний процесс (start и stop — разные процессы).
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True


def _spawn(
    port: int, state_dir: Path, command: Sequence[str]
) -> subprocess.Popen[bytes]:
    """Запустить сервер отдельной группой процессов; лог и pid — в ``state_dir``."""
    env = {
        **PLACEHOLDER_ENV,
        **os.environ,
        "APP_PROFILE": "dev_light",
        "APP_ENVIRONMENT": "development",
        "APP_HOST": HOST,
        "APP_PORT": str(port),
        # Без debug-режима профиля: uvicorn стартует без reload (лишние
        # процесс и наблюдатель над checkout), лог — уровня INFO.
        "APP_DEBUG_MODE": "false",
        # Профиль CI повторяет prod в том, что для webhooks задан секрет: без
        # него middleware подписи отвечает 503 на всех /webhooks/*, и сканеры
        # видят только ошибку конфигурации. Значение фиктивное.
        "SEC_WEBHOOK_SIGNATURE_SECRETS": '{"/webhooks/": "ci_placeholder_webhook_secret"}',
    }
    state_dir.mkdir(parents=True, exist_ok=True)
    with _log_path(state_dir, port).open("wb") as log:
        process = subprocess.Popen(  # noqa: S603 — sys.executable и фиксированные аргументы
            [sys.executable, *command],
            cwd=REPO_ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    _pid_path(state_dir, port).write_text(str(process.pid), encoding="utf-8")
    return process


def _pid_path(state_dir: Path, port: int) -> Path:
    """Pid-файл экземпляра на ``port``."""
    return state_dir / f"ci_app-{port}.pid"


def _log_path(state_dir: Path, port: int) -> Path:
    """Лог экземпляра на ``port``."""
    return state_dir / f"ci_app-{port}.log"


def _wait_ready(process: subprocess.Popen[bytes], port: int, timeout: float) -> bool:
    """Ждать 200 на ``/health/live``; ``False`` — процесс вышел или время вышло."""
    deadline = time.monotonic() + timeout
    while process.poll() is None and time.monotonic() < deadline:
        if _is_ready(port):
            return True
        time.sleep(1)
    return False


def _report_not_ready(state_dir: Path, port: int, timeout: float) -> None:
    print(f"ci_app: приложение не поднялось за {timeout:g} с. Последние строки лога:")
    log = _log_path(state_dir, port).read_text(encoding="utf-8", errors="replace")
    print("\n".join(log.splitlines()[-40:]))


def start(
    port: int,
    state_dir: Path,
    *,
    command: Sequence[str] = SERVER_COMMAND,
    timeout: float = STARTUP_TIMEOUT,
) -> int:
    """Поднять приложение в фоне и дождаться готовности; вернуть exit-код (0 или 2)."""
    if _is_ready(port):
        print(f"ci_app: порт {port} уже отвечает — приложение уже запущено?")
        return 2
    process = _spawn(port, state_dir, command)
    if _wait_ready(process, port, timeout):
        print(f"ci_app: приложение готово на {HOST}:{port} (pid {process.pid})")
        return 0
    stop(port, state_dir, process)
    _report_not_ready(state_dir, port, timeout)
    return 2


def stop(
    port: int, state_dir: Path, process: subprocess.Popen[bytes] | None = None
) -> int:
    """Снять приложение на ``port``: SIGTERM группе процессов, затем SIGKILL.

    ``process`` передаётся, когда приложение поднято этим же процессом (режим
    ``run``): завершение ждётся через ``wait``, иначе дочерний процесс остаётся
    zombie и выглядит живым. С ним pid берётся из процесса, а не из pid-файла.

    Отдельная команда ``stop`` доверяет pid-файлу: каталог состояния — один
    на job (в CI — ``$RUNNER_TEMP`` раннера). Если группе процессов нельзя
    отправить сигнал (файл устарел), он удаляется, ничего не снимается.
    """
    pid_path = _pid_path(state_dir, port)
    if process is not None:
        pid = process.pid
    elif pid_path.exists():
        try:
            pid = int(pid_path.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = 0
        if pid <= 1:
            # Повреждённый файл: 0 — группа самого stop, 1 — init.
            pid_path.unlink(missing_ok=True)
            return 0
    else:
        return 0
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError) as exc:
        # Группы нет либо она чужая: снимать нечего.
        pid_path.unlink(missing_ok=True)
        if process is not None:
            # Уже вышедший дочерний процесс забирается, не оставаясь zombie.
            process.poll()
        if isinstance(exc, PermissionError):
            print(f"ci_app: группа процессов {pid} недоступна, pid-файл удалён")
        return 0
    try:
        if process is not None:
            process.wait(timeout=STOP_TIMEOUT)
        else:
            deadline = time.monotonic() + STOP_TIMEOUT
            while time.monotonic() < deadline and _alive(pid):
                time.sleep(0.2)
    except subprocess.TimeoutExpired:
        pass
    if process is not None:
        running = process.poll() is None
    else:
        running = _alive(pid)
    if running:
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError, PermissionError:
            # Процесс завершился между проверкой и SIGKILL.
            pass
        if process is not None:
            try:
                process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                print(f"ci_app: процесс {pid} не завершился после SIGKILL")
    pid_path.unlink(missing_ok=True)
    print(f"ci_app: приложение остановлено (pid {pid})")
    return 0


def run(port: int, state_dir: Path, command: Sequence[str]) -> int:
    """Поднять приложение, выполнить команду, снять приложение."""
    if _is_ready(port):
        print(f"ci_app: порт {port} уже отвечает — приложение уже запущено?")
        return 2
    process = _spawn(port, state_dir, SERVER_COMMAND)
    try:
        if not _wait_ready(process, port, STARTUP_TIMEOUT):
            _report_not_ready(state_dir, port, STARTUP_TIMEOUT)
            return 2
        print(f"ci_app: приложение готово на {HOST}:{port} (pid {process.pid})")
        return subprocess.call(list(command), cwd=REPO_ROOT)  # noqa: S603 — команда шага workflow
    finally:
        stop(port, state_dir, process)


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    # Опция общая для подкоманд — родительский парсер без --help.
    state = argparse.ArgumentParser(add_help=False)
    state.add_argument(
        "--state-dir", type=Path, default=None, help="Каталог pid и лога"
    )
    start_parser = sub.add_parser(
        "start", parents=[state], help="поднять приложение и ждать готовности"
    )
    run_parser = sub.add_parser(
        "run", parents=[state], help="поднять, выполнить команду, снять"
    )
    stop_parser = sub.add_parser("stop", parents=[state], help="снять приложение")
    for parser_ in (start_parser, run_parser, stop_parser):
        parser_.add_argument("--port", type=int, default=8000, help="Порт приложения")
    run_parser.add_argument("command", nargs=argparse.REMAINDER, help="-- <команда>")
    args = parser.parse_args(argv)
    state_dir = args.state_dir or default_state_dir()
    if args.action == "start":
        return start(args.port, state_dir)
    if args.action == "stop":
        return stop(args.port, state_dir)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        run_parser.error("нужна команда после --")
    return run(args.port, state_dir, command)


if __name__ == "__main__":
    raise SystemExit(main())
