"""FastAPI inbound router для зарегистрированных :class:`WebhookSource`.

Связывает HTTP-приём с ``SourceRegistry``: каждый POST на
``/webhooks/sources/{source_id}`` ищет соответствующий source kind=webhook
и делегирует ему ``verify_and_dispatch`` (HMAC + timestamp + emit).

Контракт намеренно отделён от ``webhook_router`` (он же
``handler.py``) — тот обслуживает legacy подписки/inbound через
``webhook_registry``. Этот router работает только с Source Registry (``services/sources``).

Layer policy: entrypoints → core/interfaces (Protocol) + services/sources
(аксессоры). Конкретный класс ``WebhookSource`` (infrastructure) НЕ
импортируется — взаимодействие через duck typing + runtime-check kind.
"""

from __future__ import annotations

from typing import Any

import orjson
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from src.backend.core.errors import build_error_envelope
from src.backend.core.interfaces.source import SourceKind
from src.backend.core.logging import get_logger
from src.backend.services.sources import get_source_registry

__all__ = ("sources_router",)

logger = get_logger(__name__)

sources_router = APIRouter(prefix="/webhooks/sources", tags=["Webhooks · Sources"])


@sources_router.post(
    "/{source_id}",
    summary="Inbound webhook для зарегистрированного WebhookSource",
    responses={
        200: {
            "description": "Webhook принят.",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["status", "source_id"],
                        "properties": {
                            "status": {"type": "string", "const": "accepted"},
                            "source_id": {"type": "string"},
                        },
                    },
                    "example": {"status": "accepted", "source_id": "my-source"},
                }
            },
        }
    },
)
async def receive_source_webhook(source_id: str, request: Request) -> JSONResponse:
    """Принять webhook и делегировать его ``WebhookSource.verify_and_dispatch``.

    Args:
        source_id: Идентификатор source-инстанса в ``SourceRegistry``.
        request: HTTP-запрос (raw body + headers).

    Returns:
        Статус обработки события. Отказы 401 (не прошла подпись или проверка
        права) и 503 (источник не запущен) возвращаются общим error envelope —
        как ответы auth-guard и middleware подписи на этом же пути.

    Raises:
        HTTPException 404: Source не зарегистрирован или kind != webhook.
        HTTPException 400: Невалидный JSON в body.

    """
    registry = get_source_registry()
    try:
        source = registry.get(source_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=404, detail=f"WebhookSource {source_id!r} не зарегистрирован"
        ) from exc

    if source.kind is not SourceKind.WEBHOOK:
        raise HTTPException(
            status_code=404,
            detail=f"Source {source_id!r} имеет kind={source.kind.value}, ожидался webhook",
        )

    raw_body = await request.body()
    payload: Any = None
    if raw_body:
        try:
            payload = orjson.loads(raw_body)
        except orjson.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid JSON body: {exc}"
            ) from exc

    # Starlette ``Headers`` сами case-insensitive — отдаём как Mapping напрямую,
    # чтобы WebhookSource находил X-Signature/X-Timestamp независимо от регистра.
    headers = request.headers

    try:
        # WebhookSource (infra) экспортирует verify_and_dispatch, но это
        # не часть Protocol Source; kind-проверка выше гарантирует семантику.
        # ``_principal='webhook-service'`` — сервисный principal для
        # ``@require_capability("webhook.read")`` декоратора. HMAC-валидация
        # внутри ``_verify_hmac`` остаётся фактической аутентификацией
        # webhook (вызывающая сторона должна предоставить валидную подпись).
        await source.verify_and_dispatch(  # type: ignore[attr-defined]
            raw_body, headers, payload=payload, _principal="webhook-service"
        )
    except AttributeError as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                f"Source {source_id!r} не предоставляет verify_and_dispatch — "
                "ожидался WebhookSource"
            ),
        ) from exc
    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        if exc.__class__.__name__ == "WebhookVerificationError":
            logger.warning(
                "Webhook verification failed: source=%s reason=%s", source_id, message
            )
            return _envelope_response(
                request,
                status_code=401,
                code="webhook_verification_failed",
                detail=message,
            )
        if isinstance(exc, RuntimeError):
            return _envelope_response(
                request,
                status_code=503,
                code="webhook_source_unavailable",
                detail=message,
            )
        # ConnectorAuthError (PermissionError subclass) from
        # ``@require_capability("webhook.read")`` must NOT propagate as 500.
        # Translate to 401 with generic message (don't leak policy details).
        from src.backend.core.security.connector_auth import ConnectorAuthError

        if isinstance(exc, ConnectorAuthError):
            logger.warning(
                "Webhook capability denied: source=%s reason=%s", source_id, message
            )
            return _envelope_response(
                request,
                status_code=401,
                code="webhook_unauthorized",
                detail="unauthorized",
            )
        raise

    return JSONResponse(content={"status": "accepted", "source_id": source_id})


def _envelope_response(
    request: Request, *, status_code: int, code: str, detail: str
) -> JSONResponse:
    """Ответ об ошибке общим error envelope (схема ``ErrorEnvelope`` в OpenAPI)."""
    return JSONResponse(
        status_code=status_code,
        content=build_error_envelope(code=code, detail=detail, scope=request.scope),
    )
