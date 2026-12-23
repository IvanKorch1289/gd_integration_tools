"""Runtime-контракты формат-конвертеров: encode → decode через Exchange.

Round-trip спеки (``round_trip/test_format_converters``) проверяет
сериализацию; здесь — реальная конвертация данных для новых кодеков
(avro/protobuf/jsonl/markdown/html/toml).
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange, Message

_AVRO_SCHEMA: dict[str, Any] = {
    "type": "record",
    "name": "Order",
    "fields": [{"name": "id", "type": "long"}, {"name": "amount", "type": "double"}],
}

#: Пакет ``markdown`` не объявлен в зависимостях проекта: в окружение он
#: попадает только транзитивно — с extra ``docs`` (mkdocs). Нет пакета — нет и
#: функциональной проверки конвертера.
_MARKDOWN_ABSENT = (
    "пакет markdown не установлен: в зависимостях проекта не объявлен, "
    "приходит только с extra docs"
)


def _ex(body: Any) -> Exchange[Any]:
    return Exchange(in_message=Message(body=body, headers={}))


async def _run(
    builder: RouteBuilder, body: Any, *, allow_modules: list[str] | None = None
) -> Exchange[Any]:
    pipeline = builder.build()
    exchange = _ex(body)
    context = ExecutionContext()
    if allow_modules:
        # route-scoped whitelist (тот же механизм, что у call_function)
        context.properties["call_function_modules"] = allow_modules
    for processor in pipeline.processors:
        await processor.process(exchange, context)
    return exchange


@pytest.mark.asyncio
async def test_avro_encode_decode_roundtrip() -> None:
    encoded = await _run(
        RouteBuilder.from_("t.avro.enc", source="test:t").avro_encode(
            schema=_AVRO_SCHEMA
        ),
        {"id": 7, "amount": 12.5},
    )
    assert encoded.out_message is not None
    raw = encoded.out_message.body
    assert isinstance(raw, (bytes, bytearray))

    decoded = await _run(
        RouteBuilder.from_("t.avro.dec", source="test:t").avro_decode(), raw
    )
    assert decoded.out_message is not None
    assert decoded.out_message.body == {"id": 7, "amount": 12.5}


@pytest.mark.asyncio
async def test_avro_encode_requires_schema() -> None:
    result = await _run(
        RouteBuilder.from_("t.avro.noschema", source="test:t").avro_encode(), {"id": 1}
    )
    assert result.status.value == "failed"
    assert "schema" in (result.error or "")


@pytest.mark.asyncio
async def test_protobuf_encode_decode_roundtrip() -> None:
    message_class = "tests.unit.dsl.engine.processors.test_pb_order:OrderMessage"
    allowed = ["tests.unit.dsl.engine.processors.test_pb_order"]
    encoded = await _run(
        RouteBuilder.from_("t.pb.enc", source="test:t").protobuf_encode(
            message_class=message_class
        ),
        {"order_id": 42, "amount": 99.5},
        allow_modules=allowed,
    )
    assert encoded.out_message is not None
    raw = encoded.out_message.body
    assert isinstance(raw, (bytes, bytearray))

    decoded = await _run(
        RouteBuilder.from_("t.pb.dec", source="test:t").protobuf_decode(
            message_class=message_class
        ),
        raw,
        allow_modules=allowed,
    )
    assert decoded.out_message is not None
    assert float(decoded.out_message.body["amount"]) == 99.5
    assert (
        int(
            decoded.out_message.body[
                "orderId" if "orderId" in decoded.out_message.body else "order_id"
            ]
        )
        == 42
    )


@pytest.mark.asyncio
async def test_protobuf_module_whitelist_gates_import() -> None:
    """message_class без whitelist — PermissionError ДО любого импорта."""
    builder = RouteBuilder.from_("t.pb.bad", source="test:t").protobuf_decode(
        message_class="no.such.module:Message"
    )
    pipeline = builder.build()
    exchange = _ex(b"")
    with pytest.raises(PermissionError, match="whitelist"):
        for processor in pipeline.processors:
            await processor.process(exchange, ExecutionContext())


@pytest.mark.asyncio
async def test_protobuf_missing_class_fails() -> None:
    result = await _run(
        RouteBuilder.from_("t.pb.bad", source="test:t").protobuf_decode(
            message_class="os:DoesNotExist"
        ),
        b"",
        allow_modules=["os"],
    )
    assert result.status.value == "failed"


@pytest.mark.asyncio
async def test_jsonl_roundtrip() -> None:
    records = [{"id": 1}, {"id": 2}]
    encoded = await _run(
        RouteBuilder.from_("t.jsonl.enc", source="test:t").jsonl_encode(), records
    )
    assert encoded.out_message is not None
    assert encoded.out_message.body == '{"id": 1}\n{"id": 2}'

    decoded = await _run(
        RouteBuilder.from_("t.jsonl.dec", source="test:t").jsonl_decode(),
        encoded.out_message.body,
    )
    assert decoded.out_message is not None
    assert decoded.out_message.body == records


@pytest.mark.asyncio
async def test_jsonl_blank_lines() -> None:
    decoded_strict = await _run(
        RouteBuilder.from_("t.jsonl.strict", source="test:t").jsonl_decode(
            ignore_blank_lines=False
        ),
        '{"id": 1}\n\n{"id": 2}',
    )
    assert decoded_strict.out_message is not None
    # строгий режим: пустая строка → None-запись
    assert decoded_strict.out_message.body == [{"id": 1}, None, {"id": 2}]


@pytest.mark.asyncio
async def test_markdown_html_roundtrip() -> None:
    # Отказ без пакета закреплён тестом ..._without_package_fails ниже.
    pytest.importorskip("markdown", reason=_MARKDOWN_ABSENT)
    html = await _run(
        RouteBuilder.from_("t.md2h", source="test:t").markdown_to_html(),
        "# Title\n\n**bold** text",
    )
    assert html.out_message is not None
    assert "<h1>Title</h1>" in html.out_message.body

    markdown = await _run(
        RouteBuilder.from_("t.h2md", source="test:t").html_to_markdown(),
        "<h1>Title</h1><p>plain</p>",
    )
    assert markdown.out_message is not None
    assert markdown.out_message.body == "# Title\n\nplain"


@pytest.mark.asyncio
async def test_markdown_to_html_without_package_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Без пакета ``markdown`` шаг падает с подсказкой об имени пакета.

    Пакета нет в базовой установке: ни в CI, ни в образе без extra ``docs``.
    Отказ должен быть явным — exchange в состоянии ``failed`` и с причиной.
    """
    monkeypatch.setitem(sys.modules, "markdown", None)

    exchange = await _run(
        RouteBuilder.from_("t.md.absent", source="test:t").markdown_to_html(), "# Title"
    )

    assert exchange.out_message is None
    assert exchange.status.value == "failed"
    assert "requires 'markdown'" in (exchange.error or "")


@pytest.mark.asyncio
async def test_markdown_preset_allowlist() -> None:
    """preset валидируется: только встроенные расширения markdown.

    Имя extension'а markdown-либа импортирует как модуль — произвольное
    значение (например, dotted-путь) обходит module-whitelist тем же
    примитивом, что protobuf message_class. Разрешены только имена
    встроенных модулей markdown.extensions.
    """
    pytest.importorskip("markdown", reason=_MARKDOWN_ABSENT)
    built_in = await _run(
        RouteBuilder.from_("t.md.ext", source="test:t").markdown_to_html(
            preset="tables"
        ),
        "| a | b |\n|---|---|\n| 1 | 2 |",
    )
    assert built_in.out_message is not None
    assert "<table>" in built_in.out_message.body

    for bad in ("os", "os.path", "some_custom_ext"):
        rejected = await _run(
            RouteBuilder.from_("t.md.bad", source="test:t").markdown_to_html(
                preset=bad
            ),
            "# x",
        )
        assert rejected.status.value == "failed", bad
        assert "preset" in (rejected.error or ""), bad


@pytest.mark.asyncio
async def test_toml_roundtrip() -> None:
    data = {"title": "demo", "owner": {"name": "bank"}}
    encoded = await _run(
        RouteBuilder.from_("t.toml.enc", source="test:t").toml_encode(), data
    )
    assert encoded.out_message is not None

    decoded = await _run(
        RouteBuilder.from_("t.toml.dec", source="test:t").toml_decode(),
        encoded.out_message.body,
    )
    assert decoded.out_message is not None
    assert decoded.out_message.body == data
