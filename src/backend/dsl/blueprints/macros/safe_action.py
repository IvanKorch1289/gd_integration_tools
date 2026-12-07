"""Модуль предоставляет макрос :func:`safe_action` — устойчивый вызов действия.
Каждая попытка — ``DispatchActionProcessor`` под ``TimeoutProcessor``
(``timeout_seconds``) внутри ``RetryProcessor`` (до ``max_retries`` попыток).
Если задан ``dlq_action``, ошибки обрабатываются через ``do_try``: логирование
и отправка в dead-letter через ``DeadLetterProcessor``. Возвращает ``Pipeline``.
"""

from __future__ import annotations

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.pipeline import Pipeline
from src.backend.dsl.engine.processors import (
    DeadLetterProcessor,
    DispatchActionProcessor,
    LogProcessor,
    RetryProcessor,
    TimeoutProcessor,
)


def safe_action(
    route_id: str,
    action: str,
    *,
    source: str = "",
    max_retries: int = 3,
    dlq_action: str | None = None,
    timeout_seconds: float = 30.0,
    description: str = "",
) -> Pipeline:
    """Action с retry, timeout и optional dead-letter queue.

    Обёртка для любого action с production-ready обработкой ошибок:
    timeout → retry с exponential backoff → DLQ при исчерпании попыток.
    ``timeout_seconds`` ограничивает каждую попытку; просроченная попытка
    считается неудачной и повторяется вместе с остальными.

    Args:
        route_id: Уникальный идентификатор маршрута.
        action: Имя action для выполнения.
        source: Источник.
        max_retries: Максимум попыток.
        dlq_action: Action для Dead Letter Queue (опционально).
        timeout_seconds: Таймаут на одну попытку (секунды).
        description: Описание маршрута.

    Returns:
        Pipeline: Готовый pipeline с resilience-паттернами.

    """
    builder = RouteBuilder.from_(
        route_id,
        source=source or f"internal:{route_id}",
        description=description or f"Safe action: {action}",
    )

    attempt = TimeoutProcessor(
        processors=[DispatchActionProcessor(action=action)], seconds=timeout_seconds
    )

    if dlq_action:
        builder = builder.do_try(
            try_processors=[
                RetryProcessor(processors=[attempt], max_attempts=max_retries)
            ],
            catch_processors=[
                LogProcessor(level="error"),
                DeadLetterProcessor(
                    processors=[DispatchActionProcessor(action=dlq_action)]
                ),
            ],
        )
    else:
        builder = builder.retry(processors=[attempt], max_attempts=max_retries)

    return builder.build()
