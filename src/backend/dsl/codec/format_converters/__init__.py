"""Format converters package (decomp from format_converters.py 555 LOC).

10 processor classes + 6 helpers decomposed в 5 files (per codec family):
- ``avro.py``: AvroEncodeProcessor, AvroDecodeProcessor
- ``protobuf.py``: ProtobufEncodeProcessor, ProtobufDecodeProcessor + _resolve_protobuf_class
- ``toml.py``: TomlEncodeProcessor, TomlDecodeProcessor + _toml_encode/_toml_encode_table/_toml_key/_toml_value
- ``markdown.py``: MarkdownToHtmlProcessor, HtmlToMarkdownProcessor + _simple_html_to_markdown
- ``jsonlines.py``: JsonLinesEncodeProcessor, JsonLinesDecodeProcessor

Backward-compat: ``from src.backend.dsl.codec.format_converters import AvroEncodeProcessor`` works.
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
