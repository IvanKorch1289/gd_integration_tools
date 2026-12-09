"""Smoke tests: WebSocket endpoints.

Tests that /ws and /ws/invocations WebSocket routes are mounted
and follow the auth contract: /ws rejects anonymous connections with
close(1008, auth_required) and accepts authenticated ones.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.backend.entrypoints.websocket.ws_handler import ws_router
from src.backend.entrypoints.websocket.ws_invocations import ws_invocations_router


def _make_ws_app() -> FastAPI:
    app = FastAPI()
    # Minimal state required by ws_invocations
    app.state.reply_registry = MagicMock()
    app.state.reply_registry.get.return_value = MagicMock()
    app.state.invoker = MagicMock()
    app.include_router(ws_router)
    app.include_router(ws_invocations_router)
    return app


def _fake_session() -> Any:
    session = MagicMock()
    session.principal = "smoke-user"
    session.client_id = "smoke-client"
    session.auth_source = "api_key"
    session.is_admin = False
    return session


def test_ws_endpoint_rejects_anonymous_connection() -> None:
    """Без credential /ws закрывается close(1008, auth_required)."""
    client = TestClient(_make_ws_app())
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws"):
            pass
    assert exc_info.value.code == 1008
    assert exc_info.value.reason == "auth_required"


def test_ws_endpoint_accepts_authenticated_connection() -> None:
    """С валидным credential (мок authenticator) /ws принимает Upgrade."""
    client = TestClient(_make_ws_app())
    fake_auth = MagicMock()
    fake_auth.authenticate_via_facade = AsyncMock(return_value=_fake_session())
    with (
        patch(
            "src.backend.entrypoints.websocket.ws_handler.get_ws_authenticator",
            return_value=fake_auth,
        ),
        patch(
            "src.backend.entrypoints.websocket.ws_handler.extract_credential",
            return_value=MagicMock(source="api_key", method="api_key"),
        ),
    ):
        with client.websocket_connect("/ws") as ws:
            ws.send_text("ping")
            # Smoke: connection accepted, no crash


def test_ws_invocations_accepts_connection() -> None:
    """WebSocket /ws/invocations accepts Upgrade and stays alive."""
    client = TestClient(_make_ws_app())
    with client.websocket_connect("/ws/invocations") as ws:
        ws.send_text("ping")


def test_ws_endpoint_rejects_non_websocket() -> None:
    """GET /ws (without Upgrade) returns 404 or 426 — not a plain HTTP route."""
    client = TestClient(_make_ws_app())
    response = client.get("/ws")
    assert response.status_code in (404, 426, 400)


def test_ws_invocations_rejects_non_websocket() -> None:
    """GET /ws/invocations (without Upgrade) returns 404 or 426."""
    client = TestClient(_make_ws_app())
    response = client.get("/ws/invocations")
    assert response.status_code in (404, 426, 400)
