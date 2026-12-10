"""Loop-изоляция HttpxClient (singleton DI, несколько event loop'ов).

Сценарий skb_mock_e2e и других integration-тестов: два приложения
(uvicorn-in-thread) в одном процессе делят DI-синглтон ``HttpxClient``.
httpcore (anyio-backend) биндит ``read_event`` TCP-соединения к loop,
в котором оно установлено: второй loop, получив из keep-alive пула
соединение первого, падал с ``... is bound to a different event loop``
(KNOWN_ISSUES 2026-12-09, mid-run SIGSEGV). Контракт: каждому loop —
собственное состояние (клиент + lock).
"""

from __future__ import annotations

import asyncio
import threading

from src.backend.infrastructure.clients.transport.http_httpx import HttpxClient


class _ThreadedHttpServer:
    """Мини HTTP-сервер в собственном потоке/loop (аналог uvicorn-in-thread)."""

    def __init__(self) -> None:
        self._ready = threading.Event()
        self._stop = threading.Event()
        self.port: int = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(timeout=5), "сервер не поднялся"

    def _run(self) -> None:
        async def handle(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            await reader.readline()  # request line
            while True:
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    break
            # задержка форсирует read_event.wait() на клиенте — именно
            # там asyncio.Event биндится к loop, создавшему соединение
            await asyncio.sleep(0.05)
            body = b'{"ok": true}'
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: "
                + str(len(body)).encode()
                + b"\r\nConnection: keep-alive\r\n\r\n"
                + body
            )
            await writer.drain()

        async def main() -> None:
            server = await asyncio.start_server(handle, "127.0.0.1", 0)
            assert server.sockets is not None
            self.port = server.sockets[0].getsockname()[1]
            self._ready.set()
            async with server:
                await asyncio.to_thread(self._stop.wait)

        asyncio.run(main())

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def test_each_loop_gets_own_client_state() -> None:
    """Два последовательных loop'а: у каждого своё состояние и клиент."""
    server = _ThreadedHttpServer()
    url = f"http://127.0.0.1:{server.port}/"
    shared = HttpxClient()

    async def fetch() -> tuple[int, int, dict[str, object]]:
        state = shared._state()
        client = await shared._ensure_client()
        response = await client.get(url)
        return id(state), id(client), {"status": response.status_code}

    try:
        first_state, first_client, first = asyncio.run(fetch())
        assert first["status"] == 200
        second_state, second_client, second = asyncio.run(fetch())
        assert second["status"] == 200
        # контракт изоляции: loop'ы не делят ни lock, ни клиент
        assert first_state != second_state
        assert first_client != second_client
    finally:
        server.stop()
