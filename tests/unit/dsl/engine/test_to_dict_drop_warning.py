"""Pipeline.to_dict предупреждает о процессорах без to_spec.

Раньше шаги терялись при экспорте молча: выгруженный YAML собирался, но
маршрут терял процессоры без видимого признака. Теперь — WARN с именами
классов (round-trip программа — O26).
"""

from __future__ import annotations

from typing import Any

import pytest

from src.backend.dsl.builders.base import RouteBuilder
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor


class _NoSpecProcessor(BaseProcessor):
    """Процессор-заглушка без to_spec — теряется при экспорте."""

    def __init__(self) -> None:
        super().__init__(name="no_spec")

    async def process(self, exchange: Exchange[Any], context: Any) -> None:
        """Ничего не делает: нужен только факт отсутствия to_spec."""

    def to_spec(self) -> dict[str, Any] | None:
        """Сигнатура-заглушка: базовый класс и так возвращает None."""


def test_to_dict_warns_about_dropped_processors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """WARN содержит число и имя класса потерянного процессора."""
    builder = RouteBuilder.from_("warn.drop", source="http:POST /w")
    builder._add(_NoSpecProcessor())
    pipeline = builder.build()

    spec = pipeline.to_dict()

    assert spec.get("processors") is None or _no_spec_absent(spec)
    assert "теряны 1/1" in caplog.text
    assert "_NoSpecProcessor" in caplog.text


def _no_spec_absent(spec: dict[str, Any]) -> bool:
    """Все от_specs в выгрузке — не от нашего класса (он без to_spec)."""
    return all("no_spec" not in str(item) for item in spec.get("processors", []))


def test_to_dict_silent_when_all_processors_exportable(
    caplog: pytest.CaptureFixture,
) -> None:
    """Без потерь WARN не пишется (шум не плодим)."""
    # schema_validate сам без to_spec — берём шаг с гарантированным экспортом
    pipeline = (
        RouteBuilder.from_("warn.ok", source="http:POST /w")
        .sink_publish(kind="file", config={"path": "/tmp/out.log"})
        .build()
    )
    assert pipeline.to_dict()["processors"]
    assert "теряны" not in caplog.text
