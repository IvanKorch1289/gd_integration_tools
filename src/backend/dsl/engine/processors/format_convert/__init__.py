"""FormatConvertProcessor package (decomp from format_convert.py 744 LOC).

38 methods decomposed в 3 mixin files:
- ``data_formats.py`` (16): CSV, XML, YAML, Excel, Parquet, Msgpack, TOML, INI
- ``encodings.py`` (8): Base64, URL, HTML, Markdown
- ``specialized.py`` (9): UUID, JWT, Bencode, compact JSON, Protobuf-like, Avro-like

Core (__init__ + process + _convert + _to_json + _from_json) остается в __init__.py.

Backward-compat: ``from src.backend.dsl.engine.processors.format_convert import FormatConvertProcessor`` works.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING as TYPE_CHECKING
from typing import Any as Any

from src.backend.dsl.engine.processors.base import BaseProcessor as BaseProcessor
from src.backend.dsl.engine.processors.format_convert._helpers import (
    _to_text,  # shared helper
)
from src.backend.dsl.engine.processors.format_convert.data_formats import (
    DataFormatsMixin,  # MRO
)
from src.backend.dsl.engine.processors.format_convert.encodings import (
    EncodingsMixin,  # MRO
)
from src.backend.dsl.engine.processors.format_convert.specialized import (
    SpecializedFormatsMixin,  # MRO
)

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

# Направления конвертации: «to_<формат>» -> метод ``_to_<формат>``. Явный перечень отделяет
# конвертеры от прочих приватных методов с похожими именами.
_DIRECTIONS: frozenset[str] = frozenset(
    {
        # данные (data_formats.py)
        "to_json",
        "from_json",
        "to_csv",
        "from_csv",
        "to_xml",
        "from_xml",
        "to_yaml",
        "from_yaml",
        "to_excel",
        "from_excel",
        "to_parquet",
        "from_parquet",
        "to_msgpack",
        "from_msgpack",
        "to_toml",
        "from_toml",
        "to_ini",
        "from_ini",
        # кодирования (encodings.py)
        "to_base64",
        "from_base64",
        "to_url_encoded",
        "from_url_encoded",
        "to_html_escape",
        "from_html_unescape",
        "to_markdown",
        "from_markdown",
        # специальные (specialized.py)
        "to_uuid_string",
        "to_jwt",
        "from_jwt",
        "to_bencode",
        "from_bencode",
        "to_compact_json",
        "to_protobuf_like",
        "from_protobuf_like",
        "to_avro_like",
    }
)

__all__ = ("FormatConvertProcessor",)


class FormatConvertProcessor(
    DataFormatsMixin, EncodingsMixin, SpecializedFormatsMixin, BaseProcessor
):
    """Format conversion (JSON/CSV/XML/Avro/etc.) processor.

    .. note::
        ``BaseProcessor`` added to MRO at the END (after all
        mixins). Previously the class inherited only from 3 mixins, so
        ``super().__init__(name=...)`` walked through mixins →
        ``object.__init__()`` and raised
        ``TypeError: object.__init__() takes exactly one argument``
        (confirmed in ``test_converters_mixin.py::TestToJson::test_to_json_basic``).
        Same pattern as ``LLMStructuredProcessor`` MRO fix.
    """

    """Format conversions (3 mixins = 33 format methods + 5 core)."""

    # State attrs (class-level annotations for mypy MRO)
    root_tag: str | None
    sheet_name: str | None
    compression: str | None
    source_value: Any
    from_property: str
    secret: str | None
    algorithm: str | None
    claims: Any
    schema: Any

    def __init__(
        self,
        *,
        direction: str,
        fmt: str,
        indent: int | None = None,
        headers: list[str] | None = None,
        root_tag: str = "root",
        sheet_name: str = "Sheet1",
        compression: str = "snappy",
        source_value: Any = None,
        from_property: str = "body",
        name: str | None = None,
        # JWT
        secret: str | None = None,
        algorithm: str = "HS256",
        claims: dict[str, Any] | None = None,
        # Avro-like
        schema: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(name=name or f"format:{direction}:{fmt}")
        self.direction = direction
        self.fmt = fmt
        self.indent = indent
        self.headers = headers
        self.root_tag = root_tag
        self.sheet_name = sheet_name
        self.compression = compression
        self.source_value = source_value
        self.from_property = from_property
        self.secret = secret
        self.algorithm = algorithm
        self.claims = claims
        self.schema = schema

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Метод process (см. signature)."""
        # 1. resolve input
        if self.source_value is not None:
            data: Any = self.source_value
        elif self.from_property != "body":
            data = exchange.properties.get(self.from_property)
        else:
            data = exchange.in_message.body

        if data is None:
            exchange.set_out(body=None, headers=dict(exchange.in_message.headers))
            return

        try:
            result = self._convert(data)
            exchange.set_out(body=result, headers=dict(exchange.in_message.headers))
        except Exception as exc:  # parse/format failures → fail exchange
            exchange.fail(f"format convert {self.direction}:{self.fmt} failed: {exc}")

    def _convert(self, data: Any) -> Any:
        """Конвертировать ``data`` методом ``_<direction>``; неизвестное направление — ValueError."""
        if self.direction not in _DIRECTIONS:
            raise ValueError(f"unknown direction: {self.direction!r}")
        return getattr(self, f"_{self.direction}")(data)

    def _to_json(self, data: Any) -> str:
        if isinstance(data, (bytes, bytearray)):
            return data.decode("utf-8", errors="replace")
        if isinstance(data, str):
            return data  # already JSON string
        return json.dumps(data, indent=self.indent, default=str, ensure_ascii=False)

    def _from_json(self, data: Any) -> Any:
        text = _to_text(data)
        if text == "":
            return None
        return json.loads(text)
