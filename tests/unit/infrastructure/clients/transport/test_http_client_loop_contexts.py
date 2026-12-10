"""Пер-loop контексты HttpClient: изоляция loop'ов и гонка purger'а.

Сценарии:
- два живых event loop'а (uvicorn-in-thread) делят DI-синглтон — каждый
  loop должен получить собственные клиент/lock/purger, иначе запрос
  уходит с чужим keep-alive соединением (``bound to a different event
  loop``, KNOWN_ISSUES 2026-12-09);
- purger проверяет idle-условия до ``session_lock`` — между проверкой и
  acquire может прийти запрос и создать сессию; закрытие без перепроверки
  под lock рвало запрос (``client has been closed``).
"""

from __future__ import annotations

import asyncio
import threading
from contextlib import suppress
from time import monotonic

import pytest

from src.backend.infrastructure.clients.transport.http import HttpClient


class _MiniHttpServer:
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
            await reader.readline()
            while True:
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    break
            # задержка форсирует read_event.wait() на клиенте: именно там
            # anyio-Event биндится к loop соединения (кросс-loop ловится)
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


def _isolated_client(**settings_overrides: object) -> HttpClient:
    """Клиент с изолированной копией настроек (глобальный settings не мутируем)."""
    hc = HttpClient()
    updates: dict[str, object] = {"max_retries": 0}
    updates.update(settings_overrides)
    hc.settings = hc.settings.model_copy(update=updates)
    return hc


def test_interleaved_loops_share_singleton() -> None:
    """Два живых loop'а в потоках: конкурентный запрос посреди запроса первого.

    Точка синхронизации — ``_log_request`` (await-точка между ensure и
    send): пока loop A стоит в ней, loop B выполняет полный запрос через
    тот же DI-синглтон. Общий клиент/lock между loop'ами здесь рвёт
    запрос A («bound to a different event loop» / «Session not
    initialized») — per-loop контексты это исключают.
    """
    server = _MiniHttpServer()
    url = f"http://127.0.0.1:{server.port}/"
    hc = _isolated_client()
    first_logged = threading.Event()
    second_done = threading.Event()
    real_log = hc._log_request

    async def slow_log(**kwargs: object) -> None:
        first_logged.set()
        # ждём, пока loop B выполнит СВОЙ полный запрос (rebind-точка)
        await asyncio.to_thread(second_done.wait, 5)
        await real_log(**kwargs)  # type: ignore[arg-type]

    hc._log_request = slow_log  # type: ignore[method-assign]
    errors: list[str] = []

    def first_worker() -> None:
        async def run() -> None:
            response = await hc.make_request("GET", url)
            assert response["status_code"] == 200, response

        try:
            asyncio.run(run())
        except BaseException as exc:  # noqa: BLE001 — фиксируем любую ошибку потока
            errors.append(f"loopA {type(exc).__name__}: {exc}")

    def second_worker() -> None:
        async def run() -> None:
            assert first_logged.wait(timeout=5), "loop A не дошёл до log_request"
            response = await hc.make_request("GET", url)
            assert response["status_code"] == 200, response

        try:
            asyncio.run(run())
        except BaseException as exc:  # noqa: BLE001
            errors.append(f"loopB {type(exc).__name__}: {exc}")
        finally:
            second_done.set()

    try:
        t1 = threading.Thread(target=first_worker, name="http-loop-a")
        t2 = threading.Thread(target=second_worker, name="http-loop-b")
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)
        assert not errors, errors
    finally:
        server.stop()


def test_each_loop_gets_own_context() -> None:
    """Последовательные loop'ы: каждому — свой контекст и клиент."""
    hc = _isolated_client()

    async def ids() -> tuple[int, int]:
        ctx = hc._context()
        client = await hc._ensure_session()
        return id(ctx), id(client)

    first_ctx, first_client = asyncio.run(ids())
    second_ctx, second_client = asyncio.run(ids())
    assert first_ctx != second_ctx
    assert first_client != second_client


@pytest.mark.asyncio
async def test_purger_rechecks_under_lock() -> None:
    """Запрос пришёл, пока purger ждал session_lock — сессию закрывать нельзя."""
    hc = _isolated_client(
        enable_connection_purging=True, purging_interval=0.01, keepalive_timeout=0.01
    )

    ctx = hc._context()
    hc._create_new_session(ctx)
    client = ctx.client
    assert client is not None and not client.is_closed
    hc.last_activity = 0.0  # «давно idle» — внешние проверки purger'а пройдут
    hc.active_requests = 0

    async with ctx.session_lock:
        # purger проснётся, пройдёт внешние проверки и зависнет на acquire
        purger = asyncio.create_task(hc._connection_purger(ctx))
        await asyncio.sleep(0.05)
        # «запрос пришёл», пока purger ждал lock:
        hc.active_requests = 1
        hc.last_activity = monotonic()

    await asyncio.sleep(0.05)  # purger взял lock и перепроверил
    assert client is not None and not client.is_closed, (
        "purger закрыл сессию активного запроса"
    )

    hc.active_requests = 0
    purger.cancel()
    with suppress(asyncio.CancelledError):
        await purger
    await hc.close()
