#!/usr/bin/env python3
"""Гейт аудита зависимостей (pip-audit) для release-workflow.

Зачем
-----
Аудит 2026-11-25: в ``.github/workflows/release.yml`` шаг сканирования
заканчивался на ``|| true``. Код возврата OR-list в bash всегда 0, поэтому
``steps.pip_audit.outcome`` в manifest'е готовности был **всегда** ``success``
— даже если pip-audit упал или нашёл уязвимости. Отчёт о готовности получал
результат обёртки, а не сканера.

Инструмент разделяет три исхода, которые раньше сливались в один «успех»:

* ``CLEAN`` — сканирование состоялось, блокирующих уязвимостей нет;
* ``VULNERABILITIES`` — найдены неигнорируемые уязвимости;
* ``ERROR`` — сканирование **не состоялось**: инструмент отсутствует,
  сетевая ошибка, отчёт не создан/битый/пустой.

Политика — проектная (``make cve-gate`` → ``tools/pip_audit_gate.py``):
блокируют только уязвимости, отсутствующие в canonical allowlist
``.security/pip-audit-allowlist.txt``; пустой или битый отчёт — блокер
(fail-closed), а не «чисто».

Полнота сканирования (реальный прогон 2026-11-27): ``pip-audit --strict`` в
окружении, где установлен сам проект, падает ДО записи отчёта — проекта нет
на PyPI (``Dependency not found on PyPI``), и статус был бы ``ERROR`` всегда.
Сканер поэтому вызывается так же, как в ``security.yml`` (без ``--strict``),
а fail-closed держит сам инструмент: запись отчёта с ``skip_reason`` — это
зависимость, которую сканер НЕ проверил. Такая запись даёт ``ERROR``, кроме
единственного ожидаемого случая — сам проект (проверяемый продукт, а не
зависимость; PyPI-advisory на него не существует).

Коды возврата: 0 — чисто, 1 — уязвимости, 2 — ошибка сканирования.

Использование:

    # прогон сканирования + запись классификации
    python tools/checks/pip_audit_gate.py \\
        --report dist/pip-audit.json \\
        --status-out dist/pip-audit-status.json

    # обязательный гейт по сохранённой классификации
    python tools/checks/pip_audit_gate.py --gate-status dist/pip-audit-status.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import NamedTuple

#: Корневая директория репозитория (tools/checks/pip_audit_gate.py → корень).
_REPO_ROOT = Path(__file__).resolve().parents[2]

#: Canonical allowlist проекта (тот же файл, что у ``tools/pip_audit_gate.py``
#: и ``make/audit-deps``). Единственный источник игнорируемых CVE-ID.
DEFAULT_ALLOWLIST = _REPO_ROOT / ".security" / "pip-audit-allowlist.txt"

#: Пути по умолчанию (совпадают с артефактами release-workflow).
DEFAULT_REPORT = "dist/pip-audit.json"
DEFAULT_STATUS_OUT = "dist/pip-audit-status.json"

#: Таймаут сканирования, секунды.
SCANNER_TIMEOUT_S = 900

#: Advisory-ID, игнорируемые СКАНЕРОМ (не гейтом).
#: Тот же список, что в `.github/workflows/security.yml`
#: (`pip-audit --ignore-vuln CVE-2025-69872`): diskcache pickle RCE, фикса
#: нет; в коде используется JSONDisk (CVE смягчён), но pip-audit смотрит
#: ВЕРСИЮ, а не использование. Чтобы release-гейт и security.yml решали
#: одинаково, ID игнорируется на уровне сканера в обоих путях.
#: Долг: canonical allowlist (`.security/pip-audit-allowlist.txt`) требует
#: ADR на правку — перенос ID туда отдельным решением владельца.
INLINE_IGNORED_ADVISORIES = ("CVE-2025-69872",)

#: Классификации исхода сканирования.
STATUS_CLEAN = "CLEAN"
STATUS_VULNERABILITIES = "VULNERABILITIES"
STATUS_ERROR = "ERROR"

#: Коды возврата инструмента.
EXIT_CLEAN = 0
EXIT_VULNERABILITIES = 1
EXIT_ERROR = 2


@dataclass(slots=True)
class AuditStatus:
    """Классификация исхода сканирования зависимостей.

    Attributes:
        status: ``CLEAN`` / ``VULNERABILITIES`` / ``ERROR``.
        vulnerabilities: Число блокирующих (неигнорируемых) уязвимостей.
        vulnerabilities_found: Число всех найденных уязвимостей, включая
            allowlist'ные.
        packages: Число проверенных пакетов (записи с ``skip_reason`` не
            считаются).
        packages_affected: Число пакетов с уязвимостями.
        scanner_exit_code: Код возврата сканера (``None`` — не запускался).
        report: Путь к JSON-отчёту сканирования.
        skipped: Зависимости с ``skip_reason`` — сканер их НЕ проверил
            (``name`` и причина).
        detail: Пояснение для человека (причина блокировки).
    """

    status: str
    vulnerabilities: int = 0
    vulnerabilities_found: int = 0
    packages: int = 0
    packages_affected: int = 0
    scanner_exit_code: int | None = None
    report: str = ""
    skipped: list[dict[str, str]] = field(default_factory=list)
    detail: str = ""


class ParsedReport(NamedTuple):
    """Разобранный JSON-отчёт pip-audit.

    Attributes:
        packages: Число проверенных зависимостей (без пропущенных).
        packages_affected: Число пакетов с уязвимостями.
        vulnerabilities_found: Число всех найденных уязвимостей.
        vulnerabilities_blocking: Число неигнорируемых уязвимостей.
        skipped: Пары ``(имя, причина)`` зависимостей, которые сканер не
            проверил.
    """

    packages: int
    packages_affected: int
    vulnerabilities_found: int
    vulnerabilities_blocking: int
    skipped: list[tuple[str, str]]


def _load_allowlist(path: Path) -> frozenset[str]:
    """Прочитать canonical allowlist уязвимостей.

    Формат файла — одна CVE/GHSA/PYSEC-ID на строку; пустые строки и
    комментарии (``#``) игнорируются, поддерживается inline-комментарий.
    Отсутствующий файл — пустой allowlist (fail-closed: любая найденная
    уязвимость блокирует), как и в ``tools/pip_audit_gate.py``.

    Args:
        path: Путь к файлу allowlist.

    Returns:
        Множество игнорируемых ID уязвимостей.
    """
    if not path.is_file():
        print(
            f"::warning::allowlist {path} не найден — "
            "учитываются все найденные уязвимости (fail-closed)",
            file=sys.stderr,
        )
        return frozenset()
    ids: set[str] = set()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print(
            f"::warning::allowlist {path} не прочитан ({exc}) — "
            "учитываются все найденные уязвимости (fail-closed)",
            file=sys.stderr,
        )
        return frozenset()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        vuln_id = stripped.split("#", 1)[0].strip()
        if vuln_id:
            ids.add(vuln_id)
    return frozenset(ids)


def _normalize_name(name: str) -> str:
    """Нормализовать имя дистрибутива по PEP 503.

    Args:
        name: Имя пакета в любом написании.

    Returns:
        Имя в нижнем регистре; ``-``, ``_`` и ``.`` равнозначны.
    """
    return re.sub(r"[-_.]+", "-", name).lower()


def _project_name() -> str:
    """Нормализованное имя дистрибутива самого проекта.

    Читается ``[project] name`` из ``pyproject.toml`` корня репозитория. При
    нечитаемом файле возвращается пустая строка — тогда не терпится ни один
    пропуск сканера (fail-closed).

    Returns:
        Имя проекта либо пустая строка.
    """
    try:
        with (_REPO_ROOT / "pyproject.toml").open("rb") as handle:
            data = tomllib.load(handle)
    except OSError, tomllib.TOMLDecodeError:
        return ""
    project = data.get("project")
    if not isinstance(project, dict):
        return ""
    return _normalize_name(str(project.get("name", "")))


def _resolve_scanner(name: str) -> str | None:
    """Найти исполняемый файл сканера.

    Ищется сначала в ``PATH`` (в CI ``uv run`` добавляет ``.venv/bin``),
    затем рядом с текущим интерпретатором — чтобы гейт работал и без
    правки ``PATH``.

    Args:
        name: Имя или путь к исполняемому файлу сканера.

    Returns:
        Путь к сканеру либо ``None``, если он не найден.
    """
    found = shutil.which(name)
    if found:
        return found
    candidate = Path(sys.executable).parent / name
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def _run_scanner(scanner: str, report: Path) -> tuple[int | None, str]:
    """Запустить pip-audit и вернуть код возврата с коротким пояснением.

    Args:
        scanner: Путь к исполняемому файлу сканера.
        report: Путь к JSON-отчёту, который создаёт сканер.

    Returns:
        Кортеж ``(код возврата или None, пояснение)``. ``None`` означает,
        что сканер не удалось запустить (нет бинаря, таймаут, OS-ошибка).
    """
    # Без --strict: в строгом режиме pip-audit падает на editable-установке
    # самого проекта (его нет на PyPI) и НЕ записывает отчёт. Непроверенные
    # зависимости при этом попадают в отчёт с skip_reason — их блокирует
    # scan(), а не сканер.
    cmd = [scanner, "--format", "json", "--output", str(report)]
    for advisory in INLINE_IGNORED_ADVISORIES:
        cmd.extend(["--ignore-vuln", advisory])
    try:
        proc = subprocess.run(  # noqa: S603 — команда собирается из фиксированных аргументов
            cmd, capture_output=True, text=True, check=False, timeout=SCANNER_TIMEOUT_S
        )
    except FileNotFoundError:
        return None, f"сканер не найден: {scanner}"
    except subprocess.TimeoutExpired:
        return None, f"таймаут сканирования ({SCANNER_TIMEOUT_S} с)"
    except OSError as exc:
        return None, f"не удалось запустить сканер: {exc}"
    tail = [
        line for line in (proc.stderr or proc.stdout or "").splitlines() if line.strip()
    ]
    return proc.returncode, (tail[-1].strip() if tail else "")


def _parse_report(path: Path, ignored: frozenset[str]) -> ParsedReport | None:
    """Разобрать JSON-отчёт pip-audit.

    Запись с ``skip_reason`` — зависимость, которую сканер не проверил: она
    не входит в число проверенных пакетов и не считается «чистой».

    Args:
        path: Путь к отчёту.
        ignored: ID уязвимостей, которые не блокируют релиз.

    Returns:
        Разобранный отчёт либо ``None``, если отчёта нет, он нечитаем или не
        содержит ни одной зависимости (fail-closed).
    """
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None
    if not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    dependencies = data.get("dependencies")
    if not isinstance(dependencies, list) or not dependencies:
        return None

    packages = 0
    affected = 0
    found = 0
    blocking = 0
    skipped: list[tuple[str, str]] = []
    for dep in dependencies:
        if not isinstance(dep, dict):
            continue
        if dep.get("skip_reason"):
            skipped.append((str(dep.get("name", "n/a")), str(dep["skip_reason"])))
            continue
        packages += 1
        vulns = dep.get("vulns") or []
        if not isinstance(vulns, list):
            continue
        if vulns:
            affected += 1
        for vuln in vulns:
            if not isinstance(vuln, dict):
                continue
            found += 1
            if str(vuln.get("id", "")) not in ignored:
                blocking += 1
    return ParsedReport(packages, affected, found, blocking, skipped)


def scan(*, report: Path, allowlist: Path, scanner: str) -> AuditStatus:
    """Запустить сканирование зависимостей и классифицировать исход.

    Старый отчёт сканирования удаляется **до** запуска: иначе результат
    прошлого окружения молча переиспользовался бы как «свежий» (тот же
    pitfall, что закрыт в ``make/security.mk`` для ``sbom-diff-gate``).

    Args:
        report: Путь к JSON-отчёту сканирования.
        allowlist: Путь к canonical allowlist уязвимостей.
        scanner: Имя или путь к исполняемому файлу сканера.

    Returns:
        Классификация исхода сканирования.
    """
    ignored = _load_allowlist(allowlist)
    scanner_path = _resolve_scanner(scanner)
    if scanner_path is None:
        return AuditStatus(
            status=STATUS_ERROR,
            report=str(report),
            detail=f"сканер '{scanner}' не найден (PATH и каталог интерпретатора)",
        )

    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)

    exit_code, detail = _run_scanner(scanner_path, report)
    parsed = _parse_report(report, ignored)
    if parsed is None:
        reason = "отчёт сканирования не создан или нечитаем"
        if detail:
            reason = f"{reason}: {detail}"
        return AuditStatus(
            status=STATUS_ERROR,
            scanner_exit_code=exit_code,
            report=str(report),
            detail=reason,
        )

    skipped = [{"name": name, "reason": cause} for name, cause in parsed.skipped]
    # Полнота сканирования важнее перечня находок: пока есть непроверенная
    # зависимость, список уязвимостей нельзя считать полным. Терпится только
    # один ожидаемый пропуск — сам проект (его нет на PyPI).
    project = _project_name()
    unaudited = sorted(
        {name for name, _ in parsed.skipped if _normalize_name(name) != project}
    )
    if unaudited or parsed.packages == 0:
        reason = (
            "сканер не проверил зависимости: " + ", ".join(unaudited)
            if unaudited
            else "в отчёте нет ни одной проверенной зависимости"
        )
        return AuditStatus(
            status=STATUS_ERROR,
            vulnerabilities_found=parsed.vulnerabilities_found,
            packages=parsed.packages,
            packages_affected=parsed.packages_affected,
            scanner_exit_code=exit_code,
            report=str(report),
            skipped=skipped,
            detail=reason,
        )

    packages, affected = parsed.packages, parsed.packages_affected
    found, blocking = parsed.vulnerabilities_found, parsed.vulnerabilities_blocking
    if blocking > 0:
        return AuditStatus(
            status=STATUS_VULNERABILITIES,
            vulnerabilities=blocking,
            vulnerabilities_found=found,
            packages=packages,
            packages_affected=affected,
            scanner_exit_code=exit_code,
            report=str(report),
            skipped=skipped,
            detail=(
                f"найдено {blocking} неигнорируемых уязвимостей "
                f"в {affected} пакетах (всего найдено {found})"
            ),
        )
    # Коды сканера: 0 — завершён без находок, 1 — завершён с находками (так
    # сигналят часть версий pip-audit). Всё остальное, включая None (не
    # запущен / таймаут), — сканирование не состоялось целиком: отчёту верить
    # нельзя, даже если в нём есть allowlist'ные находки (раньше fail-closed
    # срабатывал лишь при нулевых находках).
    scanner_failed = exit_code is None or exit_code not in (0, 1)
    if scanner_failed or (found == 0 and exit_code != 0):
        if scanner_failed:
            how = "без кода возврата" if exit_code is None else f"с кодом {exit_code}"
            reason = f"сканер завершился {how} — сканирование не состоялось целиком"
        else:
            reason = (
                f"сканер завершился с кодом {exit_code}, а уязвимостей в отчёте нет"
            )
        if detail:
            reason = f"{reason}: {detail}"
        return AuditStatus(
            status=STATUS_ERROR,
            vulnerabilities_found=found,
            packages=packages,
            packages_affected=affected,
            scanner_exit_code=exit_code,
            report=str(report),
            skipped=skipped,
            detail=reason,
        )
    if found:
        clean_detail = (
            f"блокирующих уязвимостей нет: {found} в allowlist ({packages} пакетов)"
        )
    else:
        clean_detail = (
            f"уязвимостей не обнаружено ({packages} пакетов)"
            if packages
            else "уязвимостей не обнаружено"
        )
    if skipped:
        clean_detail += "; без аудита: сам проект"
    return AuditStatus(
        status=STATUS_CLEAN,
        vulnerabilities_found=found,
        packages=packages,
        packages_affected=affected,
        scanner_exit_code=exit_code,
        report=str(report),
        skipped=skipped,
        detail=clean_detail,
    )


def write_status(status: AuditStatus, path: Path) -> None:
    """Записать классификацию в машинно-читаемый status-файл.

    Args:
        status: Классификация исхода.
        path: Путь к status-файлу.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(status), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def gate(status_path: Path) -> int:
    """Проверить сохранённую классификацию аудита (обязательный гейт).

    Args:
        status_path: Путь к status-файлу сканирования.

    Returns:
        0 — аудит чист; 1 — найдены уязвимости; 2 — сканирование не
        состоялось (включая отсутствие/битость status-файла).
    """
    if not status_path.is_file():
        print(
            f"::error::статус аудита зависимостей отсутствует: {status_path} — "
            "сканирование не состоялось",
            file=sys.stderr,
        )
        return EXIT_ERROR
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(
            f"::error::статус аудита зависимостей нечитаем ({exc}) — "
            "сканирование не состоялось",
            file=sys.stderr,
        )
        return EXIT_ERROR
    if not isinstance(data, dict):
        print(
            "::error::статус аудита зависимостей имеет неверный формат — "
            "сканирование не состоялось",
            file=sys.stderr,
        )
        return EXIT_ERROR

    status = str(data.get("status", ""))
    detail = str(data.get("detail", ""))
    if status == STATUS_CLEAN:
        print(f"pip-audit: чисто ({detail})")
        return EXIT_CLEAN
    if status == STATUS_VULNERABILITIES:
        print(
            f"::error::аудит зависимостей: найдены уязвимости ({detail})",
            file=sys.stderr,
        )
        return EXIT_VULNERABILITIES
    print(
        f"::error::аудит зависимостей не состоялся: {detail or status or 'нет данных'}",
        file=sys.stderr,
    )
    return EXIT_ERROR


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию ``sys.argv[1:]``).

    Returns:
        0 — чисто; 1 — уязвимости; 2 — ошибка сканирования.
    """
    parser = argparse.ArgumentParser(
        description="Гейт аудита зависимостей (pip-audit) для release-workflow"
    )
    parser.add_argument(
        "--report",
        default=DEFAULT_REPORT,
        help=f"Путь к JSON-отчёту pip-audit (по умолчанию {DEFAULT_REPORT})",
    )
    parser.add_argument(
        "--status-out",
        default=DEFAULT_STATUS_OUT,
        help=(
            "Путь к машинно-читаемой классификации исхода "
            f"(по умолчанию {DEFAULT_STATUS_OUT})"
        ),
    )
    parser.add_argument(
        "--allowlist",
        default=str(DEFAULT_ALLOWLIST),
        help=(f"Canonical allowlist уязвимостей (по умолчанию {DEFAULT_ALLOWLIST})"),
    )
    parser.add_argument(
        "--scanner",
        default="pip-audit",
        help="Имя или путь к исполняемому файлу сканера (по умолчанию pip-audit)",
    )
    parser.add_argument(
        "--gate-status",
        default=None,
        help=(
            "Режим гейта: проверить сохранённую классификацию и завершиться "
            "0 только при статусе CLEAN"
        ),
    )
    args = parser.parse_args(argv)

    if args.gate_status:
        return gate(Path(args.gate_status))

    status = scan(
        report=Path(args.report), allowlist=Path(args.allowlist), scanner=args.scanner
    )
    write_status(status, Path(args.status_out))
    print(f"pip-audit: {status.status} — {status.detail}")
    print(f"  отчёт:  {status.report}")
    print(f"  статус: {args.status_out}")
    if status.status == STATUS_CLEAN:
        return EXIT_CLEAN
    if status.status == STATUS_VULNERABILITIES:
        return EXIT_VULNERABILITIES
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
