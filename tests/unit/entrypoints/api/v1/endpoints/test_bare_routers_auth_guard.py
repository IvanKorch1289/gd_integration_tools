"""Правило V7: каждый non-public роутер имеет explicit auth-guard.

Роутеры ``rag_ingest``, ``agent_memory``, ``notebooks``, ``search`` были
«голыми» ``APIRouter()``: их защищал только глобальный
``AuthRequiredMiddleware`` (аутентификация без описания намерения на уровне
роутера). Паттерн — как в ``soap_handler.py``: guard на уровне ``APIRouter``.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.backend.core.auth import auth_selector
from src.backend.entrypoints.api.v1.endpoints import (
    agent_memory,
    notebooks,
    rag_ingest,
    search,
)

GUARDED_ROUTERS = (rag_ingest, agent_memory, notebooks, search)
GUARD_MODULE = auth_selector.__name__


def _module_name(module: Any) -> str:
    return module.__name__.rsplit(".", 1)[-1]


def override_router_auth(app: FastAPI, module: Any) -> None:
    """Подменить auth-зависимости роутера (для тестов, которым нужен доступ)."""
    for dependency in module.router.dependencies:
        app.dependency_overrides[dependency.dependency] = lambda: None  # type: ignore[misc]


@pytest.mark.parametrize("module", GUARDED_ROUTERS, ids=_module_name)
def test_router_declares_explicit_auth_guard(module: Any) -> None:
    """На уровне APIRouter есть зависимость require_auth([API_KEY, JWT])."""
    guards = [dep.dependency for dep in module.router.dependencies]
    assert guards, f"{_module_name(module)}: APIRouter без dependencies"
    assert any(getattr(guard, "__module__", "") == GUARD_MODULE for guard in guards), (
        guards
    )


def _probe_request(module: Any) -> tuple[str, str]:
    """(method, url) первого маршрута роутера; path-параметры заполняются заглушкой."""
    route = next(r for r in module.router.routes if isinstance(r, APIRoute))
    method = next(m for m in sorted(route.methods) if m not in {"HEAD", "OPTIONS"})
    return method, re.sub(r"\{[^}]+\}", "x", route.path)


@pytest.mark.parametrize("module", GUARDED_ROUTERS, ids=_module_name)
def test_request_without_credentials_is_rejected(module: Any) -> None:
    """Запрос без credential получает 401 на уровне роутера (без глобального middleware).

    Зависимости роутера разрешаются до валидации тела, поэтому запрос без
    обязательных полей всё равно получает 401, а не 422.
    """
    app = FastAPI()
    app.include_router(module.router, prefix="/_probe")
    method, url = _probe_request(module)

    with TestClient(app) as client:
        response = client.request(method, f"/_probe{url}")

    assert response.status_code == 401, response.text
