# ruff: noqa: S314 — false positive (controlled pattern)
# ruff: noqa: S301 — false positive (controlled pattern)


"""Конкретные форматы данных JSON/XML/CSV/MessagePack/pickle для EIP marshal.

JsonDataFormat, XmlDataFormat, CsvDataFormat, MessagePackDataFormat
(нужен пакет msgpack) и PickleDataFormat реализуют DataFormat из base.py;
XML разбирается через defusedxml, pickle — через safe_loads (белый список
модулей); вспомогательные функции: _json_default, _dict_to_xml, _xml_to_dict.
"""

from __future__ import annotations

import csv
import io
import json
import pickle  # nosec B403 — internal cache serialization (controlled data)
import xml.etree.ElementTree as _ET_Builder  # nosec B405 — read-only well-formed XML parsing (no external feeds)  # defusedxml has no Element/SubElement/indent/tostring (only safe-parsing helpers). Use stdlib for XML construction.
from typing import Any

# P0-S6 (audit 2026-08-19): B314 fix — defusedxml для защиты от XXE.
# ``xml.etree.ElementTree`` уязвим к billion-laughs DoS при парсинге
# untrusted XML. Даже для "generated" XML безопаснее использовать defusedxml.
from defusedxml import ElementTree as ET

from src.backend.core.logging import get_logger

# Security: defusedxml guards against XXE / billion-laughs.
# P0-S6 (audit 2026-08-19): defusedxml required dep (no stdlib fallback).
# ``pickle`` and ``xml.etree.ElementTree`` are stdlib defaults but unsafe for
# untrusted input — defusedxml для marshal и unmarshal paths.
# ADR-0419: pickle десериализуется через restricted_unpickler (whitelist).
from src.backend.core.security.restricted_unpickler import safe_loads
from src.backend.dsl.engine.processors.eip.marshal.base import DataFormat

_log = get_logger(__name__)

# ── DataFormat abstract + concrete impls ─────────────────────────────


class JsonDataFormat(DataFormat):
    """JSON via stdlib ``json``. Indent / sort_keys / ensure_ascii options."""

    def __init__(
        self,
        *,
        indent: int | None = None,
        sort_keys: bool = False,
        ensure_ascii: bool = True,
    ) -> None:
        self._indent = indent
        self._sort_keys = sort_keys
        self._ensure_ascii = ensure_ascii

    @property
    def content_type(self) -> str:
        """MIME content type: ``application/json``."""
        return "application/json"

    @property
    def name(self) -> str:
        """Format identifier (``"json"``)."""
        return "json"

    def marshal(self, body: Any) -> bytes:
        """Encode object → JSON bytes.

        Pass-through для bytes/str input (no double-encode).
        """
        if isinstance(body, bytes):
            return body  # already encoded
        if isinstance(body, str):
            return body.encode("utf-8")
        return json.dumps(
            body,
            indent=self._indent,
            sort_keys=self._sort_keys,
            ensure_ascii=self._ensure_ascii,
            default=_json_default,
        ).encode("utf-8")

    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Decode JSON bytes → Python object.

        ``target_type`` — optional hint (только для dict/list source).
        """
        if isinstance(data, bytes):
            data = data.decode("utf-8")  # type: ignore[assignment]  # R2.MYPY: bytes→str
        decoded = json.loads(data)
        if target_type is not None and target_type is not dict:
            return (
                target_type(decoded) if isinstance(decoded, (dict, list)) else decoded
            )
        return decoded


class XmlDataFormat(DataFormat):
    """XML via stdlib ``xml.etree.ElementTree``.

    Body must be dict[list[dict]] или dict[dict] — маппится в дерево элементов.
    """

    def __init__(self, *, root_tag: str = "root", pretty: bool = False) -> None:
        """Init XML format options.

        Args:
            root_tag: Tag для корневого элемента (default ``"root"``).
            pretty: Indent XML для human-readability.

        """
        self._root_tag = root_tag
        self._pretty = pretty

    @property
    def content_type(self) -> str:
        """MIME content type: ``application/xml``."""
        return "application/xml"

    @property
    def name(self) -> str:
        """Format identifier (``"xml"``)."""
        return "xml"

    def marshal(self, body: Any) -> bytes:
        """Encode dict → XML bytes с XML declaration.

        defusedxml.ElementTree doesn't expose Element/SubElement/
        indent/tostring (only safe-parsing helpers). Use stdlib's
        ``xml.etree.ElementTree`` for XML construction (safe — no XXE
        risk when BUILDING XML, only when parsing untrusted input).
        defusedxml is still used for ``unmarshal`` (parsing) below.
        """
        root = _ET_Builder.Element(self._root_tag)
        _dict_to_xml(body, root, self._root_tag)
        if self._pretty:
            _ET_Builder.indent(root, space="  ")
        return _ET_Builder.tostring(root, encoding="utf-8", xml_declaration=True)

    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Decode XML bytes → dict via defusedxml (XXE/billion-laughs safe)."""
        if isinstance(data, bytes):
            data = data.decode("utf-8")  # type: ignore[assignment]
        # P0-S6 (audit 2026-08-19): defusedxml imported at module level (B314 fix).
        root = ET.fromstring(data)
        return _xml_to_dict(root)


class CsvDataFormat(DataFormat):
    """CSV via stdlib ``csv``.

    Body must be list[dict] (каждая dict — строка). Headers автодетектятся
    из keys первого dict.
    """

    def __init__(
        self, *, headers: list[str] | None = None, delimiter: str = ","
    ) -> None:
        """Init CSV format options.

        Args:
            headers: Explicit headers (если None — auto-detect из первой row).
            delimiter: Field delimiter (default ``","``).

        """
        self._headers = headers
        self._delimiter = delimiter

    @property
    def content_type(self) -> str:
        """MIME content type: ``text/csv``."""
        return "text/csv"

    @property
    def name(self) -> str:
        """Format identifier (``"csv"``)."""
        return "csv"

    def marshal(self, body: Any) -> bytes:
        """Encode list[dict] → CSV bytes (UTF-8)."""
        if not isinstance(body, list):
            raise TypeError(
                f"CsvDataFormat.marshal expects list[dict], got {type(body).__name__}"
            )
        if not body:
            return b""
        headers = self._headers or list(body[0].keys())  # type: ignore[union-attr]
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf, fieldnames=headers, delimiter=self._delimiter, extrasaction="ignore"
        )
        writer.writeheader()
        for row in body:
            writer.writerow(row)
        return buf.getvalue().encode("utf-8")

    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Decode CSV bytes → list[dict]."""
        if isinstance(data, bytes):
            data = data.decode("utf-8")  # type: ignore[assignment]
        buf = io.StringIO(data)  # type: ignore[arg-type]  # R2.MYPY: data narrowed to str|None after decode
        reader = csv.DictReader(buf, delimiter=self._delimiter)
        return list(reader)


class MessagePackDataFormat(DataFormat):
    """MessagePack via optional ``msgpack`` package.

    Raises ``ImportError`` если ``msgpack`` не установлен.
    """

    def __init__(self) -> None:
        """Lazy-validate msgpack dependency, raise ``ImportError`` если нет."""
        try:
            import msgpack  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "MessagePackDataFormat requires 'msgpack' package: uv add msgpack"
            ) from exc
        import msgpack  # type: ignore[import-not-found]

        self._msgpack = msgpack

    @property
    def content_type(self) -> str:
        """MIME content type: ``application/msgpack``."""
        return "application/msgpack"

    @property
    def name(self) -> str:
        """Format identifier (``"msgpack"``)."""
        return "msgpack"

    def marshal(self, body: Any) -> bytes:
        """Encode object → MessagePack bytes (binary)."""
        return self._msgpack.packb(body, use_bin_type=True)

    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Decode MessagePack bytes → Python object."""
        return self._msgpack.unpackb(data, raw=False)


class PickleDataFormat(DataFormat):
    """Pickle via stdlib. Только для trusted data (security warning).

    ADR-0419: десериализация выполняется через
    ``core.security.restricted_unpickler.safe_loads`` — whitelist модулей
    вместо обычного ``pickle.loads``. Класс вне whitelist'а →
    ``pickle.UnpicklingError`` (fail-closed), произвольный код не
    выполняется.
    """

    def __init__(self, *, protocol: int = pickle.DEFAULT_PROTOCOL) -> None:
        """Init pickle format.

        Args:
            protocol: Pickle protocol version (default = current stdlib default).

        """
        self._protocol = protocol

    @property
    def content_type(self) -> str:
        """MIME content type: ``application/x-python-pickle``."""
        return "application/x-python-pickle"

    @property
    def name(self) -> str:
        """Format identifier (``"pickle"``)."""
        return "pickle"

    def marshal(self, body: Any) -> bytes:
        """Serialize object → pickle bytes."""
        return pickle.dumps(body, protocol=self._protocol)

    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Deserialize pickle bytes → Python object (без RCE).

        ADR-0419: используется ``safe_loads`` (whitelist модулей) вместо
        ``pickle.loads``. Формат достижим из DSL, поэтому payload может
        прийти извне — unrestricted ``pickle.loads`` давал RCE через
        ``__reduce__``.

        Raises:
            pickle.UnpicklingError: Если класс вне whitelist'а.

        """
        obj = safe_loads(data)
        if target_type is not None and not isinstance(obj, target_type):
            return target_type(obj)
        return obj


def _json_default(obj: Any) -> Any:
    """json.dumps default: handle pydantic / dataclass / set / datetime."""
    # pydantic v2
    if hasattr(obj, "model_dump") and callable(obj.model_dump):
        return obj.model_dump()
    # pydantic v1
    if hasattr(obj, "dict") and callable(obj.dict):
        return obj.dict()
    # dataclass
    import dataclasses

    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)  # type: ignore[arg-type]  # R2.MYPY: asdict returns DataclassInstance
    # set / frozenset
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    # datetime
    import datetime

    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    # bytes
    if isinstance(obj, bytes):
        try:
            return obj.decode("utf-8")
        except UnicodeDecodeError:
            return obj.hex()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _dict_to_xml(obj: Any, parent: _ET_Builder.Element, key: str) -> None:  # type: ignore[name-defined]  # noqa: F821
    """Тип аннотирован stdlib ``Element`` (в defusedxml нет ``Element``)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            child = _ET_Builder.SubElement(parent, str(k))
            _dict_to_xml(v, child, str(k))
    elif isinstance(obj, list):
        for item in obj:
            child = _ET_Builder.SubElement(parent, key)
            _dict_to_xml(item, child, key)
    else:
        parent.text = str(obj) if obj is not None else ""


def _xml_to_dict(elem: _ET_Builder.Element) -> Any:  # type: ignore[name-defined]  # noqa: F821
    """Тип аннотирован stdlib ``Element`` (в defusedxml нет ``Element``)."""
    children = list(elem)
    if not children:
        return elem.text
    # Multiple children with same tag → list of items
    if len(children) > 1 and all(c.tag == children[0].tag for c in children):
        return [_xml_to_dict(c) for c in children]
    # Otherwise → dict of tag → value
    return {c.tag: _xml_to_dict(c) for c in children}
