"""Глобальный auth-guard middleware (defense-in-depth, pure ASGI).

Wave [s2/k1-3-auth-guard]: гарантирует, что **каждый** non-public endpoint
проходит хотя бы один auth-метод (API_KEY / JWT / BASIC / MTLS / SAML /
EXPRESS_JWT). Альтернатива fragile regex-bypass в :class:`APIKeyMiddleware`.

Стратегия:
* публичные пути матчатся по path-prefix allowlist (нормализуются через
  :class:`pathlib.PurePosixPath`);
* для остальных запросов middleware пробует все настроенные верификаторы
  в порядке приоритета; при успехе записывает ``AuthContext`` в
  ``scope['state']['auth']``;
* при провале отправляет 401 через send (no-raise).

Design:
- Public-path check в __call__ (читает scope['path']).
- Auth-вызов через ``verify_request`` (read из scope['headers']/method).
- AuthContext записывается в ``scope['state']['auth']`` (вместо
  ``request.state.auth``) — downstream handlers получают через
  ``request.state.auth`` алиасом.
- 401 отправляется через send (no-raise pattern).

Critical: scope['state'] модифицируется в __call__
(до downstream) — auth context доступен downstream-обработчикам
через request.state.auth. Это отличается от
AuthMethodHeader, где state читал из downstream.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePosixPath

# PERF-6.6 P12: orjson для auth 401 response body (auth hot-path).
import orjson as json
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from src.backend.core.auth import AuthContext, AuthMethod
from src.backend.core.errors import build_error_envelope
from src.backend.core.tenancy import bind_tenant_from_metadata, unbind_tenant

__all__ = ("DEFAULT_PUBLIC_PATH_PREFIXES", "AuthRequiredMiddleware", "is_path_public")


DEFAULT_PUBLIC_PATH_PREFIXES: tuple[str, ...] = (
    "/health",
    "/healthz",
    "/health/live",
    "/ready",
    "/readyz",
    "/livez",
    "/metrics",
    "/asyncapi",
    # /api/v1/asyncapi.{yaml,json} — та же спецификация, что публичный
    # bridge /asyncapi (app_factory). Точные пути: префиксного матчинга
    # недостаточно из-за суффиксов .yaml/.json.
    "/api/v1/asyncapi.yaml",
    "/api/v1/asyncapi.json",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/static",
    "/favicon.ico",
    # B-04 fix: /api/v1/auth/login удалён из public allowlist.
    # Step-up auth (LoginStepUpMiddleware) требует X-Step-Up-Token header
    # и rate-limits 10 attempts/5min per IP — login НЕ может быть public.
    # /api/v1/auth/methods остаётся public (Login page нужны available
    # methods до аутентификации).
    #
    # Prod-Readiness 2026-09-09 FIX (catch-22): B-04 удалил login из
    # public-префиксов ЭТОГО middleware, но auth_required стоит ВНЕШНЕ
    # LoginStepUpMiddleware — каждый POST /auth/login отклонялся 401
    # «Authentication required» (без Bearer ещё до step-up-проверки):
    # позитивный логин был невозможен. Login path снова public ЗДЕСЬ:
    # фактический guard — LoginStepUpMiddleware (X-Step-Up-Token +
    # rate-limit 10/5min), который перехватывает запрос следующим слоем.
    "/api/v1/auth/methods",
    "/api/v1/auth/login",
    # B-04 completion: выдаёт X-Step-Up-Token ДО аутентификации.
    "/api/v1/auth/step-up-request",
)


def is_path_public(path: str, prefixes: Iterable[str]) -> bool:
    """Возвращает ``True`` если ``path`` начинается с одного из ``prefixes``.

    Нормализация через :class:`PurePosixPath` устраняет ``..`` и двойные
    слэши; матчинг — строгий ``startswith`` на нормализованной строке.
    """
    normalized = str(PurePosixPath(path or "/"))
    for prefix in prefixes:
        norm_prefix = str(PurePosixPath(prefix))
        if normalized == norm_prefix or normalized.startswith(norm_prefix + "/"):
            return True
    return False


class AuthRequiredMiddleware:
    """Pure ASGI middleware: auth-guard для non-public endpoints.

    Поведение:
    1. Извлекает scope['path'] и scope['method'].
    2. Public-path → пробрасывает downstream без auth.
    3. OPTIONS preflight → пробрасывает downstream без auth.
    4. Иначе → вызывает ``verify_request`` для auth.
    5. Успех → записывает ``AuthContext`` в ``scope['state']['auth']``.
    6. Провал → 401 JSON через send (no-raise).

    Args:
        app: ASGI-приложение.
        public_prefixes: Префиксы путей, для которых auth не требуется.
        accepted_methods: Какие auth-методы пробовать (по умолчанию все).

    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        public_prefixes: Iterable[str] = DEFAULT_PUBLIC_PATH_PREFIXES,
        accepted_methods: Iterable[AuthMethod] | None = None,
    ) -> None:
        """Инициализирует middleware.

        Args:
            app: ASGI-приложение.
            public_prefixes: Префиксы путей, для которых auth не требуется.
            accepted_methods: Какие auth-методы пробовать (по умолчанию все).

        """
        self.app = app
        self.public_prefixes = tuple(public_prefixes)
        self._accepted_methods = (
            tuple(accepted_methods)
            if accepted_methods is not None
            else (AuthMethod.API_KEY, AuthMethod.JWT, AuthMethod.EXPRESS_JWT)
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Точка входа ASGI-протокола.

        Non-HTTP scope (``websocket`` / ``lifespan``) пробрасывается
        downstream без auth-проверки.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")

        # Public path → пробрасываем без auth.
        if is_path_public(path, self.public_prefixes):
            await self.app(scope, receive, send)
            return

        # OPTIONS preflight (CORS) → пробрасываем без auth.
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        # Authenticate.
        # Если предыдущий middleware (api_key, jwt, etc.) уже
        # установил scope['state']['auth'], не переписываем — это
        # ломало admin_roles и группы от API-ключа.
        existing_auth = (
            scope.get("state", {}).get("auth")
            if isinstance(scope.get("state"), dict)
            else None
        )
        if existing_auth is not None:
            await self.app(scope, receive, send)
            return
        ctx = await self._authenticate(scope, receive)
        if ctx is None:
            # 401 через send (no-raise).
            await self._send_401(send, scope)
            return

        # Устанавливаем AuthContext в scope['state'] для downstream.
        # В BaseHTTPMiddleware версии было request.state.auth — в pure
        # ASGI эквивалент это scope['state']['auth']. FastAPI автоматически
        # алиасит request.state на scope['state'], поэтому downstream
        # handlers получают ctx через request.state.auth без изменений.
        if "state" not in scope:
            scope["state"] = {}
        scope["state"]["auth"] = ctx

        # F-D1 (CRITICAL): связать tenant с principal'ом в ContextVar,
        # который читает ORM-фильтр (``core/tenancy/sqlalchemy_filter.py``)
        # и PostgreSQL RLS (``infrastructure/database/rls_listener.py``).
        # Раньше ContextVar не заполнялся НИГДЕ в request-path, поэтому
        # оба слоя выходили по ``return`` и не накладывали НИ ОДНОГО
        # условия — кросс-tenant чтение было возможно при включённом
        # ``rls_postgres_enforce=True``.
        # Токен обязателен: без сброса tenant утёк бы в следующий запрос.
        tenant_token = bind_tenant_from_metadata(ctx.metadata)

        # Auth OK → пробрасываем downstream.
        try:
            await self.app(scope, receive, send)
        finally:
            if tenant_token is not None:
                unbind_tenant(tenant_token)

    async def _authenticate(self, scope: Scope, receive: Receive) -> AuthContext | None:
        """Вызывает verify_request для auth (helper).

        verify_request имеет signature ``(Request, methods)``.
        Конструируем Starlette Request из scope+receive для совместимости
        с public API auth_selector.
        """
        # Public verify_request вместо private _VERIFIERS access.
        from src.backend.core.auth.auth_selector import verify_request

        request = Request(scope, receive=receive)
        return await verify_request(request, methods=self._accepted_methods)

    @staticmethod
    async def _send_401(send: Send, scope: Scope) -> None:
        """Отправляет 401 JSON response через send.

        Тело — общий error envelope (``code``, ``detail``, ``error_id``):
        эта схема объявлена для 401 в OpenAPI, и фаззинг сверяет с ней ответ.
        """
        body = json.dumps(
            build_error_envelope(
                code="authentication_required",
                detail="Authentication required",
                scope=scope,
            )
        )
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("latin-1")),
                    (b"www-authenticate", b"Bearer"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
