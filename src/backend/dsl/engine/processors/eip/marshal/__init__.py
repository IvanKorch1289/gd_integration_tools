"""EIP marshal processors package (decomp from marshal.py 494 LOC).

8 classes + 3 helpers decomposed в 3 files (per concern):
- ``base.py``: DataFormat (base, 4 methods)
- ``formats.py``: 5 data format classes (Json/Xml/Csv/MessagePack/Pickle) + 3 helpers
- ``processors.py``: MarshalProcessor, UnmarshalProcessor

Backward-compat: ``from src.backend.dsl.engine.processors.eip.marshal import MarshalProcessor`` works.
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
