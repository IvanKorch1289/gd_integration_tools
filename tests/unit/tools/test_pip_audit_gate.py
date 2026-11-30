"""Regression-тесты для гейтов аудита зависимостей.

Два инструмента с разным назначением:

* ``tools/pip_audit_gate.py`` — гейт по УЖЕ ГОТОВОМУ отчёту (exit 1 при
  неуспехе, D-AUDIT-11-1 fix, cycle 1). Гейт должен FAIL-CLOSED на:
  - несуществующий файл (exit 1);
  - malformed JSON (exit 1, не traceback);
  - пустой JSON {} (exit 1);
  - пустой dependencies [] (exit 1);
  - non-empty dependencies без vulns (exit 0).

* ``tools/checks/pip_audit_gate.py`` — гейт release-workflow (аудит
  2026-11-25): сам запускает pip-audit, классифицирует исход
  (CLEAN / VULNERABILITIES / ERROR) и различает их РАЗНЫМИ кодами
  возврата. Раньше в ``release.yml`` стоял ``|| true``, из-за чего
  результат обёртки выдавался за результат сканера.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_GATE = _ROOT / "tools" / "pip_audit_gate.py"
_RELEASE_GATE = _ROOT / "tools" / "checks" / "pip_audit_gate.py"


@pytest.fixture
def cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Change to tmp_path с pre-existing pip-audit.json (создаётся в тестах по необходимости)."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run_gate(cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run pip_audit_gate.py из cwd; возвращает CompletedProcess."""
    return subprocess.run(
        [sys.executable, str(_GATE)],
        capture_output=True,
        text=True,
        cwd=str(cwd),
        timeout=15,
    )


def test_missing_file_exits_nonzero(cwd: Path) -> None:
    """pip-audit.json не существует → exit 1, НЕ traceback."""
    result = _run_gate(cwd)
    assert result.returncode == 1
    assert "not found" in result.stderr


def test_malformed_json_exits_nonzero(cwd: Path) -> None:
    """pip-audit.json = garbage → exit 1, понятное сообщение."""
    (cwd / "pip-audit.json").write_text("{not valid json")
    result = _run_gate(cwd)
    assert result.returncode == 1
    assert "malformed" in result.stderr or "JSON" in result.stderr


def test_empty_dependencies_exits_nonzero(cwd: Path) -> None:
    """D-AUDIT-11-1 fix: {"dependencies": []} → exit 1 (fail-CLOSED, было PASS)."""
    (cwd / "pip-audit.json").write_text(json.dumps({"dependencies": []}))
    result = _run_gate(cwd)
    assert result.returncode == 1
    assert "FAIL-CLOSED" in result.stderr or "empty" in result.stderr.lower()


def test_empty_dict_exits_nonzero(cwd: Path) -> None:
    """D-AUDIT-11-1 fix: {} → exit 1 (нет dependencies key)."""
    (cwd / "pip-audit.json").write_text(json.dumps({}))
    result = _run_gate(cwd)
    assert result.returncode == 1


def test_clean_report_exits_zero(cwd: Path) -> None:
    """Real report без vulns → exit 0, PASS."""
    report = {"dependencies": [{"name": "fastapi", "version": "0.110.0", "vulns": []}]}
    (cwd / "pip-audit.json").write_text(json.dumps(report))
    result = _run_gate(cwd)
    assert result.returncode == 0
    assert "PASS" in result.stdout


def test_unignored_vuln_exits_nonzero(cwd: Path) -> None:
    """Real report с non-ignored vuln → exit 1, FAIL."""
    report = {
        "dependencies": [
            {
                "name": "fastapi",
                "version": "0.50.0",
                "vulns": [{"id": "GHSA-test-001", "fix_versions": ["0.110.0"]}],
            }
        ]
    }
    (cwd / "pip-audit.json").write_text(json.dumps(report))
    result = _run_gate(cwd)
    assert result.returncode == 1
    assert "GHSA-test-001" in result.stdout


# ── Release-гейт: tools/checks/pip_audit_gate.py ──────────────────────────

_FAKE_SCANNER = '''#!/usr/bin/env python3
"""Фальшивый pip-audit: копирует подготовленный отчёт и возвращает код."""
import json
import os
import shutil
import sys

args = sys.argv[1:]
out = args[args.index("--output") + 1]
if os.environ.get("FAKE_ARGS_OUT"):
    with open(os.environ["FAKE_ARGS_OUT"], "w", encoding="utf-8") as handle:
        json.dump(args, handle)
source = os.environ.get("FAKE_REPORT")
if source and os.path.exists(source):
    shutil.copyfile(source, out)
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
'''

_CLEAN_REPORT = {
    "dependencies": [{"name": "fastapi", "version": "0.110.0", "vulns": []}]
}
_VULN_REPORT = {
    "dependencies": [
        {
            "name": "fastapi",
            "version": "0.50.0",
            "vulns": [{"id": "GHSA-test-001", "fix_versions": ["0.110.0"]}],
        }
    ]
}


@pytest.fixture
def scanner(tmp_path: Path) -> Path:
    """Фальшивый сканер: пишет подготовленный отчёт, возвращает заданный код.

    Args:
        tmp_path: Временный каталог pytest.

    Returns:
        Путь к исполняемому файлу фальшивого сканера.
    """
    path = tmp_path / "fake_pip_audit.py"
    path.write_text(_FAKE_SCANNER, encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def allowlist(tmp_path: Path) -> Path:
    """Пустой canonical allowlist (детерминированные тесты).

    Args:
        tmp_path: Временный каталог pytest.

    Returns:
        Путь к файлу allowlist.
    """
    path = tmp_path / "pip-audit-allowlist.txt"
    path.write_text("# тестовый allowlist\n", encoding="utf-8")
    return path


def _run_release_gate(
    args: list[str], env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Запустить release-гейт аудита зависимостей.

    Args:
        args: Аргументы CLI.
        env: Дополнительные переменные окружения.

    Returns:
        Результат запуска.
    """
    return subprocess.run(
        [sys.executable, str(_RELEASE_GATE), *args],
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        timeout=60,
    )


def _write_report(path: Path, payload: dict[str, object]) -> Path:
    """Записать JSON-отчёт pip-audit.

    Args:
        path: Путь к файлу отчёта.
        payload: Содержимое отчёта.

    Returns:
        Путь к файлу отчёта.
    """
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _status(path: Path) -> dict[str, object]:
    """Прочитать status-файл классификации.

    Args:
        path: Путь к status-файлу.

    Returns:
        Словарь с полями классификации.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def _project_distribution() -> str:
    """Нормализованное имя дистрибутива самого проекта (pyproject.toml).

    Returns:
        Имя в форме, которую использует pip-audit в записях с ``skip_reason``.
    """
    data = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert isinstance(project, dict)
    return re.sub(r"[-_.]+", "-", str(project["name"])).lower()


class TestReleaseAuditGateOutcomes:
    """Три исхода сканирования дают три РАЗНЫХ статуса и кода возврата."""

    def test_clean_scan_exits_zero(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Сканирование состоялось, уязвимостей нет → exit 0, CLEAN.

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        report = _write_report(tmp_path / "src.json", _CLEAN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "0"},
        )
        assert result.returncode == 0, result.stderr
        assert _status(status)["status"] == "CLEAN"

    def test_vulnerabilities_exit_one(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Найдены неигнорируемые уязвимости → exit 1, VULNERABILITIES.

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        report = _write_report(tmp_path / "src.json", _VULN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "0"},
        )
        assert result.returncode == 1, result.stderr
        data = _status(status)
        assert data["status"] == "VULNERABILITIES"
        assert data["vulnerabilities"] == 1

    def test_allowlisted_vulnerability_does_not_block(
        self, tmp_path: Path, scanner: Path
    ) -> None:
        """Уязвимость из canonical allowlist не блокирует релиз.

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
        """
        allowlist = tmp_path / "allowlist.txt"
        allowlist.write_text("GHSA-test-001  # принято владельцем\n", encoding="utf-8")
        report = _write_report(tmp_path / "src.json", _VULN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "0"},
        )
        assert result.returncode == 0, result.stderr
        data = _status(status)
        assert data["status"] == "CLEAN"
        assert data["vulnerabilities"] == 0
        assert data["vulnerabilities_found"] == 1

    def test_missing_scanner_is_error(self, tmp_path: Path, allowlist: Path) -> None:
        """Инструмент отсутствует → exit 2, ERROR (не «чисто»).

        Args:
            tmp_path: Временный каталог.
            allowlist: Файл allowlist.
        """
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(tmp_path / "no-such-scanner"),
            ]
        )
        assert result.returncode == 2, result.stderr
        assert _status(status)["status"] == "ERROR"

    def test_scan_failure_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Сканер упал (сеть/ошибка), отчёта нет → exit 2, ERROR.

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(tmp_path / "absent.json"), "FAKE_EXIT": "3"},
        )
        assert result.returncode == 2, result.stderr
        data = _status(status)
        assert data["status"] == "ERROR"
        assert data["scanner_exit_code"] == 3

    def test_broken_report_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Битый отчёт → exit 2, ERROR (fail-closed).

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        broken = tmp_path / "broken.json"
        broken.write_text("{not valid json", encoding="utf-8")
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(broken), "FAKE_EXIT": "0"},
        )
        assert result.returncode == 2, result.stderr
        assert _status(status)["status"] == "ERROR"

    def test_empty_dependencies_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Пустой список зависимостей → ERROR, а не «чисто».

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        report = _write_report(tmp_path / "src.json", {"dependencies": []})
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "0"},
        )
        assert result.returncode == 2, result.stderr
        assert _status(status)["status"] == "ERROR"

    def test_stale_report_is_not_reused(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Отчёт прошлого прогона не переиспользуется как «свежий».

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        out = tmp_path / "out.json"
        _write_report(out, _CLEAN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(out),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(tmp_path / "absent.json"), "FAKE_EXIT": "3"},
        )
        assert result.returncode == 2, result.stderr
        assert _status(status)["status"] == "ERROR"

    def test_three_outcomes_have_different_exit_codes(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Три исхода → три разных кода возврата (0 / 1 / 2).

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        clean = _write_report(tmp_path / "clean.json", _CLEAN_REPORT)
        vuln = _write_report(tmp_path / "vuln.json", _VULN_REPORT)
        codes: list[int] = []
        for report, exit_code in ((clean, "0"), (vuln, "0"), (None, "3")):
            status = (
                tmp_path
                / f"status-{exit_code}-{report.name if report else 'none'}.json"
            )
            env = {"FAKE_EXIT": exit_code}
            if report is not None:
                env["FAKE_REPORT"] = str(report)
            else:
                env["FAKE_REPORT"] = str(tmp_path / "absent.json")
            result = _run_release_gate(
                [
                    "--report",
                    str(tmp_path / "out.json"),
                    "--status-out",
                    str(status),
                    "--allowlist",
                    str(allowlist),
                    "--scanner",
                    str(scanner),
                ],
                env=env,
            )
            codes.append(result.returncode)
        assert codes == [0, 1, 2]

    def test_allowlisted_vuln_with_nonzero_scanner_exit_is_clean(
        self, tmp_path: Path, scanner: Path
    ) -> None:
        """Allowlist'ная находка при коде сканиера 1 — не блокирует.

        Старые версии pip-audit возвращали 1 при найденных CVE, поэтому
        ненулевой код вместе с пригодным отчётом — не «ошибка сканирования».

        Args:
            tmp_path: Временный каталог.
            scanner: Фальшивый сканер.
        """
        allowlist = tmp_path / "allowlist.txt"
        allowlist.write_text("GHSA-test-001\n", encoding="utf-8")
        report = _write_report(tmp_path / "src.json", _VULN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "1"},
        )
        assert result.returncode == 0, result.stderr
        assert _status(status)["status"] == "CLEAN"


class TestReleaseAuditScannerContract:
    """Контракт вызова сканера и полнота покрытия (реальный прогон 2026-11-27).

    ``pip-audit --strict`` в окружении, где установлен сам проект
    (editable-установка; проекта нет на PyPI), завершается ошибкой
    ``Dependency not found on PyPI`` ДО записи отчёта → статус ERROR при
    любом состоянии зависимостей, то есть гейт блокировал бы каждый релиз.
    Сканер поэтому вызывается так же, как в ``security.yml`` (без
    ``--strict``), а fail-closed обеспечивает сам инструмент: запись отчёта с
    ``skip_reason`` — зависимость, которую сканер НЕ проверил.
    """

    def _scan(
        self,
        tmp_path: Path,
        scanner: Path,
        allowlist: Path,
        dependencies: list[dict[str, object]],
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        """Прогон с подготовленным отчётом.

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
            dependencies: Список ``dependencies`` отчёта сканера.

        Returns:
            Кортеж ``(результат запуска, status-файл)``.
        """
        report = _write_report(tmp_path / "src.json", {"dependencies": dependencies})
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "0"},
        )
        return result, _status(status)

    def test_scanner_is_invoked_like_security_workflow(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Сканер вызывается без ``--strict`` и с проектным игнор-списком.

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        args_out = tmp_path / "args.json"
        report = _write_report(tmp_path / "src.json", _CLEAN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={
                "FAKE_REPORT": str(report),
                "FAKE_EXIT": "0",
                "FAKE_ARGS_OUT": str(args_out),
            },
        )
        assert result.returncode == 0, result.stderr
        args = json.loads(args_out.read_text(encoding="utf-8"))
        assert "--strict" not in args, (
            "--strict на editable-установке проекта даёт ERROR без отчёта"
        )
        assert args[args.index("--format") + 1] == "json"
        assert args[args.index("--ignore-vuln") + 1] == "CVE-2025-69872"

    def test_project_itself_is_tolerated_when_skipped(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Непроверенный сам проект не блокирует и не считается проверенным.

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        project = _project_distribution()
        reason = (
            f"Dependency not found on PyPI and could not be audited: {project} (0.20.0)"
        )
        result, status = self._scan(
            tmp_path,
            scanner,
            allowlist,
            [
                {"name": project, "skip_reason": reason},
                {"name": "fastapi", "version": "0.110.0", "vulns": []},
            ],
        )
        assert result.returncode == 0, result.stderr
        assert status["status"] == "CLEAN"
        assert status["packages"] == 1, "проект не должен считаться проверенным пакетом"
        assert status["skipped"] == [{"name": project, "reason": reason}]

    def test_unaudited_dependency_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Зависимость, которую сканер не проверил, — ERROR, а не «чисто».

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        result, status = self._scan(
            tmp_path,
            scanner,
            allowlist,
            [
                {
                    "name": "ru-core-news-lg",
                    "skip_reason": (
                        "Dependency not found on PyPI and could not be audited: "
                        "ru-core-news-lg (3.8.0)"
                    ),
                },
                {"name": "fastapi", "version": "0.110.0", "vulns": []},
            ],
        )
        assert result.returncode == 2, result.stderr
        assert status["status"] == "ERROR"
        assert "ru-core-news-lg" in str(status["detail"])
        assert status["packages"] == 1

    def test_only_skipped_entries_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """В отчёте нет ни одной проверенной зависимости → ERROR.

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        project = _project_distribution()
        result, status = self._scan(
            tmp_path,
            scanner,
            allowlist,
            [{"name": project, "skip_reason": "Dependency not found on PyPI"}],
        )
        assert result.returncode == 2, result.stderr
        assert status["status"] == "ERROR"
        assert status["packages"] == 0

    def test_unaudited_dependency_wins_over_vulnerabilities(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Неполный скан не выдаётся за полный перечень уязвимостей.

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        result, status = self._scan(
            tmp_path,
            scanner,
            allowlist,
            [
                {"name": "some-git-dep", "skip_reason": "Dependency not found on PyPI"},
                _VULN_REPORT["dependencies"][0],
            ],
        )
        assert result.returncode == 2, result.stderr
        assert status["status"] == "ERROR"

    def test_scanner_error_code_with_allowlisted_findings_is_error(
        self, tmp_path: Path, scanner: Path
    ) -> None:
        """Код сканера 2 + только allowlist'ные находки → ERROR, а не CLEAN.

        Fail-closed-ветка срабатывала лишь при нулевых находках: код сканера,
        отличный от 0/1, вместе с одной allowlist'ной уязвимостью читался как
        «чисто» (независимое ревью 2026-11-30, MINOR-2).

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
        """
        allowlist = tmp_path / "allowlist.txt"
        allowlist.write_text("GHSA-test-001\n", encoding="utf-8")
        report = _write_report(tmp_path / "src.json", _VULN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "2"},
        )
        assert result.returncode == 2, result.stderr
        data = _status(status)
        assert data["status"] == "ERROR"
        assert data["scanner_exit_code"] == 2

    def test_scanner_found_vulns_exit_without_findings_is_error(
        self, tmp_path: Path, scanner: Path, allowlist: Path
    ) -> None:
        """Код сканера 1 («есть находки») при пустом отчёте — ERROR, не CLEAN.

        Код 1 терпится только вместе с находками в отчёте: если сканер
        сигналит о находках, а отчёт их не содержит, результату верить
        нельзя. Ветка держалась только структурой условия (повторное ревью
        2026-11-30, INFO-2).

        Args:
            tmp_path: Временный каталог pytest.
            scanner: Фальшивый сканер.
            allowlist: Файл allowlist.
        """
        report = _write_report(tmp_path / "src.json", _CLEAN_REPORT)
        status = tmp_path / "status.json"
        result = _run_release_gate(
            [
                "--report",
                str(tmp_path / "out.json"),
                "--status-out",
                str(status),
                "--allowlist",
                str(allowlist),
                "--scanner",
                str(scanner),
            ],
            env={"FAKE_REPORT": str(report), "FAKE_EXIT": "1"},
        )
        assert result.returncode == 2, result.stderr
        data = _status(status)
        assert data["status"] == "ERROR"
        assert data["scanner_exit_code"] == 1


class TestReleaseAuditGateMode:
    """Режим гейта: решение по сохранённой классификации."""

    def _gate(self, tmp_path: Path, payload: dict[str, object]) -> int:
        """Запустить гейт по status-файлу.

        Args:
            tmp_path: Временный каталог.
            payload: Содержимое status-файла.

        Returns:
            Код возврата гейта.
        """
        status = tmp_path / "status.json"
        status.write_text(json.dumps(payload), encoding="utf-8")
        return _run_release_gate(["--gate-status", str(status)]).returncode

    def test_clean_status_passes(self, tmp_path: Path) -> None:
        """Статус CLEAN → exit 0.

        Args:
            tmp_path: Временный каталог.
        """
        assert self._gate(tmp_path, {"status": "CLEAN"}) == 0

    def test_vulnerabilities_block(self, tmp_path: Path) -> None:
        """Статус VULNERABILITIES → exit 1.

        Args:
            tmp_path: Временный каталог.
        """
        assert (
            self._gate(
                tmp_path,
                {
                    "status": "VULNERABILITIES",
                    "vulnerabilities": 2,
                    "detail": "найдено 2",
                },
            )
            == 1
        )

    def test_error_blocks(self, tmp_path: Path) -> None:
        """Статус ERROR → exit 2 (сканирование не состоялось ≠ успех).

        Args:
            tmp_path: Временный каталог.
        """
        assert (
            self._gate(tmp_path, {"status": "ERROR", "detail": "сеть недоступна"}) == 2
        )

    def test_missing_status_file_blocks(self, tmp_path: Path) -> None:
        """Отсутствие status-файла → exit 2 (fail-closed).

        Args:
            tmp_path: Временный каталог.
        """
        result = _run_release_gate(["--gate-status", str(tmp_path / "absent.json")])
        assert result.returncode == 2

    def test_broken_status_file_blocks(self, tmp_path: Path) -> None:
        """Битый status-файл → exit 2 (fail-closed).

        Args:
            tmp_path: Временный каталог.
        """
        status = tmp_path / "status.json"
        status.write_text("{not json", encoding="utf-8")
        assert _run_release_gate(["--gate-status", str(status)]).returncode == 2
