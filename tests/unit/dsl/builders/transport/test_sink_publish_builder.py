"""Тест RouteBuilder.sink_publish — обобщённый sink-publisher из blueprint/YAML.

Раньше ``GenericSinkPublishProcessor.to_spec()`` эмитил ключ ``sink_publish``,
которого не было среди методов RouteBuilder: YAML, выгруженный из пайплайна,
нельзя было собрать обратно (round-trip разрыв O26). Тест красный на коде
до добавления метода.
"""

from __future__ import annotations

import pytest

from src.backend.dsl.builders.base import RouteBuilder
from src.backend.dsl.engine.processors.sink_publish.generic import (
    GenericSinkPublishProcessor,
)


def _builder() -> RouteBuilder:
    return RouteBuilder.from_("t.out", source="http:POST /t")


def test_sink_publish_adds_generic_processor() -> None:
    """Шаг добавляет GenericSinkPublishProcessor с kind и config фабрики."""
    builder = _builder().sink_publish(
        kind="http", config={"url": "http://example.com/hook", "method": "POST"}
    )
    pipeline = builder.build()
    processors = pipeline.processors  # type: ignore[attr-defined]
    matches = [p for p in processors if isinstance(p, GenericSinkPublishProcessor)]
    assert len(matches) == 1
    assert matches[0].to_spec() == {
        "sink_publish": {
            "kind": "http",
            "config": {"url": "http://example.com/hook", "method": "POST"},
            "result_property": "sink_publish_result",
        }
    }


def test_sink_publish_round_trip_through_spec() -> None:
    """to_spec() пайплайна собирается обратно тем же builder-методом."""
    builder = _builder().sink_publish(
        kind="nats_js",
        config={"nats_url": "nats://localhost", "default_subject": "events"},
        payload_property="body.payload",
    )
    spec = builder.build().to_dict()
    step = spec["processors"][0]
    assert "sink_publish" in step

    rebuilt = _builder()
    rebuilt.sink_publish(
        kind=step["sink_publish"]["kind"], config=dict(step["sink_publish"]["config"])
    )
    assert rebuilt.build().to_dict()["processors"][0] == {
        "sink_publish": {
            "kind": "nats_js",
            "config": {"nats_url": "nats://localhost", "default_subject": "events"},
            "result_property": "sink_publish_result",
        }
    }


def test_sink_publish_rejects_unknown_kind() -> None:
    """kind вне allowlist фабрики падает сразу (fail-fast на сборке)."""
    with pytest.raises(ValueError, match="kind"):
        _builder().sink_publish(kind="carrier_pigeon", config={})
