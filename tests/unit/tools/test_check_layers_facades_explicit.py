"""Линтер слоёв: cross-layer импорты фасадов core — только по явному allowlist.

До правки ``_check_file`` пропускал любые импорты из ``core/api/*.py``,
``/core/di/providers/*`` и файлов с ``facade`` в имени. Любой новый импорт
из infrastructure в ``*facade*.py`` проходил CI молча — «0 нарушений слоёв»
держался на исключениях по имени файла. Теперь каждое разрешение — запись в
``tools/check_layers_allowlist.txt``: новая зависимость ломает гейт, а
исчезнувшая запись ревёт как stale.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# tools/ не является Python package — подключаем через path manipulation.
TOOLS_DIR = Path(__file__).resolve().parents[3] / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import check_layers  # noqa: E402 — как в test_check_layers_lazy_imports.py

_FACADE_PATHS = (
    "backend/core/api/__init__.py",
    "backend/core/api/security.py",
    "backend/core/di/providers/cache.py",
    "backend/core/audit/facade/audit_service.py",
    "backend/core/frontend_facade.py",
)


@pytest.mark.parametrize("rel", _FACADE_PATHS)
def test_cross_layer_import_in_facade_file_is_a_violation(
    tmp_path: Path, rel: str
) -> None:
    """Имя файла больше не даёт иммунитет: импорт фиксируется как нарушение."""
    root = tmp_path / "src"
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "from src.backend.infrastructure.cache import redis_cache\n", encoding="utf-8"
    )

    violations = check_layers._check_file(target, root)

    assert violations == [
        (target.as_posix(), "core", "src.backend.infrastructure.cache")
    ]


def test_exception_by_module_name_is_untouched(tmp_path: Path) -> None:
    """Явный список ``CORE_LAZY_PROXY_EXCEPTIONS`` (по имени модуля) работает как раньше."""
    root = tmp_path / "src"
    target = root / "backend" / "core" / "io" / "__init__.py"
    target.parent.mkdir(parents=True)
    target.write_text("from src.backend.services.io import Indexer\n", encoding="utf-8")

    assert check_layers._check_file(target, root) == []
