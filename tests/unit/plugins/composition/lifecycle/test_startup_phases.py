"""Startup phases smoke test.

Verifies:
* STARTUP_PHASES list has 20 phases in correct order
* Each phase function has correct signature
* Phases are categorized in correct modules (observability/infrastructure/services)
* Idempotent: re-importing doesn't cause issues
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.backend.plugins.composition.lifecycle.startup_phases import (
    STARTUP_PHASES,
    extensions,
    infrastructure,
    observability,
    services,
)


@pytest.mark.unit
def test_startup_phases_count() -> None:
    """STARTUP_PHASES: 20 фаз (4 obs + 3 infra + 1 extensions + 12 services).

    ``services.phase_ai_safety_cleanup`` — cleanup-loop для AI-workspace.

    ``extensions.phase_extension_resources`` — pre-load ресурсов расширений
    (ADR-0457): тяжёлый импорт уходит из request-path, поломка расширения
    видна в логах старта.

    ``services.phase_audit_hmac_verify`` перенесена из observability последней:
    цикл делает первую проверку сразу и нужен готовый пул БД. Фаза
    ``phase_logsink_router`` удалена: импортировала несуществующий модуль,
    маршрутизацией логов занимается настройка логирования (ADR-0459).

    Если добавляешь новую фазу, обнови этот test.
    """
    assert len(STARTUP_PHASES) == 20, f"Expected 20 phases, got {len(STARTUP_PHASES)}"


@pytest.mark.unit
def test_startup_phases_include_ai_safety_cleanup() -> None:
    """Cleanup-loop AI-workspace обязан стартовать вместе с приложением.

    Регрессия (audit 2026-10-21, HIGH-10): ``stop_ai_safety`` был в
    shutdown, а ``start_ai_safety`` не вызывался нигде в production-коде,
    поэтому 7-дневный TTL workspace'ов не применялся.
    """
    names = [p.__name__ for p in STARTUP_PHASES]
    assert "phase_ai_safety_cleanup" in names


@pytest.mark.unit
def test_startup_phases_order_observability_first() -> None:
    """Observability фазы идут ПЕРВЫМИ.

    Причина: OTel/Sentry/ConfigValidator нужен до service registration.
    Phase counts are computed dynamically — adding a 7th phase won't break this.
    """
    from src.backend.plugins.composition.lifecycle.startup_phases import observability

    obs_count = sum(1 for p in STARTUP_PHASES if p.__module__ == observability.__name__)
    # First `obs_count` should all be observability
    for i in range(obs_count):
        assert STARTUP_PHASES[i].__module__ == observability.__name__, (
            f"Phase {i} should be observability, got {STARTUP_PHASES[i].__module__}"
        )
    # After observability, should be different module
    if obs_count < len(STARTUP_PHASES):
        assert STARTUP_PHASES[obs_count].__module__ != observability.__name__, (
            f"Phase {obs_count} should NOT be observability (end of obs block)"
        )


@pytest.mark.unit
def test_startup_phases_order_infrastructure_second() -> None:
    """Infrastructure фазы идут ПОСЛЕ observability, ДО services."""
    from src.backend.plugins.composition.lifecycle.startup_phases import (
        extensions,
        infrastructure,
        observability,
        services,
    )

    # Find boundaries dynamically
    obs_count = sum(1 for p in STARTUP_PHASES if p.__module__ == observability.__name__)
    infra_count = sum(
        1 for p in STARTUP_PHASES if p.__module__ == infrastructure.__name__
    )
    ext_count = sum(1 for p in STARTUP_PHASES if p.__module__ == extensions.__name__)
    # Infrastructure should immediately follow observability
    for i in range(obs_count, obs_count + infra_count):
        assert STARTUP_PHASES[i].__module__ == infrastructure.__name__, (
            f"Phase {i} should be infrastructure, got {STARTUP_PHASES[i].__module__}"
        )
    # After infrastructure: фаза расширений, затем services.
    if obs_count + infra_count < len(STARTUP_PHASES):
        assert (
            STARTUP_PHASES[obs_count + infra_count].__module__ == extensions.__name__
        ), f"Phase {obs_count + infra_count} should be extensions"
    if obs_count + infra_count + ext_count < len(STARTUP_PHASES):
        assert (
            STARTUP_PHASES[obs_count + infra_count + ext_count].__module__
            == services.__name__
        ), f"Phase {obs_count + infra_count + ext_count} should be services"


@pytest.mark.unit
def test_startup_phases_order_services_last() -> None:
    """Services фазы идут последними (после obs + infra + extensions)."""
    from src.backend.plugins.composition.lifecycle.startup_phases import (
        extensions,
        infrastructure,
        observability,
        services,
    )

    # Compute boundaries
    obs_count = sum(1 for p in STARTUP_PHASES if p.__module__ == observability.__name__)
    infra_count = sum(
        1 for p in STARTUP_PHASES if p.__module__ == infrastructure.__name__
    )
    ext_count = sum(1 for p in STARTUP_PHASES if p.__module__ == extensions.__name__)
    services_count = sum(1 for p in STARTUP_PHASES if p.__module__ == services.__name__)

    # All services should be at the end
    for i in range(obs_count + infra_count + ext_count, len(STARTUP_PHASES)):
        assert STARTUP_PHASES[i].__module__ == services.__name__, (
            f"Phase {i} should be services"
        )
    # Total must match
    assert obs_count + infra_count + ext_count + services_count == len(STARTUP_PHASES)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_all_phases_accept_app_argument() -> None:
    """Каждая фаза должна принимать app: FastAPI аргумент.

    Это контракт, которому следуют все startup_phases.
    """
    for i, phase in enumerate(STARTUP_PHASES):
        sig = inspect.signature(phase)
        params = list(sig.parameters.keys())
        # First param должен быть app
        assert params[0] == "app", (
            f"Phase {i} ({phase.__name__}) first param should be 'app', got '{params[0]}'"
        )
        # Return type annotation: None (void) — но with PEP 563 string annotations,
        # sig.return_annotation is the string 'None', not the type None itself.
        assert sig.return_annotation in (None, "None"), (
            f"Phase {i} ({phase.__name__}) should return None, "
            f"got {sig.return_annotation!r}"
        )


@pytest.mark.unit
def test_all_phases_are_coroutines() -> None:
    """Все startup_phases должны быть async (coroutine functions)."""
    for i, phase in enumerate(STARTUP_PHASES):
        assert inspect.iscoroutinefunction(phase), (
            f"Phase {i} ({phase.__name__}) must be async (coroutine function)"
        )


@pytest.mark.unit
def test_modules_export_required_phases() -> None:
    """Каждый модуль должен экспортировать свой __all__."""
    for module in (observability, infrastructure, services):
        assert hasattr(module, "__all__"), f"Module {module.__name__} missing __all__"
        all_names = module.__all__
        # Каждое имя должно быть callable в модуле
        for name in all_names:
            attr = getattr(module, name, None)
            assert callable(attr), f"{module.__name__}.{name} not callable"


@pytest.mark.unit
def test_idempotent_import() -> None:
    """Re-importing должен быть safe (no side effects)."""
    # If we got here without error, import worked
    # Re-import and verify same identity
    from src.backend.plugins.composition.lifecycle.startup_phases import (
        STARTUP_PHASES as SP2,
    )

    assert STARTUP_PHASES is SP2, "Re-import returned different list"


@pytest.mark.unit
def test_audit_hmac_verify_runs_last() -> None:
    """Фаза проверки HMAC-цепочки аудита — последняя: цикл делает первую
    проверку сразу и нуждается в готовом пуле БД.
    """
    last = STARTUP_PHASES[-1]

    assert last is services.phase_audit_hmac_verify


@pytest.mark.unit
async def test_audit_hmac_verify_passes_session_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Фаза запускает планировщик проверки с фабрикой сессий основной БД."""
    import src.backend.core.di.providers.db as db_providers
    import src.backend.infrastructure.observability.audit_verify_lifecycle as lifecycle

    calls: list[object] = []
    create_session = object()
    manager = SimpleNamespace(create_session=create_session)

    async def fake_start(*, session_factory: object, **kwargs: object) -> bool:
        calls.append(session_factory)
        return True

    monkeypatch.setattr(
        db_providers, "get_main_session_manager_provider", lambda: manager
    )
    monkeypatch.setattr(lifecycle, "try_start_default", fake_start)

    await services.phase_audit_hmac_verify(None)  # type: ignore[arg-type]

    assert calls == [create_session]


@pytest.mark.unit
async def test_audit_hmac_verify_survives_broken_session_manager(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ошибка получения менеджера сессий не останавливает старт."""

    def broken() -> None:
        raise RuntimeError("database session manager is not configured")

    monkeypatch.setattr(
        "src.backend.core.di.providers.db.get_main_session_manager_provider", broken
    )

    await services.phase_audit_hmac_verify(None)  # type: ignore[arg-type]


@pytest.mark.unit
@pytest.mark.parametrize(
    "module", [observability, infrastructure, services, extensions]
)
def test_phase_imports_resolve(module: object) -> None:
    """Статические импорты фаз старта указывают на существующие модули.

    Фаза, импортирующая несуществующий модуль, глушит ошибку и пишет
    предупреждение на каждом запуске, а заявленная функция не работает.
    """
    source = Path(inspect.getsourcefile(module)).read_text(encoding="utf-8")  # type: ignore[arg-type]
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)

    missing = sorted(
        name for name in imported if importlib.util.find_spec(name) is None
    )
    assert not missing, f"{module.__name__}: импорты несуществующих модулей {missing}"  # type: ignore[attr-defined]
