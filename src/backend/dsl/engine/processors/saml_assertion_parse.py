"""DSL processor ``saml_assertion_parse`` — разбор SAML assertion.

Вход: base64-encoded или raw XML (стандартная форма SAMLResponse).
Выход в ``body.<to>``: ``{"nameID": str, "attributes": dict[str, Any],
"session_not_on_or_after": str | None}``. Подпись НЕ проверяется —
шаг парсинга; валидация подписи/сроков — зона IdP-интеграции.
"""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING, Any

import defusedxml.ElementTree as SafeET

from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("SamlAssertionParseProcessor",)

_SAML_NS = "{urn:oasis:names:tc:SAML:2.0:assertion}"


class SamlAssertionParseProcessor(BaseProcessor):
    """Разобрать SAMLResponse в nameID + attributes."""

    def __init__(
        self,
        *,
        raw_xml_from: str = "body.SAMLResponse",
        to: str = "body.assertion",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "saml_assertion_parse")
        self._raw_xml_from = raw_xml_from
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Декодировать (при необходимости) и распарсить assertion."""
        from src.backend.dsl.engine.processors.entity._resolve_helper import _resolve

        raw = _resolve(exchange, self._raw_xml_from)
        if not isinstance(raw, str) or not raw.strip():
            exchange.fail(
                f"saml_assertion_parse: {self._raw_xml_from!r} пуст/не строка"
            )
            return
        xml_bytes = self._maybe_base64_decode(raw)
        if xml_bytes is None:
            exchange.fail("saml_assertion_parse: не удалось декодировать SAMLResponse")
            return
        try:
            assertion = await self._parse(xml_bytes)
        except Exception as exc:
            exchange.fail(f"saml_assertion_parse: {type(exc).__name__}: {exc}")
            return
        self.set_result(exchange, self._to, assertion)

    @staticmethod
    def _maybe_base64_decode(raw: str) -> bytes | None:
        """base64 → bytes; если это уже XML — вернуть как есть."""
        stripped = raw.strip()
        if stripped.startswith("<"):
            return stripped.encode()
        try:
            return base64.b64decode(stripped, validate=True)
        except binascii.Error, ValueError:
            return None

    @staticmethod
    async def _parse(xml_bytes: bytes) -> dict[str, Any]:
        """Вытащить nameID/attributes (async-обёртка — ET быстрый, но
        последовательный: парсинг уходит в to_thread для больших assertions)."""
        import asyncio

        def parse_sync() -> dict[str, Any]:
            root = SafeET.fromstring(xml_bytes)
            assertion = (
                root
                if root.tag.startswith(_SAML_NS)
                else root.find(f".//{_SAML_NS}Assertion")
            )
            if assertion is None:
                raise ValueError("Assertion-элемент не найден")
            subject = assertion.find(f".//{_SAML_NS}NameID")
            attributes: dict[str, Any] = {}
            for attr in assertion.findall(
                f".//{_SAML_NS}AttributeStatement/{_SAML_NS}Attribute"
            ):
                values = [
                    (value.text or "")
                    for value in attr.findall(f"{_SAML_NS}AttributeValue")
                ]
                attributes[attr.get("Name", "")] = (
                    values[0] if len(values) == 1 else values
                )
            conditions = assertion.find(f".//{_SAML_NS}Conditions")
            return {
                "nameID": subject.text if subject is not None else None,
                "attributes": attributes,
                "session_not_on_or_after": (
                    conditions.get("SessionNotOnOrAfter")
                    if conditions is not None
                    else None
                ),
            }

        return await asyncio.to_thread(parse_sync)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "saml_assertion_parse": {"raw_xml_from": self._raw_xml_from, "to": self._to}
        }
