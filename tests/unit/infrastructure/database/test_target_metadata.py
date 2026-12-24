"""Целевые метаданные миграций: сбой загрузки моделей плагинов заметен, но не ломает миграции.

Миграции не должны падать из-за обнаружения плагинов, но неполные метаданные
означают, что автогенерация не увидит дрейф таблиц плагинов — такой сбой
обязан логироваться предупреждением.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from src.backend.infrastructure.database.migrations import target_metadata

_DISCOVERY = "src.backend.services.plugins.loader.load_plugin_manifests_for_migrations"


class _WarningLog:
    """Собирает предупреждения вместо логгера."""

    def __init__(self) -> None:
        self.messages: list[tuple[Any, ...]] = []

    def warning(self, *args: Any) -> None:
        self.messages.append(args)


def _fake_discovery(*module_paths: str) -> Callable[[Any], list[Any]]:
    def discover(_root: Any) -> list[Any]:
        return [
            SimpleNamespace(
                manifest=SimpleNamespace(name="plugin", models_module=(path,))
            )
            for path in module_paths
        ]

    return discover


def test_failed_plugin_model_is_logged_as_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Модель плагина падает с ошибкой, отличной от ImportError: предупреждение,
    остальные модели плагина загружаются.
    """
    log = _WarningLog()
    real_import = importlib.import_module
    loaded: list[str] = []

    def fake_import(module_path: str) -> Any:
        if module_path in ("ext.broken.domain.models", "ext.ok.domain.models"):
            loaded.append(module_path)
            if module_path == "ext.broken.domain.models":
                raise ValueError("настройки плагина не заданы")
            return SimpleNamespace()
        return real_import(module_path)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    monkeypatch.setattr(
        _DISCOVERY, _fake_discovery("ext.broken.domain.models", "ext.ok.domain.models")
    )
    monkeypatch.setattr(target_metadata, "_logger", log)

    target_metadata.load_target_metadata()

    assert loaded == ["ext.broken.domain.models", "ext.ok.domain.models"]
    assert len(log.messages) == 1, "сбой загрузки модели плагина должен быть заметен"
    assert "ext.broken.domain.models" in log.messages[0]
    assert "ValueError" in log.messages[0]


def test_failed_discovery_is_logged_and_keeps_core_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Обнаружение манифестов упало: предупреждение, метаданные ядра возвращаются."""

    def broken_discovery(_root: Any) -> list[Any]:
        raise RuntimeError("манифесты не читаются")

    log = _WarningLog()
    monkeypatch.setattr(_DISCOVERY, broken_discovery)
    monkeypatch.setattr(target_metadata, "_logger", log)

    tables = set(target_metadata.load_target_metadata().tables)

    assert len(log.messages) == 1
    assert "RuntimeError" in log.messages[0]
    assert "dsl_snapshots" in tables


def test_tables_without_orm_and_rulesets_are_targets() -> None:
    """Таблицы, создаваемые миграциями, есть в целевых метаданных — иначе
    автогенерация предлагает их удалить."""
    tables = set(target_metadata.load_target_metadata().tables)

    assert {
        "audit_log_immutable",
        "dlq_inbox",
        "rule_engine_rulesets",
        "streaming_watermarks",
        "workflow_state",
    } <= tables
    # Continuum версионирует только модели с ``__versioned__``.
    assert "rule_engine_rulesets_version" not in tables


def test_workflow_state_is_loaded_from_its_model() -> None:
    """``workflow_state`` приходит из своей ORM-модели, а не из второго объявления.

    Модель живёт вне пакета моделей ядра. Без её загрузки ``alembic check``
    предлагал удалить таблицу; отдельное описание таблицы на том же ``metadata``
    ломало импорт модели («Table 'workflow_state' is already defined»).
    """
    tables = target_metadata.load_target_metadata().tables

    from src.backend.infrastructure.workflow.saga_state import WorkflowState

    assert tables["workflow_state"] is WorkflowState.__table__
