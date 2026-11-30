"""Регрессия: workflow-DI provider возвращает несуществующий атрибут.

Стенд 2026-10-29: ``GET /api/v1/admin/workflows`` отдавал 500 —
``AttributeError: module 'src.backend.infrastructure.database.session_manager'
has no attribute 'get_main_session'``. Provider резолвил
``module.get_main_session``, которого в модуле нет (есть
``get_main_session_manager()`` → :class:`DatabaseSessionManager`).
Потребитель (``admin_workflows/helpers.py``) ждёт объект с методом
``create_session()``.
"""

from __future__ import annotations

from typing import Any

import pytest

__all__ = ("TestWorkflowMainSessionProvider", "TestWorkflowStateRowClassProvider")


class TestWorkflowMainSessionProvider:
    """``get_workflow_main_session_provider`` — валидный session-manager."""

    @pytest.mark.unit
    def test_returns_session_manager(self) -> None:
        """Provider отдаёт объект с ``create_session()`` (без AttributeError)."""
        from src.backend.core.di.providers.workflow import (
            get_workflow_main_session_provider,
        )

        manager: Any = get_workflow_main_session_provider()
        assert manager is not None
        assert callable(getattr(manager, "create_session", None)), (
            "provider должен вернуть DatabaseSessionManager с create_session()"
        )

    @pytest.mark.unit
    def test_override_still_supported(self) -> None:
        """Явный override провайдера по-прежнему работает."""
        from src.backend.core.di.providers.workflow import (
            _overrides,
            get_workflow_main_session_provider,
            set_workflow_main_session_provider,
        )

        key = "workflow_main_session"
        had_override = key in _overrides
        previous = _overrides.get(key)
        sentinel = object()
        try:
            set_workflow_main_session_provider(sentinel)
            assert get_workflow_main_session_provider() is sentinel
        finally:
            # Снять override, а не записать None: set_...(None) — это ВЫЗНАЧЕННОЕ
            # значение None, с ним провайдер навсегда возвращает None.
            if had_override:
                _overrides[key] = previous
            else:
                del _overrides[key]


class TestOverrideIsolationBetweenTests:
    """Autouse-фикстура conftest восстанавливает override'ы пакета workflow.

    Регрессия (перемешанный прогон, seed 202): ``_overrides`` пакета —
    агрегат-прокси (``MutableMapping``, не ``dict``) над dict'ами подмодулей
    (``_workflow_core``, ``_dlq``, ...). Фикстура проверяла
    ``isinstance(ov, dict)`` и пропускала пакет целиком — override, выставленный
    одним тестом, переживал его, и ``get_workflow_main_session_provider()``
    возвращал ``None`` во всех следующих тестах процесса.

    Порядок тестов внутри класса фиксирован (определение), проверка сквозная:
    сначала polluter, затем жертва.
    """

    @pytest.mark.unit
    def test_first_sets_override(self) -> None:
        """Polluter: выставляет override и ничего не восстанавливает сам."""
        from src.backend.core.di.providers.workflow import (
            get_workflow_main_session_provider,
            set_workflow_main_session_provider,
        )

        set_workflow_main_session_provider(None)
        assert get_workflow_main_session_provider() is None

    @pytest.mark.unit
    def test_then_override_is_gone(self) -> None:
        """Жертва: override предыдущего теста не должен дожить до этого теста."""
        from src.backend.core.di.providers.workflow import (
            _overrides,
            get_workflow_main_session_provider,
        )

        manager = get_workflow_main_session_provider()
        leaked = "workflow_main_session" in _overrides
        if leaked:
            # Не отравлять следующие тесты исходом этой проверки.
            del _overrides["workflow_main_session"]
        assert not leaked, (
            "override workflow_main_session пережил тест, который его выставил: "
            "autouse-фикстура _restore_di_overrides не покрывает пакет workflow"
        )
        assert manager is not None


class TestWorkflowStateRowClassProvider:
    """``get_workflow_state_row_class_provider`` — существующий row-DTO."""

    @pytest.mark.unit
    def test_returns_row_dto_with_from_orm(self) -> None:
        """Provider отдаёт DTO с ``from_orm`` (без AttributeError)."""
        from src.backend.core.di.providers.workflow import (
            get_workflow_state_row_class_provider,
        )

        row_cls: Any = get_workflow_state_row_class_provider()
        assert row_cls is not None
        assert callable(getattr(row_cls, "from_orm", None))
