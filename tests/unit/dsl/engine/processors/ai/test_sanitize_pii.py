"""Unit tests for SanitizePIIProcessor."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.ai.sanitizepii_processor import (
    SanitizePIIProcessor,
)


class TestSanitizePIIProcessor:
    """Tests for SanitizePIIProcessor."""

    @pytest.mark.asyncio
    async def test_process_returns_empty_when_no_body(self) -> None:
        processor = SanitizePIIProcessor()
        exchange = MagicMock(spec=Exchange)
        exchange.in_message = MagicMock()
        exchange.in_message.body = None
        exchange.set_property = MagicMock()

        await processor.process(exchange, MagicMock())

        exchange.set_property.assert_called()

    @pytest.mark.asyncio
    async def test_process_returns_empty_when_no_text(self) -> None:
        processor = SanitizePIIProcessor()
        exchange = MagicMock(spec=Exchange)
        exchange.in_message = MagicMock()
        exchange.in_message.body = {}
        exchange.set_property = MagicMock()

        await processor.process(exchange, MagicMock())

        exchange.set_property.assert_called()

    def test_to_spec(self) -> None:
        processor = SanitizePIIProcessor()
        spec = processor.to_spec()
        assert spec is not None
        assert "sanitize_pii" in spec


@pytest.mark.asyncio
async def test_sanitize_fails_when_sanitizer_has_no_contract() -> None:
    """Sanitizer без sanitize/sanitize_text — честный fail, не TypeError."""
    from src.backend.core.di.providers.ai import _overrides, set_ai_sanitizer_provider
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange, Message
    from src.backend.dsl.engine.processors.ai.sanitizepii_processor import (
        SanitizePIIProcessor,
    )

    class _Bare:
        """Ни sanitize, ни sanitize_text."""

    ex = Exchange(in_message=Message(body={"a": 1}, headers={}))
    set_ai_sanitizer_provider(_Bare())
    try:
        proc = SanitizePIIProcessor()
        await proc.process(ex, ExecutionContext())
    finally:
        _overrides.pop("ai_sanitizer", None)  # restore провайдера по умолчанию
    assert ex.status.value == "failed"
    assert "sanitize" in (ex.error or "")
