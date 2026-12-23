"""Chaos-fixtures для resilience-тестов.

Назначение:
    Набор pytest-фикстур, обёртывающих ``toxiproxy`` поверх стандартных
    backend-контейнеров (PostgreSQL/Redis/Kafka/RabbitMQ/Temporal/ClickHouse/
    Vault/S3/Graylog/Elasticsearch/NATS). Каждая фикстура создаёт
    ``ToxiproxyContainer`` рядом с реальным backend'ом и возвращает прокси,
    через который можно эмулировать latency / disconnect / data-corruption.

Использование::

    @pytest.mark.chaos
    @pytest.mark.requires_toxiproxy
    def test_postgres_latency(toxiproxy_pg: ChaosTarget) -> None:
        apply_latency(toxiproxy_pg, latency_ms=500)

Режимы:

* ``TOXIPROXY_URL`` задан (CI): недоступный toxiproxy или отказ API — падение
  теста, а не skip. Иначе набор зелёный, ничего не проверив. Порты proxy должны
  быть доступны с хоста тестов: toxiproxy запускается в сети хоста.
* Без переменной — контейнер toxiproxy через testcontainers (upstream при этом —
  loopback самого контейнера). Нет testcontainers, нет Docker или контейнер не
  запустился — тест пропускается, и причина видна в отчёте pytest (``-ra``).

``apply_*`` меняют состояние общего proxy цели. Состояние между тестами
сбрасывает :func:`reset_proxy`: без неё toxic одного теста действует на
следующие.

Фикстуры регистрирует плагин ``testkit.pytest_plugin`` (модуль перечислен в
его ``pytest_plugins``), conftest каталога тестов их не импортирует.

Все фикстуры — модульного scope, чтобы амортизировать стоимость поднятия
контейнеров между сценариями одного chain.
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

import pytest

__all__ = (
    "ChaosTarget",
    "apply_disconnect",
    "apply_latency",
    "apply_random_drop",
    "reset_proxy",
    "toxiproxy_clickhouse",
    "toxiproxy_es",
    "toxiproxy_graylog",
    "toxiproxy_kafka",
    "toxiproxy_nats",
    "toxiproxy_pg",
    "toxiproxy_rabbitmq",
    "toxiproxy_redis",
    "toxiproxy_s3",
    "toxiproxy_temporal",
    "toxiproxy_vault",
)

# Порт proxy внутри контейнера toxiproxy (docker-режим). Один на все цели:
# у каждой цепочки свой контейнер, на хост порт публикуется заново.
_DOCKER_PROXY_PORT: Final = 8666


# ---------------------------------------------------------------------------
# Public dataclasses
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class ChaosTarget:
    """Описание прокси-цели, возвращается фикстурами.

    Attributes:
        name: Логическое имя backend'а (например ``"pg"``).
        proxy_host: Хост прокси для подключения клиента.
        proxy_port: Порт прокси.
        upstream_host: Реальный backend host (для cleanup).
        upstream_port: Реальный backend port.
        proxy: Контроллер admin API toxiproxy (:class:`ProxyController`).
    """

    name: str
    proxy_host: str
    proxy_port: int
    upstream_host: str
    upstream_port: int
    proxy: Any


class ProxyController:
    """Admin API toxiproxy для одного proxy: toxics, включение, состояние.

    Работает через httpx без ``toxiproxy-python`` SDK, как и
    ``testkit/fixtures/toxiproxy.py``. В docker-режиме владеет контейнером
    и останавливает его в :meth:`close`.
    """

    def __init__(
        self, client: Any, name: str, listen: str, container: Any | None = None
    ) -> None:
        self._client = client
        self.name = name
        self.listen = listen
        self._container = container

    def add_toxic(
        self,
        name: str,
        type: str,
        stream: str,
        toxicity: float,
        attributes: dict[str, Any],
    ) -> None:
        """Добавить toxic к proxy через toxiproxy admin API.

        Args:
            name: Имя toxic'а.
            type: Тип toxic (``latency`` / ``bandwidth`` / ``slicer`` и т.п.).
            stream: Поток (``upstream`` / ``downstream``).
            toxicity: Вероятность применения (0..1).
            attributes: Параметры toxic'а (задержка, размер slice и т.п.).
        """
        payload = {
            "name": name,
            "type": type,
            "stream": stream,
            "toxicity": toxicity,
            "attributes": attributes,
        }
        resp = self._client.post(
            f"/proxies/{self.name}/toxics", content=json.dumps(payload).encode()
        )
        resp.raise_for_status()

    def disable(self) -> None:
        """Отключить proxy: новые соединения не устанавливаются."""
        self._set_enabled(False)

    def state(self) -> dict[str, Any]:
        """Состояние proxy по данным toxiproxy API (``enabled`` и др.)."""
        resp = self._client.get(f"/proxies/{self.name}")
        resp.raise_for_status()
        return dict(resp.json())

    @property
    def same_network(self) -> bool:
        """toxiproxy в одной сети с тестами, без публикации портов Docker.

        Через опубликованный порт отказ соединения не виден: рукопожатие
        принимает прокси Docker, а не toxiproxy.
        """
        return self._container is None

    def toxics(self) -> list[dict[str, Any]]:
        """Toxics proxy по данным toxiproxy API."""
        resp = self._client.get(f"/proxies/{self.name}/toxics")
        resp.raise_for_status()
        return list(resp.json())

    def reset(self) -> None:
        """Снять все toxics и включить proxy — исходное состояние цели."""
        for toxic in self.toxics():
            resp = self._client.delete(f"/proxies/{self.name}/toxics/{toxic['name']}")
            resp.raise_for_status()
        self._set_enabled(True)

    def _set_enabled(self, enabled: bool) -> None:
        resp = self._client.post(
            f"/proxies/{self.name}", content=json.dumps({"enabled": enabled}).encode()
        )
        resp.raise_for_status()

    def close(self) -> None:
        """Освободить ресурсы цели: остановить контейнер (если свой), закрыть клиент.

        Контейнер toxiproxy без остановки остаётся в Docker после прогона, а
        следующий запуск с тем же именем падает и переводит тесты в skip.
        """
        try:
            if self._container is not None:
                self._container.stop()
        finally:
            self._client.close()


# ---------------------------------------------------------------------------
# Helpers: применяют toxic к target. Ошибка API — исключение теста, не skip.
# ---------------------------------------------------------------------------


def apply_latency(target: ChaosTarget, latency_ms: int = 500) -> None:
    """Включает latency-toxic в downstream направлении.

    Args:
        target: Объект, возвращённый одной из toxiproxy-фикстур.
        latency_ms: Задержка в миллисекундах.

    Raises:
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    target.proxy.add_toxic(
        name=f"{target.name}-latency",
        type="latency",
        stream="downstream",
        toxicity=1.0,
        attributes={"latency": latency_ms},
    )


def apply_disconnect(target: ChaosTarget) -> None:
    """Отключает proxy цели: новые соединения не устанавливаются.

    ``reset_peer`` для этого не годится: он рвёт соединение только при
    передаче данных, а без работающего upstream данных нет.

    Args:
        target: Объект, возвращённый toxiproxy-фикстурой.

    Raises:
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    target.proxy.disable()


def reset_proxy(target: ChaosTarget) -> None:
    """Вернуть proxy цели в исходное состояние (снять toxics, включить)."""
    target.proxy.reset()


def apply_random_drop(target: ChaosTarget, toxicity: float = 0.3) -> None:
    """Добавляет slicer-toxic в downstream: режет поток данных на части.

    TCP собирает поток заново, поэтому на уровне сокетов эффект — сегментация,
    не искажение: соединение устанавливается и не рвётся. ``toxicity`` — доля
    соединений, к которым применяется toxic.

    Args:
        target: Объект, возвращённый toxiproxy-фикстурой.
        toxicity: Вероятность toxic (0..1).

    Raises:
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    target.proxy.add_toxic(
        name=f"{target.name}-slicer",
        type="slicer",
        stream="downstream",
        toxicity=toxicity,
        attributes={"average_size": 64, "size_variation": 32, "delay": 0},
    )


# ---------------------------------------------------------------------------
# Internal helper: цель с proxy через готовый toxiproxy или контейнер.
# ---------------------------------------------------------------------------


def _make_toxiproxy_target(
    name: str, upstream_host: str, upstream_port: int
) -> ChaosTarget:
    """Создаёт proxy → upstream и возвращает цель с контроллером.

    Режим задаёт переменная окружения ``TOXIPROXY_URL``: задан — готовый
    toxiproxy (CI), не задан — контейнер через ``testcontainers``.

    Raises:
        pytest.fail.Exception: toxiproxy по ``TOXIPROXY_URL`` недоступен. Цель
            без proxy превратила бы все проверки цепочки в skip, и набор
            остался бы зелёным.
        pytest.skip.Exception: локальный контейнер toxiproxy не запущен.
    """
    toxiproxy_url = os.environ.get("TOXIPROXY_URL")
    if toxiproxy_url:
        return _standalone_target(name, upstream_host, upstream_port, toxiproxy_url)
    return _container_target(name, upstream_host, upstream_port)


def _standalone_target(
    name: str, upstream_host: str, upstream_port: int, toxiproxy_url: str
) -> ChaosTarget:
    """Цель через готовый toxiproxy: отказ API — ``pytest.fail``, не skip."""
    proxy_name = f"{name}_proxy"
    upstream = f"{upstream_host}:{upstream_port}"
    try:
        import httpx  # noqa: PLC0415
    except ImportError as exc:
        pytest.fail(f"httpx не установлен при TOXIPROXY_URL={toxiproxy_url}: {exc}")

    client = httpx.Client(base_url=toxiproxy_url, timeout=5.0)
    try:
        # Proxy может остаться от предыдущего прогона — переиспользуем.
        resp = client.get(f"/proxies/{proxy_name}")
        if resp.status_code == 200:
            proxy_data = resp.json()
        else:
            resp = client.post(
                "/proxies",
                content=json.dumps(
                    {
                        "name": proxy_name,
                        "listen": "0.0.0.0:0",
                        "upstream": upstream,
                        "enabled": True,
                    }
                ).encode(),
            )
            resp.raise_for_status()
            proxy_data = resp.json()

        listen = proxy_data["listen"]
        return ChaosTarget(
            name=name,
            proxy_host=toxiproxy_url.split("://")[1].split(":")[0],
            proxy_port=int(listen.split(":")[-1]),
            upstream_host=upstream_host,
            upstream_port=upstream_port,
            proxy=ProxyController(client, proxy_name, listen),
        )
    except Exception as exc:  # noqa: BLE001
        client.close()
        pytest.fail(f"toxiproxy {toxiproxy_url} недоступен для {name}: {exc}")


def _container_target(name: str, upstream_host: str, upstream_port: int) -> ChaosTarget:
    """Цель через контейнер toxiproxy: не запустился — ``pytest.skip`` с причиной."""
    proxy_name = f"{name}_proxy"
    upstream = f"{upstream_host}:{upstream_port}"
    try:
        import httpx  # noqa: PLC0415
        from testcontainers.core.container import DockerContainer  # noqa: PLC0415
    except ImportError as exc:
        pytest.skip(
            f"testcontainers не установлен, toxiproxy для {name} не запущен: {exc}"
        )

    # Порт proxy внутри контейнера фиксирован и публикуется на хост: случайный
    # порт (listen :0) снаружи недоступен. Upstream при этом — loopback самого
    # контейнера, а не хоста.
    # Конструктор тоже обращается к демону: без Docker отказ происходит в нём.
    listen_port = _DOCKER_PROXY_PORT
    container: Any = None
    client: Any = None
    try:
        container = DockerContainer("ghcr.io/shopify/toxiproxy:2.9.0")
        container.with_exposed_ports(8474, listen_port)
        container.with_command("-host=0.0.0.0")
        container.start()
        admin_host = container.get_container_host_ip()
        admin_port = int(container.get_exposed_port(8474))
        client = httpx.Client(base_url=f"http://{admin_host}:{admin_port}", timeout=5.0)
        resp = client.post(
            "/proxies",
            content=json.dumps(
                {
                    "name": proxy_name,
                    "listen": f"0.0.0.0:{listen_port}",
                    "upstream": upstream,
                    "enabled": True,
                }
            ).encode(),
        )
        resp.raise_for_status()
        return ChaosTarget(
            name=name,
            proxy_host=admin_host,
            proxy_port=int(container.get_exposed_port(listen_port)),
            upstream_host=upstream_host,
            upstream_port=upstream_port,
            proxy=ProxyController(
                client, proxy_name, f"0.0.0.0:{listen_port}", container=container
            ),
        )
    except Exception as exc:  # noqa: BLE001
        # Неудачная попытка не должна оставить контейнер и клиент: следующий
        # прогон упрётся в занятое имя. Ошибка освобождения вторична — в
        # причину skip уходит исходная.
        if container is not None:
            with contextlib.suppress(Exception):
                container.stop()
        if client is not None:
            client.close()
        pytest.skip(f"toxiproxy не запущен для {name}: {exc!r}")


# ---------------------------------------------------------------------------
# 11 toxiproxy-фикстур (1 на chain).
# Модульного scope — контейнер поднимается один раз на файл. Состояние proxy
# сбрасывается до и после: toxics одного теста не действуют на следующие.
# ---------------------------------------------------------------------------


def _chain_target(name: str, upstream_port: int) -> Iterator[ChaosTarget]:
    """Цель цепочки на ``127.0.0.1:<upstream_port>``; proxy в исходном состоянии.

    Yields:
        Цель с контроллером proxy.
    """
    target = _make_toxiproxy_target(name, "127.0.0.1", upstream_port)
    try:
        reset_proxy(target)
        yield target
    finally:
        # Контейнер останавливается и тогда, когда сброс состояния не удался.
        try:
            reset_proxy(target)
        finally:
            target.proxy.close()


@pytest.fixture(scope="module")
def toxiproxy_pg() -> Iterator[ChaosTarget]:
    """Toxiproxy перед PostgreSQL backend'ом."""
    yield from _chain_target("pg", 5432)


@pytest.fixture(scope="module")
def toxiproxy_redis() -> Iterator[ChaosTarget]:
    """Toxiproxy перед Redis backend'ом."""
    yield from _chain_target("redis", 6379)


@pytest.fixture(scope="module")
def toxiproxy_kafka() -> Iterator[ChaosTarget]:
    """Toxiproxy перед Kafka broker."""
    yield from _chain_target("kafka", 9092)


@pytest.fixture(scope="module")
def toxiproxy_rabbitmq() -> Iterator[ChaosTarget]:
    """Toxiproxy перед RabbitMQ broker."""
    yield from _chain_target("rabbitmq", 5672)


@pytest.fixture(scope="module")
def toxiproxy_temporal() -> Iterator[ChaosTarget]:
    """Toxiproxy перед Temporal frontend."""
    yield from _chain_target("temporal", 7233)


@pytest.fixture(scope="module")
def toxiproxy_clickhouse() -> Iterator[ChaosTarget]:
    """Toxiproxy перед ClickHouse native protocol."""
    yield from _chain_target("clickhouse", 9000)


@pytest.fixture(scope="module")
def toxiproxy_vault() -> Iterator[ChaosTarget]:
    """Toxiproxy перед HashiCorp Vault."""
    yield from _chain_target("vault", 8200)


@pytest.fixture(scope="module")
def toxiproxy_s3() -> Iterator[ChaosTarget]:
    """Toxiproxy перед S3-совместимым хранилищем (MinIO)."""
    yield from _chain_target("s3", 9001)


@pytest.fixture(scope="module")
def toxiproxy_graylog() -> Iterator[ChaosTarget]:
    """Toxiproxy перед Graylog GELF input."""
    yield from _chain_target("graylog", 12201)


@pytest.fixture(scope="module")
def toxiproxy_es() -> Iterator[ChaosTarget]:
    """Toxiproxy перед Elasticsearch HTTP."""
    yield from _chain_target("es", 9200)


@pytest.fixture(scope="module")
def toxiproxy_nats() -> Iterator[ChaosTarget]:
    """Toxiproxy перед NATS."""
    yield from _chain_target("nats", 4222)
