"""Серверный gRPC-interceptor ``AuthInterceptor`` для проверки API-ключа.
Наследует ``grpc.aio.ServerInterceptor``: ключ берётся из metadata
``x-api-key`` или ``authorization`` (Bearer) и сравнивается с ожидаемым;
при отсутствии или несовпадении запрос завершается со статусом
``StatusCode.UNAUTHENTICATED``. Экземпляр создаёт ``serve()`` из
``server.py``, если задан ``settings.secure.api_key``.
"""

from __future__ import annotations

from typing import Any

import grpc

from src.backend.core.di.providers import get_grpc_logger_provider

grpc_logger = get_grpc_logger_provider()

# (D12): helper для извлечения correlation_id вынесен в
# ``grpc/correlation.py`` (имп. наверху), чтобы тесты могли импортировать
# без protobuf-stubs (top-level ``invoker_pb2`` требует sys.path-magic).


class AuthInterceptor(grpc.aio.ServerInterceptor):
    """gRPC server interceptor — проверяет API-ключ в metadata.

    Используется совместно с TLS (ADR-004): TLS обеспечивает канал,
    AuthInterceptor — authn/authz уровня приложения.

    D-AUDIT-18001 fix: inherit from grpc.aio.ServerInterceptor
    (was bare class — gRPC server rejected with 'Interceptor must be
    ServerInterceptor'). gRPC port 50051 was CLOSED due to this bug.
    """

    def __init__(self, expected_key: str) -> None:
        """Инициализирует middleware.

        :param expected_key: значение expected_key.
        """
        self._expected_key = expected_key

    async def intercept_service(
        self, continuation: Any, handler_call_details: Any
    ) -> Any:
        """Метод intercept_service (см. signature)."""
        from grpc import StatusCode
        from grpc.aio import AbortError

        metadata = dict(handler_call_details.invocation_metadata or [])
        key = metadata.get("x-api-key") or metadata.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        if not key or key != self._expected_key:
            grpc_logger.warning(
                "gRPC unauthenticated request: method=%s", handler_call_details.method
            )

            async def _abort(_request_or_iterator: Any, context: Any) -> None:
                try:
                    await context.abort(
                        StatusCode.UNAUTHENTICATED, "invalid or missing API key"
                    )
                except AbortError:
                    raise

            # Prod-fix 2026-09-09: bare-функция как handler падала в
            # grpc.aio _handle_rpc ('function' object has no attribute
            # 'request_streaming') вместо чистого UNAUTHENTICATED.
            return grpc.unary_unary_rpc_method_handler(
                _abort, request_deserializer=None, response_serializer=None
            )
        return await continuation(handler_call_details)
