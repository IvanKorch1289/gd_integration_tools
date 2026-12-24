"""Regression-тесты B-10 fix: WorkflowRegistry ↔ temporal_backend.replay.

Проверяют:
* :class:`WorkflowRegistry` singleton — register/get/all/clear/``__contains__``;
* валидация ``@workflow.defn`` decorator marker'а + fallback ``_is_workflow``;
* двойная регистрация → ``ValueError``;
* ``TemporalWorkflowBackend.replay`` использует registry, а не ``cast(str → type)``;
  отказ SDK по истории с незарегистрированным типом пробрасляется вызывающему;
* unknown ``workflow_name`` → ``KeyError`` (раньше — silent cast);
* ``workflow_registry.all()`` используется для empty-name replay.

B-15 fix: тесты на ``_bootstrap_workflow_registry`` и
``_decorator_attr`` удалены вместе с самим AST-сканером —
``compile_workflow()`` теперь регистрирует класс в
``workflow_registry`` напрямую (см. emitter.py).

temporalio SDK опционален (extra dep ``uv sync --extra workflow``); если
не установлен — replay-тесты скипаются, registry-тесты идут в полном
объёме.

Истории в replay-тестах — выгрузки Temporal UI/CLI: имя типа workflow лежит
в первом событии, ``WorkflowHistory.from_json`` получает идентификатор
отдельно.
"""

from __future__ import annotations

import importlib
import json
from typing import TYPE_CHECKING, Any

import pytest

from src.backend.core import workflow_registry as registry_module
from src.backend.core.workflow_registry import workflow_registry

if TYPE_CHECKING:
    from temporalio.client import WorkflowHistory

# --- WorkflowRegistry unit-тесты -----------------------------------------


class _DefnMarker:
    """Аналог ``temporalio.workflow._WorkflowDefinition``."""

    def __init__(self, *, name: str) -> None:
        self.name = name


class RealWorkflowStub:
    """Имитация класса, задекорированного настоящим ``@workflow.defn``.

    NB: __temporal_workflow_definition marker gets name-mangled to
    ``_RealWorkflowStub__temporal_workflow_definition`` by Python interpreter
    (double-underscore prefix triggers name mangling). Per audit: «Private SDK
    attribute следует изолировать в одном adapter». Тест compatibility:
    используем ``_is_workflow=True`` fallback (per ADR-0345 / WorkflowRegistry
    _FALLBACK_MARKER).
    """

    _is_workflow = True
    __temporal_workflow_definition = _DefnMarker(name="RealWorkflowStub")


class _FallbackWorkflowStub:
    """Test-fixture, помеченная только fallback-флагом ``_is_workflow``."""

    _is_workflow = True


class _NotAWorkflow:
    """Класс, не помеченный ни одним из маркеров."""


@pytest.fixture(autouse=True)
def _isolate_registry() -> Any:
    """Каждый тест начинает с пустого workflow_registry."""
    workflow_registry.clear()
    yield
    workflow_registry.clear()


def test_register_accepts_real_workflow_marker() -> None:
    """Класс с ``__temporal_workflow_definition`` принимается."""
    cls = RealWorkflowStub
    registered = workflow_registry.register(cls)
    assert registered is cls
    assert workflow_registry.get("RealWorkflowStub") is cls
    assert "RealWorkflowStub" in workflow_registry
    assert len(workflow_registry) == 1


def test_register_accepts_fallback_marker() -> None:
    """Test-fixtures с ``_is_workflow=True`` принимаются."""
    cls = _FallbackWorkflowStub
    workflow_registry.register(cls)
    assert workflow_registry.get("_FallbackWorkflowStub") is cls


def test_register_rejects_plain_class() -> None:
    """Класс без маркера → ``TypeError``."""
    with pytest.raises(TypeError, match="не помечен @workflow.defn"):
        workflow_registry.register(_NotAWorkflow)


def test_register_rejects_instance() -> None:
    """Регистрация инстанса (не класса) → ``TypeError``."""
    with pytest.raises(TypeError, match="не помечен @workflow.defn"):
        workflow_registry.register(RealWorkflowStub())  # type: ignore[arg-type]


def test_register_rejects_duplicate_name() -> None:
    """Двойная регистрация под тем же именем → ``ValueError``."""
    workflow_registry.register(RealWorkflowStub)
    with pytest.raises(ValueError, match="уже зарегистрирован"):
        workflow_registry.register(RealWorkflowStub)


def test_get_returns_none_for_unknown() -> None:
    assert workflow_registry.get("Unknown") is None
    assert "Unknown" not in workflow_registry


def test_all_returns_sorted_copy() -> None:
    """``all()`` возвращает детерминированно отсортированную копию."""
    a = type("A", (), {"_is_workflow": True})
    b = type("B", (), {"_is_workflow": True})
    c = type("C", (), {"_is_workflow": True})

    workflow_registry.register(b)
    workflow_registry.register(c)
    workflow_registry.register(a)

    result = workflow_registry.all()
    assert [cls.__name__ for cls in result] == ["A", "B", "C"]
    assert workflow_registry.names() == ["A", "B", "C"]

    # Модификация копии не должна влиять на реестр.
    result.clear()
    assert len(workflow_registry) == 3


def test_clear_resets_registry() -> None:
    workflow_registry.register(RealWorkflowStub)
    assert len(workflow_registry) == 1
    workflow_registry.clear()
    assert len(workflow_registry) == 0
    assert workflow_registry.get("RealWorkflowStub") is None


def test_workflow_registry_singleton_is_module_level() -> None:
    """Singleton ``workflow_registry`` живёт на уровне модуля.

    Импортируется одинаковый объект в любом месте проекта. После
    ``importlib.reload`` модуль пересоздаёт singleton — это ожидаемо
    (stateful module global), проверяем что pre-reload ссылка остаётся
    живой (не заменяется неявно).
    """
    import src.backend.core.workflow_registry as other_import

    # До reload — один и тот же объект.
    pre_reload_id = id(workflow_registry)
    pre_reload_registry = workflow_registry
    assert other_import.workflow_registry is workflow_registry

    # После reload — модуль пересоздаёт singleton (новый id).
    importlib.reload(registry_module)
    assert id(registry_module.workflow_registry) != pre_reload_id
    # Восстанавливаем pre-reload singleton: модули-потребители (emitter,
    # workflow_setup) держат ссылку на исходный объект, и без
    # восстановления их регистрации разойдутся с module-level объектом
    # (order-dependent падения соседних тестов в одном suite'е).
    registry_module.workflow_registry = pre_reload_registry


def test_register_uses_decorator_name_when_present() -> None:
    """Если marker ``__temporal_workflow_definition`` имеет ``name`` —
    registry использует его, а не ``cls.__name__``.

    NB: реальный temporalio decorator bypass'ит Python name mangling через
    setattr() с явным именем атрибута. В этом test-fixture мы не можем
    воспроизвести тот же bypass — используем прямой setattr() после
    class definition, чтобы canonical marker был видим.

    Audit 25.09.2026: «Private SDK attribute следует изолировать в
    одном adapter и закрыть тестом на locked version».
    """

    class Renamed:
        _is_workflow = True

    setattr(Renamed, "__temporal_workflow_definition", _DefnMarker(name="ExplicitName"))

    workflow_registry.register(Renamed)
    assert workflow_registry.get("ExplicitName") is Renamed
    assert workflow_registry.get("Renamed") is None


# --- TemporalWorkflowBackend.replay() ↔ WorkflowRegistry --------------------


def _has_temporalio() -> bool:
    try:
        import temporalio  # noqa: F401 — availability probe (try/except ImportError guard)

        return True
    except ImportError:
        return False


_temporalio_required = pytest.mark.skipif(
    not _has_temporalio(),
    reason="temporalio SDK not installed (install via `uv sync --extra workflow`)",
)


class _RecordingReplayer:
    """Замена :class:`temporalio.worker.Replayer`: повторяет отказы SDK по истории.

    Подменяется класс SDK в ``temporalio.worker``; историю бэкенд готовит
    настоящим ``WorkflowHistory.from_json``. Имя типа workflow берётся из
    первого события истории. Два отказа воспроизведены по прогону реального
    Replayer: пустой набор классов — ``ValueError`` в конструкторе; тип из
    истории, которого нет среди переданных классов, — ``RuntimeError`` из
    failed activation. ``NondeterminismError`` к этому случаю не относится:
    он означает расхождение команд уже зарегистрированного workflow.
    """

    instances: list[_RecordingReplayer] = []

    def __init__(self, *, workflows: list[type], workflow_runner: Any = None) -> None:
        if not workflows:
            raise ValueError("At least one workflow must be specified")
        self.workflows = list(workflows)
        self.workflow_runner = workflow_runner
        self.replayed_types: list[str] = []
        _RecordingReplayer.instances.append(self)

    async def replay_workflow(self, history: WorkflowHistory) -> None:
        started = (
            history.events[0].workflow_execution_started_event_attributes
            if history.events
            else None
        )
        workflow_type = started.workflow_type.name if started is not None else ""
        registered = sorted(cls.__name__ for cls in self.workflows)
        if workflow_type not in registered:
            raise RuntimeError(
                f"Workflow class {workflow_type} is not registered on this worker, "
                f"available workflows: {', '.join(registered)}"
            )
        self.replayed_types.append(workflow_type)


def _history_json(workflow_type: str) -> bytes:
    """История одного запуска: событие старта с типом ``workflow_type``."""
    return json.dumps(
        {
            "events": [
                {
                    "eventId": "1",
                    "eventTime": "2026-12-24T12:00:00Z",
                    "eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED",
                    "taskId": "1",
                    "workflowExecutionStartedEventAttributes": {
                        "workflowType": {"name": workflow_type},
                        "taskQueue": {"name": "t1"},
                        "workflowId": "wf-1",
                        "originalExecutionRunId": "run-1",
                        "firstExecutionRunId": "run-1",
                        "attempt": 1,
                    },
                }
            ]
        }
    ).encode()


@pytest.fixture
def patch_replayer(monkeypatch: pytest.MonkeyPatch) -> type[_RecordingReplayer]:
    """Подменить ``temporalio.worker.Replayer`` на ``_RecordingReplayer``."""
    from temporalio import worker as worker_mod

    _RecordingReplayer.instances.clear()
    monkeypatch.setattr(worker_mod, "Replayer", _RecordingReplayer)
    return _RecordingReplayer


@pytest.fixture
def backend() -> Any:
    """``TemporalWorkflowBackend`` с фиктивным client: нужен только ``replay``."""
    from src.backend.infrastructure.workflow.temporal_backend import (
        TemporalWorkflowBackend,
    )

    return TemporalWorkflowBackend(
        client=object(),  # type: ignore[abstract]
        default_task_queue="t1",
    )


@_temporalio_required
@pytest.mark.asyncio
async def test_replay_uses_registry_for_named_workflow(
    backend: Any, patch_replayer: type[_RecordingReplayer]
) -> None:
    """``replay(workflow_name="X")`` отдаёт Replayer'у класс из реестра, не строку."""
    workflow_registry.register(RealWorkflowStub)

    await backend.replay(
        workflow_name="RealWorkflowStub", history=_history_json("RealWorkflowStub")
    )

    replayer = patch_replayer.instances[0]
    # Прежний код передавал ``cast(str → type)``: здесь была бы строка.
    assert replayer.workflows == [RealWorkflowStub]
    assert replayer.replayed_types == ["RealWorkflowStub"]


@_temporalio_required
@pytest.mark.asyncio
async def test_replay_unknown_name_raises_keyerror(
    backend: Any, patch_replayer: type[_RecordingReplayer]
) -> None:
    """Неизвестное ``workflow_name`` → ``KeyError`` вместо тихой передачи строки."""
    with pytest.raises(KeyError, match="не зарегистрирован в WorkflowRegistry"):
        await backend.replay(workflow_name="GhostWorkflow", history=b"{}")
    # Replayer не должен был создаваться.
    assert patch_replayer.instances == []


@_temporalio_required
@pytest.mark.asyncio
async def test_replay_empty_name_uses_all_registered(
    backend: Any, patch_replayer: type[_RecordingReplayer]
) -> None:
    """Пустое ``workflow_name`` → Replayer получает все зарегистрированные классы."""
    workflow_registry.register(RealWorkflowStub)
    workflow_registry.register(_FallbackWorkflowStub)

    await backend.replay(workflow_name="", history=_history_json("RealWorkflowStub"))

    replayer = patch_replayer.instances[0]
    assert set(replayer.workflows) == {RealWorkflowStub, _FallbackWorkflowStub}
    assert replayer.replayed_types == ["RealWorkflowStub"]


@_temporalio_required
@pytest.mark.asyncio
async def test_replay_propagates_sdk_rejection_of_unregistered_type(
    backend: Any, patch_replayer: type[_RecordingReplayer]
) -> None:
    """История другого типа workflow — отказ SDK пробрасывается вызывающему."""
    workflow_registry.register(RealWorkflowStub)

    with pytest.raises(
        RuntimeError, match="OtherWorkflow is not registered on this worker"
    ):
        await backend.replay(
            workflow_name="RealWorkflowStub", history=_history_json("OtherWorkflow")
        )
    assert patch_replayer.instances[0].replayed_types == []


@_temporalio_required
@pytest.mark.asyncio
async def test_replay_empty_name_without_registered_workflows_fails(
    backend: Any, patch_replayer: type[_RecordingReplayer]
) -> None:
    """Пустое имя при пустом реестре — отказ SDK: классов для реплея нет."""
    with pytest.raises(ValueError, match="At least one workflow must be specified"):
        await backend.replay(
            workflow_name="", history=_history_json("RealWorkflowStub")
        )
    assert patch_replayer.instances == []
