"""Тесты tools/api_fuzz_runner.py."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

API_FUZZ_PATH = Path("tools/api_fuzz_runner.py")
ALLOWLIST_PATH = Path("tools/checks/schemathesis_allowlist.json")


def _import_api_fuzz():
    """Подгрузить tools/api_fuzz_runner.py через importlib."""
    spec = importlib.util.spec_from_file_location("_api_fuzz_test", API_FUZZ_PATH)
    if spec is None or spec.loader is None:
        raise ImportError("Не удалось загрузить api_fuzz_runner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_api_fuzz_runner_exists() -> None:
    """tools/api_fuzz_runner.py существует."""
    assert API_FUZZ_PATH.exists()


def test_allowlist_loadable() -> None:
    """tools/checks/schemathesis_allowlist.json существует и валиден."""
    assert ALLOWLIST_PATH.exists()
    data = json.loads(ALLOWLIST_PATH.read_text())
    assert "version" in data
    assert "violations" in data
    assert isinstance(data["violations"], list)


def test_help_runs() -> None:
    """python tools/api_fuzz_runner.py --help возвращает exit 0."""
    import subprocess

    result = subprocess.run(
        [sys.executable, str(API_FUZZ_PATH), "--help"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0
    assert "--openapi" in result.stdout
    assert "--strict" in result.stdout
    assert "--allowlist" in result.stdout


_RUN_REPORT_WITH_FAILURE = json.dumps(
    {
        "exit_code": 1,
        "failures": [
            {
                "type": "JsonSchemaError",
                "code": "ST108",
                "title": "Response violates schema",
                "operations": ["POST /api/v1/thing", "GET /api/v1/other"],
            }
        ],
    }
)
_RUN_REPORT_CLEAN = json.dumps({"exit_code": 0, "failures": []})


def _main_with(
    monkeypatch, tmp_path: Path, rc: int, run_report: str | None, *, strict: bool
) -> int:
    """``main()`` с подменённым schemathesis: код выхода и JSON-отчёт (или его отсутствие)."""
    m = _import_api_fuzz()
    report = tmp_path / "schemathesis-report.json"
    if run_report is not None:
        (tmp_path / "schemathesis-report-run.json").write_text(run_report)
    monkeypatch.setattr(m, "_run_schemathesis", lambda args, path: (rc, "", ""))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "api_fuzz_runner.py",
            "--openapi",
            "http://127.0.0.1/openapi.json",
            "--report",
            str(report),
            "--allowlist",
            str(tmp_path / "allowlist.json"),
            *(["--strict"] if strict else []),
        ],
    )
    monkeypatch.delenv("FEATURE_SCHEMATHESIS_GATE_ENABLED", raising=False)
    return m.main()


def test_run_report_failure_fails_in_strict_mode(monkeypatch, tmp_path: Path) -> None:
    """Нарушение из JSON-отчёта schemathesis — exit 1 в strict-режиме.

    Дефект: разбор консольного вывода не находил нарушения schemathesis 4.x —
    гейт был зелёным при exit code 1.
    """
    assert (
        _main_with(monkeypatch, tmp_path, 1, _RUN_REPORT_WITH_FAILURE, strict=True) == 1
    )
    report = json.loads((tmp_path / "schemathesis-report.json").read_text())
    assert report["violations_total"] == 2
    assert report["violations"][0] == {
        "check": "ST108",
        "title": "Response violates schema",
        "endpoint": "POST /api/v1/thing",
    }


def test_exit_code_one_without_report_is_error(monkeypatch, tmp_path: Path) -> None:
    """Код выхода 1 без разобранного отчёта — ошибка (2), а не «нарушений нет»."""
    assert _main_with(monkeypatch, tmp_path, 1, None, strict=True) == 2
    assert _main_with(monkeypatch, tmp_path, 1, _RUN_REPORT_CLEAN, strict=True) == 2


def test_clean_run_passes(monkeypatch, tmp_path: Path) -> None:
    """Код выхода 0 и пустой отчёт — exit 0."""
    assert _main_with(monkeypatch, tmp_path, 0, _RUN_REPORT_CLEAN, strict=True) == 0
    # Нарушения в отчёте при коде 0 — тоже несоответствие.
    assert (
        _main_with(monkeypatch, tmp_path, 0, _RUN_REPORT_WITH_FAILURE, strict=True) == 2
    )


def test_allowlisted_violation_passes(monkeypatch, tmp_path: Path) -> None:
    """Allowlist гасит только совпадение check и endpoint, а не число записей."""
    (tmp_path / "allowlist.json").write_text(
        json.dumps(
            {
                "version": "1",
                "violations": [{"check": "ST108", "endpoint": "POST /api/v1/thing"}],
            }
        )
    )
    # Вторая операция того же нарушения не в allowlist — гейт красный.
    assert (
        _main_with(monkeypatch, tmp_path, 1, _RUN_REPORT_WITH_FAILURE, strict=True) == 1
    )


def test_load_allowlist_empty_when_missing(tmp_path: Path) -> None:
    """_load_allowlist возвращает [] если файла нет."""
    m = _import_api_fuzz()
    result = m._load_allowlist(tmp_path / "nonexistent.json")
    assert result == []


def test_load_allowlist_returns_violations(tmp_path: Path) -> None:
    """_load_allowlist возвращает список violations."""
    m = _import_api_fuzz()
    f = tmp_path / "allowlist.json"
    f.write_text(json.dumps({"violations": [{"endpoint": "/x", "check": "y"}]}))
    result = m._load_allowlist(f)
    assert len(result) == 1
    assert result[0]["endpoint"] == "/x"


def test_strict_mode_via_cli(monkeypatch) -> None:
    """_is_strict_mode возвращает True при --strict."""
    m = _import_api_fuzz()
    args = argparse.Namespace(strict=True)
    assert m._is_strict_mode(args) is True

    # ENV переменная также работает
    monkeypatch.setenv("FEATURE_SCHEMATHESIS_GATE_ENABLED", "true")
    args = argparse.Namespace(strict=False)
    assert m._is_strict_mode(args) is True

    # Default (когда ENV пустой) — может быть True/False, важно что не падает.
    monkeypatch.delenv("FEATURE_SCHEMATHESIS_GATE_ENABLED", raising=False)
    args = argparse.Namespace(strict=False)
    result = m._is_strict_mode(args)
    assert isinstance(result, bool)


def test_command_options_exist_in_installed_cli(monkeypatch) -> None:
    """Опции команды есть в CLI установленного schemathesis.

    Дефект: раннер передавал ``--exitfirst`` — в schemathesis 4.x опции нет,
    команда падала с «No such option», и фаззинг не выполнялся.
    """
    import shutil
    import subprocess

    import pytest

    m = _import_api_fuzz()
    spec = importlib.util.find_spec("schemathesis")
    if spec is None:
        pytest.skip("schemathesis не установлен")
    # Команда — из PATH или из окружения интерпретатора: тест не зависит от PATH.
    schemathesis_bin = shutil.which("schemathesis") or str(
        Path(sys.prefix) / "bin" / "schemathesis"
    )

    # Справка — до подмены subprocess.run: раннер использует тот же модуль.
    help_text = subprocess.run(
        [schemathesis_bin, "run", "--help"], capture_output=True, text=True, check=False
    ).stdout
    captured: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(m.subprocess, "run", fake_run)
    monkeypatch.setattr(
        sys,
        "argv",
        ["api_fuzz_runner.py", "--openapi", "http://127.0.0.1/openapi.json"],
    )

    assert m._run_schemathesis(m._parse_args(), Path("run-report.json"))[0] == 0

    used = {part.split("=", 1)[0] for part in captured[0] if part.startswith("--")}
    assert used, "команда schemathesis не собрана"
    assert [option for option in sorted(used) if option not in help_text] == []
