"""Пакет EIP marshal/unmarshal: сериализация тела exchange в bytes и обратно.

base.py — абстрактный DataFormat (content_type, name, marshal, unmarshal);
formats.py — JsonDataFormat, XmlDataFormat, CsvDataFormat,
MessagePackDataFormat, PickleDataFormat и функции преобразования XML/JSON;
processors.py — MarshalProcessor и UnmarshalProcessor; всё входит в __all__.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.eip.marshal.base import DataFormat
from src.backend.dsl.engine.processors.eip.marshal.formats import (
    CsvDataFormat,
    JsonDataFormat,
    MessagePackDataFormat,
    PickleDataFormat,
    XmlDataFormat,
    _dict_to_xml,
    _json_default,
    _xml_to_dict,
)
from src.backend.dsl.engine.processors.eip.marshal.processors import (
    MarshalProcessor,
    UnmarshalProcessor,
)

__all__ = (
    "CsvDataFormat",
    "DataFormat",
    "JsonDataFormat",
    "MarshalProcessor",
    "MessagePackDataFormat",
    "PickleDataFormat",
    "UnmarshalProcessor",
    "XmlDataFormat",
    "_dict_to_xml",
    "_json_default",
    "_xml_to_dict",
)
