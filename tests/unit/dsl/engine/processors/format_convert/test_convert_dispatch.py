"""Диспетчеризация направлений в ``FormatConvertProcessor._convert``."""

from __future__ import annotations

import pytest

from src.backend.dsl.engine.processors.format_convert import (
    _DIRECTIONS,
    FormatConvertProcessor,
)


@pytest.mark.unit
def test_every_direction_resolves_to_converter() -> None:
    """Каждое направление из реестра — это метод ``_<direction>`` того же процессора."""
    proc = FormatConvertProcessor(direction="to_json", fmt="json")
    for direction in sorted(_DIRECTIONS):
        assert callable(getattr(proc, f"_{direction}", None)), direction


@pytest.mark.unit
def test_dispatch_calls_direction_method(monkeypatch: pytest.MonkeyPatch) -> None:
    """Известное направление вызывает метод ``_<direction>`` и возвращает его результат."""
    proc = FormatConvertProcessor(direction="to_csv", fmt="csv")
    monkeypatch.setattr(proc, "_to_csv", lambda data: f"converted:{data}")
    assert proc._convert("payload") == "converted:payload"


@pytest.mark.unit
def test_unknown_direction_raises_value_error() -> None:
    """Неизвестное направление — ValueError (уходит в ``exchange.fail``), а не AttributeError."""
    proc = FormatConvertProcessor(direction="to_unknown_format", fmt="unknown")
    with pytest.raises(ValueError, match="unknown direction: 'to_unknown_format'"):
        proc._convert("data")
