#!/usr/bin/env python3
"""Гейт карты test-suites → workflow.

Зачем
-----
Основной CI-прогон (``tools/run_coverage_grouped.sh``) выполняет НЕ все
каталоги ``tests/<subdir>/``. Часть наборов вынесена в отдельные workflow,
часть исключена осознанно (ADR-0453), часть просто не запускается. Без
явной карты состояние «какие наборы реально выполняются» не читается ни
из лога CI, ни из артефактов.

Этот гейт проверяет карту ``config/test_suites.yml``:

* каждый каталог ``tests/<subdir>/`` описан в карте;
* для ``status: run`` указан существующий workflow/скрипт (файл проверяется
  на диске), а для опционального ``evidence`` — что указанный фрагмент
  действительно есть в этом файле;
* для ``status: not_run`` указана непустая причина;
* статус сверен с планом основного раннера (``--list-groups``): раннер —
  источник правды о том, что выполняется, поэтому изменение списка
  исключений без правки карты ломает гейт.

Использование::

    python tools/checks/check_test_suite_map.py
    python tools/checks/check_test_suite_map.py --map config/test_suites.yml

Сеть не используется, тяжёлые зависимости не нужны (только PyYAML и
стандартная библиотека). Проверка занимает доли секунды: ``--list-groups``
не запускает pytest.

Код возврата: 0 — карта согласована с репозиторием; 1 — нарушения;
2 — ошибка конфигурации (карта не читается, план раннера недоступен).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

#: Корень репозитория (tools/checks/<файл> → ../../..).
PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: Карта наборов по умолчанию.
DEFAULT_MAP = PROJECT_ROOT / "config" / "test_suites.yml"

#: Основной раннер CI: план групп берётся из него (--list-groups).
MAIN_RUNNER = "tools/run_coverage_grouped.sh"

#: Каталоги под tests/, которые наборами тестов не являются.
IGNORED_DIRS = frozenset({"__pycache__"})

#: Допустимые статусы набора.
VALID_STATUSES = frozenset({"run", "not_run"})


def load_map(path: Path) -> dict[str, Any]:
    """Загрузить карту наборов.

    Args:
        path: Путь к YAML-файлу карты.

    Returns:
        Разобранная карта (словарь).

    Raises:
        OSError: Файл не читается.
        ValueError: Корень карты не является словарём.
        yaml.YAMLError: Файл не является корректным YAML.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("корень карты должен быть словарём")
    return data


def discover_suites(tests_dir: Path) -> set[str]:
    """Собрать каталоги наборов верхнего уровня (``tests/<subdir>/``).

    Args:
        tests_dir: Каталог ``tests/``.

    Returns:
        Множество путей вида ``tests/<subdir>``.
    """
    if not tests_dir.is_dir():
        return set()
    return {
        f"tests/{entry.name}"
        for entry in tests_dir.iterdir()
        if entry.is_dir() and entry.name not in IGNORED_DIRS
    }


def runner_plan(runner: Path, cwd: Path) -> tuple[dict[str, str], set[str]]:
    """Получить план групп основного раннера.

    Args:
        runner: Путь к ``tools/run_coverage_grouped.sh``.
        cwd: Рабочий каталог запуска раннера.

    Returns:
        Кортеж ``(имя группы → путь набора, множество исключённых наборов)``.

    Raises:
        RuntimeError: Раннер недоступен или вернул ненулевой код.
    """
    bash = shutil.which("bash")
    if bash is None:
        raise RuntimeError("bash не найден в PATH — план групп недоступен")
    try:
        proc = subprocess.run(  # noqa: S603 — фиксированная команда
            [bash, str(runner), "--list-groups"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"не удалось получить план групп: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(
            f"раннер вернул код {proc.returncode}: {proc.stderr.strip()}"
        )

    planned: dict[str, str] = {}
    excluded: set[str] = set()
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if parts[0] == "planned" and len(parts) == 3:
            planned[parts[1]] = parts[2]
        elif parts[0] == "excluded" and len(parts) == 2:
            excluded.add(parts[1])
    return planned, excluded


def covers(planned: dict[str, str], suite: str) -> bool:
    """Покрывает ли план раннера набор.

    Args:
        planned: Отображение «имя группы → путь набора».
        suite: Путь набора (``tests/<subdir>``).

    Returns:
        True, если план выполняет сам каталог или его подкаталоги.
    """
    prefix = suite + "/"
    return any(path == suite or path.startswith(prefix) for path in planned.values())


def check_suite(
    name: str, entry: Any, planned: dict[str, str], root: Path
) -> list[str]:
    """Проверить одну запись карты.

    Args:
        name: Ключ записи (путь набора).
        entry: Значение записи.
        planned: План групп раннера.
        root: Корень репозитория.

    Returns:
        Список нарушений (пустой список — запись корректна).
    """
    issues: list[str] = []
    if not name.startswith("tests/") or name.count("/") != 1:
        return [f"{name}: ключ должен быть путём вида 'tests/<набор>'"]
    if not (root / name).is_dir():
        return [f"{name}: каталог не существует"]
    if not isinstance(entry, dict):
        return [f"{name}: запись должна быть словарём"]

    status = entry.get("status")
    if status not in VALID_STATUSES:
        return [
            f"{name}: status должен быть одним из {sorted(VALID_STATUSES)}, "
            f"получено {status!r}"
        ]

    reason = str(entry.get("reason") or "").strip()
    executions = entry.get("executions") or []
    if not isinstance(executions, list):
        return [f"{name}: executions должен быть списком"]

    if status == "not_run" and not reason:
        issues.append(f"{name}: для not_run нужна непустая причина")
    if status == "run" and not executions:
        issues.append(
            f"{name}: для run нужен хотя бы один адрес выполнения (executions)"
        )

    runner_addressed = False
    for execution in executions:
        if not isinstance(execution, dict):
            issues.append(f"{name}: элемент executions должен быть словарём")
            continue
        file_path = str(execution.get("file") or "").strip()
        if not file_path:
            issues.append(f"{name}: у адреса выполнения не указан 'file'")
            continue
        target = root / file_path
        if not target.is_file():
            issues.append(
                f"{name}: адрес выполнения ссылается на несуществующий файл: {file_path}"
            )
            continue
        if file_path == MAIN_RUNNER:
            runner_addressed = True
        evidence = str(execution.get("evidence") or "").strip()
        if evidence and evidence not in target.read_text(encoding="utf-8"):
            issues.append(
                f"{name}: в {file_path} нет фрагмента {evidence!r} — "
                "связь с набором не подтверждена"
            )
        group = str(execution.get("group") or "").strip()
        if group:
            planned_path = planned.get(group)
            if planned_path is None:
                issues.append(f"{name}: группа {group!r} отсутствует в плане раннера")
            elif planned_path != name and not planned_path.startswith(name + "/"):
                issues.append(
                    f"{name}: группа {group!r} в плане раннера указывает на {planned_path!r}"
                )

    covered = covers(planned, name)
    if status == "not_run" and covered:
        issues.append(f"{name}: помечен как not_run, но основной прогон его выполняет")
    if status == "run" and covered and not runner_addressed:
        issues.append(
            f"{name}: основной прогон выполняет набор, но в карте не указан {MAIN_RUNNER}"
        )
    if status == "run" and runner_addressed and not covered:
        issues.append(
            f"{name}: карта указывает {MAIN_RUNNER}, но план раннера его не содержит"
        )
    return issues


def check_map(
    map_data: dict[str, Any],
    suites: set[str],
    planned: dict[str, str],
    excluded: set[str],
    root: Path,
) -> list[str]:
    """Проверить карту целиком.

    Args:
        map_data: Разобранная карта.
        suites: Каталоги наборов, найденные в репозитории.
        planned: План групп раннера.
        excluded: Наборы, исключённые раннером.
        root: Корень репозитория.

    Returns:
        Список нарушений (пустой список — карта корректна).
    """
    entries = map_data.get("suites")
    if not isinstance(entries, dict) or not entries:
        return ["карта не содержит непустой секции 'suites'"]

    issues: list[str] = []
    for name, entry in entries.items():
        issues.extend(check_suite(str(name), entry, planned, root))
    for suite in sorted(suites - set(entries)):
        issues.append(f"{suite}: каталог не покрыт картой")
    for suite in sorted(excluded - set(entries)):
        issues.append(f"{suite}: раннер исключает набор, но в карте он не описан")
    return issues


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию ``sys.argv[1:]``).

    Returns:
        0 — карта корректна; 1 — нарушения; 2 — ошибка конфигурации.
    """
    parser = argparse.ArgumentParser(
        description="Проверка карты test-suites → workflow"
    )
    parser.add_argument(
        "--map",
        default=str(DEFAULT_MAP),
        help=f"Путь к карте наборов (по умолчанию {DEFAULT_MAP})",
    )
    parser.add_argument("--root", default=str(PROJECT_ROOT), help="Корень репозитория")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    map_path = Path(args.map)
    if not map_path.is_absolute():
        map_path = root / map_path
    if not map_path.is_file():
        print(f"ОШИБКА: карта не найдена: {map_path}", file=sys.stderr)
        return 2

    try:
        map_data = load_map(map_path)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"ОШИБКА: карта не читается: {exc}", file=sys.stderr)
        return 2

    try:
        planned, excluded = runner_plan(root / MAIN_RUNNER, root)
    except RuntimeError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2

    suites = discover_suites(root / "tests")
    issues = check_map(map_data, suites, planned, excluded, root)

    if issues:
        print(f"Карта test-suites: НАРУШЕНИЙ {len(issues)}", file=sys.stderr)
        for issue in issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    print(
        f"Карта test-suites: PASS "
        f"({len(suites)} наборов описано, {len(planned)} групп в раннере, "
        f"{len(excluded)} наборов исключено)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
