"""Юнит-тесты ``testkit.chaos_fixtures`` без toxiproxy и Docker.

Проверяется контракт helpers и контроллера: сбой admin API при доступном proxy
— исключение теста, а не skip; отключение proxy — через ``disable``; сброс
снимает toxics и включает proxy; недоступный toxiproxy при заданном
``TOXIPROXY_URL`` — падение; docker-режим публикует порт proxy; неудачная
попытка не оставляет после себя контейнер и клиент.
"""

from __future__ import annotations

import json
import socket
import sys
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
    """Admin API toxiproxy в памяти: toxics и признак ``enabled`` одного proxy.

    Флаги ``fail_*`` имитируют отказ API на соответствующем запросе.
    """

    def __init__(
        self,
        *,
        fail_toxics: bool = False,
        fail_state: bool = False,
        fail_create: bool = False,
    ) -> None:
        self.toxics: list[dict[str, Any]] = []
        self.created: list[dict[str, Any]] = []
        self.enabled = True
        self.fail_toxics = fail_toxics
        self.fail_state = fail_state
        self.fail_create = fail_create
        self.closed = False

    def get(self, url: str) -> _FakeResponse:
        if self.fail_state:
            raise httpx.ConnectError("toxiproxy refused")
        if url.endswith("/toxics"):
            return _FakeResponse(list(self.toxics))
        if url == f"/proxies/{PROXY_NAME}":
            return _FakeResponse(
                {"name": PROXY_NAME, "enabled": self.enabled, "listen": "0.0.0.0:41645"}
            )
        return _FakeResponse(None, 404)

    def post(self, url: str, content: bytes = b"") -> _FakeResponse:
        if self.fail_create:
            raise httpx.ConnectError("toxiproxy refused")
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
    try:
        helper(_target(_FakeClient(fail_toxics=True)), **kwargs)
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


def test_controller_reset_removes_toxics_and_enables() -> None:
    client = _FakeClient()
    cf.apply_latency(_target(client))
    cf.apply_disconnect(_target(client))

    _target(client).proxy.reset()

    assert client.toxics == []
    assert client.enabled is True


def test_controller_state_and_same_network() -> None:
    client = _FakeClient()

    assert _target(client).proxy.state()["enabled"] is True
    assert _target(client).proxy.same_network is True
    assert _target(client, container=object()).proxy.same_network is False


def test_controller_close_stops_container_and_client() -> None:
    stopped: list[str] = []
    client = _FakeClient()
    container = type("Container", (), {"stop": lambda self: stopped.append("stop")})()

    _target(client, container=container).proxy.close()

    assert stopped == ["stop"]
    assert client.closed is True


def test_standalone_unreachable_toxiproxy_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TOXIPROXY_URL задан, но сервис недоступен — падение; клиент закрыт."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
    monkeypatch.setenv("TOXIPROXY_URL", f"http://127.0.0.1:{closed_port}")
    real_client = httpx.Client
    created: list[httpx.Client] = []

    def tracking_client(**kwargs: Any) -> httpx.Client:
        created.append(real_client(**kwargs))
        return created[-1]

    monkeypatch.setattr(httpx, "Client", tracking_client)

    with pytest.raises(pytest.fail.Exception, match="недоступен"):  # type: ignore[attr-defined]
        cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert len(created) == 1
    assert created[0].is_closed


def test_standalone_reuses_proxy_left_from_previous_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Proxy с тем же именем уже есть в toxiproxy — переиспользуется, не создаётся."""
    monkeypatch.setenv("TOXIPROXY_URL", "http://toxiproxy:8474")
    client = _FakeClient()
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)

    target = cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert client.created == []
    assert target.proxy_host == "toxiproxy"
    assert target.proxy_port == 41645
    assert target.proxy.name == PROXY_NAME


class _StubContainer:
    """Контейнер testcontainers без Docker: фиксирует вызовы, отказывает по флагу."""

    def __init__(self, *, fail_start: bool = False, fail_stop: bool = False) -> None:
        self.exposed: list[tuple[int, ...]] = []
        self.stopped = 0
        self.fail_start = fail_start
        self.fail_stop = fail_stop

    def with_exposed_ports(self, *ports: int) -> "_StubContainer":
        self.exposed.append(ports)
        return self

    def with_command(self, command: str) -> "_StubContainer":
        return self

    def start(self) -> None:
        if self.fail_start:
            raise RuntimeError("port is already allocated")

    def stop(self) -> None:
        self.stopped += 1
        if self.fail_stop:
            raise RuntimeError("docker daemon is gone")

    def get_container_host_ip(self) -> str:
        return "127.0.0.1"

    def get_exposed_port(self, port: int) -> int:
        return 41000 + port


def _use_stub_container(
    monkeypatch: pytest.MonkeyPatch,
    client: _FakeClient,
    stub: _StubContainer | None = None,
) -> None:
    """Docker подменён заглушкой; ``stub=None`` — демон недоступен."""
    pytest.importorskip("testcontainers.core.container")
    monkeypatch.delenv("TOXIPROXY_URL", raising=False)

    def docker_container(image: str) -> Any:
        if stub is None:
            raise ConnectionRefusedError("[Errno 111] Connection refused")
        return stub

    monkeypatch.setattr(
        "testcontainers.core.container.DockerContainer", docker_container
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)


def test_docker_mode_publishes_fixed_proxy_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Порт proxy внутри контейнера фиксирован и публикуется: listen :0 снаружи недоступен."""
    stub, client = _StubContainer(), _FakeClient()
    _use_stub_container(monkeypatch, client, stub)

    target = cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert stub.exposed == [(8474, cf._DOCKER_PROXY_PORT)]
    assert client.created[0]["listen"] == f"0.0.0.0:{cf._DOCKER_PROXY_PORT}"
    assert target.proxy_port == 41000 + cf._DOCKER_PROXY_PORT
    assert target.proxy.listen == f"0.0.0.0:{cf._DOCKER_PROXY_PORT}"
    assert target.proxy.same_network is False


@pytest.mark.parametrize(
    ("stage", "reason", "container_stopped", "client_closed"),
    [
        ("no_daemon", "Connection refused", False, False),
        ("start", "port is already allocated", True, False),
        ("create_proxy", "toxiproxy refused", True, True),
    ],
)
def test_docker_mode_failure_skips_with_reason_and_releases(
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    reason: str,
    container_stopped: bool,
    client_closed: bool,
) -> None:
    """toxiproxy не запущен — skip с исходной причиной; созданное к этому моменту
    (контейнер, клиент) освобождено."""
    stub = None if stage == "no_daemon" else _StubContainer(fail_start=stage == "start")
    client = _FakeClient(fail_create=stage == "create_proxy")
    _use_stub_container(monkeypatch, client, stub)

    with pytest.raises(pytest.skip.Exception, match=reason):  # type: ignore[attr-defined]
        cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert (stub.stopped if stub is not None else 0) == int(container_stopped)
    assert client.closed is client_closed


def test_docker_mode_stop_failure_keeps_original_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ошибка остановки контейнера не подменяет причину skip."""
    stub = _StubContainer(fail_start=True, fail_stop=True)
    _use_stub_container(monkeypatch, _FakeClient(), stub)

    with pytest.raises(pytest.skip.Exception, match="port is already allocated"):  # type: ignore[attr-defined]
        cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)

    assert stub.stopped == 1


def test_docker_mode_without_testcontainers_skips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """testcontainers не установлен — skip с причиной, а не ошибка импорта."""
    monkeypatch.delenv("TOXIPROXY_URL", raising=False)
    # None в sys.modules делает импорт модуля ошибкой ImportError.
    for module in (
        "testcontainers",
        "testcontainers.core",
        "testcontainers.core.container",
    ):
        monkeypatch.setitem(sys.modules, module, None)

    with pytest.raises(pytest.skip.Exception, match="testcontainers не установлен"):  # type: ignore[attr-defined]
        cf._make_toxiproxy_target("kafka", "127.0.0.1", 9092)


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


def test_chain_target_releases_when_reset_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """toxiproxy умер к teardown — контейнер и клиент всё равно освобождаются."""
    stopped: list[str] = []
    container = type("Container", (), {"stop": lambda self: stopped.append("stop")})()
    client = _FakeClient(fail_state=True)
    target = _target(client, container=container)
    monkeypatch.setattr(cf, "_make_toxiproxy_target", lambda *args: target)

    gen: Iterator[cf.ChaosTarget] = cf._chain_target("kafka", 9092)
    with pytest.raises(httpx.ConnectError):
        next(gen)

    assert stopped == ["stop"]
    assert client.closed is True
