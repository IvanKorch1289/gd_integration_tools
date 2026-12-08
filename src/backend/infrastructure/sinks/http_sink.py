"""HTTPSink — отправка REST-запроса через ``httpx``.

Модульная функция :func:`head_health` — общий HEAD-health для HTTP-каналов
(используется также :class:`WebhookSink`).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from src.backend.core.interfaces.sink import Sink, SinkKind, SinkResult
from src.backend.core.resilience.connector_breaker import with_breaker
from src.backend.core.resilience.retry import with_retry
from src.backend.core.security.connector_auth import require_capability
from src.backend.infrastructure.clients.base_connector import HealthResult
from src.backend.infrastructure.security.connector_rate_limiter import (
    get_connector_rate_limiter,
)
from src.backend.infrastructure.sinks._timeouts import DEFAULT_SINK_TIMEOUT_S

#: Ошибки транспорта, которые имеет смысл повторять (ADR-0429). httpx-типы
#: включены явно: ``httpx.TransportError`` не наследует ``OSError``.
_RETRYABLE_TRANSPORT_ERRORS = (
    ConnectionError,
    TimeoutError,
    OSError,
    httpx.TransportError,
)

__all__ = ("HttpSink", "head_health")


@dataclass(slots=True)
class HttpSink(Sink):
    """REST sink: POST/PUT/PATCH/DELETE на заданный URL.

    Args:
        sink_id: Уникальный идентификатор в реестре.
        url: Целевой URL.
        method: HTTP-метод (``POST`` по умолчанию).
        headers: Заголовки запроса (например, авторизация).
        timeout: Таймаут в секундах.

    Behaviour:
        * При HTTP 2xx — ``SinkResult(ok=True, external_id=<X-Request-Id>?,
          details={"status_code": ..., "elapsed_ms": ...})``.
        * При HTTP 4xx/5xx или сетевой ошибке —
          ``SinkResult(ok=False, details={"error": ..., "status_code": ...})``.

    """

    sink_id: str
    url: str
    method: str = "POST"
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = DEFAULT_SINK_TIMEOUT_S
    kind: SinkKind = field(default=SinkKind.HTTP, init=False)

    @with_breaker("http_sink")
    @with_retry(max_attempts=3, retry_on=_RETRYABLE_TRANSPORT_ERRORS)
    @require_capability("http.send", action="write")
    async def send(  # type: ignore[override]  # R2.MYPY: Sink.send signature mismatch,
        self, payload: Any
    ) -> SinkResult:
        """Отправляет ``payload`` в ``url`` указанным методом."""
        # S1: per-connector rate limit (100/s).
        limiter = get_connector_rate_limiter()
        limiter.register(f"{self.sink_id}_{self.kind}", "100/s", 100)
        await limiter.check(f"{self.sink_id}_{self.kind}")

        try:
            import httpx

            from src.backend.core.net import OutboundHttpClient
        except ImportError:
            return SinkResult(ok=False, details={"error": "httpx not installed"})

        try:
            async with OutboundHttpClient(
                timeout=httpx.Timeout(self.timeout)
            ) as client:
                response = await client.request(
                    method=self.method,
                    url=self.url,
                    json=payload if not isinstance(payload, (bytes, str)) else None,
                    content=payload if isinstance(payload, (bytes, str)) else None,  # type: ignore[arg-type]
                    headers=self.headers,
                )
        except _RETRYABLE_TRANSPORT_ERRORS:
            # ADR-0429: transient-ошибка транспорта доходит до with_retry
            # (broad except превращал её в ok=False → retry не срабатывал).
            raise
        except Exception as exc:
            return SinkResult(
                ok=False, details={"error": str(exc) or exc.__class__.__name__}
            )

        ok = 200 <= response.status_code < 300
        return SinkResult(
            ok=ok,
            external_id=response.headers.get("x-request-id"),
            details={
                "status_code": response.status_code,
                "elapsed_ms": int(response.elapsed.total_seconds() * 1000),
            },
        )

    async def health(self, mode: Literal["fast", "deep"] = "fast") -> HealthResult:
        """HEAD-запрос на URL; ``ok`` при 2xx/3xx/4xx (адрес отвечает)."""
        return await head_health(self.url, self.timeout, mode)


async def head_health(
    url: str, timeout: float, mode: Literal["fast", "deep"]
) -> HealthResult:
    """HEAD-запрос к ``url`` для health-проверки HTTP-канала.

    4xx считается «адрес отвечает» (метод не разрешён и т.п.), 5xx и сетевые
    ошибки — провал.
    """
    try:
        import httpx

        from src.backend.core.net import OutboundHttpClient
    except ImportError:
        return HealthResult.failed(error="httpx not installed", mode=mode)
    start = time.perf_counter()
    try:
        async with OutboundHttpClient(timeout=httpx.Timeout(timeout)) as client:
            # ``HEAD`` через ``request`` — ``OutboundHttpClient`` не
            # имеет shortcut'а ``head``, request совместим со всеми
            # методами + поддерживает WAF-проверку.
            response = await client.request("HEAD", url)
        latency_ms = (time.perf_counter() - start) * 1000.0
        if response.status_code < 500:
            return HealthResult.ok(
                latency_ms=latency_ms, mode=mode, status_code=response.status_code
            )
        return HealthResult.failed(
            error=f"HTTP {response.status_code}", mode=mode, latency_ms=latency_ms
        )
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return HealthResult.failed(
            error=f"{type(exc).__name__}: {exc}", mode=mode, latency_ms=latency_ms
        )
