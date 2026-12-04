"""Regression tests для dlq_bridge relocation.

Покрывает:
1. `src/backend/infrastructure/di_bridge/dlq.py` exists.
2. `infrastructure_locator` imports из new location.
3. `pii_erase.py` (the SECOND caller) imports из new location.
4. 2 entries removed from allowlist.
"""

from __future__ import annotations

import importlib
import inspect
import re
import sys
from pathlib import Path

from src.backend.core.di.providers import resolve_module


class TestDlqBridgeMoved:
    """Verify dlq_bridge relocated to infrastructure layer."""

    def test_new_location_exists(self) -> None:
        """`src/backend/infrastructure/di_bridge/dlq.py` exists."""
        new_path = Path("src/backend/infrastructure/di_bridge/dlq.py")
        assert new_path.exists(), (
            f"DLQ bridge должен быть moved to {new_path} "
            f"(Sprint 42 Item 2: relocate from core/ → infrastructure/)"
        )

    def test_old_location_removed(self) -> None:
        """`src/backend/core/di/providers/dlq_bridge.py` REMOVED."""
        old_path = Path("src/backend/core/di/providers/dlq_bridge.py")
        assert not old_path.exists()

    def test_new_location_importable(self) -> None:
        """New dlq module imports successfully."""
        sys.modules.pop("src.backend.infrastructure.di_bridge.dlq", None)
        module = importlib.import_module("src.backend.infrastructure.di_bridge.dlq")
        # Verify exports still present
        assert hasattr(module, "get_dlq_envelope_class")
        assert hasattr(module, "get_dlq_reason_class")

    def test_get_dlq_envelope_class_callable(self) -> None:
        """get_dlq_envelope_class returns DLQ envelope class."""
        from src.backend.infrastructure.di_bridge.dlq import get_dlq_envelope_class

        cls = get_dlq_envelope_class()
        assert cls is not None


class TestInfrastructureLocatorMigrated:
    """Verify infrastructure_locator uses new dlq bridge location."""

    def test_locator_imports_from_new_path(self) -> None:
        """infrastructure_locator imports из new dlq location."""
        text = Path(
            "src/backend/core/di/providers/infrastructure_locator.py"
        ).read_text(encoding="utf-8")
        assert "from src.backend.infrastructure.di_bridge.dlq import" in text, (
            "infrastructure_locator должна import из new location "
            "(Sprint 42 Item 2 migration)"
        )
        assert "from src.backend.core.di.providers.dlq_bridge" not in text


class TestPiiEraseMigrated:
    """Verify pii_erase.py (the SECOND caller) uses new dlq location."""

    def test_pii_erase_imports_from_new_path(self) -> None:
        """pii_erase ходит в dlq через DI-провайдер.

               Прямой импорт заменён на ``get_dlq_envelope_class_provider``. Провайдер
               доступен через публичный фасад ``core.di.providers.cache``, а его
               определение переехало в ``core/di/providers/workflow/_dlq.py``
        — ``cache.py`` теперь только реэкспортирует его.

               Раньше тест матчил строку ``resolve_module("di_bridge.dlq")`` именно в
               ``cache.py``, что ломалось на каждом переезсе провайдера. Теперь
               проверяется сам контракт: символ доступен через фасад, определение
               резолвит нужный модуль, и модуль отдаёт accessor-функции.
        """
        text = Path(
            "src/backend/dsl/engine/processors/security/pii_erase.py"
        ).read_text(encoding="utf-8")
        assert "get_dlq_envelope_class_provider" in text, (
            "pii_erase.py должна ходить в dlq через DI-провайдер (S87 M2-#11 migration)"
        )
        # Архитектурное правило S87: конкретный DLQ-модуль доступен ТОЛЬКО
        # через DI-провайдер. Проверяются ПУТИ ИМПОРТА, а не имена символов:
        # проверка по имени не ловит возврат к прямому импорту, т.к. символ
        # провайдера всё равно остаётся в точке вызова (и может быть заaliасен).
        concrete_dlq = re.compile(
            r"(?:infrastructure\.di_bridge\.dlq|messaging\.dlq_base|di_bridge\.dlq)"
        )
        offenders = [
            f"{i}: {line.strip()}"
            for i, line in enumerate(text.splitlines(), 1)
            if re.match(r"\s*(from|import)\s", line) and concrete_dlq.search(line)
        ]
        assert not offenders, (
            f"pii_erase.py импортирует конкретный DLQ-модуль напрямую, минуя "
            f"DI-провайдер: {offenders}"
        )

        # 1. Символ доступен через канонический публичный фасад.
        from src.backend.core.di.providers import cache as cache_providers

        provider = cache_providers.get_dlq_envelope_class_provider
        assert callable(provider), (
            "core.di.providers.cache обязан реэкспортировать "
            "get_dlq_envelope_class_provider"
        )

        # 2. Его определение резолвит di_bridge.dlq (путь мог смениться,
        #    но резолвимый модуль — тот же).
        source_file = Path(inspect.getsourcefile(provider) or "")
        assert 'resolve_module("di_bridge.dlq")' in source_file.read_text(
            encoding="utf-8"
        ), f"{source_file.name} должен резолвить di_bridge.dlq"

        # 3. Резолвимый модуль реально отдаёт accessor-функции.
        dlq_module = resolve_module("di_bridge.dlq")
        for accessor in ("get_dlq_envelope_class", "get_dlq_reason_class"):
            assert hasattr(dlq_module, accessor), (
                f"di_bridge.dlq должен экспортировать {accessor}"
            )


class TestAllowlistReduction:
    """Verify 2 entries removed from allowlist."""

    def test_dlq_bridge_entries_removed(self) -> None:
        """2 dlq_bridge entries removed from allowlist."""
        text = Path("tools/check_layers_allowlist.txt").read_text(encoding="utf-8")
        dlq_lines = [
            line
            for line in text.splitlines()
            if line.startswith("#") is False and "dlq_bridge" in line
        ]
        assert len(dlq_lines) == 0, (
            f"All dlq_bridge entries should be removed, found: {dlq_lines}"
        )
