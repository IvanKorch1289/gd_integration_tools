"""Абстрактный контракт формата данных для EIP marshal/unmarshal.

:class:`DataFormat` определяет property content_type (MIME-тип), name
(короткий идентификатор), marshal(body) -> bytes и unmarshal(data,
target_type=None) -> Any. Реализации — в formats.py, а применяют их
MarshalProcessor и UnmarshalProcessor из processors.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.backend.core.logging import get_logger

_log = get_logger(__name__)

# ── DataFormat abstract + concrete impls ─────────────────────────────


class DataFormat(ABC):
    """Abstract data format — encode (marshal) / decode (unmarshal)."""

    @property
    @abstractmethod
    def content_type(self) -> str:
        """MIME-тип: ``application/json``, ``text/xml`` и т.п."""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Short identifier: ``json``, ``xml``, ``csv``, ``msgpack``, ``pickle``."""
        ...

    @abstractmethod
    def marshal(self, body: Any) -> bytes:
        """Encode in-memory object → bytes."""
        ...

    @abstractmethod
    def unmarshal(self, data: bytes, target_type: type | None = None) -> Any:
        """Decode bytes → in-memory object (target_type hint)."""
        ...
