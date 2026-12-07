"""Пакет CDC-клиента: подписки на изменения данных во внешних БД.
``client.py`` — ``CDCClient`` (подписки, dispatch событий, DLQ) и фабрики
``get_cdc_client()`` / ``reset_cdc_client()``; ``events.py`` —
``CDCEvent`` и ``CDCSubscription``; ``strategies.py`` — ``_PollingStrategy``,
``_ListenNotifyStrategy``, ``_LogMinerStrategy``; ``kafka_strategy.py`` —
``_KafkaDebeziumStrategy``; ``_cursor.py`` и ``_identifiers.py`` — утилиты.
"""

from __future__ import annotations

from src.backend.infrastructure.clients.external.cdc.client import (
    CDCClient,
    get_cdc_client,
    get_task_registry,
    reset_cdc_client,
)
from src.backend.infrastructure.clients.external.cdc.events import (
    CDCEvent,
    CDCSubscription,
)
from src.backend.infrastructure.clients.external.cdc.strategies import (
    _CDCStrategy,
    _ListenNotifyStrategy,
    _LogMinerStrategy,
    _PollingStrategy,
)

__all__ = (
    "CDCClient",
    "CDCEvent",
    "CDCSubscription",
    "_CDCStrategy",
    "_ListenNotifyStrategy",
    "_LogMinerStrategy",
    "_PollingStrategy",
    "get_cdc_client",
    "get_task_registry",
    "reset_cdc_client",
)
