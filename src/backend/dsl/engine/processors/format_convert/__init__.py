"""Пакет FormatConvertProcessor: конвертация тела exchange между форматами.

:class:`FormatConvertProcessor` берёт source_value, property или body,
вызывает _<direction> из _DIRECTIONS (to_json/from_json — здесь) и при
ошибке делает exchange.fail; остальные конвертеры — в миксинах:
data_formats.py (данные), encodings.py (кодирования), specialized.py.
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
        # blueprint-имена (делегируют каноническим или реализованы напрямую)
        "avro_encode",
        "avro_decode",
        "protobuf_encode",
        "protobuf_decode",
        "toml_encode",
        "toml_decode",
        "markdown_to_html",
        "html_to_markdown",
        "jsonl_encode",
        "jsonl_decode",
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
    message_class: str | None
    preset: str | None
    ignore_blank_lines: bool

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
        # blueprint-конвертеры
        message_class: str | None = None,
        preset: str | None = None,
        ignore_blank_lines: bool = True,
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
        self.message_class = message_class
        self.preset = preset
        self.ignore_blank_lines = ignore_blank_lines

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Метод process (см. signature)."""
        # protobuf message_class импортирует модуль по имени — тот же
        # module-whitelist, что и call_function (V21 + K-ARCH-5)
        if self.direction.startswith("protobuf") and self.message_class:
            from src.backend.dsl.engine.processors.function_call import (
                CallFunctionProcessor,
            )

            module_name = self.message_class.split(":", 1)[0]
            CallFunctionProcessor._validate_module_whitelist(module_name, context)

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

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-спецификация ``{<direction>: {не-default параметры}}``.

        Имя шага = имя builder-метода (``to_json`` / ``avro_encode`` / …).
        JWT-направления возвращают ``None`` (WARN-drop): ``secret`` —
        обязательный и не сериализуемый kwargs, YAML без него не
        собирается; секрет задаётся только в runtime-цепочке.
        ``source_value`` (литеральный вход ``from_*``) тоже не
        сериализуется: имена литеральных параметров у builder-методов
        различаются — такие конвертеры остаются runtime-only.
        """
        if self.direction in ("to_jwt", "from_jwt"):
            return None
        params: dict[str, Any] = {}
        if self.indent is not None:
            params["indent"] = self.indent
        if self.headers is not None:
            params["headers"] = self.headers
        if self.root_tag != "root":
            params["root_tag"] = self.root_tag
        if self.sheet_name != "Sheet1":
            params["sheet_name"] = self.sheet_name
        if self.compression != "snappy":
            params["compression"] = self.compression
        if self.from_property != "body":
            params["from_property"] = self.from_property
        if self.algorithm != "HS256":
            params["algorithm"] = self.algorithm
        if self.claims is not None:
            params["claims"] = self.claims
        if self.schema is not None:
            params["schema"] = self.schema
        if self.message_class is not None:
            params["message_class"] = self.message_class
        if self.preset is not None:
            params["preset"] = self.preset
        if not self.ignore_blank_lines:
            params["ignore_blank_lines"] = self.ignore_blank_lines
        return {self.direction: params}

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
