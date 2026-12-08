"""Поведенческие тесты PIIMask/PIIUnmask — кластер с нулевым покрытием.

Перед любой дедупликацией этих процессоров нужны тесты поведения
(принцип волны читаемости: «сначала тесты, потом рефакторинг»).
Фиктивный токенайзер подменяет DI-резолв — presidio не нужен.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange, Message
from src.backend.dsl.engine.processors.agent_dsl.pii_mask import PIIMaskProcessor
from src.backend.dsl.engine.processors.agent_dsl.pii_unmask import PIIUnmaskProcessor


class _FakeTokenizer:
    """Двойник PIITokenizer: детерминированная замена по префиксу."""

    def __init__(self) -> None:
        self.mask_calls: list[tuple[str, Any]] = []
        self.unmask_calls: list[tuple[str, dict[str, str]]] = []

    async def mask_reversible(
        self,
        text: str,
        policy: Any,
        *,
        tenant_id: str | None = None,
        correlation_id: str | None = None,
        persist_to_redis: bool = True,
        require_capability: bool = False,
    ) -> tuple[str, dict[str, str]]:
        """Заменяет secret:* на токены; policy фиксируется (реальный контракт).

        Контракт сверяет с ``PIITokenizer.mask_reversible(text, policy, ...)``,
        возвращающим ``tuple[str, TokenMap]``: тест вскрывает расхождение
        сигнатуры, а не подтверждает удобную фиктивную.
        """
        self.mask_calls.append((text, policy))
        tokens: dict[str, str] = {}
        words = []
        for i, word in enumerate(text.split()):
            if word.startswith("secret:"):
                token = f"<TOKEN_{i}>"
                tokens[token] = word
                words.append(token)
            else:
                words.append(word)
        return " ".join(words), tokens

    async def unmask(self, text: str, token_map: dict[str, str]) -> str:
        """Возвращает подстановку токенов обратно."""
        self.unmask_calls.append((text, token_map))
        for token, original in token_map.items():
            text = text.replace(token, original)
        return text


@pytest.fixture
def context() -> ExecutionContext:
    return ExecutionContext()


def _exchange(body: Any = None) -> Exchange[Any]:
    return Exchange(in_message=Message(body=body))


def _with_tokenizer(proc: Any, tokenizer: Any) -> Any:
    proc._resolve_tokenizer = lambda: tokenizer  # type: ignore[method-assign]
    return proc


@pytest.mark.asyncio
async def test_mask_replaces_pii_and_sets_token_map(context: ExecutionContext) -> None:
    """Masked-текст пишется в target, token_map и pii_detected — в properties."""
    tok = _FakeTokenizer()
    proc = _with_tokenizer(
        PIIMaskProcessor(
            scope="banking", source_property="body.text", target_property="body.masked"
        ),
        tok,
    )
    ex = _exchange({"text": "клиент secret:7701234567 платит", "keep": 1})

    await proc.process(ex, context)

    assert (
        ex.in_message.body["text"] == "клиент secret:7701234567 платит"
    )  # источник цел
    assert ex.in_message.body["masked"] == "клиент <TOKEN_1> платит"
    assert ex.in_message.body["keep"] == 1
    assert ex.get_property("pii_token_map") == {"<TOKEN_1>": "secret:7701234567"}
    assert ex.get_property("pii_detected") is True
    assert len(tok.mask_calls) == 1
    assert tok.mask_calls[0][0] == "клиент secret:7701234567 платит"
    assert tok.mask_calls[0][1].language == "ru"
    assert tok.mask_calls[0][1].scope == "banking"


@pytest.mark.asyncio
async def test_mask_in_place_by_default(context: ExecutionContext) -> None:
    """Без target_property текст маскируется на месте (source_property)."""
    proc = _with_tokenizer(PIIMaskProcessor(scope="hr"), _FakeTokenizer())
    ex = _exchange("инн secret:123")

    await proc.process(ex, context)

    assert ex.in_message.body == "инн <TOKEN_1>"


@pytest.mark.asyncio
async def test_mask_empty_text_short_circuits(context: ExecutionContext) -> None:
    """Пустой текст — pii_detected=False, токенайзер не вызывается."""
    tok = _FakeTokenizer()
    proc = _with_tokenizer(PIIMaskProcessor(scope="hr"), tok)
    ex = _exchange("")

    await proc.process(ex, context)

    assert ex.get_property("pii_detected") is False
    assert tok.mask_calls == []


@pytest.mark.asyncio
async def test_mask_tokenizer_unavailable_passes_through(
    context: ExecutionContext, caplog: pytest.LogCaptureFixture
) -> None:
    """DI None → pass-through с WARNING (режим CI без presidio)."""
    proc = _with_tokenizer(PIIMaskProcessor(scope="hr"), None)
    ex = _exchange("инн secret:123")

    await proc.process(ex, context)

    assert ex.in_message.body == "инн secret:123"  # без изменений
    assert ex.get_property("pii_detected") is False
    assert "недоступен" in caplog.text


@pytest.mark.asyncio
async def test_mask_tokenizer_failure_passes_through(context: ExecutionContext) -> None:
    """Исключение токенайзера не валит маршрут: pass-through + pii_detected=False."""

    class _Boom:
        async def mask_reversible(self, text: str, *, language: str = "ru") -> Any:
            raise RuntimeError("presidio down")

    proc = _with_tokenizer(PIIMaskProcessor(scope="hr"), _Boom())
    ex = _exchange("инн secret:123")

    await proc.process(ex, context)

    assert ex.in_message.body == "инн secret:123"
    assert ex.get_property("pii_detected") is False


def test_mask_requires_scope() -> None:
    """Пустой scope — ValueError на конструкторе (capability-контракт)."""
    with pytest.raises(ValueError, match="scope обязателен"):
        PIIMaskProcessor(scope="")


@pytest.mark.asyncio
async def test_unmask_restores_text_from_token_map(context: ExecutionContext) -> None:
    """Unmask подставляет оригиналы по token_map из properties."""
    tok = _FakeTokenizer()
    proc = _with_tokenizer(PIIUnmaskProcessor(), tok)
    ex = _exchange("клиент <TOKEN_1> платит")
    ex.set_property("pii_token_map", {"<TOKEN_1>": "secret:7701234567"})

    await proc.process(ex, context)

    assert ex.in_message.body == "клиент secret:7701234567 платит"
    assert tok.unmask_calls == [
        ("клиент <TOKEN_1> платит", {"<TOKEN_1>": "secret:7701234567"})
    ]


@pytest.mark.asyncio
async def test_unmask_without_map_passes_through(context: ExecutionContext) -> None:
    """Нет token_map и strict=False — тихий pass-through (текст не меняется)."""
    proc = _with_tokenizer(PIIUnmaskProcessor(), _FakeTokenizer())
    ex = _exchange("клиент <TOKEN_1> платит")

    await proc.process(ex, context)

    assert ex.in_message.body == "клиент <TOKEN_1> платит"


@pytest.mark.asyncio
async def test_unmask_strict_without_map_fails_exchange(
    context: ExecutionContext,
) -> None:
    """strict=True без token_map — ошибка шага и остановка маршрута."""
    proc = _with_tokenizer(PIIUnmaskProcessor(strict=True), _FakeTokenizer())
    ex = _exchange("текст")

    await proc.process(ex, context)

    assert ex.error is not None
    assert "token_map" in ex.error
