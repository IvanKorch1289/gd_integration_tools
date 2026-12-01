"""Vault: синхронные вызовы hvac уходят с потока event loop в ``asyncio.to_thread``.

hvac — синхронная библиотека (``requests``): ``read_secret_version``,
``read_secret_metadata`` и ``is_authenticated`` — сетевые вызовы. До правки
они выполнялись прямо в сопрограмме и блокировали event loop на время
HTTP-запроса к Vault: латентность или недоступность Vault = фриз всего
приложения. Паттерн — ``infrastructure/security/vault_secrets.py``
(``get_secret``): ``asyncio.Lock`` + ``asyncio.to_thread``.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any
from unittest.mock import patch

import pytest

from src.backend.infrastructure.application import vault_refresher as refresher_mod
from src.backend.infrastructure.application.vault_refresher import VaultSecretRefresher
from src.backend.infrastructure.secrets.vault_backend import VaultBackend, VaultConfig
from src.backend.infrastructure.secrets.vault_client import (
    VaultClient,
    VaultClientConfig,
)

_VAULT_CONF = "src.backend.core.config.vault"


class _SpyKVv2:
    """Fake ``hvac`` KV v2 API: каждый синхронный вызов пишет thread id в ``calls``."""

    def __init__(self, calls: list[int], delay: float = 0.0) -> None:
        self._calls = calls
        self._delay = delay
        self.active = 0
        self.max_active = 0
        self.fail_for: str | None = None

    def read_secret_version(
        self, *, path: str, mount_point: str = "secret", version: int | None = None
    ) -> dict[str, Any]:
        if path == self.fail_for:
            raise KeyError(path)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            self._calls.append(threading.get_ident())
            time.sleep(self._delay)
            return {
                "data": {
                    "data": {"value": f"v={path}"},
                    "metadata": {"version": version or 3},
                }
            }
        finally:
            self.active -= 1

    def read_secret_metadata(
        self, *, path: str, mount_point: str = "secret"
    ) -> dict[str, Any]:
        self._calls.append(threading.get_ident())
        time.sleep(self._delay)
        return {"data": {"current_version": 3}}


class _SpyClient:
    """Fake ``hvac.Client`` с учётом thread id синхронных вызовов."""

    def __init__(self, *, delay: float = 0.0) -> None:
        self.calls: list[int] = []
        self.kv = _SpyKVv2(self.calls, delay=delay)
        self.secrets = type("Secrets", (), {})()
        self.secrets.kv = type("KV", (), {})()
        self.secrets.kv.v2 = self.kv
        self.authenticated = True

    def is_authenticated(self) -> bool:
        self.calls.append(threading.get_ident())
        return self.authenticated


def _off_loop(calls: list[int]) -> bool:
    """Все вызовы выполнены не в потоке event loop."""
    return bool(calls) and all(t != threading.get_ident() for t in calls)


# -- VaultBackend ------------------------------------------------------------


@pytest.mark.asyncio
async def test_backend_reads_off_loop_thread() -> None:
    """get_versioned / get_metadata выполняют hvac-вызовы вне потока event loop."""
    client = _SpyClient()
    backend = VaultBackend(config=VaultConfig(url="http://x"), client=client)

    snap = await backend.get_versioned("db/pg", 7)
    meta = await backend.get_metadata("db/pg")

    assert (snap.value, snap.version, meta) == ("v=db/pg", 7, {"current_version": 3})
    assert len(client.calls) == 2
    assert _off_loop(client.calls)


@pytest.mark.asyncio
async def test_backend_serializes_concurrent_reads() -> None:
    """``requests.Session`` hvac не потокобезопасен: чтения идут строго по одному."""
    client = _SpyClient(delay=0.05)
    backend = VaultBackend(config=VaultConfig(url="http://x"), client=client)

    await asyncio.gather(*(backend.get_versioned(f"p/{i}", 0) for i in range(4)))

    assert client.kv.max_active == 1


@pytest.mark.asyncio
async def test_backend_read_does_not_block_event_loop() -> None:
    """Пока идёт чтение из Vault, event loop продолжает обслуживать другие задачи."""
    client = _SpyClient(delay=0.3)
    backend = VaultBackend(config=VaultConfig(url="http://x"), client=client)

    read = asyncio.ensure_future(backend.get_versioned("db/pg", 0))
    await asyncio.sleep(0.05)

    assert not read.done(), "event loop был заблокирован синхронным вызовом hvac"
    await read


@pytest.mark.asyncio
async def test_backend_error_propagates_from_thread() -> None:
    """Ошибка hvac долетает неизменной (CallSiteError не заворачивается)."""
    client = _SpyClient()
    client.kv.fail_for = "db/missing"
    backend = VaultBackend(config=VaultConfig(url="http://x"), client=client)

    with pytest.raises(KeyError, match="db/missing"):
        await backend.get_versioned("db/missing", 0)


# -- VaultClient -------------------------------------------------------------


@pytest.mark.asyncio
async def test_vault_client_tick_reads_off_loop_thread() -> None:
    """``VaultClient.tick`` читает версию секрета вне потока event loop."""
    client = _SpyClient()
    rotator = VaultClient(
        config=VaultClientConfig(), vault_config=VaultConfig(url="http://x", token="t")
    )
    rotator.register("db/pg", lambda data: None)

    with patch.object(rotator, "_get_client", return_value=client):
        await rotator.tick()

    assert rotator.get_active_secret("db/pg") == {"value": "v=db/pg"}
    assert _off_loop(client.calls)


# -- VaultSecretRefresher ----------------------------------------------------


@pytest.mark.asyncio
async def test_refresher_checks_vault_off_loop_thread() -> None:
    """Обе проверки рефрешера (глобальная и per-path) уходят в поток."""
    client = _SpyClient()
    refresher = VaultSecretRefresher(refresh_interval_seconds=300)
    refresher.watch("db/pg")

    with (
        patch(f"{refresher_mod.__name__}.getenv", return_value="tok"),
        patch(f"{_VAULT_CONF}.vault_endpoint", return_value="http://x"),
        patch(f"{_VAULT_CONF}.vault_secret_path", return_value="kv/app"),
        patch("hvac.Client", return_value=client) as client_cls,
    ):
        await refresher._check_and_refresh()
        await refresher._check_tracked_paths()

    assert client_cls.call_args.kwargs["token"] == "tok"
    assert refresher._last_version == "3"
    assert refresher._tracked_paths == {"db/pg": "3"}
    # is_authenticated + read_secret_version в каждом из двух методов
    assert len(client.calls) == 4
    assert _off_loop(client.calls)


@pytest.mark.asyncio
async def test_refresher_returns_early_when_token_invalid() -> None:
    """Недействительный токен: выход после is_authenticated, без чтения секретов."""
    client = _SpyClient()
    client.authenticated = False
    refresher = VaultSecretRefresher(refresh_interval_seconds=300)

    with (
        patch(f"{refresher_mod.__name__}.getenv", return_value="tok"),
        patch(f"{_VAULT_CONF}.vault_endpoint", return_value="http://x"),
        patch(f"{_VAULT_CONF}.vault_secret_path", return_value="kv/app"),
        patch("hvac.Client", return_value=client),
    ):
        await refresher._check_and_refresh()

    assert len(client.calls) == 1
    assert refresher._last_version is None
