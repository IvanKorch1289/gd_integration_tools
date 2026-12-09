"""Regression test: /docs и /openapi.json получают РАЗНЫЙ CSP.

После коммита 2a347ee70 (fix(entrypoints)) /docs и /redoc получают
relaxed CSP с CDN-allowlist, а /openapi.json (и весь API) — строгую
default-src 'self'. Без этого /docs был пустым в браузере.

Без регрессии, фиксирующей, что эта дифференциация жива:
- re-introduce строгого CSP на /docs сломает Swagger UI;
- re-introduce relaxed CSP на /openapi.json сломает audit / supply-chain
  политики.

Герметично: запросы идут через httpx ASGITransport к ``create_app()``
прямо в процессе — без uvicorn/uv и сетевых портов (раньше тест
поднимал subprocess-сервер, что делало его негерметичным для CI).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest


@pytest.fixture(scope="module")
def anyio_backend() -> str:
    """Любой async-бэкенд подходит (ASGITransport — async-only)."""
    return "asyncio"


@pytest.fixture(scope="module")
async def client() -> AsyncIterator[httpx.AsyncClient]:
    """httpx-клиент поверх ASGI-приложения (без сетевого сервера)."""
    from src.backend.main import create_app

    app = create_app()
    transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as c:
        yield c


@pytest.mark.anyio
async def test_docs_csp_allows_cdn(client: httpx.AsyncClient) -> None:
    """/docs CSP должен разрешать cdn.jsdelivr.net для swagger-ui-bundle.js."""
    r = await client.head("/docs")
    csp = r.headers.get("content-security-policy", "")
    assert "cdn.jsdelivr.net" in csp, (
        f"/docs CSP must allow cdn.jsdelivr.net for swagger-ui-bundle.js, got: {csp!r}"
    )


@pytest.mark.anyio
async def test_redoc_csp_allows_cdn(client: httpx.AsyncClient) -> None:
    """/redoc CSP должен разрешать cdn.jsdelivr.net и fonts.googleapis.com."""
    r = await client.head("/redoc")
    csp = r.headers.get("content-security-policy", "")
    assert "cdn.jsdelivr.net" in csp, (
        f"/redoc CSP must allow cdn.jsdelivr.net, got: {csp!r}"
    )
    assert "fonts.googleapis.com" in csp, (
        f"/redoc CSP must allow fonts.googleapis.com for ReDoc fonts, got: {csp!r}"
    )


@pytest.mark.anyio
async def test_openapi_json_csp_is_strict(client: httpx.AsyncClient) -> None:
    """/openapi.json CSP должен быть строгим (default-src 'self', без CDN)."""
    r = await client.head("/openapi.json")
    csp = r.headers.get("content-security-policy", "")
    assert "cdn.jsdelivr.net" not in csp, (
        f"/openapi.json must NOT allow CDN (would leak security boundary), got: {csp!r}"
    )
    assert "default-src 'self'" in csp, (
        f"/openapi.json must have strict default-src 'self', got: {csp!r}"
    )


@pytest.mark.anyio
async def test_api_endpoint_csp_is_strict(client: httpx.AsyncClient) -> None:
    """Любой /api/v1/ endpoint должен иметь строгую CSP (не CDN)."""
    r = await client.head("/api/v1/actions")
    csp = r.headers.get("content-security-policy", "")
    assert "cdn.jsdelivr.net" not in csp, f"/api/* CSP must be strict, got: {csp!r}"
