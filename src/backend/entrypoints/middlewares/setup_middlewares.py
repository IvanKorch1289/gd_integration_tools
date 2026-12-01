"""Настройка цепочки ASGI middleware через :class:`MiddlewareRegistry`.

S17 ADR-NEW-2: built-in middleware регистрируются в реестре с явным
``order``, плагины могут расширять цепочку через ``plugin.toml``
``[[middleware]]`` или entry-points ``gd_integration_tools.middleware_hooks``.

Внешний API :func:`setup_middlewares` неизменён — внутри он строит
:class:`MiddlewareRegistry`, регистрирует 25+ built-in middleware с
ordering'ом по слоям и вызывает ``apply_to_app``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.backend.core.logging import get_logger

if TYPE_CHECKING:
    from fastapi import FastAPI

    from src.backend.entrypoints.middlewares.registry import MiddlewareRegistry

__all__ = ("build_default_registry", "setup_middlewares")


def build_default_registry() -> MiddlewareRegistry:
    """Сконструировать ``MiddlewareRegistry`` с предзаполненными built-in.

    Order распределён по 4 слоям:

    * Layer 1 (early exit, 0-249) — отсекаем невалидные запросы до работы.
    * Layer 2 (request mgmt, 250-499) — ID, tenant, context, idempotency, timeout.
    * Layer 3 (body/auth, 500-749) — cache, compression, masking, auth.
    * Layer 4 (logging/metrics, 750-999) — audit, OTel, Prometheus.

    Порядок применения совпадает с историческим жёстким списком.
    """
    from fastapi.middleware.trustedhost import TrustedHostMiddleware

    from src.backend.core.config.features import feature_flags
    from src.backend.core.config.settings import settings
    from src.backend.entrypoints.middlewares.admin_ip import IPRestrictionMiddleware
    from src.backend.entrypoints.middlewares.api_key import APIKeyMiddleware
    from src.backend.entrypoints.middlewares.audit_log import AuditLogMiddleware
    from src.backend.entrypoints.middlewares.audit_replay import AuditReplayMiddleware
    from src.backend.entrypoints.middlewares.auth_method_header import (
        AuthMethodHeaderMiddleware,
    )
    from src.backend.entrypoints.middlewares.auth_required import AuthRequiredMiddleware
    from src.backend.entrypoints.middlewares.blocked_routes import (
        BlockedRoutesMiddleware,
    )
    from src.backend.entrypoints.middlewares.brotli_compression import (
        BrotliCompressionMiddleware,
    )
    from src.backend.entrypoints.middlewares.circuit_breaker import (
        BreakerPolicy,
        CircuitBreakerMiddleware,  # S81 W2: restored
    )
    from src.backend.entrypoints.middlewares.correlation import CorrelationIdMiddleware
    from src.backend.entrypoints.middlewares.cors import PreflightCORSMiddleware
    from src.backend.entrypoints.middlewares.data_masking import DataMaskingMiddleware
    from src.backend.entrypoints.middlewares.degradation import DegradationMiddleware
    from src.backend.entrypoints.middlewares.exception_handler import (
        ExceptionHandlerMiddleware,
    )
    from src.backend.entrypoints.middlewares.global_ratelimit import (
        GlobalRateLimitMiddleware,
        build_rate_limit_checker,
    )
    from src.backend.entrypoints.middlewares.idempotency import (
        IdempotencyHeaderMiddleware,
        build_idempotency_backend,
    )
    from src.backend.entrypoints.middlewares.otel_middleware import OtelMiddleware
    from src.backend.entrypoints.middlewares.registry import MiddlewareRegistry
    from src.backend.entrypoints.middlewares.request_body_cache import (
        RequestBodyCacheMiddleware,
    )
    from src.backend.entrypoints.middlewares.request_context import (
        RequestContextMiddleware,
    )
    from src.backend.entrypoints.middlewares.request_id import RequestIDMiddleware
    from src.backend.entrypoints.middlewares.request_log import (
        InnerRequestLoggingMiddleware,
    )
    from src.backend.entrypoints.middlewares.response_cache import (
        ResponseCacheMiddleware,
    )
    from src.backend.entrypoints.middlewares.security_headers import (
        SecurityHeadersMiddleware,
    )
    from src.backend.entrypoints.middlewares.tenant import TenantMiddleware
    from src.backend.entrypoints.middlewares.tenant_resource_isolation import (
        TenantResourceIsolationMiddleware,
    )
    from src.backend.entrypoints.middlewares.timeout import TimeoutMiddleware

    registry = MiddlewareRegistry()

    # Layer 1: early exit (0-249) ------------------------------------------ #
    registry.register_builtin("exception_handler", ExceptionHandlerMiddleware, order=10)
    registry.register_builtin(
        "global_ratelimit",
        GlobalRateLimitMiddleware,
        {"checker": build_rate_limit_checker()},
        order=20,
    )
    registry.register_builtin(
        "trusted_host",
        TrustedHostMiddleware,
        {"allowed_hosts": settings.secure.allowed_hosts},
        order=50,
    )
    registry.register_builtin("blocked_routes", BlockedRoutesMiddleware, order=70)
    registry.register_builtin("ip_restriction", IPRestrictionMiddleware, order=90)
    registry.register_builtin("api_key", APIKeyMiddleware, order=110)

    # Layer 2: request management (250-499) -------------------------------- #
    # S81 W2: CircuitBreakerMiddleware RESTORED (FINAL_REPORT_V2 P1 #8).
    # Removed в A2 (ADR-005) — global-state bug. S81 design:
    # per-route state, sliding window, BreakerPolicy config (NO global).
    # Order=250: early enough to reject unhealthy upstreams before
    # processing.
    registry.register_builtin(
        "circuit_breaker",
        CircuitBreakerMiddleware,
        {
            "default_policy": BreakerPolicy(
                failure_threshold=5, window_seconds=60.0, reset_timeout=30.0
            )
        },
        order=250,
    )
    registry.register_builtin("request_id", RequestIDMiddleware, order=260)
    # Sprint 0 #12: correlation-id propagation (X-Correlation-ID header).
    registry.register_builtin("correlation_id", CorrelationIdMiddleware, order=280)
    # Sprint 1 V16: tenant_id propagation (X-Tenant-ID → contextvar).
    registry.register_builtin("tenant", TenantMiddleware, order=300)
    # S17 ADR-NEW-3: unified RequestContext snapshot (после tenant).
    registry.register_builtin("request_context", RequestContextMiddleware, order=320)
    # Sprint 5 (audit 2026-09-22 P0): framework-level ownership check.
    # Без зарегистрированных checker'ов запрос проходит дальше без
    # object-level проверки; эта ветка логируется на уровне warning.
    #
    # ВАЖНО (аудит 2026-10-01, runtime-замер middleware_actual_order.json):
    # из-за LIFO-семантики add_middleware ВЫСОКИЙ order = ВНЕШНИЙ, поэтому
    # при order=330 этот middleware выполняется РАНЬШЕ tenant (order=300),
    # а не «после него». Прежний комментарий «Порядок: после tenant (300) —
    # tenant-идентичность уже в scope/state» описывал порядок РЕГИСТРАЦИИ,
    # а не порядок ВЫПОЛНЕНИЯ, и был противоречив фактическому поведению.
    #
    # Источник tenant (D-4, исправлено 2026-10-05): AuthContext.metadata
    # ['tenant_id'] -> scope.state['tenant_id']. Заголовок X-Tenant-ID НЕ
    # является источником: он обязан совпадать с аутентифицированным
    # tenant'ом, иначе 403 tenant_mismatch (SECURITY-P0-002). До этого
    # приоритет был header -> state, то есть недоверенный заголовок подменял
    # аутентифицированного tenant'а.
    #
    # Статус (D-4, 2026-10-05): object-level авторизация на этой поверхности
    # НЕ ВЫПОЛНЯЕТСЯ, и это не «нулевая стоимость»:
    #   * register_ownership_checker не вызывается ни одним production-сайтом
    #     (0 совпадений в src/ extensions/ routes/ plugins/ testkit/);
    #   * даже с зарегистрированным checker'ом ветка проверки недостижима —
    #     0 из 6 DEFAULT_PATTERNS совпадают с живыми путями: реальная
    #     CRUD-поверхность /api/v1/auto/<entity>.<action> передаёт id в теле,
    #     а паттерны описывают несуществующую раскладку /api/v1/<entity>/{id}.
    # Реальная граница владения — ORM tenant-фильтр; остающийся обход через
    # UNION/CTE закрывается PostgreSQL RLS (ADR на D-4C).
    registry.register_builtin(
        "tenant_resource_isolation", TenantResourceIsolationMiddleware, order=330
    )
    # Sprint 0 #12 + V5: Idempotency-Key для POST/PATCH (Redis backend).
    registry.register_builtin(
        "idempotency",
        IdempotencyHeaderMiddleware,
        {"backend": build_idempotency_backend()},
        order=340,
    )
    # W26.5: блокирует POST/PUT/PATCH/DELETE при degraded db_main.
    registry.register_builtin("degradation", DegradationMiddleware, order=360)
    # IL-OBS1 (ADR-032): кэш body для downstream middleware.
    registry.register_builtin(
        "request_body_cache", RequestBodyCacheMiddleware, order=380
    )
    registry.register_builtin("timeout", TimeoutMiddleware, order=400)

    # Layer 3: body / auth (500-749) --------------------------------------- #
    registry.register_builtin("data_masking", DataMaskingMiddleware, order=580)
    # Wave 8.1: маркер успешной аутентификации в response.
    registry.register_builtin(
        "auth_method_header", AuthMethodHeaderMiddleware, order=600
    )
    # V7: глобальный defense-in-depth auth-guard.
    registry.register_builtin("auth_required", AuthRequiredMiddleware, order=620)
    # S184: CSRF protection для cookie-based auth.
    # ADR-0422: порядок исправлен — CSRF перенесён ВНУТРЬ auth-guard'а
    # (order 590 < 620, при LIFO это означает «выполняется ПОСЛЕ»).
    # Раньше CSRF стоял на 740 (выше auth_required) и отвечал 403
    # ``csrf_token_missing`` раньше, чем auth-guard успевал ответить 401
    # на запрос без ключа — то есть 253 мутации отдавали неверный код.
    # Теперь: нет ключа → 401; ключ есть, CSRF-токена нет → 403.
    #
    # Double-Submit Cookie pattern для state-changing methods.
    from src.backend.entrypoints.middlewares.csrf import CSRFMiddleware

    registry.register_builtin(
        "csrf",
        CSRFMiddleware,
        {
            "enabled": settings.secure.csrf_enabled
            if hasattr(settings.secure, "csrf_enabled")
            else True,
            "safe_paths": (
                "/api/v1/webhook/",
                "/api/v1/auth/login",
                "/api/v1/auth/step-up-request",
            ),  # M6-#3: pre-auth issuance
        },
        order=590,
    )
    # S183: AI tool whitelist enforcement (S-3 fix — Master Prompt §3.3).
    # Layer 3 — после auth, до DSL execution.
    from src.backend.entrypoints.middlewares.ai_tool_whitelist import (
        AIToolWhitelistMiddleware,
    )

    registry.register_builtin(
        "ai_tool_whitelist",
        AIToolWhitelistMiddleware,
        {"enabled": feature_flags.ai_agent_dsl_enabled},
        order=640,
    )
    # B-04 completion (M6-#3, prod-fix 2026-09-09): step-up guard для
    # /auth/login — X-Step-Up-Token (подписной, TTL 600s) + rate-limit
    # 10/5min per-IP. Работает ПОСЛЕ auth_required (login — public path).
    from src.backend.entrypoints.middlewares.login_step_up import LoginStepUpMiddleware

    registry.register_builtin("login_step_up", LoginStepUpMiddleware, order=650)
    # S183: WebSocket rate limit (registered after auth, Layer 3).
    from src.backend.entrypoints.middlewares.ws_rate_limit import (
        WebSocketRateLimitMiddleware,
    )

    registry.register_builtin("ws_rate_limit", WebSocketRateLimitMiddleware, order=660)
    # S183: Webhook signature verification (Layer 3, before auth).
    # V9 hotfix (S204 retro-audit C-NEW-3): пробрасываем secrets из settings —
    # раньше регистрация без kwargs оставляла self._secrets={}, что позволяло
    # каждому inbound-webhook проходить без проверки подписи.
    from src.backend.entrypoints.middlewares.webhook_signature import (
        WebhookSignatureMiddleware,
    )

    registry.register_builtin(
        "webhook_signature",
        WebhookSignatureMiddleware,
        {
            "secrets_by_prefix": settings.secure.webhook_signature_secrets,
            # Safe-by-default: missing secret для protected prefix → 503,
            # а не silent skip. Operator отключает явно через SEC_WEBHOOK_SIGNATURE_FAIL_CLOSED=false
            # только для dev/test, где вебхуки без подписи — штатный кейс.
            "fail_closed": settings.secure.webhook_signature_fail_closed,
        },
        order=680,
    )
    # S183: PII masking in response (Layer 3, after auth).
    from src.backend.entrypoints.middlewares.pii_masking_response import (
        PIIMaskingResponseMiddleware,
    )

    registry.register_builtin(
        "pii_masking_response", PIIMaskingResponseMiddleware, order=700
    )
    # P2-5 (CODE_AUDIT_2026-11-18): response_cache перенесён ВЫШЕ обоих
    # маскеров (был order=520 — ВНУТРИ data_masking 580 и
    # pii_masking_response 700).
    #
    # Дефект: из-за LIFO-семантики add_middleware (высокий order = внешний)
    # middleware с order=520 отрабатывал на response-пути ПЕРВЫМ, то есть
    # видел СЫРОЕ тело. ETag считался по нему, а клиент получал
    # ЗАМАСКИРОВАННОЕ тело → идентификатор не соответствовал контенту:
    # условный GET отдавал «не то» тело, а CDN/браузер кэшировал по
    # чужому идентификатору (и два разных PII в одном ответе давали один
    # ETag на разных клиентов).
    #
    # Инвариант: ETag = хеш байтов, которые РЕАЛЬНО уходят клиенту.
    # Поэтому response_cache обязан быть ВНЕШНЕ маскеров (получает уже
    # замаскированное тело) и ВНУТРЕННЕ сжатия (900/920 — сжатие
    # остаётся последним преобразованием тела, см. инвариант в
    # test_compression_masking_order.py).
    registry.register_builtin(
        "response_cache", ResponseCacheMiddleware, {"max_age": 60}, order=710
    )
    # S183: RPA policy deny-by-default (Layer 3, after auth).
    # Per Master Prompt §3.3: обязателен для банковской шины.
    from src.backend.entrypoints.middlewares.rpa_policy import RpaPolicyMiddleware

    registry.register_builtin("rpa_policy", RpaPolicyMiddleware, order=720)

    # Layer 4: logging / metrics (750-999) --------------------------------- #
    registry.register_builtin("audit_log", AuditLogMiddleware, order=760)
    registry.register_builtin(
        "audit_replay", AuditReplayMiddleware, {"sample_rate": 1.0}, order=780
    )
    registry.register_builtin(
        "inner_request_logging", InnerRequestLoggingMiddleware, order=800
    )
    # IL-OBS1 (ADR-032): FastAPI OTEL middleware — HTTP-span с tenant/route_id.
    registry.register_builtin("otel", OtelMiddleware, order=820)
    # HTTP-метрики Prometheus собирает собственный middleware
    # (infrastructure/application/monitoring.py, подключается в setup_monitoring):
    # его метрики используют дашборды и алерты. starlette_exporter здесь не
    # регистрируется — второй сборщик инструментировал каждый запрос дважды.
    registry.register_builtin("security_headers", SecurityHeadersMiddleware, order=860)
    # Ledger W1 (M5-#2 wire): graceful shutdown gate — outermost (880,
    # LIFO: высокий order = первый на request). Pure-ASGI — BaseHTTPMiddleware
    # несовместим с chain'ом на /docs, /redoc, /metrics (см. gzip выше).
    # Drain дергается из plugins/composition/lifecycle/shutdown.py (step 0).
    from src.backend.entrypoints.middlewares.graceful_shutdown import (
        GracefulShutdownMiddleware,
    )

    # C-P2-1 (review 2026-09-04): drain-таймаут согласован с k8s-бюджетом
    # (окно приложения = graceful_shutdown_timeout − 15 preStop; drain
    # получает половину, вторую — TaskRegistry на шаге 14 shutdown).
    drain_timeout = 7.5
    try:
        app_settings = settings.app if hasattr(settings, "app") else settings
        if hasattr(app_settings, "graceful_shutdown_timeout"):
            drain_timeout = max(
                5.0, (float(app_settings.graceful_shutdown_timeout) - 15.0) / 2
            )
    except (
        Exception
    ):  # pragma: no cover  # nosec B110 — settings недоступны (unit-light)
        pass
    registry.register_builtin(
        "graceful_shutdown",
        GracefulShutdownMiddleware,
        {"drain_timeout": drain_timeout},
        order=880,
    )

    # ── Сжатие ответа: ПОСЛЕДНЯЯ стадия конвейера (900/920) ────────────── #
    #
    # P0 (аудит 2026-10-06, воспроизведено на живом сервере): сжатие стояло
    # ВНУТРИ body-rewriting middleware — brotli=540, gzip=560 против
    # data_masking=580 и pii_masking_response=700. Из-за LIFO-семантики
    # add_middleware (высокий order = внешний) маскеры оказывались СНАРУЖИ
    # компрессии и получали уже сжатые байты.
    #
    # Симптом: любой JSON-ответ ≥ gzip_minimum_size (500), отданный клиенту
    # с Accept-Encoding: gzip, превращался в
    #   HTTP 200 + Content-Encoding: gzip
    #   + {"error":"response_masking_failed", ...}   (plain JSON, 104 байта)
    # Лог сервера: UnicodeDecodeError: 'utf-8' codec can't decode byte 0x8b
    # в position 1 (0x8b — второй байт gzip-магии 1f 8b) на
    # data_masking.py::_mask_bytes. То есть настоящий ответ терялся целиком,
    # а клиент получал заглушку с кодом 200. httpx падал с DecodingError,
    # curl — молча отдавал мусор, поэтому cURL-батарея это не ловила.
    # Затронуты /api/v1/admin/actions и /ready (всё, что крупнее 500 байт);
    # /openapi.json и /metrics уцелели только потому, что исключены из
    # маскирования и из сжатия соответственно.
    #
    # Инвариант: компрессия — последнее преобразование тела ответа, поэтому
    # она обязана быть ВНЕШНЕЙ всех middleware, переписывающих body
    # (маскеры, error-envelope, кэш). Иначе они получают нечитаемые байты.
    if settings.app.compression_brotli:
        # S10 K2 W2 (PERF-6.6): Brotli. Выше GZIP (920 > 900 → внешний).
        registry.register_builtin(
            "brotli",
            BrotliCompressionMiddleware,
            {
                "minimum_size": settings.app.brotli_minimum_size,
                "quality": settings.app.brotli_quality,
            },
            order=920,
        )
    # D-AUDIT-17601 fix (cycle 176): use custom GZipCompressionExcluding
    # middleware (pure ASGI + path exclusion) instead of FastAPI's
    # default GZipMiddleware (BaseHTTPMiddleware — incompatible с
    # project's pure ASGI chain на /docs, /redoc, /metrics).
    from src.backend.entrypoints.middlewares.gzip_compression_excluding import (
        GZipCompressionExcludingMiddleware,
    )

    registry.register_builtin(
        "gzip",
        GZipCompressionExcludingMiddleware,
        {
            "minimum_size": settings.app.gzip_minimum_size,
            "compresslevel": settings.app.gzip_compresslevel,
        },
        order=900,
    )

    # ── CORS: самый ВНЕШНИЙ middleware (950) ───────────────────────────── #
    #
    # ADR-0422: CORS стоял на order=30 — при LIFO-семантике add_middleware
    # это САМЫЙ ВНУТРЕННИЙ built-in, то есть он выполнялся ПОСЛЕ
    # api_key (110) и auth_required (620). Браузер шлёт preflight (OPTIONS)
    # без credentials → запрос гасился 401 раньше, чем CORS успевал
    # ответить, и cross-origin UI не работал вовсе.
    #
    # Теперь CORS — внешний слой: preflight гасится сразу (204 +
    # Access-Control-*), а любой ответ (401/403/429/503) получает
    # CORS-заголовки и читается браузером.
    #
    # Порядок относительно сжатия (900/920) не важен для тела: CORS
    # добавляет только заголовки, тело не переписывает.
    cors_origins = list(settings.secure.cors_origins)
    if not cors_origins:
        # Не пустой список «молча»: оператор должен увидеть причину
        # (cross-origin запросы будут отклоняться с 400).
        get_logger("entrypoints.middlewares.cors").warning(
            "cors.origins_empty",
            extra={
                "event": "cors.origins_empty",
                "hint": "задайте SEC_CORS_ORIGINS или security.cors_origins в профиле",
            },
        )
    registry.register_builtin(
        "cors",
        PreflightCORSMiddleware,
        {
            "allow_origins": cors_origins,
            "allow_credentials": settings.secure.cors_allow_credentials,
            "allow_methods": settings.secure.cors_allow_methods,
            "allow_headers": settings.secure.cors_allow_headers,
            "expose_headers": ["X-Request-ID"],
            "max_age": 600,
        },
        order=950,
    )

    return registry


def setup_middlewares(app: FastAPI) -> None:
    """Инициализирует и настраивает цепочку middleware для FastAPI.

    Делегирует регистрацию :class:`MiddlewareRegistry` (S17 ADR-NEW-2).
    Built-in 25+ middleware распределены по 4 слоям через ``order``,
    плагины расширяют цепочку через ``plugin.toml`` или entry-points.

    Args:
        app: Экземпляр FastAPI для настройки.

    Raises:
        RuntimeError: При несовместимых типах для middleware.

    """
    registry = build_default_registry()
    try:
        registry.register_from_entry_points()
    except ValueError as exc:
        raise RuntimeError(f"Ошибка загрузки middleware entry-points: {exc}") from exc
    try:
        registry.apply_to_app(app)
    except TypeError as exc:
        raise RuntimeError(f"Ошибка конфигурации middleware: {exc}") from exc
