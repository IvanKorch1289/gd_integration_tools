"""Правило V7: каждый non-public роутер имеет explicit auth-guard.

Роутеры ``rag_ingest``, ``agent_memory``, ``notebooks``, ``search`` были
«голыми» ``APIRouter()``: их защищал только глобальный
``AuthRequiredMiddleware`` (аутентификация без описания намерения на уровне
роутера). Паттерн — как в ``soap_handler.py``: guard на уровне ``APIRouter``.

``plugins_router``/``routes_router`` (``plugin_inventory.py``) — тот же
дефект, найден независимым ревью: гейт ``check_auth_coverage`` видит только
роутеры с именем ``router``/``app``, поэтому эти два он не замечал.
"""

from __future__ import annotations

import re

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.backend.core.auth import auth_selector
from src.backend.entrypoints.api.v1.endpoints import (
    agent_memory,
    notebooks,
    plugin_inventory,
    rag_ingest,
    search,
)

GUARDED_ROUTERS: tuple[tuple[str, APIRouter], ...] = (
    ("rag_ingest", rag_ingest.router),
    ("agent_memory", agent_memory.router),
    ("notebooks", notebooks.router),
    ("search", search.router),
    ("plugins_inventory", plugin_inventory.plugins_router),
    ("routes_inventory", plugin_inventory.routes_router),
)
_IDS = [name for name, _ in GUARDED_ROUTERS]
GUARD_MODULE = auth_selector.__name__


def override_router_auth(app: FastAPI, router: APIRouter) -> None:
    """Подменить auth-зависимости роутера (для тестов, которым нужен доступ)."""
    for dependency in router.dependencies:
        app.dependency_overrides[dependency.dependency] = lambda: None  # type: ignore[misc]


@pytest.mark.parametrize(("name", "router"), GUARDED_ROUTERS, ids=_IDS)
def test_router_declares_explicit_auth_guard(name: str, router: APIRouter) -> None:
    """На уровне APIRouter есть зависимость require_auth([API_KEY, JWT])."""
    guards = [dep.dependency for dep in router.dependencies]
    assert guards, f"{name}: APIRouter без dependencies"
    assert any(getattr(guard, "__module__", "") == GUARD_MODULE for guard in guards), (
        guards
    )


def _probe_request(router: APIRouter) -> tuple[str, str]:
    """(method, url) первого маршрута роутера; path-параметры заполняются заглушкой."""
    route = next(r for r in router.routes if isinstance(r, APIRoute))
    method = next(m for m in sorted(route.methods) if m not in {"HEAD", "OPTIONS"})
    return method, re.sub(r"\{[^}]+\}", "x", route.path)


@pytest.mark.parametrize(("name", "router"), GUARDED_ROUTERS, ids=_IDS)
def test_request_without_credentials_is_rejected(name: str, router: APIRouter) -> None:
    """Запрос без credential получает 401 на уровне роутера (без глобального middleware).

    Зависимости роутера разрешаются до валидации тела, поэтому запрос без
    обязательных полей всё равно получает 401, а не 422.
    """
    app = FastAPI()
    app.include_router(router, prefix="/_probe")
    method, url = _probe_request(router)

    with TestClient(app) as client:
        response = client.request(method, f"/_probe{url}")

    assert response.status_code == 401, response.text
