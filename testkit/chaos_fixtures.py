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
  loopback самого контейнера); без Docker фикстура возвращает цель без proxy, и
  тест пропускается.

``apply_*`` меняют состояние общего proxy цели. Состояние между тестами
сбрасывает :func:`reset_proxy`: без неё toxic одного теста действует на
следующие.

Фикстуры регистрирует плагин ``testkit.pytest_plugin`` (модуль перечислен в
его ``pytest_plugins``), conftest каталога тестов их не импортирует.

Все фикстуры — модульного scope, чтобы амортизировать стоимость поднятия
контейнеров между сценариями одного chain.
"""

from __future__ import annotations

import json
import logging
import os
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

import pytest

__all__ = (
    "ChaosScenario",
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

logger = logging.getLogger(__name__)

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
        proxy: Контроллер admin API toxiproxy (:class:`ProxyController`);
            ``None`` при degraded режиме.
    """

    name: str
    proxy_host: str
    proxy_port: int
    upstream_host: str
    upstream_port: int
    proxy: Any | None = None


@dataclass(slots=True, frozen=True)
class ChaosScenario:
    """Описание сценария применения хаоса.

    Attributes:
        kind: Один из ``"latency"`` / ``"disconnect"`` / ``"corruption"``.
        latency_ms: Задержка в мс (для kind=latency).
        toxicity: Вероятность применения toxic (0..1).
    """

    kind: str
    latency_ms: int = 500
    toxicity: float = 1.0


class ProxyController:
    """Тонкая обёртка над toxiproxy admin API для совместимости со старыми
    helper-функциями (``.add_toxic()`` / ``.disable()``).

    Не зависит от ``toxiproxy-python`` SDK — использует httpx напрямую,
    как и ``testkit/fixtures/toxiproxy.py``.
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
# Helpers: применяют toxic к target. Без proxy (degraded mode) — skip.
# Ошибка API при доступном proxy — исключение теста, не skip.
# ---------------------------------------------------------------------------


def apply_latency(target: ChaosTarget, latency_ms: int = 500) -> None:
    """Включает latency-toxic в downstream направлении.

    Args:
        target: Объект, возвращённый одной из toxiproxy-фикстур.
        latency_ms: Задержка в миллисекундах.

    Raises:
        pytest.skip.Exception: Если proxy недоступен (degraded mode).
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    if target.proxy is None:
        pytest.skip(f"toxiproxy недоступен для {target.name}")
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
        pytest.skip.Exception: Если proxy недоступен (degraded mode).
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    if target.proxy is None:
        pytest.skip(f"toxiproxy недоступен для {target.name}")
    target.proxy.disable()


def reset_proxy(target: ChaosTarget) -> None:
    """Вернуть proxy цели в исходное состояние (снять toxics, включить).

    Без proxy ничего не делает: сбрасывать нечего.
    """
    if target.proxy is None:
        return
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
        pytest.skip.Exception: Если proxy недоступен (degraded mode).
        httpx.HTTPError: Если toxiproxy отказал — тест падает, а не skip.
    """
    if target.proxy is None:
        pytest.skip(f"toxiproxy недоступен для {target.name}")
    target.proxy.add_toxic(
        name=f"{target.name}-slicer",
        type="slicer",
        stream="downstream",
        toxicity=toxicity,
        attributes={"average_size": 64, "size_variation": 32, "delay": 0},
    )


# ---------------------------------------------------------------------------
# Internal helper: поднимает Toxiproxy-контейнер один раз на module-session.
# ---------------------------------------------------------------------------


def _can_open_port(host: str, port: int, timeout: float = 0.5) -> bool:
    """Быстрая проверка доступности TCP-порта (без зависимостей).

    Сейчас используется только для диагностики; chaos-тесты не требуют
    открытого upstream — они работают на уровне TCP-handshake с proxy.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _make_toxiproxy_target(
    name: str, upstream_host: str, upstream_port: int
) -> ChaosTarget:
    """Создаёт proxy → upstream и возвращает цель.

    Поддерживает два режима:
    1. **Standalone toxiproxy** — через env ``TOXIPROXY_URL`` (CI). Недоступный
       адрес или отказ API — ``pytest.fail``.
    2. **Docker-контейнер** — запускает ``ghcr.io/shopify/toxiproxy:2.9.0``
       через ``testcontainers`` локально.

    Во втором режиме без Docker и testcontainers возвращает ``ChaosTarget`` с
    ``proxy=None``, helper-функции делают ``pytest.skip``.
    """
    proxy_name = f"{name}_proxy"
    upstream = f"{upstream_host}:{upstream_port}"

    degraded = ChaosTarget(
        name=name,
        proxy_host=upstream_host,
        proxy_port=upstream_port,
        upstream_host=upstream_host,
        upstream_port=upstream_port,
        proxy=None,
    )

    toxiproxy_url = os.environ.get("TOXIPROXY_URL")
    if toxiproxy_url:
        try:
            import httpx  # noqa: PLC0415
        except ImportError as exc:
            # Адрес задан явно (CI): без httpx проверку не выполнить — тест
            # падает, а не пропускается.
            pytest.fail(f"httpx не установлен при TOXIPROXY_URL={toxiproxy_url}: {exc}")

        try:
            client = httpx.Client(base_url=toxiproxy_url, timeout=5.0)
            # Проверяем, не существует ли proxy уже (из предыдущего прогона)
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
            proxy_port = int(listen.split(":")[-1])
            proxy_host = toxiproxy_url.split("://")[1].split(":")[0]
            return ChaosTarget(
                name=name,
                proxy_host=proxy_host,
                proxy_port=proxy_port,
                upstream_host=upstream_host,
                upstream_port=upstream_port,
                proxy=ProxyController(client, proxy_name, listen),
            )
        except Exception as exc:  # noqa: BLE001
            # Адрес задан явно (CI): недоступный toxiproxy — падение теста.
            # Возвращённая здесь цель без proxy превратила бы все проверки
            # цепочки в skip, и набор остался бы зелёным.
            pytest.fail(f"toxiproxy {toxiproxy_url} недоступен для {name}: {exc}")

    # Fallback: поднимаем Docker-контейнер через testcontainers
    try:
        import httpx  # noqa: PLC0415
        from testcontainers.core.container import DockerContainer  # noqa: PLC0415
    except ImportError:
        logger.warning(
            "testcontainers/httpx не установлен — chaos-фикстура %s "
            "вернёт degraded target (proxy=None, тесты будут skipped).",
            name,
        )
        return degraded

    try:
        # Порт proxy внутри контейнера фиксирован и публикуется на хост:
        # случайный порт (listen :0) снаружи недоступен. Upstream при этом —
        # loopback самого контейнера, а не хоста.
        listen_port = _DOCKER_PROXY_PORT
        container = DockerContainer("ghcr.io/shopify/toxiproxy:2.9.0")
        container.with_exposed_ports(8474, listen_port)
        container.with_command("-host=0.0.0.0")
        container.start()
        try:
            admin_host = container.get_container_host_ip()
            admin_port = int(container.get_exposed_port(8474))
            client = httpx.Client(
                base_url=f"http://{admin_host}:{admin_port}", timeout=5.0
            )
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
        except Exception:
            container.stop()
            raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Toxiproxy bootstrap failed для %s: %s", name, exc)
        return degraded


# ---------------------------------------------------------------------------
# 11 toxiproxy-фикстур (1 на chain).
# Модульного scope — контейнер поднимается один раз на файл. Состояние proxy
# сбрасывается до и после: toxics одного теста не действуют на следующие.
# ---------------------------------------------------------------------------


def _chain_target(name: str, upstream_port: int) -> Iterator[ChaosTarget]:
    """Цель цепочки на ``127.0.0.1:<upstream_port>``; proxy в исходном состоянии.

    Yields:
        Цель с proxy (или без него в degraded режиме).
    """
    target = _make_toxiproxy_target(name, "127.0.0.1", upstream_port)
    reset_proxy(target)
    try:
        yield target
    finally:
        reset_proxy(target)
        if target.proxy is not None:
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
