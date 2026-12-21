"""Schemathesis API fuzzing runner.

Назначение:
    Wrapper над ``schemathesis run`` для CI integration. Запускает
    property-based testing против live FastAPI / OpenAPI-spec и читает
    нарушения из JSON-отчёта schemathesis с поддержкой allowlist.

Режим: строгий при ``--strict``, при ``FEATURE_SCHEMATHESIS_GATE_ENABLED=true``
или включённом флаге ``schemathesis_gate_enabled`` (по умолчанию включён) —
exit 1 при нарушениях вне allowlist. В остальных случаях нарушение —
предупреждение, exit 0. Ошибка запуска (schemathesis не найден, код выхода
не сходится с отчётом) — exit 2 в любом режиме.

Использование::

    # Локально против запущенного backend
    uv run python tools/api_fuzz_runner.py \\
        --openapi http://127.0.0.1:8000/openapi.json \\
        --report dist/schemathesis-report.json

    # Неблокирующий прогон той же командой
    make api-fuzz

    # Блокирующий гейт — workflow api-fuzz: приложение поднимает
    # tools/checks/ci_app.py

Зависимость: ``schemathesis`` (группа ``dev``).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_ERROR = 2

logger = logging.getLogger("tools.api_fuzz_runner")


def _parse_args() -> argparse.Namespace:
    """Разбирает argv."""
    parser = argparse.ArgumentParser(
        description=(
            "Schemathesis API fuzzing runner. Нарушения вне allowlist дают "
            "exit 1 в строгом режиме (--strict, FEATURE_SCHEMATHESIS_GATE_ENABLED "
            "или флаг schemathesis_gate_enabled)."
        )
    )
    parser.add_argument(
        "--openapi",
        type=str,
        default="http://127.0.0.1:8000/openapi.json",
        help="URL OpenAPI spec (live backend).",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("dist/schemathesis-report.json"),
        help="Путь к JSON-отчёту.",
    )
    parser.add_argument(
        "--checks",
        type=str,
        default="all",
        help="Schemathesis checks (all / not_a_server_error / status_code_conformance).",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=20,
        help="Maximum examples per endpoint (default 20 для CI; локально 100+).",
    )
    parser.add_argument(
        "--workers", type=int, default=4, help="Параллельные workers для тестов."
    )
    parser.add_argument(
        "--allowlist",
        type=Path,
        default=Path("tools/checks/schemathesis_allowlist.json"),
        help="JSON-allowlist известных false-positive violations.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Строгий режим независимо от флага и переменной окружения.",
    )
    parser.add_argument(
        "--schemathesis-cmd",
        type=str,
        default="schemathesis",
        help="Команда schemathesis (default: schemathesis из PATH).",
    )
    return parser.parse_args()


def _is_strict_mode(args: argparse.Namespace) -> bool:
    """Проверить feature-flag / CLI / ENV для strict-режима."""
    if args.strict:
        return True
    if os.getenv("FEATURE_SCHEMATHESIS_GATE_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
    }:
        return True
    try:
        from src.backend.core.config.features import feature_flags

        return feature_flags.schemathesis_gate_enabled
    except Exception:  # noqa: BLE001
        return False


def _load_allowlist(path: Path) -> list[dict[str, Any]]:
    """Прочитать allowlist известных violations.

    Returns:
        Список dict-записей с полями endpoint/check/reason.
    """
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            return data.get("violations", [])
        if isinstance(data, list):
            return data
    except json.JSONDecodeError as exc:
        logger.warning("schemathesis allowlist parse error: %s", exc)
    return []


def _run_schemathesis(
    args: argparse.Namespace, run_report: Path
) -> tuple[int, str, str]:
    """Запустить ``schemathesis run`` и вернуть (exit_code, stdout, stderr).

    Нарушения schemathesis пишет машинно-читаемо в ``run_report`` (JSON):
    разбор консольного вывода пропускал нарушения и давал ложнозелёный гейт.
    """
    cmd = [
        args.schemathesis_cmd,
        "run",
        args.openapi,
        f"--checks={args.checks}",
        f"--max-examples={args.max_examples}",
        f"--workers={args.workers}",
        # Лимит только ограничивает прогон на сильно сломанном API: записи
        # allowlist не должны обрывать его на первом же совпадении.
        "--max-failures=100",
        f"--report-json-path={run_report}",
    ]
    try:
        result = subprocess.run(  # noqa: S603  # trusted argv (controlled by tool, shell=False default)
            cmd, capture_output=True, text=True, timeout=600, check=False
        )
        return result.returncode, result.stdout, result.stderr
    except FileNotFoundError:
        return EXIT_ERROR, "", f"schemathesis not found: {args.schemathesis_cmd}"
    except subprocess.TimeoutExpired:
        return EXIT_ERROR, "", "schemathesis timeout (>600s)"


def _load_violations(run_report: Path) -> list[dict[str, str]]:
    """Нарушения из JSON-отчёта schemathesis: по записи на операцию.

    Каждая запись — ``check`` (код, например ``ST108``), ``title``
    (описание) и ``endpoint`` (``METHOD /path``). Нет отчёта или нечитаем —
    пустой список: вызывающий сверяет его с кодом выхода schemathesis.
    """
    try:
        data = json.loads(run_report.read_text(encoding="utf-8"))
    except OSError, json.JSONDecodeError:
        return []
    violations: list[dict[str, str]] = []
    for failure in data.get("failures") or []:
        for endpoint in failure.get("operations") or []:
            violations.append(
                {
                    "check": str(failure.get("code") or ""),
                    "title": str(failure.get("title") or ""),
                    "endpoint": str(endpoint),
                }
            )
    return violations


def _is_allowlisted(violation: dict[str, str], allowlist: list[dict[str, Any]]) -> bool:
    """Нарушение в allowlist, если совпадают и ``check``, и ``endpoint``."""
    return any(
        entry.get("check") == violation["check"]
        and entry.get("endpoint") == violation["endpoint"]
        for entry in allowlist
    )


def main() -> int:
    """Entry-point."""
    args = _parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    run_report = args.report.with_name(f"{args.report.stem}-run.json")

    print(f"[api-fuzz] schemathesis run {args.openapi}")
    rc, stdout, stderr = _run_schemathesis(args, run_report)

    if rc == EXIT_ERROR:
        print(f"ERROR: {stderr}", file=sys.stderr)
        return EXIT_ERROR

    violations = _load_violations(run_report)
    # schemathesis: 0 — нарушений нет, 1 — найдены нарушения. Любое другое
    # сочетание кода и отчёта — ошибка запуска, а не «нарушений нет».
    consistent = (rc == EXIT_OK and not violations) or (
        rc == EXIT_VIOLATIONS and bool(violations)
    )
    if not consistent:
        print(
            f"[api-fuzz] ERROR — schemathesis exit {rc}, в отчёте {len(violations)} "
            "нарушений; отчёт не соответствует коду выхода",
            file=sys.stderr,
        )
        return EXIT_ERROR

    allowlist = _load_allowlist(args.allowlist)
    allowlisted = [v for v in violations if _is_allowlisted(v, allowlist)]
    non_allowlisted = len(violations) - len(allowlisted)

    strict = _is_strict_mode(args)

    report = {
        "timestamp": int(time.time()),
        "openapi": args.openapi,
        "schemathesis_exit_code": rc,
        "violations_total": len(violations),
        "allowlisted_count": len(allowlisted),
        "non_allowlisted_count": non_allowlisted,
        "violations": violations[:100],
        "strict_mode": strict,
        "feature_flag": "schemathesis_gate_enabled",
        "stdout_tail": stdout[-2000:] if stdout else "",
        "stderr_tail": stderr[-2000:] if stderr else "",
    }
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"[api-fuzz] report → {args.report}")

    if non_allowlisted == 0:
        if violations:
            print(
                f"[api-fuzz] OK — все {len(violations)} нарушений в allowlist "
                f"({len(allowlist)} записей)"
            )
        else:
            print("[api-fuzz] OK — нарушений нет")
        return EXIT_OK

    if strict:
        for violation in violations:
            if not _is_allowlisted(violation, allowlist):
                print(
                    f"[api-fuzz] {violation['check']} {violation['endpoint']} — "
                    f"{violation['title']}",
                    file=sys.stderr,
                )
        print(
            f"[api-fuzz] FAIL (strict) — {non_allowlisted} non-allowlisted violations",
            file=sys.stderr,
        )
        return EXIT_VIOLATIONS

    print(
        f"[api-fuzz] WARN (warn-only; feature_flag schemathesis_gate_enabled=false): "
        f"{non_allowlisted} non-allowlisted violations",
        file=sys.stderr,
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
