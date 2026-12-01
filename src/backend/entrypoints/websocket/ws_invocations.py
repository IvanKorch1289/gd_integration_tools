"""WebSocket-адаптер для :class:`Invoker` (W22.2).

Позволяет клиенту запустить action в режимах ``streaming`` или
``async-api`` и получать push'и :class:`InvocationResponse` через
открытый WebSocket-сокет (без polling-а).

Протокол сообщений (JSON):

* Клиент → сервер::

      {
          "type": "invoke",
          "action": "users.list",
          "payload": {...},
          "mode": "streaming",     // или "async-api" / "background"
          "invocation_id": "..."   // опционально — иначе генерируется
      }

* Сервер → клиент (от :class:`WsReplyChannel`)::

      {
          "invocation_id": "...",
          "status": "ok"|"error"|"accepted",
          "mode": "...",
          "result": <chunk>,
          "error": null
      }

Сообщение ``{"type": "ack", "invocation_id": ...}`` возвращается
сразу после регистрации. Сокет закрывается со стороны клиента.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from src.backend.core.config.services.websocket import ws_settings
from src.backend.core.interfaces.invoker import InvocationMode, InvocationRequest
from src.backend.core.logging import get_logger
from src.backend.dsl.commands.action_registry import ADMIN_PERMISSION
from src.backend.entrypoints.websocket.ws_handler import _authenticate_handshake

__all__ = ("ws_invocations_router",)

logger = get_logger("entrypoints.websocket.invocations")

ws_invocations_router = APIRouter(tags=["WebSocket · Invocations"])


@ws_invocations_router.websocket("/ws/invocations")
async def websocket_invocations(websocket: WebSocket) -> None:
    """WS-эндпоинт для streaming/async-api вызовов через Invoker.

    S204 retro-audit C-NEW-4: обязательная auth на handshake (как у ``/ws``)
    — раньше auth не было вовсе, и любой неаутентифицированный клиент мог
    вызывать ``Invoker.invoke`` и ``llm.stream``. Здесь соединение сначала
    принимается, затем проверяется credential: отказ доставляется WS-close-кадром
    с code 1008 (для доставки кода закрытия нужен принятый handshake — в Starlette
    ``close()`` до ``accept()`` превращается сервером в HTTP 403 без кода).
    ``/ws`` использует другую схему — отказ до ``accept()`` (HTTP 403 на
    handshake); тело сообщения не читается ни в одной из них.

    DI: ``ReplyChannelRegistry`` и ``Invoker`` берутся из
    ``websocket.app.state`` (composition root в
    :func:`src.plugins.composition.di.register_app_state`).
    """
    # S172 M1.1: опциональная auth (отключается для dev/test).
    require_auth = getattr(ws_settings, "require_auth", True)
    if require_auth:
        try:
            await websocket.accept()
        except Exception as exc:
            logger.debug("WS accept failed pre-auth: %s", exc)
            return
        if not await _authenticate_handshake(websocket):
            return
    else:
        await websocket.accept()

    registry = websocket.app.state.reply_registry
    invoker = websocket.app.state.invoker
    ws_channel = registry.get("ws")
    if ws_channel is None:
        await websocket.send_json(
            {"type": "error", "error": "WS reply channel is not configured"}
        )
        await websocket.close()
        return

    # Список invocation_id, привязанных к этому соединению — чтобы
    # корректно unregister'нуть всё на disconnect.
    bound: list[str] = []

    # ADR-0427: principal/permissions аутентифицированной WS-сессии.
    # Без них action с admin-префиксом отклонялся бы даже для легитимного
    # админа (fail-closed + over-restrictive).
    ws_session = getattr(websocket.state, "ws_session", None)
    raw_principal = getattr(ws_session, "principal", "")
    principal = raw_principal if isinstance(raw_principal, str) else ""
    is_admin = getattr(ws_session, "is_admin", False) is True
    permissions: list[str] = [ADMIN_PERMISSION] if is_admin else []

    try:
        while True:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                await websocket.send_json(
                    {"type": "error", "error": "expected JSON object"}
                )
                continue

            msg_type = data.get("type")
            if msg_type != "invoke":
                await websocket.send_json(
                    {"type": "error", "error": f"unknown type '{msg_type}'"}
                )
                continue

            action = data.get("action")
            if not isinstance(action, str) or not action:
                await websocket.send_json(
                    {"type": "error", "error": "'action' must be non-empty string"}
                )
                continue

            mode = _coerce_mode(data.get("mode", "streaming"))
            if mode is None:
                await websocket.send_json(
                    {"type": "error", "error": f"invalid mode '{data.get('mode')}'"}
                )
                continue

            invocation_id = data.get("invocation_id") or uuid4().hex
            payload = (
                data.get("payload") if isinstance(data.get("payload"), dict) else {}
            )

            # Wave D.3: специальный канал ``llm.stream`` — обходим Invoker
            # и стримим токены напрямую через LLMStreamingService.
            if action == "llm.stream":
                await websocket.send_json(
                    {"type": "ack", "invocation_id": invocation_id}
                )
                await _stream_llm_to_ws(
                    websocket=websocket, invocation_id=invocation_id, payload=data
                )
                continue

            # Привязываем сокет к invocation_id ДО запуска вызова, иначе
            # ранние chunks от STREAMING-task'а потеряются.
            await ws_channel.register(invocation_id, websocket)
            bound.append(invocation_id)

            await websocket.send_json({"type": "ack", "invocation_id": invocation_id})

            # W22 F.2 A2: все режимы (включая SYNC) идут через Invoker.
            # Для SYNC ответ возвращается напрямую как InvocationResponse —
            # сразу пушим его в сокет; для остальных режимов Invoker сам
            # управляет каналами и task-life-cycle.
            request = InvocationRequest(
                action=action,
                payload=payload,  # type: ignore[arg-type]
                mode=mode,
                reply_channel="ws",
                invocation_id=invocation_id,
                correlation_id=invocation_id,
                principal=principal,
                permissions=permissions,
            )
            response = await invoker.invoke(request)
            if mode is InvocationMode.SYNC:
                await websocket.send_json(_response_payload(response))

    except WebSocketDisconnect:
        logger.debug("WS /ws/invocations disconnected")
    except Exception as exc:
        logger.exception("WS /ws/invocations failed: %s", exc)
    finally:
        for invocation_id in bound:
            try:
                await ws_channel.unregister(invocation_id)
            except Exception as _:
                logger.debug("unregister failed for %s", invocation_id, exc_info=True)


def _coerce_mode(value: Any) -> InvocationMode | None:
    """Возвращает :class:`InvocationMode` или ``None`` при некорректном вводе."""
    if isinstance(value, InvocationMode):
        return value
    if isinstance(value, str):
        try:
            return InvocationMode(value)
        except ValueError:
            return None
    return None


def _response_payload(response: Any) -> dict[str, Any]:
    """Конвертирует :class:`InvocationResponse` в WS-friendly dict."""
    return {
        "invocation_id": response.invocation_id,
        "status": response.status.value,
        "mode": response.mode.value,
        "result": response.result,
        "error": response.error,
    }


async def _stream_llm_to_ws(
    *, websocket: WebSocket, invocation_id: str, payload: dict[str, Any]
) -> None:
    """Wave D.3: token-level LLM streaming через WS channel."""
    from src.backend.services.ai.streaming_service import get_llm_streaming_service

    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        await websocket.send_json(
            {
                "type": "error",
                "invocation_id": invocation_id,
                "error": "'messages' must be non-empty list",
            }
        )
        return

    model = payload.get("model")
    kwargs: dict[str, Any] = {}
    if isinstance(payload.get("temperature"), (int, float)):
        kwargs["temperature"] = payload["temperature"]
    if isinstance(payload.get("max_tokens"), int):
        kwargs["max_tokens"] = payload["max_tokens"]

    service = get_llm_streaming_service()
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None
    try:
        async for chunk in service.astream(messages, model=model, **kwargs):
            if chunk.delta:
                await websocket.send_json(
                    {
                        "type": "token",
                        "invocation_id": invocation_id,
                        "delta": chunk.delta,
                    }
                )
            if chunk.usage:
                usage = chunk.usage
            if chunk.finish_reason:
                finish_reason = chunk.finish_reason
                break
        await websocket.send_json(
            {
                "type": "done",
                "invocation_id": invocation_id,
                "finish_reason": finish_reason or "stop",
                "usage": usage or {},
            }
        )
    except WebSocketDisconnect:
        raise
    except Exception as exc:
        logger.warning("llm.stream over WS failed: %s", exc)
        await websocket.send_json(
            {"type": "error", "invocation_id": invocation_id, "error": str(exc)}
        )
