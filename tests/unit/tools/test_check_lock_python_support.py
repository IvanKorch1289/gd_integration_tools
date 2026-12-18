"""Тесты ``tools/checks/check_lock_python_support.py`` — без сети, fetch подменяется.

Гейт читает метаданные PyPI для каждой записи lock. Здесь проверяется
разбор lock (реестр против локальных источников), классификация пакетов по
``requires-python`` и exit-коды: несовместимый пакет — 1, недоступные
метаданные — 2 (fail-closed), все поддерживают — 0.
"""

from __future__ import annotations

import threading
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from tools.checks import check_lock_python_support as gate

pytestmark = pytest.mark.unit

LOCK = """\
version = 1
requires-python = ">=3.14,<3.15"

[[package]]
name = "fastapi"
version = "0.168.3"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "local-plugin"
version = "0.1.0"
source = { directory = "plugins/local" }

[[package]]
name = "gd-advanced-tools"
version = "0.20.0"
source = { editable = "." }
"""


def _fetch(mapping: dict[str, str]) -> gate.Fetch:
    """Fetch по таблице ``имя==версия``; незнакомый пакет — без requires-python."""
    return lambda name, version: mapping.get(f"{name}=={version}", "")


def _raising(error: Exception) -> gate.Fetch:
    """Fetch, всегда бросающий ошибку (метаданные недоступны)."""

    def inner(name: str, version: str) -> str:
        raise error

    return inner


def test_locked_packages_keep_only_registry_sources(tmp_path: Path) -> None:
    """Локальные источники (каталог, editable-проект) в проверку не попадают."""
    lock = tmp_path / "uv.lock"
    lock.write_text(LOCK, encoding="utf-8")

    assert gate.locked_packages(lock) == [("fastapi", "0.168.3")]


def test_unsupported_lists_only_incompatible_packages() -> None:
    """Несовместимый пакет попадает в отчёт с requires-python; остальные — нет."""
    packages = [
        ("fastapi", "0.168.3"),
        ("presidio-analyzer", "2.2.362"),
        ("no-metadata", "1.0.0"),
    ]
    fetch = _fetch(
        {"fastapi==0.168.3": ">=3.10", "presidio-analyzer==2.2.362": "<3.14,>=3.10"}
    )

    assert gate.unsupported(packages, "3.14.0", fetch) == [
        "presidio-analyzer 2.2.362 (requires-python <3.14,>=3.10)"
    ]


@pytest.mark.parametrize(
    ("requires_python", "target", "is_unsupported"),
    [
        (">=3.14,<3.15", "3.14.0", False),
        (">=3.11", "3.14.0", False),
        ("", "3.14.0", False),
        ("<3.14,>=3.10", "3.14.0", True),
        (">=3.15", "3.14.0", True),
        (">=3.10,<3.15", "3.14.0rc2", False),
    ],
)
def test_specifier_boundaries(
    requires_python: str, target: str, is_unsupported: bool
) -> None:
    """Границы: без requires-python — поддерживает; pre-release интерпретатор — по спецификатору."""
    fetch = _fetch({"pkg==1.0": requires_python})

    found = gate.unsupported([("pkg", "1.0")], target, fetch)

    assert bool(found) is is_unsupported


@pytest.mark.parametrize(
    ("fetch", "expected_code", "expected_line"),
    [
        (_fetch({"fastapi==0.168.3": ">=3.10"}), 0, "OK:"),
        (_fetch({"fastapi==0.168.3": "<3.14"}), 1, "ERROR: не поддерживает"),
        (_raising(OSError("pypi unavailable")), 2, "FAIL: метаданные PyPI недоступны"),
    ],
)
def test_run_exit_codes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fetch: gate.Fetch,
    expected_code: int,
    expected_line: str,
) -> None:
    """0 — все поддерживают, 1 — есть несовместимые, 2 — метаданные недоступны."""
    lock = tmp_path / "uv.lock"
    lock.write_text(LOCK, encoding="utf-8")

    code = gate.run(lock, "3.14.0", fetch)

    assert code == expected_code
    assert expected_line in capsys.readouterr().out


class _Response:
    """Ответ PyPI с фиксированным телом (контекстный менеджер, как у urlopen)."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def _patch_network(monkeypatch: pytest.MonkeyPatch, outcomes: list[object]) -> None:
    """Подменяет сеть: urlopen выдаёт ``outcomes`` по очереди (последний повторяется)."""
    queue = list(outcomes)

    def fake_urlopen(url: str, timeout: int) -> object:
        outcome = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(gate.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(gate.time, "sleep", lambda seconds: None)


def test_fetch_retries_network_error_then_returns_specifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Сетевая ошибка повторяется; ответ со второй попытки разбирается в спецификатор."""
    _patch_network(
        monkeypatch,
        [URLError("timeout"), _Response(b'{"info": {"requires_python": ">=3.10"}}')],
    )

    assert gate.fetch_requires_python("a", "1.0") == ">=3.10"


def test_fetch_returns_empty_when_not_declared(monkeypatch: pytest.MonkeyPatch) -> None:
    """Отсутствующий requires-python (null) — пустая строка, а не ошибка."""
    _patch_network(monkeypatch, [_Response(b'{"info": {"requires_python": null}}')])

    assert gate.fetch_requires_python("a", "1.0") == ""


@pytest.mark.parametrize(
    "outcome",
    [
        pytest.param(_Response(b"not json"), id="broken-json"),
        pytest.param(_Response(b'{"other": 1}'), id="no-info-field"),
        pytest.param(
            HTTPError("https://pypi.org", 404, "Not Found", None, None), id="http-404"
        ),
    ],
)
def test_fetch_treats_unusable_answer_as_unavailable(
    monkeypatch: pytest.MonkeyPatch, outcome: object
) -> None:
    """Битый JSON, отсутствие поля info, 404 — OSError (в run это exit 2), не падение."""
    _patch_network(monkeypatch, [outcome])

    with pytest.raises(OSError, match="a 1.0"):
        gate.fetch_requires_python("a", "1.0")


def test_unsupported_cancels_pending_requests_after_first_error() -> None:
    """После первой ошибки fetch очередь не дорабатывает: запросы не выходят за число воркеров."""
    release = threading.Event()
    calls: list[str] = []

    def fetch(name: str, version: str) -> str:
        calls.append(name)
        if name == "pkg-0":
            raise OSError("unavailable")
        release.wait(timeout=5)
        return ""

    try:
        with pytest.raises(OSError, match="unavailable"):
            gate.unsupported([(f"pkg-{i}", "1.0") for i in range(50)], "3.14.0", fetch)
        assert len(calls) <= gate.FETCH_WORKERS + 1
    finally:
        release.set()
