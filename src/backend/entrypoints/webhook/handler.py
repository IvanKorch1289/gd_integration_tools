from __future__ import annotations

"""Webhook inbound + outbound handler.

Inbound: приём POST-запросов от внешних систем,
маршрутизация через DSL.
Outbound: отправка событий на зарегистрированные URL.

Security (v17):
- Management endpoints (subscriptions CRUD) защищены require_auth
- Inbound endpoint валидирует HMAC signature если у подписки есть secret
- Rate limiting через RedisRateLimiter на all endpoints
"""

import hashlib
import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from src.backend.core.auth.auth_selector import AuthMethod
from src.backend.core.logging import get_logger
from src.backend.entrypoints._action_bridge import dispatch_action_or_dsl
from src.backend.entrypoints.webhook.registry import (
    WebhookSubscription,
    webhook_registry,
)

__all__ = ("webhook_router",)

logger = get_logger(__name__)

webhook_router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


async def _require_auth_dep(request: Request) -> Any:
    """Проверка auth для management-эндпоинтов webhook'ов (подписки).

    ``require_auth()`` — фабрика зависимости FastAPI: возвращает async-callable,
    который нужно вызвать с ``request``. До правки фабрика возвращалась из
    синхронной обёртки: FastAPI внедрял её в параметр ``auth`` как объект, и
    проверка на уровне route не выполнялась — эндпоинты защищал только
    глобальный ``AuthRequiredMiddleware``.

    Args:
        request: Входящий запрос.

    Returns:
        ``AuthContext`` аутентифицированного клиента.

    """
    from src.backend.core.auth.auth_selector import require_auth

    return await require_auth([AuthMethod.API_KEY, AuthMethod.JWT])(request)


async def _check_rate_limit(
    identifier: str, *, limit: int = 100, window: int = 60
) -> None:
    """Применяет rate limit через RedisRateLimiter."""
    try:
        from src.backend.core.di.providers import (
            get_rate_limit_classes_provider,
            get_rate_limiter_provider,
        )

        RateLimit, RateLimitExceeded = get_rate_limit_classes_provider()
        limiter = get_rate_limiter_provider()
    except ImportError:
        return

    try:
        await limiter.check(
            identifier=f"webhook:{identifier}",
            policy=RateLimit(
                limit=limit, window_seconds=window, key_prefix="webhook_rl"
            ),
        )
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        )


# --- Подписки ---


class CreateSubscriptionRequest(BaseModel):
    """Запрос на создание webhook-подписки."""

    event_type: str = Field(description="Тип события.")
    target_url: str = Field(description="URL для отправки.")
    secret: str | None = Field(default=None, description="Секрет для HMAC.")


@webhook_router.post("/subscriptions", summary="Создать подписку (auth required)")
async def create_subscription(
    body: CreateSubscriptionRequest, auth: Any = Depends(_require_auth_dep)
) -> dict[str, Any]:
    """Создаёт webhook-подписку. Требует authentication."""
    # SSRF protection — валидация target_url
    from src.backend.dsl.engine.processors.scraping import _validate_url

    try:
        _validate_url(body.target_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid target_url: {exc}")

    sub = WebhookSubscription(
        event_type=body.event_type, target_url=body.target_url, secret=body.secret
    )
    created = webhook_registry.add(sub)
    return {
        "id": created.id,
        "event_type": created.event_type,
        "target_url": created.target_url,
    }


@webhook_router.delete(
    "/subscriptions/{sub_id}", summary="Удалить подписку (auth required)"
)
async def delete_subscription(
    sub_id: str, auth: Any = Depends(_require_auth_dep)
) -> dict[str, str]:
    """Удаляет webhook-подписку. Требует authentication."""
    try:
        webhook_registry.remove(sub_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "deleted", "id": sub_id}


@webhook_router.get("/subscriptions", summary="Список подписок (auth required)")
async def list_subscriptions(
    auth: Any = Depends(_require_auth_dep),
) -> list[dict[str, Any]]:
    """Возвращает все webhook-подписки. Требует authentication."""
    return webhook_registry.list_all()


# --- Inbound webhook ---


@webhook_router.post(
    "/inbound/{event_type}",
    summary="Принять webhook (rate limited + signature verified)",
)
async def receive_webhook(event_type: str, request: Request) -> dict[str, Any]:
    """Принимает входящий webhook и маршрутизирует через DSL.

    Security:
    - Rate limit по client IP (default 100 req/min)
    - HMAC signature verification если в подписке указан secret

    Args:
        event_type: Тип события (используется как route_id
            с префиксом ``webhook.``).
        request: HTTP-запрос с JSON body.

    """
    client_ip = request.client.host if request.client else "unknown"
    await _check_rate_limit(f"inbound:{client_ip}", limit=100, window=60)

    raw_body = await request.body()
    signature = request.headers.get("X-Webhook-Signature", "")

    # Verify HMAC signature if subscription has secret
    subscriptions = [
        s for s in webhook_registry.list_all() if s.get("event_type") == event_type
    ]
    for sub in subscriptions:
        secret = sub.get("secret")
        if secret:
            expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                logger.warning(
                    "Webhook signature mismatch: event=%s, sub=%s",
                    event_type,
                    sub.get("id"),
                )
                raise HTTPException(status_code=401, detail="Invalid webhook signature")

    import orjson

    payload = orjson.loads(raw_body) if raw_body else {}

    logger.info(
        "Webhook inbound: event=%s, has_signature=%s, client=%s",
        event_type,
        bool(signature),
        client_ip,
    )

    # Wave 1.5: унифицированный мост ActionDispatcher → DSL fallback.
    bridge = await dispatch_action_or_dsl(
        action_id=f"webhook.{event_type}",
        dsl_route_id=f"webhook.{event_type}",
        payload=payload,
        transport="webhook",
        headers={
            "x-source": "webhook",
            "x-webhook-event": event_type,
            "x-webhook-signature": signature or "",
        },
        attributes={"event_type": event_type, "client_ip": client_ip},
    )
    if bridge.error_code == "action_not_found":
        raise HTTPException(
            status_code=404, detail=f"Маршрут 'webhook.{event_type}' не найден"
        )
    status_value = "success" if bridge.success else "error"
    return {"status": status_value, "error": bridge.error}


# --- Outbound webhook ---


async def send_webhook_event(
    event_type: str, payload: dict[str, Any]
) -> list[dict[str, Any]]:
    """Отправляет событие на все подписанные URL.

    Args:
        event_type: Тип события.
        payload: Данные для отправки.

    Returns:
        Список результатов отправки.

    """
    # A4 (ADR-009): aiohttp → httpx.
    # S3 К2 W1: httpx.AsyncClient → OutboundHttpClient (WAF coverage).
    import httpx

    from src.backend.core.net import OutboundHttpClient

    subscriptions = webhook_registry.get_by_event(event_type)
    results: list[dict[str, Any]] = []

    for sub in subscriptions:
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "X-Webhook-Event": event_type,
        }

        if sub.secret:
            from src.backend.dsl.codec.json import dumps_bytes

            body_bytes = dumps_bytes(payload)
            sig = hmac.new(sub.secret.encode(), body_bytes, hashlib.sha256).hexdigest()
            headers["X-Webhook-Signature"] = sig

        try:
            async with OutboundHttpClient(
                http2=True, timeout=httpx.Timeout(10.0)
            ) as session:
                resp = await session.post(sub.target_url, json=payload, headers=headers)
                results.append(
                    {
                        "subscription_id": sub.id,
                        "status": resp.status_code,
                        "success": 200 <= resp.status_code < 300,
                    }
                )
        except Exception as exc:
            logger.exception(
                "Webhook outbound failed: sub=%s, url=%s", sub.id, sub.target_url
            )
            results.append(
                {
                    "subscription_id": sub.id,
                    "status": None,
                    "success": False,
                    "error": str(exc),
                }
            )

    return results
