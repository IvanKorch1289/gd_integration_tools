"""FormatConvertProcessor (FINAL — format conversions для body).

10 chainable методов (JSON/CSV/XML/YAML/Excel).
+10 chainable методов (Parquet/MessagePack/TOML/INI/Base64).
+10 chainable методов (URL/HTML/Markdown/UUID/JWT/Bencode).
+5 chainable методов (from_jwt/to_compact_json/to|from_protobuf_like/
                                    to_avro_like).
Итого 40/40 converters.

30 методов = 15 форматов × 2 направления (для большинства):
    JSON, CSV, XML, YAML, Excel.
    Parquet, MessagePack, TOML, INI, Base64.
    URL-encoding, HTML, Markdown, UUID*, JWT*, Bencode (* = to_ only).

Зависимости (lazy-import, dev-friendly):
    * stdlib: ``json``, ``csv``, ``base64``,
      ``configparser``, ``tomllib`` (3.11+), ``pickle``, ``html``,
      ``urllib.parse``, ``uuid``, ``re``;
    * optional: ``yaml``, ``openpyxl``, ``xmltodict``, ``joserfc``;
    * optional: ``pyarrow`` (Parquet), ``msgpack`` (fallback → ``pickle``),
      ``tomli_w`` (TOML write — fallback на ImportError с понятным message);
    * bencode: собственная ~40-строчная реализация (без внешних deps).
"""

from __future__ import annotations

import base64
import json
import uuid
from typing import Any

# D-AUDIT-103 — удалены dead XML helpers (``_dict_to_xml_stdlib``,
# ``_populate_xml``, ``_xml_to_dict_stdlib``, ``_el_to_dict``) и зависимость
# от stdlib ``ET``: в этом модуле они не использовались.
# defusedxml drop-in: см. data_formats.py для актуальных XML-операций.
from src.backend.dsl.engine.processors.format_convert._helpers import (
    _bdecode,
    _bencode,
    _to_text,
)
from src.backend.dsl.engine.processors.format_convert._protocol import (
    _FormatConvertProtocol,
)


class SpecializedFormatsMixin(_FormatConvertProtocol):
    """Specialized formats (UUID, JWT, Bencode, compact JSON, Protobuf-like, Avro-like) для FormatConvertProcessor. extraction."""

    __slots__ = ()

    # --- specialized formats (UUID, JWT, Bencode, compact JSON, Protobuf-like, Avro-like) ---

    def _to_uuid_string(self, data: Any) -> str:
        return str(uuid.uuid4())

    def _to_jwt(self, data: Any) -> str:
        try:
            from joserfc import jwt as _jwt
            from joserfc.jwk import OctKey
        except ImportError as exc:
            raise ImportError(
                "to_jwt requires 'joserfc' (pip install joserfc)"
            ) from exc
        if not self.secret:
            raise ValueError("to_jwt requires 'secret' kwarg (>= 16 chars recommended)")
        body_claims: dict[str, Any] = dict(data) if isinstance(data, dict) else {}
        if self.claims:
            body_claims.update(self.claims)
        key = OctKey.import_key(self.secret)
        header = {"alg": self.algorithm, "typ": "JWT"}
        return _jwt.encode(header, body_claims, key)

    def _to_bencode(self, data: Any) -> bytes:
        return _bencode(data)

    def _from_bencode(self, data: Any) -> Any:
        if isinstance(data, (bytes, bytearray)):
            raw = bytes(data)
        elif isinstance(data, str):
            raw = data.encode("utf-8")
        else:
            raise TypeError(f"from_bencode requires bytes/str, got {type(data)}")
        if not raw:
            return None
        result, _consumed = _bdecode(raw, 0)
        return result

    def _from_jwt(self, data: Any) -> dict[str, Any]:
        """Decode JWT string → claims ``dict``.

        Алгоритм и секрет берутся из ``self.algorithm``/``self.secret``
        (выставленных в ``__init__`` через mixin kwargs). joserfc делает
        verify signature → возвращает ``Token`` c атрибутом ``claims``.
        """
        try:
            from joserfc import jwt as _jwt
            from joserfc.jwk import OctKey
        except ImportError as exc:
            raise ImportError(
                "from_jwt requires 'joserfc' (pip install joserfc)"
            ) from exc
        if not self.secret:
            raise ValueError("from_jwt requires 'secret' kwarg (HS* algorithms)")
        token = _to_text(data)
        if not token:
            return {}
        key = OctKey.import_key(self.secret)
        result = _jwt.decode(token, key, algorithms=[self.algorithm or "HS256"])
        return dict(result.claims)

    def _to_compact_json(self, data: Any) -> str:
        """``dict`` → minified JSON (no indent, no spaces between separators)."""
        if isinstance(data, (bytes, bytearray)):
            return data.decode("utf-8", errors="replace")
        if isinstance(data, str):
            return data  # already a string — assume compact
        return json.dumps(data, separators=(",", ":"), default=str, ensure_ascii=False)

    def _to_protobuf_like(self, data: Any) -> bytes:
        """``dict`` → base64-encoded JSON ``bytes`` (protobuf-like wire format).

        Реальный protobuf не используется (dev-friendly). Формат —
        ``base64(json(dict))``, что round-trip-ается через ``from_protobuf_like``.
        """
        if data is None:
            return b""
        text = json.dumps(data, separators=(",", ":"), default=str, ensure_ascii=False)
        return base64.b64encode(text.encode("utf-8"))

    def _from_protobuf_like(self, data: Any) -> Any:
        """base64-encoded JSON ``bytes`` → ``dict`` (inverse of ``to_protobuf_like``)."""
        if isinstance(data, (bytes, bytearray)):
            raw = bytes(data)
        elif isinstance(data, str):
            raw = data.encode("utf-8")
        else:
            raise TypeError(f"from_protobuf_like requires bytes/str, got {type(data)}")
        if not raw:
            return None
        text = base64.b64decode(raw).decode("utf-8", errors="replace")
        if not text:
            return None
        return json.loads(text)

    def _to_avro_like(self, data: Any) -> str:
        """``dict`` → JSON ``str`` с обёрткой ``{"schema": ..., "data": ...}``.

        ``self.schema`` — переданный пользователем schema dict
        (default — пустой ``{}``). Реальный Avro не парсится — формат
        совместим с confluent / fastavro "datum in envelope" паттерном.
        """
        envelope = {
            "schema": self.schema if self.schema is not None else {},
            "data": data,
        }
        return json.dumps(envelope, default=str, ensure_ascii=False)

    def _avro_encode(self, data: Any) -> bytes:
        """Запись в Avro Object Container File (fastavro, schema обязательна)."""
        if not self.schema:
            raise ValueError("avro_encode requires 'schema' (Avro schema dict)")
        import io

        import fastavro

        buffer = io.BytesIO()
        records = data if isinstance(data, list) else [data]
        fastavro.writer(buffer, self.schema, records)
        return buffer.getvalue()

    def _avro_decode(self, data: Any) -> Any:
        """Чтение из Avro OCF (fastavro); schema в файле, аргумент не нужен."""
        import io

        import fastavro

        raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode()
        records = list(fastavro.reader(io.BytesIO(raw)))
        return records[0] if len(records) == 1 else records

    def _protobuf_encode(self, data: Any) -> bytes:
        """``dict`` → protobuf-байты (``message_class`` = ``module:Class``)."""
        message = self._resolve_protobuf_class()
        from google.protobuf.json_format import ParseDict

        return ParseDict(
            data if isinstance(data, dict) else {"value": data}, message
        ).SerializeToString()

    def _protobuf_decode(self, data: Any) -> dict[str, Any]:
        """Protobuf-байты → ``dict`` (``message_class`` = ``module:Class``)."""
        message = self._resolve_protobuf_class()
        from google.protobuf.json_format import MessageToDict

        raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode()
        message.ParseFromString(raw)
        return MessageToDict(message, preserving_proto_field_name=True)

    def _resolve_protobuf_class(self) -> Any:
        """Импортировать message-класс по ``message_class='module:Class'``."""
        if not self.message_class or ":" not in self.message_class:
            raise ValueError(
                "protobuf requires 'message_class' ('module.path:MessageClass')"
            )
        import importlib

        module_name, class_name = self.message_class.split(":", 1)
        module = importlib.import_module(module_name)
        return getattr(module, class_name)()
