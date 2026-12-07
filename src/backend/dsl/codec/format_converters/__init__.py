"""Пакет переэкспортирует DSL-процессоры преобразования форматов данных.
- ``avro.py``: AvroEncodeProcessor, AvroDecodeProcessor
- ``protobuf.py``: ProtobufEncodeProcessor, ProtobufDecodeProcessor
- ``toml.py``: TomlEncodeProcessor, TomlDecodeProcessor
- ``markdown.py``: MarkdownToHtmlProcessor, HtmlToMarkdownProcessor
- ``jsonlines.py``: JsonLinesEncodeProcessor, JsonLinesDecodeProcessor
"""

from __future__ import annotations

from src.backend.dsl.codec.format_converters.avro import (
    AvroDecodeProcessor,
    AvroEncodeProcessor,
)
from src.backend.dsl.codec.format_converters.jsonlines import (
    JsonLinesDecodeProcessor,
    JsonLinesEncodeProcessor,
)
from src.backend.dsl.codec.format_converters.markdown import (
    HtmlToMarkdownProcessor,
    MarkdownToHtmlProcessor,
    _simple_html_to_markdown,
)
from src.backend.dsl.codec.format_converters.protobuf import (
    ProtobufDecodeProcessor,
    ProtobufEncodeProcessor,
    _resolve_protobuf_class,
)
from src.backend.dsl.codec.format_converters.toml import (
    TomlDecodeProcessor,
    TomlEncodeProcessor,
    _toml_encode,
    _toml_encode_table,
    _toml_key,
    _toml_value,
)

__all__ = (
    "AvroDecodeProcessor",
    "AvroEncodeProcessor",
    "HtmlToMarkdownProcessor",
    "JsonLinesDecodeProcessor",
    "JsonLinesEncodeProcessor",
    "MarkdownToHtmlProcessor",
    "ProtobufDecodeProcessor",
    "ProtobufEncodeProcessor",
    "TomlDecodeProcessor",
    "TomlEncodeProcessor",
    "_resolve_protobuf_class",
    "_simple_html_to_markdown",
    "_toml_encode",
    "_toml_encode_table",
    "_toml_key",
    "_toml_value",
)
