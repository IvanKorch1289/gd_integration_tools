"""Тесты ``tools/checks/check_lock_python_support.py`` — без сети, fetch подменяется.

Гейт читает метаданные PyPI для каждой записи lock. Здесь проверяется
разбор lock (реестр против локальных источников), классификация пакетов по
``requires-python`` и exit-коды: несовместимый пакет — 1, недоступные
метаданные — 2 (fail-closed), все поддерживают — 0.
"""

from __future__ import annotations

from pathlib import Path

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
