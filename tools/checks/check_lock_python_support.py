"""Гейт: каждый пакет ``uv.lock`` заявляет поддержку интерпретатора проекта.

uv не хранит ``requires-python`` сторонних пакетов в lock. Верхняя граница
для резолвера «мягкая»: если среди кандидатов, удовлетворяющих остальным
ограничениям, нет версии, совместимой с интерпретатором, uv берёт
несовместимую — без ошибки и предупреждения.

Гейт читает метаданные PyPI для каждой записи lock и падает, если версия
пакета не допускает целевую версию Python. Требуется сеть (около 700
запросов к JSON API PyPI), поэтому запуск — ночной (``pre-prod-nightly``).
Быстрая проверка установленного окружения без сети —
``tests/unit/test_lock_python_support_gate.py``.

Exit-коды: ``0`` — все пакеты поддерживают целевую версию; ``1`` — есть
несовместимые; ``2`` — метаданные PyPI недоступны (fail-closed).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import tomllib
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packaging.specifiers import SpecifierSet

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCK = ROOT / "uv.lock"
PYPI_URL = "https://pypi.org/pypi/{name}/{version}/json"
FETCH_ATTEMPTS = 3
FETCH_WORKERS = 8

#: (имя, версия) -> requires-python; пустая строка, если пакет его не объявил.
Fetch = Callable[[str, str], str]


def locked_packages(lock_path: Path) -> list[tuple[str, str]]:
    """Пакеты lock, приходящие из реестра (локальные источники и проект исключены)."""
    data = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    return [
        (package["name"], package["version"])
        for package in data["package"]
        if package.get("source", {}).get("registry")
    ]


def fetch_requires_python(name: str, version: str) -> str:
    """``requires-python`` версии пакета по метаданным PyPI.

    Returns:
        Спецификатор или пустая строка, если пакет его не объявил.

    Raises:
        OSError: метаданные недоступны или не разбираются после всех попыток.

    """
    url = PYPI_URL.format(name=name, version=version)
    error: Exception | None = None
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310 — https, хост из константы
                info = json.load(response)["info"]
            return info.get("requires_python") or ""
        except (OSError, ValueError, KeyError) as exc:
            # OSError — сеть и HTTP-статусы (URLError, HTTPError), ValueError —
            # битый JSON (JSONDecodeError), KeyError — нет поля info.
            error = exc
            time.sleep(attempt)
    raise OSError(f"{name} {version}: {error}") from error


def unsupported(
    packages: Iterable[tuple[str, str]], target: str, fetch: Fetch
) -> list[str]:
    """Пакеты, чей ``requires-python`` не допускает версию ``target``.

    Raises:
        OSError: метаданные хотя бы одного пакета недоступны.

    """
    items = list(packages)
    pool = ThreadPoolExecutor(max_workers=FETCH_WORKERS)
    try:
        declared = list(pool.map(lambda item: fetch(*item), items))
    except BaseException:
        # Не давать очереди из сотен запросов дорабатывать после первой ошибки.
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)
    found = []
    for (name, version), requires_python in zip(items, declared, strict=True):
        if requires_python and not SpecifierSet(requires_python).contains(
            target, prereleases=True
        ):
            found.append(f"{name} {version} (requires-python {requires_python})")
    return sorted(found)


def run(lock_path: Path, target: str, fetch: Fetch = fetch_requires_python) -> int:
    """Прогон гейта; возвращает exit-код."""
    packages = locked_packages(lock_path)
    print(f"пакетов в lock: {len(packages)}; целевая версия Python: {target}")
    try:
        found = unsupported(packages, target, fetch)
    except OSError as exc:
        print(f"FAIL: метаданные PyPI недоступны, поддержка не подтверждена: {exc}")
        return 2
    for line in found:
        print(f"ERROR: не поддерживает Python {target}: {line}")
    if found:
        print(f"FAIL: {len(found)} пакет(ов) не поддерживают Python {target}")
        return 1
    print(f"OK: все пакеты lock заявляют поддержку Python {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--lock", type=Path, default=DEFAULT_LOCK, help="путь к uv.lock"
    )
    parser.add_argument(
        "--python",
        default=".".join(map(str, sys.version_info[:3])),
        help="целевая версия Python (по умолчанию — интерпретатор запуска)",
    )
    args = parser.parse_args(argv)
    return run(args.lock, args.python)


if __name__ == "__main__":
    sys.exit(main())
