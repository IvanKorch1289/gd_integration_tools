"""Определяет процессор RPA EncryptProcessor для шифрования payload маршрута.
EncryptProcessor требует capability rpa.crypto.encrypt. Читает body или
property source (строка кодируется в UTF-8, прочее сериализует orjson),
шифрует методом Fernet.encrypt пакета cryptography и пишет bytes в body либо
в property target. DSL-обёртка — RouteBuilder.encrypt; расшифровка —
decryptprocessor.py.
"""

from __future__ import annotations

from typing import Any, ClassVar

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_rpa_logger = get_logger("dsl.rpa")


class EncryptProcessor(BaseProcessor):
    """AES шифрование body через Fernet (symmetric).

    key: Fernet-совместимый ключ (base64-encoded 32 bytes).
    Результат: bytes (зашифрованные данные).

    Args:
        key: Fernet-ключ (str или bytes).
        source: где читать input.
        target: куда писать result (default ``"body"``).
        name: имя процессора.

    """

    required_capability: ClassVar[str | None] = "rpa.crypto.encrypt"
    audit_event: str | None = "rpa.crypto.encrypt"

    def __init__(
        self,
        key: str,
        *,
        source: str = "body",
        target: str | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "encrypt")
        self._key = key
        self._source = source
        self._target = target

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange согласно логике процессора. Читает body / properties, мутирует exchange, выбрасывает exceptions для error handling pipeline."""
        if not await self.auth_check(exchange, action="execute"):
            return
        try:
            from cryptography.fernet import Fernet
        except ImportError:
            exchange.fail("cryptography not installed: pip install cryptography")
            return
        # Source resolution.
        if self._source == "body":
            body = exchange.in_message.body
        else:
            body = exchange.properties.get(self._source)
        if isinstance(body, str):
            data = body.encode("utf-8")
        elif isinstance(body, bytes):
            data = body
        else:
            import orjson

            data = orjson.dumps(body, default=str)
        try:
            f = Fernet(self._key.encode() if isinstance(self._key, str) else self._key)
            encrypted = f.encrypt(data)
            # Target resolution.
            if self._target is None or self._target == "body":
                exchange.set_out(
                    body=encrypted, headers=dict(exchange.in_message.headers)
                )
            else:
                exchange.set_property(self._target, encrypted)
        except Exception as exc:
            exchange.fail(f"Encryption failed: {exc}")

    def to_spec(self) -> dict[str, Any] | None:
        """Сериализовать конфигурацию процессора в dict. Возвращает None для non-serializable runtime state."""
        # ponytail: don't leak encryption key in serialized spec
        spec: dict[str, Any] = {"key": "***"}
        if self._source != "body":
            spec["source"] = self._source
        if self._target is not None:
            spec["target"] = self._target
        return {"encrypt": spec}
