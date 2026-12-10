"""HTTP-клиент на ``httpx`` (ADR-009) с HTTP/2.

Заменяет legacy ``http.py`` (aiohttp-based). Полный переход коннекторов
выполняется в A4; webhook, CDC и search-providers перенесены сюда же.

Особенности:
* HTTP/2 включён по умолчанию (``http2=True``). Auto-fallback на HTTP/1.1.
* Bulkhead + adaptive TimeLimiter из ``infrastructure.resilience``.
* Per-resource RateLimiter (Redis token-bucket).
* Retry — ``tenacity``; единый источник правды.
* Per-host circuit breaker — единый фасад
  ``infrastructure.resilience.breaker.BreakerRegistry`` (purgatory backend).
* orjson — дефолтный JSON-сериализатор.
"""

from __future__ import annotations

import asyncio
import logging  # keep for DEBUG constant; get_logger from factory below
import threading
import weakref
from collections.abc import Mapping
from typing import Any

import httpx
from tenacity import (
    RetryError,
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_random,
)

from src.backend.core.codec.json import json_dumps
from src.backend.core.config.settings import settings
from src.backend.core.logging import get_logger
from src.backend.core.resilience.breaker import (
    Breaker,
    BreakerSpec,
    CircuitOpen,
    get_breaker_registry,
)
from src.backend.infrastructure.clients.transport.httpx_cache_adapter import (
    build_cache_transport,
    is_hishel_available,
)
from src.backend.infrastructure.resilience.bulkhead import registry as bulkhead_registry
from src.backend.infrastructure.resilience.time_limiter import TimeLimiter
from src.backend.infrastructure.resilience.unified_rate_limiter import (
    RateLimitExceeded,
    ResourceRateLimiter,
)

breaker_registry = get_breaker_registry()

__all__ = (
    "HttpxClient",
    "build_unified_transport",
    "get_httpx_client",
    "is_httpx_retries_available",
)

logger = get_logger("transport.httpx")


def is_httpx_retries_available() -> bool:
    """Проверяет доступность пакета ``httpx-retries`` (lazy-import friendly).

    Returns:
        ``True`` если ``httpx_retries`` импортируется без ошибок.

    """
    try:
        import httpx_retries  # noqa: F401 — availability probe

        return True
    except ImportError:
        return False


def build_unified_transport(
    *,
    max_retries: int = 3,
    backoff_factor: float = 0.5,
    retry_status_codes: tuple[int, ...] = (),
    enable_cache: bool = True,
    cache_dir: str | None = None,
) -> httpx.AsyncBaseTransport:
    """Собирает unified-transport stack: HTTPTransport → RetryTransport → CacheTransport.

    Единый transport stack для всех external API. При отсутствии
    опциональных пакетов (``httpx-retries`` / ``hishel``) gracefully fallback
    на следующий доступный слой.

    **Retry de-stack.**
    ``retry_status_codes`` defaults to ``()`` (empty tuple). httpx-retries now
    handles **only transport-level errors** (connection reset, DNS failures).
    HTTP status code retries (429/502/503/504) are handled by application-level
    ``tenacity`` decorators via :mod:`core.resilience.retry` — keeping retry
    logic in one place to avoid stacked backoffs (was up to 5×5=25 attempts).

    Args:
        max_retries: Максимум попыток retry на transport errors (connection
            reset, DNS failures). Default 3 (reduced from 5).
        backoff_factor: Множитель экспоненциального backoff.
        retry_status_codes: **DEPRECATED for status codes** — kept for backward
            compatibility but defaults to empty. Pass non-empty tuple ONLY if
            you explicitly want status-based retry at transport layer (rare).
            For application-level status retry, use ``tenacity`` decorator from
            :mod:`core.resilience.retry`.
        enable_cache: Включить Hishel cache transport (RFC 7234).
        cache_dir: Путь к директории cache (если ``None`` — system temp).

    Returns:
        ``httpx.AsyncBaseTransport`` — самый внешний слой stack.

    Note:
        Lazy-import: оба пакета (``httpx-retries`` + ``hishel``) опциональны.
        При их отсутствии возвращается чистый ``httpx.AsyncHTTPTransport``.

    """
    base: httpx.AsyncBaseTransport = httpx.AsyncHTTPTransport(http2=True)

    if is_httpx_retries_available():
        try:
            from httpx_retries import Retry, RetryTransport

            retry_obj = Retry(
                total=max_retries,
                backoff_factor=backoff_factor,
                status_forcelist=list(retry_status_codes),
            )
            base = RetryTransport(transport=base, retry=retry_obj)
            logger.debug(
                "httpx_retries RetryTransport активирован (transport-level only)"
            )
        except Exception as exc:
            logger.warning("httpx_retries init failed: %s", exc)

    if enable_cache and is_hishel_available():
        cached = build_cache_transport(base, cache_dir=cache_dir)
        if cached is not None:
            base = cached
            logger.debug("hishel CacheTransport активирован")

    return base


class _HttpxLoopState:
    """Loop-привязанное состояние синглона ``HttpxClient``.

    httpcore (anyio-backend) биндит ``read_event`` TCP-соединений к loop
    создания, ``asyncio.Lock`` — к loop первого acquire: один клиент/lock
    не обслуживает два event loop'а (KNOWN_ISSUES 2026-12-09). Каждый loop
    получает своё состояние lazily; ключ — слабая ссылка на loop.
    """

    __slots__ = ("client", "lock")

    def __init__(self) -> None:
        self.client: httpx.AsyncClient | None = None
        self.lock = asyncio.Lock()


class HttpxClient:
    """Thin async HTTP/2 клиент поверх httpx + resilience."""

    def __init__(self) -> None:
        self._states_guard = threading.Lock()
        self._states: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, _HttpxLoopState
        ] = weakref.WeakKeyDictionary()
        self._time_limiter = TimeLimiter(name="httpx-global")
        self._rate_limiter = ResourceRateLimiter()
        self._http_settings = settings.http_base_settings
        self._cert_subscribed: bool = False

    def _state(self) -> _HttpxLoopState:
        """Состояние текущего event loop (lazily; прод-режим — одно)."""
        loop = asyncio.get_running_loop()
        with self._states_guard:
            state = self._states.get(loop)
            if state is None:
                state = _HttpxLoopState()
                self._states[loop] = state
            return state

    async def _ensure_client(self) -> httpx.AsyncClient:
        state = self._state()
        async with state.lock:
            if state.client is None or state.client.is_closed:
                limits = httpx.Limits(
                    max_connections=self._http_settings.limit,
                    max_keepalive_connections=self._http_settings.limit_per_host,
                    keepalive_expiry=self._http_settings.keepalive_timeout,
                )
                timeout = httpx.Timeout(
                    connect=self._http_settings.connect_timeout,
                    read=self._http_settings.sock_read_timeout,
                    write=self._http_settings.sock_read_timeout,
                    pool=self._http_settings.total_timeout,
                )
                cert = self._build_cert_tuple()
                kwargs: dict[str, Any] = {
                    "http2": True,
                    "http1": True,
                    "timeout": timeout,
                    "limits": limits,
                    "verify": bool(self._http_settings.ssl_verify),
                    "trust_env": True,
                    "follow_redirects": True,
                }
                if cert is not None:
                    kwargs["cert"] = cert

                # Feature-flagged unified transport (httpx-retries + hishel cache).
                # Default-OFF до staging-smoke; graceful fallback на встроенный httpx.
                if self._is_unified_transport_enabled():
                    try:
                        kwargs["transport"] = build_unified_transport(
                            max_retries=self._http_settings.max_retries,
                            backoff_factor=self._http_settings.retry_backoff_factor,
                        )
                    except Exception as exc:
                        logger.warning(
                            "unified transport build failed, fallback: %s", exc
                        )

                state.client = httpx.AsyncClient(**kwargs)
                self._maybe_subscribe_rotation()
            return state.client

    @staticmethod
    def _is_unified_transport_enabled() -> bool:
        """Проверяет feature-flag ``httpx_unified_transport`` (default-OFF).

        Returns:
            ``True`` если flag активирован в текущем окружении.

        """
        try:
            from src.backend.core.config.features import feature_flags

            return bool(getattr(feature_flags, "httpx_unified_transport", False))
        except ImportError as exc:
            # D-AUDIT-15401 fix: narrow от bare
            # 'except Exception: _' (swallow'ил SystemExit/KeyboardInterrupt)
            # до конкретного ImportError. Soft-fail behavior сохранён
            # (return False → default HTTP transport).
            logger.debug(
                "http_httpx: feature_flags import failed "
                "(exc_type=%s exc_msg=%s) — using default transport",
                type(exc).__name__,
                exc,
            )
            return False

    def _build_cert_tuple(self) -> tuple[str, str] | tuple[str, str, str] | None:
        """Собирает ``cert`` для ``httpx.AsyncClient`` или ``None`` (no-op)."""
        cert_path = self._http_settings.client_cert_path
        key_path = self._http_settings.client_key_path
        if cert_path is None or key_path is None:
            return None
        password = self._http_settings.client_cert_password
        if password is not None:
            return (str(cert_path), str(key_path), password.get_secret_value())
        return (str(cert_path), str(key_path))

    def _maybe_subscribe_rotation(self) -> None:
        """Подписаться на ``CertStore.on_rotation`` если он зарегистрирован.

        Идемпотентно — повторная подписка пропускается. На событии ротации
        под локом закрываем старый ``AsyncClient`` и сбрасываем self._client,
        чтобы следующий ``_ensure_client`` пересоздал его с новым cert.
        """
        if self._cert_subscribed:
            return
        cert_path = self._http_settings.client_cert_path
        if cert_path is None:
            return
        try:
            from src.backend.core.svcs_registry import get_service, has_service
            from src.backend.infrastructure.security.cert_store import CertStore
        except Exception as _:
            return
        if not has_service(CertStore):
            return
        try:
            cert_store = get_service(CertStore)
        except Exception as _:
            return
        # CertStore API имеет несколько форм (project-зависимо):
        # — `on_rotation(path, callback)` (план);
        # — `register_listener(callback)` (текущая реализация);
        # выбираем по факту наличия.
        on_rotation = getattr(cert_store, "on_rotation", None)
        if callable(on_rotation):
            try:
                on_rotation(str(cert_path), self._on_cert_rotated)
                self._cert_subscribed = True
                return
            except (TypeError, AttributeError, RuntimeError) as rotation_exc:
                # D-AUDIT-1703: narrow exceptions + observability.
                # TypeError — wrong callback signature, AttributeError —
                # cert_store API change, RuntimeError — callback raised.
                import logging

                logging.getLogger(__name__).debug(
                    "http_httpx.cert_rotation_callback_failed",
                    extra={"error": str(rotation_exc)},
                )
        register_listener = getattr(cert_store, "register_listener", None)
        if callable(register_listener):
            try:
                register_listener(self._on_cert_rotated)
                self._cert_subscribed = True
            except (TypeError, AttributeError, RuntimeError) as listener_exc:
                # D-AUDIT-1704: см. D-AUDIT-1703 — тот же narrow для
                # register_listener path.
                import logging

                logging.getLogger(__name__).debug(
                    "http_httpx.cert_register_listener_failed",
                    extra={"error": str(listener_exc)},
                )
                return

    def _on_cert_rotated(self, *_args: Any, **_kwargs: Any) -> None:
        """Callback ротации: сбросить клиенты всех loop'ов (next ``_ensure_client`` пересоздаст)."""
        with self._states_guard:
            states = list(self._states.items())
        for loop, state in states:
            client, state.client = state.client, None
            if client is None or client.is_closed or loop.is_closed():
                continue

            def _close_rotated(client: httpx.AsyncClient = client) -> None:
                from src.backend.core.utils.task_registry import get_task_registry

                get_task_registry().create_task(
                    client.aclose(), name="httpx-rotate-close", deadline_seconds=30.0
                )

            try:
                # aclose в loop клиента (callback может прийти из любого потока)
                loop.call_soon_threadsafe(_close_rotated)
            except RuntimeError:
                pass  # loop закрылся — клиент уйдёт GC-сокетом

    def _breaker_for(self, host: str) -> Breaker:
        return breaker_registry.get_or_create(
            f"httpx:{host}",
            BreakerSpec(
                failure_threshold=self._http_settings.circuit_breaker_max_failures,
                recovery_timeout=self._http_settings.circuit_breaker_reset_timeout,
            ),
            host=host,
        )

    async def close(self) -> None:
        """Метод close (см. signature): закрыть клиентов всех живых loop'ов."""
        current = asyncio.get_running_loop()
        with self._states_guard:
            states = list(self._states.items())
        for loop, state in states:
            if loop is current:
                await self._close_state(state)
            elif not loop.is_closed():
                # гонка «loop закрылся между проверкой и вызовом» не должна
                # прерывать закрытие остальных состояний
                try:
                    loop.call_soon_threadsafe(self._schedule_state_close, state)
                except RuntimeError:
                    pass  # loop закрылся — клиент уйдёт GC-сокетом

    async def _close_state(self, state: _HttpxLoopState) -> None:
        """Закрыть клиент состояния (в loop состояния)."""
        async with state.lock:
            if state.client is not None and not state.client.is_closed:
                await state.client.aclose()
            state.client = None

    def _schedule_state_close(self, state: _HttpxLoopState) -> None:
        """Запланировать ``_close_state`` в текущем loop (threadsafely)."""
        from src.backend.core.utils.task_registry import get_task_registry

        try:
            get_task_registry().create_task(
                self._close_state(state), name="httpx-state-close"
            )
        except RuntimeError:
            pass  # loop/registry уже закрываются на shutdown — клиент уйдёт GC

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        data: Any = None,
        files: Mapping[str, Any] | None = None,
        content: bytes | None = None,
        rate_limit_key: str | None = None,
        resource: str = "http",
    ) -> httpx.Response:
        """Выполняет HTTP-запрос c resilience-обёртками."""
        host = httpx.URL(url).host or "_"
        bulkhead = await bulkhead_registry.get_or_create(
            f"http:{host}",
            max_concurrent=self._http_settings.limit_per_host,
            wait_timeout=self._http_settings.connect_timeout,
        )
        breaker = self._breaker_for(host)

        # Rate limiter (optional).
        if rate_limit_key:
            try:
                await self._rate_limiter.acquire(resource, rate_limit_key)
            except RateLimitExceeded:
                raise
            except KeyError:
                logger.debug("Unknown RL resource '%s' — skipping", resource)

        async def _do():
            client = await self._ensure_client()
            body: bytes | None = None
            req_headers = dict(headers or {})
            if json is not None and data is None and content is None:
                body = json_dumps(json)
                req_headers.setdefault("content-type", "application/json")
            elif content is not None:
                body = content

            request = client.build_request(
                method=method.upper(),
                url=url,
                headers=req_headers,
                params=params,
                content=body,
                data=data if body is None else None,
                files=files,
            )
            return await client.send(request)

        retry_policy = retry(
            stop=stop_after_attempt(self._http_settings.max_retries + 1),
            wait=wait_exponential(multiplier=self._http_settings.retry_backoff_factor)
            + wait_random(0, 0.5),
            retry=retry_if_exception_type(
                (httpx.TransportError, httpx.TimeoutException)
            ),
            before_sleep=before_sleep_log(logger, logging.DEBUG),  # type: ignore[arg-type]
            reraise=True,
        )

        async def _do_with_cb() -> httpx.Response:
            async with breaker.guard():
                return await retry_policy(_do)()

        try:
            async with bulkhead.guard():
                return await self._time_limiter.run(_do_with_cb())
        except RetryError, CircuitOpen, httpx.HTTPError:
            raise


_instance: HttpxClient | None = None


def get_httpx_client() -> HttpxClient:
    """Возвращает singleton :class:`HttpxClient` (lazy init)."""
    global _instance
    if _instance is None:
        _instance = HttpxClient()
    return _instance
