"""Модуль содержит чистые преобразователи значений без зависимости от DSL.
:func:`convert_numpy_types` приводит numpy-скаляры к встроенным типам Python;
:func:`convert_pattern` превращает glob-шаблон (``*``) в регулярное выражение;
:func:`transfer_model_to_schema` валидирует ORM-объект или dict через
``model_validate`` и при ошибке логирует и поднимает ``ValueError``.
``dsl/codec/converters.py`` ре-экспортирует эти функции для совместимости.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.backend.core.logging import get_logger

__all__ = ("convert_numpy_types", "convert_pattern", "transfer_model_to_schema")


def convert_numpy_types(value: Any) -> Any:
    """numpy/Arrow скаляр → нативный Python тип.

    Обрабатывает: bool, int, float, objects с .item() методом (numpy
    scalars). Возвращает value as-is если не удаётся конвертировать.
    """
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except Exception as _:
            return value
    return value


def convert_pattern(pattern: str) -> str:
    """Glob-подобный pattern → regex (``*`` → ``.*``, якоря по краям).

    Special case: pattern == "/" → "^/$" (root path).
    """
    started_symbol = "^" if pattern == "/" else "^.*"
    return f"{started_symbol}{pattern.replace('*', '.*')}$"


def transfer_model_to_schema(
    instance: Any, schema: type[BaseModel], from_attributes: bool = False
) -> BaseModel:
    """ORM/dict → pydantic-схема через ``model_validate``.

    На errors → log + raise ValueError (НЕ raise original exception —
    канонический contract для caller'ов).
    """
    logger = get_logger(__name__)
    try:
        return schema.model_validate(instance, from_attributes=from_attributes)
    except Exception as exc:
        logger.error(
            "Ошибка преобразования модели в схему: %s", str(exc), exc_info=True
        )
        raise ValueError("Ошибка преобразования модели в схему") from exc
