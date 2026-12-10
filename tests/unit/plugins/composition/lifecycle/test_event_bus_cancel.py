"""Отмена старта EventBus не должна глотаться startup-фазой.

Graceful shutdown отменяет startup-фазы; если ``_start_event_bus`` ловит
``CancelledError`` как «skip», фаза завершается мнимо успешно и отмена
теряется. Контракт: CancelledError всплывает вызывающему lifecycle.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from src.backend.plugins.composition.lifecycle import startup as startup_mod


@pytest.mark.asyncio
async def test_event_bus_cancel_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    app = MagicMock()

    class _HangingBus:
        async def start(self, _url: str) -> None:
            await asyncio.Event().wait()  # «Redis висит» до отмены

    # feature_flags импортируется внутри _start_event_bus → патчим модуль
    monkeypatch.setattr(
        "src.backend.core.config.features.feature_flags",
        MagicMock(eventbus_facade=True, eventbus_dsl_enabled=False),
        raising=False,
    )
    monkeypatch.setattr(
        "src.backend.core.messaging.event_bus.get_event_bus", lambda: _HangingBus()
    )

    task = asyncio.create_task(startup_mod._start_event_bus(app))
    await asyncio.sleep(0.05)  # фаза вошла в bus.start
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
