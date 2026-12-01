"""Route-level auth management-эндпоинтов webhook'ов (подписки).

До правки ``_require_auth_dep`` был синхронной функцией, возвращавшей фабрику
зависимости ``require_auth()``. FastAPI внедрял фабрику в параметр ``auth`` как
объект и не вызывал её — проверка на уровне route не выполнялась, эндпоинты
защищал только глобальный ``AuthRequiredMiddleware``. Тесты обработчиков
патчировали саму зависимость, поэтому дефект не ловился.
"""

from __future__ import annotations

import inspect
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src.backend.core.auth.auth_selector import AuthMethod
from src.backend.entrypoints.webhook import handler

_SELECTORS = "src.backend.core.auth.auth_selector.require_auth"


def _app() -> FastAPI:
    """Приложение только с webhook-роутером: без глобального auth-middleware."""
    app = FastAPI()
    app.include_router(handler.webhook_router)
    return app


@pytest.mark.asyncio
async def test_require_auth_dep_is_async_and_awaits_factory_result() -> None:
    """Зависимость — coroutine-функция: вызывает фабрику и ждёт её зависимость."""
    context = MagicMock(name="AuthContext")
    dependency = AsyncMock(return_value=context)
    factory = MagicMock(return_value=dependency)
    request = MagicMock(name="request")

    with patch(_SELECTORS, factory):
        coroutine = handler._require_auth_dep(request)

        assert inspect.iscoroutine(coroutine), "зависимость должна быть async"
        assert await coroutine is context

    factory.assert_called_once_with([AuthMethod.API_KEY, AuthMethod.JWT])
    dependency.assert_awaited_once_with(request)


def test_subscription_endpoints_reject_unauthenticated_request() -> None:
    """Сквозная проверка: отказ зависимости → 401 на всех трёх эндпоинтах подписок."""
    dependency = AsyncMock(
        side_effect=HTTPException(status_code=401, detail="auth_required")
    )
    factory = MagicMock(return_value=dependency)
    payload: dict[str, Any] = {
        "event_type": "order.created",
        "target_url": "https://example.com/hook",
    }

    with patch(_SELECTORS, factory), TestClient(_app()) as client:
        assert client.post("/webhooks/subscriptions", json=payload).status_code == 401
        assert client.get("/webhooks/subscriptions").status_code == 401
        assert client.delete("/webhooks/subscriptions/sub-1").status_code == 401
    assert dependency.await_count == 3


def test_subscription_endpoint_passes_authenticated_request() -> None:
    """Аутентифицированный запрос доходит до обработчика."""
    dependency = AsyncMock(return_value=MagicMock(name="AuthContext"))
    factory = MagicMock(return_value=dependency)
    payload: dict[str, Any] = {
        "event_type": "order.created",
        "target_url": "https://example.com/hook",
    }
    created = MagicMock(
        id="sub-1", event_type="order.created", target_url="https://example.com/hook"
    )

    with (
        patch(_SELECTORS, factory),
        patch(
            "src.backend.dsl.engine.processors.scraping._validate_url",
            return_value=None,
        ),
        patch.object(handler.webhook_registry, "add", return_value=created),
        TestClient(_app()) as client,
    ):
        response = client.post("/webhooks/subscriptions", json=payload)

    assert response.status_code == 200, response.text
    assert response.json()["id"] == "sub-1"
    dependency.assert_awaited()
