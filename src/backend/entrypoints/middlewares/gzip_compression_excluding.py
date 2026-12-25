"""GZip compression middleware с path exclusion.

D-AUDIT-17601 fix: FastAPI's default GZipMiddleware
(BaseHTTPMiddleware pattern) incompatible с проектом's pure
ASGI middleware chain. На /docs, /redoc, /metrics → 500
'Internal server error' (start message suppressed, body dropped
or not re-sent).

Fix: pure ASGI GZipMiddleware с path exclusion. Paths /docs,
/docs/*, /redoc, /redoc/*, /metrics пропускаются через
compression (downstream handlers pass through unchanged).
"""

from __future__ import annotations

import asyncio
import gzip
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Paths that are KNOWN to break with compression (root
# cause: GZipMiddleware BaseHTTPMiddleware incompatibility with
# data_masking, response_cache, etc.). For these, compression is
# skipped — downstream handlers pass through unchanged.
EXCLUDED_PATH_PREFIXES: tuple[str, ...] = ("/docs", "/redoc", "/metrics")

#: Начиная с этого размера тела (байт) сжатие выносится в пул потоков:
#: синхронный gzip крупного тела блокирует event loop.
_EXECUTOR_MIN_SIZE: Final[int] = 1024


class GZipCompressionExcludingMiddleware:
    """Pure ASGI GZip middleware с path exclusion.

    Отличия от FastAPI's default:
    1. Path exclusion (список prefix'ов) — compression skipped для
       проблемных endpoints.
    2. Pure ASGI pattern (не BaseHTTPMiddleware) — pass start
       through, modify body on the fly.
    3. No double-buffering (compatible с project's ASGI chain).

    Notes:
        Потоковые ответы (SSE, бесконечный producer) **не сжимаются**:
        сжатие требует полного тела, а значит убивает инкрементальную
        доставку — клиент не получил бы ни одного события до конца потока.
        Такие ответы пробрасываются чанк за чанком без ``Content-Encoding``.

    """

    def __init__(
        self,
        app: ASGIApp,
        minimum_size: int = 500,
        compresslevel: int = 9,
        excluded_prefixes: tuple[str, ...] = EXCLUDED_PATH_PREFIXES,
    ) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel
        self.excluded_prefixes = excluded_prefixes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # D-AUDIT-17601 fix: skip compression для known-broken paths.
        path: str = scope.get("path", "")
        if any(path == p or path.startswith(p + "/") for p in self.excluded_prefixes):
            # Pass through to downstream без compression.
            await self.app(scope, receive, send)
            return

        # Check Accept-Encoding: skip if client не поддерживает gzip.
        accept_encoding = ""
        for name, value in scope.get("headers", []):
            if name == b"accept-encoding":
                accept_encoding = value.decode("latin-1", errors="replace").lower()
                break
        if "gzip" not in accept_encoding:
            await self.app(scope, receive, send)
            return

        # Compress response.
        await self._compress(scope, receive, send)

    async def _compress(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Сжимает тело ответа, сохраняя потоковую (инкрементальную) доставку.

        Логика:

        1. ``http.response.start`` запоминается. Если в ответе уже есть
           ``Content-Encoding`` (тело закодировано ниже по цепочке) — ответ
           пробрасывается как есть: двойное сжатие запрещено.
        2. Первое сообщение тела с ``more_body=True`` означает **потоковый**
           ответ (SSE, бесконечный producer). Для такого ответа сжатие
           **отключается**: сжатие требует полного тела, поэтому клиент не
           получил бы ни одного события, пока поток не закончится (для
           бесконечного producer'а — никогда). ``start`` уходит как есть
           (без добавленных ``content-encoding``/``content-length``), чанки —
           по мере поступления.
        3. Обычный ответ копится целиком и сжимается, если размер ≥
           ``minimum_size``; иначе уходит несжатым.

        Решение «сжимать или нет» принимается **после возврата
        downstream-app** — только тогда известно всё тело. Раньше оно
        принималось по последнему message, и в ветке «body too small» клиенту
        уходил только последний message: накопленные промежуточные чанки
        терялись, и клиент получал (часто пустое) тело.

        Args:
            scope: ASGI scope.
            receive: ASGI receive callable.
            send: ASGI send callable.
        """
        original_start: Message | None = None
        body_chunks: list[bytes] = []
        # True → ответ уже уходит клиенту «как есть» (потоковый или уже
        # закодированный ниже по цепочке): тело больше не трогаем.
        passthrough = False

        async def send_with_compression(message: Message) -> None:
            nonlocal original_start, passthrough
            if message["type"] == "http.response.start":
                original_start = message
                # Ответ, уже закодированный ниже по цепочке (например,
                # brotli), не сжимается повторно: его start уходит немедленно.
                if _has_content_encoding(message):
                    await send(message)
                    passthrough = True
            elif message["type"] == "http.response.body":
                if passthrough:
                    await send(message)
                elif message.get("more_body", False):
                    # Потоковый ответ: сжатие отключается (см. docstring).
                    passthrough = True
                    await _flush_streaming(send, original_start, body_chunks, message)
                else:
                    body_chunks.append(message.get("body", b""))
            else:
                # Other message types — pass through.
                await send(message)

        await self.app(scope, receive, send_with_compression)

        # Downstream завершился — всё тело известно, можно решать.
        # Ответ уже отправлен (потоковый / уже закодированный) либо downstream
        # не отправил start — отправлять нечего.
        if passthrough or original_start is None:
            return

        body_data = b"".join(body_chunks)
        if len(body_data) < self.minimum_size:
            await _send_uncompressed(send, original_start, body_chunks)
            return

        compressed = await self._compress_body(body_data)
        await send(_gzip_start(original_start, compressed))
        await send(
            {"type": "http.response.body", "body": compressed, "more_body": False}
        )

    async def _compress_body(self, body: bytes) -> bytes:
        """Сжимает тело gzip; крупные тела — в пуле потоков, без блокировки event loop.

        Args:
            body: Полное тело ответа.

        Returns:
            Сжатые байты.

        """
        if len(body) < _EXECUTOR_MIN_SIZE:
            return gzip.compress(body, compresslevel=self.compresslevel)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, gzip.compress, body, self.compresslevel)


def _has_content_encoding(start: Message) -> bool:
    """Есть ли в ``http.response.start`` заголовок ``Content-Encoding``."""
    return any(
        name.lower() == b"content-encoding" for name, _ in start.get("headers", [])
    )


async def _flush_streaming(
    send: Send, start: Message | None, buffered: list[bytes], current: Message
) -> None:
    """Переключает ответ на передачу «как есть» на первом потоковом сообщении.

    ``start`` уходит без добавленных ``content-encoding``/``content-length``.
    Накопленные ранее чанки (если приложение нарушило порядок сообщений)
    уходят перед текущим — порядок байт сохраняется.

    Args:
        send: ASGI send callable.
        start: Сохранённое сообщение ``http.response.start`` (или ``None``).
        buffered: Накопленные к этому моменту чанки; очищается.
        current: Первое сообщение тела с ``more_body=True``.

    """
    if start is not None:
        await send(start)
    for chunk in buffered:
        await send({"type": "http.response.body", "body": chunk, "more_body": True})
    buffered.clear()
    await send(current)


async def _send_uncompressed(send: Send, start: Message, chunks: list[bytes]) -> None:
    """Отправляет ответ несжатым — всеми накопленными чанками по порядку.

    Отправка только последнего сообщения теряла промежуточные чанки: клиент
    получал (часто пустое) тело.

    Args:
        send: ASGI send callable.
        start: Сохранённое сообщение ``http.response.start``.
        chunks: Чанки тела; пустой список — тело не было прислано.

    """
    await send(start)
    if not chunks:
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return
    last_index = len(chunks) - 1
    for index, chunk in enumerate(chunks):
        await send(
            {
                "type": "http.response.body",
                "body": chunk,
                "more_body": index < last_index,
            }
        )


def _gzip_start(start: Message, compressed: bytes) -> Message:
    """``http.response.start`` сжатого ответа: ``Content-Encoding`` и новая длина.

    Args:
        start: Исходное сообщение ``http.response.start``.
        compressed: Сжатое тело (задаёт ``Content-Length``).

    Returns:
        Копия ``start`` с обновлёнными заголовками.

    """
    from starlette.datastructures import MutableHeaders

    headers = MutableHeaders(raw=start.get("headers", []))
    headers["Content-Encoding"] = "gzip"
    headers["Content-Length"] = str(len(compressed))
    headers.add_vary_header("Accept-Encoding")
    new_start = dict(start)
    # ASGI requires (bytes, bytes) header pairs, but
    # MutableHeaders.items() yields (str, str). Sending
    # the str form makes uvicorn raise
    # "TypeError: cannot use a bytes pattern on a
    # string-like object" and drop the connection
    # without any response.
    #
    # Found on the live service: GET /openapi.json with
    # `Accept-Encoding: gzip` — i.e. what every browser
    # sends — returned an empty response (HTTP 000,
    # 0 bytes) for a 494 KB body, while the same request
    # without gzip returned 200. Any response body over
    # minimum_size was affected.
    new_start["headers"] = [
        (name.encode("latin-1"), value.encode("latin-1"))
        for name, value in headers.items()
    ]
    return new_start
