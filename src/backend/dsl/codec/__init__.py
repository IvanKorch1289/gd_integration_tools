"""Codecs — единый фасад (C9 / consolidation).

Публичные подмодули:

* :mod:`src.backend.dsl.codec.base64` — base64 encode/decode с рекурсией.
* :mod:`src.backend.dsl.codec.json` — orjson + богатые типы (UUID/datetime/...).
* :mod:`src.backend.dsl.codec.converters` — numpy/regex/pydantic-схема.
* :mod:`src.backend.dsl.codec.format_converters` — DSL-процессоры
  Avro/Protobuf/TOML/Markdown/JSONL.
"""

from __future__ import annotations

from typing import Any as Any

from src.backend.dsl.codec.base64 import decode_base64, encode_base64
from src.backend.dsl.codec.converters import (
    convert_numpy_types,
    convert_pattern,
    transfer_model_to_schema,
)
from src.backend.dsl.codec.json import (
    canonical_json_bytes,
    dumps_bytes,
    dumps_str,
    from_jsonable,
    json_dumps,
    json_loads,
    loads,
    to_jsonable,
)

__all__ = (
    # json
    "canonical_json_bytes",
    # converters
    "convert_numpy_types",
    "convert_pattern",
    # base64
    "decode_base64",
    "dumps_bytes",
    "dumps_str",
    "encode_base64",
    "from_jsonable",
    "json_dumps",
    "json_loads",
    "loads",
    "to_jsonable",
    "transfer_model_to_schema",
)
