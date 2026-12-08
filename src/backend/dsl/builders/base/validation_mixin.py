"""Миксин шагов инспекции exchange для :class:`RouteBuilder`.

Добавляет fluent-методы ``log``, ``validate`` и ``set_property`` — тонкие
обёртки над соответствующими процессорами.
"""

from __future__ import annotations

from typing import Any, Self

from src.backend.dsl.builders.base._protocol import _RouteBuilderProtocol
from src.backend.dsl.engine.processors import (
    LogProcessor,
    SetPropertyProcessor,
    ValidateProcessor,
)


class ValidationMixin(_RouteBuilderProtocol):
    """Logging + validation + property setters для RouteBuilder."""

    __slots__ = ()

    def set_property(self, key: str, value: Any) -> Self:
        """Устанавливает runtime-свойство Exchange."""
        return self._add(SetPropertyProcessor(key=key, value=value))

    def log(self, level: str = "info", message: str = "") -> Self:
        """Логирование текущего состояния Exchange (для отладки).

        (DSL_AUDIT_CACHE_LOGGING_2026-10-20 §2.1): добавлен
        опциональный ``message`` параметр. Раньше protocol
        (``base/_protocols/_core.py``) объявлял ``log(level, message)``,
        но реализация принимала только ``level`` — TypeError на втором
        аргументе. Теперь:

        - ``message=""`` (default) — логируется тип body + properties
          (legacy behavior).
        - ``message="текст {var}"`` — логируется literal текст через
          ``_resolve`` (vars из exchange.properties). Если vars не
          переданы — выводится как literal.

        Args:
            level: ``debug`` | ``info`` | ``warning`` | ``error`` | ``critical``.
            message: Опциональный текст с опциональной интерполяцией
                ``${properties.foo}``.

        """
        if message:
            return self._add(LogProcessor(level=level, message=message))
        return self._add(LogProcessor(level=level))

    def validate(self, model: type) -> Self:
        """Pydantic-валидация body; при ошибке Exchange останавливается."""
        return self._add(ValidateProcessor(model=model))

    def _validate_action_names(self) -> None:
        """DX-1: проверяет что все dispatch_action имена зарегистрированы.

        Raises ValueError с подсказкой схожих имён при опечатке.
        Вызывается в .build() (можно отключить validate_actions=False).
        """
        try:
            from src.backend.dsl.commands.registry import action_handler_registry

            available = set(action_handler_registry.list_actions())
        except ImportError, AttributeError:
            return

        if not available:
            return

        action_names: list[str] = []
        for proc in self._processors:
            if type(proc).__name__ == "DispatchActionProcessor":
                action = getattr(proc, "action", None)
                if action and isinstance(action, str):
                    action_names.append(action)

        unknown = [name for name in action_names if name not in available]
        if not unknown:
            return

        import difflib

        suggestions: dict[str, list[str]] = {}
        for name in unknown:
            close = difflib.get_close_matches(name, available, n=3, cutoff=0.6)
            if close:
                suggestions[name] = close

        msg_parts = [f"Unknown action(s) in pipeline '{self.route_id}':"]
        for name in unknown:
            suggestion = suggestions.get(name)
            if suggestion:
                msg_parts.append(
                    f"  - '{name}' — did you mean: {', '.join(suggestion)}?"
                )
            else:
                msg_parts.append(f"  - '{name}'")
        raise ValueError("\n".join(msg_parts))
