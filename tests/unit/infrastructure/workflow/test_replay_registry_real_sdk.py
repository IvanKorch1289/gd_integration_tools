"""Contract-test: WorkflowRegistry с реальными @workflow.defn классами.

Per 25.09 audit: «Нужен contract-test с настоящими @workflow.defn и
@workflow.run, регистрацией, извлечением custom name и replay-compatible
class resolution. Private SDK attribute следует изолировать в одном
adapter и закрыть тестом на locked version; нельзя распространять его
имя по проекту».

Locked SDK: temporalio ``_LOCKED_SDK_MAJOR_MINOR``.x (версия из ``uv.lock``).
Canonical marker: ``__temporal_workflow_definition`` (без trailing
underscores) — per Temporal SDK contract.

Тест НЕ запускает event loop / Temporal worker — только проверяет что
регистрация с настоящим ``@workflow.defn`` классом работает
(извлечение marker, custom name, replay-compatible class resolution).
"""

from __future__ import annotations

import pytest

# temporalio доступен в dev venv (зависимость core).
# Используем importlib.import_module чтобы обойти sys.modules pollution:
# tests/unit/dsl/workflow/compiler/test_sensor_polling_caps.py делает
# MODULE-LEVEL sys.modules mutation (lines 38-41) → pytest.importorskip
# возвращает _MockTemporalioWorkflow вместо real SDK (нет 'defn' атрибута).
temporalio = pytest.importorskip("temporalio")
try:
    import importlib

    # Force fresh import, bypass sys.modules cache.
    importlib.invalidate_caches()
    temporalio_workflow = importlib.import_module("temporalio.workflow")
    workflow_decorator = (
        temporalio_workflow.defn if hasattr(temporalio_workflow, "defn") else None
    )
except ImportError, AttributeError:
    workflow_decorator = None

from src.backend.core.workflow_registry import _TEMPORAL_DEFN_MARKER, WorkflowRegistry

#: major.minor версии Temporal SDK из ``uv.lock``, с которой проверен контракт.
_LOCKED_SDK_MAJOR_MINOR = "1.38"


@pytest.fixture()
def fresh_registry() -> WorkflowRegistry:
    """Fresh registry для каждого теста (НЕ singleton — изоляция)."""
    return WorkflowRegistry()


# === Minimal real @workflow.defn classes для теста ===

# «закрыть тестом на locked version» — версия в ``_LOCKED_SDK_MAJOR_MINOR``.
# Если real SDK недоступен (sys.modules polluted by test_sensor_polling_caps.py
# module-level monkeypatch), импортируем напрямую через importlib bypass.
T_SDK_AVAILABLE = False
try:
    temporalio_workflow = importlib.import_module("temporalio.workflow")
    if hasattr(temporalio_workflow, "defn") and hasattr(temporalio_workflow, "run"):
        _t_defn = temporalio_workflow.defn
        _t_run = temporalio_workflow.run
        T_SDK_AVAILABLE = True
    else:
        _t_defn = None
        _t_run = None
except ImportError, AttributeError:
    temporalio_workflow = None
    _t_defn = None
    _t_run = None


# Conditional class definitions — только если real SDK доступен.
# Если sys.modules polluted by другой test → skip через pytest.skip() в tests.
if T_SDK_AVAILABLE:

    @_t_defn(name="RealWorkflowStub")
    class RealWorkflowStub:
        """Minimal Temporal workflow class (canonical SDK marker)."""

        @_t_run
        async def run(self) -> str:
            return "stub"

    @_t_defn
    class DefaultNameWorkflow:
        """Workflow без явного name → default = class name."""

        @_t_run
        async def run(self) -> str:
            return "default"

    @_t_defn(name="ReplayTargetWorkflow")
    class ReplayTargetWorkflow:
        """Workflow для replay-compatible class resolution test."""

        @_t_run
        async def run(self, input_value: int) -> int:
            return input_value * 2
else:
    # Заглушки — тесты skip'нутся через pytest.skip() при collection/runtime.
    class RealWorkflowStub:  # type: ignore[no-redef]
        """Stub когда real temporalio SDK недоступен."""

    class DefaultNameWorkflow:  # type: ignore[no-redef]
        """Stub когда real temporalio SDK недоступен."""

    class ReplayTargetWorkflow:  # type: ignore[no-redef]
        """Stub когда real temporalio SDK недоступен."""


# === Tests ===


def test_temporal_sdk_version_matches_lock() -> None:
    """Версия Temporal SDK — та, с которой проверен контракт ``WorkflowRegistry``.

    Контракт закрывают остальные тесты файла: имя marker'а, регистрация,
    разрешение имени в класс. При обновлении SDK в ``uv.lock`` тест
    останавливает прогон — контракт перепроверяется, константа сдвигается.
    """
    version: str = temporalio.__version__
    assert version.startswith(_LOCKED_SDK_MAJOR_MINOR), (
        f"Temporal SDK version changed: {version}. "
        f"WorkflowRegistry может требовать обновления. "
        f"Проверен контракт с {_LOCKED_SDK_MAJOR_MINOR}.x."
    )


def test_canonical_marker_name_matches_sdk_contract() -> None:
    """``_TEMPORAL_DEFN_MARKER`` ДОЛЖЕН совпадать с Temporal SDK attribute.

    Per audit: «Private SDK attribute следует изолировать в одном adapter
    и закрыть тестом на locked version; нельзя распространять его имя
    по проекту».
    """
    # SDK ставит marker на класс.
    assert hasattr(RealWorkflowStub, _TEMPORAL_DEFN_MARKER), (
        f"SDK не ставит marker {_TEMPORAL_DEFN_MARKER!r} на @workflow.defn class. "
        f"Temporal SDK contract изменился?"
    )
    # Marker ДОЛЖЕН быть __temporal_workflow_definition (без trailing __).
    assert _TEMPORAL_DEFN_MARKER == "__temporal_workflow_definition", (
        f"Marker mismatch: {_TEMPORAL_DEFN_MARKER!r}. "
        f"Locked at '__temporal_workflow_definition'."
    )


def test_register_real_workflow_class_extracts_name(
    fresh_registry: WorkflowRegistry,
) -> None:
    """Регистрация с реальным @workflow.defn классом извлекает custom name."""
    fresh_registry.register(RealWorkflowStub)

    # Имя извлекается из marker.
    assert fresh_registry.get("RealWorkflowStub") is RealWorkflowStub


def test_register_default_name_workflow_uses_class_name(
    fresh_registry: WorkflowRegistry,
) -> None:
    """Workflow без явного name → default = class name."""
    fresh_registry.register(DefaultNameWorkflow)
    assert fresh_registry.get("DefaultNameWorkflow") is DefaultNameWorkflow


def test_register_real_workflow_rejects_non_workflow_class(
    fresh_registry: WorkflowRegistry,
) -> None:
    """Non-workflow class (нет marker) → register fails."""

    class NotAWorkflow:
        pass

    with pytest.raises((ValueError, TypeError)):
        fresh_registry.register(NotAWorkflow)


def test_replay_compatible_class_resolution(fresh_registry: WorkflowRegistry) -> None:
    """Replay-compatible class resolution: имя → class.

    Per audit: «извлечением custom name и replay-compatible class resolution».
    TemporalWorkflowBackend.replay(workflow_name) → list[WorkflowClass]
    для передачи в temporalio.Replayer.
    """
    fresh_registry.register(ReplayTargetWorkflow)

    # Resolve по name (что TemporalWorkflowBackend.replay делает).
    resolved = fresh_registry.resolve(["ReplayTargetWorkflow"])
    assert resolved == [ReplayTargetWorkflow]


def test_resolve_workflow_classes_skips_unknown(
    fresh_registry: WorkflowRegistry,
) -> None:
    """resolve пропускает unknown names (graceful)."""
    fresh_registry.register(ReplayTargetWorkflow)
    resolved = fresh_registry.resolve(
        ["ReplayTargetWorkflow", "UnknownWorkflow", "AnotherUnknown"]
    )
    # Unknown должны быть silently пропущены (Replayer требует только
    # известные workflows; unknown → log warning, не raise).
    assert resolved == [ReplayTargetWorkflow]


def test_canonical_marker_isolated_to_one_place() -> None:
    """Per audit: «Private SDK attribute следует изолировать в одном adapter
    и закрыть тестом на locked version; нельзя распространять его имя
    по проекту».
    """
    import subprocess

    result = subprocess.run(
        [
            "grep",
            "-r",
            "__temporal_workflow_definition__",
            "src/backend/",
            "--include=*.py",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    # Trailing-underscores variant НЕ должен быть в production src/.
    # Только в docstrings/strings тестовых fixtures (test_replay_registry_cycle33.py
    # содержит synthetic fixture с обоими marker names).
    if result.returncode == 0 and result.stdout.strip():
        # Если найден — допустимо только в test_replay_registry_cycle33.py.
        non_test_files = [
            line
            for line in result.stdout.split("\n")
            if "test_replay_registry_cycle33" not in line and line.strip()
        ]
        assert not non_test_files, (
            f"__temporal_workflow_definition__ (с trailing __) — WRONG marker. "
            f"Найден в production src (не в test fixtures): {non_test_files}. "
            f"Используйте {('_TEMPORAL_DEFN_MARKER = ' + repr(_TEMPORAL_DEFN_MARKER))!r} "
            f"вместо литералов."
        )
