"""Юнит-тесты ``testkit.chaos_fixtures`` без toxiproxy и Docker.

Проверяется контракт helpers и контроллера: сбой admin API при доступном proxy
— исключение теста, а не skip; отключение proxy — через ``disable``; сброс
снимает toxics и включает proxy; недоступный toxiproxy при заданном
``TOXIPROXY_URL`` — падение; docker-режим публикует порт proxy и освобождает
контейнер.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from testkit import chaos_fixtures as cf

pytestmark = pytest.mark.unit

PROXY_NAME = "kafka_proxy"


class _FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "http://toxiproxy"),
                response=httpx.Response(self.status_code),
            )


class _FakeClient:
    """Admin API toxiproxy в памяти: toxics и признак ``enabled`` одного proxy."""

    def __init__(self, *, fail_toxics: bool = False) -> None:
        self.toxics: list[dict[str, Any]] = []
        self.created: list[dict[str, Any]] = []
        self.enabled = True
        self.fail_toxics = fail_toxics
        self.closed = False

    def get(self, url: str) -> _FakeResponse:
        if url.endswith("/toxics"):
            return _FakeResponse(list(self.toxics))
        if url == f"/proxies/{PROXY_NAME}":
            return _FakeResponse({"name": PROXY_NAME, "enabled": self.enabled})
        return _FakeResponse(None, 404)

    def post(self, url: str, content: bytes = b"") -> _FakeResponse:
        if url == "/proxies":
            self.created.append(json.loads(content))
            return _FakeResponse(self.created[-1])
        if url == f"/proxies/{PROXY_NAME}":
            self.enabled = json.loads(content)["enabled"]
            return _FakeResponse({"enabled": self.enabled})
        if url == f"/proxies/{PROXY_NAME}/toxics":
            if self.fail_toxics:
                raise httpx.ConnectError("toxiproxy refused")
            self.toxics.append(json.loads(content))
            return _FakeResponse(self.toxics[-1])
        return _FakeResponse(None, 404)

    def delete(self, url: str) -> _FakeResponse:
        name = url.rsplit("/", 1)[-1]
        self.toxics = [toxic for toxic in self.toxics if toxic["name"] != name]
        return _FakeResponse(None, 204)

    def close(self) -> None:
        self.closed = True


def _target(client: _FakeClient, container: Any | None = None) -> cf.ChaosTarget:
    return cf.ChaosTarget(
        name="kafka",
        proxy_host="127.0.0.1",
        proxy_port=9092,
        upstream_host="127.0.0.1",
        upstream_port=9092,
        proxy=cf.ProxyController(
            client, PROXY_NAME, "0.0.0.0:9092", container=container
        ),
    )


def _degraded() -> cf.ChaosTarget:
    return cf.ChaosTarget(
        name="kafka",
        proxy_host="127.0.0.1",
        proxy_port=9092,
        upstream_host="127.0.0.1",
        upstream_port=9092,
        proxy=None,
    )


def test_apply_latency_registers_toxic_and_keeps_proxy_enabled() -> None:
    client = _FakeClient()

    cf.apply_latency(_target(client), latency_ms=500)

    assert [toxic["type"] for toxic in client.toxics] == ["latency"]
    assert client.toxics[0]["attributes"] == {"latency": 500}
    assert client.enabled is True


@pytest.mark.parametrize(
    ("helper", "kwargs"),
    [
        (cf.apply_latency, {"latency_ms": 500}),
        (cf.apply_random_drop, {"toxicity": 0.3}),
    ],
)
def test_api_error_fails_test_instead_of_skip(
    helper: Any, kwargs: dict[str, Any]
) -> None:
    """Сбой admin API при доступном proxy — ошибка теста, не skip."""
    target = _target(_FakeClient(fail_toxics=True))
    try:
        helper(target, **kwargs)
    except httpx.HTTPError:
        pass
    except pytest.skip.Exception:  # type: ignore[attr-defined]
        pytest.fail("сбой API toxiproxy превращён в skip")
    else:
        pytest.fail("сбой API toxiproxy не замечен")


def test_apply_disconnect_disables_proxy_without_toxics() -> None:
    """Отключение — через disable(): reset_peer рвёт соединение только при данных."""
    client = _FakeClient()

    cf.apply_disconnect(_target(client))

    assert client.enabled is False
    assert client.toxics == []


def test_helpers_skip_without_proxy() -> None:
    """Degraded-цель (toxiproxy недоступен локально) — skip для всех helpers."""
    for helper in (cf.apply_latency, cf.apply_disconnect, cf.apply_random_drop):
        with pytest.raises(pytest.skip.Exception):  # type: ignore[attr-defined]
            helper(_degraded())


def test_reset_proxy_is_noop_without_proxy() -> None:
    assert cf.reset_proxy(_degraded()) is None


def test_controller_reset_removes_toxics_and_enables() -> None:
    client = _FakeClient()
    controller = _target(client).proxy
    assert controller is not None
    cf.apply_latency(_target(client))
    cf.apply_disconnect(_target(client))

    controller.reset()

    assert client.toxics == []
    assert client.enabled is True


def test_controller_state_and_same_network() -> None:
    client = _FakeClient()
    local = _target(client).proxy
    docker = _target(client, container=object()).proxy
    assert local is not None and docker is not None

    assert local.state()["enabled"] is True
    assert local.same_network is True
    assert docker.same_network is False


def test_controller_close_stops_container_and_client() -> None:
    stopped: list[str] = []
    client = _FakeClient()
    container = type("Container", (), {"stop": lambda self: stopped.append("stop")})()
    controller = _target(client, container=container).proxy
    assert controller is not None

    controller.close()

    assert stopped == ["stop"]
    assert client.closed is True


def test_standalone_unreachable_toxiproxy_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TOXIPROXY_URL задан, но сервис недоступен — падение, а не degraded/skip."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
    monkeypatch.setenv("TOXIPROXY_URL", f"http://127.0.0.1:{closed_port}")

    with pytest.raises(pytest.fail.Exception, match="недоступен"):  # type: ignore[attr-defined]
        cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)


def test_docker_mode_publishes_fixed_proxy_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Порт proxy внутри контейнера фиксирован и публикуется: listen :0 снаружи недоступен."""
    pytest.importorskip("testcontainers.core.container")
    exposed: list[tuple[int, ...]] = []

    class _Container:
        def with_exposed_ports(self, *ports: int) -> "_Container":
            exposed.append(ports)
            return self

        def with_command(self, command: str) -> "_Container":
            return self

        def start(self) -> None: ...

        def stop(self) -> None: ...

        def get_container_host_ip(self) -> str:
            return "127.0.0.1"

        def get_exposed_port(self, port: int) -> int:
            return 41000 + port

    client = _FakeClient()
    monkeypatch.delenv("TOXIPROXY_URL", raising=False)
    monkeypatch.setattr(
        "testcontainers.core.container.DockerContainer", lambda image: _Container()
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)

    target = cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert exposed == [(8474, cf._DOCKER_PROXY_PORT)]
    assert client.created[0]["listen"] == f"0.0.0.0:{cf._DOCKER_PROXY_PORT}"
    assert target.proxy_port == 41000 + cf._DOCKER_PROXY_PORT
    assert target.proxy is not None
    assert target.proxy.listen == f"0.0.0.0:{cf._DOCKER_PROXY_PORT}"


def test_chain_target_resets_and_releases(monkeypatch: pytest.MonkeyPatch) -> None:
    """Цель цепочки выдаётся с чистым proxy и освобождается после использования."""
    client = _FakeClient()
    stopped: list[str] = []
    container = type("Container", (), {"stop": lambda self: stopped.append("stop")})()
    target = _target(client, container=container)
    monkeypatch.setattr(cf, "_make_toxiproxy_target", lambda *args: target)

    gen: Iterator[cf.ChaosTarget] = cf._chain_target("kafka", 9092)
    assert next(gen) is target
    cf.apply_disconnect(target)
    gen.close()

    assert client.enabled is True
    assert client.toxics == []
    assert stopped == ["stop"]
    assert client.closed is True
