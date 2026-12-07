from __future__ import annotations

from typing import Any, Self

from src.backend.dsl.builders.base._protocol import _RouteBuilderProtocol
from src.backend.dsl.engine.pipeline import Pipeline
from src.backend.dsl.engine.processors import (
    BaseProcessor,
    CallableProcessor,
    ProcessorCallable,
)


class FluentMixin(_RouteBuilderProtocol):
    """fluent chaining (to, process_fn, include + internal helpers) для RouteBuilder."""

    __slots__ = ()

    def to(self, processor: BaseProcessor) -> Self:
        """Алиас для process() — fluent naming."""
        return self._add(processor)

    def process_fn(self, func: ProcessorCallable, *, name: str | None = None) -> Self:
        """Добавляет обычную функцию или coroutine как процессор.

        Функция принимает (exchange, context) и модифицирует exchange in-place.
        """
        return self._add(CallableProcessor(func=func, name=name))

    def include(self, other: Pipeline) -> Self:
        """Включает все процессоры из другого Pipeline (композиция)."""
        self._processors.extend(other.processors)
        return self

    def _last_processor_or_raise(self) -> BaseProcessor:
        """Возвращает последний добавленный processor для chainable-модификации.

        Raises:
            ValueError: если pipeline пуст — модификатор вызван до первого step.

        """
        if not self._processors:
            raise ValueError(
                "with_*-модификатор вызван до первого step — нет предыдущего "
                "processor для модификации"
            )
        return self._processors[-1]

    @staticmethod
    def _set_first_attr(
        obj: Any, candidates: tuple[str, ...], value: Any
    ) -> str | None:
        """Устанавливает значение в первый из существующих candidate-атрибутов."""
        for attr in candidates:
            if hasattr(obj, attr):
                setattr(obj, attr, value)
                return attr
        return None
