"""Гейт: пакеты из ``uv.lock`` заявляют поддержку интерпретатора проекта.

Зачем
-----
Для uv верхняя граница ``requires-python`` зависимости — «мягкая»:
если среди кандидатов, удовлетворяющих остальным ограничениям, нет версии,
совместимой с интерпретатором, резолвер берёт несовместимую — без ошибки
и предупреждения. Так массовое обновление lock подняло numpy до 2.5 и
молча откатило ``presidio-analyzer`` (новые версии требуют ``numpy<2.5``)
до версии с ``requires-python >=3.10,<3.14``, тогда как проект работает
на Python 3.14.

Что считается нарушением
------------------------
Установленный дистрибутив, чьи имя и версия совпадают с записью в
``uv.lock``, объявляет ``Requires-Python``, не допускающий версию
интерпретатора, на котором выполняется тест. Проверяются метаданные
реально установленных пакетов (``importlib.metadata``): uv не хранит
``requires-python`` сторонних пакетов в lock.

Пакеты вне lock (поставленные вручную) гейт не затрагивает: речь только
о воспроизводимом наборе, окружение разработчика может быть шире.

Ограничение: проверяются только установленные пакеты. Состав окружения
задают extras шага ``uv sync``, поэтому пакет из невыбранного extra гейт
не видит. Весь lock без установки проверяет ночной
``tools/checks/check_lock_python_support.py`` по метаданным PyPI.
"""

from __future__ import annotations

import platform
import tomllib
from importlib import metadata
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
UV_LOCK = REPO_ROOT / "uv.lock"


def _locked_registry_packages() -> set[tuple[str, str]]:
    """Пакеты из lock, приходящие из реестра (локальные и сам проект исключены)."""
    data = tomllib.loads(UV_LOCK.read_text(encoding="utf-8"))
    return {
        (canonicalize_name(package["name"]), package["version"])
        for package in data["package"]
        if package.get("source", {}).get("registry")
    }


def test_locked_packages_declare_support_for_running_python() -> None:
    """Каждый установленный пакет из lock допускает версию интерпретатора."""
    running = platform.python_version()
    locked = _locked_registry_packages()
    checked = 0
    incompatible: list[str] = []

    for dist in metadata.distributions():
        key = (canonicalize_name(dist.metadata["Name"]), dist.version)
        if key not in locked:
            continue
        checked += 1
        requires_python = dist.metadata.get("Requires-Python")
        if requires_python and not SpecifierSet(requires_python).contains(
            running, prereleases=True
        ):
            incompatible.append(
                f"{key[0]} {key[1]} (requires-python {requires_python})"
            )

    assert checked, (
        "ни один пакет из uv.lock не установлен — окружение вне lock, гейт неприменим"
    )
    assert not incompatible, (
        f"пакеты из uv.lock не заявляют поддержку Python {running}: "
        + ", ".join(sorted(incompatible))
    )
