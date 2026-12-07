"""Sink-шаги RouteBuilder совместимы с реальной фабрикой Sink.

``GenericSinkPublishProcessor`` строит Sink через ``build_sink``: kind шага должен
быть известен фабрике, а ключи конфига — совпадать с полями Sink. Здесь этого не
выполнялось: ``sink_email`` передавал ``kind="email"`` (в ``SinkKind`` его нет, шаг
всегда проваливался), ``to_nats_js`` падал при сборке маршрута (kind не был в
allowlist и в фабрике, поля конфига не совпадали). Все тесты идут через настоящую
фабрику; подменяется только ``Sink.send``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest

from src.backend.core.interfaces.sink import Sink, SinkResult
from src.backend.dsl.builders import RouteBuilder
from src.backend.dsl.engine.processors.sink_publish import GenericSinkPublishProcessor
from src.backend.infrastructure.sinks.email_sink import EmailSink
from src.backend.infrastructure.sinks.file_sink import FileSink
from src.backend.infrastructure.sinks.http_sink import HttpSink
from src.backend.infrastructure.sinks.nats_jetstream import NATSJetStreamSink
from src.backend.infrastructure.sinks.s3_sink import S3Sink
from src.backend.infrastructure.sinks.webhook_sink import WebhookSink


class _Exchange:
    """Минимальный Exchange: тело на входе, properties и статус — на выходе."""

    def __init__(self, body: Any) -> None:
        self.in_message = type("_Message", (), {"body": body, "headers": {}})()
        self.properties: dict[str, Any] = {}
        self.status = "processing"

    def set_property(self, key: str, value: Any) -> None:
        self.properties[key] = value

    def set_out(self, *, body: Any, headers: dict[str, str]) -> None:
        pass

    def fail(self, reason: str) -> None:
        self.status = "failed"

    def stop(self) -> None:
        pass


def _sink_step(
    add_step: Callable[[RouteBuilder], RouteBuilder],
) -> GenericSinkPublishProcessor:
    """Собирает маршрут и возвращает единственный шаг ``sink_publish``."""
    pipeline = add_step(
        RouteBuilder.from_("orders.out", source="http:POST /orders")
    ).build()
    steps = [
        p for p in pipeline.processors if isinstance(p, GenericSinkPublishProcessor)
    ]
    assert len(steps) == 1
    return steps[0]


def _email(b: RouteBuilder) -> RouteBuilder:
    return b.sink_email(host="smtp.example.com", from_addr="a@b.c")


def _file(b: RouteBuilder) -> RouteBuilder:
    return b.sink_file(path="/tmp/orders/out.ndjson")


def _http(b: RouteBuilder) -> RouteBuilder:
    return b.sink_http(url="http://example.com/hook")


def _s3(b: RouteBuilder) -> RouteBuilder:
    return b.sink_s3(bucket="orders", key="out.json")


def _webhook(b: RouteBuilder) -> RouteBuilder:
    return b.sink_webhook(url="http://example.com/hook", event="created")


def _nats_js(b: RouteBuilder) -> RouteBuilder:
    return b.to_nats_js(
        "orders.created", nats_url="nats://nats:4222", headers={"X-Source": "api"}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("add_step", "sink_cls"),
    [
        (_email, EmailSink),
        (_file, FileSink),
        (_http, HttpSink),
        (_s3, S3Sink),
        (_webhook, WebhookSink),
        (_nats_js, NATSJetStreamSink),
    ],
    ids=["email", "file", "http", "s3", "webhook", "nats_js"],
)
async def test_sink_step_resolves_sink_through_real_factory(
    add_step: Callable[[RouteBuilder], RouteBuilder], sink_cls: type[Sink]
) -> None:
    """Шаг собирается, фабрика строит ожидаемый Sink, payload уходит в ``send``."""
    step = _sink_step(add_step)
    exchange = _Exchange({"order": 1})

    with patch.object(
        sink_cls, "send", autospec=True, return_value=SinkResult(ok=True)
    ) as send:
        await step.process(exchange, object())

    sink = send.await_args.args[0]
    assert isinstance(sink, sink_cls)
    assert sink.sink_id == step.name
    assert send.await_args.args[1] == {"order": 1}
    assert exchange.status != "failed"


@pytest.mark.asyncio
async def test_to_nats_js_passes_subject_and_headers() -> None:
    """Параметры шага попадают в поля ``NATSJetStreamSink``."""
    step = _sink_step(_nats_js)
    exchange = _Exchange({"order": 1})

    with patch.object(
        NATSJetStreamSink, "send", autospec=True, return_value=SinkResult(ok=True)
    ) as send:
        await step.process(exchange, object())

    sink = send.await_args.args[0]
    assert sink.nats_url == "nats://nats:4222"
    assert sink.default_subject == "orders.created"
    assert sink.default_headers == {"X-Source": "api"}
    assert exchange.properties["nats_js_publish_result"] == {"ok": True}
