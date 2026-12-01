"""action ``tech.send_email``: рабочий путь через NotificationHub.

До правки action был зарегистрирован на несуществующий ``TechService.send_email``:
``dispatch`` падал ``AttributeError: 'TechService' object has no attribute
'send_email'``. README перечислял action как доступный, DSL-шаблоны
(``dsl/templates_library.py``) его используют.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.backend.core.types.invocation_command import ActionCommandSchema
from src.backend.dsl.commands.action_registry import action_handler_registry
from src.backend.dsl.commands.setup import register_action_handlers
from src.backend.services.core.tech import TechService

_HUB = "src.backend.services.ops.notification_hub.get_notification_hub"


@pytest.fixture
def registered_actions() -> Any:
    """Зарегистрировать actions, сохранив глобальное состояние реестра (ADR-0404)."""
    saved_handlers = dict(action_handler_registry._handlers)
    saved_metadata = dict(action_handler_registry._metadata)
    saved_middleware = list(action_handler_registry._middleware)
    register_action_handlers()
    yield
    action_handler_registry.clear()
    action_handler_registry._handlers.update(saved_handlers)
    action_handler_registry._metadata.update(saved_metadata)
    action_handler_registry._middleware.extend(saved_middleware)


def _hub() -> AsyncMock:
    hub = AsyncMock()
    hub.email.return_value = {"status": "sent"}
    return hub


@pytest.mark.asyncio
async def test_sends_one_email_per_recipient() -> None:
    """Каждый получатель из to_emails — отдельный вызов NotificationHub.email."""
    hub = _hub()

    with patch(_HUB, return_value=hub):
        result = await TechService().send_email(
            to_emails=["a@b.c", "d@e.f"], subject="s", message="m"
        )

    calls = hub.email.await_args_list
    assert [call.kwargs["to"] for call in calls] == ["a@b.c", "d@e.f"]
    assert all(call.kwargs["subject"] == "s" for call in calls)
    assert all(call.kwargs["message"] == "m" for call in calls)
    assert result["sent"] == 2
    assert result["failed"] == 0


@pytest.mark.asyncio
async def test_gateway_failure_counts_as_failed() -> None:
    """Шлюз отклонил письмо (status='failed') — получатель не считается отправленным.

    ``NotificationHub.email`` не бросает: отказ приходит статусом
    (``error``/``failed``/``dlq``). Регрессия: ``failed`` считался только по
    исключению и был недостижим.
    """
    from types import SimpleNamespace

    from src.backend.services.ops.notification_hub import NotificationHub

    class _FailedGateway:
        async def send(self, **_kwargs: Any) -> Any:
            return SimpleNamespace(status="failed", request_id="req-1")

    with (
        patch(
            "src.backend.infrastructure.notifications.get_gateway",
            return_value=_FailedGateway(),
        ),
        patch(_HUB, return_value=NotificationHub()),
    ):
        result = await TechService().send_email(
            to_emails=["a@b.c"], subject="s", message="m"
        )

    assert (result["sent"], result["failed"]) == (0, 1)
    assert result["results"][0]["status"] == "failed"


@pytest.mark.asyncio
async def test_one_failure_does_not_abort_other_recipients() -> None:
    """Отказ для одного адреса не отменяет отправку остальным."""
    hub = _hub()
    hub.email.side_effect = [
        {"status": "error", "message": "smtp down"},
        {"status": "sent"},
    ]

    with patch(_HUB, return_value=hub):
        result = await TechService().send_email(
            to_emails=["a@b.c", "d@e.f"], subject="s", message="m"
        )

    assert hub.email.await_count == 2
    assert result["sent"] == 1
    assert result["failed"] == 1
    assert result["results"][0]["status"] == "error"
    assert result["results"][1] == {"status": "sent"}


@pytest.mark.asyncio
async def test_hub_exception_counts_as_failed() -> None:
    """Защита на случай, если hub всё же бросит: исключение тоже не «успех»."""
    hub = _hub()
    hub.email.side_effect = RuntimeError("boom")

    with patch(_HUB, return_value=hub):
        result = await TechService().send_email(
            to_emails="a@b.c", subject="s", message="m"
        )

    assert (result["sent"], result["failed"]) == (0, 1)
    assert result["results"][0]["status"] == "error"
    assert "boom" in result["results"][0]["message"]


@pytest.mark.asyncio
async def test_duplicate_recipients_are_sent_once() -> None:
    """Повторяющийся адрес получает одно письмо."""
    hub = _hub()

    with patch(_HUB, return_value=hub):
        result = await TechService().send_email(
            to_emails=["a@b.c", "a@b.c"], subject="s", message="m"
        )

    assert hub.email.await_count == 1
    assert result["sent"] == 1


@pytest.mark.asyncio
async def test_single_address_string_is_accepted() -> None:
    """Один адрес строкой (а не списком) тоже валиден."""
    hub = _hub()

    with patch(_HUB, return_value=hub):
        await TechService().send_email(to_emails="a@b.c", subject="s", message="m")

    hub.email.assert_awaited_once()
    assert hub.email.await_args.kwargs["to"] == "a@b.c"


@pytest.mark.asyncio
async def test_no_recipients_is_rejected() -> None:
    """Без получателей — ValueError, а не «тихий успех»."""
    hub = _hub()

    with patch(_HUB, return_value=hub), pytest.raises(ValueError, match="to_emails"):
        await TechService().send_email(subject="s", message="m")

    hub.email.assert_not_awaited()


@pytest.mark.asyncio
async def test_action_dispatch_reaches_notification_hub(
    registered_actions: Any,
) -> None:
    """Сквозной путь: ActionHandlerRegistry.dispatch('tech.send_email') → hub.email."""
    hub = _hub()

    with patch(_HUB, return_value=hub):
        result = await action_handler_registry.dispatch(
            ActionCommandSchema(
                action="tech.send_email",
                payload={"to_emails": ["a@b.c"], "subject": "s", "message": "m"},
            )
        )

    hub.email.assert_awaited_once()
    assert result["sent"] == 1
