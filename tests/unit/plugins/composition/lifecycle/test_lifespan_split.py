"""Тесты для декомпозиции lifespan.py на startup/shutdown.

Покрывают (5 tests):
1. ``lifespan._register_outbox_dispatcher`` ре-экспортируется из ``startup``
   (backward compat — test ссылается).
2. ``startup.run_startup`` существует с правильной сигнатурой.
3. ``startup._register_outbox_dispatcher`` существует.
4. ``shutdown.run_shutdown`` существует с правильной сигнатурой.
5. Обработчики SIGTERM/SIGINT ставит только владелец своего event loop;
   lifespan их не подменяет.

Используется isolated-loading pattern (как в test_outbox_dispatcher_cutover.py)
для обхода pre-existing import-bugs в ``plugins/composition/__init__.py``.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
import types
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# Isolated module loader
# ─────────────────────────────────────────────────────────────────────────────


_LIFECYCLE_DIR = (
    Path(__file__).parent.parent.parent.parent.parent.parent
    / "src"
    / "backend"
    / "plugins"
    / "composition"
    / "lifecycle"
)


def _stub_broken_packages() -> None:
    """Stub broken package __init__ + module-level deps.

    Plugins/composition package has pre-existing import-bugs (graphql_router),
    so we stub the package itself + any composition.lifecycle subpackage
    to avoid triggering their __init__.py.
    """
    broken_pkgs = {
        "src.backend.plugins.composition": True,
        "src.backend.plugins.composition.lifecycle": True,
    }
    for mod_name, is_package in broken_pkgs.items():
        if mod_name not in sys.modules:
            _stub = types.ModuleType(mod_name)
            if is_package:
                _stub.__path__ = []  # type: ignore[attr-defined]
            sys.modules[mod_name] = _stub

    # Module-level stubs for the deps that lifespan.py imports at module level.
    module_level_stubs = {
        "src.backend.core.utils.task_registry.get_task_registry": MagicMock(),
        "src.backend.infrastructure.logging.factory.get_logger": MagicMock(
            return_value=MagicMock()
        ),
    }
    for full_name, stub_obj in module_level_stubs.items():
        _existing = sys.modules.get(full_name)
        if _existing is None:
            _stub = types.ModuleType(full_name)
            setattr(_stub, full_name.rsplit(".", 1)[-1], stub_obj)
            sys.modules[full_name] = _stub
        else:
            setattr(_existing, full_name.rsplit(".", 1)[-1], stub_obj)


def _load_isolated(filename: str) -> ModuleType:
    """Load module from lifecycle/ as isolated module (real path, no __init__)."""
    path = _LIFECYCLE_DIR / filename
    mod_name = f"_isolated_{filename[:-3]}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def startup_module() -> ModuleType:
    """Load startup.py isolated."""
    _stub_broken_packages()
    # Pre-load outbox_setup.py (startup.py imports register_outbox_dispatcher from it).
    _outbox_setup = _load_isolated("outbox_setup.py")
    sys.modules["src.backend.plugins.composition.lifecycle.outbox_setup"] = (
        _outbox_setup
    )
    return _load_isolated("startup.py")


@pytest.fixture(scope="module")
def shutdown_module() -> ModuleType:
    """Load shutdown.py isolated."""
    _stub_broken_packages()
    return _load_isolated("shutdown.py")


@pytest.fixture(scope="module")
def lifespan_module(startup_module: ModuleType) -> ModuleType:
    """Load lifespan.py isolated (after startup, since it re-exports from it)."""
    # Регистрируем startup в sys.modules чтобы lifespan.py нашёл его.
    sys.modules["src.backend.plugins.composition.lifecycle.startup"] = startup_module
    return _load_isolated("lifespan.py")


# ─────────────────────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────────────────────


def test_lifespan_reexports_startup_function(
    lifespan_module: ModuleType, startup_module: ModuleType
) -> None:
    """``lifespan._register_outbox_dispatcher`` ре-экспортируется из startup.

    Backward compat: test (``test_outbox_dispatcher_cutover.py``)
    импортирует функцию из ``lifespan``. После рефактора функция
    переехала в ``startup``, но lifespan.py должен её ре-экспортировать.
    """
    assert hasattr(lifespan_module, "_register_outbox_dispatcher")
    # ``from src.backend.plugins.composition.lifecycle.startup import X``
    # привязывает атрибут X в lifespan namespace к ТОМУ ЖЕ объекту, что и в startup.
    assert (
        lifespan_module._register_outbox_dispatcher
        is startup_module._register_outbox_dispatcher
    )


def test_startup_exposes_run_startup(startup_module: ModuleType) -> None:
    """``startup.py`` экспортирует ``run_startup(app, task_registry)``."""
    assert hasattr(startup_module, "run_startup")
    assert callable(startup_module.run_startup)
    # Проверяем signature через inspect.
    # Signature ``(app, task_registry)`` — task_registry reserved
    # for future use (correlating startup tasks to registry for graceful shutdown).
    import inspect

    sig = inspect.signature(startup_module.run_startup)
    params = list(sig.parameters.keys())
    assert params == ["app", "task_registry"]


def test_startup_exposes_outbox_dispatcher(startup_module: ModuleType) -> None:
    """``startup.py`` экспортирует ``_register_outbox_dispatcher(app)``."""
    assert hasattr(startup_module, "_register_outbox_dispatcher")
    assert callable(startup_module._register_outbox_dispatcher)
    import inspect

    sig = inspect.signature(startup_module._register_outbox_dispatcher)
    params = list(sig.parameters.keys())
    assert params == ["app"]


def test_shutdown_exposes_run_shutdown(shutdown_module: ModuleType) -> None:
    """``shutdown.py`` экспортирует ``run_shutdown(app, task_registry)``."""
    assert hasattr(shutdown_module, "run_shutdown")
    assert callable(shutdown_module.run_shutdown)
    import inspect

    sig = inspect.signature(shutdown_module.run_shutdown)
    params = list(sig.parameters.keys())
    assert params == ["app", "task_registry"]


#: Модули, которым разрешено ставить обработчики SIGTERM/SIGINT: каждый
#: владеет собственным event loop (CLI воркера workflow). ASGI-сервер
#: (uvicorn, granian) ставит обработчики сам; приложение их не подменяет.
_SIGNAL_OWNERS = frozenset({"src/backend/infrastructure/workflow/worker.py"})

#: Предфильтр по тексту; решение принимает AST, чтобы не считать комментарии.
_SIGNAL_CALL = re.compile(r"add_signal_handler\(|\bsignal\.signal\(")


def test_only_event_loop_owners_install_signal_handlers() -> None:
    """``add_signal_handler`` и ``signal.signal`` вне ``_SIGNAL_OWNERS`` — регресс.

    Дефект: lifespan ставил свой SIGTERM-обработчик через
    ``loop.add_signal_handler`` поверх обработчика сервера (uvicorn, воркер
    granian). Сервер не узнавал о сигнале: процесс не выходил по SIGTERM,
    воркеры granian убивались по таймауту без lifespan shutdown.
    """
    repo = _LIFECYCLE_DIR.parents[4]
    offenders: list[str] = []
    for path in sorted((_LIFECYCLE_DIR.parents[2]).rglob("*.py")):
        relative = path.relative_to(repo).as_posix()
        source = path.read_text(encoding="utf-8")
        if relative in _SIGNAL_OWNERS or not _SIGNAL_CALL.search(source):
            continue
        for node in ast.walk(ast.parse(source)):
            if not (
                isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            ):
                continue
            owner = node.func.value
            is_stdlib_signal = node.func.attr == "signal" and (
                (isinstance(owner, ast.Name) and owner.id == "signal")
                or (isinstance(owner, ast.Attribute) and owner.attr == "signal")
            )
            if node.func.attr == "add_signal_handler" or is_stdlib_signal:
                offenders.append(f"{relative}:{node.lineno}")

    assert offenders == []
