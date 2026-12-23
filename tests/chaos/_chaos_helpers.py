"""Внутренние хелперы chaos-тестов: smoke цепочки и сценарии цели.

``assert_chain_module_loadable`` — smoke импорта модуля resilience-цепочки
(11 файлов ``test_*_chain_chaos.py``).

``check_*`` — три сценария цели через toxiproxy (latency / disconnect /
data-corruption) для 11 файлов ``test_*_chain.py``. Каждый начинается со
сброса proxy и фиксирует наблюдаемый результат: состояние toxics по данным
toxiproxy и то, устанавливается ли соединение. Без upstream это всё, что
можно проверить на уровне сокетов.
"""

from __future__ import annotations

import importlib
import socket
import time
from typing import Any

from testkit.chaos_fixtures import (
    ChaosTarget,
    ProxyController,
    apply_disconnect,
    apply_latency,
    apply_random_drop,
    reset_proxy,
)

__all__ = (
    "assert_chain_module_loadable",
    "check_data_corruption",
    "check_disconnect",
    "check_latency",
    "measure_latency_ms",
)


def assert_chain_module_loadable(dotted_path: str) -> None:
    """Проверяет, что resilience-chain модуль импортируется.

    В случае отсутствия модуля бросает ``AssertionError`` — pytest помечает
    тест Failed, а не Error (collection error).
    """
    try:
        importlib.import_module(dotted_path)
    except ImportError as exc:
        raise AssertionError(
            f"chain module {dotted_path!r} not loadable: {exc}"
        ) from exc


def measure_latency_ms(host: str, port: int, *, timeout: float = 5.0) -> float:
    """Время TCP-handshake в мс; ``-1.0``, если соединение не установилось."""
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return (time.monotonic() - start) * 1000.0
    except OSError:
        return -1.0


def _controller(target: ChaosTarget) -> ProxyController:
    """Контроллер proxy цели; без proxy тест уже пропущен в ``apply_*``."""
    assert target.proxy is not None, f"toxiproxy недоступен для {target.name}"
    return target.proxy


def _toxic(target: ChaosTarget, toxic_type: str) -> dict[str, Any]:
    """Единственный toxic заданного типа на proxy цели, по данным toxiproxy."""
    matches = [
        toxic for toxic in _controller(target).toxics() if toxic["type"] == toxic_type
    ]
    assert len(matches) == 1, f"ожидался один toxic {toxic_type!r}, получено: {matches}"
    return matches[0]


def _proxy_accepts(target: ChaosTarget) -> bool:
    return measure_latency_ms(target.proxy_host, target.proxy_port) >= 0


def check_latency(target: ChaosTarget, latency_ms: int = 500) -> None:
    """Latency-toxic внедрён, proxy по-прежнему принимает соединения.

    Toxiproxy задерживает данные, а не TCP-handshake; без работающего upstream
    данных нет, и задержку на уровне сокетов не измерить. Фиксируются состояние
    toxic'а и доступность proxy.
    """
    reset_proxy(target)
    apply_latency(target, latency_ms=latency_ms)
    assert _toxic(target, "latency")["attributes"]["latency"] == latency_ms
    assert _proxy_accepts(target), (
        "proxy перестал принимать соединения после latency-toxic"
    )


def check_disconnect(target: ChaosTarget) -> None:
    """После отключения proxy выключен и в общей с тестами сети не отвечает.

    Состояние проверяется по данным toxiproxy. Отказ соединения — только когда
    toxiproxy в одной сети с тестами: через опубликованный порт Docker
    рукопожатие принимает прокси Docker, и отказ не виден.
    """
    reset_proxy(target)
    assert _proxy_accepts(target), (
        "до сбоя соединение через proxy должно устанавливаться"
    )
    apply_disconnect(target)
    assert _controller(target).state()["enabled"] is False, "proxy не отключился"
    if _controller(target).same_network:
        assert not _proxy_accepts(target), (
            "после отключения proxy соединение всё ещё устанавливается"
        )


def check_data_corruption(target: ChaosTarget, toxicity: float = 0.3) -> None:
    """Slicer-toxic внедрён и не мешает соединению: он режет данные, не handshake."""
    reset_proxy(target)
    apply_random_drop(target, toxicity=toxicity)
    assert _toxic(target, "slicer")["toxicity"] == toxicity
    assert _proxy_accepts(target), (
        "proxy перестал принимать соединения после slicer-toxic"
    )
