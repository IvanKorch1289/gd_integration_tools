"""Реэкспорт канонического :class:`InvocationMode` из ``core.interfaces.invoker``.

Раньше здесь объявлялся второй enum со значениями ``async_api``/
``async_queue`` (подчёркивания), тогда как ``Invoker.invoke`` ветвится по
каноническим ``async-api``/``async-queue``: запрос с теневым членом не
совпадал ни с одной веткой и invoke молча возвращал ``None``. Отдельный
enum удалён; прежний путь импорта сохранён (O14, вариант A).
"""

from __future__ import annotations

from src.backend.core.interfaces.invoker import InvocationMode

__all__ = ["InvocationMode"]
